const CHANNEL_SEPARATOR = ':ch:';

// The tenant stays the real guild (quota, lore, ceilings, erasure); a Private channel only narrows the memory.
export function resolveMemoryScope(client, context) {
  const tenantId = context.guildId ?? null;
  const isPrivate = client.services.guildSettingsCache?.get(context.channelId)?.mode === 'private';
  return { tenantId, memoryScope: tenantId && isPrivate ? context.channelId : null };
}

// Core lists a guild's members from these rows, so the key names the guild even for a Private channel.
export function localGuildKey({ tenantId, memoryScope }) {
  if (!tenantId) return 'DM';
  return memoryScope ? `${tenantId}${CHANNEL_SEPARATOR}${memoryScope}` : tenantId;
}

export function guildKeyPrefix(guildId) {
  return `${guildId}${CHANNEL_SEPARATOR}`;
}

export function memoryScopeOfGuildKey(guildKey, guildId) {
  const prefix = guildKeyPrefix(guildId);
  return guildKey?.startsWith(prefix) ? guildKey.slice(prefix.length) : null;
}
