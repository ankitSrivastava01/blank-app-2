# Public site review

The public routes use the existing Gunicorn WSGI entry point in the root Render Blueprint. A service still running the Streamlit compatibility launcher can show the dashboard only. Check the actual start command before release. No deployment or account settings are changed by this branch.

## Before publishing

- Review all six guides and examples at /learn. The owner supplied Ankit Srivastava as the public contact. Confirm actual authorship before setting optional INVESTO_ARTICLE_AUTHOR for all six guides. Leave it unset for an editorial contact credit only. No credentials or regulatory status are assumed.
- Check that the public inbox works. Confirm the legal operator, postal contact, applicable jurisdiction, privacy request process, retention and hosting logs. Add any required business or regulatory disclosures after review. The privacy and terms pages describe the current implementation and require owner review.
- Verify licences and permitted attribution for the BharatStock rankings, NSE and BSE reports, model and RSS sources. Keep INVESTO_PRICE_DISPLAY disabled on shared services unless raw display rights have been obtained. Advertising consent does not grant market data rights.
- Verify HTTPS and the canonical host https://www.investoai.in. Confirm the apex redirects to the public site including /ads.txt. Update ORIGIN in pages.py if the canonical changes. After an approved release, verify the domain via [Search Console](https://search.google.com/search-console) and inspect /sitemap.xml, /robots.txt and the rendered article pages.
- Keep the persistent account volume and existing email secrets configured as described in [the service guide](README.md).

## Optional ads

All settings are server environment variables. Leave them unset for an ad-free site. The publisher and slot identifiers become public in eligible HTML. Never supply account passwords or API keys as identifiers.

| Variable | Owner input |
| --- | --- |
| ADSENSE_PUBLISHER_ID | AdSense client ID including ca-pub- and 16 digits |
| ADSENSE_ADS_TXT | Exact single Google DIRECT record copied from the owner's AdSense account, with the matching pub- identifier |
| ADSENSE_ARTICLE_SLOT | Ten-digit manual responsive display unit ID |
| COOKIEBOT_ID | Lowercase domain group UUID for the registered production host |

The seller file returns 404 until a matching record is supplied. Multiple networks, resellers and additional lines need separate review. All four settings are required for the script integration. Use [Google's site connection options](https://support.google.com/adsense/answer/7584263) such as ads.txt verification when available. Do not inject sitewide ad code or enable Auto ads. Those could introduce placements outside the designated article slot.

Confirm current [Google CMP certification and regional requirements](https://support.google.com/adsense/answer/13554116) for the chosen provider. Configure [Cookiebot TCF](https://support.cookiebot.com/hc/en-us/articles/360007652694-Cookiebot-CMP-and-the-Transparency-and-Consent-Framework-TCF) with explicit consent worldwide, Google as a vendor, accessible rejection and withdrawal, and applicable regional disclosures. Review other jurisdictional requirements separately. When GDPR applies the integration conservatively requires Google vendor 755 consent and consent for purposes 1, 2, 3, 4, 7, 9 and 10. Configure the CMP accordingly. It does not assume legitimate interest. Unknown scope, absent consent or Global Privacy Control suppresses ad requests.

Before enabling production ads, test on an authorised staging host. Inspect network traffic before consent, after acceptance, after rejection and after withdrawal. Test slow or blocked CMP scripts. Review console violations and actual ad rendering on mobile and desktop without clicking ads. Only article responses with complete configuration use a fresh script nonce and strict-dynamic. The resource restrictions are deliberately narrower than Google's example. Test with real provider settings before release and investigate any blocked resources individually. Recheck provider disclosures and consent choices after vendor changes.

## Verification

Run from the repository root.

```sh
python -B -m unittest discover -s investoai
node --test investoai/test_browser.mjs
node --check investoai/public/app.mjs
node --check investoai/public/embed.mjs
```

Public content does not depend on the market database. Test it with JavaScript disabled too. Check the date and attribution for each screen separately. Simulated consent tests do not verify live CMP delivery or approval.

## References

- [AdSense strict CSP guidance](https://support.google.com/adsense/answer/16283098)
- [AdSense ads.txt guide](https://support.google.com/adsense/answer/12171612)
- [TCF publisher integration](https://support.google.com/adsense/answer/9804260)
- [Ad placement](https://support.google.com/adsense/answer/1346295) and [required privacy disclosures](https://support.google.com/adsense/answer/1348695)
- [Publisher policies](https://support.google.com/publisherpolicies/answer/48182)

Google evaluates the site independently. These changes do not guarantee acceptance.
