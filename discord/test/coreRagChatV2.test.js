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

function guildClearClient({ jobStates = ['completed'], startStatus = 202 } = {}) {
  const client = new CoreRagClient();
  client.chatV2Enabled = true;
  client.guildClearPollMs = 1;
  client.guildClearWaitMs = 50;
  const calls = [];
  const states = [...jobStates];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    calls.push({ url, method: options.method, claims: tokenClaims(options.headers), body: options.body ? JSON.parse(options.body) : null });
    if (options.method === 'DELETE') {
      return new Response(JSON.stringify({ status: 'accepted', job_id: 'job-1' }), { status: startStatus });
    }
    const state = states.length > 1 ? states.shift() : states[0];
    return new Response(JSON.stringify({ job_id: 'job-1', status: state }), { status: 200 });
  };
  return { client, calls, restore: () => { globalThis.fetch = original; } };
}

const instantSleep = async () => {};

test('guild admin clear with v2 on queues a job with the mode and exactly the v1 admin scopes, guild from the token', async (t) => {
  const { client, calls, restore } = guildClearClient();
  t.after(restore);

  for (const mode of ['community', 'private', 'all']) {
    const result = await client.clearGuildMemory({ guildId: 'g1', mode, sleep: instantSleep });
    assert.equal(result.status, 'ok');
  }

  const starts = calls.filter((c) => c.method === 'DELETE');
  assert.equal(starts.length, 3);
  assert.match(starts[0].url, /\/api\/v2\/guilds\/me\/memory\?mode=community$/);
  assert.match(starts[1].url, /\?mode=private$/);
  assert.match(starts[2].url, /\?mode=all$/);
  assert.deepEqual(starts[0].claims.scopes, ['community:clear:any']);
  assert.deepEqual(starts[1].claims.scopes, ['chat:clear:any']);
  assert.deepEqual(starts[2].claims.scopes, ['community:clear:any', 'chat:clear:any']);
  assert.ok(calls.every((c) => c.claims.tenant_id === 'g1' && c.body === null));
  assert.ok(calls.every((c) => !c.url.includes('g1')));
});

test('the job is polled with the same scopes until it completes, and the user is told it started', async (t) => {
  const { client, calls, restore } = guildClearClient({ jobStates: ['running', 'running', 'completed'] });
  t.after(restore);
  const started = [];

  const result = await client.clearGuildMemory({
    guildId: 'g1', mode: 'all', onStarted: (job) => started.push(job.job_id), sleep: instantSleep,
  });

  assert.deepEqual(result, { status: 'ok', jobId: 'job-1' });
  assert.deepEqual(started, ['job-1']);
  const polls = calls.filter((c) => c.method === 'GET');
  assert.equal(polls.length, 3);
  assert.match(polls[0].url, /\/api\/v2\/guilds\/me\/memory\/jobs\/job-1$/);
  assert.deepEqual(polls[0].claims.scopes, ['community:clear:any', 'chat:clear:any']);
});

test('a failed job reads as pending_retry so the mappings stay for a re-run', async (t) => {
  const { client, restore } = guildClearClient({ jobStates: ['running', 'failed'] });
  t.after(restore);

  const result = await client.clearGuildMemory({ guildId: 'g1', mode: 'private', sleep: instantSleep });

  assert.equal(result.status, 'pending_retry');
});

test('a job that outlives the wait reads as in_progress, not as a failure', async (t) => {
  const { client, restore } = guildClearClient({ jobStates: ['running'] });
  t.after(restore);
  client.guildClearWaitMs = 5;

  const result = await client.clearGuildMemory({
    guildId: 'g1', mode: 'private', sleep: () => new Promise((resolve) => setTimeout(resolve, 3)),
  });

  assert.deepEqual(result, { status: 'in_progress', jobId: 'job-1' });
});

test('a refused status poll is an error, not an endless wait', async (t) => {
  const { client, restore } = guildClearClient();
  t.after(restore);
  const queued = globalThis.fetch;
  globalThis.fetch = async (url, options) =>
    options.method === 'GET' ? new Response('{}', { status: 404 }) : queued(url, options);

  await assert.rejects(client.clearGuildMemory({ guildId: 'g1', mode: 'private', sleep: instantSleep }));
});

test('an unknown guild clear mode never reaches Core', async (t) => {
  const { client, calls, restore } = guildClearClient();
  t.after(restore);

  await assert.rejects(client.clearGuildMemory({ guildId: 'g1', mode: 'everything' }));
  assert.equal(calls.length, 0);
});

test('community clear routes to v2 when the flag is on and keeps v1 when it is off', async (t) => {
  const on = guildClearClient();
  t.after(on.restore);
  await on.client.clearCommunityMemory({ guildId: 'g1', scope: 'all' });
  assert.match(on.calls[0].url, /\/api\/v2\/guilds\/me\/memory\?mode=community$/);
  on.restore();

  const own = clientWith('{"status":"ok"}');
  t.after(own.restore);
  await own.client.clearCommunityMemory({ guildId: 'g1', scope: 'self', channelId: 'c1', coreUserId: 'core-1', discordUserId: 'discord-user-1' });
  assert.match(own.calls[0].url, /\/api\/v2\/guilds\/me\/community-memory$/);
  assert.equal(own.calls[0].claims.sub, 'discord-user-1');
  assert.equal(own.calls[0].claims.channel_id, 'c1');
  assert.deepEqual(own.calls[0].claims.scopes, ['community:clear:self']);
  own.restore();

  const off = clientWith('{"status":"success"}', { enabled: false });
  t.after(off.restore);
  await off.client.clearCommunityMemory({ guildId: 'g1', scope: 'all' });
  assert.match(off.calls[0].url, /\/api\/v1\/community\/clear\/g1\?scope=all$/);
});

// Core accepts only Discord-shaped ids as the token subject (IAM-009).
const SNOWFLAKE = /^[0-9]{1,20}$/;

test('guild-wide erasure signs a numeric subject', async (t) => {
  const { client, calls, restore } = guildClearClient({ jobStates: ['completed'] });
  t.after(restore);

  await client.clearGuildMemory({ guildId: '1001', mode: 'all', sleep: instantSleep });

  assert.ok(calls.length > 0);
  for (const call of calls) assert.match(call.claims.sub, SNOWFLAKE);
});

test('the v1 community routes sign the Discord user id, never the local UUID', async (t) => {
  const { client, calls, restore } = clientWith('{"response":"v1"}', { enabled: false });
  t.after(restore);
  const who = { discordUserId: '3001', guildId: '1001', channelId: 'c1', coreUserId: 'core-1' };

  await client.askCommunity({ ...COMMUNITY, ...who });
  await client.clearCommunityMemory({ ...who, scope: 'self' });
  await client.clearCommunityMemory({ guildId: '1001', scope: 'all' });

  assert.deepEqual(calls.map((call) => call.claims.sub), ['3001', '3001', '0']);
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
