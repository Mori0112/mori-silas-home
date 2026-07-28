import test from 'node:test';
import assert from 'node:assert/strict';
import {
  addGenerationReplyIds,
  createRegenerateGenerationTransaction,
  createSubmitGenerationTransaction,
  recoverInterruptedGeneration,
} from '../src/chat/generationRecovery.js';

test('submit recovery restores pending messages and removes partial replies', () => {
  const transaction = addGenerationReplyIds(
    createSubmitGenerationTransaction(['mori-1'], 100),
    ['silas-partial'],
  );
  const messages = [
    { id: 'mori-1', role: 'mori', pendingModelSubmission: false },
    { id: 'silas-partial', role: 'silas', pendingModelSubmission: false },
    { id: 'mori-later', role: 'mori', pendingModelSubmission: true },
  ];

  assert.deepEqual(recoverInterruptedGeneration(messages, transaction), [
    { id: 'mori-1', role: 'mori', pendingModelSubmission: true },
    { id: 'mori-later', role: 'mori', pendingModelSubmission: true },
  ]);
});

test('regenerate recovery restores the snapshot and keeps messages added during the request', () => {
  const snapshot = [
    { id: 'mori-1', role: 'mori', content: 'hello' },
    { id: 'silas-old', role: 'silas', content: 'old reply' },
  ];
  const transaction = addGenerationReplyIds(
    createRegenerateGenerationTransaction(snapshot, ['mori-1'], 100),
    ['silas-partial'],
  );
  const messages = [
    snapshot[0],
    { id: 'silas-partial', role: 'silas', content: 'partial reply' },
    { id: 'mori-later', role: 'mori', content: 'sent while waiting' },
  ];

  assert.deepEqual(recoverInterruptedGeneration(messages, transaction), [
    ...snapshot,
    { id: 'mori-later', role: 'mori', content: 'sent while waiting' },
  ]);
});

test('unknown or stale transaction data does not change stored messages', () => {
  const messages = [{ id: 'mori-1', pendingModelSubmission: false }];

  assert.strictEqual(recoverInterruptedGeneration(messages, null), messages);
  assert.strictEqual(
    recoverInterruptedGeneration(messages, { version: 99, type: 'submit', pendingIds: ['mori-1'] }),
    messages,
  );
});
