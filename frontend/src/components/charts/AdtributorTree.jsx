import React, { useState } from 'react';

export default function AdtributorTree({ tree }) {
  const [expandedGroup, setExpandedGroup] = useState(null);

  if (!Array.isArray(tree) || tree.length === 0) {
    return <div className="preview-missing">Root-cause tree data unavailable.</div>;
  }

  return (
    <div>
      <div className="adtributor-list">
        {tree.map((node, idx) => {
          const isRoot = node.status === 'root_cause';
          const isExpanded = expandedGroup === node.group;
          return (
            <div key={node.group} className="adtributor-item">
              <button
                type="button"
                className={`adtributor-row adtributor-row-btn ${isRoot ? 'adtributor-row--root' : ''}`}
                style={{ paddingLeft: `${12 + idx * 14}px` }}
                onClick={() => setExpandedGroup(isExpanded ? null : node.group)}
                aria-expanded={isExpanded}
              >
                <div className="adtributor-group">
                  {idx > 0 ? (
                    <span className="adtributor-branch" aria-hidden="true">
                      ↓
                    </span>
                  ) : null}
                  <span>{node.group}</span>
                </div>
                <div className="adtributor-right">
                  <span className="adtributor-drop">
                    {Number(node.drop_pct).toFixed(1)}% relative change
                  </span>
                  {isRoot ? (
                    <span className="adtributor-tag adtributor-tag--root">
                      Explains {Number(node.explains_pct).toFixed(0)}% of the drop
                    </span>
                  ) : (
                    <span className="adtributor-tag">Suppressed</span>
                  )}
                </div>
              </button>
              {isExpanded ? (
                <div
                  className="adtributor-detail"
                  style={{ paddingLeft: `${12 + idx * 14}px` }}
                >
                  {isRoot
                    ? `Root-cause slice: explains ${Number(node.explains_pct).toFixed(1)}% of parent loss (≥ 80% threshold).`
                    : 'Suppressed because a narrower child slice explains at least 80% of this group’s loss.'}
                </div>
              ) : null}
            </div>
          );
        })}
      </div>
      <p className="adtributor-rule-note">
        Reports the smaller group when it explains at least 80% of the parent&apos;s loss.
      </p>
    </div>
  );
}
