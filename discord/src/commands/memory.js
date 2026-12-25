import {
  SlashCommandBuilder,
  InteractionContextType,
  ActionRowBuilder,
  ButtonBuilder,
  ButtonStyle,
  ComponentType,
} from 'discord.js';
import { resolveMemoryScope } from '../services/memoryScope.js';

// MEM-008: the consent is per (Discord user, guild or Private channel) and per user in DMs, as Core derives memory_subject from the token.
export const data = new SlashCommandBuilder()
  .setName('memory')
  .setDescription('Bật, tắt hoặc xem trí nhớ dài hạn của Chisa về Senpai (áp dụng riêng cho nơi Senpai đang dùng lệnh)')
  .addSubcommand((sub) => sub.setName('on').setDescription('Bật trí nhớ dài hạn ở nơi này'))
  .addSubcommand((sub) => sub.setName('off').setDescription('Tắt và xoá trí nhớ dài hạn ở nơi này'))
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
export const MEMORY_OFF_CANCELLED = 'Dạ, Chisa giữ nguyên trí nhớ của Senpai nhé.';

const SERVER_SCOPE = { note: 'chỉ áp dụng ở server này', place: 'ở server này' };
const DM_SCOPE = { note: 'chỉ áp dụng khi Senpai nhắn riêng với Chisa', place: 'trong tin nhắn riêng' };

// A DM has no guild, so the wording must not claim "this server".
export function scopeFor(interaction) {
  return interaction.guildId ? SERVER_SCOPE : DM_SCOPE;
}

export function buildOffConfirm(scope) {
  return `Senpai chắc chứ ạ? Tắt trí nhớ sẽ **xoá hết** những gì Chisa nhớ về Senpai, ${scope.note} thôi ạ.`;
}

export function buildOffWorking(scope) {
  return `Dạ, Chisa đang xoá trí nhớ của Senpai ${scope.place}...`;
}

export function buildOffDone(scope) {
  return `Dạ, Chisa đã tắt và xoá trí nhớ dài hạn về Senpai, chỉ ${scope.place} thôi ạ. Senpai muốn bật lại lúc nào cũng được.`;
}

export function buildStatusReply({ enabled, retentionDays }, scope) {
  if (!enabled) {
    return `Trí nhớ dài hạn đang **tắt**, Chisa không nhớ gì mới về Senpai (${scope.note}) ạ.`;
  }
  const keep = retentionDays ? `, Chisa giữ ${retentionDays} ngày` : '';
  return `Trí nhớ dài hạn đang **bật**${keep} (${scope.note}) ạ.`;
}

export function buildOnReply({ retentionDays }, scope) {
  return `Dạ, Chisa đã bật trí nhớ dài hạn, giữ ${retentionDays ?? RETENTION_DAYS} ngày (${scope.note}) ạ.`;
}

function identity(client, interaction) {
  const { tenantId, memoryScope } = resolveMemoryScope(client, interaction);
  return {
    discordUserId: interaction.user.id,
    guildId: tenantId,
    channelId: interaction.channelId ?? null,
    memoryScope,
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
  const message = await interaction.editReply({ content: buildOffConfirm(scopeFor(interaction)), components: [confirmRow()] });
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
  await click.update({ content: buildOffWorking(scopeFor(interaction)), components: [] });
  return true;
}

async function turnOff({ client, coreRagClient, interaction }) {
  if (!(await askConfirmation(interaction))) return;
  await coreRagClient.setMemoryConsent({ ...identity(client, interaction), enabled: false });
  await interaction.editReply({ content: buildOffDone(scopeFor(interaction)), components: [] });
}

async function turnOn({ client, coreRagClient, interaction }) {
  const consent = await coreRagClient.setMemoryConsent({
    ...identity(client, interaction),
    enabled: true,
    retentionDays: RETENTION_DAYS,
  });
  await interaction.editReply({ content: buildOnReply(consent, scopeFor(interaction)) });
}

async function showStatus({ client, coreRagClient, interaction }) {
  const consent = await coreRagClient.getMemoryConsent(identity(client, interaction));
  await interaction.editReply({ content: buildStatusReply(consent, scopeFor(interaction)) });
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
    await HANDLERS[interaction.options.getSubcommand()]({ client, coreRagClient, interaction });
  } catch (error) {
    logger.error({ err: error }, 'Discord /memory failed');
    await interaction.editReply({ content: MEMORY_FAILED, components: [] });
  }
}
