import React,{useEffect,useRef,useState} from 'react'
import {ChevronDown,Check} from 'lucide-react'

export default function QuickSelect({value,options,onChange,label,className='',disabled=false}) {
  const [open,setOpen]=useState(false)
  const [active,setActive]=useState(Math.max(0,options.findIndex(o=>o.value===value)))
  const root=useRef(null)
  const trigger=useRef(null)
  const rows=useRef([])
  const selected=Math.max(0,options.findIndex(o=>o.value===value))
  useEffect(()=>{
    if(!open)return
    const close=e=>{if(!root.current?.contains(e.target))setOpen(false)}
    const escape=e=>{
      if(e.key==='Escape'){
        e.preventDefault()
        setOpen(false)
        trigger.current?.focus()
      }
    }
    document.addEventListener('pointerdown',close)
    document.addEventListener('keydown',escape)
    rows.current[active]?.focus()
    return()=>{document.removeEventListener('pointerdown',close);document.removeEventListener('keydown',escape)}
  },[open])
  function activate(i) {
    const next=Math.max(0,Math.min(options.length-1,i))
    setActive(next)
    rows.current[next]?.focus()
  }
  function keydown(e) {
    if(e.key==='ArrowDown'||e.key==='ArrowUp'||e.key==='Enter'||e.key===' ') {
      e.preventDefault()
      if(!open){setActive(selected);setOpen(true);return}
      if(e.key==='ArrowDown')activate(active+1)
      else if(e.key==='ArrowUp')activate(active-1)
      else choose(options[active])
    } else if(e.key==='Home'){e.preventDefault();activate(0)}
    else if(e.key==='End'){e.preventDefault();activate(options.length-1)}
  }
  function choose(option) {
    onChange(option.value)
    setOpen(false)
    trigger.current?.focus()
  }
  return <div className={'quickSelect '+className} ref={root}
    onBlur={e=>{if(!e.currentTarget.contains(e.relatedTarget)) setOpen(false)}}>
    <button ref={trigger} type="button" className="quickTrigger" aria-label={label} disabled={disabled}
      aria-haspopup="listbox" aria-expanded={open} tabIndex={open ? -1 : 0} onKeyDown={keydown}
      onClick={()=>{if(!open)setActive(selected);setOpen(!open)}}>
      <span>{options[selected]?.label}</span><ChevronDown/>
    </button>
    {open&&!disabled&&<div className="quickOptions" role="listbox" aria-label={label}>
      {options.map((option,i)=><button type="button" role="option" aria-selected={option.value===value}
        ref={node=>rows.current[i]=node} key={option.value} tabIndex={i===active?0:-1}
        onFocus={()=>setActive(i)} onKeyDown={keydown} onClick={()=>choose(option)}>
        <span>{option.label}</span>{option.value===value&&<Check aria-hidden="true"/>}
      </button>)}
    </div>}
  </div>
}
