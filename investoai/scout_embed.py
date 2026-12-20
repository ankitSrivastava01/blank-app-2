"""Serve the same screen through Render services still launching Streamlit."""

import base64
import hashlib
import json
import accounts
import pages
from server import PUBLIC, price_history, snapshot, storage


def account_bridge(st):
    # Keep the token in the server session. Only pass transient requests and replies.
    bridge = st.components.v2.component("investo_account", js="""
    export default function({data,setTriggerValue}) {
      window.investoRequest = request => setTriggerValue("request",request)
      if(data) window.dispatchEvent(new CustomEvent("investoReply",{detail:data}))
      return () => { delete window.investoRequest }
    }
    """)

    @st.fragment
    def connect():
        state = st.session_state
        result = bridge(key="investo", data=state.pop("reply", None),
                        on_request_change=lambda: None)
        if result.request:
            request = result.request
            if not isinstance(request, dict) or not isinstance(request.get("id"), str):
                return
            if request.get("action") == "navigate":
                path = request.get("path")
                if path in pages.PATHS:
                    st.query_params.from_dict({"page": path[1:]} if path != "/" else {})
                    st.rerun()
                return
            if request.get("action") == "refresh":
                state.version = state.get("version", 0) + 1
                st.rerun()
            if request.get("action") == "history":
                reply = price_history(request)
            else:
                reply, state.token = accounts.dispatch(storage(), state.get("token", ""),
                                                       request, st.context.ip_address or "unknown")
            state.reply = dict(reply, requestId=request["id"])
            st.rerun(scope="fragment")

    connect()


NAVIGATE = """
document.addEventListener('click', event => {
  const link = event.target.closest('a[data-page]')
  if (!link || !window.parent.investoRequest || event.ctrlKey || event.metaKey) return
  event.preventDefault()
  window.parent.investoRequest({action:'navigate', path:link.dataset.page, id:String(Date.now())})
})
"""


def public_links(html):
    # Streamlit owns its HTTP routes. Keep its in-app links separate from WSGI URLs.
    for path in pages.PATHS:
        url = "/?page=" + path[1:] if path != "/" else "/"
        html = html.replace(f'href="{path}"', f'data-page="{path}" target="_blank" rel="noopener" href="{url}"')
    return html.replace('href="https://', 'target="_blank" rel="noopener" href="https://')


def public_document(path):
    title, intro, body = pages.content(path)
    css = (PUBLIC / "library.css").read_text(encoding="utf-8")
    js = (PUBLIC / "calculator.mjs").read_text(encoding="utf-8") if path.startswith("/calculators/") else ""
    js += """
const iframe = window.frameElement
if (iframe) {
  const resize = () => iframe.style.height = Math.ceil(document.body.getBoundingClientRect().height) + 'px'
  new ResizeObserver(resize).observe(document.body)
  resize()
}
"""
    js += NAVIGATE
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    return public_links(f"""<!doctype html><html lang="en"><head><meta charset="utf-8">
        <meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'sha256-{digest}'; style-src 'unsafe-inline'; base-uri 'none'">
        <style>{css}</style></head><body class="library">
        <header><a href="/">InvestoAI</a>{pages.navigation()}</header>
        <main><article><h1>{title}</h1><p class="intro">{intro}</p>{body}</article></main>
        {pages.footer()}<script type="module">{js}</script></body></html>""")


def document(result):
    html = (PUBLIC / "index.html").read_text(encoding="utf-8")
    css = (PUBLIC / "style.css").read_text(encoding="utf-8")
    css += (PUBLIC / "library.css").read_text(encoding="utf-8")
    html = public_links(html.replace("<!--library-->", pages.navigation()).replace("<!--site-footer-->", pages.footer()))
    js = (PUBLIC / "app.mjs").read_text(encoding="utf-8")
    js += (PUBLIC / "embed.mjs").read_text(encoding="utf-8")
    js += "\n" + (PUBLIC / "visits.js").read_text(encoding="utf-8")
    js += "\nrecordVisit(() => accountRequest('visit'))"
    # Keep all provider text inside the JSON element, including closing tags.
    data = json.dumps(result, allow_nan=False).replace("<", r"\u003c")
    js += NAVIGATE
    digest = base64.b64encode(hashlib.sha256(js.encode()).digest()).decode()
    html = html.replace("default-src 'self';", f"default-src 'none'; script-src 'sha256-{digest}';")
    html = html.replace('<link rel="stylesheet" href="style.css">', f"<style>{css}</style>")
    return html.replace('<script type="module" src="app.mjs"></script>',
                        f'<script id="snapshot" type="application/json">{data}</script>'
                        f'<script type="module">{js}</script>')


def show():
    import streamlit as st

    st.set_page_config(page_title="InvestoAI · Top Stocks and Growth Stocks", layout="wide")
    st.markdown("""<style>header[data-testid="stHeader"]{display:none}
        .block-container{padding:0;max-width:none}
        .stVerticalBlock{gap:0}
        iframe{min-height:100vh}
        #investo-print{display:none}
        @media print {
            body:has(#investo-print)>*:not(#investo-print){display:none!important}
            html,body{height:auto!important;overflow:visible!important;background:white!important}
            #investo-print{display:block}
        }</style>""", unsafe_allow_html=True)

    account_bridge(st)
    path = "/" + st.query_params.get("page", "")
    if path in pages.PATHS and path != "/":
        page = public_document(path)
    else:
        page = document(snapshot()) + f"<!--snapshot {st.session_state.get('version', 0)}-->"
    if hasattr(st, "iframe"):
        st.iframe(page, height="content")
    else:
        import streamlit.components.v1 as components
        components.html(page, height=960, scrolling=True)
