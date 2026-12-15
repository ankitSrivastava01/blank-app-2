
const $=id=>document.getElementById(id)
const esc=value=>String(value).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;')
let data=null, recovery=true, screen=null, saved=false, penny=false, limit=3, stars=new Set()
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
    ${recovery?`<b class="overall">#${row.overall}</b>`:`<span>${row.revenue}</span><span>${row.profit}</span><b class="score">${row.score}</b>`}
    <button class="mark" aria-label="Watch ${esc(row.exchange||'NSE')} ${esc(row.symbol)}" aria-pressed="${on}" data-star="${esc(listingKey(row))}">
      <svg viewBox="0 0 24 24" width="21" height="21" fill="${on?'currentColor':'none'}" stroke="currentColor" stroke-width="1.7"><path d="M6 4Q6 3 8 3H16Q18 3 18 4V21L12 17L6 21Z"/></svg>
    </button></div>`
}
function render(){
  $('explore').setAttribute('aria-pressed',recovery&&!saved)
  $('growth').setAttribute('aria-pressed',!recovery&&!saved)
  $('stocks').classList.toggle('recovery',recovery)
  $('description').textContent=recovery?'Negative over 1 year and 6 months. Positive over 1 month, 1 week and 1 day.':'Companies with year-over-year growth in both revenue and profit. Each score is out of 100.'
  $('saved').setAttribute('aria-pressed',saved)
  $('penny').setAttribute('aria-pressed',penny)
  $('heading').textContent=saved?'Your watchlist':recovery?'Top Stocks · Recovery':'Growth stocks by price'
  $('count').textContent=stars.size
  if(!screen)return
  const q=$('query').value.trim().toLowerCase()
  const filter=$('industry').value
  const exchange=$('exchange').value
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
function view(on){saved=on;$('query').value='';render()}
function chooseScreen(){
  if(!data)return
  const result=recovery?data.recovery:data
  screen=recovery?{...data,totals:result?.totals,rows:(result?.rows||[]).map((row,i)=>({...row,overall:i+1})),compared:result?.compared||0}:data
  $('exchange').disabled=!result?.totals
  $('exchange').options[0].textContent=result?.totals?'Both exchanges':'NSE only'
  if(!result?.totals)$('exchange').value=''
  $('source').textContent=data.demo?'Demo · Fictional companies':result?.compared?'Saved CSV · '+result.date:'Recovery data pending'
  $('notice').textContent=[
    data.update_status,
    recovery&&!result?.compared?'Waiting for all five return periods.':(data.previous||result?.date<data.date)?'Showing the last saved session. A newer CSV is pending.':'',
    !data.demo&&result?.compared&&!result.totals?'This saved sample covers NSE only. Full NSE and BSE results are pending.':''
  ].filter(Boolean).join(' ')
  populateIndustries()
  render()
}
function switchTab(on){
  recovery=on
  saved=false
  $('query').value=''
  $('industry').value=''
  chooseScreen()
}
$('explore').onclick=()=>switchTab(true)
$('growth').onclick=()=>switchTab(false)
$('saved').onclick=()=>view(!saved)
$('query').oninput=render
$('industry').onchange=render
$('exchange').onchange=render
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

