import React, { useEffect, useState } from 'react';
import { Pause, Play, RotateCcw } from 'lucide-react';

function formatInr(amount) {
  return `₹${Number(amount || 0).toLocaleString('en-IN')}`;
}

export default function ReplaySlider({ alertId, replayData }) {
  const [selectedDay, setSelectedDay] = useState(21);
  const [isPlaying, setIsPlaying] = useState(false);

  const maxDay = replayData?.days?.length || 21;

  useEffect(() => {
    setSelectedDay(maxDay);
    setIsPlaying(false);
  }, [alertId, maxDay]);

  useEffect(() => {
    if (!isPlaying) return undefined;
    const timer = setInterval(() => {
      setSelectedDay((prev) => {
        if (prev >= maxDay) {
          setIsPlaying(false);
          return maxDay;
        }
        return prev + 1;
      });
    }, 280);
    return () => clearInterval(timer);
  }, [isPlaying, maxDay]);

  if (!replayData || !Array.isArray(replayData.days) || replayData.days.length === 0) {
    return <div className="preview-missing">Day 1–21 replay data unavailable.</div>;
  }

  const activeDay = Math.min(selectedDay, maxDay);
  const currentFrame = replayData.days[activeDay - 1] || replayData.days[0];
  const silentDay = replayData.silent_leak_day || 3;
  const basicDay = replayData.basic_alert_day || 21;
  const daysEarlier = Math.max(0, activeDay - silentDay);

  function handlePlayToggle() {
    if (isPlaying) {
      setIsPlaying(false);
      return;
    }
    if (activeDay >= maxDay) {
      setSelectedDay(1);
    }
    setIsPlaying(true);
  }

  return (
    <div className="replay-preview" data-alert-id={alertId}>
      <div className="replay-top">
        <div className="replay-summary">
          <span>
            Day <strong>{currentFrame.day}</strong>{' '}
            <span
              className={`replay-pill ${
                currentFrame.is_projected ? 'replay-pill--projected' : 'replay-pill--observed'
              }`}
            >
              {currentFrame.is_projected
                ? 'Projected savings (if fixed on Day 3)'
                : 'First 3 days (problem spotted)'}
            </span>
          </span>
          <span>
            Money lost if left unfixed:{' '}
            <strong className="loss-text">{formatInr(currentFrame.cumulative_loss_inr)}</strong>
          </span>
          <span>
            Money saved by catching it on Day {silentDay}:{' '}
            <strong className="action-text">{formatInr(currentFrame.saved_inr)}</strong>
          </span>
          <span>
            Caught <strong>{daysEarlier} days earlier</strong>
          </span>
        </div>

        <div className="replay-controls">
          <button type="button" className="btn btn--secondary btn--subtle" onClick={handlePlayToggle}>
            {isPlaying ? <Pause size={13} aria-hidden="true" /> : <Play size={13} aria-hidden="true" />}
            <span>{isPlaying ? 'Pause' : 'Play'}</span>
          </button>
          <button
            type="button"
            className="btn btn--secondary btn--subtle"
            onClick={() => {
              setIsPlaying(false);
              setSelectedDay(maxDay);
            }}
          >
            <RotateCcw size={13} aria-hidden="true" />
            <span>Day {maxDay}</span>
          </button>
        </div>
      </div>

      <div className="replay-markers">
        <span className="action-text">Day {silentDay}: SilentLeak spots &amp; stops the leak</span>
        <span className="chart-caption-muted">
          Day {basicDay}: When a normal total-sales alert would finally notice ({replayData.saved_pct}% loss prevented)
        </span>
      </div>

      <div className="replay-bars" aria-label="Select day 1 to 21">
        {replayData.days.map((d) => (
          <button
            key={d.day}
            type="button"
            className={`replay-day-bar ${
              d.is_projected ? 'replay-day-bar--projected' : 'replay-day-bar--observed'
            } ${d.day <= activeDay ? 'replay-day-bar--active' : ''} ${
              d.day === silentDay ? 'replay-day-bar--milestone' : ''
            }`}
            onClick={() => {
              setIsPlaying(false);
              setSelectedDay(d.day);
            }}
            title={`Day ${d.day}: ${d.is_projected ? 'Projected' : 'Observed'}`}
          >
            <span>{d.day}</span>
          </button>
        ))}
      </div>

      <div className="replay-slider-row">
        <label htmlFor="replay-day-range" className="chart-caption-muted">
          Scrub Day 1–{maxDay}
        </label>
        <input
          id="replay-day-range"
          type="range"
          min={1}
          max={maxDay}
          value={activeDay}
          onChange={(e) => {
            setIsPlaying(false);
            setSelectedDay(Number(e.target.value));
          }}
          className="replay-range"
        />
      </div>
    </div>
  );
}
