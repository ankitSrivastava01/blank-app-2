export function sip(amount, annual, years) {
  if (![amount, annual, years].every(Number.isFinite) || amount <= 0 || annual <= -100 ||
      years <= 0 || !Number.isInteger(years)) throw new RangeError()
  const months = years * 12
  const growth = Math.log1p(annual / 100) / 12
  return growth === 0 ? amount * months : amount * Math.expm1(growth * months) / Math.expm1(growth)
}

export function cagr(start, end, years) {
  if (![start, end, years].every(Number.isFinite) || start <= 0 || end < 0 || years <= 0)
    throw new RangeError()
  return 100 * (Math.pow(end / start, 1 / years) - 1)
}

function setup(form) {
  const money = new Intl.NumberFormat('en-IN', {style: 'currency', currency: 'INR'})
  const output = form.querySelector('output')
  const inputs = [...form.querySelectorAll('input')]
  function calculate() {
    const [first, second, years] = inputs.map(i => i.valueAsNumber)
    if (form.dataset.kind === 'sip') {
      const total = sip(first, second, years)
      const paid = first * years * 12
      output.textContent = 'Projected value ' + money.format(total) + '\nContributed ' +
        money.format(paid) + '\nEstimated change ' + money.format(total - paid)
    } else {
      output.textContent = 'Compound annual growth rate ' +
        cagr(first, second, years).toLocaleString('en-IN', {maximumFractionDigits: 2}) + '%'
    }
  }
  form.querySelector('button').disabled = false
  form.addEventListener('input', () => { output.textContent = '' })
  form.addEventListener('submit', event => { event.preventDefault(); calculate() })
  calculate()
}
if (typeof document !== 'undefined') setup(document.getElementById('calculator'))
