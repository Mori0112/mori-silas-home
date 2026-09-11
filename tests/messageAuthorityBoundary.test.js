import test from 'node:test';
import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';

async function source(path) {
  return readFile(new URL(path, import.meta.url), 'utf8');
}

test('the formal controller has no legacy provider, /api/chat, or main-timeline storage chain', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  assert.doesNotMatch(controller, /apiChatProvider|\/api\/chat|loadMessages\(|saveMessages\(|saveGeneration\(|loadGeneration\(/);
  assert.match(controller, /repository\.createTurn\(/);
  assert.match(controller, /repository\.getTurn\(/);
  assert.match(controller, /repository\.cancelTurn\(/);
});

test('refresh recovery restores the single active gate and 404 replays the canonical request', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  const concurrency = await source('../src/chat/controllerConcurrency.js');
  assert.match(controller, /useState\(initialLocalStateRef\.current\.turnRecovery\)/);
  assert.match(controller, /activeTurn\?\.status === 'pending'.*activeTurn\?\.status === 'canceling'/s);
  assert.match(concurrency, /lookup\.kind !== 'turn_not_found'[\s\S]*createTurn\(markedRecovery\.request\)/);
});

test('pending send keeps the draft and failed retry uses only the server attempt action', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  const turnSubmission = await source('../src/chat/turnSubmission.js');
  const sendBlock = controller.match(/const handleSendText = \(content\) => \{([\s\S]*?)const provisional/);
  assert.ok(sendBlock);
  assert.match(sendBlock[1], /if \(hasBlockingTurn\(\)\)/);
  assert.doesNotMatch(sendBlock[1], /setDraft\(''\)/);
  assert.match(turnSubmission, /repository\.retryTurn\(turn\.clientTurnId, turn\.attemptNo\)/);
});

test('transient polling and uncertain cancellation keep querying the same identity', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  assert.match(controller, /repository\.cancelTurn\(clientTurnId, attemptNo\)/);
  assert.match(controller, /await recoverTurn\(reconciliation, \{\s*replayMissing: false,\s*keepCancelGate: true/);
  assert.match(controller, /recovery\.status !== 'pending' && recovery\.status !== 'canceling'/);
  assert.match(controller, /if \(result\.retryable && !recovery\.recoveryQueryFailed\) \{\s*scheduleTurnPoll\(recovery\);\s*return;\s*\}/);
});

test('non-retryable refresh lookup stops polling and retains a blocked recoverable identity', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  const turnSubmission = await source('../src/chat/turnSubmission.js');
  const chatPage = await source('../src/chat/ChatPage.jsx');
  const failureBlock = controller.match(/setTurnError\(privateMessageError\(result\.kind\)\);([\s\S]*?)\r?\n  \};\r?\n\r?\n  function scheduleTurnPoll/);

  assert.ok(failureBlock);
  assert.match(failureBlock[1], /const failedRecovery = \{[\s\S]*status: 'pending'[\s\S]*recoveryQueryFailed: true[\s\S]*\}/);
  assert.match(failureBlock[1], /repository\.saveTurnRecovery\(failedRecovery\);\s*setActiveTurnState\(\{ \.\.\.failedRecovery, status: 'request_failed' \}\)/);
  assert.doesNotMatch(failureBlock[1], /clearTurnRecovery|retryTurn/);
  assert.match(turnSubmission, /BLOCKING_TURN_STATUSES = new Set\(\['pending', 'canceling', 'request_failed'\]\)/);
  assert.match(controller, /const isGenerating = activeTurn\?\.status === 'pending' \|\| activeTurn\?\.status === 'canceling'/);
  assert.match(chatPage, /chat\.activeTurn && !chat\.isGenerating[\s\S]*onClick=\{chat\.handleRetry\}/);
  assert.match(controller, /setActiveTurnState\(recovery\.recoveryQueryFailed\s*\?\s*\{ \.\.\.recovery, status: 'request_failed' \}\s*:\s*recovery\);\s*void recoverTurn\(recovery\)/);
});

test('retry after a recovery lookup failure enables one canonical replay', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  const concurrency = await source('../src/chat/controllerConcurrency.js');
  const retryBlock = controller.match(/if \(turn\.recoveryQueryFailed\) \{([\s\S]*?)\r?\n    \}\r?\n    if \(turn\.status === 'request_failed'\)/);

  assert.ok(retryBlock);
  assert.match(concurrency, /replayedRecoveries\.has\(key\)/);
  assert.match(concurrency, /onReplayClaimed\(markedRecovery\)[\s\S]*createTurn\(markedRecovery\.request\)/);
  assert.match(retryBlock[1], /recoverTurn\(turn, \{ replayMissing: true \}\)/);
  assert.doesNotMatch(retryBlock[1], /retryTurn|clearTurnRecovery/);
});

test('oversized local batches are split at the server limit and invalid recovery fails closed', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  const turnSubmission = await source('../src/chat/turnSubmission.js');
  assert.match(controller, /provisional\.slice\(0, MAX_TURN_MESSAGES\)/);
  assert.match(controller, /pendingBatchSize >= MAX_TURN_MESSAGES/);
  assert.match(turnSubmission, /if \(!recovery\) return \{ ok: false, kind: 'contract_error'/);
  assert.match(controller, /content\.length > MAX_MESSAGE_LENGTH/);
});

test('regeneration requires the selected Silas message to be the latest visible item', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  assert.match(controller, /const latestVisible = \[\.\.\.messagesRef\.current\]\.reverse\(\)\.find/);
  assert.match(controller, /latestVisible\.id !== message\.id/);
  assert.match(controller, /latestVisible\.originalRole !== CHAT_ROLES\.SILAS/);
});

test('search ignores a response superseded by a newer query or page exit', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  assert.match(controller, /const searchRequestRef = useRef\(0\)/);
  assert.match(controller, /if \(requestId !== searchRequestRef\.current\) return/);
  assert.match(controller, /closeSearch:[\s\S]*searchRequestRef\.current \+= 1/);
});

test('cancel is a server action and completed regeneration removes the old batch only on adoption', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  const authority = await source('../src/chat/messageAuthority.js');
  assert.match(controller, /cancelTurn: \(clientTurnId, attemptNo\) => repository\.cancelTurn\(clientTurnId, attemptNo\)/);
  assert.match(authority, /resource\.turn\.kind === 'regenerate'[\s\S]*resource\.turn\.status === 'completed'/);
});

test('main timeline pagination uses the concurrency coordinator independently of search', async () => {
  const controller = await source('../src/chat/hooks/useChatController.js');
  const concurrency = await source('../src/chat/controllerConcurrency.js');

  assert.match(controller, /timelineCoordinatorRef\.current\.loadLatest\(/);
  assert.match(controller, /timelineCoordinatorRef\.current\.loadOlder\(/);
  assert.match(concurrency, /requestGeneration !== generation/);
  assert.match(concurrency, /inFlightCursor === requestCursor/);
  assert.match(concurrency, /requestCursor !== cursor/);
  assert.doesNotMatch(concurrency, /search/);
});

test('the unified Repository does not expose old messages or old generation as main capabilities', async () => {
  const repository = await source('../src/chat/repositories/chatRepository.js');
  assert.doesNotMatch(repository, /loadMessages:|saveMessages:|loadGeneration:|saveGeneration:/);
  assert.match(repository, /loadLegacyRecords:/);
  assert.match(repository, /loadTurnRecovery:/);
});

test('the main composer cannot create file messages or open a file input', async () => {
  const composer = await source('../src/chat/components/ChatComposer.jsx');
  assert.doesNotMatch(composer, /fileToMessage|type="file"|onSendFile/);
  assert.match(composer, /onAttachmentUnavailable/);
  assert.match(composer, /附件/);
});

test('server search and legacy local search remain separate pages', async () => {
  const serverSearch = await source('../src/chat/components/SearchChatPage.jsx');
  const legacySearch = await source('../src/chat/components/LegacyRecordsPage.jsx');
  assert.match(serverSearch, /onSearch\(keyword\)/);
  assert.doesNotMatch(serverSearch, /messages\.filter/);
  assert.match(legacySearch, /records\.messages\.filter/);
  assert.match(legacySearch, /仅保存在本机，尚未备份/);
});

test('the old local keys remain named only for read-only compatibility', async () => {
  const storage = await source('../src/chat/chatStorage.js');
  assert.match(storage, /mori-silas-chat-messages-v1/);
  assert.match(storage, /mori-silas-chat-generation-v1/);
  assert.doesNotMatch(storage, /writeJson\(KEYS\.(messages|generation)/);
});
