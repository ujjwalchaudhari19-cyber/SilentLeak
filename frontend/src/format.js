export const money = value => '₹' + value.toLocaleString('en-IN', {maximumFractionDigits:0})
export const compact = value => value >= 100000 ? '₹' + (value/100000).toFixed(2).replace(/0$/, '') + 'L' : '₹' + (value/1000).toFixed(1) + 'k'
export const date = value => new Date(value + 'T00:00:00').toLocaleDateString('en-GB', {day:'numeric',month:'short'})
export const signed = value => (value < 0 ? '−' : '+') + Math.abs(value)
export const status = {open:'Open',confirmed_leak:'Confirmed',false_alarm:'False alarm'}
