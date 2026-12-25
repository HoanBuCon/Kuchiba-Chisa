import assert from 'node:assert/strict';
import test from 'node:test';

import { InteractionRepository } from '../src/repositories/interactionRepository.js';

function recordingPool() {
  const calls = [];
  return {
    calls,
    pool: {
      async query(statement, parameters) {
        calls.push({ statement, parameters });
        return { rows: [{ id: 7 }] };
      },
    },
  };
}

const SENTINEL_TEXT = 'private question text';

test('creating an interaction stores the message length, never the text', async () => {
  const { calls, pool } = recordingPool();
  const repository = new InteractionRepository(pool);

  await repository.createInteraction({
    discordUserId: 'u1',
    coreUserId: 'c1',
    commandName: 'ask',
    messageLength: SENTINEL_TEXT.length,
    metadata: { source: 'discord' },
  });

  const { statement, parameters } = calls[0];
  assert.doesNotMatch(statement, /user_message/);
  assert.ok(!JSON.stringify(parameters).includes(SENTINEL_TEXT));
  const metadata = JSON.parse(parameters.at(-1));
  assert.equal(metadata.message_length, SENTINEL_TEXT.length);
  assert.equal(metadata.source, 'discord');
});

test('marking success stores the response length, never the response', async () => {
  const { calls, pool } = recordingPool();
  const repository = new InteractionRepository(pool);

  await repository.markSuccess(7, { responseLength: 42, metadata: { source: 'core-rag' } });

  const { statement, parameters } = calls[0];
  assert.doesNotMatch(statement, /assistant_message/);
  assert.equal(parameters[0], 7);
  assert.deepEqual(JSON.parse(parameters[1]), { source: 'core-rag', response_length: 42 });
});
