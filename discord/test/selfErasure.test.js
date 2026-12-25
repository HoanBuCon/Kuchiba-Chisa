// SEC-DATA-002: a self `/clear` leaves no Discord ID or name behind in the bot's own tables.
import assert from 'node:assert/strict';
import test from 'node:test';

import { DiscordUserRepository } from '../src/repositories/discordUserRepository.js';
import { GuildSettingsRepository } from '../src/repositories/guildSettingsRepository.js';
import { InteractionRepository } from '../src/repositories/interactionRepository.js';
import { eraseOwnPrivateMemory } from '../src/security/selfErasure.js';

const MEMBER = { discordUserId: 'discord-user-1', coreUserId: 'core-1', interactionId: 7 };

function setup(coreResult = {}) {
  const calls = [];
  const pool = {
    async query(statement, parameters) {
      calls.push({ statement: statement.replace(/\s+/g, ' '), parameters });
      return { rows: [] };
    },
  };
  const client = {
    services: {
      coreRagClient: { clearSelfMemory: async () => coreResult },
      guildSettingsCache: new Map(),
      repositories: {
        users: new DiscordUserRepository(pool),
        guildSettings: new GuildSettingsRepository(pool),
        interactions: new InteractionRepository(pool),
      },
    },
  };
  const erase = (guildId) =>
    eraseOwnPrivateMemory({ ...MEMBER, client, context: { guildId, channelId: 'channel-1' } });
  return { calls, erase };
}

const find = (calls, pattern) => calls.find(({ statement }) => pattern.test(statement));

test('a completed self clear removes the mapping and every reference to the member', async () => {
  const { calls, erase } = setup();

  await erase('guild-1');

  assert.deepEqual(find(calls, /DELETE FROM discord_users/).parameters, ['core-1']);
  assert.deepEqual(find(calls, /DELETE FROM discord_interactions/).parameters, ['core-1', 7]);
  assert.match(find(calls, /UPDATE discord_interactions/).statement, /discord_user_tag = NULL/);
  const setupBy = find(calls, /UPDATE guild_settings/);
  assert.match(setupBy.statement, /SET setup_by_user_id = NULL/);
  assert.deepEqual(setupBy.parameters, ['guild-1', 'discord-user-1']);
  assert.equal(find(calls, /DELETE FROM guild_settings/), undefined);
});

test('a DM clear has no guild setting to touch', async () => {
  const { calls, erase } = setup();

  await erase(null);

  assert.ok(find(calls, /DELETE FROM discord_users/));
  assert.equal(find(calls, /guild_settings/), undefined);
});

test('a pending Core erasure keeps the mapping and reports failure', async () => {
  const { calls, erase } = setup({ status: 'pending_retry' });

  await assert.rejects(erase('guild-1'), /pending retry/);

  assert.equal(calls.length, 0);
});
