import { SlashCommandBuilder, InteractionContextType } from 'discord.js';
import { env } from '../config/env.js';

export const data = new SlashCommandBuilder()
  .setName('link')
  .setDescription('Hướng dẫn liên kết tài khoản Discord với tài khoản Chisa trên web')
  .setContexts([
    InteractionContextType.Guild,
    InteractionContextType.BotDM,
    InteractionContextType.PrivateChannel,
  ]);

export const LINK_UNAVAILABLE =
  'Xin lỗi Senpai, phần liên kết tài khoản Chisa vẫn chưa mở được ạ. Khi nào sẵn sàng, Chisa sẽ báo Senpai ngay nhé.';

export function buildLinkReply(linkUrl) {
  if (!linkUrl) {
    return LINK_UNAVAILABLE;
  }
  // Angle brackets stop Discord from unfurling the page into an embed.
  return (
    'Dạ, Senpai mở trang này, đăng nhập tài khoản Chisa rồi bấm "Liên kết Discord" là xong ạ:\n' +
    `<${linkUrl}>\n\n` +
    'Chisa không bao giờ hỏi mật khẩu hay mã đăng nhập của Senpai trong Discord đâu, ' +
    'nên Senpai đừng gửi chúng cho ai trong này nhé.'
  );
}

export async function execute(_client, interaction) {
  await interaction.reply({ content: buildLinkReply(env.web.linkUrl), ephemeral: true });
}
