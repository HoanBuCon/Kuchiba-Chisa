import { EmbedBuilder } from 'discord.js';

// Citations v2 sources embed (GRD-005, ADV-013). Limits: embed description 4096, 10 lines fit with room to spare.
const MAX_SOURCES = 10;
const MAX_TITLE_CHARS = 80;
const MAX_URL_CHARS = 300;
const EMBED_COLOR = '#ffb6c1';
const EMBED_TITLE = 'Nguồn';
const NOT_CANON_TIERS = new Set(['web_official', 'web_wiki', 'community', 'web']);
const NOT_CANON_TAG = ' · web, không phải tư liệu gốc';
const COMMUNITY_TAG = ' · cộng đồng, giả thuyết chưa được xác nhận';
const MARKDOWN_SPECIALS = /[\\`*_~|>[\]()]/g;

// Credentials in a URL are a phishing vector, so such links are dropped rather than shown.
function safeUrl(value) {
  if (typeof value !== 'string') return null;
  try {
    const url = new URL(value);
    const isWeb = url.protocol === 'https:' || url.protocol === 'http:';
    return isWeb && !url.username && !url.password && url.href.length <= MAX_URL_CHARS ? url.href : null;
  } catch {
    return null;
  }
}

function pageName(url) {
  const last = new URL(url).pathname.split('/').filter(Boolean).pop();
  return last ? decodeURIComponent(last).replace(/_/g, ' ') : new URL(url).hostname;
}

function titleOf(citation, url, index) {
  const raw = [citation.title, citation.title_or_url].find((value) => typeof value === 'string' && value.trim() && !safeUrl(value));
  if (raw) return raw.trim().replace(/\s+/g, ' ');
  return url ? pageName(url) : `Nguồn ${index}`;
}

// Community posts are guesses, not just off-canon pages, so they get their own warning.
function tagOf(citation) {
  if (citation.tier === 'community') return COMMUNITY_TAG;
  return isNotCanon(citation) ? NOT_CANON_TAG : '';
}

function isNotCanon(citation) {
  return NOT_CANON_TIERS.has(citation.tier) || (!citation.tier && citation.source_kind === 'web');
}

function describe(citation, position) {
  const index = Number.isInteger(citation.index) && citation.index > 0 ? citation.index : position + 1;
  const url = safeUrl(citation.url) ?? safeUrl(citation.title_or_url);
  const title = titleOf(citation, url, index).slice(0, MAX_TITLE_CHARS).replace(MARKDOWN_SPECIALS, '\\$&');
  return { index, line: `[${index}] ${title}${url ? ` — ${url}` : ''}${tagOf(citation)}` };
}

export function formatSourceLines(citations) {
  if (!Array.isArray(citations)) return [];
  const seen = new Set();
  return citations
    .filter((citation) => citation && typeof citation === 'object')
    .map(describe)
    .filter(({ index }) => !seen.has(index) && seen.add(index))
    .sort((a, b) => a.index - b.index)
    .slice(0, MAX_SOURCES)
    .map(({ line }) => line);
}

export function buildSourcesEmbed(citations) {
  const lines = formatSourceLines(citations);
  if (!lines.length) return null;
  return new EmbedBuilder().setTitle(EMBED_TITLE).setDescription(lines.join('\n')).setColor(EMBED_COLOR);
}
