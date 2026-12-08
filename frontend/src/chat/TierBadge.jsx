import { TIER_LABELS, tierNote } from './citations.js';
import './chat.css';

export function TierBadge({ tier }) {
  return <span className={`tier-badge tier-${tier}`}>{TIER_LABELS[tier]}</span>;
}

export function NotCanonNote({ tier }) {
  const note = tierNote(tier);
  return note ? <span className="not-canon-note">{note}</span> : null;
}
