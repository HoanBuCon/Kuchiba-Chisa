import { useEffect, useRef } from 'react';
import { X } from 'lucide-react';
import { NotCanonNote, TierBadge } from './TierBadge.jsx';
import './chat.css';

// Native <dialog> gives focus trapping, Esc and focus return for free.
export function CitationDialog({ citation, onClose }) {
  const ref = useRef(null);

  useEffect(() => {
    const dialog = ref.current;
    if (citation && !dialog.open) dialog.showModal();
    if (!citation && dialog.open) dialog.close();
  }, [citation]);

  const closeOnBackdrop = (event) => event.target === ref.current && onClose();

  return (
    <dialog
      ref={ref}
      className="cite-dialog"
      aria-labelledby="cite-dialog-title"
      onClose={onClose}
      onClick={closeOnBackdrop}
    >
      {citation && (
        <div className="cite-dialog-body">
          <button type="button" className="cite-dialog-close" aria-label="Đóng" onClick={onClose}>
            <X size={16} />
          </button>
          <h3 id="cite-dialog-title">[{citation.index}] {citation.title}</h3>
          {citation.section && <p className="cite-dialog-section">{citation.section}</p>}
          <p className="cite-dialog-tier"><TierBadge tier={citation.tier} /> <NotCanonNote tier={citation.tier} /></p>
          {citation.image && <img className="cite-dialog-image" src={citation.image.src} alt={citation.image.alt} />}
          {citation.quote && <blockquote>{citation.quote}</blockquote>}
          {citation.image?.attribution && <p className="cite-dialog-attribution">{citation.image.attribution}</p>}
          {citation.href && (
            <a className="cite-dialog-link" href={citation.href} target="_blank" rel="noopener noreferrer">
              Mở trang nguồn ↗
            </a>
          )}
        </div>
      )}
    </dialog>
  );
}
