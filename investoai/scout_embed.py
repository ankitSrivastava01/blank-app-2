"""Serve the same screen through Render services still launching Streamlit."""

import base64
import hashlib
import json
import accounts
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


def document(result):
    html = (PUBLIC / "index.html").read_text(encoding="utf-8")
    css = (PUBLIC / "style.css").read_text(encoding="utf-8")
    js = (PUBLIC / "app.mjs").read_text(encoding="utf-8")
    js += (PUBLIC / "embed.mjs").read_text(encoding="utf-8")
    # Keep all provider text inside the JSON element, including closing tags.
    data = json.dumps(result, allow_nan=False).replace("<", r"\u003c")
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
    page = document(snapshot()) + f"<!--snapshot {st.session_state.get('version', 0)}-->"
    if hasattr(st, "iframe"):
        st.iframe(page, height="content")
    else:
        import streamlit.components.v1 as components
        components.html(page, height=960, scrolling=True)
