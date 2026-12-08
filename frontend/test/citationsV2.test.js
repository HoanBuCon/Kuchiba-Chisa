import assert from 'node:assert/strict';
import { test } from 'node:test';
import { createElement } from 'react';
import { renderToStaticMarkup } from 'react-dom/server';
import ReactMarkdown from 'react-markdown';

import {
  groupByTier,
  markerIndexes,
  normalizeCitations,
  rehypeCitations,
  safeHref,
  safeImageSrc,
  splitCitationMarkers,
} from '../src/chat/citations.js';
import {
  EMPTY_TIMELINE,
  timelineReducer,
  timelineSummary,
  visibleEvidence,
} from '../src/chat/steps.js';
import { streamTurn } from '../src/chatV2.js';

const BASE = '/api/v2';
const valid = (...numbers) => new Set(numbers);

test('splitCitationMarkers turns known numbers into markers and keeps unknown ones as text', () => {
  assert.deepEqual(splitCitationMarkers('Chisa [1] và [7].', valid(1)), [
    { type: 'text', value: 'Chisa ' },
    { type: 'cite', index: 1 },
    { type: 'text', value: ' và [7].' },
  ]);
});

test('splitCitationMarkers handles adjacent markers', () => {
  const parts = splitCitationMarkers('Đúng [1][2]', valid(1, 2));
  assert.deepEqual(parts.map((part) => part.index ?? part.value), ['Đúng ', 1, 2]);
});

test('splitCitationMarkers leaves a markdown link label alone', () => {
  assert.deepEqual(splitCitationMarkers('[1](https://example.com)', valid(1)), [
    { type: 'text', value: '[1](https://example.com)' },
  ]);
});

const render = (text, indexes) => renderToStaticMarkup(createElement(
  ReactMarkdown,
  {
    rehypePlugins: [[rehypeCitations, { indexes }]],
    components: { 'cite-ref': (props) => createElement('b', { 'data-n': props['data-cite'] }) },
  },
  text,
));

test('rehypeCitations replaces markers in text but not inside links or code', () => {
  const html = render('Có [1] và [text [1]](https://example.com) và `x [1]`', [1]);
  assert.equal(html.match(/<b data-n="1">/g).length, 1);
  assert.match(html, /<a href="https:\/\/example.com">text \[1\]<\/a>/);
  assert.match(html, /<code>x \[1\]<\/code>/);
});

test('rehypeCitations does nothing without citations', () => {
  assert.doesNotMatch(render('Chỉ [1] thôi', []), /<b /);
});

test('safeHref accepts plain http(s) links only', () => {
  assert.equal(safeHref('https://wutheringwaves.fandom.com/wiki/Chisa'), 'https://wutheringwaves.fandom.com/wiki/Chisa');
  assert.equal(safeHref('javascript:alert(1)'), null);
  assert.equal(safeHref('data:text/html,x'), null);
  assert.equal(safeHref('https://user:pw@example.com/'), null);
  assert.equal(safeHref('wiki:123:4'), null);
  assert.equal(safeHref(undefined), null);
});

test('safeImageSrc accepts only paths under the API images route', () => {
  assert.equal(safeImageSrc('/api/v2/images/abc.webp', BASE), '/api/v2/images/abc.webp');
  assert.equal(safeImageSrc('https://evil.example/api/v2/images/a', BASE), null);
  assert.equal(safeImageSrc('//evil.example/api/v2/images/a', BASE), null);
  assert.equal(safeImageSrc('/api/v2/images/../secret', BASE), null);
  assert.equal(safeImageSrc('/other/a.png', BASE), null);
});

test('safeImageSrc prefixes the origin of an absolute API base', () => {
  assert.equal(
    safeImageSrc('/api/v2/images/a.png', 'https://api.example.test/api/v2'),
    'https://api.example.test/api/v2/images/a.png',
  );
});

test('normalizeCitations numbers legacy payloads by array order and derives a title', () => {
  const [first, second] = normalizeCitations([
    { evidence_id: 'e1', title_or_url: 'https://wutheringwaves.fandom.com/wiki/Chisa_(Resonator)', source_kind: 'web', quote: 'q' },
    { evidence_id: 'e2', title_or_url: 'Tên trang', source_kind: 'wiki' },
  ], BASE);
  assert.equal(first.index, 1);
  assert.equal(first.title, 'Chisa (Resonator)');
  assert.equal(first.tier, 'web');
  assert.equal(second.index, 2);
  assert.equal(second.title, 'Tên trang');
  assert.equal(second.href, null);
  assert.equal(second.tier, 'canon');
});

test('normalizeCitations keeps v2 fields and drops unsafe ones', () => {
  const [citation] = normalizeCitations([{
    index: 3,
    title: 'Chisa',
    url: 'javascript:alert(1)',
    title_or_url: 'x',
    tier: 'web_wiki',
    image: { url: 'https://evil.example/a.png', alt: 'a' },
  }], BASE);
  assert.equal(citation.index, 3);
  assert.equal(citation.href, null);
  assert.equal(citation.image, null);
  assert.equal(citation.tier, 'web_wiki');
});

test('normalizeCitations tolerates junk and duplicate indexes', () => {
  assert.deepEqual(normalizeCitations(null, BASE), []);
  const result = normalizeCitations([{ index: 1, title: 'A' }, null, { index: 1, title: 'B' }], BASE);
  assert.deepEqual(result.map((item) => item.title), ['A']);
});

test('groupByTier follows the display order and skips empty tiers', () => {
  const groups = groupByTier(normalizeCitations([
    { index: 1, tier: 'community', title: 'C' },
    { index: 2, tier: 'canon', title: 'A' },
  ], BASE));
  assert.deepEqual(groups.map((group) => group.tier), ['canon', 'community']);
});

test('timelineReducer upserts steps by number and keeps the message', () => {
  let state = timelineReducer(EMPTY_TIMELINE, { type: 'step', event: { step: 2, tool: 'retrieve', status: 'started', message: 'Đang tra' } });
  state = timelineReducer(state, { type: 'step', event: { step: 2, tool: 'retrieve', status: 'done', count: 6, elapsed_ms: 820 } });
  assert.equal(state.steps.length, 1);
  assert.deepEqual(
    [state.steps[0].status, state.steps[0].message, state.steps[0].count, state.steps[0].elapsedMs],
    ['done', 'Đang tra', 6, 820],
  );
});

test('timelineReducer collects evidence once and caps the chips', () => {
  let state = EMPTY_TIMELINE;
  for (let i = 0; i < 20; i += 1) {
    state = timelineReducer(state, { type: 'evidence', event: { evidence_id: `e${i % 15}`, title: `T${i}` } });
  }
  assert.equal(state.evidence.length, 15);
  assert.equal(visibleEvidence(state).length, 12);
  assert.equal(timelineReducer(state, { type: 'reset' }), EMPTY_TIMELINE);
});

test('timelineSummary reads sources and seconds with a decimal comma', () => {
  const state = timelineReducer(EMPTY_TIMELINE, { type: 'evidence', event: { evidence_id: 'e1', title: 'A' } });
  assert.equal(timelineSummary(state, 3200), 'Đã tra 1 nguồn · 3,2 s');
  assert.equal(timelineSummary(EMPTY_TIMELINE, 900), 'Đã xong · 0,9 s');
});

test('streamTurn forwards agent.step and evidence.added events', async () => {
  const encoder = new TextEncoder();
  const frame = (name, data) => encoder.encode(`event: ${name}\ndata: ${JSON.stringify(data)}\n\n`);
  const body = new ReadableStream({
    start(controller) {
      controller.enqueue(frame('agent.step', { step: 1, tool: 'understand', status: 'started' }));
      controller.enqueue(frame('evidence.added', { evidence_id: 'e1', title: 'Chisa' }));
      controller.enqueue(frame('turn.completed', { response: 'ok', citations: [] }));
      controller.close();
    },
  });
  const steps = [];
  const evidence = [];
  const result = await streamTurn({
    base: BASE,
    accessToken: 't',
    body: {},
    onStep: (data) => steps.push(data.tool),
    onEvidence: (data) => evidence.push(data.evidence_id),
    fetchImpl: async () => new Response(body, { status: 200 }),
  });
  assert.equal(result.response, 'ok');
  assert.deepEqual([steps, evidence], [['understand'], ['e1']]);
});

test('only corpus citations can become markers, so a model-written [n] never points at the web', () => {
  const citations = [
    { index: 1, tier: 'canon' },
    { index: 2, tier: 'dialogue' },
    { index: 3, tier: 'community' },
    { index: 4, tier: 'web_wiki' },
  ];
  assert.deepEqual(markerIndexes(citations), [1, 2]);
});
