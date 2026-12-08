import assert from 'node:assert/strict';
import { beforeEach, test } from 'node:test';

import {
  accountDisplayName,
  canResendVerification,
  canUnlinkProvider,
  forgetGuestToken,
  guestTransferMessage,
  loginMethodCount,
  loginMethods,
  markGuestOffer,
  needsEmailVerification,
  readGuestToken,
  takeGuestOffer,
  transferGuestThreads,
} from '../src/auth.js';

const ANON_KEY = 'chisa_web_session_v1';

beforeEach(() => {
  const store = new Map();
  globalThis.sessionStorage = {
    getItem: (key) => (store.has(key) ? store.get(key) : null),
    setItem: (key, value) => store.set(key, String(value)),
    removeItem: (key) => store.delete(key),
  };
});

const account = (overrides = {}) => ({
  email: 'senpai@example.com',
  email_verified: true,
  has_password: true,
  providers: [],
  ...overrides,
});

test('an account without e-mail is named after its provider, not always Google', () => {
  assert.equal(accountDisplayName(account()), 'senpai@example.com');
  assert.equal(accountDisplayName(account({ email: null, providers: ['discord'] })), 'Tài khoản Discord');
  assert.equal(accountDisplayName(account({ email: null, providers: ['google'] })), 'Tài khoản Google');
  assert.equal(accountDisplayName(account({ email: null, providers: [] })), 'Tài khoản Chisa');
});

test('the last login method cannot be unlinked, matching the server rule', () => {
  assert.equal(loginMethodCount(account({ providers: ['google'] })), 2);
  assert.equal(canUnlinkProvider(account({ providers: ['google'] })), true);
  assert.equal(canUnlinkProvider(account({ has_password: false, providers: ['discord'] })), false);
  assert.equal(canUnlinkProvider(account({ has_password: false, providers: ['google', 'discord'] })), true);
});

test('an unverified password does not count as a login method', () => {
  const unverified = account({ email_verified: false, providers: ['discord'] });
  assert.equal(loginMethodCount(unverified), 1);
  assert.equal(canUnlinkProvider(unverified), false);
});

test('the methods list shows linked state and what can be linked or unlinked', () => {
  const caps = { google: true, discord: false };
  const { providers, password } = loginMethods(account({ providers: ['discord'] }), caps);
  const byId = Object.fromEntries(providers.map((p) => [p.id, p]));
  assert.deepEqual(byId.google, { id: 'google', label: 'Google', linked: false, canLink: true, canUnlink: false });
  assert.equal(byId.discord.linked, true);
  assert.equal(byId.discord.canUnlink, true);
  assert.equal(byId.discord.canLink, false);
  assert.equal(password.linked, true);
});

test('linking is unavailable for a provider the server has not enabled', () => {
  const { providers } = loginMethods(account(), { google: false, discord: false });
  assert.ok(providers.every((p) => !p.canLink));
});

test('the unverified e-mail notice and resend follow the server capabilities', () => {
  const caps = { password_registration: true };
  assert.equal(needsEmailVerification(account()), false);
  assert.equal(needsEmailVerification(null), false);
  const pending = account({ email_verified: false });
  assert.equal(needsEmailVerification(pending), true);
  assert.equal(canResendVerification(pending, caps), true);
  assert.equal(canResendVerification(pending, { password_registration: false }), false);
  assert.equal(canResendVerification(account({ email_verified: false, has_password: false }), caps), false);
  assert.equal(canResendVerification(account({ email_verified: false, email: null }), caps), false);
});

test('the guest offer is a one-shot flag that needs the guest token to still exist', () => {
  sessionStorage.setItem(ANON_KEY, 'guest-token');
  markGuestOffer();
  assert.equal(takeGuestOffer(), true);
  assert.equal(takeGuestOffer(), false);
});

test('no offer without a mark or without the guest token', () => {
  sessionStorage.setItem(ANON_KEY, 'guest-token');
  assert.equal(takeGuestOffer(), false);
  forgetGuestToken();
  markGuestOffer();
  assert.equal(readGuestToken(), null);
  assert.equal(takeGuestOffer(), false);
});

test('transfer sends both credentials and resolves with the moved count', async () => {
  let seen;
  const moved = await transferGuestThreads('acct', 'guest', async (url, init) => {
    seen = { url, init };
    return new Response(JSON.stringify({ moved: 2 }), { status: 200 });
  });
  assert.equal(moved, 2);
  assert.match(seen.url, /\/auth\/guest-transfer$/);
  assert.equal(seen.init.method, 'POST');
  assert.equal(seen.init.headers.authorization, 'Bearer acct');
  assert.equal(seen.init.headers['X-Chisa-Client'], 'web');
  assert.deepEqual(JSON.parse(seen.init.body), { guest_token: 'guest' });
});

test('a rejected guest proof reads as an expired guest session', async () => {
  const fetchImpl = async () => new Response('{}', { status: 400 });
  await assert.rejects(
    () => transferGuestThreads('acct', 'guest', fetchImpl),
    (error) => {
      assert.equal(error.status, 400);
      assert.match(error.message, /vãng lai đã hết hạn/);
      return true;
    },
  );
});

test('the hand-over message tells whether anything moved', () => {
  assert.match(guestTransferMessage(1), /Đã chuyển/);
  assert.match(guestTransferMessage(0), /Không còn/);
});
