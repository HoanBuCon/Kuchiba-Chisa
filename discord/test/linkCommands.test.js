// /link and /whoami (IAM-006, IAM-009, CH-003): ephemeral, fixed Vietnamese text, no identifiers.
import assert from 'node:assert/strict';
import test from 'node:test';

const LINK_PAGE = 'https://chisa.example.test/account/link';
process.env.CHISA_WEB_LINK_URL = LINK_PAGE;

const { parseHttpUrl } = await import('../src/config/env.js');
const link = await import('../src/commands/link.js');
const whoami = await import('../src/commands/whoami.js');
const { CoreRagClient } = await import('../src/services/coreRagClient.js');

const DISCORD_ID = '333333333333333333';

function fakeInteraction() {
  const calls = [];
  return {
    calls,
    user: { id: DISCORD_ID },
    guildId: 'guild-1',
    channelId: 'channel-1',
    reply: async (arg) => calls.push({ kind: 'reply', arg }),
    deferReply: async (arg) => calls.push({ kind: 'defer', arg }),
    editReply: async (arg) => calls.push({ kind: 'edit', arg }),
  };
}

function fakeClient({ status, fail = false, allowed = true } = {}) {
  const asked = [];
  return {
    asked,
    services: {
      logger: { error: () => {} },
      rateLimiter: { allow: () => ({ allowed, resetAt: Date.now() + 1000 }) },
      coreRagClient: {
        getDiscordLinkStatus: async (args) => {
          asked.push(args);
          if (fail) throw new Error('core down secret-detail');
          return status;
        },
      },
    },
  };
}

test('/link replies ephemerally with the configured page and never asks for secrets', async () => {
  const interaction = fakeInteraction();

  await link.execute(null, interaction);

  const [{ arg }] = interaction.calls;
  assert.equal(arg.ephemeral, true);
  assert.ok(arg.content.includes(LINK_PAGE));
  assert.match(arg.content, /không bao giờ hỏi mật khẩu/);
});

test('/link with no configured page says linking is not available yet', () => {
  assert.equal(link.buildLinkReply(''), link.LINK_UNAVAILABLE);
  assert.doesNotMatch(link.buildLinkReply(''), /https?:/);
});

test('the link page accepts only a plain http(s) URL', () => {
  assert.equal(parseHttpUrl(''), '');
  assert.equal(parseHttpUrl(undefined), '');
  assert.equal(parseHttpUrl('javascript:alert(1)'), '');
  assert.equal(parseHttpUrl('ftp://host/x'), '');
  assert.equal(parseHttpUrl('https://user:pw@host/x'), '');
  assert.equal(parseHttpUrl('not a url'), '');
  assert.equal(parseHttpUrl(LINK_PAGE), LINK_PAGE);
});

test('/whoami for an unlinked user is ephemeral and points to /link', async () => {
  const client = fakeClient({ status: { linked: false, modeCeiling: 'advanced' } });
  const interaction = fakeInteraction();

  await whoami.execute(client, interaction);

  assert.deepEqual(interaction.calls.map((c) => c.kind), ['defer', 'edit']);
  assert.equal(interaction.calls[0].arg.ephemeral, true);
  const text = interaction.calls[1].arg.content;
  assert.match(text, /chưa liên kết/);
  assert.match(text, /\/link/);
  assert.match(text, /Advanced/);
});

test('/whoami for a linked Chía-con user shows the agentic ceiling', async () => {
  const client = fakeClient({ status: { linked: true, modeCeiling: 'agentic' } });
  const interaction = fakeInteraction();

  await whoami.execute(client, interaction);

  const text = interaction.calls[1].arg.content;
  assert.match(text, /đã liên kết/);
  assert.match(text, /Agentic/);
});

test('/whoami asks Core with the Discord user id as the workload subject', async () => {
  const client = fakeClient({ status: { linked: true, modeCeiling: 'advanced' } });

  await whoami.execute(client, fakeInteraction());

  assert.equal(client.asked[0].discordUserId, DISCORD_ID);
});

test('/whoami replies leak no identifiers', async () => {
  const client = fakeClient({ status: { linked: true, modeCeiling: 'agentic' } });
  const interaction = fakeInteraction();

  await whoami.execute(client, interaction);

  const text = interaction.calls[1].arg.content;
  assert.ok(!text.includes(DISCORD_ID));
  assert.doesNotMatch(text, /@|guild-1|channel-1|[0-9a-f]{8}-[0-9a-f]{4}/);
});

test('/whoami failure shows a fixed message without error detail', async () => {
  const client = fakeClient({ fail: true });
  const interaction = fakeInteraction();

  await whoami.execute(client, interaction);

  assert.equal(interaction.calls[1].arg.content, whoami.WHOAMI_FAILED);
  assert.ok(!interaction.calls[1].arg.content.includes('secret-detail'));
});

test('/whoami is rate limited before Core is called', async () => {
  const client = fakeClient({ allowed: false });
  const interaction = fakeInteraction();

  await whoami.execute(client, interaction);

  assert.equal(interaction.calls[0].arg.ephemeral, true);
  assert.equal(interaction.calls[0].arg.content, whoami.WHOAMI_TOO_FAST);
  assert.equal(client.asked.length, 0);
});

test('the Core client asks the read-only endpoint and keeps only the two answers', async (t) => {
  const original = globalThis.fetch;
  const seen = [];
  globalThis.fetch = async (url, options) => {
    seen.push({ url, options });
    return new Response(
      JSON.stringify({ linked: true, mode_ceiling: 'agentic', account_id: 'leak', email: 'a@b.c' }),
      { status: 200 },
    );
  };
  t.after(() => { globalThis.fetch = original; });

  const status = await new CoreRagClient().getDiscordLinkStatus({ discordUserId: DISCORD_ID });

  assert.match(seen[0].url, /\/api\/v2\/me\/discord-link$/);
  assert.equal(seen[0].options.method, 'GET');
  assert.deepEqual(status, { linked: true, modeCeiling: 'agentic' });
});

test('the Core client rejects a malformed link status', async (t) => {
  const original = globalThis.fetch;
  globalThis.fetch = async () => new Response('{"linked":"yes"}', { status: 200 });
  t.after(() => { globalThis.fetch = original; });

  await assert.rejects(new CoreRagClient().getDiscordLinkStatus({ discordUserId: DISCORD_ID }));
});
