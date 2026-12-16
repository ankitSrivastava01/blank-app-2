
const $=id=>document.getElementById(id)
const esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
let data=null, recovery=true, screen=null, saved=false, penny=false, limit=3, stars=new Set()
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
const colors=['#cdebdc','#dbe8ff','#f9e2cf','#e9e2fa','#f8edbe','#d5edef']
function stock(row,rank){
  const on=stars.has(listingKey(row))
  return `<div class="row">
    <span class="rank">${rank}</span>
    <div class="company">
      <span class="logo" style="background:${colors[row.symbol.charCodeAt(0)%6]}">${esc(row.symbol.slice(0,2))}</span>
      <div><strong>${esc(row.name)}</strong><small>${esc(row.exchange||'NSE')} · ${esc(row.symbol)} · ${esc(row.industry||row.sector)}</small></div>
    </div>
    ${news?`<b class="tone ${row.score<0?'negative':''}">${row.score>0?'+':''}${row.score}</b>`:browsing?'':recovery?`<b class="overall">#${row.overall}</b>`:`<span>${row.revenue}</span><span>${row.profit}</span><b class="score">${row.score}</b>`}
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
  $('coverage').textContent=matches.length+' tickers · Last 72 hours'
  $('pager').hidden=pages<2
  $('pageInfo').textContent='Page '+(page+1)+' of '+pages
  $('prev').disabled=page===0
  $('next').disabled=page+1>=pages
  $('stocks').innerHTML=matches.slice(page*10,page*10+10).map((r,i)=>
    `<section class="card">${stock(r,page*10+i+1)}${article(r.articles[0])}
      ${r.articles.length>1?`<details><summary>View ${r.articles.length-1} more</summary>${r.articles.slice(1).map(article).join('')}</details>`:''}</section>`
  ).join('')||'<p class="empty">'+(screen.rows.length?'No matching news. <button id="reset">Clear filters</button>':'No scored headlines available yet. This page refreshes automatically.')+'</p>'
}
function render(){
  $('explore').setAttribute('aria-pressed',!browsing&&recovery&&!saved)
  $('growth').setAttribute('aria-pressed',!news&&!browsing&&!recovery&&!saved)
  $('news').setAttribute('aria-pressed',news&&!saved)
  $('stocks').classList.toggle('news',news)
  $('all').setAttribute('aria-pressed',browsing&&!saved)
  $('stocks').classList.toggle('directory',browsing)
  $('modes').hidden=$('penny').hidden=browsing||news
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
    const visible=rows.slice(0,limit||rows.length)
    shown+=visible.length
    return `<section class="card">
      <div class="panelhead"><h2>${esc(label)}</h2><small>${rows.length} match${rows.length===1?'':'es'}</small></div>
      ${rows.length?`<div class="row labels"><span>#</span><span>Company</span>${recovery?'<span>Overall rank</span>':'<span>Revenue</span><span>Profit</span><span>Score</span>'}<span></span></div>`:'<p class="empty">No companies met both growth criteria.</p>'}
      ${visible.map(({row,rank})=>stock(row,rank)).join('')}
    </section>`
  }).join('')
  $('coverage').textContent=shown+' shown · '+screen.compared+' listings screened'+(screen.totals?' · '+screen.totals.NSE+' NSE + '+screen.totals.BSE+' BSE downloaded':'')
  $('stocks').innerHTML=cards||'<p class="empty">'+(saved?'No saved stocks match this screen.':'No matches in this screen.')+' <button id="reset">Clear filters</button></p>'
}
function view(on){saved=on;page=0;$('query').value='';render()}
function chooseScreen(){
  if(!data)return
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
function switchTab(on){
  news=on==='news'
  browsing=on==='all'
  recovery=on===true
  page=0
  $('exchange').value=''
  saved=false
  $('query').value=''
  $('industry').value=''
  chooseScreen()
}
$('explore').onclick=()=>switchTab(true)
$('growth').onclick=()=>switchTab(false)
$('news').onclick=()=>switchTab('news')
$('all').onclick=()=>switchTab('all')
$('prev').onclick=()=>{page--;render()}
$('next').onclick=()=>{page++;render()}
$('saved').onclick=()=>view(!saved)
$('query').oninput=$('industry').onchange=$('exchange').onchange=()=>{page=0;render()}
$('penny').onclick=()=>{penny=!penny;render()}
$('modes').onclick=e=>{
  const button=e.target.closest('[data-limit]')
  if(!button)return
  limit=Number(button.dataset.limit)
  for(const b of $('modes').children)b.setAttribute('aria-pressed',b===button)
  render()
}
$('stocks').onclick=e=>{
  if(e.target.id==='reset'){penny=false;$('exchange').value='';$('industry').value='';$('query').value='';render();return}
  const button=e.target.closest('[data-star]')
  if(!button)return
  const symbol=button.dataset.star
  if(stars.has(symbol))stars.delete(symbol);else stars.add(symbol)
  try{localStorage.setItem(storageKey(),JSON.stringify([...stars]))}
  catch{$('notice').textContent='Bookmarks are available only in this tab.'}
  render()
}
$('method').onclick=()=>$('help').showModal()
document.querySelector('.close').onclick=()=>$('help').close()
async function load(){
  try{
    const embedded=document.getElementById('snapshot')
    if(embedded){
      screen=JSON.parse(embedded.textContent)
    }else{
      const response=await fetch('/api/screen',{cache:'no-store'})
      if(!response.ok)throw Error()
      screen=await response.json()
    }
    if(!Array.isArray(screen.categories))throw Error()
    try{stars=new Set(JSON.parse(localStorage.getItem(storageKey())||'[]'))}catch{stars=new Set()}
    $('source').className=screen.demo?'':'real'
    data=screen
    chooseScreen()
  }catch{
    data=screen=null
    $('stocks').replaceChildren()
    $('coverage').textContent=''
    $('source').textContent='Data pending'
    $('notice').textContent='Waiting for the first BharatStock CSV. This screen refreshes automatically.'
  }
}
load()
if(!document.getElementById('snapshot'))setInterval(load,60000)

