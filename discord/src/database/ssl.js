// The database hop is either plaintext on the private Docker network or fully verified TLS.
// "Encrypted but unauthenticated" (rejectUnauthorized: false) is never an option (SEC-2).
import { readFileSync } from 'node:fs';

export const SSL_MODES = Object.freeze({ disable: 'disable', verifyFull: 'verify-full' });

const TRUTHY = new Set(['1', 'true', 'yes', 'on']);

export function resolveSslMode(rawMode, legacyFlag) {
  // A leftover DATABASE_SSL=false is harmless; true used to mean unverified TLS and must not pass silently.
  if (TRUTHY.has(String(legacyFlag ?? '').trim().toLowerCase())) {
    throw new Error('DATABASE_SSL is removed: set DATABASE_SSL_MODE=disable or DATABASE_SSL_MODE=verify-full with DATABASE_SSL_CA_FILE');
  }
  const mode = String(rawMode ?? SSL_MODES.disable).trim().toLowerCase();
  if (!Object.values(SSL_MODES).includes(mode)) {
    throw new Error(`Unsupported DATABASE_SSL_MODE "${mode}": use ${Object.values(SSL_MODES).join(' or ')}`);
  }
  return mode;
}

export function buildPoolSsl({ mode, caFile }, readFile = readFileSync) {
  if (mode === SSL_MODES.disable) {
    return undefined;
  }
  if (!caFile) {
    throw new Error('DATABASE_SSL_MODE=verify-full requires DATABASE_SSL_CA_FILE');
  }
  return { rejectUnauthorized: true, ca: readFile(caFile, 'utf8') };
}
