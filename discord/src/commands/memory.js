import {
  SlashCommandBuilder,
  InteractionContextType,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  ComponentType,
} from 'discord.js';

// MEM-008: the consent is per (Discord user, guild) because Core derives memory_subject from the token's guild.
export const data = new SlashCommandBuilder()
  .setName('memory')
  .setDescription('Bật, tắt hoặc xem trí nhớ dài hạn của Chisa về Senpai (chỉ áp dụng ở server này)')
  .addSubcommand((sub) => sub.setName('on').setDescription('Bật trí nhớ dài hạn ở server này'))
  .addSubcommand((sub) => sub.setName('off').setDescription('Tắt và xoá trí nhớ dài hạn ở server này'))
  .addSubcommand((sub) => sub.setName('status').setDescription('Xem trí nhớ dài hạn đang bật hay tắt'))
  .setContexts([
    InteractionContextType.Guild,
    InteractionContextType.BotDM,
    InteractionContextType.PrivateChannel,
  ]);

export const RETENTION_DAYS = 365;
export const CONFIRM_TIMEOUT_MS = 30_000;
export const CONFIRM_BUTTON_ID = 'memory:off:confirm';
export const CANCEL_BUTTON_ID = 'memory:off:cancel';

export const MEMORY_FAILED = 'Chisa chưa xử lý được trí nhớ lúc này, Senpai thử lại sau ít phút nhé.';
export const MEMORY_TOO_FAST = 'Senpai bấm nhanh quá, Chisa theo không kịp ạ. Senpai chờ một chút rồi thử lại nhé.';
export const MEMORY_OFF_CONFIRM =
  'Senpai chắc chứ ạ? Tắt trí nhớ sẽ **xoá hết** những gì Chisa nhớ về Senpai, chỉ áp dụng ở server này thôi ạ.';
export const MEMORY_OFF_WORKING = 'Dạ, Chisa đang xoá trí nhớ của Senpai ở server này...';
export const MEMORY_OFF_CANCELLED = 'Dạ, Chisa giữ nguyên trí nhớ của Senpai nhé.';
export const MEMORY_OFF_DONE =
  'Dạ, Chisa đã tắt và xoá trí nhớ dài hạn về Senpai, chỉ ở server này thôi ạ. Senpai muốn bật lại lúc nào cũng được.';

const SCOPE_NOTE = 'chỉ áp dụng ở server này';

export function buildStatusReply({ enabled, retentionDays }) {
  if (!enabled) {
    return `Trí nhớ dài hạn đang **tắt**, Chisa không nhớ gì mới về Senpai (${SCOPE_NOTE}) ạ.`;
  }
  const keep = retentionDays ? `, Chisa giữ ${retentionDays} ngày` : '';
  return `Trí nhớ dài hạn đang **bật**${keep} (${SCOPE_NOTE}) ạ.`;
}

export function buildOnReply({ retentionDays }) {
  return `Dạ, Chisa đã bật trí nhớ dài hạn, giữ ${retentionDays ?? RETENTION_DAYS} ngày (${SCOPE_NOTE}) ạ.`;
}

function identity(interaction) {
  return {
    discordUserId: interaction.user.id,
    guildId: interaction.guildId ?? null,
    channelId: interaction.channelId ?? null,
  };
}

function confirmRow() {
  return new ActionRowBuilder().addComponents(
    new ButtonBuilder().setCustomId(CONFIRM_BUTTON_ID).setLabel('Tắt và xoá').setStyle(ButtonStyle.Danger),
    new ButtonBuilder().setCustomId(CANCEL_BUTTON_ID).setLabel('Giữ lại').setStyle(ButtonStyle.Secondary),
  );
}

// True only on an explicit confirm click by the same user; a timeout or cancel leaves memory untouched.
async function askConfirmation(interaction) {
  const message = await interaction.editReply({ content: MEMORY_OFF_CONFIRM, components: [confirmRow()] });
  let click;
  try {
    click = await message.awaitMessageComponent({
      componentType: ComponentType.Button,
      filter: (i) => i.user.id === interaction.user.id,
      time: CONFIRM_TIMEOUT_MS,
    });
  } catch {
    await interaction.editReply({ content: MEMORY_OFF_CANCELLED, components: [] });
    return false;
  }
  if (click.customId !== CONFIRM_BUTTON_ID) {
    await click.update({ content: MEMORY_OFF_CANCELLED, components: [] });
    return false;
  }
  await click.update({ content: MEMORY_OFF_WORKING, components: [] });
  return true;
}

async function turnOff({ coreRagClient, interaction }) {
  if (!(await askConfirmation(interaction))) return;
  await coreRagClient.setMemoryConsent({ ...identity(interaction), enabled: false });
  await interaction.editReply({ content: MEMORY_OFF_DONE, components: [] });
}

async function turnOn({ coreRagClient, interaction }) {
  const consent = await coreRagClient.setMemoryConsent({
    ...identity(interaction),
    enabled: true,
    retentionDays: RETENTION_DAYS,
  });
  await interaction.editReply({ content: buildOnReply(consent) });
}

async function showStatus({ coreRagClient, interaction }) {
  const consent = await coreRagClient.getMemoryConsent(identity(interaction));
  await interaction.editReply({ content: buildStatusReply(consent) });
}

const HANDLERS = { on: turnOn, off: turnOff, status: showStatus };

export async function execute(client, interaction) {
  const { logger, rateLimiter, coreRagClient } = client.services;

  if (!rateLimiter.allow(`${interaction.user.id}:memory`).allowed) {
    await interaction.reply({ content: MEMORY_TOO_FAST, ephemeral: true });
    return;
  }

  await interaction.deferReply({ ephemeral: true });
  try {
    await HANDLERS[interaction.options.getSubcommand()]({ coreRagClient, interaction });
  } catch (error) {
    logger.error({ err: error }, 'Discord /memory failed');
    await interaction.editReply({ content: MEMORY_FAILED, components: [] });
  }
}
