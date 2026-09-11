import test from 'node:test';
import assert from 'node:assert/strict';
import { createRegenerateRequest, createSubmitRequest } from '../src/chat/messageAuthority.js';
import { beginTurnSubmission, isBlockingTurn, retryTurnRequest } from '../src/chat/turnSubmission.js';

const TURN_ID = '423e4567-e89b-42d3-a456-426614174000';
const OTHER_TURN_ID = '523e4567-e89b-42d3-a456-426614174000';
const MESSAGE_ID = '623e4567-e89b-42d3-a456-426614174000';

function provisional(clientId, content) {
  return {
    isProvisional: true,
    originalRole: 'mori',
    clientId,
    originalType: 'text',
    content,
    metadata: {},
  };
}

function createHarness(initialTurn = null) {
  let activeTurn = initialTurn;
  const calls = [];
  const repository = {
    saveTurnRecovery(recovery) {
      calls.push(['saveTurnRecovery', recovery]);
    },
    createTurn(request) {
      calls.push(['createTurn', request]);
      return Promise.resolve({ ok: true });
    },
    retryTurn(clientTurnId, attemptNo) {
      calls.push(['retryTurn', clientTurnId, attemptNo]);
      return Promise.resolve({ ok: true });
    },
  };

  return {
    calls,
    repository,
    setActiveTurn(turn) {
      activeTurn = turn;
    },
    submit(request) {
      return beginTurnSubmission({
        request,
        getActiveTurn: () => activeTurn,
        repository,
        setActiveTurn: (turn) => {
          activeTurn = turn;
        },
      });
    },
  };
}

function submitRequest(clientTurnId = TURN_ID) {
  return createSubmitRequest([provisional('mori-1', 'hello')], clientTurnId);
}

test('request_failed blocks a normal submit before recovery is replaced or createTurn is called', () => {
  const harness = createHarness({
    status: 'request_failed',
    clientTurnId: TURN_ID,
    recoveryQueryFailed: true,
  });

  const result = harness.submit(submitRequest(OTHER_TURN_ID));

  assert.equal(isBlockingTurn({ status: 'request_failed' }), true);
  assert.deepEqual(result, { ok: false, kind: 'turn_in_progress', retryable: false });
  assert.deepEqual(harness.calls, []);
});

test('request_failed blocks the separate batch submission path', () => {
  const harness = createHarness({ status: 'request_failed', clientTurnId: TURN_ID });
  const batch = createSubmitRequest([
    provisional('mori-1', 'first'),
    provisional('mori-2', 'second'),
  ], OTHER_TURN_ID);

  const result = harness.submit(batch);

  assert.equal(result.kind, 'turn_in_progress');
  assert.deepEqual(harness.calls, []);
});

test('regeneration is blocked at confirmation time when request_failed appears after the dialog opens', () => {
  const harness = createHarness(null);
  const request = createRegenerateRequest({ id: MESSAGE_ID, version: 2 }, OTHER_TURN_ID);
  const confirmRegeneration = () => harness.submit(request);

  harness.setActiveTurn({ status: 'request_failed', clientTurnId: TURN_ID });
  const result = confirmRegeneration();

  assert.equal(result.kind, 'turn_in_progress');
  assert.deepEqual(harness.calls, []);
});

test('known server failed remains non-blocking for submit and regeneration', async () => {
  for (const request of [
    submitRequest(OTHER_TURN_ID),
    createRegenerateRequest({ id: MESSAGE_ID, version: 2 }, OTHER_TURN_ID),
  ]) {
    const harness = createHarness({ status: 'failed', clientTurnId: TURN_ID, attemptNo: 2 });
    const submission = harness.submit(request);

    assert.equal(isBlockingTurn({ status: 'failed' }), false);
    assert.equal(submission.ok, true);
    await submission.resultPromise;
    assert.equal(harness.calls.filter(([method]) => method === 'createTurn').length, 1);
  }
});

test('retrying request_failed reuses the original request and client_turn_id through createTurn', async () => {
  const harness = createHarness();
  const request = submitRequest(TURN_ID);
  const turn = { status: 'request_failed', clientTurnId: TURN_ID, attemptNo: 1, request };

  await retryTurnRequest(turn, harness.repository);

  assert.equal(harness.calls.length, 1);
  assert.equal(harness.calls[0][0], 'createTurn');
  assert.strictEqual(harness.calls[0][1], request);
  assert.equal(harness.calls[0][1].client_turn_id, TURN_ID);
});

test('retrying known server failed uses retryTurn with the current attempt number', async () => {
  const harness = createHarness();
  const turn = { status: 'failed', clientTurnId: TURN_ID, attemptNo: 3, request: submitRequest(TURN_ID) };

  await retryTurnRequest(turn, harness.repository);

  assert.deepEqual(harness.calls, [['retryTurn', TURN_ID, 3]]);
});
