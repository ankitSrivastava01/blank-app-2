import assert from 'node:assert/strict'
import {readFileSync} from 'node:fs'
import test from 'node:test'
import vm from 'node:vm'
import {sip, cagr} from './public/calculator.mjs'

test('end-of-month contributions match a monthly ledger', () => {
  for (const rate of [0, 8, -12, 0.01]) {
    let total = 0
    for (let i = 0; i < 120; i++) total = total * (1 + rate / 100) ** (1 / 12) + 5000
    assert.ok(Math.abs(total - sip(5000, rate, 10)) < 0.001)
  }
  assert.throws(() => sip(1, -100, 10))
  assert.throws(() => sip(1, 4, 0))
})

test('CAGR handles gains, losses, partial years and invalid bases', () => {
  assert.ok(Math.abs(cagr(100, 121, 2) - 10) < 1e-9)
  assert.ok(Math.abs(cagr(100, 90, 0.5) + 19) < 1e-9)
  assert.equal(cagr(100, 0, 3), -100)
  assert.throws(() => cagr(0, 50, 1))
  assert.throws(() => cagr(1, 1, 0))
})

function consent() {
  const scripts = [], events = {}
  const advert = {hidden:true, querySelector:()=>({dataset:{adClient:'test'}})}
  const window = {
    Cookiebot:{hasResponse:true, consent:{marketing:true,method:'explicit'}},
    addEventListener:(name, cb)=>{events[name]=cb},
    __tcfapi:(name, version, cb)=>{events.tcf=cb}
  }
  const document = {
    currentScript:{nonce:'test-nonce'}, createElement:()=>({}),
    getElementById:id=>id==='advert'?advert:{}, head:{append:tag=>scripts.push(tag)}
  }
  const navigator = {}
  const location = {reload:()=>{location.reloaded=true}}
  vm.runInNewContext(readFileSync(new URL('public/consent.js', import.meta.url),'utf8'),
    {window,document,navigator,location})
  return {events,scripts,window,navigator,location,advert}
}

test('no requests before explicit permission and a valid CMP response', () => {
  const {events,scripts,window,navigator,location,advert} = consent()
  const tc = {cmpStatus:'loaded', eventStatus:'tcloaded', gdprApplies:true, tcString:'example'}
  events.tcf(tc,false)
  events.tcf(tc,true)
  assert.equal(scripts.length,0)
  tc.vendor={consents:{755:true}}
  tc.purpose={consents:{1:true,2:true,3:true,4:true,7:true,9:true,10:true}}
  navigator.globalPrivacyControl=true
  events.tcf(tc,true)
  navigator.globalPrivacyControl=false
  window.Cookiebot.consent.marketing=false
  events.tcf(tc,true)
  assert.equal(scripts.length,0)
  window.Cookiebot.consent.marketing=true
  events.tcf(tc,true)
  events.tcf(tc,true)
  assert.equal(scripts.length,1)
  assert.equal(scripts[0].nonce,'test-nonce')
  scripts[0].onload()
  assert.equal(advert.hidden,false)
  events.CookiebotOnDecline()
  assert.equal(advert.hidden,true)
  assert.ok(location.reloaded)
})

test('visit counter skips repeat views, privacy signals and retries a failed write', async () => {
  const store = new Map()
  const sessionStorage = {
    getItem: key => store.get(key),
    setItem: (key, value) => store.set(key, value),
    removeItem: key => store.delete(key)
  }
  const navigator = {globalPrivacyControl:true}
  const record = vm.runInNewContext(
    readFileSync(new URL('public/visits.js', import.meta.url),'utf8') + '\nrecordVisit',
    {navigator, sessionStorage, document:{}}
  )
  let attempts = 0
  const send = () => ({ok:++attempts > 1})
  await record(send)
  assert.equal(attempts, 0)
  navigator.globalPrivacyControl = false
  await record(send)
  await record(send)
  await record(send)
  assert.equal(attempts, 2)
  assert.equal(store.size, 1)
})
