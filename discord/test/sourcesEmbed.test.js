import test from 'node:test';
import assert from 'node:assert/strict';
import { buildSourcesEmbed, formatSourceLines } from '../src/utils/sources.js';
import { replyWithChunks } from '../src/utils/reply.js';

const WIKI = 'https://wutheringwaves.fandom.com/wiki/Chisa_(Resonator)';

test('v2 citations become numbered lines with a web tag only for web tiers', () => {
  const lines = formatSourceLines([
    { index: 1, title: 'Chisa', url: WIKI, tier: 'canon' },
    { index: 2, title: 'Wiki', url: WIKI, tier: 'web_wiki' },
    { index: 3, title: 'Reddit', url: 'https://example.test/r/x', tier: 'community' },
  ]);
  assert.equal(lines[0], `[1] Chisa — ${new URL(WIKI).href}`);
  assert.match(lines[1], /^\[2\] Wiki — https:.* · web, không phải tư liệu gốc$/);
  assert.match(lines[2], / · cộng đồng, giả thuyết chưa được xác nhận$/);
});

test('a cited web source keeps its number and carries the web tag, like the neutral web tier', () => {
  const lines = formatSourceLines([
    { index: 1, title: 'Chisa', url: WIKI, tier: 'web' },
    { index: 2, title: 'Chisa', url: WIKI, tier: 'canon' },
  ]);
  assert.match(lines[0], /^\[1\] Chisa — https:.* · web, không phải tư liệu gốc$/);
  assert.equal(lines[1], `[2] Chisa — ${new URL(WIKI).href}`);
});

test('legacy citations are numbered by array order and titled from the URL', () => {
  const lines = formatSourceLines([
    { evidence_id: 'e1', title_or_url: WIKI, source_kind: 'web' },
    { evidence_id: 'e2', title_or_url: 'Tên trang', source_kind: 'wiki' },
  ]);
  assert.match(lines[0], /^\[1\] Chisa \\\(Resonator\\\) — https:.*không phải tư liệu gốc$/);
  assert.equal(lines[1], '[2] Tên trang');
});

test('unsafe links are dropped, titles are escaped and the list is capped at 10', () => {
  const [unsafe] = formatSourceLines([{ index: 1, title: '*x* [y]', url: 'javascript:alert(1)' }]);
  assert.equal(unsafe, '[1] \\*x\\* \\[y\\]');
  const many = Array.from({ length: 14 }, (_, i) => ({ index: i + 1, title: `T${i}`, url: WIKI }));
  assert.equal(formatSourceLines(many).length, 10);
});

test('embed stays within Discord limits and is absent without citations', () => {
  assert.equal(buildSourcesEmbed([]), null);
  assert.equal(buildSourcesEmbed(undefined), null);
  const long = Array.from({ length: 10 }, (_, i) => ({ index: i + 1, title: 'x'.repeat(500), url: WIKI, tier: 'community' }));
  const embed = buildSourcesEmbed(long).toJSON();
  assert.equal(embed.title, 'Nguồn');
  assert.ok(embed.description.length <= 4096);
});

function fakeContext() {
  const sent = [];
  return { sent, reply: async (o) => sent.push(o), channel: { send: async (o) => sent.push(o) } };
}

test('the sources embed rides on the last chunk only', async () => {
  const context = fakeContext();
  const client = { services: { config: { reply: { maxChars: 120 } } } };
  const answer = 'Chisa trả lời rất dài. '.repeat(20);
  await replyWithChunks(context, answer, null, client, [], [{ index: 1, title: 'Chisa', url: WIKI }]);
  assert.ok(context.sent.length > 1);
  context.sent.slice(0, -1).forEach((message) => assert.equal(message.embeds, undefined));
  assert.equal(context.sent.at(-1).embeds.length, 1);
});

test('no citations means no embed', async () => {
  const context = fakeContext();
  await replyWithChunks(context, 'Chào Senpai.', null, { services: {} });
  assert.equal(context.sent[0].embeds, undefined);
});
