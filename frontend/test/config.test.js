import assert from 'node:assert/strict';
import { test } from 'node:test';

import { API_V1_BASE, API_V2_BASE, resolveApiBases } from '../src/config.js';

test('unset variables keep both APIs on the same origin', () => {
  assert.deepEqual([API_V1_BASE, API_V2_BASE], ['/api/v1', '/api/v2']);
});

test('VITE_API_V2_BASE_URL is the only name that moves the v2 API', () => {
  const env = { VITE_API_V2_BASE_URL: 'https://api.example.test/api/v2' };
  assert.equal(resolveApiBases(env).v2, 'https://api.example.test/api/v2');
  assert.equal(resolveApiBases({ VITE_API_BASE_URL_V2: '/ignored' }).v2, '/api/v2');
});
