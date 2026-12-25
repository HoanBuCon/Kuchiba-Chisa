import { useState } from 'react';
import { Check, ChevronDown, ChevronRight, Loader2, Minus } from 'lucide-react';
import { formatSeconds, timelineSummary, visibleEvidence } from './steps.js';
import './chat.css';

const STATUS_ICONS = {
  started: <Loader2 size={14} className="step-spin" aria-label="Đang chạy" />,
  done: <Check size={14} aria-label="Xong" />,
  skipped: <Minus size={14} aria-label="Bỏ qua" />,
};

function StepRow({ step }) {
  return (
    <li className={`step-row step-${step.status}`}>
      <span className="step-icon">{STATUS_ICONS[step.status] ?? STATUS_ICONS.started}</span>
      <span className="step-message">{step.message}</span>
      {step.count != null && step.status === 'done' && <span className="step-count">{step.count}</span>}
      {step.elapsedMs != null && <span className="step-time">{formatSeconds(step.elapsedMs)}</span>}
    </li>
  );
}

function EvidenceChips({ timeline }) {
  if (!timeline.evidence.length) return null;
  return (
    <ul className="step-chips" aria-label="Nguồn đã tra">
      {visibleEvidence(timeline).map((item) => (
        <li key={item.id} className="step-chip">{item.title || item.id}</li>
      ))}
    </ul>
  );
}

function StepList({ timeline }) {
  return (
    <>
      <ol className="step-list">
        {timeline.steps.map((step) => <StepRow key={step.key} step={step} />)}
      </ol>
      <EvidenceChips timeline={timeline} />
    </>
  );
}

// While live the list stays open; once finished it folds into one line that can be reopened.
export function StepTimeline({ timeline, elapsedMs = null }) {
  const [expanded, setExpanded] = useState(false);
  if (!timeline.steps.length && !timeline.evidence.length) return null;

  if (elapsedMs == null) {
    return <div className="step-timeline" aria-live="polite"><StepList timeline={timeline} /></div>;
  }
  return (
    <div className="step-timeline step-timeline-done">
      <button
        type="button"
        className="step-summary"
        aria-expanded={expanded}
        onClick={() => setExpanded((open) => !open)}
      >
        {expanded ? <ChevronDown size={14} /> : <ChevronRight size={14} />}
        {timelineSummary(timeline, elapsedMs)}
      </button>
      {expanded && <StepList timeline={timeline} />}
    </div>
  );
}
