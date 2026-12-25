import { useCallback, useId, useMemo, useState } from 'react';
import { normalizeCitations } from './citations.js';
import { CitationDialog } from './CitationDialog.jsx';
import { CitedMarkdown } from './CitedMarkdown.jsx';
import { SourceGrid } from './SourceGrid.jsx';
import { StepTimeline } from './StepTimeline.jsx';
import './chat.css';

// Children (caption, picture) sit between the text and the sources, as before.
export function AnswerBody({ msg, apiBase, children }) {
  const messageKey = useId();
  const [openIndex, setOpenIndex] = useState(null);
  const citations = useMemo(() => normalizeCitations(msg.citations, apiBase), [msg.citations, apiBase]);
  const closeDialog = useCallback(() => setOpenIndex(null), []);
  const opened = citations.find((citation) => citation.index === openIndex) ?? null;

  return (
    <>
      {msg.timeline && <StepTimeline timeline={msg.timeline} elapsedMs={msg.timeline.elapsedMs} />}
      <div className="chisa-content">
        <CitedMarkdown text={msg.content} citations={citations} messageKey={messageKey} onOpen={setOpenIndex} />
      </div>
      {children}
      <SourceGrid citations={citations} onOpen={setOpenIndex} />
      <CitationDialog citation={opened} onClose={closeDialog} />
    </>
  );
}
