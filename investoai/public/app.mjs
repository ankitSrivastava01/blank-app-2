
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
const storageKey=()=>screen.demo?'growth-demo':'growth-nse'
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
  return `<div class="row">
    <span class="rank">${rank}</span>
    <div class="company">
      <span class="logo" style="background:${colors[row.symbol.charCodeAt(0)%6]}">${esc(row.symbol.slice(0,2))}</span>
      <div title="${esc(row.name)} · ${esc(row.industry||row.sector)}"><strong>${esc(row.name)}</strong><small>${esc(row.exchange||'NSE')} · ${esc(row.symbol)} · ${esc(row.industry||row.sector)}</small></div>
    </div>
    ${basis==='combined'?breakdown(row):basis==='recovery'?`<small class="band">${esc(data.categories[row.category])}</small>`:basis==='growth'?`<b class="score">${row.score}</b>`:news||basis==='news'?`<b class="tone ${row.score<0?'negative':''}">${row.score>0?'+':''}${row.score}</b>`:browsing?'':recovery?`<b class="overall">#${row.overall}</b>`:`<span>${row.revenue}</span><span>${row.profit}</span><b class="score">${row.score}</b>`}
    <button class="mark" aria-label="Watch ${esc(row.exchange||'NSE')} ${esc(row.symbol)}" aria-pressed="${on}" data-star="${esc(listingKey(row))}">
      <svg viewBox="0 0 24 24" width="21" height="21" fill="${on?'currentColor':'none'}" stroke="currentColor" stroke-width="1.7"><path d="M6 4Q6 3 8 3H16Q18 3 18 4V21L12 17L6 21Z"/></svg>
    </button></div>`
}
function renderDirectory(q,filter,exchange){
  const matches=screen.rows.filter(r=>(!exchange||exchange===r.exchange)
    &&(!filter||filter==='sector:'+r.sector)&&(!saved||stars.has(listingKey(r)))
    &&(r.symbol+' '+r.name).toLowerCase().includes(q))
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
    const stamp=isNews?(result?.checked?newsTime(result.checked):'Checking news…'):
      data.demo?'Fictional examples':result?.date?(result.totals?'NSE + BSE':'NSE only')+' · '+result.date:'Pending'
    const status=isNews?(result?.checked&&Date.now()/1000-result.checked>3600?'News refresh delayed.':''):
      result?.update_status||(result?.previous?'Newer session pending.':'')
    return `<section class="card basis-${key}">
      <div class="panelhead"><h2>${title}</h2><small>${matches.length}</small></div>
      <div class="basis-info"><p>${description}</p><small>${esc(stamp)}</small>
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
      $('source').textContent=screen.checked?'Updated '+newsTime(screen.checked):'Checking news…'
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
$('saved').onclick=()=>view(!saved)
function refilter(){page=0;if(overview)$('stocks').replaceChildren();render()}
$('query').oninput=$('industry').onchange=$('exchange').onchange=refilter
$('penny').onclick=()=>{penny=!penny;refilter()}
$('stocks').onclick=e=>{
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
$('refresh').onclick=()=>{
  const state=remember()
  if(!embedded)return load(state)
  try{
    sessionStorage.setItem(refreshKey,JSON.stringify(state))
    window.parent.location.reload()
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
    $('stocks').replaceChildren()
    $('coverage').textContent=''
    $('source').textContent='Data pending'
    $('notice').textContent='Rankings unavailable. Select Refresh to try again.'
  }finally{
    $('refresh').disabled=false
  }
}
load()

