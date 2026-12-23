"""Server-rendered public library and discovery documents for the WSGI site."""
import os
import re
from html import escape
from pathlib import Path

from guides import GUIDES
import publishing

ORIGIN = "https://www.investoai.in"
PUBLIC = Path(__file__).parent / "public"
EMAIL = "ankits.0963@gmail.com"
CONTACT = f'<a href="mailto:{EMAIL}">{EMAIL}</a>'
LINKS = {
    "/": "Stocks", "/learn": "Learn", "/calculators/sip": "SIP calculator",
    "/calculators/cagr": "CAGR calculator", "/ranking-methodology": "Ranking methodology",
    "/about": "About", "/contact": "Contact", "/privacy-policy": "Privacy policy",
    "/terms-of-use": "Terms of use", "/financial-disclaimer": "Financial disclaimer",
}
PATHS = [*LINKS, *("/learn/" + slug for slug in GUIDES)]
POLICY = ("default-src 'self'; object-src 'none'; base-uri 'none'; frame-ancestors 'none'; "
          "form-action 'self'; script-src 'self'; style-src 'self'")
INFO = {
    "/about": ("About InvestoAI",
        "Explore how InvestoAI helps readers compare Indian equities and understand the limits of financial screens.",
        """<h2>Where to start</h2><p>InvestoAI brings together three questions about Indian shares. Has the price recently recovered? Are sales and profits growing? What tone do recent headlines take? The answers can disagree. Open the individual screens and check the dates before comparing companies.</p>
        <p>Use the <a href="/ranking-methodology">ranking methodology</a> to reproduce a score, or work through a fictional company in the <a href="/learn">learning library</a>. Accounts are optional. We do not execute trades or take custody of funds.</p>
        <h2>Corrections</h2><p>Contact <a href="/contact">Ankit Srivastava</a> with a listing, date and supporting evidence if something looks wrong. Linked publishers are responsible for their own reporting.</p>"""),
    "/contact": ("Contact InvestoAI",
        "Send a correction, report a technical issue or ask about your account and personal data.",
        f"""<h2>Write to Ankit Srivastava</h2><p>{CONTACT}</p>
        <p>For a ranking correction, include the company, exchange, session date and a link to the relevant filing. For a technical problem, tell us which page you opened, your device and what happened.</p>
        <h2>Privacy requests</h2><p>Write from the address associated with your account to request access, correction or deletion. Never include passwords, verification codes, trading credentials, bank details or identity documents. This inbox does not accept trade instructions.</p>"""),
    "/privacy-policy": ("Privacy policy",
        "How InvestoAI handles accounts, browser storage, activity, email verification, advertising and privacy requests.",
        f"""<h2>Reading and calculating</h2><p>Public pages need no login. Our calculator scripts run in your browser. The WSGI app does not send calculator inputs to our server or use a third-party analytics service. We estimate visits by storing the current Indian calendar day in tab session storage. The visit counter stores only daily totals, without account IDs, page URLs or visitor identifiers. It skips browsers that disable storage or signal Global Privacy Control or Do Not Track. Hosting infrastructure may process IP addresses, browser details and requested URLs in access logs. Following an external link takes you to another provider.</p>
        <h2>Cookies and browser storage</h2><p>The dashboard checks your session when it opens. When you sign in, the WSGI service sets an HttpOnly session cookie called __Host-investo over HTTPS on Render or investo on local HTTP. It expires within eight hours. Signing out ends the session. We store a hash of the session token on the server.</p>
        <p>Watchlists use local storage keyed by guest or account and remain on the device after sign-out. Clear site data to remove them on shared devices. The Streamlit version uses its own session and may use security cookies. It temporarily saves search, filter and scroll state in session storage for manual refreshes.</p>
        <h2>Accounts and activity</h2><p>We store your account ID, name, email, creation date and salted password hash in a private database. Resend receives your email address and a verification or recovery code to deliver that message. Codes are stored as hashes and expire after ten minutes. We use hashed client addresses and email identifiers to limit requests over 15-minute windows. Expired entries may remain until a later cleanup.</p>
        <p>The latest 100 events per account can include sign-ins, resets, profile updates, tab selections, refreshes and bookmark actions with timestamps. The activity table excludes searches and stock symbols. When price history is enabled, the selected ticker and exchange go to the server to retrieve the chart. Account holders can see their own events. Authorized admins can see names, addresses and recent activity. Account records have no automatic deletion date.</p>
        <h2>Advertising choices</h2><p>When advertising is configured, Cookiebot manages consent on Learn articles and may store your choice in a cookie. The site requests Google AdSense ads only after explicit marketing consent and applicable consent checks. Google and its partners may use cookies, IP addresses and device identifiers for personalised advertising, measurement and fraud prevention, including based on previous visits to this and other sites. Declining leaves the article available.</p>
        <p>Use Change advertising consent on a participating article to revisit your choices. See <a href="https://policies.google.com/technologies/partner-sites">how Google uses partner data</a> or manage personalisation in <a href="https://myadcenter.google.com/">My Ad Center</a>. For privacy requests email {CONTACT}.</p>"""),
    "/terms-of-use": ("Terms of use",
        "Rules for using InvestoAI research tools, accounts, third-party material and linked sources.",
        """<h2>Use of the service</h2><p>Use the screens and educational material for research. Verify any decision independently. Data, features and availability can change, and estimates can be wrong. Read the <a href="/financial-disclaimer">financial disclaimer</a> before relying on a calculation.</p>
        <h2>Accounts and access</h2><p>Use an email address you control. Keep credentials private and report suspected misuse. Do not interfere with other users, bypass access controls, automate abusive requests or attempt to access private data.</p>
        <h2>Content and third parties</h2><p>Exchange data, company disclosures and linked reporting may be subject to separate rights. Access here does not grant permission to redistribute them. Obtain any required permissions before republishing. Third-party destinations have their own terms and privacy practices.</p>"""),
    "/financial-disclaimer": ("Financial disclaimer",
        "Understand the risks of investing and the limitations of historical scores, projected returns and modelled sentiment.",
        """<h2>Research has limits</h2><p>InvestoAI does not assess your financial situation, time horizon, objectives or capacity for loss. A ranking, headline label or calculator result is not a recommendation to buy, sell or hold any security. Investments can lose value, including the entire amount invested.</p>
        <p>Delayed closes can differ from executable prices. Unadjusted returns may reflect splits or other corporate actions. Growth periods can differ and a model can misread headlines. A high composite score may use only two inputs.</p>
        <h2>Check before acting</h2><p>Read issuer disclosures and check prices with an authorised source. Consider costs, tax and liquidity. Seek appropriate professional advice for your circumstances. Historical performance and calculator assumptions do not guarantee future returns.</p>"""),
}


def links(paths):
    return "".join(f'<a href="{path}">{LINKS[path]}</a>' for path in paths)


def navigation():
    return f'<nav class="library-links" aria-label="Research and education">{links(list(LINKS)[:5])}</nav>'


def footer():
    return f"""<footer class="library-footer"><strong>InvestoAI</strong>
    <p>For research only. A low share price does not establish value. Investments can lose money.</p>
    <nav class="library-links" aria-label="All public sections">{links(LINKS)}</nav></footer>"""


def calculator(sip):
    if sip:
        title = "SIP calculator"
        description = "Estimate a monthly systematic investment plan and separate your contributions from projected gains or losses."
        fields = [("Monthly contribution (₹)", 5000, 1, 100000000, "0.01"),
                  ("Assumed annual return (%)", 8, -99, 100, "0.01"),
                  ("Years", 10, 1, 60, "1")]
        method = """<h2>How the projection works</h2><p>Each equal contribution arrives at the end of the month. For an effective annual return r expressed as a decimal, the monthly rate i is (1 + r)<sup>1/12</sup> − 1. Multiply the contribution by ((1 + i)<sup>months</sup> − 1) / i. At zero return, simply add the payments.</p>
        <p>For example, ₹5,000 a month for ten years contributes ₹6,00,000. A negative return can leave less than that. A real fund changes price between payments, so two funds with the same annualised return can give different SIP outcomes.</p>
        <p>Compare timing and rate conventions when using other tools such as the <a href="https://investor.sebi.gov.in/calculators/sip_calculator.html">SEBI Investor SIP calculator</a>.</p>"""
    else:
        title = "CAGR calculator"
        description = "Find the compound annual growth rate between two values for an investment without intervening cash flows."
        fields = [("Starting value (₹)", 100000, 0.01, 1000000000000, "0.01"),
                  ("Ending value (₹)", 121000, 0, 1000000000000, "0.01"),
                  ("Years held", 2, 0.25, 100, "0.01")]
        method = """<h2>How to read CAGR</h2><p>Divide ending value by starting value, raise the result to the power of 1 divided by years held, then subtract one. Multiply by 100 to express the answer as a percentage.</p>
        <p>₹1,00,000 growing to ₹1,21,000 in two years gives 10% a year. The path might include a large loss in year one. CAGR hides that path. A zero ending value represents a complete loss.</p>
        <p>Use comparable values including reinvested distributions. If you added or withdrew money during the period, consider a dated cash-flow calculation such as XIRR instead.</p>"""
    inputs = "".join(f'<label>{label}<input type="number" required min="{low}" max="{high}" '
                     f'step="{step}" value="{value}"></label>' for label,value,low,high,step in fields)
    kind = "sip" if sip else "cagr"
    return title, description, f"""<form id="calculator" data-kind="{kind}">
        {inputs}<button disabled>Calculate</button><output aria-live="polite"></output></form>
        <noscript>Enable JavaScript for interactive calculations or use the formula below.</noscript>
        <aside>Illustration only. Projections are not guaranteed. The calculation makes no separate adjustment for fees, tax or inflation.</aside>
        {method}<p><a href="/learn/investment-risk">Learn how losses affect withdrawals</a></p>"""


def content(path):
    if path in INFO:
        return INFO[path]
    if path == "/ranking-methodology":
        template = (PUBLIC / "index.html").read_text(encoding="utf-8")
        formula = template.split("<h2>Ranking formula</h2>")[1].split("</dialog>")[0]
        return ("Ranking methodology", "How InvestoAI scores NSE and BSE listings using recovery, growth and headline sentiment.",
                """<h2>Check the inputs first</h2><p>Recovery uses saved NSE and BSE Bhavcopy reports or dated screener returns when available. Growth uses BharatStock screener snapshots. News inputs include English headlines from Economic Times, Mint and Google News RSS. Follow the linked publisher to check context. Local examples labelled demo are fictional.</p>
                <aside>A recovery score of 80 and growth score of 60 average to 70. If a news sentiment of −20 is also available it contributes 40, bringing the average to 60. These are example scores, not return percentages.</aside>
                <h2>Rules and tie breaks</h2>""" + formula)
    if path.startswith("/calculators/"):
        return calculator(path.endswith("/sip"))
    if path == "/learn":
        cards = "".join(f'<a href="/learn/{slug}"><strong>{title}</strong><span>{intro}</span></a>'
                        for slug,(title,intro,_,_) in GUIDES.items())
        return ("Learn to read the numbers", "Practice screening, valuation and risk analysis with fictional examples in Indian rupees.",
                f'<div class="lesson-grid">{cards}</div>')
    title, intro, (source, url), body = GUIDES[path.split("/")[-1]]
    byline = escape(os.getenv("INVESTO_ARTICLE_AUTHOR", "Ankit Srivastava").strip())
    credit = f"By {byline}" if byline else "InvestoAI"
    return title, intro, f"""<p class="credit">{credit} · Editorial contact <a href="/contact">Ankit Srivastava</a> · Illustrative examples</p>
        {body}<h2>Further reading</h2><p><a href="{url}">{source}</a></p>
        <p><a href="/learn">All learning guides</a></p>"""


def render(path):
    scripts = unit = ""
    policy = POLICY
    if path == "/":
        page = (PUBLIC / "index.html").read_text(encoding="utf-8")
        intro = "Research NSE and BSE shares with dated recovery rankings, business growth comparisons and news sentiment."
        page = page.replace("<!--library-->", navigation()).replace("<!--site-footer-->", footer())
        policy = ""  # Dashboard and Streamlit use the existing meta CSP.
    else:
        title, intro, body = content(path)
        if path.startswith("/learn/"):
            scripts, unit, custom = publishing.placement()
            policy = custom or policy
        elif path.startswith("/calculators/"):
            scripts = '<script type="module" src="/calculator.mjs"></script>'
        page = f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
        <meta name="viewport" content="width=device-width,initial-scale=1">
        <title>{escape(title)} · InvestoAI</title>{scripts}</head>
        <body class="library"><header><a href="/">InvestoAI</a>{navigation()}</header>
        <main><article><h1>{escape(title)}</h1><p class="intro">{escape(intro)}</p>
        {body}</article>{unit}</main>{footer()}</body></html>"""
    meta = f"""<link rel="canonical" href="{ORIGIN}{path}">
    <meta name="description" content="{escape(intro)}">
    <link rel="stylesheet" href="/library.css">"""
    publisher = publishing.client()
    if path == "/" and publisher:
        meta += f'<meta name="google-adsense-account" content="{publisher}">'
    verification = os.getenv("GOOGLE_SITE_VERIFICATION", "").strip()
    if path == "/" and re.fullmatch(r"[A-Za-z0-9_-]{10,256}", verification):
        meta += f'<meta name="google-site-verification" content="{verification}">'
    if not unit:
        meta += '<script defer data-count src="/visits.js"></script>'
    return page.replace("</head>", meta + "</head>"), policy


def resource(path):
    if path in PATHS:
        html, policy = render(path)
        return "text/html", html, policy
    if path == "/robots.txt":
        return "text/plain", f"User-agent: *\nDisallow: /api/\nSitemap: {ORIGIN}/sitemap.xml\n", ""
    if path == "/sitemap.xml":
        entries = "".join(f"<url><loc>{ORIGIN}{url}</loc></url>" for url in PATHS)
        return "application/xml", f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{entries}</urlset>', ""
    if path == "/ads.txt" and publishing.seller():
        return "text/plain", publishing.seller(), ""
    return None
