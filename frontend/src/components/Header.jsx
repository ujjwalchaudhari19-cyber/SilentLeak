import React, {useEffect, useRef, useState} from 'react'
import Brand from './Brand'
import {ShieldCheck, ShieldQuestion, UserRound, LogOut, ChevronDown} from 'lucide-react'
import QuickSelect from './QuickSelect'
function AccountMenu({session, onSignOut, busy}) {
  const [open, setOpen] = useState(false)
  const menu = useRef(null)
  const trigger = useRef(null)
  const name = session.name?.trim() || session.email?.split('@')[0] || 'Account'
  const initials = name.split(/\s+/).slice(0,2).map(part => part[0]).join('').toUpperCase()
  useEffect(() => {
    if (!open) return
    const dismiss = event => {
      if (!menu.current?.contains(event.target)) setOpen(false)
    }
    document.addEventListener('pointerdown', dismiss)
    document.addEventListener('focusin', dismiss)
    return () => {
      document.removeEventListener('pointerdown', dismiss)
      document.removeEventListener('focusin', dismiss)
    }
  }, [open])
  return <div className="userMenu" ref={menu} onKeyDown={event => {
    if (event.key === 'Escape') {
      setOpen(false)
      trigger.current.focus()
    }
  }}>
    <button ref={trigger} className="userToggle" aria-label="Account menu" aria-expanded={open}
      onClick={() => setOpen(!open)}>
      <b aria-hidden="true">{initials}</b><span>{name}</span><ChevronDown/>
    </button>
    {open && <div className="userPopover">
      <strong>{name}</strong><p>{session.email}</p>
      <button disabled={busy} onClick={() => {setOpen(false); onSignOut()}}><LogOut/>Sign out</button>
    </div>}
  </div>
}

export default function Header({session, verified, onLogin, onSignOut, busy, workspaces=[], workspace="", onWorkspace=()=>{}, onBrand}) {
  return <header><div className="wrap nav">
    <Brand href="#dashboard" onClick={onBrand ? e => { e.preventDefault(); onBrand() } : undefined}/>
    {workspaces.length>1 && <QuickSelect label="Workspace" disabled={busy} value={workspace} onChange={onWorkspace}
      options={workspaces.map(w=>({value:w.id,label:w.name+' · '+w.role}))}/>}
    <div className="privacy">{verified ? <ShieldCheck/> : <ShieldQuestion/>}{verified ? 'Zero raw data retained' : verified === null ? 'Privacy check pending' : 'Privacy status unverified'}</div>
    {session?.mode === 'user' ? <AccountMenu session={session} onSignOut={onSignOut} busy={busy}/> :
      <div className="account">
        <span><UserRound/>Guest</span>
        <button disabled={!!busy} onClick={onLogin}>Sign in</button>
      </div>}
  </div></header>
}
