import assert from 'node:assert/strict';
import test from 'node:test';

import { GuildSettingsRepository } from '../src/repositories/guildSettingsRepository.js';

test('disabling all channels returns the removed channel ids for cache eviction', async () => {
  const calls = [];
  const pool = {
    query: async (sql, params) => {
      calls.push({ sql, params });
      return { rows: [{ chisa_channel_id: 'chan-a' }, { chisa_channel_id: 'chan-b' }] };
    },
  };

  const removed = await new GuildSettingsRepository(pool).disableAllChisaChannels('guild-1');

  assert.deepEqual(removed, ['chan-a', 'chan-b']);
  assert.deepEqual(calls[0].params, ['guild-1']);
  assert.match(calls[0].sql, /RETURNING chisa_channel_id/);
});

test('every repository method the setup command calls exists', async () => {
  const { readFileSync } = await import('node:fs');
  const source = readFileSync(new URL('../src/commands/setup.js', import.meta.url), 'utf8');
  const called = [...source.matchAll(/repositories\.guildSettings\.(\w+)\(/g)].map((m) => m[1]);
  const repository = new GuildSettingsRepository({ query: async () => ({ rows: [] }) });

  for (const method of new Set(called)) {
    assert.equal(typeof repository[method], 'function', `missing GuildSettingsRepository.${method}`);
  }
});
