const TRANSACTION_VERSION = 1;

function uniqueIds(ids) {
  return [...new Set((Array.isArray(ids) ? ids : []).filter((id) => typeof id === 'string' && id))];
}

function copyMessages(messages) {
  return Array.isArray(messages) ? messages.map((message) => ({ ...message })) : [];
}

export function createSubmitGenerationTransaction(pendingIds, startedAt = Date.now()) {
  return {
    version: TRANSACTION_VERSION,
    type: 'submit',
    startedAt,
    pendingIds: uniqueIds(pendingIds),
    replyIds: [],
  };
}

export function createRegenerateGenerationTransaction(snapshot, contextIds, startedAt = Date.now()) {
  return {
    version: TRANSACTION_VERSION,
    type: 'regenerate',
    startedAt,
    snapshot: copyMessages(snapshot),
    contextIds: uniqueIds(contextIds),
    replyIds: [],
  };
}

export function addGenerationReplyIds(transaction, replyIds) {
  return {
    ...transaction,
    replyIds: uniqueIds(replyIds),
  };
}

export function recoverInterruptedGeneration(messages, transaction) {
  const current = Array.isArray(messages) ? messages : [];

  if (!transaction || transaction.version !== TRANSACTION_VERSION) {
    return current;
  }

  const replyIds = new Set(uniqueIds(transaction.replyIds));

  if (transaction.type === 'submit') {
    const pendingIds = new Set(uniqueIds(transaction.pendingIds));

    return current
      .filter((message) => !replyIds.has(message.id))
      .map((message) =>
        pendingIds.has(message.id)
          ? {
              ...message,
              pendingModelSubmission: true,
            }
          : message,
      );
  }

  if (transaction.type === 'regenerate' && Array.isArray(transaction.snapshot)) {
    const snapshot = copyMessages(transaction.snapshot);
    const snapshotIds = new Set(snapshot.map((message) => message.id));
    const contextIds = new Set(uniqueIds(transaction.contextIds));
    const messagesAddedDuringRequest = current.filter(
      (message) => !snapshotIds.has(message.id) && !contextIds.has(message.id) && !replyIds.has(message.id),
    );

    return [...snapshot, ...messagesAddedDuringRequest];
  }

  return current;
}
