import { SlashCommandBuilder, InteractionContextType } from 'discord.js';

export const data = new SlashCommandBuilder()
  .setName('whoami')
  .setDescription('Xem Discord của bạn đã liên kết với tài khoản Chisa chưa và trần chế độ của bạn')
  .setContexts([
    InteractionContextType.Guild,
    InteractionContextType.BotDM,
    InteractionContextType.PrivateChannel,
  ]);

export const WHOAMI_FAILED = 'Chisa chưa kiểm tra được lúc này, Senpai thử lại sau ít phút nhé.';
export const WHOAMI_TOO_FAST = 'Senpai hỏi nhanh quá, Chisa theo không kịp ạ. Senpai chờ một chút rồi hỏi lại nhé.';

const CEILING_TEXT = {
  advanced: '**Advanced** (Chisa trả lời theo hướng tra cứu và lập luận)',
  agentic: '**Agentic** (Senpai dùng được cả Advanced lẫn Agentic)',
};

export function buildWhoamiReply({ linked, modeCeiling }) {
  const ceiling = CEILING_TEXT[modeCeiling] ?? CEILING_TEXT.advanced;
  if (!linked) {
    return (
      'Dạ, Discord của Senpai chưa liên kết với tài khoản Chisa nào ạ. ' +
      'Senpai gõ `/link` để Chisa chỉ chỗ liên kết nhé.\n' +
      `Trần chế độ hiện tại của Senpai: ${ceiling}.`
    );
  }
  return (
    'Dạ, Discord của Senpai đã liên kết với tài khoản Chisa rồi ạ.\n' +
    `Trần chế độ hiện tại của Senpai: ${ceiling}.`
  );
}

export async function execute(client, interaction) {
  const { logger, rateLimiter, coreRagClient } = client.services;

  if (!rateLimiter.allow(`${interaction.user.id}:whoami`).allowed) {
    await interaction.reply({ content: WHOAMI_TOO_FAST, ephemeral: true });
    return;
  }

  await interaction.deferReply({ ephemeral: true });
  try {
    const status = await coreRagClient.getDiscordLinkStatus({
      discordUserId: interaction.user.id,
      guildId: interaction.guildId ?? null,
      channelId: interaction.channelId ?? null,
    });
    await interaction.editReply({ content: buildWhoamiReply(status) });
  } catch (error) {
    logger.error({ err: error }, 'Discord /whoami failed');
    await interaction.editReply({ content: WHOAMI_FAILED });
  }
}
