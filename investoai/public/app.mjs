
const $=id=>document.getElementById(id)
const esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
let data=null, overview=true, recovery=false, screen=null, saved=false, penny=false, stars=new Set()
let browsing=false,news=false,page=0
const pageSize=50
function populateIndustries(){
  const select=$('industry'), current=select.value
  select.replaceChildren(new Option(screen.rows.some(r=>r.industry)?'All industries':'All sectors',''))
  for(const field of ['industry','sector']){
    const values=[...new Set(screen.rows.map(row=>row[field]).filter(Boolean))].sort()
    if(!values.length || (field==='sector'&&screen.rows.every(r=>r.industry===r.sector)))continue
    const group=document.createElement('optgroup')
    group.label=field==='industry'?'Industries':'Sectors'
    for(const value of values)group.append(new Option(value,field+':'+value))
    select.append(group)
  }
  select.value=current
  if(select.selectedIndex<0)select.selectedIndex=0
}
const storageKey=()=>(screen.demo?'growth-demo':'growth-nse')+(member?'-'+member.id:'')
const listingKey=row=>row.exchange==='BSE'?'BSE:'+row.symbol:row.symbol
function combine(results){
  const listings=new Map()
  for(const [field,rows] of [['recovery',results.recovery?.rows||[]],['growth',results.rows],['news',results.news?.rows||[]]]){
    rows.forEach((row,i)=>{
      const key=listingKey(row)
      if(!listings.has(key))listings.set(key,{...row,parts:{}})
      const item=listings.get(key)
      if(item.sector==='Sector unavailable'&&row.sector)item.sector=row.sector
      if(field==='growth'&&results.date>results.recovery?.date)item.category=row.category
      item.parts[field]=field==='recovery'?100*(1-i/Math.max(rows.length-1,1)):field==='news'?(row.score+100)/2:row.score
    })
  }
  return [...listings.values()].flatMap(item=>{
    const values=Object.values(item.parts)
    if(values.length<2)return []
    return [{...item,signals:values.length,combined:Math.round(10*values.reduce((a,b)=>a+b,0)/values.length)/10}]
  }).sort((a,b)=>b.combined-a.combined||b.signals-a.signals||a.symbol.localeCompare(b.symbol)||listingKey(a).localeCompare(listingKey(b)))
    .map((row,i)=>({...row,overall:i+1}))
}
function breakdown(row){
  return ['recovery','growth','news'].map(key=>{
    const value=row.parts[key]
    return `<span class="part ${key}" data-label="${key}">${value==null?'—':value.toFixed(1)}</span>`
  }).join('')+`<strong class="combined">${row.combined.toFixed(1)}</strong>`
}
const colors=['#cdebdc','#dbe8ff','#f9e2cf','#e9e2fa','#f8edbe','#d5edef']
function stock(row,rank,basis){
  const on=stars.has(listingKey(row))
  const chart=data.price_view && (!data.demo || browsing || news || basis==='news')
  const company=chart?`<button type="button" class="openQuote" data-symbol="${esc(row.symbol)}" data-exchange="${esc(row.exchange||'NSE')}" aria-haspopup="dialog" aria-label="Price chart for ${esc(row.name)}">${esc(row.name)}</button>`:`<strong>${esc(row.name)}</strong>`
  return `<div class="row">
    <span class="rank">${rank}</span>
    <div class="company">
      <span class="logo" style="background:${colors[row.symbol.charCodeAt(0)%6]}">${esc(row.symbol.slice(0,2))}</span>
      <div title="${esc(row.name)} · ${esc(row.industry||row.sector)}">${company}<small>${esc(row.exchange||'NSE')} · ${esc(row.symbol)} · ${esc(row.industry||row.sector)}</small></div>
    </div>
    ${basis==='combined'?breakdown(row):basis==='recovery'?`<small class="band">${esc(data.categories[row.category])}</small>`:basis==='growth'?`<b class="score">${row.score}</b>`:news||basis==='news'?`<b class="tone ${row.score<0?'negative':''}">${row.score>0?'+':''}${row.score}</b>`:browsing?'':recovery?`<b class="overall">#${row.overall}</b>`:`<span>${row.revenue}</span><span>${row.profit}</span><b class="score">${row.score}</b>`}
    <button class="mark" aria-label="Watch ${esc(row.exchange||'NSE')} ${esc(row.symbol)}" aria-pressed="${on}" data-star="${esc(listingKey(row))}">
      <svg viewBox="0 0 24 24" width="21" height="21" fill="${on?'currentColor':'none'}" stroke="currentColor" stroke-width="1.7"><path d="M6 4Q6 3 8 3H16Q18 3 18 4V21L12 17L6 21Z"/></svg>
    </button></div>`
}
let pickerFilter
function renderDirectory(q,filter,exchange){
  const matches=screen.rows.filter(r=>(!exchange||exchange===r.exchange)
    &&(!filter||filter==='sector:'+r.sector)&&(!saved||stars.has(listingKey(r)))
    &&(r.symbol+' '+r.name).toLowerCase().includes(q))
  const currentFilter=JSON.stringify([q,filter,exchange,saved?[...stars]:null])
  if(data.price_view && pickerFilter!==currentFilter){
    pickerFilter=currentFilter
    const picker=$('stockChoice')
    const prompt=new Option(matches.length?'Select a stock and exchange':'No stocks match your filters','')
    const options=document.createDocumentFragment()
    options.append(prompt)
    for(const row of matches){
      options.append(new Option(row.name+' / '+row.symbol+' / '+row.exchange,listingKey(row)))
    }
    picker.replaceChildren(options)
    picker.disabled=!matches.length
    picker.onchange=()=>{
      const row=matches[picker.selectedIndex-1]
      if(row)openQuote(row.symbol,row.exchange,row.name)
    }
  }
  const pages=Math.ceil(matches.length/pageSize)
  page=Math.min(page,Math.max(0,pages-1))
  const start=page*pageSize
  $('coverage').textContent=matches.length.toLocaleString('en-IN')+' listings · '+screen.totals.NSE+' NSE + '+screen.totals.BSE+' BSE in CSV'
  $('pager').hidden=pages<2
  $('pageInfo').textContent='Page '+(page+1)+' of '+pages
  $('prev').disabled=page===0
  $('next').disabled=page+1>=pages
  $('stocks').innerHTML=matches.slice(start,start+pageSize).map((r,i)=>stock(r,start+i+1)).join('')||
    '<p class="empty">No matching listings. <button id="reset">Clear filters</button></p>'
}
const newsTime=seconds=>new Date(seconds*1000).toLocaleString('en-IN',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'})+' IST'
function article(a){
  if(!/^https:\/\//i.test(a.url))return ''
  return `<div class="story"><small><b class="${a.label==='Positive'?'positive':a.label==='Negative'?'negative':''}">${esc(a.label)}</b> · ${esc(a.source)} · ${newsTime(a.time)}</small>
    <a href="${esc(a.url)}" target="_blank" rel="noopener noreferrer">${esc(a.title)}</a></div>`
}
function renderNews(q,filter,exchange){
  const seen=new Set()
  const matches=screen.rows.filter(r=>{
    if((exchange&&r.exchange!==exchange)||(saved&&!stars.has(listingKey(r)))||
      (filter&&filter!=='sector:'+r.sector)||seen.has(r.symbol)||
      !(r.symbol+' '+r.name).toLowerCase().includes(q))return false
    seen.add(r.symbol)
    return true
  })
  const pages=Math.ceil(matches.length/10)
  page=Math.max(0,Math.min(page,pages-1))
  $('coverage').textContent=matches.length+(matches.length===1?' ticker':' tickers')+' · Last 72 hours'
  $('pager').hidden=pages<2
  $('pageInfo').textContent='Page '+(page+1)+' of '+pages
  $('prev').disabled=page===0
  $('next').disabled=page+1>=pages
  $('stocks').innerHTML=matches.slice(page*10,page*10+10).map((r,i)=>
    `<section class="card">${stock(r,page*10+i+1)}${article(r.articles[0])}
      ${r.articles.length>1?`<details><summary>View ${r.articles.length-1} more</summary>${r.articles.slice(1).map(article).join('')}</details>`:''}</section>`
  ).join('')||'<p class="empty">'+(screen.rows.length?'No matching news. <button id="reset">Clear filters</button>':'No scored headlines available yet. Select Refresh to check again.')+'</p>'
}
function renderOverview(q,filter,exchange){
  const positions=new Map([...$('stocks').querySelectorAll('.leaders')].map(el=>[el.id,el.scrollTop]))
  const sections=[
    ['recovery','Price Recovery',data.recovery,'Down over 1 year and 6 months, up over 1 month, 1 week and 1 day.','Price band','By price band'],
    ['growth','Business Growth',data,'Year-over-year growth in both revenue and profit, ranked by combined percentile.','Score / 100','See growth scores'],
    ['news','AI News Sentiment',data.news,'Headline sentiment over the last 72 hours, with more weight on recent news.','−100 to +100','Read headlines']
  ]
  function passes(row,isNews=false){
    return (!exchange||exchange===(row.exchange||'NSE'))&&
      (!filter||filter==='industry:'+row.industry||filter==='sector:'+row.sector)&&
      (!saved||stars.has(listingKey(row)))&&(row.symbol+' '+row.name).toLowerCase().includes(q)&&
      (!penny||isNews||row.category<3)
  }
  const overall=data.combined.filter(row=>passes(row))
  const dates=[['Recovery',data.recovery?.date],['Growth',data.date],['News',data.news?.checked&&newsTime(data.news.checked)]]
  const board=`<section class="card composite">
    <div class="panelhead"><h2>Overall Rank <span>${overall.length}</span></h2><small>Average of 2 or 3 scores · Out of 100</small></div>
    <div class="asof">${dates.map(([key,val])=>`<span>${key} · ${esc(val||'Pending')}</span>`).join('')}</div>
    <div class="row labels"><span>Rank</span><span>Company</span><span>Recovery</span><span>Growth</span><span>News</span><span>Overall</span><span></span></div>
    <div class="leaders" id="combinedList" tabindex="0" aria-label="Overall rankings">
    ${overall.map(row=>stock(row,row.overall,'combined')).join('')||'<p class="empty">No matching listings appear in at least two screens.</p>'}
    </div></section>`
  $('stocks').innerHTML=board+sections.map(([key,title,result,description,metric,link])=>{
    const isNews=key==='news'
    const seen=new Set()
    const matches=(result?.rows||[]).filter(row=>{
      if(!passes(row,isNews))return false
      if(isNews&&seen.has(row.symbol))return false
      seen.add(row.symbol)
      return true
    })
    const stamp=isNews?(result?.checked?newsTime(result.checked):'No news timestamp'):
      data.demo?'Fictional examples':result?.date?(result.totals?'NSE + BSE':'NSE only')+' · '+result.date:'Pending'
    const status=isNews?(!result?.checked?'No news update recorded.':Date.now()/1000-result.checked>3600?'News refresh delayed.':''):
      result?.update_status||(result?.previous?'Older snapshot. Newer session pending.':!result?.date&&!data.demo?'No market snapshot available.':'')
    return `<section class="card basis-${key}">
      <div class="panelhead"><h2>${title}</h2><small>${matches.length}</small></div>
      <div class="basis-info"><p>${description}</p><small>${esc(stamp)}</small>
        <small>${esc(isNews?'Economic Times / Mint / Google News RSS':data.demo?'Demo':result?.source||(key==='growth'?'BharatStock screener':'Saved screener returns'))}</small>
        ${status?`<small class="delayed">${esc(status)}</small>`:''}</div>
      <div class="row labels"><span>#</span><span>Company</span><span>${metric}</span><span></span></div>
      <div class="leaders" id="list-${key}" tabindex="0" aria-label="${title}">
        ${matches.map((row,i)=>stock(row,i+1,key)).join('')||`<p class="empty">${result?.rows?.length?'No stocks match these filters.':'No results available.'}</p>`}
      </div><button class="detail" data-detail="${key}" ${matches.length?'':'disabled'}>${link} →</button>
    </section>`
  }).join('')
  for(const el of $('stocks').querySelectorAll('.leaders'))el.scrollTop=positions.get(el.id)||0
}
function render(){
  $('stockPicker').hidden=!(browsing&&data?.price_view)
  $('explore').setAttribute('aria-pressed',(overview||recovery)&&!saved)
  $('growth').setAttribute('aria-pressed',!overview&&!news&&!browsing&&!recovery&&!saved)
  $('news').setAttribute('aria-pressed',news&&!saved)
  $('stocks').classList.toggle('news',news)
  $('all').setAttribute('aria-pressed',browsing&&!saved)
  $('stocks').classList.toggle('directory',browsing)
  $('penny').hidden=browsing||news
  $('stocks').classList.toggle('overview',overview)
  $('sectionTitle').parentElement.hidden=overview
  $('source').hidden=overview&&!!screen&&!data?.demo
  $('pager').hidden=true
  $('sectionTitle').textContent=browsing?'Company directory':'Stocks Matching This Screen'
  $('stocks').classList.toggle('recovery',recovery)
  $('description').textContent=recovery?'Negative over 1 year and 6 months. Positive over 1 month, 1 week and 1 day.':'Companies with year-over-year growth in both revenue and profit. Each score is out of 100.'
  $('saved').setAttribute('aria-pressed',saved)
  $('penny').setAttribute('aria-pressed',penny)
  $('heading').textContent=saved?'Your watchlist':recovery?'Top Stocks · Recovery':'Growth stocks by price'
  if(browsing){
    $('heading').textContent=saved?'Your watchlist':'All Stocks'
    $('description').textContent='Browse NSE and BSE listings alphabetically. Companies listed on both exchanges appear twice.'
  }
  $('count').textContent=stars.size
  if(news){
    $('heading').textContent=saved?'Watchlist news':'News Leaders'
    $('description').textContent='Ranked by AI headline sentiment from −100 to +100. Recent coverage carries more weight.'
    $('sectionTitle').textContent='Stocks by news sentiment'
  }
  if(!screen)return
  const q=$('query').value.trim().toLowerCase()
  const filter=$('industry').value
  const exchange=$('exchange').value
  if(overview){
    $('heading').textContent=saved?'Your watchlist':'Top Stocks'
    $('description').textContent=penny?'Under ₹50 applies to overall rank, recovery and growth. News has no price filter.':'Compare recovery, business growth and news sentiment. Refresh when you’re ready for new results.'
    return renderOverview(q,filter,exchange)
  }
  if(news)return renderNews(q,filter,exchange)
  if(browsing)return renderDirectory(q,filter,exchange)
  let shown=0
  const cards=screen.categories.map((label,i)=>{
    if(penny&&i>=3)return ''
    const rows=screen.rows.filter(row=>row.category===i)
      .map((row,index)=>({row,rank:index+1}))
      .filter(({row})=>!exchange||exchange===(row.exchange||'NSE'))
      .filter(({row})=>(!saved||stars.has(listingKey(row)))&&(row.symbol+' '+row.name).toLowerCase().includes(q))
      .filter(({row})=>!filter||filter==='industry:'+row.industry||filter==='sector:'+row.sector)
    if(rows.length===0&&(recovery||q||saved||filter||penny||exchange))return ''
    shown+=rows.length
    return `<section class="card">
      <div class="panelhead"><h2>${esc(label)}</h2><small>${rows.length} match${rows.length===1?'':'es'}</small></div>
      ${rows.length?`<div class="row labels"><span>#</span><span>Company</span>${recovery?'<span>Recovery rank</span>':'<span>Revenue</span><span>Profit</span><span>Score</span>'}<span></span></div>`:'<p class="empty">No companies met both growth criteria.</p>'}
      ${rows.map(({row,rank})=>stock(row,rank)).join('')}
    </section>`
  }).join('')
  $('coverage').textContent=shown+' shown · '+screen.compared+' listings screened'+(screen.totals?' · '+screen.totals.NSE+' NSE + '+screen.totals.BSE+' BSE downloaded':'')
  $('stocks').innerHTML=cards||'<p class="empty">'+(saved?'No saved stocks match this screen.':'No matches in this screen.')+' <button id="reset">Clear filters</button></p>'
}
function view(on){saved=on;page=0;$('query').value='';render()}
function chooseScreen(){
  if(!data)return
  if(overview){
    screen={demo:data.demo,rows:[...(data.recovery?.rows||[]),...data.rows,...(data.news?.rows||[])]}
    $('exchange').disabled=false
    $('exchange').options[0].textContent='Both exchanges'
    $('source').textContent=data.demo?'Demo · Fictional prices':''
    $('notice').textContent=''
    populateIndustries()
    render()
    return
  }
  if(browsing||news){
    screen=news?data.news:data.directory
    $('exchange').disabled=false
    $('exchange').options[0].textContent='Both exchanges'
    $('source').textContent='Directory CSV · '+screen.date
    $('notice').textContent=''
    if(news){
      $('source').textContent=screen.checked?'Updated '+newsTime(screen.checked):'No news timestamp'
      if(screen.checked&&Date.now()/1000-screen.checked>3600)$('notice').textContent='News refresh delayed. Showing saved headlines from the past 72 hours.'
    }
    populateIndustries()
    render()
    return
  }
  const result=recovery?data.recovery:data
  screen=recovery?{...data,totals:result?.totals,rows:(result?.rows||[]).map((row,i)=>({...row,overall:i+1})),compared:result?.compared||0}:data
  $('exchange').disabled=!result?.totals
  $('exchange').options[0].textContent=result?.totals?'Both exchanges':'NSE only'
  if(!result?.totals)$('exchange').value=''
  $('source').textContent=data.demo?'Demo · Fictional companies':result?.compared?(result.source||'Saved CSV')+' · '+result.date:'Recovery data pending'
  $('notice').textContent=[
    result?.update_status,
    recovery&&!result?.compared?'Waiting for all five return periods.':result?.previous?'Showing the last saved session. A newer CSV is pending.':'',
    !data.demo&&result?.compared&&!result.totals?'This saved sample covers NSE only. Full NSE and BSE results are pending.':''
  ].filter(Boolean).join(' ')
  populateIndustries()
  render()
}
function switchTab(on,keep=false){
  track(on==='overview'?'Top Stocks':on==='news'?'News Leaders':on==='all'?'All Stocks':on===true?'Price Recovery':'Growth Stocks')
  overview=on==='overview'
  news=on==='news'
  browsing=on==='all'
  recovery=on===true
  page=0
  if(!keep){
    $('exchange').value=''
    saved=false
    $('query').value=''
    $('industry').value=''
  }
  chooseScreen()
}
$('explore').onclick=()=>switchTab('overview')
$('growth').onclick=()=>switchTab(false)
$('news').onclick=()=>switchTab('news')
$('all').onclick=()=>switchTab('all')
$('prev').onclick=()=>{page--;render()}
$('next').onclick=()=>{page++;render()}
$('saved').onclick=()=>{if(!saved)track('Watchlist');view(!saved)}
function refilter(){page=0;if(overview)$('stocks').replaceChildren();render()}
$('query').oninput=$('industry').onchange=$('exchange').onchange=refilter
$('penny').onclick=()=>{penny=!penny;refilter()}
$('stocks').onclick=e=>{
  const listing=e.target.closest('.openQuote')
  if(listing)return openQuote(listing.dataset.symbol,listing.dataset.exchange,listing.textContent)
  const detail=e.target.closest('[data-detail]')?.dataset.detail
  if(detail){
    switchTab(detail==='news'?'news':detail==='recovery',true)
    $('heading').scrollIntoView({block:'start'})
    return
  }
  if(e.target.id==='reset'){penny=false;$('exchange').value='';$('industry').value='';$('query').value='';render();return}
  const button=e.target.closest('[data-star]')
  if(!button)return
  const symbol=button.dataset.star
  if(stars.has(symbol))stars.delete(symbol);else stars.add(symbol)
  track(stars.has(symbol)?'Added bookmark':'Removed bookmark')
  try{localStorage.setItem(storageKey(),JSON.stringify([...stars]))}
  catch{$('notice').textContent='Bookmarks are available only in this tab.'}
  if(saved)return render()
  $('count').textContent=stars.size
  for(const mark of document.querySelectorAll('[data-star]')){
    if(mark.dataset.star!==symbol)continue
    const selected=stars.has(symbol)
    mark.setAttribute('aria-pressed',selected)
    mark.querySelector('svg').setAttribute('fill',selected?'currentColor':'none')
  }
}
$('method').onclick=()=>$('help').showModal()
document.querySelector('.close').onclick=()=>$('help').close()
const embedded=document.getElementById('snapshot')
const refreshKey='investoai-manual-refresh'
function scroller(){
  const doc=window.frameElement?.ownerDocument||document
  return doc.querySelector('[data-testid="stMain"]')||doc.scrollingElement
}
function remember(){
  return {overview,recovery,news,browsing,saved,penny,page,query:$('query').value,
    industry:$('industry').value,exchange:$('exchange').value,top:scroller().scrollTop,
    lists:[...document.querySelectorAll('.leaders')].map(el=>[el.id,el.scrollTop]),
    stories:[...document.querySelectorAll('.news .card')].filter(el=>el.querySelector('details[open]')).map(el=>el.querySelector('.mark').dataset.star)}
}
function restore(state){
  if(!state)return
  requestAnimationFrame(()=>requestAnimationFrame(()=>{
    for(const [id,top] of state.lists)if($(id))$(id).scrollTop=top
    for(const card of document.querySelectorAll('.news .card')){
      const details=card.querySelector('details')
      if(details&&state.stories.includes(card.querySelector('.mark').dataset.star))details.open=true
    }
    scroller().scrollTop=state.top
  }))
}
$('refresh').onclick=async()=>{
  track('Refresh')
  const state=remember()
  if(!embedded)return load(state)
  try{
    sessionStorage.setItem(refreshKey,JSON.stringify(state))
    $('refresh').disabled=true
    await pending
    setTimeout(()=>{$('refresh').disabled=false},8000)
    if(hostWindow.investoRequest)hostWindow.investoRequest({action:'refresh',id:String(++sequence)})
    else window.parent.location.reload()
  }catch{
    $('checked').textContent='Refresh blocked. Reload in your browser.'
  }
}
async function load(state){
  $('refresh').disabled=true
  try{
    let next
    if(embedded){
      next=JSON.parse(embedded.textContent)
      try{
        state=JSON.parse(sessionStorage.getItem(refreshKey))
        sessionStorage.removeItem(refreshKey)
      }catch{}
    }else{
      const response=await fetch('/api/screen',{cache:'no-store'})
      if(!response.ok)throw Error()
      next=await response.json()
    }
    if(!Array.isArray(next?.categories))throw Error()
    pickerFilter=undefined
    next.combined=combine(next)
    screen=next
    if(state){
      ;({overview,recovery,news,browsing,saved,penny,page}=state)
      $('query').value=state.query
      $('exchange').value=state.exchange
      if(embedded&&state.industry)$('industry').add(new Option('',state.industry,true,true))
    }
    try{stars=new Set(JSON.parse(localStorage.getItem(storageKey())||'[]'))}catch{stars=new Set()}
    $('source').className=screen.demo?'':'real'
    data=screen
    chooseScreen()
    $('checked').textContent='Checked '+new Date().toLocaleTimeString('en-IN',{hour:'2-digit',minute:'2-digit',timeZone:'Asia/Kolkata'})+' IST'
    restore(state)
  }catch{
    if(data){$('checked').textContent='Refresh failed · Saved view retained';return}
    data=screen=null
    $('source').hidden=false
    $('coverage').textContent=''
    $('source').textContent='Data pending'
    $('notice').textContent='Rankings unavailable. Select Refresh to try again.'
  }finally{
    $('refresh').disabled=false
  }
}

// The Streamlit iframe uses the parent session. Standalone uses an HttpOnly cookie.
let member=null, sequence=0
const hostWindow=window.parent
async function requestAccount(action, fields={}){
  const id=String(Date.now())+'-'+(++sequence)
  const body={...fields,action,id}
  if(!embedded){
    const response=await fetch(action==='history'?'/api/history':'/api/account',{method:'POST',headers:{'X-Investo':'1','Content-Type':'application/json'},body:JSON.stringify(body)})
    if(!response.ok)throw Error()
    return response.json()
  }
  for(let i=0;i<50&&!hostWindow.investoRequest;i++)await new Promise(resolve=>setTimeout(resolve,100))
  return new Promise((resolve,reject)=>{
    const done=()=>{clearTimeout(timer);hostWindow.removeEventListener('investoReply',receive)}
    const receive=e=>{if(e.detail.requestId===id){done();resolve(e.detail)}}
    const timer=setTimeout(()=>{done();reject(Error())},action==='history'?60000:12000)
    hostWindow.addEventListener('investoReply',receive)
    hostWindow.investoRequest(body)
  })
}
let pending=Promise.resolve()
function accountRequest(...args){
  const next=pending.then(()=>requestAccount(...args))
  pending=next.catch(()=>{})
  return next
}
function track(event){
  if(member)accountRequest('track',{event}).then(reply=>{
    if(reply.user===null)setMember(null)
  }).catch(()=>{})
}
function setMember(user){
  member=user
  $('account').textContent=user?'My profile':'Sign in'
  if(screen){
    try{stars=new Set(JSON.parse(localStorage.getItem(storageKey())||'[]'))}catch{stars=new Set()}
    render()
  }
}
const profile=$('profile'), bodyPanel=$('accountBody'), message=$('accountMessage')
function emailForm(purpose,email=''){
  $('accountTitle').textContent=purpose==='signup'?'Verify your email':'Reset password'
  message.textContent=''
  bodyPanel.innerHTML=`<form method="post" data-action="code">
    <input type="hidden" name="purpose" value="${purpose}">
    <label>Email<input name="email" type="email" autocomplete="email" required maxlength="254" value="${esc(email)}"></label>
    <small>We will send a single-use code valid for 10 minutes.</small>
    <button class="primary">Send code</button></form>
    <button data-action="loginForm">Back to sign in</button>`
}
function accountForm(signup,reset=false,email=''){
  $('accountTitle').textContent=reset?'Reset password':signup?'Create account':'Sign in'
  message.textContent=''
  bodyPanel.innerHTML=`<form method="post" data-action="${reset?'reset':signup?'signup':'login'}">
    ${signup?'<label>Display name<input name="name" autocomplete="name" required maxlength="60"></label>':''}
    <label>Email<input name="email" type="email" autocomplete="email" required maxlength="254" value="${esc(email)}" ${email?'readonly':''}></label>
    ${email?'<label>Email code<input name="code" autocomplete="one-time-code" autocapitalize="none" required maxlength="16"></label><small>Check your inbox. The code expires in 10 minutes.</small>':''}
    <label>${reset?'New password':'Password'}<input name="password" type="password" autocomplete="${signup||reset?'new':'current'}-password" required minlength="12" maxlength="128"></label>
    <small>Use 12 to 128 characters. Your session lasts up to 8 hours.</small>
    <p>We save your latest 100 account, screen, refresh and bookmark actions. You and authorized admins can view them. Search terms and stock symbols are excluded.</p>
    <button class="primary">${reset?'Reset password':signup?'Create account':'Sign in'}</button></form>
    ${email?'<button data-action="resend">Request another code</button><button data-action="loginForm">Sign in</button>':
    '<button data-action="signupForm">Create an account</button><button data-action="forgot">Forgot password?</button>'}`
}
const dateLabel=stamp=>new Date(stamp*1000).toLocaleString('en-IN',{dateStyle:'medium',timeStyle:'short',timeZone:'Asia/Kolkata'})
function accountView(result){
  const admin=result.total!==undefined
  $('accountTitle').textContent=admin?'Admin dashboard':'My profile'
  const user=result.user
  bodyPanel.innerHTML=(admin?`<p>${result.total} registered accounts</p>
    <h3>Site visits (IST)</h3>
    <div class="event">Today <strong>${result.visits.today}</strong></div>
    <div class="event">Last 7 days <strong>${result.visits.week}</strong></div>
    <div class="event">Last 30 days <strong>${result.visits.month}</strong></div>
    <div class="event">All time <strong>${result.visits.total}</strong></div>
    <small>Estimated visits, counted once per browser tab per day. These are not unique people.</small>
    <button data-action="profile">Back to profile</button>`:
    `<p>${esc(user.email)}</p><small>Joined ${dateLabel(user.created)} IST<br>Account ID ${esc(user.id)}</small>
    <form method="post" data-action="edit"><label>Display name<input name="name" required maxlength="60" value="${esc(user.name)}"></label>
    <button class="primary">Save name</button></form>
    ${user.admin?'<button data-action="admin">Admin dashboard</button>':''}
    <button data-action="logout">Sign out</button>`)+
    '<h3>Recent activity &middot; IST</h3>'+result.activity.map(item=>`<div class="event">
    ${admin?`<strong>${esc(item.name)} &middot; ${esc(item.email)}</strong>`:''}
    <span>${esc(item.event)}</span><small>${dateLabel(item.stamp)}</small></div>`).join('')
}
async function accountAction(action,fields){
  message.textContent='Please wait...'
  bodyPanel.inert=true
  try{
    const result=await accountRequest(action,fields)
    if(result.error){message.textContent=result.error;return}
    message.textContent=''
    if('user' in result && member?.id!==result.user?.id)setMember(result.user)
    if(action==='logout'){profile.close();return}
    if(!profile.open)return
    if(result.sent){accountForm(fields.purpose==='signup',fields.purpose==='reset',fields.email);return}
    if(result.reset){setMember(null);accountForm(false);message.textContent='Password reset. Sign in with your new password.';return}
    if(result.user||result.total!==undefined)accountView(result)
    else accountForm(false)
  }catch{message.textContent='Account service unavailable. Please try again.'}
  finally{bodyPanel.inert=false}
}
$('account').onclick=()=>{
  bodyPanel.replaceChildren()
  positionDialog(profile)
  profile.showModal()
  accountAction('profile')
}
function positionDialog(dialog){
  if(embedded && window.frameElement){
    dialog.style.margin='0 auto'
    dialog.style.top=Math.max(16,24-window.frameElement.getBoundingClientRect().top)+'px'
    dialog.style.maxHeight=Math.max(160,hostWindow.innerHeight-54)+'px'
  }
}
$('dismiss').onclick=()=>profile.close()
profile.onclose=()=>bodyPanel.replaceChildren()
bodyPanel.onsubmit=e=>{
  e.preventDefault()
  const form=e.target
  accountAction(form.dataset.action,Object.fromEntries(new FormData(form)))
  if(form.elements.password)form.elements.password.value=''
}
bodyPanel.onclick=e=>{
  const action=e.target.closest('button')?.dataset.action
  if(action==='loginForm')accountForm(false)
  else if(action==='signupForm'||action==='forgot')emailForm(action==='signupForm'?'signup':'reset')
  else if(action==='resend'){
    const form=bodyPanel.querySelector('form')
    emailForm(form.dataset.action,form.elements.email.value)
  }
  else if(action)accountAction(action)
}
accountRequest('profile').then(result=>{if(result.user)setMember(result.user)}).catch(()=>{})

load()
const quote=$('quote'), priceBody=$('priceBody')
const money=new Intl.NumberFormat('en-IN',{style:'currency',currency:'INR'})
const displayDay=day=>new Date(day).toLocaleDateString('en-IN',{day:'numeric',month:'short',year:'numeric',timeZone:'UTC'})
let quoteRequest=0
$('closeQuote').onclick=()=>quote.close()
quote.onclose=()=>{if(!quote.open){quoteRequest++;priceBody.replaceChildren();$('stockChoice').selectedIndex=0}}
async function openQuote(symbol,exchange,name){
  const request=++quoteRequest
  $('quoteListing').textContent=exchange+' / '+symbol
  $('quoteTitle').textContent=name
  priceBody.textContent='Reading saved closing prices...'
  positionDialog(quote)
  quote.showModal()
  quote.scrollTop=0
  try{
    const result=await accountRequest('history',{symbol,exchange})
    if(request!==quoteRequest)return
    if(result.error||!result.points?.length){
      priceBody.textContent=result.error||'No traded close is saved for this listing. Check again after the next exchange report.'
      return
    }
    drawHistory(result.points,'All')
  }catch{
    if(request===quoteRequest)priceBody.textContent='Price history unavailable. Close and reopen to retry.'
  }
}
function drawHistory(points,range){
  const [latest,price]=points.at(-1)
  const periods={'1W':7,'1M':30,'6M':180,'1Y':365,'All':Infinity}
  const rows=points.filter(([day])=>Date.parse(latest)-Date.parse(day)<=periods[range]*86400000)
  const change=100*(price/rows[0][1]-1)
  const values=rows.map(r=>r[1]), low=Math.min(...values), high=Math.max(...values)
  const start=Date.parse(rows[0][0]), end=Date.parse(latest)
  const coords=rows.map(([day,n])=>[10+580*(Date.parse(day)-start)/(end-start||1),high===low?100:184-168*(n-low)/(high-low)])
  const line=coords.map(pair=>pair.join(',')).join(' ')
  priceBody.innerHTML=`<div class="quoteValue"><b>${money.format(price)}</b>
    ${rows.length>1?`<span class="${change<0?'loss':'gain'}">${change>=0?'+':''}${change.toFixed(2)}% since ${displayDay(rows[0][0])}</span>`:''}</div>
    <small>Last saved close &middot; ${displayDay(latest)}</small>
    <div class="periods" aria-label="Chart period">${Object.keys(periods).map(key=>`<button aria-pressed="${key===range}">${key}</button>`).join('')}</div>
    ${rows.length>1?`<div class="chartlabel"><small>High ${money.format(high)}</small><strong id="reading"></strong></div>
    <svg viewBox="0 0 600 200" role="img" aria-label="Historical closing prices. Values listed below.">
      <path d="M10 16H590 M10 100H590 M10 184H590" stroke="#dce5de" fill="none" stroke-dasharray="5 6"/>
      <polygon points="10,196 ${line} 590,196" fill="#e0f4e7" opacity=".7"/>
      <polyline points="${line}" stroke="#087454" fill="none" stroke-width="3" stroke-linejoin="round"/>
      ${coords.map(([x,y])=>`<circle cx="${x}" cy="${y}" r="3" fill="#087454"/>`).join('')}
      <circle id="cursor" r="7" fill="#143e34" stroke="white" stroke-width="2"/>
    </svg>
    <div class="chartlabel"><small>${displayDay(rows[0][0])}</small><small>${displayDay(latest)}</small></div>
    <input type="range" min="0" max="${rows.length-1}" value="${rows.length-1}" aria-label="Inspect a saved close">
    <small>Low ${money.format(low)}</small>`:'<p>Only one close in this period. Choose a longer range to compare prices.</p>'}
    <p>Bhavcopy &middot; ${rows.length} saved closes. Lines connect available dates. Prices are unadjusted for corporate actions.</p>
    <details><summary>Closing prices by date</summary><table><thead><tr><th>Date</th><th>Close</th></tr></thead>
    <tbody>${[...rows].reverse().map(([day,n])=>`<tr><td>${displayDay(day)}</td><td>${money.format(n)}</td></tr>`).join('')}</tbody></table></details>`
  for(const key of priceBody.querySelectorAll('.periods button')){
    key.onclick=()=>{drawHistory(points,key.textContent);priceBody.querySelector('[aria-pressed=true]').focus({preventScroll:true})}
  }
  if(rows.length<2)return
  const slider=priceBody.querySelector('input'), graph=priceBody.querySelector('svg')
  function inspect(i){
    slider.value=i
    $('cursor').setAttribute('cx',coords[i][0])
    $('cursor').setAttribute('cy',coords[i][1])
    $('reading').textContent=displayDay(rows[i][0])+' / '+money.format(rows[i][1])
    slider.setAttribute('aria-valuetext',$('reading').textContent)
  }
  slider.oninput=()=>inspect(+slider.value)
  graph.onpointermove=graph.onclick=e=>{
    const rect=graph.getBoundingClientRect(), x=600*(e.clientX-rect.left)/rect.width
    inspect(coords.reduce((best,[a],i)=>Math.abs(x-a)<Math.abs(x-coords[best][0])?i:best,0))
  }
  inspect(rows.length-1)
}
