import React from 'react'
import {signed} from '../../format'

export default function AdtributorTree({tree}) {
  return <section className="tree">
    <h3>Root cause</h3>
    <p>Relative change</p>
    {tree.map(node => <div className={node.status} key={node.group}>
      <div className="heading"><b>{node.group}</b><strong>{signed(node.drop_pct)}%</strong></div>
      <small>{node.status === 'suppressed' ? 'Suppressed' : node.explains_pct == null ? 'Root cause' : 'Explains ' + node.explains_pct + '% of the drop'}</small>
      {node.explains_pct != null && <meter min="0" max="100" value={node.explains_pct} aria-label={node.group + ' share of the drop'}/>}
    </div>)}
    <p>The engine reports the smaller group when it explains enough of the parent’s loss.</p>
  </section>
}
