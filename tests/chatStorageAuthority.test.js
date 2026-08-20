import test from 'node:test';
import assert from 'node:assert/strict';
import {
  clearTurnRecovery,
  loadLegacyRecords,
  loadTurnRecovery,
  saveTurnRecovery,
} from '../src/chat/chatStorage.js';
import { createRegenerateRequest, createTurnRecovery } from '../src/chat/messageAuthority.js';

const OLD_MESSAGES_KEY = 'mori-silas-chat-messages-v1';
const OLD_GENERATION_KEY = 'mori-silas-chat-generation-v1';
const TURN_RECOVERY_KEY = 'mori-silas-chat-turn-recovery-v1';
const CLIENT_TURN_ID = '423e4567-e89b-42d3-a456-426614174000';
const MESSAGE_ID = '223e4567-e89b-42d3-a456-426614174000';

function installStorage(entries = {}) {
  const values = new Map(Object.entries(entries));
  const writes = [];
  global.window = {
    localStorage: {
      getItem: (key) => values.get(key) ?? null,
      setItem: (key, value) => {
        values.set(key, value);
        writes.push([key, value]);
      },
    },
  };
  return { values, writes };
}

test('turn recovery writes only the new dedicated key and leaves old records byte-identical', () => {
  const oldMessages = JSON.stringify([{ id: 'old', content: '旧记录' }]);
  const oldGeneration = JSON.stringify({ version: 1, type: 'submit', pendingIds: ['old'], replyIds: [] });
  const storage = installStorage({ [OLD_MESSAGES_KEY]: oldMessages, [OLD_GENERATION_KEY]: oldGeneration });
  const recovery = createTurnRecovery(createRegenerateRequest({ id: MESSAGE_ID, version: 1 }, CLIENT_TURN_ID));
  saveTurnRecovery(recovery);
  assert.deepEqual(loadTurnRecovery(), recovery);
  assert.equal(storage.values.get(OLD_MESSAGES_KEY), oldMessages);
  assert.equal(storage.values.get(OLD_GENERATION_KEY), oldGeneration);
  assert.deepEqual(storage.writes.map(([key]) => key), [TURN_RECOVERY_KEY]);
});

test('clearing turn recovery does not delete or rewrite the legacy keys', () => {
  const storage = installStorage({ [OLD_MESSAGES_KEY]: '[{"id":"old"}]', [OLD_GENERATION_KEY]: '{"version":1}' });
  clearTurnRecovery();
  assert.deepEqual(storage.writes.map(([key]) => key), [TURN_RECOVERY_KEY]);
  assert.equal(storage.values.get(OLD_MESSAGES_KEY), '[{"id":"old"}]');
  assert.equal(storage.values.get(OLD_GENERATION_KEY), '{"version":1}');
});

test('legacy records are read-only and interrupted local generation is recovered only in memory', () => {
  const messages = [{ id: 'old', content: '旧记录', pendingModelSubmission: false }];
  const generation = { version: 1, type: 'submit', pendingIds: ['old'], replyIds: [] };
  const storage = installStorage({
    [OLD_MESSAGES_KEY]: JSON.stringify(messages),
    [OLD_GENERATION_KEY]: JSON.stringify(generation),
  });
  const result = loadLegacyRecords();
  assert.equal(result.status, 'ready');
  assert.equal(result.messages[0].pendingModelSubmission, true);
  assert.deepEqual(storage.writes, []);
});

test('corrupt old records report unreadable without touching server-turn recovery', () => {
  const recovery = createTurnRecovery(createRegenerateRequest({ id: MESSAGE_ID, version: 1 }, CLIENT_TURN_ID));
  const storage = installStorage({
    [OLD_MESSAGES_KEY]: '{not-json',
    [TURN_RECOVERY_KEY]: JSON.stringify(recovery),
  });
  assert.deepEqual(loadLegacyRecords(), { status: 'unreadable', messages: [] });
  assert.deepEqual(loadTurnRecovery(), recovery);
  assert.deepEqual(storage.writes, []);
});

test('turn recovery preserves a failed recovery query while remaining pending', () => {
  installStorage();
  const recovery = {
    ...createTurnRecovery(createRegenerateRequest({ id: MESSAGE_ID, version: 1 }, CLIENT_TURN_ID)),
    recoveryQueryFailed: true,
  };

  saveTurnRecovery(recovery);
  const loaded = loadTurnRecovery();

  assert.equal(loaded.status, 'pending');
  assert.equal(loaded.recoveryQueryFailed, true);
});
