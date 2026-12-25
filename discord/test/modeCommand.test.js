// /mode (MODE-009): thread mode for everyone, channel ceiling only after a Discord ManageGuild check.
import assert from 'node:assert/strict';
import test from 'node:test';

const mode = await import('../src/commands/mode.js');
const { CoreRagClient } = await import('../src/services/coreRagClient.js');

const USER_ID = 'discord-user-1';

function fakeInteraction({ subcommand = 'set', value = 'agentic', guildId = 'guild-1', manageGuild = false } = {}) {
  const calls = [];
  return {
    calls,
    user: { id: USER_ID },
    guildId,
    channelId: 'channel-1',
    memberPermissions: { has: (flag) => manageGuild && flag === mode.CEILING_PERMISSION },
    options: {
      getSubcommand: () => subcommand,
      getString: () => value,
    },
    reply: async (arg) => calls.push({ kind: 'reply', arg }),
    deferReply: async (arg) => calls.push({ kind: 'defer', arg }),
    editReply: async (arg) => calls.push({ kind: 'edit', arg }),
  };
}

function coreError(status, code) {
  const error = new Error('core detail secret-detail');
  error.status = status;
  error.payload = { detail: { code } };
  return error;
}

function fakeClient({ error = null, allowed = true } = {}) {
  const asked = { mode: [], ceiling: [] };
  return {
    asked,
    services: {
      logger: { error: () => {} },
      rateLimiter: { allow: () => ({ allowed, resetAt: Date.now() + 1000 }) },
      coreRagClient: {
        setChannelMode: async (args) => {
          asked.mode.push(args);
          if (error) throw error;
          return { mode: args.mode };
        },
        setChannelCeiling: async (args) => {
          asked.ceiling.push(args);
          if (error) throw error;
          return { ceiling: args.ceiling };
        },
      },
    },
  };
}

test('/mode set confirms the chosen mode, ephemerally', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ value: 'agentic' });

  await mode.execute(client, interaction);

  assert.deepEqual(interaction.calls.map((c) => c.kind), ['defer', 'edit']);
  assert.equal(interaction.calls[0].arg.ephemeral, true);
  assert.match(interaction.calls[1].arg.content, /Agentic/);
  assert.deepEqual(client.asked.mode[0], {
    discordUserId: USER_ID,
    guildId: 'guild-1',
    memoryScope: null,
    channelId: 'channel-1',
    mode: 'agentic',
  });
});

test('/mode set in a DM sends no guild', async () => {
  const client = fakeClient();

  await mode.execute(client, fakeInteraction({ guildId: null }));

  assert.equal(client.asked.mode[0].guildId, null);
});

test('/mode set explains a role that does not allow Agentic', async () => {
  const client = fakeClient({ error: coreError(403, 'mode_not_entitled') });
  const interaction = fakeInteraction();

  await mode.execute(client, interaction);

  assert.equal(interaction.calls[1].arg.content, mode.MODE_NOT_ENTITLED);
});

test('/mode set explains a channel capped at Advanced', async () => {
  const client = fakeClient({ error: coreError(403, 'mode_capped_by_channel') });
  const interaction = fakeInteraction();

  await mode.execute(client, interaction);

  assert.equal(interaction.calls[1].arg.content, mode.MODE_CAPPED);
});

test('/mode failure shows a fixed message without error detail', async () => {
  const client = fakeClient({ error: coreError(500, 'boom') });
  const interaction = fakeInteraction();

  await mode.execute(client, interaction);

  assert.equal(interaction.calls[1].arg.content, mode.MODE_FAILED);
  assert.ok(!interaction.calls[1].arg.content.includes('secret-detail'));
});

test('/mode is rate limited before Core is called', async () => {
  const client = fakeClient({ allowed: false });
  const interaction = fakeInteraction();

  await mode.execute(client, interaction);

  assert.equal(interaction.calls[0].arg.content, mode.MODE_TOO_FAST);
  assert.equal(client.asked.mode.length, 0);
});

test('/mode ceiling is refused for a member without ManageGuild, before Core is called', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ subcommand: 'ceiling', value: 'advanced', manageGuild: false });

  await mode.execute(client, interaction);

  assert.equal(interaction.calls[0].arg.content, mode.CEILING_NOT_ADMIN);
  assert.equal(interaction.calls[0].arg.ephemeral, true);
  assert.equal(client.asked.ceiling.length, 0);
});

test('/mode ceiling is refused in a DM', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ subcommand: 'ceiling', guildId: null, manageGuild: true });

  await mode.execute(client, interaction);

  assert.equal(interaction.calls[0].arg.content, mode.CEILING_GUILD_ONLY);
  assert.equal(client.asked.ceiling.length, 0);
});

test('/mode ceiling by a ManageGuild member asks Core for this channel', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ subcommand: 'ceiling', value: 'advanced', manageGuild: true });

  await mode.execute(client, interaction);

  assert.deepEqual(client.asked.ceiling[0], {
    discordUserId: USER_ID,
    guildId: 'guild-1',
    channelId: 'channel-1',
    ceiling: 'advanced',
  });
  assert.match(interaction.calls[1].arg.content, /Advanced/);
});

test('/mode replies leak no identifiers', async () => {
  const client = fakeClient();
  const interaction = fakeInteraction({ subcommand: 'ceiling', value: 'advanced', manageGuild: true });

  await mode.execute(client, interaction);

  assert.doesNotMatch(interaction.calls[1].arg.content, /discord-user-1|guild-1|channel-1|@/);
});

test('/mode is defined with the set and ceiling subcommands and Advanced/Agentic choices', () => {
  const json = mode.data.toJSON();

  assert.equal(json.name, 'mode');
  assert.deepEqual(json.options.map((o) => o.name), ['set', 'ceiling']);
  for (const sub of json.options) {
    assert.deepEqual(sub.options[0].choices.map((c) => c.value), ['advanced', 'agentic']);
  }
});

function decodeScopes(authorization) {
  const payload = authorization.replace('Bearer ', '').split('.')[1];
  return JSON.parse(Buffer.from(payload, 'base64url').toString('utf8')).scopes;
}

test('the Core client asks the mode endpoint with the chat scope only', async (t) => {
  const original = globalThis.fetch;
  const seen = [];
  globalThis.fetch = async (url, options) => {
    seen.push({ url, options });
    return new Response(JSON.stringify({ mode: 'agentic', id: 'leak' }), { status: 200 });
  };
  t.after(() => { globalThis.fetch = original; });

  const result = await new CoreRagClient().setChannelMode({
    discordUserId: USER_ID, guildId: 'guild-1', channelId: 'channel-1', mode: 'agentic',
  });

  assert.match(seen[0].url, /\/api\/v2\/me\/channel-mode$/);
  assert.equal(seen[0].options.method, 'PUT');
  assert.deepEqual(JSON.parse(seen[0].options.body), { mode: 'agentic' });
  assert.deepEqual(decodeScopes(seen[0].options.headers.authorization), ['chat:write']);
  assert.deepEqual(result, { mode: 'agentic' });
});

test('the Core client requests the admin scope only for the ceiling endpoint', async (t) => {
  const original = globalThis.fetch;
  const seen = [];
  globalThis.fetch = async (url, options) => {
    seen.push({ url, options });
    return new Response(JSON.stringify({ ceiling: 'advanced' }), { status: 200 });
  };
  t.after(() => { globalThis.fetch = original; });

  await new CoreRagClient().setChannelCeiling({
    discordUserId: USER_ID, guildId: 'guild-1', channelId: 'channel-1', ceiling: 'advanced',
  });

  assert.match(seen[0].url, /\/api\/v2\/channels\/mode-ceiling$/);
  assert.deepEqual(decodeScopes(seen[0].options.headers.authorization), ['channel:mode:admin']);
});
