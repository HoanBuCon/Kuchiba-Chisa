import dotenv from 'dotenv';

import { resolveSslMode } from '../database/ssl.js';

dotenv.config();
try {
  dotenv.config({ path: new URL('../../.env', import.meta.url) });
} catch (_) {}

const required = (name) => {
  const value = process.env[name];
  if (!value) {
    throw new Error(`Missing required environment variable: ${name}`);
  }
  return value;
};

const parseBoolean = (value, fallback = false) => {
  if (value === undefined) {
    return fallback;
  }
  return ['1', 'true', 'yes', 'on'].includes(String(value).toLowerCase());
};

// Rollback flag: unset or empty keeps the feature on, only an explicit false-like value turns it off.
const parseFlagDefaultOn = (value) =>
  !['0', 'false', 'no', 'off'].includes(String(value ?? '').trim().toLowerCase());

const parseInteger = (value, fallback) => {
  const parsed = Number.parseInt(String(value ?? fallback), 10);
  return Number.isNaN(parsed) ? fallback : parsed;
};

const parseCsv = (value) => {
  if (!value) {
    return [];
  }
  return value
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean);
};

const trimTrailingSlash = (value) => value.replace(/\/+$/, '');

// The link page is shown to users, so only a plain http(s) URL without embedded credentials is accepted.
const parseHttpUrl = (value) => {
  try {
    const url = new URL(String(value ?? '').trim());
    const isHttp = url.protocol === 'https:' || url.protocol === 'http:';
    return isHttp && !url.username && !url.password ? url.toString() : '';
  } catch {
    return '';
  }
};

export const env = {
  nodeEnv: process.env.NODE_ENV ?? 'development',
  discord: {
    token: required('DISCORD_TOKEN'),
    clientId: required('DISCORD_CLIENT_ID'),
    guildId: process.env.DISCORD_GUILD_ID ?? '',
    allowedChannelIds: parseCsv(process.env.DISCORD_ALLOWED_CHANNEL_IDS),
    enablePrefix: parseBoolean(process.env.DISCORD_ENABLE_PREFIX, true),
  },
  database: {
    url: required('DATABASE_URL'),
    sslMode: resolveSslMode(process.env.DATABASE_SSL_MODE, process.env.DATABASE_SSL),
    sslCaFile: process.env.DATABASE_SSL_CA_FILE ?? '',
  },
  coreRag: {
    baseUrl: trimTrailingSlash(process.env.CORE_RAG_BASE_URL ?? 'http://localhost:8000'),
    chatPath: process.env.CORE_RAG_CHAT_PATH ?? '/api/v1/chat',
    chatV2Enabled: parseFlagDefaultOn(process.env.CORE_RAG_CHAT_V2),
    chatV2Path: process.env.CORE_RAG_CHAT_V2_PATH ?? '/api/v2/chat/turns',
    clearPathTemplate: process.env.CORE_RAG_CLEAR_PATH_TEMPLATE ?? '/api/v1/chat/clear/{user_id}',
    channelMemoryPath: process.env.CORE_RAG_CHANNEL_MEMORY_PATH ?? '/api/v2/me/channel-memory',
    guildMemoryPath: process.env.CORE_RAG_GUILD_MEMORY_PATH ?? '/api/v2/guilds/me/memory',
    communityMemoryPath: process.env.CORE_RAG_COMMUNITY_MEMORY_PATH ?? '/api/v2/guilds/me/community-memory',
    // Guild erasure is a durable Core job; the bot polls it inside the 15-minute interaction token.
    guildClearPollMs: parseInteger(process.env.CORE_RAG_GUILD_CLEAR_POLL_MS, 3_000),
    guildClearWaitMs: parseInteger(process.env.CORE_RAG_GUILD_CLEAR_WAIT_MS, 720_000),
    timeoutMs: parseInteger(process.env.CORE_RAG_TIMEOUT_MS, 60_000),
    retryCount: parseInteger(process.env.CORE_RAG_RETRY_COUNT, 0),
    workloadJwtSecret: required('CORE_RAG_WORKLOAD_JWT_SECRET'),
    workloadJwtIssuer: process.env.CORE_RAG_WORKLOAD_JWT_ISSUER ?? 'kuchiba-chisa-discord',
    workloadJwtAudience: process.env.CORE_RAG_WORKLOAD_JWT_AUDIENCE ?? 'kuchiba-chisa-api',
  },
  web: {
    linkUrl: parseHttpUrl(process.env.CHISA_WEB_LINK_URL),
  },
  rateLimit: {
    windowMs: parseInteger(process.env.DISCORD_RATE_LIMIT_WINDOW_MS, 15_000),
    maxRequests: parseInteger(process.env.DISCORD_RATE_LIMIT_MAX_REQUESTS, 5),
  },
  reply: {
    maxChars: parseInteger(process.env.DISCORD_REPLY_MAX_CHARS, 1900),
  },
  isProd: process.env.NODE_ENV === 'production',
};

export { parseBoolean, parseFlagDefaultOn, parseInteger, parseCsv, parseHttpUrl, required, trimTrailingSlash };
