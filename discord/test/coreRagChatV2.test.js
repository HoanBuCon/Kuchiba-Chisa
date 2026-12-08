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

test('SSE heartbeat comments are not turn events', () => {
  const events = parseTurnEvents(`: ping\n\nevent: token\ndata: {"delta":"a"}\n\n: ping\r\n\r\n${COMPLETED}`);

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

test('messages with images or a reply reference go to v2 with the images in the body', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);
  const urls = ['a', 'b', 'c', 'd', 'e'].map((name) => `https://cdn.discordapp.com/${name}.png`);

  await client.ask({ ...ASK, images: urls, isEphemeralReference: true });

  assert.match(calls[0].url, /\/api\/v2\/chat\/turns$/);
  assert.deepEqual(calls[0].body.images, urls.slice(0, 4));
  assert.equal(calls[0].body.is_ephemeral_reference, true);
});

test('a text-only v2 body carries no image fields', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);

  await client.ask(ASK);

  assert.equal('images' in calls[0].body, false);
  assert.equal('is_ephemeral_reference' in calls[0].body, false);
});

test('with the flag off, images stay on v1', async (t) => {
  const { client, calls, restore } = clientWith('{"response":"v1"}', { enabled: false });
  t.after(restore);

  await client.ask({ ...ASK, images: ['https://cdn.discordapp.com/a.png'] });

  assert.match(calls[0].url, /\/api\/v1\/chat$/);
  assert.deepEqual(calls[0].body.images, ['https://cdn.discordapp.com/a.png']);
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
  client.chatV2Enabled = false;
  await client.ask(ASK);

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

const COMMUNITY = {
  discordUserId: 'discord-user-1',
  messageId: '77',
  channelId: 'c1',
  guildId: 'g1',
  channelName: 'chat',
  guildName: 'Guild',
  coreUserId: 'core-1',
  username: 'An',
  message: 'Chisa ơi',
  recentMessages: [{ message_id: 'm1', speaker_id: 'u2', speaker_name: 'Binh', content: 'hello', is_bot: false, created_at: '2026-12-07T01:00:00Z', reply_to_speaker: null }],
};

test('community mode with the flag on goes through v2 with the transcript and the community scope', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);

  const result = await client.askCommunity(COMMUNITY);

  assert.match(calls[0].url, /\/api\/v2\/chat\/turns$/);
  assert.equal(calls[0].claims.sub, 'discord-user-1');
  assert.equal(calls[0].claims.channel_id, 'c1');
  assert.deepEqual(calls[0].claims.scopes, ['chat:write', 'community:write']);
  assert.equal(calls[0].body.turn_id, discordTurnId('77'));
  assert.equal(calls[0].body.community.recent_messages[0].speaker_name, 'Binh');
  assert.equal(calls[0].body.community.channel_name, 'chat');
  assert.equal('speaker_id' in calls[0].body.community.recent_messages[0], false);
  assert.equal(result.response, 'Dạ Senpai.');
});

test('community mode with the flag off stays on v1, images go to v2', async (t) => {
  const off = clientWith('{"response":"v1"}', { enabled: false });
  t.after(off.restore);
  await off.client.askCommunity(COMMUNITY);
  assert.match(off.calls[0].url, /\/api\/v1\/community\/chat$/);
  off.restore();

  const on = clientWith(COMPLETED);
  t.after(on.restore);
  await on.client.askCommunity({ ...COMMUNITY, images: ['https://x/y.png'] });
  assert.match(on.calls[0].url, /\/api\/v2\/chat\/turns$/);
  assert.deepEqual(on.calls[0].body.images, ['https://x/y.png']);
  assert.equal(on.calls[0].body.community.channel_name, 'chat');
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

test('guild admin clear with v2 on sends the mode and exactly the v1 admin scopes, guild from the token', async (t) => {
  const { client, calls, restore } = clientWith('{"status":"ok"}');
  t.after(restore);

  await client.clearGuildMemory({ guildId: 'g1', mode: 'community' });
  await client.clearGuildMemory({ guildId: 'g1', mode: 'private' });
  await client.clearGuildMemory({ guildId: 'g1', mode: 'all' });

  assert.deepEqual(calls.map((c) => c.method), ['DELETE', 'DELETE', 'DELETE']);
  assert.match(calls[0].url, /\/api\/v2\/guilds\/me\/memory\?mode=community$/);
  assert.match(calls[1].url, /\?mode=private$/);
  assert.match(calls[2].url, /\?mode=all$/);
  assert.deepEqual(calls[0].claims.scopes, ['community:clear:any']);
  assert.deepEqual(calls[1].claims.scopes, ['chat:clear:any']);
  assert.deepEqual(calls[2].claims.scopes, ['community:clear:any', 'chat:clear:any']);
  assert.ok(calls.every((c) => c.claims.tenant_id === 'g1' && c.body === null));
  assert.ok(calls.every((c) => !c.url.includes('g1')));
});

test('an unknown guild clear mode never reaches Core', async (t) => {
  const { client, calls, restore } = clientWith('{}');
  t.after(restore);

  await assert.rejects(client.clearGuildMemory({ guildId: 'g1', mode: 'everything' }));
  assert.equal(calls.length, 0);
});

test('community clear routes to v2 when the flag is on and keeps v1 when it is off', async (t) => {
  const on = clientWith('{"status":"ok"}');
  t.after(on.restore);
  await on.client.clearCommunityMemory({ guildId: 'g1', scope: 'all' });
  await on.client.clearCommunityMemory({ guildId: 'g1', scope: 'self', channelId: 'c1', coreUserId: 'core-1', discordUserId: 'discord-user-1' });
  assert.match(on.calls[0].url, /\/api\/v2\/guilds\/me\/memory\?mode=community$/);
  assert.match(on.calls[1].url, /\/api\/v2\/guilds\/me\/community-memory$/);
  assert.equal(on.calls[1].claims.sub, 'discord-user-1');
  assert.equal(on.calls[1].claims.channel_id, 'c1');
  assert.deepEqual(on.calls[1].claims.scopes, ['community:clear:self']);
  on.restore();

  const off = clientWith('{"status":"success"}', { enabled: false });
  t.after(off.restore);
  await off.client.clearCommunityMemory({ guildId: 'g1', scope: 'all' });
  assert.match(off.calls[0].url, /\/api\/v1\/community\/clear\/g1\?scope=all$/);
});

test('a reply reference goes beside a clean message on v2', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);
  const reference = { author: 'Aemeath', content: 'Ảnh đẹp quá' };

  await client.ask({ ...ASK, message: 'Ảnh này là gì?', images: ['https://cdn.discordapp.com/a.png'], reference });

  assert.match(calls[0].url, /\/api\/v2\/chat\/turns$/);
  assert.equal(calls[0].body.message, 'Ảnh này là gì?');
  assert.deepEqual(calls[0].body.reference, reference);
});

test('a v2 reference is trimmed to the limits Core enforces', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);

  await client.ask({ ...ASK, reference: { author: 'a'.repeat(100), content: 'x'.repeat(900) } });

  assert.equal(calls[0].body.reference.author.length, 64);
  assert.equal(calls[0].body.reference.content.length, 500);
});

test('a v2 body without a reference has no reference field', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);

  await client.ask(ASK);

  assert.equal('reference' in calls[0].body, false);
});

test('a community turn on v2 carries the reference too', async (t) => {
  const { client, calls, restore } = clientWith(COMPLETED);
  t.after(restore);

  await client.askCommunity({
    discordUserId: 'discord-user-1',
    guildId: 'g1',
    channelId: 'c1',
    channelName: 'general',
    message: 'Chào em',
    username: 'n',
    recentMessages: [],
    reference: { author: 'Bob', content: 'hi' },
  });

  assert.deepEqual(calls[0].body.reference, { author: 'Bob', content: 'hi' });
  assert.equal(calls[0].body.message, 'Chào em');
});

test('on v1 the reference keeps its inline prefix until v1 is removed', async (t) => {
  const { client, calls, restore } = clientWith('{"response":"v1"}', { enabled: false });
  t.after(restore);

  await client.ask({ ...ASK, message: 'Ảnh này là gì?', reference: { author: 'Aemeath', content: 'Ảnh đẹp quá' } });

  assert.match(calls[0].url, /\/api\/v1\/chat$/);
  assert.equal(calls[0].body.message, '[Đang trả lời ảnh của @Aemeath: "Ảnh đẹp quá"] Ảnh này là gì?');
  assert.equal('reference' in calls[0].body, false);
});
