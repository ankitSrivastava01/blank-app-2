// Default deny everywhere, including when the CMP fails to respond.
(() => {
  const advert = document.getElementById('advert')
  const choices = document.getElementById('choices')
  const nonce = document.currentScript.nonce
  let subscribed = false
  let lastTC
  let loaded = false
  let permitted = false

  function update(allowed) {
    permitted = Boolean(allowed && !navigator.globalPrivacyControl)
    if (!permitted) {
      advert.hidden = true
      if (loaded) {
        loaded = false
        location.reload() // Discard third-party runtime when consent is withdrawn.
      }
      return
    }
    if (loaded) return
    loaded = true
    const tag = document.createElement('script')
    tag.nonce = nonce
    tag.async = true
    tag.crossOrigin = 'anonymous'
    tag.src = 'https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=' +
      advert.querySelector('ins').dataset.adClient
    tag.onload = () => {
      if (!permitted) return
      advert.hidden = false
      ;(window.adsbygoogle = window.adsbygoogle || []).push({})
    }
    document.head.append(tag)
  }

  function ready() {
    const cmp = window.Cookiebot
    if (!cmp) return
    choices.hidden = false
    choices.onclick = () => cmp.renew()
    const optedIn = () => cmp.hasResponse && cmp.consent?.marketing === true &&
      cmp.consent?.method === 'explicit'
    function check(tc) {
      if (!optedIn() || !tc) return update(false)
      const google = tc.vendor?.consents?.[755]
      const purposes = [1, 2, 3, 4, 7, 9, 10].every(id => tc.purpose?.consents?.[id])
      update(tc.gdprApplies === false ||
        (tc.gdprApplies === true && tc.tcString && google && purposes))
    }
    check(lastTC)
    if (subscribed || typeof window.__tcfapi !== 'function') return
    subscribed = true
    window.__tcfapi('addEventListener', 2, (tc, ok) => {
      if (!ok || !tc || tc.cmpStatus !== 'loaded') {
        lastTC = undefined
        return update(false)
      }
      if (!['tcloaded', 'useractioncomplete'].includes(tc.eventStatus)) return
      lastTC = tc
      check(tc)
    })
  }
  window.addEventListener('CookiebotOnConsentReady', ready)
  window.addEventListener('CookiebotOnAccept', ready)
  window.addEventListener('CookiebotOnDecline', () => update(false))
  ready()
})()
