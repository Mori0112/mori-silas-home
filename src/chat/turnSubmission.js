import { createTurnRecovery } from './messageAuthority.js';

const BLOCKING_TURN_STATUSES = new Set(['pending', 'canceling', 'request_failed']);

export function isBlockingTurn(turn) {
  return BLOCKING_TURN_STATUSES.has(turn?.status);
}

export function beginTurnSubmission({ request, getActiveTurn, repository, setActiveTurn }) {
  if (isBlockingTurn(getActiveTurn())) {
    return { ok: false, kind: 'turn_in_progress', retryable: false };
  }

  const recovery = createTurnRecovery(request);
  if (!recovery) return { ok: false, kind: 'contract_error', retryable: false };

  repository.saveTurnRecovery(recovery);
  setActiveTurn(recovery);
  return {
    ok: true,
    recovery,
    resultPromise: repository.createTurn(request),
  };
}

export function retryTurnRequest(turn, repository) {
  if (turn.status === 'request_failed') return repository.createTurn(turn.request);
  return repository.retryTurn(turn.clientTurnId, turn.attemptNo);
}
