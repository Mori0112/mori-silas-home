import test from 'node:test';
import assert from 'node:assert/strict';
import {
  classifyTurnResource,
  createTimelineCoordinator,
  createTurnConcurrencyCoordinator,
} from '../src/chat/controllerConcurrency.js';

function deferred() {
  let resolve;
  const promise = new Promise((resolvePromise) => {
    resolve = resolvePromise;
  });
  return { promise, resolve };
}

function canonicalRequest(clientTurnId = '423e4567-e89b-42d3-a456-426614174000') {
  return {
    client_turn_id: clientTurnId,
    kind: 'submit',
    mori_messages: [{
      client_id: 'original-message',
      type: 'text',
      content: 'original-content',
      reply_to_id: null,
      group_id: null,
      metadata: { original: true },
    }],
    regenerate_from_message_id: null,
    expected_message_version: null,
  };
}

function recovery(request = canonicalRequest()) {
  return {
    clientTurnId: request.client_turn_id,
    request,
    status: 'pending',
    attemptNo: 1,
    startedAt: 1,
  };
}

function turnResource(clientTurnId, status, attemptNo = 1) {
  return {
    turn: {
      clientTurnId,
      status,
      attemptNo,
    },
    moriMessages: [],
    silasMessages: [{ id: `${clientTurnId}-${status}` }],
  };
}

test('explicit recovery retry performs one canonical replay and persists a blocked identity on failure', async () => {
  const coordinator = createTurnConcurrencyCoordinator();
  const originalRequest = canonicalRequest();
  let persisted = recovery(originalRequest);
  const getResults = [
    { ok: false, kind: 'temporarily_unavailable', retryable: false },
    { ok: false, kind: 'turn_not_found', retryable: true },
    { ok: false, kind: 'turn_not_found', retryable: true },
  ];
  const getCalls = [];
  const createCalls = [];
  const getTurn = async (clientTurnId) => {
    getCalls.push(clientTurnId);
    return getResults.shift();
  };
  const createTurn = async (request) => {
    createCalls.push(structuredClone(request));
    return { ok: false, kind: 'temporarily_unavailable', retryable: true };
  };

  const initial = await coordinator.recover({
    recovery: persisted,
    replayMissing: false,
    getTurn,
    createTurn,
  });
  assert.equal(initial.type, 'lookup_failed');
  persisted = {
    ...persisted,
    status: 'pending',
    recoveryQueryFailed: true,
    errorKind: initial.result.kind,
  };

  const explicitRetry = await coordinator.recover({
    recovery: persisted,
    replayMissing: true,
    getTurn,
    createTurn,
    onReplayClaimed(marked) {
      persisted = { ...marked, status: 'pending' };
    },
  });
  assert.equal(explicitRetry.type, 'replay_failed');
  persisted = {
    ...explicitRetry.recovery,
    status: 'pending',
    recoveryQueryFailed: true,
    errorKind: explicitRetry.result.kind,
  };

  const repeatedRetry = await coordinator.recover({
    recovery: persisted,
    replayMissing: true,
    getTurn,
    createTurn,
  });

  assert.equal(repeatedRetry.type, 'lookup_failed');
  assert.deepEqual(getCalls, [
    originalRequest.client_turn_id,
    originalRequest.client_turn_id,
    originalRequest.client_turn_id,
  ]);
  assert.equal(createCalls.length, 1);
  assert.deepEqual(createCalls[0], originalRequest);
  assert.equal(createCalls[0].client_turn_id, persisted.clientTurnId);
  assert.equal(persisted.clientTurnId, originalRequest.client_turn_id);
  assert.equal(persisted.missingReplayAttempted, true);
  assert.equal(persisted.recoveryQueryFailed, true);
});

test('concurrent recovery triggers share the lookup and cannot claim two replay POSTs', async () => {
  const coordinator = createTurnConcurrencyCoordinator();
  const record = recovery();
  const lookup = deferred();
  const replay = deferred();
  let getCalls = 0;
  let createCalls = 0;
  let persisted;
  const options = {
    recovery: record,
    replayMissing: true,
    getTurn: async () => {
      getCalls += 1;
      return lookup.promise;
    },
    createTurn: async () => {
      createCalls += 1;
      return replay.promise;
    },
    onReplayClaimed(marked) {
      persisted = marked;
    },
  };

  const first = coordinator.recover(options);
  const second = coordinator.recover(options);
  lookup.resolve({ ok: false, kind: 'turn_not_found', retryable: true });
  await Promise.resolve();
  replay.resolve({ ok: false, kind: 'temporarily_unavailable', retryable: true });
  const [firstResult, secondResult] = await Promise.all([first, second]);

  assert.equal(getCalls, 1);
  assert.equal(createCalls, 1);
  assert.equal(firstResult.type, 'replay_failed');
  assert.equal(secondResult.type, 'replay_failed');
  assert.equal(persisted.missingReplayAttempted, true);
});

test('completed GET authority fences a later failed cancel without restoring the pending snapshot', async () => {
  const coordinator = createTurnConcurrencyCoordinator();
  const clientTurnId = 'turn-t';
  const pending = {
    clientTurnId,
    attemptNo: 2,
    status: 'pending',
    request: canonicalRequest(clientTurnId),
  };
  let active = pending;
  let messages = ['pending'];
  const lookup = deferred();
  const cancelResponse = deferred();

  const existingGet = coordinator.recover({
    recovery: pending,
    replayMissing: false,
    getTurn: async () => lookup.promise,
    createTurn: async () => {
      throw new Error('unexpected replay');
    },
  });
  active = { ...pending, status: 'canceling' };
  const cancellation = coordinator.cancel({
    turn: pending,
    cancelTurn: async () => cancelResponse.promise,
    getActiveTurn: () => active,
  });

  const completed = turnResource(clientTurnId, 'completed', 2);
  lookup.resolve({ ok: true, resource: completed });
  const lookupOutcome = await existingGet;
  assert.equal(
    classifyTurnResource(active, lookupOutcome.result.resource, clientTurnId),
    'adopt',
  );
  messages = ['completed'];
  active = null;

  cancelResponse.resolve({ ok: false, kind: 'conflict', retryable: false, status: 409 });
  const cancelOutcome = await cancellation;

  assert.equal(cancelOutcome.current, false);
  assert.equal(active, null);
  assert.deepEqual(messages, ['completed']);
  assert.equal(
    classifyTurnResource(active, turnResource(clientTurnId, 'pending', 2), clientTurnId),
    'stale',
  );
});

test('a late T1 cancel result cannot overwrite a newer T2', async () => {
  const coordinator = createTurnConcurrencyCoordinator();
  const first = {
    clientTurnId: 'turn-1',
    attemptNo: 1,
    status: 'pending',
  };
  const second = {
    clientTurnId: 'turn-2',
    attemptNo: 1,
    status: 'pending',
  };
  let active = { ...first, status: 'canceling' };
  let adopted = null;
  const delayed = deferred();
  const cancellation = coordinator.cancel({
    turn: first,
    cancelTurn: async () => delayed.promise,
    getActiveTurn: () => active,
  });

  active = second;
  delayed.resolve({
    ok: true,
    resource: turnResource(first.clientTurnId, 'canceled'),
  });
  const outcome = await cancellation;
  if (outcome.current) adopted = outcome.result.resource;

  assert.equal(outcome.current, false);
  assert.equal(adopted, null);
  assert.equal(active.clientTurnId, second.clientTurnId);
});

test('uncertain cancel reconciliation queries the same turn and keeps its gate through pending', async () => {
  const coordinator = createTurnConcurrencyCoordinator();
  const clientTurnId = 'turn-reconcile';
  const turn = {
    clientTurnId,
    attemptNo: 3,
    status: 'pending',
    request: canonicalRequest(clientTurnId),
  };
  let active = { ...turn, status: 'canceling' };
  const queried = [];

  const cancellation = await coordinator.cancel({
    turn,
    cancelTurn: async () => ({
      ok: false,
      kind: 'temporarily_unavailable',
      retryable: true,
    }),
    getActiveTurn: () => active,
  });
  assert.equal(cancellation.current, true);

  const firstLookup = await coordinator.recover({
    recovery: active,
    replayMissing: false,
    getTurn: async (requestedId) => {
      queried.push(requestedId);
      return {
        ok: true,
        resource: turnResource(clientTurnId, 'pending', 3),
      };
    },
    createTurn: async () => {
      throw new Error('cancel reconciliation must not replay');
    },
  });
  assert.equal(
    classifyTurnResource(active, firstLookup.result.resource, clientTurnId, {
      keepCancelGate: true,
    }),
    'cancel_pending',
  );
  active = { ...active, status: 'canceling', cancelReconciliation: true };

  const secondLookup = await coordinator.recover({
    recovery: active,
    replayMissing: false,
    getTurn: async (requestedId) => {
      queried.push(requestedId);
      return {
        ok: true,
        resource: turnResource(clientTurnId, 'completed', 3),
      };
    },
    createTurn: async () => {
      throw new Error('cancel reconciliation must not replay');
    },
  });
  assert.equal(
    classifyTurnResource(active, secondLookup.result.resource, clientTurnId, {
      keepCancelGate: true,
    }),
    'adopt',
  );
  active = null;

  assert.deepEqual(queried, [clientTurnId, clientTurnId]);
  assert.equal(active, null);
});

function timelineHarness() {
  const coordinator = createTimelineCoordinator();
  const state = {
    messages: [],
    cursor: null,
    hasMore: false,
    error: '',
    loading: false,
  };
  const latest = (load) => coordinator.loadLatest({
    load,
    onStart() {
      state.loading = false;
      state.error = '';
    },
    onSuccess(result) {
      state.messages = [...result.items];
      state.cursor = result.nextCursor;
      state.hasMore = result.hasMore;
    },
    onFailure(result) {
      state.error = result.kind;
    },
  });
  const older = (load) => coordinator.loadOlder({
    cursor: state.cursor,
    load,
    onStart() {
      state.loading = true;
    },
    onSuccess(result) {
      state.loading = false;
      state.messages.push(...result.items);
      state.cursor = result.nextCursor;
      state.hasMore = result.hasMore;
      state.error = '';
    },
    onFailure(result) {
      state.loading = false;
      state.error = result.kind;
    },
  });
  return { state, latest, older };
}

test('late older pages cannot commit data, cursor, hasMore, error, or loading state', async () => {
  const timeline = timelineHarness();
  await timeline.latest(async () => ({
    ok: true,
    items: ['C1'],
    nextCursor: 'C1',
    hasMore: true,
  }));
  const latePage = deferred();
  const older = timeline.older(async () => latePage.promise);
  assert.equal(timeline.state.loading, true);
  await timeline.latest(async () => ({
    ok: true,
    items: ['refresh'],
    nextCursor: 'R1',
    hasMore: false,
  }));
  const committedRefresh = structuredClone(timeline.state);
  latePage.resolve({
    ok: true,
    items: ['stale'],
    nextCursor: 'C2',
    hasMore: true,
  });
  await older;
  assert.deepEqual(timeline.state, committedRefresh);

  const failingPage = deferred();
  timeline.state.hasMore = true;
  const failingOlder = timeline.older(async () => failingPage.promise);
  await timeline.latest(async () => ({
    ok: true,
    items: ['newer'],
    nextCursor: 'R2',
    hasMore: false,
  }));
  const beforeFailure = structuredClone(timeline.state);
  failingPage.resolve({ ok: false, kind: 'temporarily_unavailable' });
  await failingOlder;
  assert.deepEqual(timeline.state, beforeFailure);
});

test('a late refresh cannot overwrite a newer generation', async () => {
  const timeline = timelineHarness();
  const slow = deferred();
  const slowRefresh = timeline.latest(async () => slow.promise);
  await timeline.latest(async () => ({
    ok: true,
    items: ['new'],
    nextCursor: 'new-cursor',
    hasMore: true,
  }));
  slow.resolve({
    ok: true,
    items: ['old'],
    nextCursor: 'old-cursor',
    hasMore: false,
  });
  await slowRefresh;

  assert.deepEqual(timeline.state.messages, ['new']);
  assert.equal(timeline.state.cursor, 'new-cursor');
  assert.equal(timeline.state.hasMore, true);
});

test('rapid repeated loading issues one request for the same cursor', async () => {
  const timeline = timelineHarness();
  await timeline.latest(async () => ({
    ok: true,
    items: ['C1'],
    nextCursor: 'C1',
    hasMore: true,
  }));
  const page = deferred();
  let calls = 0;
  const load = async () => {
    calls += 1;
    return page.promise;
  };
  const first = timeline.older(load);
  const second = timeline.older(load);
  assert.equal(second, undefined);
  page.resolve({ ok: true, items: ['C2'], nextCursor: null, hasMore: false });
  await first;

  assert.equal(calls, 1);
  assert.deepEqual(timeline.state.messages, ['C1', 'C2']);
});

test('normal C1 to C2 to C3 pagination commits every page in order', async () => {
  const timeline = timelineHarness();
  await timeline.latest(async () => ({
    ok: true,
    items: ['page-1'],
    nextCursor: 'C1',
    hasMore: true,
  }));
  await timeline.older(async (cursor) => ({
    ok: true,
    items: [`page-for-${cursor}`],
    nextCursor: 'C2',
    hasMore: true,
  }));
  await timeline.older(async (cursor) => ({
    ok: true,
    items: [`page-for-${cursor}`],
    nextCursor: 'C3',
    hasMore: true,
  }));
  await timeline.older(async (cursor) => ({
    ok: true,
    items: [`page-for-${cursor}`],
    nextCursor: null,
    hasMore: false,
  }));

  assert.deepEqual(timeline.state.messages, [
    'page-1',
    'page-for-C1',
    'page-for-C2',
    'page-for-C3',
  ]);
  assert.equal(timeline.state.cursor, null);
  assert.equal(timeline.state.hasMore, false);
  assert.equal(timeline.state.loading, false);
  assert.equal(timeline.state.error, '');
});
