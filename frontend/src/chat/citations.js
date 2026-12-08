// Citations v2 on the client: normalise legacy and v2 payloads, gate links and images, parse [n] (GRD-005, ADV-013).
import { pageName } from '../chatV2.js';

export const TIER_ORDER = ['canon', 'structured', 'dialogue', 'web_official', 'web_wiki', 'community', 'web'];

export const TIER_LABELS = {
  canon: 'Tư liệu gốc',
  structured: 'Dữ liệu game',
  dialogue: 'Lời thoại',
  web_official: 'Trang chính thức',
  web_wiki: 'Wiki trực tuyến',
  community: 'Cộng đồng',
  web: 'Web',
};

const NOT_CANON_TIERS = new Set(['web_official', 'web_wiki', 'community', 'web']);
const SOURCE_KIND_TIER = { structured: 'structured', dialogue: 'dialogue', web: 'web' };
const MARKER = /\[(\d{1,3})\](?!\()/g;
const MAX_QUOTE_CHARS = 600;
const SKIPPED_TAGS = new Set(['a', 'code', 'pre', 'cite-ref']);

export const isNotCanonTier = (tier) => NOT_CANON_TIERS.has(tier);

// Community posts are guesses, not just off-canon pages, so they get their own warning.
export const tierNote = (tier) => {
  if (tier === 'community') return 'giả thuyết của người chơi, chưa được xác nhận';
  return isNotCanonTier(tier) ? 'không phải tư liệu gốc' : '';
};

// The server numbers corpus claims only; a [n] pointing at a web source was written by the model.
export const markerIndexes = (citations) =>
  citations.filter((citation) => !isNotCanonTier(citation.tier)).map((citation) => citation.index);

// Credentials in a URL are a phishing vector, so such links are dropped rather than displayed.
export function safeHref(value) {
  if (typeof value !== 'string') return null;
  let url;
  try {
    url = new URL(value);
  } catch {
    return null;
  }
  const isWeb = url.protocol === 'https:' || url.protocol === 'http:';
  return isWeb && !url.username && !url.password ? url.href : null;
}

export function hostnameOf(href) {
  return href ? new URL(href).hostname.replace(/^www\./, '') : '';
}

function imagesPrefix(base) {
  const path = /^https?:\/\//i.test(base ?? '') ? new URL(base).pathname : (base ?? '');
  return `${path.replace(/\/$/, '')}/images/`;
}

// Only server paths under the API images route are shown, never an arbitrary remote picture.
export function safeImageSrc(value, base) {
  if (typeof value !== 'string' || !value.startsWith(imagesPrefix(base))) return null;
  const rest = value.slice(imagesPrefix(base).length);
  if (!rest || /[\\?#]/.test(rest) || rest.split('/').some((part) => part === '..' || part === '.')) return null;
  return /^https?:\/\//i.test(base ?? '') ? `${new URL(base).origin}${value}` : value;
}

function tierOf(raw, href) {
  if (TIER_ORDER.includes(raw.tier)) return raw.tier;
  if (SOURCE_KIND_TIER[raw.source_kind]) return SOURCE_KIND_TIER[raw.source_kind];
  return href && raw.source_kind !== 'wiki' ? 'web' : 'canon';
}

function titleOf(raw, href, index) {
  if (typeof raw.title === 'string' && raw.title.trim()) return raw.title.trim();
  if (href) return pageName(new URL(href));
  const legacy = raw.title_or_url;
  return typeof legacy === 'string' && legacy.trim() ? legacy.trim() : `Nguồn ${index}`;
}

function normalizeOne(raw, position, base) {
  const index = Number.isInteger(raw.index) && raw.index > 0 ? raw.index : position + 1;
  const href = safeHref(raw.url) ?? safeHref(raw.title_or_url);
  const imageSrc = safeImageSrc(raw.image?.url, base);
  return {
    index,
    evidenceId: raw.evidence_id ?? '',
    title: titleOf(raw, href, index),
    section: typeof raw.section === 'string' ? raw.section : '',
    quote: typeof raw.quote === 'string' ? raw.quote.slice(0, MAX_QUOTE_CHARS) : '',
    tier: tierOf(raw, href),
    href,
    hostname: hostnameOf(href),
    image: imageSrc ? { src: imageSrc, alt: raw.image.alt || '', attribution: raw.image.attribution || '' } : null,
  };
}

export function normalizeCitations(citations, base) {
  if (!Array.isArray(citations)) return [];
  const byIndex = new Map();
  citations.forEach((raw, position) => {
    if (!raw || typeof raw !== 'object') return;
    const citation = normalizeOne(raw, position, base);
    if (!byIndex.has(citation.index)) byIndex.set(citation.index, citation);
  });
  return [...byIndex.values()].sort((a, b) => a.index - b.index);
}

export function groupByTier(citations) {
  return TIER_ORDER
    .map((tier) => ({ tier, label: TIER_LABELS[tier], items: citations.filter((c) => c.tier === tier) }))
    .filter((group) => group.items.length);
}

// Unknown numbers stay plain text so the answer never links to a source that does not exist.
export function splitCitationMarkers(text, validIndexes) {
  const parts = [];
  let last = 0;
  for (const match of text.matchAll(MARKER)) {
    if (!validIndexes.has(Number(match[1]))) continue;
    if (match.index > last) parts.push({ type: 'text', value: text.slice(last, match.index) });
    parts.push({ type: 'cite', index: Number(match[1]) });
    last = match.index + match[0].length;
  }
  if (last < text.length) parts.push({ type: 'text', value: text.slice(last) });
  return parts;
}

function markerNodes(text, validIndexes) {
  return splitCitationMarkers(text, validIndexes).map((part) => (
    part.type === 'cite'
      ? { type: 'element', tagName: 'cite-ref', properties: { dataCite: String(part.index) }, children: [] }
      : { type: 'text', value: part.value }
  ));
}

// Rehype plugin: swaps [n] inside text nodes for <cite-ref>, leaving links and code untouched.
export function rehypeCitations({ indexes }) {
  const valid = new Set(indexes);
  const walk = (node) => {
    if (!node.children || SKIPPED_TAGS.has(node.tagName)) return;
    node.children = node.children.flatMap((child) => {
      if (child.type !== 'text') {
        walk(child);
        return [child];
      }
      return markerNodes(child.value, valid);
    });
  };
  return walk;
}
