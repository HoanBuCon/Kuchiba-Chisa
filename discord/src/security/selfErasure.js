// Self `/clear mode:private`: Core erases the memory, then the bot erases what only it stores.

import { resolveMemoryScope } from '../services/memoryScope.js';

export async function eraseOwnPrivateMemory({ client, context, discordUserId, coreUserId, interactionId }) {
  const { coreRagClient, repositories } = client.services;
  const { tenantId, memoryScope } = resolveMemoryScope(client, context);

  const result = await coreRagClient.clearSelfMemory(discordUserId, {
    guildId: tenantId,
    channelId: context.channelId,
    memoryScope,
  });
  // The mapping is what finds this member for a later guild erasure, so keep it until Core is done.
  if (result?.status === 'pending_retry') {
    throw new Error('Core erasure is pending retry');
  }

  await repositories.interactions.clearUserInteractions(coreUserId, interactionId);
  if (tenantId) {
    await repositories.guildSettings.forgetSetupUser(tenantId, discordUserId);
  }
  await repositories.users.deleteUser(coreUserId);
}
