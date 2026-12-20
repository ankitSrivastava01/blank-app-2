// Store only today's IST day number in this tab. No identifier leaves the browser.
async function recordVisit(send) {
  if (navigator.globalPrivacyControl || navigator.doNotTrack === '1') return
  const key = 'investo-visit-day'
  const day = String(Math.floor((Date.now() / 1000 + 19800) / 86400))
  try {
    if (sessionStorage.getItem(key) === day) return
    sessionStorage.setItem(key, day)
    try {
      const reply = await send()
      if (!reply?.ok) sessionStorage.removeItem(key)
    } catch {
      sessionStorage.removeItem(key)
    }
  } catch {
    // Storage disabled. Skip counting so reloads do not inflate the total.
  }
}

if (document.currentScript?.hasAttribute('data-count')) {
  recordVisit(async () => {
    const response = await fetch('/api/account', {
      method: 'POST', credentials: 'omit', referrerPolicy: 'no-referrer', keepalive: true,
      headers: {'X-Investo': '1', 'Content-Type': 'application/json'},
      body: JSON.stringify({action: 'visit'})
    })
    return response.json()
  })
}
