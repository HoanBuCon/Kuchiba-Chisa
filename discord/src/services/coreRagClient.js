import { env } from '../config/env.js';
import { logger } from '../config/logger.js';
import crypto from 'node:crypto';

const MAX_V2_IMAGES = 4;
// Core rejects longer references, so the bot trims them before sending.
const MAX_REFERENCE_AUTHOR_CHARS = 64;
const MAX_REFERENCE_CONTENT_CHARS = 500;
const sleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));
const encodeJwtPart = (value) => Buffer.from(JSON.stringify(value)).toString('base64url');

// The same Discord message always maps to one turn, so a retry never answers twice (CH-004).
export function discordTurnId(messageId) {
  if (!messageId) return crypto.randomUUID();
  const hex = crypto.createHash('sha1').update(`discord:${messageId}`).digest('hex');
  const variant = ((parseInt(hex[16], 16) & 0x3) | 0x8).toString(16);
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-5${hex.slice(13, 16)}-${variant}${hex.slice(17, 20)}-${hex.slice(20, 32)}`;
}

// W3C trace context, so the bot request and the Core turn share one trace (MON-016).
export function createTraceparent() {
  return `00-${crypto.randomBytes(16).toString('hex')}-${crypto.randomBytes(8).toString('hex')}-01`;
}

export function traceIdOf(traceparent) {
  return traceparent.split('-')[1];
}

export function parseTurnEvents(text) {
  return text
    .split(/\r?\n\r?\n/)
    // Blocks of only `:` lines are SSE keep-alive comments, not events.
    .filter((block) => block.split(/\r?\n/).some((line) => line.trim() && !line.startsWith(':')))
    .map((block) => {
      const lines = block.split(/\r?\n/);
      const event = lines.find((line) => line.startsWith('event:'))?.slice(6).trim();
      const data = lines.find((line) => line.startsWith('data:'))?.slice(5).trim();
      return { event, data: data ? JSON.parse(data) : {} };
    });
}

// Core reads guild, channel and speaker from the token, so the body carries only names and lines.
export function toCommunityBody({ channelName = null, guildName = null, recentMessages = [] }) {
  return {
    channel_name: channelName,
    guild_name: guildName,
    recent_messages: recentMessages.map((item) => ({
      speaker_name: item.speaker_name,
      content: item.content,
      is_bot: Boolean(item.is_bot),
      created_at: item.created_at ?? null,
      reply_to_speaker: item.reply_to_speaker ?? null,
    })),
  };
}

// The replied-to message travels beside the user's text, so it never becomes part of what is stored (SEC-DATA-002).
export function toReferenceBody({ author, content = '' }) {
  return {
    author: String(author).slice(0, MAX_REFERENCE_AUTHOR_CHARS),
    content: String(content ?? '').slice(0, MAX_REFERENCE_CONTENT_CHARS),
  };
}

// v1 has no field for it, so the reference stays inline there until v1 is removed.
export function withReferencePrefix(message, reference) {
  if (!reference?.author) return message;
  const quoted = reference.content ? `: "${reference.content}"` : '';
  return `[Đang trả lời ảnh của @${reference.author}${quoted}] ${message}`;
}

const defaultSleep = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

export class CoreRagClient {
  constructor() {
    this.baseUrl = env.coreRag.baseUrl;
    this.chatPath = env.coreRag.chatPath;
    this.chatV2Enabled = env.coreRag.chatV2Enabled;
    this.chatV2Path = env.coreRag.chatV2Path;
    this.clearPathTemplate = env.coreRag.clearPathTemplate;
    this.channelMemoryPath = env.coreRag.channelMemoryPath;
    this.guildMemoryPath = env.coreRag.guildMemoryPath;
    this.communityMemoryPath = env.coreRag.communityMemoryPath;
    this.guildClearPollMs = env.coreRag.guildClearPollMs;
    this.guildClearWaitMs = env.coreRag.guildClearWaitMs;
    this.timeoutMs = env.coreRag.timeoutMs;
    this.retryCount = env.coreRag.retryCount;
  }

  buildUrl(pathname) {
    return new URL(pathname, this.baseUrl).toString();
  }

  createWorkloadToken({ subjectId, tenantId = null, channelId = null, displayName = null, scopes }) {
    const now = Math.floor(Date.now() / 1000);
    const header = encodeJwtPart({ alg: 'HS256', typ: 'JWT' });
    const payload = encodeJwtPart({
      sub: subjectId,
      tenant_id: tenantId,
      channel_id: channelId,
      display_name: displayName,
      scopes,
      source: 'discord',
      token_use: 'workload',
      iss: env.coreRag.workloadJwtIssuer,
      aud: env.coreRag.workloadJwtAudience,
      iat: now,
      exp: now + 120,
    });
    const signature = crypto
      .createHmac('sha256', env.coreRag.workloadJwtSecret)
      .update(`${header}.${payload}`)
      .digest('base64url');
    return `${header}.${payload}.${signature}`;
  }

  async requestJson(url, options, { retries = this.retryCount } = {}) {
    let lastError = null;
    const traceparent = createTraceparent();

    for (let attempt = 0; attempt <= retries; attempt += 1) {
      const controller = new AbortController();
      const timeout = setTimeout(() => controller.abort(), this.timeoutMs);

      try {
        const response = await fetch(url, {
          ...options,
          signal: controller.signal,
          headers: {
            'content-type': 'application/json',
            traceparent,
            ...(options.headers ?? {}),
          },
        });

        const rawText = await response.text();
        let payload = null;
        if (rawText) {
          try {
            payload = JSON.parse(rawText);
          } catch {
            payload = { raw: rawText };
          }
        }

        if (!response.ok) {
          const error = new Error(`Core RAG request failed with status ${response.status}`);
          error.status = response.status;
          error.payload = payload;
          throw error;
        }

        return payload ?? {};
      } catch (error) {
        lastError = error;
        if (error.status && ((error.status >= 400 && error.status < 500) || error.status === 503)) {
          throw error;
        }
        const isLastAttempt = attempt >= retries;
        if (isLastAttempt) {
          break;
        }
        logger.warn({ err: error, attempt: attempt + 1, traceId: traceIdOf(traceparent) }, 'Core RAG request failed, retrying');
        await sleep(400 * (attempt + 1));
      } finally {
        clearTimeout(timeout);
      }
    }

    lastError.traceId = traceIdOf(traceparent);
    throw lastError;
  }

  // Images and reply references travel in the v2 body too, so the flag alone decides (CH-001).
  usesChatV2() {
    return this.chatV2Enabled;
  }

  // The workload subject is the Discord-verified user id, so Core resolves a linked account by it (IAM-009).
  // `community` carries the channel transcript of a community-mode channel; Core takes ids from the token (CONV-005).
  async askV2({ discordUserId, guildId = null, channelId = null, message, username, messageId = null, images = [], isEphemeralReference = false, community = null, reference = null }) {
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      displayName: username,
      scopes: community ? ['chat:write', 'community:write'] : ['chat:write'],
    });
    const payload = await this.requestJson(this.buildUrl(this.chatV2Path), {
      method: 'POST',
      headers: { authorization: `Bearer ${workloadToken}` },
      body: JSON.stringify({
        message,
        turn_id: discordTurnId(messageId),
        // Core rejects more than its image quota, so extra attachments are dropped here.
        ...(images.length > 0 ? { images: images.slice(0, MAX_V2_IMAGES), is_ephemeral_reference: isEphemeralReference } : {}),
        ...(community ? { community: toCommunityBody(community) } : {}),
        ...(reference?.author ? { reference: toReferenceBody(reference) } : {}),
      }),
    });
    const events = parseTurnEvents(payload.raw ?? '');
    const failed = events.find((item) => item.event === 'turn.failed');
    if (failed) {
      return { response: failed.data.message, emotions: null, loopThinkingActivated: false, imagesProcessed: [], attachedImages: [], raw: failed.data };
    }
    const completed = events.find((item) => item.event === 'turn.completed');
    if (!completed) {
      throw new Error('Core v2 stream ended without a final event');
    }
    return {
      response: completed.data.response ?? '',
      emotions: completed.data.emotions ?? null,
      loopThinkingActivated: false,
      imagesProcessed: [],
      attachedImages: [],
      raw: completed.data,
    };
  }

  async ask({ discordUserId, guildId = null, channelId = null, message, username, channelName, guildName, images = [], isEphemeralReference = false, messageId = null, reference = null } = {}) {
    if (this.usesChatV2()) {
      return this.askV2({ discordUserId, guildId, channelId, message, username, messageId, images, isEphemeralReference, reference });
    }
    const url = this.buildUrl(this.chatPath);
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      displayName: username,
      scopes: ['chat:write'],
    });
    const payload = await this.requestJson(url, {
      method: 'POST',
      headers: { authorization: `Bearer ${workloadToken}` },
      body: JSON.stringify({
        message: withReferencePrefix(message, reference),
        images,
        is_ephemeral_reference: isEphemeralReference,
      }),
    });

    return {
      response: payload.response ?? '',
      emotions: payload.emotions ?? null,
      loopThinkingActivated: payload.loop_thinking_activated ?? false,
      imagesProcessed: payload.images_processed ?? [],
      attachedImages: payload.attached_images ?? [],
      raw: payload,
    };
  }

  async askCommunity({
    discordUserId = null,
    messageId = null,
    channelId,
    guildId,
    channelName,
    guildName,
    coreUserId,
    username,
    message,
    recentMessages = [],
    images = [],
    isEphemeralReference = false,
    reference = null,
  } = {}) {
    if (discordUserId && this.usesChatV2()) {
      return this.askV2({
        discordUserId,
        guildId,
        channelId,
        message,
        username,
        messageId,
        images,
        isEphemeralReference,
        reference,
        community: { channelName, guildName, recentMessages },
      });
    }
    const url = this.buildUrl('/api/v1/community/chat');
    const workloadToken = this.createWorkloadToken({
      subjectId: coreUserId,
      tenantId: guildId,
      channelId,
      displayName: username,
      scopes: ['community:write'],
    });
    const payload = await this.requestJson(url, {
      method: 'POST',
      headers: { authorization: `Bearer ${workloadToken}` },
      body: JSON.stringify({
        message: withReferencePrefix(message, reference),
        recent_messages: recentMessages,
        images,
        is_ephemeral_reference: isEphemeralReference,
      }),
    });

    return {
      response: payload.response ?? '',
      emotions: payload.emotions ?? null,
      sentiment: payload.sentiment ?? null,
      imagesProcessed: payload.images_processed ?? [],
      attachedImages: payload.attached_images ?? [],
      raw: payload,
    };
  }

  // The workload subject must be the Discord user id: Core links it to an account only through OAuth (IAM-009).
  async getDiscordLinkStatus({ discordUserId, guildId = null, channelId = null }) {
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      scopes: ['chat:write'],
    });
    const payload = await this.requestJson(this.buildUrl('/api/v2/me/discord-link'), {
      method: 'GET',
      headers: { authorization: `Bearer ${workloadToken}` },
    });
    if (typeof payload.linked !== 'boolean') {
      throw new Error('Core returned an unexpected link status');
    }
    return { linked: payload.linked, modeCeiling: payload.mode_ceiling === 'agentic' ? 'agentic' : 'advanced' };
  }

  // Core checks the permission itself, so the bot only reports what Core allows (MODE-009).
  async setChannelMode({ discordUserId, guildId = null, channelId = null, mode }) {
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      scopes: ['chat:write'],
    });
    const payload = await this.requestJson(this.buildUrl('/api/v2/me/channel-mode'), {
      method: 'PUT',
      headers: { authorization: `Bearer ${workloadToken}` },
      body: JSON.stringify({ mode }),
    });
    return { mode: payload.mode };
  }

  // Only /mode ceiling requests this scope, and only after a Discord ManageGuild check (MODE-009).
  async setChannelCeiling({ discordUserId, guildId, channelId, ceiling }) {
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      scopes: ['channel:mode:admin'],
    });
    const payload = await this.requestJson(this.buildUrl('/api/v2/channels/mode-ceiling'), {
      method: 'PUT',
      headers: { authorization: `Bearer ${workloadToken}` },
      body: JSON.stringify({ ceiling }),
    });
    return { ceiling: payload.ceiling };
  }

  // Core keys the consent by memory_subject, derived from this token's guild: it applies to that guild only (MEM-008).
  async getMemoryConsent({ discordUserId, guildId = null, channelId = null }) {
    return this.requestMemoryConsent({ discordUserId, guildId, channelId, method: 'GET' });
  }

  async setMemoryConsent({ discordUserId, guildId = null, channelId = null, enabled, retentionDays }) {
    const flag = this.chatV2Enabled ? 'memory_enabled' : 'enabled';
    const body = enabled ? { [flag]: true, retention_days: retentionDays } : { [flag]: false };
    return this.requestMemoryConsent({ discordUserId, guildId, channelId, method: 'PUT', body });
  }

  async requestMemoryConsent({ discordUserId, guildId, channelId, method, body }) {
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      scopes: ['chat:write'],
    });
    const path = this.chatV2Enabled ? '/api/v2/me/preferences' : '/api/v1/chat/me/memory-consent';
    const payload = await this.requestJson(this.buildUrl(path), {
      method,
      headers: { authorization: `Bearer ${workloadToken}` },
      ...(body ? { body: JSON.stringify(body) } : {}),
    });
    const enabled = this.chatV2Enabled ? payload.memory_enabled : payload.enabled;
    return { enabled: enabled === true, retentionDays: payload.retention_days ?? null };
  }

  async clearMemory(discordUserId, { guildId = null, channelId = null, scopes = ['chat:clear'] } = {}) {
    const path = this.clearPathTemplate.replace('{user_id}', encodeURIComponent(discordUserId));
    const url = this.buildUrl(path);
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      scopes,
    });
    const payload = await this.requestJson(url, {
      method: 'DELETE',
      headers: { authorization: `Bearer ${workloadToken}` },
    });

    return payload;
  }

  // With chat v2 a self `/clear` erases this guild's (or DM's) memory for the user; v1 wipes all of it.
  async clearSelfMemory(discordUserId, { guildId = null, channelId = null } = {}) {
    if (!this.chatV2Enabled) {
      return this.clearMemory(discordUserId, { guildId, channelId });
    }
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      scopes: ['chat:write'],
    });
    return this.requestJson(this.buildUrl(this.channelMemoryPath), {
      method: 'DELETE',
      headers: { authorization: `Bearer ${workloadToken}` },
    });
  }

  // Guild-wide erasure for the admin modes. The bot has already checked Discord permissions; Core takes the guild
  // from the token and erases only that guild (IAM-009). Scopes mirror v1: community:clear:any / chat:clear:any.
  usesGuildErasureV2() {
    return this.chatV2Enabled;
  }

  guildAdminHeaders(guildId, mode) {
    const scopes = {
      community: ['community:clear:any'],
      private: ['chat:clear:any'],
      all: ['community:clear:any', 'chat:clear:any'],
    }[mode];
    if (!scopes) throw new Error(`Unsupported guild clear mode: ${mode}`);
    const workloadToken = this.createWorkloadToken({
      subjectId: 'discord-guild-admin',
      tenantId: guildId,
      scopes,
    });
    return { authorization: `Bearer ${workloadToken}` };
  }

  // Core queues the erasure as a durable job (or returns the one already running) and answers 202 at once.
  async startGuildClear({ guildId, mode }) {
    return this.requestJson(`${this.buildUrl(this.guildMemoryPath)}?mode=${mode}`, {
      method: 'DELETE',
      headers: this.guildAdminHeaders(guildId, mode),
    });
  }

  async getGuildClearJob({ guildId, mode, jobId }) {
    return this.requestJson(`${this.buildUrl(this.guildMemoryPath)}/jobs/${encodeURIComponent(jobId)}`, {
      method: 'GET',
      headers: this.guildAdminHeaders(guildId, mode),
    });
  }

  // Resolves to the shape callers already read: ok when done, pending_retry when the job gave up, and
  // in_progress when it outlived the wait (re-running /clear joins it, so nothing is lost).
  async clearGuildMemory({ guildId, mode, onStarted = null, sleep = defaultSleep }) {
    const job = await this.startGuildClear({ guildId, mode });
    if (!job?.job_id) return { status: 'pending_retry' };
    if (onStarted) await onStarted(job);

    const deadline = Date.now() + this.guildClearWaitMs;
    while (Date.now() < deadline) {
      await sleep(this.guildClearPollMs);
      let progress;
      try {
        progress = await this.getGuildClearJob({ guildId, mode, jobId: job.job_id });
      } catch (error) {
        // A refusal or an unknown job will not heal by waiting; a Core hiccup might.
        if (error.status && error.status < 500) throw error;
        continue;
      }
      if (progress.status === 'completed') return { status: 'ok', jobId: job.job_id };
      if (progress.status === 'failed') return { status: 'pending_retry', jobId: job.job_id };
    }
    return { status: 'in_progress', jobId: job.job_id };
  }

  async clearOwnCommunityMemory({ discordUserId, guildId, channelId }) {
    const workloadToken = this.createWorkloadToken({
      subjectId: discordUserId,
      tenantId: guildId,
      channelId,
      scopes: ['community:clear:self'],
    });
    return this.requestJson(this.buildUrl(this.communityMemoryPath), {
      method: 'DELETE',
      headers: { authorization: `Bearer ${workloadToken}` },
    });
  }

  async clearCommunityMemory({ guildId, scope = 'all', channelId, coreUserId, discordUserId, onStarted = null } = {}) {
    if (this.chatV2Enabled) {
      return scope === 'all'
        ? this.clearGuildMemory({ guildId, mode: 'community', onStarted })
        : this.clearOwnCommunityMemory({ discordUserId, guildId, channelId });
    }
    let queryParams = `scope=${encodeURIComponent(scope)}`;
    if (channelId) queryParams += `&channel_id=${encodeURIComponent(channelId)}`;
    if (coreUserId) queryParams += `&user_id=${encodeURIComponent(coreUserId)}`;
    const url = this.buildUrl(`/api/v1/community/clear/${encodeURIComponent(guildId)}?${queryParams}`);
    const workloadToken = this.createWorkloadToken({
      subjectId: coreUserId ?? 'discord-guild-admin',
      tenantId: guildId,
      channelId: channelId ?? null,
      scopes: [scope === 'all' ? 'community:clear:any' : 'community:clear:self'],
    });
    const payload = await this.requestJson(url, {
      method: 'DELETE',
      headers: { authorization: `Bearer ${workloadToken}` },
    });

    return payload;
  }
}
