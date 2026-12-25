// Only sizes and ids are kept: message text lives in thread_turns alone (ADR-0006, MEM-007).
function withLength(metadata, key, length) {
  return length === null ? metadata : { ...metadata, [key]: length };
}

export class InteractionRepository {
  constructor(pool) {
    this.pool = pool;
  }

  async createInteraction({
    discordUserId,
    coreUserId,
    discordUserName = null,
    discordUserGlobalName = null,
    discordUserTag = null,
    discordGuildId = null,
    discordGuildName = null,
    discordChannelId = null,
    discordChannelName = null,
    discordMessageId = null,
    commandName,
    messageLength = null,
    status = 'pending',
    metadata = {},
  }) {
    const result = await this.pool.query(
      `INSERT INTO discord_interactions (
         discord_user_id,
         core_user_id,
         discord_user_name,
         discord_user_global_name,
         discord_user_tag,
         discord_guild_id,
         discord_guild_name,
         discord_channel_id,
         discord_channel_name,
         discord_message_id,
         command_name,
         status,
         metadata,
         created_at,
         updated_at
       ) VALUES ($1,$2,$3,$4,$5,$6,$7,$8,$9,$10,$11,$12,$13::jsonb,NOW(),NOW())
       RETURNING id`,
      [
        discordUserId,
        coreUserId,
        discordUserName,
        discordUserGlobalName,
        discordUserTag,
        discordGuildId,
        discordGuildName,
        discordChannelId,
        discordChannelName,
        discordMessageId,
        commandName,
        status,
        JSON.stringify(withLength(metadata, 'message_length', messageLength)),
      ],
    );

    return result.rows[0].id;
  }

  async markCoreRequest(id) {
    await this.pool.query(
      `UPDATE discord_interactions
       SET status = 'calling_core',
           core_request_at = NOW(),
           updated_at = NOW()
       WHERE id = $1`,
      [id],
    );
  }

  async markSuccess(id, { responseLength = null, metadata = {} }) {
    await this.pool.query(
      `UPDATE discord_interactions
       SET status = 'success',
           core_response_at = NOW(),
           metadata = $2::jsonb,
           updated_at = NOW()
       WHERE id = $1`,
      [id, JSON.stringify(withLength(metadata, 'response_length', responseLength))],
    );
  }

  async markFailure(id, errorMessage, status = 'failed') {
    await this.pool.query(
      `UPDATE discord_interactions
       SET status = $2,
           error_message = $3,
           core_response_at = NOW(),
           updated_at = NOW()
       WHERE id = $1`,
      [id, status, errorMessage],
    );
  }

  async clearUserInteractions(coreUserId, preserveInteractionId = null) {
    if (preserveInteractionId === null) {
      await this.pool.query(
        'DELETE FROM discord_interactions WHERE core_user_id = $1',
        [coreUserId],
      );
      return;
    }

    await this.pool.query(
      'DELETE FROM discord_interactions WHERE core_user_id = $1 AND id <> $2',
      [coreUserId, preserveInteractionId],
    );
    // The preserved row is the record of this clear; it must not keep the member's names.
    await this.pool.query(
      `UPDATE discord_interactions
       SET discord_user_name = NULL,
           discord_user_global_name = NULL,
           discord_user_tag = NULL,
           updated_at = NOW()
       WHERE core_user_id = $1`,
      [coreUserId],
    );
  }

  async createFromContext(context, { coreUserId, commandName, messageLength, status = 'pending', metadata = {} }) {
    const isInteraction = typeof context.editReply === 'function';
    const user = isInteraction ? context.user : context.author;
    const channel = context.channel;
    const guild = context.guild;

    return this.createInteraction({
      discordUserId: user.id,
      coreUserId,
      discordUserName: user.username,
      discordUserGlobalName: user.globalName ?? null,
      discordUserTag: user.tag ?? user.username,
      discordGuildId: context.guildId ?? null,
      discordGuildName: guild?.name ?? null,
      discordChannelId: context.channelId,
      discordChannelName: channel?.name ?? null,
      discordMessageId: context.id,
      commandName,
      messageLength,
      status,
      metadata,
    });
  }
}
