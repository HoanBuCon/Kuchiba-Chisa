import assert from 'node:assert/strict';
import { afterEach, beforeEach, test } from 'node:test';

import { forgotPassword, login, register, resendVerification } from '../src/auth.js';
import { needsGuestHumanCheck, streamTurn } from '../src/chatV2.js';
import {
  CHAT_HUMAN_CHECK_MESSAGE,
  HUMAN_CHECK_MESSAGE,
  loadTurnstile,
  obtainTurnstileToken,
  turnstileHeaders,
} from '../src/turnstile.js';

const realFetch = globalThis.fetch;
let calls;

beforeEach(() => {
  calls = [];
  globalThis.fetch = async (url, options) => {
    calls.push({ url, headers: options.headers });
    return new Response(
      JSON.stringify({ access_token: 'a', subject_id: 's', expires_in: 60, account: {} }),
      { status: 200 },
    );
  };
});

afterEach(() => {
  globalThis.fetch = realFetch;
});

const TOKEN = 'widget-token';
const sendAll = (humanToken) => [
  () => login('a@b.c', 'pw', humanToken),
  () => register('a@b.c', 'pw', humanToken),
  () => forgotPassword('a@b.c', humanToken),
  () => resendVerification('a@b.c', humanToken),
];

test('the token header is attached to every guarded auth request', async () => {
  for (const send of sendAll(TOKEN)) await send();

  assert.equal(calls.length, 4);
  for (const call of calls) assert.equal(call.headers['X-Turnstile-Token'], TOKEN);
});

test('no header is sent when there is no token', async () => {
  for (const send of sendAll(undefined)) await send();

  for (const call of calls) assert.equal('X-Turnstile-Token' in call.headers, false);
  assert.deepEqual(turnstileHeaders(''), {});
});

test('a failed human check surfaces as such, not as an unverified e-mail', async () => {
  globalThis.fetch = async () =>
    new Response(JSON.stringify({ detail: 'x' }), {
      status: 403,
      headers: { 'x-error-code': 'human_check_failed' },
    });

  await assert.rejects(login('a@b.c', 'pw'), (error) => error.humanCheck === true);
});

test('a guest needs a token only for the first message and only with a site key', () => {
  const guest = { kind: 'anonymous' };

  assert.equal(needsGuestHumanCheck(guest, null, 'site'), true);
  assert.equal(needsGuestHumanCheck(guest, 'th-1', 'site'), false);
  assert.equal(needsGuestHumanCheck(guest, null, null), false);
  assert.equal(needsGuestHumanCheck({ kind: 'account' }, null, 'site'), false);
});

test('the chat request carries the token header only when given', async () => {
  const headersSeen = [];
  const fetchImpl = async (url, options) => {
    headersSeen.push(options.headers);
    return new Response('no', { status: 500 });
  };

  await assert.rejects(streamTurn({ base: '', accessToken: 't', body: {}, humanToken: TOKEN, fetchImpl }));
  await assert.rejects(streamTurn({ base: '', accessToken: 't', body: {}, fetchImpl }));

  assert.equal(headersSeen[0]['X-Turnstile-Token'], TOKEN);
  assert.equal('X-Turnstile-Token' in headersSeen[1], false);
});

test('a chat human-check rejection is flagged for the UI', async () => {
  const fetchImpl = async () =>
    new Response('{}', { status: 403, headers: { 'x-error-code': 'human_check_failed' } });

  await assert.rejects(
    streamTurn({ base: '', accessToken: 't', body: {}, fetchImpl }),
    (error) => error.humanCheck === true,
  );
});

test('the Turnstile script is injected once and only on demand', async () => {
  const scripts = [];
  const win = {};
  const doc = {
    createElement: () => ({}),
    head: { appendChild: (script) => scripts.push(script) },
  };

  assert.equal(scripts.length, 0);
  const first = loadTurnstile(doc, win);
  const second = loadTurnstile(doc, win);
  assert.equal(scripts.length, 1);
  assert.match(scripts[0].src, /^https:\/\/challenges\.cloudflare\.com\/turnstile\/v0\/api\.js\?render=explicit$/);

  win.turnstile = { render() {} };
  scripts[0].onload();
  assert.equal(await first, win.turnstile);
  assert.equal(await second, win.turnstile);
});

const humanCheck403 = () =>
  new Response('{}', { status: 403, headers: { 'x-error-code': 'human_check_failed' } });

test('a human-check rejection fetches a fresh token and retries exactly once', async () => {
  const tokens = [];
  const fetchImpl = async (url, options) => {
    tokens.push(options.headers['X-Turnstile-Token']);
    return humanCheck403();
  };
  let refreshed = 0;
  const refreshHumanToken = async () => {
    refreshed += 1;
    return 'fresh';
  };

  await assert.rejects(
    streamTurn({ base: '', accessToken: 't', body: {}, refreshHumanToken, fetchImpl }),
    (error) => error.humanCheck === true,
  );

  assert.equal(refreshed, 1);
  assert.deepEqual(tokens, [undefined, 'fresh']);
});

test('the retry succeeds when the fresh token is accepted', async () => {
  let attempt = 0;
  const fetchImpl = async () => {
    attempt += 1;
    if (attempt === 1) return humanCheck403();
    const sse = 'event: turn.completed\ndata: {"response":"Dạ."}\n\n';
    return new Response(sse, { status: 200 });
  };

  const result = await streamTurn({
    base: '', accessToken: 't', body: {}, refreshHumanToken: async () => 'fresh', fetchImpl,
  });

  assert.equal(result.response, 'Dạ.');
});

function fakeDoc() {
  const host = { setAttribute() {}, style: {}, remove() {} };
  return { createElement: () => host, body: { appendChild() {} }, head: { appendChild() {} } };
}

function stubWidget(fire) {
  globalThis.window = {
    turnstile: {
      render: (host, options) => {
        queueMicrotask(() => fire(options));
        return 'w1';
      },
      remove() {},
    },
  };
}

for (const callback of ['error-callback', 'expired-callback', 'timeout-callback']) {
  test(`obtainTurnstileToken rejects as a human-check failure on ${callback}`, async () => {
    stubWidget((options) => options[callback]());
    try {
      await assert.rejects(obtainTurnstileToken('site', fakeDoc()), (error) => error.humanCheck === true);
    } finally {
      delete globalThis.window;
    }
  });
}

test('obtainTurnstileToken resolves with the widget token', async () => {
  stubWidget((options) => options.callback('tok'));
  try {
    assert.equal(await obtainTurnstileToken('site', fakeDoc()), 'tok');
  } finally {
    delete globalThis.window;
  }
});

test('form and chat use different human-check wording', () => {
  assert.equal(HUMAN_CHECK_MESSAGE, 'Không xác minh được bạn là người thật. Hãy thử lại.');
  assert.notEqual(CHAT_HUMAN_CHECK_MESSAGE, HUMAN_CHECK_MESSAGE);
});
