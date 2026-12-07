// Chat through /api/v2: stays behind its flag, is idempotent, and leaves v1-only messages alone.
import assert from 'node:assert/strict';
import test from 'node:test';

const { CoreRagClient, discordTurnId, parseTurnEvents } = await import(
  '../src/services/coreRagClient.js'
);

const sse = (name, data) => `event: ${name}\ndata: ${JSON.stringify(data)}\n\n`;
const COMPLETED = sse('turn.completed', { response: 'Dạ Senpai.', emotions: { joy: 0.5 } });

const tokenClaims = (headers) =>
  JSON.parse(Buffer.from(headers.authorization.split('.')[1], 'base64url').toString());

function clientWith(body, { enabled = true } = {}) {
  const client = new CoreRagClient();
  client.chatV2Enabled = enabled;
  const calls = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    calls.push({ url, method: options.method, claims: tokenClaims(options.headers), body: options.body ? JSON.parse(options.body) : null });
    return new Response(body, { status: 200 });
  };
  return { client, calls, restore: () => { globalThis.fetch = original; } };
}

const ASK = { discordUserId: 'discord-user-1', guildId: 'g1', channelId: 'c1', message: 'Chào em', username: 'n' };

test('the same Discord message always gets the same valid turn id', () => {
  const id = discordTurnId('123456');

  assert.equal(id, discordTurnId('123456'));
  assert.notEqual(id, discordTurnId('123457'));
  assert.match(id, /^[0-9a-f]{8}-[0-9a-f]{4}-5[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/);
});

test('a message without an id still gets a valid unique turn id', () => {
  assert.notEqual(discordTurnId(null), discordTurnId(null));
});

test('turn events are parsed across LF and CRLF', () => {
  const events = parseTurnEvents(`event: token\r\ndata: {"delta":"a"}\r\n\r\n${COMPLETED}`);

  assert.deepEqual(events.map((item) => item.event), ['token', 'turn.completed']);
});

test('with the flag on, a plain message goes to v2 and returns the final reply', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);

  const result = await client.ask({ ...ASK, messageId: '42' });

  assert.match(calls[0].url, /\/api\/v2\/chat\/turns$/);
  assert.equal(calls[0].body.turn_id, discordTurnId('42'));
  assert.equal(result.response, 'Dạ Senpai.');
  assert.deepEqual(result.emotions, { joy: 0.5 });
});

test('with the flag off, messages stay on v1', async (t) => {
  const { client, calls, restore } = clientWith('{"response":"v1"}', { enabled: false });
  t.after(restore);

  const result = await client.ask(ASK);

  assert.match(calls[0].url, /\/api\/v1\/chat$/);
  assert.equal(result.response, 'v1');
});

test('messages with images or a reply reference stay on v1', () => {
  const client = new CoreRagClient();
  client.chatV2Enabled = true;

  assert.equal(client.usesChatV2({ images: ['a.png'] }), false);
  assert.equal(client.usesChatV2({ isEphemeralReference: true }), false);
  assert.equal(client.usesChatV2({}), true);
});

test('a failed turn returns its voice constant', async (t) => {
  const { client, restore } = clientWith(sse('turn.failed', { code: 'LLMError', message: 'Hic.' }));
  t.after(restore);

  assert.equal((await client.ask(ASK)).response, 'Hic.');
});

test('a stream with no final event throws', async (t) => {
  const { client, restore } = clientWith(sse('token', { delta: 'x' }));
  t.after(restore);

  await assert.rejects(client.ask(ASK), /without a final event/);
});

test('v2 and v1 chat sign the token with the Discord user id, not a per-guild id', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);

  await client.ask(ASK);
  await client.ask({ ...ASK, isEphemeralReference: true });

  assert.match(calls[0].url, /\/api\/v2\/chat\/turns$/);
  assert.match(calls[1].url, /\/api\/v1\/chat$/);
  for (const call of calls) {
    assert.equal(call.claims.sub, 'discord-user-1');
    assert.equal(call.claims.tenant_id, 'g1');
    assert.deepEqual(call.claims.scopes, ['chat:write']);
  }
});

test('clear signs the token and addresses the memory with the Discord user id', async (t) => {
  const { client, calls, restore } = clientWith('{"status":"ok"}');
  t.after(restore);

  await client.clearMemory('discord-user-1', { guildId: 'g1', channelId: 'c1' });

  assert.equal(calls[0].method, 'DELETE');
  assert.match(calls[0].url, /discord-user-1/);
  assert.equal(calls[0].claims.sub, 'discord-user-1');
  assert.deepEqual(calls[0].claims.scopes, ['chat:clear']);
});

test('self clear with v2 on erases the guild-scoped memory with a chat:write token', async (t) => {
  const { client, calls, restore } = clientWith('', { enabled: true });
  t.after(restore);

  await client.clearSelfMemory('discord-user-1', { guildId: 'g1', channelId: 'c1' });

  assert.equal(calls[0].method, 'DELETE');
  assert.match(calls[0].url, /\/api\/v2\/me\/channel-memory$/);
  assert.equal(calls[0].claims.sub, 'discord-user-1');
  assert.equal(calls[0].claims.tenant_id, 'g1');
  assert.deepEqual(calls[0].claims.scopes, ['chat:write']);
});

test('self clear with v2 off keeps the v1 memory wipe', async (t) => {
  const { client, calls, restore } = clientWith('{"status":"ok"}', { enabled: false });
  t.after(restore);

  await client.clearSelfMemory('discord-user-1', { guildId: 'g1', channelId: 'c1' });

  assert.match(calls[0].url, /\/api\/v1\/chat\/clear\/discord-user-1$/);
});
