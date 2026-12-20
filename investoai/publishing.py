"""Optional advertising. No third-party scripts on the dashboard or utility pages."""
import os
import re
import secrets


def client():
    value = os.getenv("ADSENSE_PUBLISHER_ID", "")
    return value if re.fullmatch(r"ca-pub-[0-9]{16}", value) and len(set(value[7:])) > 1 and value[7:] != "1234567890123456" else ""


def seller():
    # Only serve the owner's exact, single direct AdSense record.
    line = os.getenv("ADSENSE_ADS_TXT", "")
    fields = [part.strip() for part in line.split(",")]
    if client() and line.isprintable() and fields == [
            "google.com", client()[3:], "DIRECT", "f08c47fec0942fa0"]:
        return line + "\n"
    return ""


def placement():
    slot = os.getenv("ADSENSE_ARTICLE_SLOT", "")
    group = os.getenv("COOKIEBOT_ID", "")
    if not (seller() and re.fullmatch("[0-9]{10}", slot) and
            re.fullmatch("[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}", group)):
        return "", "", ""
    nonce = secrets.token_urlsafe(24)
    # Only article responses get the third-party policy. Google uses dynamically
    # loaded scripts, so trust the per-response nonce rather than a script host list.
    policy = (f"default-src 'self'; script-src 'nonce-{nonce}' 'strict-dynamic'; "
              "base-uri 'none'; object-src 'none'; frame-ancestors 'none'; "
              "style-src 'self' 'unsafe-inline'; "
              "img-src 'self' data: https://*.cookiebot.com https://*.cookiebot.eu "
              "https://*.googlesyndication.com https://*.doubleclick.net https://*.google.com; "
              "connect-src 'self' https://*.cookiebot.com https://*.cookiebot.eu "
              "https://*.googlesyndication.com https://*.doubleclick.net https://*.google.com; "
              "frame-src https://*.cookiebot.com https://*.cookiebot.eu "
              "https://*.googlesyndication.com https://*.doubleclick.net https://*.google.com")
    scripts = f"""<script nonce="{nonce}" defer data-count src="/visits.js"></script>
    <script nonce="{nonce}" defer src="/consent.js"></script>
    <script nonce="{nonce}" defer id="Cookiebot" src="https://consent.cookiebot.com/uc.js"
      data-cbid="{group}" data-framework="TCF"></script>"""
    unit = f"""<section hidden id="advert" aria-label="Advertisement"><small>Advertisement</small>
      <ins class="adsbygoogle" data-ad-client="{client()}" data-ad-slot="{slot}"
        data-ad-format="auto" data-full-width-responsive="true"></ins></section>
      <button hidden id="choices">Change advertising consent</button>"""
    return scripts, unit, policy
