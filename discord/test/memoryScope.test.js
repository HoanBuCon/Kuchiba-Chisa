// R-001: a Private channel keeps its own memory scope; the tenant (quota, lore, ceilings, erasure) stays the guild.
import assert from 'node:assert/strict';
import test from 'node:test';

const { CoreRagClient } = await import('../src/services/coreRagClient.js');
const ask = await import('../src/commands/ask.js');
const memory = await import('../src/commands/memory.js');
const clear = await import('../src/commands/clear.js');
const mode = await import('../src/commands/mode.js');
const interactionCreate = await import('../src/events/interactionCreate.js');
const { eraseGuildMembers } = await import('../src/security/guildErasure.js');

const USER_ID = 'discord-user-1';
const GUILD_ID = 'guild-1';
const COMPLETED = 'event: turn.completed\ndata: {"response":"ok"}\n\n';

const channelSettings = new Map([
  ['2001', { guildId: GUILD_ID, mode: 'private' }],
  ['2002', { guildId: GUILD_ID, mode: 'private' }],
  ['semi-1', { guildId: GUILD_ID, mode: 'semi-private' }],
  ['community-1', { guildId: GUILD_ID, mode: 'community' }],
]);

const tokenClaims = (headers) =>
  JSON.parse(Buffer.from(headers.authorization.split('.')[1], 'base64url').toString());

// A real client with a captured transport, so the assertions read the claims Core would verify.
function setup(t) {
  const claims = [];
  const original = globalThis.fetch;
  globalThis.fetch = async (url, options) => {
    claims.push(tokenClaims(options.headers));
    return new Response(url.endsWith('/turns') ? COMPLETED : '{"status":"ok","memory_enabled":true}', { status: 200 });
  };
  t.after(() => {
    globalThis.fetch = original;
  });

  const coreRagClient = new CoreRagClient();
  coreRagClient.chatV2Enabled = true;
  const noop = async () => {};
  const client = {
    services: {
      coreRagClient,
      guildSettingsCache: channelSettings,
      logger: { info: noop, warn: noop, error: noop },
      rateLimiter: { allow: () => ({ allowed: true }) },
      repositories: {
        interactions: {
          createFromContext: async () => 1,
          markCoreRequest: noop,
          markSuccess: noop,
          markFailure: noop,
          clearUserInteractions: noop,
        },
        guildSettings: { forgetSetupUser: noop },
        users: { deleteUser: noop },
      },
    },
  };
  return { client, claims };
}

function fakeInteraction(channelId, { guildId = GUILD_ID, options = {} } = {}) {
  return {
    id: 'interaction-1',
    user: { id: USER_ID, username: 'n' },
    guildId,
    guild: guildId ? { name: 'g' } : null,
    channelId,
    channel: { name: 'c' },
    options: {
      getString: (name) => options[name] ?? null,
      getAttachment: () => null,
      getSubcommand: () => (options.mode === 'advanced' ? 'advanced' : 'status'),
    },
    reply: async () => {},
    deferReply: async () => {},
    editReply: async () => {},
  };
}

function fakeMessage(channelId, { guildId = GUILD_ID } = {}) {
  return {
    id: 'message-1',
    author: { id: USER_ID, username: 'n' },
    guildId,
    guild: guildId ? { name: 'g' } : null,
    channelId,
    channel: { name: 'c', sendTyping: async () => {}, send: async () => {} },
    reply: async () => {},
  };
}

const DISCORD_USER = { core_user_id: 'core-1' };

const FLOWS = {
  '/ask': (client, channelId, at) =>
    ask.execute(client, fakeInteraction(channelId, { ...at, options: { message: 'hi' } }), DISCORD_USER),
  'direct chat': (client, channelId, at) => ask.executePrefix(client, fakeMessage(channelId, at), 'hi', DISCORD_USER),
  '/memory': (client, channelId, at) => memory.execute(client, fakeInteraction(channelId, at)),
  '/mode': (client, channelId, at) =>
    mode.execute(client, fakeInteraction(channelId, { ...at, options: { mode: 'advanced' } })),
  '/clear': (client, channelId, at) => clear.execute(client, fakeInteraction(channelId, at), DISCORD_USER),
  'c!clear': (client, channelId, at) => clear.executePrefix(client, fakeMessage(channelId, at), '', DISCORD_USER),
};

async function identityOf(t, flow, channelId, at) {
  const { client, claims } = setup(t);
  await FLOWS[flow](client, channelId, at);
  assert.equal(claims.length, 1);
  return { tenant: claims[0].tenant_id, scope: claims[0].memory_scope };
}

for (const flow of Object.keys(FLOWS)) {
  test(`${flow}: a Private channel signs the guild as tenant and its channel as memory scope`, async (t) => {
    assert.deepEqual(await identityOf(t, flow, '2001'), { tenant: GUILD_ID, scope: '2001' });
    assert.deepEqual(await identityOf(t, flow, '2002'), { tenant: GUILD_ID, scope: '2002' });
  });

  test(`${flow}: Semi-Private and Community sign the guild and no memory scope`, async (t) => {
    assert.deepEqual(await identityOf(t, flow, 'semi-1'), { tenant: GUILD_ID, scope: undefined });
    assert.deepEqual(await identityOf(t, flow, 'community-1'), { tenant: GUILD_ID, scope: undefined });
  });

  test(`${flow}: a DM signs no tenant and no scope, as DM chat does`, async (t) => {
    assert.deepEqual(await identityOf(t, flow, 'dm-1', { guildId: null }), { tenant: null, scope: undefined });
  });
}

test('community erasure from a Private channel stays on the guild scope', async (t) => {
  const { client, claims } = setup(t);

  await clear.executePrefix(client, fakeMessage('2001'), 'community', DISCORD_USER);

  assert.equal(claims[0].tenant_id, GUILD_ID);
  assert.equal(claims[0].memory_scope, undefined);
});

async function localKeyOf(channelId, guildId = GUILD_ID) {
  let saved = null;
  const client = {
    commands: new Map([['ask', { execute: async () => {} }]]),
    services: {
      guildSettingsCache: channelSettings,
      repositories: {
        users: {
          ensureDiscordUser: async (user) => {
            saved = user.discordGuildId;
            return DISCORD_USER;
          },
        },
      },
    },
  };
  const interaction = { ...fakeInteraction(channelId, { guildId }), commandName: 'ask', isChatInputCommand: () => true };
  await interactionCreate.execute(client, interaction);
  return saved;
}

// Core lists a guild's members from these rows, so a Private row must still name its guild.
test('the local user row of a Private channel is filed under its guild and channel', async () => {
  assert.equal(await localKeyOf('2001'), `${GUILD_ID}:ch:2001`);
  assert.equal(await localKeyOf('semi-1'), GUILD_ID);
  assert.equal(await localKeyOf('dm-1', null), 'DM');
});

test('v1 guild erasure clears the guild and each Private channel scope, then drops those rows', async () => {
  const cleared = [];
  const queries = [];
  const pool = {
    query: async (sql, params) => {
      queries.push({ sql, params });
      return sql.startsWith('SELECT')
        ? {
            rows: [
              { core_user_id: 'c1', discord_user_id: '3001', discord_guild_id: GUILD_ID },
              { core_user_id: 'c2', discord_user_id: '3001', discord_guild_id: `${GUILD_ID}:ch:2001` },
              { core_user_id: 'c3', discord_user_id: '3002', discord_guild_id: `${GUILD_ID}:ch:2002` },
            ],
          }
        : { rows: [] };
    },
  };

  await eraseGuildMembers({
    guildId: GUILD_ID,
    includeCommunity: false,
    coreRagClient: {
      clearMemory: async (discordUserId, { memoryScope = null }) => {
        cleared.push(`${discordUserId}/${memoryScope}`);
        return { status: 'ok' };
      },
    },
    repositories: { users: { pool }, interactions: { pool } },
    logger: { warn: () => {}, info: () => {} },
  });

  assert.deepEqual(cleared.sort(), ['3001/2001', '3001/null', '3002/2002', '3002/null']);
  const [select] = queries;
  assert.match(select.sql, /discord_guild_id = \$1 OR starts_with\(discord_guild_id, \$2\)/);
  assert.deepEqual(select.params, [GUILD_ID, `${GUILD_ID}:ch:`]);
  const dropped = queries.find((query) => query.sql.startsWith('DELETE FROM discord_users'));
  assert.deepEqual(dropped.params, [['c1', 'c2', 'c3']]);
  assert.doesNotMatch(dropped.sql, /discord_guild_id/);
});
