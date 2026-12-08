// Live step timeline state shared by the Advanced and Agentic modes (ADV-013, MON-013).

export const EMPTY_TIMELINE = { steps: [], evidence: [] };

const MAX_EVIDENCE_CHIPS = 12;

// Agentic can run several tools in one step, so the tool is part of the row key.
function stepKey(event) {
  return `${Number.isInteger(event.step) ? event.step : ''}:${event.tool ?? ''}`;
}

function upsertStep(steps, event) {
  const key = stepKey(event);
  const next = {
    key,
    tool: event.tool ?? '',
    status: event.status ?? 'started',
    message: typeof event.message === 'string' ? event.message : '',
    count: Number.isFinite(event.count) ? event.count : null,
    elapsedMs: Number.isFinite(event.elapsed_ms) ? event.elapsed_ms : null,
  };
  const at = steps.findIndex((step) => step.key === key);
  if (at < 0) return [...steps, next];
  return steps.map((step, i) => (i === at ? { ...step, ...next, message: next.message || step.message } : step));
}

export function timelineReducer(state, action) {
  if (action.type === 'reset') return EMPTY_TIMELINE;
  if (action.type === 'step') return { ...state, steps: upsertStep(state.steps, action.event) };
  if (action.type === 'evidence') {
    const { evidence_id: id, title, tier } = action.event;
    if (!id || state.evidence.some((item) => item.id === id)) return state;
    return { ...state, evidence: [...state.evidence, { id, title: title || '', tier: tier || '' }] };
  }
  return state;
}

export const visibleEvidence = (timeline) => timeline.evidence.slice(0, MAX_EVIDENCE_CHIPS);

export const formatSeconds = (ms) => `${(ms / 1000).toFixed(1).replace('.', ',')} s`;

export function timelineSummary(timeline, elapsedMs) {
  const total = formatSeconds(elapsedMs);
  const count = timeline.evidence.length;
  return count ? `Đã tra ${count} nguồn · ${total}` : `Đã xong · ${total}`;
}
