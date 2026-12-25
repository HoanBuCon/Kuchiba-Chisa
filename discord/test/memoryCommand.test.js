// /memory (MEM-008): per-guild long-term-memory consent; turning it off is confirmed first.
import assert from 'node:assert/strict';
import test from 'node:test';

const memory = await import('../src/commands/memory.js');
const { CoreRagClient } = await import('../src/services/coreRagClient.js');

const USER_ID = 'discord-user-1';

// `click` is the button press the user makes on the confirm prompt: 'confirm', 'cancel' or 'timeout'.
function fakeInteraction({ subcommand = 'status', guildId = 'guild-1', click = 'confirm' } = {}) {
  const calls = [];
  const clicks = [];
  const message = {
    awaitMessageComponent: async () => {
      if (click === 'timeout') throw new Error('time');
      return {
        customId: click === 'confirm' ? memory.CONFIRM_BUTTON_ID : memory.CANCEL_BUTTON_ID,
        update: async (arg) => clicks.push(arg),
      };
    },
  };
  return {
    calls,
    clicks,
    user: { id: USER_ID },
    guildId,
    channelId: 'channel-1',
    options: { getSubcommand: () => subcommand },
    reply: async (arg) => calls.push({ kind: 'reply', arg }),
    deferReply: async (arg) => calls.push({ kind: 'defer', arg }),
    editReply: async (arg) => {
      calls.push({ kind: 'edit', arg });
      return message;
    },
  };
}

function fakeClient({ consent = { enabled: true, retentionDays: 365 }, error = null, allowed = true } = {}) {
  const asked = { get: [], set: [] };
  return {
    asked,
    services: {
      logger: { error: () => {} },
      rateLimiter: { allow: () => ({ allowed, resetAt: Date.now() + 1000 }) },
      coreRagClient: {
        getMemoryConsent: async (args) => {
          asked.get.push(args);
          if (error) throw error;
          return consent;
        },
        setMemoryConsent: async (args) => {
          asked.set.push(args);
          if (error) throw error;
          return { enabled: args.enabled, retentionDays: args.retentionDays ?? null };
        },
      },
    },
  };
}

const lastContent = (interaction) => interaction.calls.at(-1).arg.content;

test('/memory status shows memory on with its retention, for this server only', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction();

  await memory.execute(client, interaction);

  assert.equal(interaction.calls[0].arg.ephemeral, true);
  assert.match(lastContent(interaction), /\*\*bật\*\*/);
  assert.match(lastContent(interaction), /365 ngày/);
  assert.match(lastContent(interaction), /chỉ áp dụng ở server này/);
  assert.deepEqual(client.asked.get[0], { discordUserId: USER_ID, guildId: 'guild-1', channelId: 'channel-1', memoryScope: null });
});

test('/memory status shows memory off', async () => {
  const client = fakeClient({ consent: { enabled: false, retentionDays: null } });
  const interaction = fakeInteraction();

  await memory.execute(client, interaction);

  assert.match(lastContent(interaction), /\*\*tắt\*\*/);
  assert.match(lastContent(interaction), /chỉ áp dụng ở server này/);
});

test('/memory on enables with 365 days and passes the guild through', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ subcommand: 'on' });

  await memory.execute(client, interaction);

  assert.deepEqual(client.asked.set[0], {
    discordUserId: USER_ID,
    guildId: 'guild-1',
    channelId: 'channel-1',
    memoryScope: null,
    enabled: true,
    retentionDays: 365,
  });
  assert.match(lastContent(interaction), /365 ngày/);
});

test('/memory off asks for confirmation and erases only after the confirm button', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ subcommand: 'off', click: 'confirm' });

  await memory.execute(client, interaction);

  assert.equal(interaction.calls[1].arg.content, memory.buildOffConfirm(memory.scopeFor(interaction)));
  assert.equal(interaction.calls[1].arg.components.length, 1);
  assert.deepEqual(client.asked.set, [
    { discordUserId: USER_ID, guildId: 'guild-1', channelId: 'channel-1', memoryScope: null, enabled: false },
  ]);
  assert.equal(lastContent(interaction), memory.buildOffDone(memory.scopeFor(interaction)));
});

test('/memory off does nothing when the user cancels', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ subcommand: 'off', click: 'cancel' });

  await memory.execute(client, interaction);

  assert.equal(client.asked.set.length, 0);
  assert.equal(interaction.clicks[0].content, memory.MEMORY_OFF_CANCELLED);
});

test('/memory off does nothing when the confirmation times out', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ subcommand: 'off', click: 'timeout' });

  await memory.execute(client, interaction);

  assert.equal(client.asked.set.length, 0);
  assert.equal(lastContent(interaction), memory.MEMORY_OFF_CANCELLED);
});

test('/memory in a DM sends no guild', async () => {
  const client = fakeClient();

  await memory.execute(client, fakeInteraction({ guildId: null }));

  assert.equal(client.asked.get[0].guildId, null);
});

test('/memory in a DM words every reply for private chat, never "server"', async () => {
  const client = fakeClient({ consent: { enabled: false, retentionDays: null } });
  const status = fakeInteraction({ guildId: null });
  const on = fakeInteraction({ subcommand: 'on', guildId: null });
  const off = fakeInteraction({ subcommand: 'off', guildId: null });

  await memory.execute(client, status);
  await memory.execute(client, on);
  await memory.execute(client, off);

  const replies = [lastContent(status), lastContent(on), off.calls[1].arg.content, off.clicks[0].content, lastContent(off)];
  for (const text of replies.filter((t) => t !== memory.MEMORY_OFF_CANCELLED)) {
    assert.match(text, /nhắn riêng/);
    assert.doesNotMatch(text, /server/);
  }
});

test('/memory in a server keeps the server wording in every reply', async () => {
  const client = fakeClient({ consent: { enabled: false, retentionDays: null } });
  const off = fakeInteraction({ subcommand: 'off' });
  const on = fakeInteraction({ subcommand: 'on' });

  await memory.execute(client, off);
  await memory.execute(client, on);

  assert.match(off.calls[1].arg.content, /chỉ áp dụng ở server này thôi ạ/);
  assert.match(off.clicks[0].content, /ở server này/);
  assert.match(lastContent(off), /chỉ ở server này thôi ạ/);
  assert.match(lastContent(on), /chỉ áp dụng ở server này/);
});

test('/memory failure shows a fixed message without error detail', async () => {
  const error = Object.assign(new Error('core detail secret-detail'), { status: 500 });
  const client = fakeClient({ error });
  const interaction = fakeInteraction({ subcommand: 'on' });

  await memory.execute(client, interaction);

  assert.equal(lastContent(interaction), memory.MEMORY_FAILED);
  assert.ok(!lastContent(interaction).includes('secret-detail'));
});

test('/memory is rate limited before Core is called', async () => {
  const client = fakeClient({ allowed: false });
  const interaction = fakeInteraction({ subcommand: 'on' });

  await memory.execute(client, interaction);

  assert.equal(interaction.calls[0].arg.content, memory.MEMORY_TOO_FAST);
  assert.equal(client.asked.set.length, 0);
});

test('the v1 rollback client sends the consent to the v1 route with a guild-scoped workload token', async (t) => {
  const original = globalThis.fetch;
  const seen = [];
  globalThis.fetch = async (url, options) => {
    seen.push({ url, options });
    return new Response('{"enabled":true,"retention_days":365}', { status: 200 });
  };
  t.after(() => { globalThis.fetch = original; });
  const client = new CoreRagClient();
  client.chatV2Enabled = false;

  const consent = await client.setMemoryConsent({
    discordUserId: USER_ID, guildId: 'guild-1', enabled: true, retentionDays: 365,
  });
  await client.setMemoryConsent({ discordUserId: USER_ID, guildId: 'guild-1', enabled: false });
  await client.getMemoryConsent({ discordUserId: USER_ID, guildId: 'guild-1' });

  assert.match(seen[0].url, /\/api\/v1\/chat\/me\/memory-consent$/);
  assert.equal(seen[0].options.method, 'PUT');
  assert.deepEqual(JSON.parse(seen[0].options.body), { enabled: true, retention_days: 365 });
  assert.deepEqual(JSON.parse(seen[1].options.body), { enabled: false });
  assert.equal(seen[2].options.method, 'GET');
  assert.equal(seen[2].options.body, undefined);
  assert.match(seen[0].options.headers.authorization, /^Bearer .+/);
  assert.deepEqual(consent, { enabled: true, retentionDays: 365 });
});

test('the v2 client reads and writes the consent on /api/v2/me/preferences', async (t) => {
  const original = globalThis.fetch;
  const seen = [];
  globalThis.fetch = async (url, options) => {
    seen.push({ url, options });
    return new Response('{"memory_enabled":true,"retention_days":365,"consented_at":null}', { status: 200 });
  };
  t.after(() => { globalThis.fetch = original; });
  const client = new CoreRagClient();
  client.chatV2Enabled = true;

  const consent = await client.setMemoryConsent({
    discordUserId: USER_ID, guildId: 'guild-1', enabled: true, retentionDays: 365,
  });
  await client.setMemoryConsent({ discordUserId: USER_ID, guildId: 'guild-1', enabled: false });

  assert.match(seen[0].url, /\/api\/v2\/me\/preferences$/);
  assert.equal(seen[0].options.method, 'PUT');
  assert.deepEqual(JSON.parse(seen[0].options.body), { memory_enabled: true, retention_days: 365 });
  assert.deepEqual(JSON.parse(seen[1].options.body), { memory_enabled: false });
  assert.deepEqual(consent, { enabled: true, retentionDays: 365 });
});
