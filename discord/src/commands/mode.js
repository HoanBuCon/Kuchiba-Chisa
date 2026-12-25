import { SlashCommandBuilder, InteractionContextType } from 'discord.js';
import { resolveMemoryScope } from '../services/memoryScope.js';

// MODE-009: /mode sets the thread mode here; a guild admin may cap the channel, which only ever narrows.
export const data = new SlashCommandBuilder()
  .setName('mode')
  .setDescription('Chọn chế độ trả lời của Chisa trong cuộc trò chuyện này')
  .addSubcommand((sub) =>
    sub
      .setName('set')
      .setDescription('Chọn chế độ cho cuộc trò chuyện này')
      .addStringOption((option) =>
        option
          .setName('mode')
          .setDescription('Advanced hoặc Agentic')
          .setRequired(true)
          .addChoices({ name: 'Advanced', value: 'advanced' }, { name: 'Agentic', value: 'agentic' }),
      ),
  )
  .addSubcommand((sub) =>
    sub
      .setName('ceiling')
      .setDescription('Quản trị viên: đặt trần chế độ cho kênh này')
      .addStringOption((option) =>
        option
          .setName('ceiling')
          .setDescription('Trần chế độ của kênh')
          .setRequired(true)
          .addChoices({ name: 'Advanced', value: 'advanced' }, { name: 'Agentic', value: 'agentic' }),
      ),
  )
  .setContexts([
    InteractionContextType.Guild,
    InteractionContextType.BotDM,
    InteractionContextType.PrivateChannel,
  ]);

// Only Discord-verified flags count; Administrator implies every permission, ManageGuild included.
export const CEILING_PERMISSION = 'ManageGuild';

export const MODE_FAILED = 'Chisa chưa đổi được chế độ lúc này, Senpai thử lại sau ít phút nhé.';
export const MODE_TOO_FAST = 'Senpai bấm nhanh quá, Chisa theo không kịp ạ. Senpai chờ một chút rồi thử lại nhé.';
export const MODE_NOT_ENTITLED = 'Chế độ Agentic chưa mở cho Senpai, nên Chisa vẫn trả lời bằng Advanced nhé.';
export const MODE_CAPPED = 'Kênh này đang giới hạn ở Advanced, nên Senpai chưa chọn Agentic ở đây được ạ.';
export const CEILING_NOT_ADMIN = 'Chỉ người có quyền Quản lý máy chủ mới đặt được trần chế độ cho kênh thôi ạ.';
export const CEILING_GUILD_ONLY = 'Trần chế độ chỉ đặt được trong kênh của một máy chủ thôi ạ.';

const MODE_NAME = { advanced: 'Advanced', agentic: 'Agentic' };

export function buildModeSetReply(mode) {
  return `Dạ, từ giờ trong cuộc trò chuyện này Chisa sẽ trả lời theo chế độ **${MODE_NAME[mode]}** ạ.`;
}

export function buildCeilingReply(ceiling) {
  if (ceiling === 'agentic') {
    return 'Dạ, Chisa đã gỡ giới hạn của kênh này. Mỗi người dùng được chế độ nào là theo vai trò của họ ạ.';
  }
  return 'Dạ, kênh này giờ chỉ trả lời tối đa ở chế độ **Advanced**, kể cả với Chía-con ạ.';
}

function coreErrorCode(error) {
  return error?.status === 403 ? error.payload?.detail?.code : undefined;
}

export function buildModeErrorReply(error) {
  const code = coreErrorCode(error);
  if (code === 'mode_not_entitled') return MODE_NOT_ENTITLED;
  if (code === 'mode_capped_by_channel') return MODE_CAPPED;
  return MODE_FAILED;
}

async function setThreadMode({ client, coreRagClient, interaction }) {
  // The thread belongs to the memory owner, so /mode must name the same one as chat.
  const { tenantId, memoryScope } = resolveMemoryScope(client, interaction);
  const { mode } = await coreRagClient.setChannelMode({
    discordUserId: interaction.user.id,
    guildId: tenantId,
    memoryScope,
    channelId: interaction.channelId ?? null,
    mode: interaction.options.getString('mode', true),
  });
  return buildModeSetReply(mode);
}

async function setChannelCeiling({ coreRagClient, interaction }) {
  const { ceiling } = await coreRagClient.setChannelCeiling({
    discordUserId: interaction.user.id,
    guildId: interaction.guildId,
    channelId: interaction.channelId,
    ceiling: interaction.options.getString('ceiling', true),
  });
  return buildCeilingReply(ceiling);
}

// The admin check runs before Core is called, so a non-admin never obtains the admin scope.
function ceilingRefusal(interaction) {
  if (!interaction.guildId) return CEILING_GUILD_ONLY;
  if (!interaction.memberPermissions?.has(CEILING_PERMISSION)) return CEILING_NOT_ADMIN;
  return null;
}

export async function execute(client, interaction) {
  const { logger, rateLimiter, coreRagClient } = client.services;
  const subcommand = interaction.options.getSubcommand();

  if (!rateLimiter.allow(`${interaction.user.id}:mode`).allowed) {
    await interaction.reply({ content: MODE_TOO_FAST, ephemeral: true });
    return;
  }

  if (subcommand === 'ceiling') {
    const refusal = ceilingRefusal(interaction);
    if (refusal) {
      await interaction.reply({ content: refusal, ephemeral: true });
      return;
    }
  }

  await interaction.deferReply({ ephemeral: true });
  try {
    const run = subcommand === 'ceiling' ? setChannelCeiling : setThreadMode;
    await interaction.editReply({ content: await run({ client, coreRagClient, interaction }) });
  } catch (error) {
    logger.error({ err: error }, 'Discord /mode failed');
    await interaction.editReply({ content: buildModeErrorReply(error) });
  }
}
