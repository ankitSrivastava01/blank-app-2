"""Local financial sentiment inference and a private, rolling headline database."""
import hashlib
import html
import logging
import re
import sqlite3
import time
import xml.etree.ElementTree as ET
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
from email.utils import parsedate_to_datetime
from functools import lru_cache
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

from bhavcopy import atomic_write, tls

REVISION = "ac5a77c3bd851977db4444124df416c38e600acb"
MODEL = "tinylens/financial-sentiment-small"
FEEDS = {
    "Economic Times": "https://economictimes.indiatimes.com/markets/stocks/news/rssfeeds/2146842.cms",
    "Mint": "https://www.livemint.com/rss/markets",
    "Google News": "https://news.google.com/rss/search?q=Indian+stocks+shares+when:3d&hl=en-IN&gl=IN&ceid=IN:en",
    "Google Business": "https://news.google.com/rss/search?q=India+company+profit+orders+when:3d&hl=en-IN&gl=IN&ceid=IN:en",
}
WINDOW = 72 * 3600


def download(url, limit):
    with urlopen(Request(url, headers={"User-Agent":"InvestoAI/1.0"}), timeout=25, context=tls()) as response:
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError("Oversized download")
    return data


def asset(folder, name, remote, digest):
    path = folder/name
    if not path.exists() or hashlib.sha256(path.read_bytes()).hexdigest() != digest:
        raw = download(f"https://huggingface.co/{MODEL}/resolve/{REVISION}/{remote}", 25000000)
        if hashlib.sha256(raw).hexdigest() != digest:
            raise ValueError("Model checksum mismatch")
        folder.mkdir(parents=True,exist_ok=True)
        atomic_write(path,raw)
    return str(path)


@lru_cache(maxsize=1)
def classifier(folder):
    import numpy as np
    import onnxruntime as ort
    from tokenizers import Tokenizer
    tokenizer = Tokenizer.from_file(asset(folder, "tokenizer.json", "tokenizer.json",
        "851ca67100d372ca3ae031a6abd168f53489eebfd7d89523f35c5c9b4d372c3c"))
    if hasattr(tokenizer,"compile"):
        tokenizer = tokenizer.compile()
    opts = ort.SessionOptions()
    opts.intra_op_num_threads = 1
    opts.inter_op_num_threads = 1
    session = ort.InferenceSession(asset(folder,"model.onnx","onnx/model_quantized.onnx",
        "8524512a2243921b601940958955fdfd1aa5c28d0f190e91372ea4e0402facba"),
        opts, providers=["CPUExecutionProvider"])

    def classify(title):
        ids = np.array([tokenizer.encode(title).ids],dtype=np.int64)
        logits = session.run(["logits"],{"input_ids":ids,"attention_mask":np.ones_like(ids)})[0][0]
        weights = np.exp(logits-logits.max())
        positive,negative,neutral = weights/weights.sum()
        return ("Positive","Negative","Neutral")[int(logits.argmax())],float(positive-negative)
    return classify


def normalize(text):
    return " ".join(re.findall("[a-z0-9]+",text.casefold().replace("&"," and ")))


def aliases(listings):
    index = defaultdict(set)
    for r in listings:
        name = normalize(re.sub(r"\s+(limited|ltd)\.?$","",r["name"],flags=re.I))
        if len(name)>=6 and name not in {"united","housing","capital","indian","finance","reliance","markets","services","banking"}:
            index[name].add(r["symbol"])
    known = {r["symbol"] for r in listings}
    for name,symbol in {"tcs":"TCS","sbi":"SBIN","l and t":"LT","ril":"RELIANCE","bharti airtel":"BHARTIARTL",
                        "hcltech":"HCLTECH","lic":"LICI","paytm":"PAYTM","ongc":"ONGC","ntpc":"NTPC",
                        "bhel":"BHEL","itc":"ITC","tata motors":"TATAMOTORS","adani ports":"ADANIPORTS",
                        "maruti suzuki":"MARUTI","jsw steel":"JSWSTEEL","hindalco":"HINDALCO"}.items():
        if symbol in known:
            index[name].add(symbol)
    return index


def match(title,index):
    words = normalize(title).split()
    found = set()
    i = 0
    while i<len(words):
        for j in range(min(len(words),i+9),i,-1):
            hits = index.get(" ".join(words[i:j]))
            if hits:
                found.update(hits)
                i=j
                break
        else:
            i+=1
    return next(iter(found)) if len(found)==1 else None


def parse(raw,publisher,now):
    if b"<!ENTITY" in raw.upper():
        raise ValueError("Unsupported feed")
    for item in ET.fromstring(raw).findall(".//item")[:200]:
        title = " ".join(html.unescape(item.findtext("title","")).split())
        source = (item.findtext("source") or publisher).strip()[:100]
        title = title.removesuffix(" - "+source)
        url = item.findtext("link","").strip()
        try:
            parsed = urlsplit(url)
            published = parsedate_to_datetime(item.findtext("pubDate",""))
            if published.tzinfo is None or parsed.scheme!="https" or not parsed.hostname:
                continue
            stamp = int(published.timestamp())
        except (TypeError,ValueError,OverflowError):
            continue
        if now-WINDOW <= stamp <= now and 8<len(title)<=450 and len(url)<3000:
            yield title,source,url,stamp


def database(folder):
    folder.mkdir(parents=True,exist_ok=True)
    db=sqlite3.connect(folder/"news.sqlite3",timeout=5)
    db.execute("""CREATE TABLE IF NOT EXISTS headlines(
        story TEXT PRIMARY KEY, symbol TEXT, title TEXT, source TEXT, url TEXT UNIQUE,
        published INTEGER, label TEXT, sentiment REAL, revision TEXT)""")
    db.execute("CREATE TABLE IF NOT EXISTS refresh(id INTEGER PRIMARY KEY, checked INTEGER, feeds INTEGER)")
    return db


def ingest(db,articles,index,score,now):
    known={v[0] for v in db.execute("SELECT story FROM headlines WHERE revision=?",(REVISION,))}
    with db:
        for title,source,url,stamp in articles:
            story = normalize(title)
            if story in known:
                continue
            symbol = match(title,index)
            if not symbol:
                continue
            label,value = score(title)
            db.execute("INSERT OR IGNORE INTO headlines VALUES(?,?,?,?,?,?,?,?,?)",
                       (story,symbol,title,source,url,stamp,label,value,REVISION))
            known.add(story)
        db.execute("DELETE FROM headlines WHERE published<?",(now-30*86400,))


def refresh(folder,listings):
    now=int(time.time())
    with closing(database(folder)) as db:
        last=db.execute("SELECT checked FROM refresh WHERE id=1").fetchone()
        if last and now-last[0]<1800:
            return
        articles=[]
        count=0
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs={name:pool.submit(download,url,2500000) for name,url in FEEDS.items()}
            for name,job in jobs.items():
                try:
                    batch=list(parse(job.result(),name,now))
                    if batch:
                        count+=1
                        articles.extend(batch)
                except Exception as exc:
                    logging.warning("Feed unavailable %s (%s)",name,type(exc).__name__)
        if articles:
            ingest(db,articles,aliases(listings),classifier(folder/"ai"),now)
            with db:
                db.execute("INSERT OR REPLACE INTO refresh VALUES(1,?,?)",(now,count))


def rankings(folder,listings,now):
    if not (folder/"news.sqlite3").exists():
        return {"rows":[]}
    grouped=defaultdict(list)
    with closing(database(folder)) as db:
        last=db.execute("SELECT checked,feeds FROM refresh WHERE id=1").fetchone()
        for symbol,title,source,url,stamp,label,value in db.execute(
            "SELECT symbol,title,source,url,published,label,sentiment FROM headlines WHERE published BETWEEN ? AND ? AND revision=? ORDER BY published DESC",
            (now-WINDOW,now,REVISION)):
            grouped[symbol].append(dict(title=title,source=source,url=url,time=stamp,label=label,value=value))
    rows=[]
    for listing in listings:
        stories=grouped.get(listing["symbol"])
        if not stories:
            continue
        weights=[2**((a["time"]-now)/86400) for a in stories]
        score=100*sum(w*a["value"] for w,a in zip(weights,stories))/(1+sum(weights))
        rows.append(dict(listing,score=round(score,1),articles=stories))
    rows.sort(key=lambda r:(-r["score"],-len(r["articles"]),r["symbol"],r["exchange"]))
    return dict(rows=rows,checked=last[0] if last else None,feeds=last[1] if last else 0)


def run(folder,listings):
    while True:
        try:
            refresh(folder,listings)
        except Exception:
            logging.exception("News refresh unavailable")
        time.sleep(300)
