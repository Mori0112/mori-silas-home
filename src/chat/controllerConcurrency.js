function recoveryKey(recovery) {
  return recovery?.clientTurnId ?? '';
}

export function classifyTurnResource(
  activeTurn,
  resource,
  expectedClientTurnId,
  { keepCancelGate = false } = {},
) {
  if (
    !activeTurn
    || activeTurn.clientTurnId !== expectedClientTurnId
    || resource?.turn?.clientTurnId !== expectedClientTurnId
    || resource.turn.attemptNo < activeTurn.attemptNo
  ) return 'stale';
  if (resource.turn.status === 'pending' && activeTurn.status === 'canceling') {
    return keepCancelGate ? 'cancel_pending' : 'ignore_pending';
  }
  return 'adopt';
}

export function createTurnConcurrencyCoordinator() {
  const recoveryRequests = new Map();
  const replayedRecoveries = new Set();
  let latestCancelRequestId = 0;

  const recover = ({
    recovery,
    replayMissing,
    getTurn,
    createTurn,
    isCurrent = () => true,
    onReplayClaimed = () => {},
  }) => {
    const key = recoveryKey(recovery);
    if (recovery?.missingReplayAttempted === true) replayedRecoveries.add(key);
    const existing = recoveryRequests.get(key);
    if (existing) return existing;

    let request;
    request = (async () => {
      const lookup = await getTurn(recovery.clientTurnId);
      if (lookup.ok) return { type: 'resource', result: lookup };
      if (
        lookup.kind !== 'turn_not_found'
        || !replayMissing
        || replayedRecoveries.has(key)
      ) {
        return { type: 'lookup_failed', result: lookup };
      }
      if (!isCurrent()) return { type: 'stale', result: lookup };

      replayedRecoveries.add(key);
      const markedRecovery = {
        ...recovery,
        missingReplayAttempted: true,
      };
      onReplayClaimed(markedRecovery);
      const replay = await createTurn(markedRecovery.request);
      if (replay.ok) return { type: 'resource', result: replay };
      return {
        type: 'replay_failed',
        result: replay,
        recovery: markedRecovery,
      };
    })().finally(() => {
      if (recoveryRequests.get(key) === request) recoveryRequests.delete(key);
    });
    recoveryRequests.set(key, request);
    return request;
  };

  const cancel = async ({ turn, cancelTurn, getActiveTurn }) => {
    latestCancelRequestId += 1;
    const request = {
      clientTurnId: turn.clientTurnId,
      attemptNo: turn.attemptNo,
      requestId: latestCancelRequestId,
    };
    const result = await cancelTurn(turn.clientTurnId, turn.attemptNo);
    const activeTurn = getActiveTurn();
    const current = Boolean(
      activeTurn
      && request.requestId === latestCancelRequestId
      && activeTurn.clientTurnId === request.clientTurnId
      && activeTurn.attemptNo === request.attemptNo
      && activeTurn.status === 'canceling',
    );
    return { current, request, result };
  };

  return { recover, cancel };
}

export function createTimelineCoordinator() {
  let generation = 0;
  let cursor = null;
  let inFlightCursor = null;

  const loadLatest = async ({
    load,
    onStart = () => {},
    onSuccess = () => {},
    onFailure = () => {},
  }) => {
    generation += 1;
    const requestGeneration = generation;
    cursor = null;
    inFlightCursor = null;
    onStart();
    const result = await load();
    if (requestGeneration !== generation) return result;
    if (!result.ok) {
      onFailure(result);
      return result;
    }
    cursor = result.nextCursor;
    onSuccess(result);
    return result;
  };

  const loadOlder = ({
    cursor: requestCursor,
    load,
    onStart = () => {},
    onSuccess = () => {},
    onFailure = () => {},
  }) => {
    if (
      typeof requestCursor !== 'string'
      || !requestCursor
      || requestCursor !== cursor
      || inFlightCursor === requestCursor
    ) return undefined;

    const requestGeneration = generation;
    inFlightCursor = requestCursor;
    onStart();
    return (async () => {
      const result = await load(requestCursor);
      if (
        requestGeneration !== generation
        || requestCursor !== cursor
        || inFlightCursor !== requestCursor
      ) return result;
      inFlightCursor = null;
      if (!result.ok) {
        onFailure(result);
        return result;
      }
      cursor = result.nextCursor;
      onSuccess(result);
      return result;
    })();
  };

  return { loadLatest, loadOlder };
}
