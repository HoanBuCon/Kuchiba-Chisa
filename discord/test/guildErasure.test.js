import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import test from 'node:test';

import { eraseGuildMembers, isCoreErasureCompleted } from '../src/security/guildErasure.js';

const silentLogger = { warn: () => {}, info: () => {} };

function fakeRepositories(coreUserIds) {
  const deleted = [];
  const updated = [];
  const pool = {
    query: async (sql, params) => {
      if (sql.startsWith('SELECT core_user_id')) {
        return {
          rows: coreUserIds.map((id) => ({
            core_user_id: id,
            discord_user_id: `d${id}`,
          })),
        };
      }
      if (sql.startsWith('DELETE')) {
        deleted.push({ sql, params });
        return { rowCount: 1 };
      }
      if (sql.startsWith('UPDATE')) {
        updated.push({ sql, params });
        return { rowCount: 1 };
      }
      throw new Error(`unexpected SQL: ${sql}`);
    },
  };
  return { repositories: { users: { pool }, interactions: { pool } }, deleted, updated };
}

function fakeCore({ failUser = null, pendingUser = null, communityStatus = 'success' } = {}) {
  const calls = [];
  return {
    calls,
    client: {
      clearCommunityMemory: async (args) => {
        calls.push({ type: 'community', args });
        if (communityStatus === 'throw') throw new Error('core down');
        return { status: communityStatus };
      },
      clearMemory: async (discordUserId, options) => {
        calls.push({ type: 'user', discordUserId, options });
        if (discordUserId === `d${failUser}`) throw new Error('core 500');
        if (discordUserId === `d${pendingUser}`) return { status: 'pending_retry' };
        return { status: 'ok' };
      },
    },
  };
}

test('mappings are deleted only after every erasure step completed', async () => {
  const { repositories, deleted } = fakeRepositories(['u1', 'u2']);
  const core = fakeCore();
  const result = await eraseGuildMembers({
    guildId: 'g1', includeCommunity: true, coreRagClient: core.client, repositories, logger: silentLogger,
  });
  assert.deepEqual(result, { complete: true, totalUsers: 2, failedSteps: 0 });
  assert.equal(core.calls.filter((c) => c.type === 'user').length, 2);
  assert.equal(deleted.length, 2);
  const mappingDelete = deleted.find((d) => d.sql.includes('discord_users'));
  // Scoped to the erased users, so members mapped mid-run keep their retry handle.
  assert.deepEqual(mappingDelete.params, [['u1', 'u2']]);
});

test('a completed guild erasure also removes the guild interaction log (TG-4)', async () => {
  const { repositories, deleted } = fakeRepositories(['u1']);
  await eraseGuildMembers({
    guildId: 'g1', includeCommunity: false, coreRagClient: fakeCore().client, repositories, logger: silentLogger,
  });
  const interactionDelete = deleted.find((d) => d.sql.includes('discord_interactions'));
  assert.deepEqual(interactionDelete.params, ['g1']);
});

test('an incomplete guild erasure keeps the interaction log for the retry (TG-4)', async () => {
  const { repositories, deleted } = fakeRepositories(['u1']);
  await eraseGuildMembers({
    guildId: 'g1', includeCommunity: false, coreRagClient: fakeCore({ failUser: 'u1' }).client, repositories, logger: silentLogger,
  });
  assert.equal(deleted.some((d) => d.sql.includes('discord_interactions')), false);
});

test('erasure targets every member by Discord user id within this guild', async () => {
  const { repositories, deleted } = fakeRepositories(['u1', 'u2']);
  const core = fakeCore();
  const result = await eraseGuildMembers({
    guildId: 'g1', includeCommunity: false, coreRagClient: core.client, repositories, logger: silentLogger,
  });
  assert.equal(result.complete, true);
  assert.deepEqual(core.calls.filter((c) => c.type === 'user').map((c) => c.discordUserId), ['du1', 'du2']);
  assert.ok(core.calls.filter((c) => c.type === 'user').every((c) => c.options.guildId === 'g1'));
  assert.deepEqual(deleted.find((d) => d.sql.includes('discord_users')).params, [['u1', 'u2']]);
});

test('a failed user erasure keeps the Discord mapping for retry', async () => {
  const { repositories, deleted } = fakeRepositories(['u1', 'u2', 'u3']);
  const core = fakeCore({ failUser: 'u2' });
  const result = await eraseGuildMembers({
    guildId: 'g1', includeCommunity: true, coreRagClient: core.client, repositories, logger: silentLogger,
  });
  assert.equal(result.complete, false);
  assert.equal(result.failedSteps, 1);
  // Partial-failure semantics preserved: remaining users are still attempted.
  assert.equal(core.calls.filter((c) => c.type === 'user').length, 3);
  assert.deepEqual(deleted, []);
});

test('pending_retry from Core is not treated as completed', async () => {
  const { repositories, deleted } = fakeRepositories(['u1']);
  const core = fakeCore({ pendingUser: 'u1' });
  const result = await eraseGuildMembers({
    guildId: 'g1', includeCommunity: false, coreRagClient: core.client, repositories, logger: silentLogger,
  });
  assert.equal(result.complete, false);
  assert.deepEqual(deleted, []);
});

test('community erasure failure blocks mapping deletion during nuke', async () => {
  const { repositories, deleted } = fakeRepositories(['u1']);
  const core = fakeCore({ communityStatus: 'throw' });
  const result = await eraseGuildMembers({
    guildId: 'g1', includeCommunity: true, coreRagClient: core.client, repositories, logger: silentLogger,
  });
  assert.equal(result.complete, false);
  assert.deepEqual(deleted, []);
});

test('completion status contract', () => {
  assert.equal(isCoreErasureCompleted({ status: 'ok' }), true);
  assert.equal(isCoreErasureCompleted({ status: 'success' }), true);
  assert.equal(isCoreErasureCompleted({ status: 'pending_retry' }), false);
  assert.equal(isCoreErasureCompleted(null), false);
});

test('clear command never deletes guild mappings outside the guarded helper', () => {
  const source = readFileSync(new URL('../src/commands/clear.js', import.meta.url), 'utf8');
  assert.equal(source.includes('DELETE FROM discord_users'), false);
  assert.equal(source.includes('.catch((err) => {\n            logger.warn({ err, coreUserId }'), false);
  const permissions = readFileSync(new URL('../src/utils/permissions.js', import.meta.url), 'utf8');
  assert.equal(/role\.name/.test(permissions), false);
});

function fakeV2Core({ status = 'ok', throws = false } = {}) {
  const calls = [];
  return {
    calls,
    client: {
      usesGuildErasureV2: () => true,
      clearGuildMemory: async (args) => {
        calls.push(args);
        if (throws) throw new Error('core down');
        return { status };
      },
      clearCommunityMemory: async () => { throw new Error('v1 path must not run'); },
      clearMemory: async () => { throw new Error('v1 path must not run'); },
    },
  };
}

test('v2 nuke is one guild call and mappings go only after it completed', async () => {
  const { repositories, deleted } = fakeRepositories(['u1', 'u2']);
  const core = fakeV2Core();
  const result = await eraseGuildMembers({
    guildId: 'g1', includeCommunity: true, coreRagClient: core.client, repositories, logger: silentLogger,
  });
  assert.deepEqual(result, { complete: true, totalUsers: 2, failedSteps: 0 });
  assert.deepEqual(core.calls, [{ guildId: 'g1', mode: 'all' }]);
  assert.deepEqual(deleted.find((d) => d.sql.includes('discord_users')).params, [['u1', 'u2']]);
});

test('v2 private-all asks Core for the private mode only', async () => {
  const { repositories } = fakeRepositories(['u1']);
  const core = fakeV2Core();
  await eraseGuildMembers({
    guildId: 'g1', includeCommunity: false, coreRagClient: core.client, repositories, logger: silentLogger,
  });
  assert.deepEqual(core.calls, [{ guildId: 'g1', mode: 'private' }]);
});

test('v2 pending_retry or an error keeps the mappings so the command can be re-run', async () => {
  for (const options of [{ status: 'pending_retry' }, { throws: true }]) {
    const { repositories, deleted } = fakeRepositories(['u1']);
    const core = fakeV2Core(options);
    const result = await eraseGuildMembers({
      guildId: 'g1', includeCommunity: true, coreRagClient: core.client, repositories, logger: silentLogger,
    });
    assert.equal(result.complete, false);
    assert.equal(result.failedSteps, 1);
    assert.deepEqual(deleted, []);
  }
});

test('v2 hands onStarted to Core only when the caller wants to be told', async () => {
  const { repositories } = fakeRepositories(['u1']);
  const core = fakeV2Core();
  const onStarted = () => {};
  await eraseGuildMembers({
    guildId: 'g1', includeCommunity: false, coreRagClient: core.client, repositories, logger: silentLogger, onStarted,
  });
  assert.deepEqual(core.calls, [{ guildId: 'g1', mode: 'private', onStarted }]);
});

test('v2 job still running reports inProgress and keeps the mappings', async () => {
  const { repositories, deleted } = fakeRepositories(['u1']);
  const core = fakeV2Core({ status: 'in_progress' });
  const result = await eraseGuildMembers({
    guildId: 'g1', includeCommunity: true, coreRagClient: core.client, repositories, logger: silentLogger,
  });
  assert.deepEqual(result, { complete: false, totalUsers: 1, failedSteps: 1, inProgress: true });
  assert.deepEqual(deleted, []);
});

test('a completed guild erasure forgets who set up the guild but keeps its settings (P-4)', async () => {
  const { repositories, deleted, updated } = fakeRepositories(['u1']);
  await eraseGuildMembers({
    guildId: 'g1', includeCommunity: true, coreRagClient: fakeV2Core().client, repositories, logger: silentLogger,
  });
  assert.equal(updated.length, 1);
  assert.match(updated[0].sql, /^UPDATE guild_settings SET setup_by_user_id = NULL, updated_at = NOW\(\) WHERE discord_guild_id = \$1$/);
  assert.deepEqual(updated[0].params, ['g1']);
  assert.equal(deleted.some((d) => d.sql.includes('guild_settings')), false);
});

test('an incomplete guild erasure leaves the guild settings untouched (P-4)', async () => {
  const { repositories, updated } = fakeRepositories(['u1']);
  await eraseGuildMembers({
    guildId: 'g1', includeCommunity: true, coreRagClient: fakeV2Core({ throws: true }).client, repositories, logger: silentLogger,
  });
  assert.deepEqual(updated, []);
});
