import { TIER_LABELS, isNotCanonTier } from './citations.js';
import './chat.css';

export function TierBadge({ tier }) {
  return <span className={`tier-badge tier-${tier}`}>{TIER_LABELS[tier]}</span>;
}

export function NotCanonNote({ tier }) {
  return isNotCanonTier(tier) ? <span className="not-canon-note">không phải tư liệu gốc</span> : null;
}
