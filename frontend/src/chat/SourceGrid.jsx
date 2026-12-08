import { groupByTier, isNotCanonTier } from './citations.js';
import './chat.css';

function SourceCard({ citation, onOpen }) {
  return (
    <li>
      <button type="button" className="source-card" onClick={() => onOpen(citation.index)}>
        <span className="source-card-number">{citation.index}</span>
        {citation.image && <img src={citation.image.src} alt="" loading="lazy" decoding="async" />}
        <span className="source-card-text">
          <span className="source-card-title">{citation.title}</span>
          {citation.section && <span className="source-card-section">{citation.section}</span>}
          {citation.hostname && <span className="source-card-host">{citation.hostname}</span>}
        </span>
      </button>
    </li>
  );
}

export function SourceGrid({ citations, onOpen }) {
  const groups = groupByTier(citations);
  if (!groups.length) return null;
  return (
    <section className="source-grid" aria-label="Nguồn trích dẫn">
      {groups.map((group) => (
        <div key={group.tier} className="source-group">
          <h4>
            {group.label}
            {isNotCanonTier(group.tier) && <span className="not-canon-note">không phải tư liệu gốc</span>}
          </h4>
          <ul>
            {group.items.map((citation) => <SourceCard key={citation.index} citation={citation} onOpen={onOpen} />)}
          </ul>
        </div>
      ))}
    </section>
  );
}
