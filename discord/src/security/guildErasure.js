// Guild-wide erasure coordination for `/clear ... scope:all` and `nuke` (B-3).
//
// The Discord mapping (`discord_users`: Discord user ↔ local row) is the only
// handle that lets an operator retry a Core erasure later. It is therefore removed
// only after EVERY mandatory Core erasure step acknowledged completion. Any failure
// or `pending_retry` keeps the mapping (and interaction records) so the command can
// be safely re-run; nothing is reported as fully cleared when it was not.

import { guildKeyPrefix, memoryScopeOfGuildKey } from '../services/memoryScope.js';

const COMPLETED_STATUSES = new Set(['ok', 'success', 'completed']);

export function isCoreErasureCompleted(payload) {
  return Boolean(payload && COMPLETED_STATUSES.has(String(payload.status ?? '').toLowerCase()));
}

const IN_PROGRESS_STATUS = 'in_progress';

// Core memory is per (guild, user) and per Private channel; every mapped member has the guild copy too.
function memoryOwners(rows, guildId) {
  const owners = new Map();
  for (const row of rows) {
    for (const memoryScope of [null, memoryScopeOfGuildKey(row.discord_guild_id, guildId)]) {
      const discordUserId = row.discord_user_id;
      owners.set(`${discordUserId}/${memoryScope}`, { discordUserId, memoryScope });
    }
  }
  return [...owners.values()];
}

async function runStep(step, logger, logContext, failures) {
  try {
    const payload = await step();
    if (!isCoreErasureCompleted(payload)) {
      failures.push({ step: logContext.step, inProgress: payload?.status === IN_PROGRESS_STATUS });
      logger.warn({ ...logContext, status: payload?.status ?? null }, 'Core erasure not completed');
    }
  } catch (err) {
    failures.push({ step: logContext.step, inProgress: false });
    logger.warn({ ...logContext, err }, 'Core erasure step failed');
  }
}

/**
 * Erase Core memory for every mapped member of a guild (and optionally the guild's
 * community memory), deleting local mappings only when all steps completed.
 *
 * `onStarted` fires once Core accepted the guild erasure as a background job; `inProgress` in the result means
 * the job outlived the wait, is still running, and re-running the command joins it.
 *
 * @returns {Promise<{complete: boolean, totalUsers: number, failedSteps: number, inProgress?: boolean}>}
 */
export async function eraseGuildMembers({
  guildId,
  includeCommunity,
  coreRagClient,
  repositories,
  logger,
  onStarted = null,
}) {
  const failures = [];

  // Core reads the member list from the same mapping table, so it must still exist when the call is made.
  const res = await repositories.users.pool.query(
    'SELECT core_user_id, discord_user_id, discord_guild_id FROM discord_users WHERE discord_guild_id = $1 OR starts_with(discord_guild_id, $2)',
    [guildId, guildKeyPrefix(guildId)],
  );
  const coreUserIds = res.rows.map((row) => row.core_user_id);

  if (coreRagClient.usesGuildErasureV2?.()) {
    await runStep(
      () =>
        coreRagClient.clearGuildMemory({
          guildId,
          mode: includeCommunity ? 'all' : 'private',
          ...(onStarted ? { onStarted } : {}),
        }),
      logger,
      { guildId, step: 'guild' },
      failures,
    );
  } else {
    if (includeCommunity) {
      await runStep(
        () => coreRagClient.clearCommunityMemory({ guildId, scope: 'all' }),
        logger,
        { guildId, step: 'community' },
        failures,
      );
    }
    for (const { discordUserId, memoryScope } of memoryOwners(res.rows, guildId)) {
      await runStep(
        () => coreRagClient.clearMemory(discordUserId, { guildId, memoryScope, scopes: ['chat:clear:any'] }),
        logger,
        { guildId, discordUserId, step: 'user' },
        failures,
      );
    }
  }

  const complete = failures.length === 0;
  if (complete) {
    await repositories.interactions.pool.query(
      'DELETE FROM discord_interactions WHERE discord_guild_id = $1',
      [guildId],
    );
    // Only the mappings whose Core memory was erased above; a member mapped while
    // this ran keeps its mapping (and thus its retry handle).
    await repositories.users.pool.query(
      'DELETE FROM discord_users WHERE core_user_id = ANY($1::uuid[])',
      [coreUserIds],
    );
    // The channel setup belongs to the server and stays; only the person who did it is forgotten.
    await repositories.users.pool.query(
      'UPDATE guild_settings SET setup_by_user_id = NULL, updated_at = NOW() WHERE discord_guild_id = $1',
      [guildId],
    );
  } else {
    logger.warn(
      { guildId, failedSteps: failures.length, totalUsers: coreUserIds.length },
      'Guild erasure incomplete; Discord mappings retained for retry',
    );
  }

  const inProgress = failures.some((failure) => failure.inProgress);
  return {
    complete,
    totalUsers: coreUserIds.length,
    failedSteps: failures.length,
    ...(inProgress ? { inProgress } : {}),
  };
}
