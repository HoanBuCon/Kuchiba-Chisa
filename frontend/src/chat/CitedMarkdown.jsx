import { useMemo, useState } from 'react';
import ReactMarkdown from 'react-markdown';
import { rehypeCitations } from './citations.js';
import { TierBadge } from './TierBadge.jsx';
import './chat.css';

const PREVIEW_QUOTE_CHARS = 180;

// Spans only: the preview sits inside a paragraph, where block elements would be invalid.
function PreviewCard({ id, citation }) {
  const quote = citation.quote.length > PREVIEW_QUOTE_CHARS
    ? `${citation.quote.slice(0, PREVIEW_QUOTE_CHARS)}…`
    : citation.quote;
  return (
    <span className="cite-preview" role="tooltip" id={id}>
      {citation.image && <img src={citation.image.src} alt={citation.image.alt} loading="lazy" decoding="async" />}
      <span className="cite-preview-title">{citation.title}</span>
      {citation.section && <span className="cite-preview-section">{citation.section}</span>}
      {quote && <span className="cite-preview-quote">{quote}</span>}
      <TierBadge tier={citation.tier} />
    </span>
  );
}

function CitationMarker({ citation, previewId, onOpen }) {
  const [previewing, setPreviewing] = useState(false);
  const hide = () => setPreviewing(false);
  return (
    <span className="cite-anchor" onMouseEnter={() => setPreviewing(true)} onMouseLeave={hide}>
      <button
        type="button"
        className="cite-pill"
        aria-label={`Nguồn ${citation.index}: ${citation.title}`}
        aria-describedby={previewing ? previewId : undefined}
        onFocus={() => setPreviewing(true)}
        onBlur={hide}
        onKeyDown={(event) => event.key === 'Escape' && hide()}
        onClick={() => onOpen(citation.index)}
      >
        {citation.index}
      </button>
      {previewing && <PreviewCard id={previewId} citation={citation} />}
    </span>
  );
}

export function CitedMarkdown({ text, citations, messageKey, onOpen }) {
  const indexes = useMemo(() => citations.map((citation) => citation.index), [citations]);
  const components = useMemo(() => ({
    'cite-ref': ({ 'data-cite': value }) => {
      const citation = citations.find((item) => item.index === Number(value));
      return citation
        ? <CitationMarker citation={citation} previewId={`${messageKey}-preview-${value}`} onOpen={onOpen} />
        : null;
    },
  }), [citations, messageKey, onOpen]);

  return (
    <ReactMarkdown rehypePlugins={[[rehypeCitations, { indexes }]]} components={components}>
      {text}
    </ReactMarkdown>
  );
}
