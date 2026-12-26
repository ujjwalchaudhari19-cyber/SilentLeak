import React from 'react'

export default function Brand({href = '#top', onClick}) {
  return <a className="brand" href={href} onClick={onClick}>
    <img src="/silentleak-mark.png" alt="" width="32" height="32" decoding="async" />
    SilentLeak
  </a>
}
