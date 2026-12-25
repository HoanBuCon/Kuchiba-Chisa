export class GuildSettingsRepository {
  constructor(pool) {
    this.pool = pool;
  }

  async setChisaChannel(guildId, channelId, setupByUserId, mode = 'private') {
    await this.pool.query(
      `INSERT INTO guild_settings (discord_guild_id, chisa_channel_id, setup_by_user_id, mode, updated_at)
       VALUES ($1, $2, $3, $4, NOW())
       ON CONFLICT (chisa_channel_id)
       DO UPDATE SET setup_by_user_id = $3, mode = $4, updated_at = NOW()`,
      [guildId, channelId, setupByUserId, mode || 'private']
    );
  }

  async disableChisaChannel(channelId) {
    await this.pool.query(
      `DELETE FROM guild_settings
       WHERE chisa_channel_id = $1`,
      [channelId]
    );
  }

  // Returns the removed channel IDs so the caller can evict its cache and notify each channel.
  async disableAllChisaChannels(guildId) {
    const res = await this.pool.query(
      `DELETE FROM guild_settings
       WHERE discord_guild_id = $1
       RETURNING chisa_channel_id`,
      [guildId]
    );
    return res.rows.map((row) => row.chisa_channel_id);
  }

  // The channel stays set up; only the reference to the erased person goes (SEC-DATA-002).
  async forgetSetupUser(guildId, userId) {
    await this.pool.query(
      `UPDATE guild_settings
       SET setup_by_user_id = NULL, updated_at = NOW()
       WHERE discord_guild_id = $1 AND setup_by_user_id = $2`,
      [guildId, userId],
    );
  }

  async getAllSettings() {
    const res = await this.pool.query("SELECT discord_guild_id, chisa_channel_id, COALESCE(mode, 'private') AS mode FROM guild_settings");
    return res.rows;
  }

  async setClearCutoff(guildId, timestampMs) {
    await this.pool.query(
      `INSERT INTO guild_clear_cutoffs (discord_guild_id, cleared_at, updated_at)
       VALUES ($1, $2, NOW())
       ON CONFLICT (discord_guild_id)
       DO UPDATE SET cleared_at = $2, updated_at = NOW()`,
      [guildId, timestampMs]
    );
  }

  async getAllClearCutoffs() {
    const res = await this.pool.query("SELECT discord_guild_id, cleared_at FROM guild_clear_cutoffs");
    return res.rows;
  }
}
