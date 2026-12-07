import test from 'node:test';
import assert from 'node:assert/strict';
import {
  formatCoreResponse,
  formatCoreResponseParts,
  splitDiscordMessage,
  splitWithFooter,
} from '../src/utils/reply.js';

const MAX = 300;
const EMOTIONS = { trust: 0.5, attachment: 0.4, joy: 0.2 };

const fenceCount = (chunk) => chunk.split('\n').filter((l) => /^\s{0,3}```/.test(l)).length;

test('long fenced code block is split with balanced fences and language kept', () => {
  const code = Array.from({ length: 60 }, (_, i) => `int v${i} = ${i};`).join('\n');
  const text = `Intro\n\n\`\`\`cpp\n${code}\n\`\`\`\n\nOutro`;
  const chunks = splitDiscordMessage(text, MAX);

  assert.ok(chunks.length > 2);
  for (const chunk of chunks) {
    assert.ok(chunk.length <= MAX, `chunk too long: ${chunk.length}`);
    assert.equal(fenceCount(chunk) % 2, 0);
  }
  assert.ok(chunks[1].startsWith('```cpp\n'));
});

test('footer is never split and carries no code fence', () => {
  const answer = 'Xin chào Senpai. '.repeat(40).trim();
  const { footer } = formatCoreResponseParts(answer, EMOTIONS, null);
  const chunks = splitWithFooter(answer, footer, MAX);

  assert.equal(chunks.filter((c) => c.includes(footer)).length, 1);
  assert.ok(chunks.every((c) => c.length <= MAX));
  assert.ok(chunks.every((c) => !c.includes('```')));
});

test('footer goes to its own chunk when the last chunk is full', () => {
  const answer = 'a'.repeat(MAX);
  const { footer } = formatCoreResponseParts(answer, EMOTIONS, null);
  const chunks = splitWithFooter(answer, footer, MAX);

  assert.equal(chunks.at(-1), footer);
});

test('short reply keeps text and renders emotions as blockquote', () => {
  const out = formatCoreResponse('Chào', EMOTIONS, null);

  assert.ok(out.startsWith('Chào\n\n**[Trạng thái Cảm xúc]**\n> '));
  assert.ok(!out.includes('```'));
  assert.deepEqual(splitWithFooter('Chào', '', MAX), ['Chào']);
});

test('splitting inside a code block keeps the indentation of the next line', () => {
  const body = Array.from({ length: 40 }, (_, i) => `    indented_line_${i} = ${i}`).join('\n');
  const chunks = splitDiscordMessage(`\`\`\`py\n${body}\n\`\`\``, 300);
  for (const chunk of chunks.slice(1)) {
    const firstCodeLine = chunk.split('\n')[1];
    assert.ok(firstCodeLine.startsWith('    '), firstCodeLine);
  }
});
