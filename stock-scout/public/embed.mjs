
// Streamlit's automatic sizing script is blocked by the embedded page's CSP.
const frame=window.frameElement
if(frame){
  const resize=()=>{
    frame.style.height=Math.ceil(document.body.getBoundingClientRect().height)+'px'
  }
  new ResizeObserver(resize).observe(document.body)
  resize()

  // Browsers paginate normal content but clip an iframe at the first sheet.
  // Copy the visible results only, without scripts or provider data.
  const host=frame.ownerDocument
  const preparePrint=()=>{
    host.getElementById('investo-print')?.remove()
    const report=host.createElement('div')
    report.id='investo-print'
    const root=report.attachShadow({mode:'open'})
    const style=host.createElement('style')
    style.textContent=document.querySelector('style').textContent.replace(':root',':host')+`
      :host{background:white}
      .wrap{width:100%}
      .toolbar,.mark,dialog{display:none}
      #stocks{display:block}
      .card{margin-bottom:14px;overflow:visible;break-inside:avoid}
      .row{break-inside:avoid}
      .panelhead,.labels{break-after:avoid}
    `
    root.append(style,document.querySelector('main').cloneNode(true))
    host.body.append(report)
  }
  const clearPrint=()=>host.getElementById('investo-print')?.remove()
  window.addEventListener('beforeprint',preparePrint)
  window.addEventListener('afterprint',clearPrint)
}
