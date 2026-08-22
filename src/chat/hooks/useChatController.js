import { useEffect, useMemo, useRef, useState } from 'react';
import { createNudgeMessage } from '../chatEvents.js';
import { CHAT_ROLES, DEFAULT_AI_NAME, MESSAGE_STATUS, MESSAGE_TYPES } from '../chatTypes.js';
import {
  classifyTurnResource,
  createTimelineCoordinator,
  createTurnConcurrencyCoordinator,
} from '../controllerConcurrency.js';
import chatRepository from '../repositories/chatRepository.js';
import {
  applyTurnResource,
  createClientUuid,
  createProvisionalMessage,
  createRegenerateRequest,
  createSubmitRequest,
  createTurnRecovery,
  mergeServerMessages,
  privateMessageError,
  reconcileSearchResults,
} from '../messageAuthority.js';
import { beginTurnSubmission, isBlockingTurn, retryTurnRequest } from '../turnSubmission.js';
import {
  clearUserStatus,
  createPerKeySaveLock,
  mergeConfirmedSettings,
  retryCustomStatusSequence,
  saveCustomStatusSequence,
  saveSelectedUserStatus,
  settingErrorMessage,
  settingValues,
} from '../settingsState.js';

const POLL_DELAY_MS = 1800;
const MAX_TURN_MESSAGES = 16;
const MAX_MESSAGE_LENGTH = 65_536;

function senderNameFor(message, aiName) {
  if (!message) return '';
  if (message.role === CHAT_ROLES.SILAS) return aiName;
  if (message.role === CHAT_ROLES.MORI) return '我';
  return '系统';
}

function getActionMenuPosition(rect, side) {
  const viewportWidth = window.innerWidth;
  const viewportHeight = window.innerHeight;
  const menuWidth = Math.min(344, viewportWidth - 24);
  const menuHeight = 50;
  const placement = rect.top > menuHeight + 48 ? 'above' : 'below';
  const rawX = side === 'mine' ? rect.right - menuWidth : rect.left;
  const x = Math.max(12, Math.min(rawX, viewportWidth - menuWidth - 12));
  const y = placement === 'above' ? rect.top - menuHeight - 8 : Math.min(rect.bottom + 8, viewportHeight - menuHeight - 12);
  return { x, y, placement };
}

function shouldRetainRequestRecovery(result) {
  return result.retryable === true || (
    result.kind === 'contract_error'
    && Number.isInteger(result.status)
    && result.status >= 200
    && result.status < 300
  );
}

export default function useChatController({ repository = chatRepository } = {}) {
  const initialLocalStateRef = useRef(null);
  if (initialLocalStateRef.current === null) {
    initialLocalStateRef.current = {
      draft: repository.loadDraft(),
      backgroundOverlay: repository.loadBackgroundOverlay(),
      turnRecovery: repository.loadTurnRecovery(),
      legacyRecords: repository.loadLegacyRecords(),
    };
  }

  const [messages, setMessages] = useState([]);
  const [timelineState, setTimelineState] = useState('loading');
  const [timelineError, setTimelineError] = useState('');
  const [nextCursor, setNextCursor] = useState(null);
  const [hasMore, setHasMore] = useState(false);
  const [isLoadingOlder, setIsLoadingOlder] = useState(false);
  const [confirmedSettings, setConfirmedSettings] = useState({});
  const [settingsLoadState, setSettingsLoadState] = useState('loading');
  const [settingStates, setSettingStates] = useState({});
  const [backgroundOverlay, setBackgroundOverlay] = useState(initialLocalStateRef.current.backgroundOverlay);
  const [draft, setDraft] = useState(initialLocalStateRef.current.draft);
  const [replyToId, setReplyToId] = useState('');
  const [page, setPage] = useState('chat');
  const [actionMenu, setActionMenu] = useState(null);
  const [confirmState, setConfirmState] = useState(null);
  const [activeTurn, setActiveTurn] = useState(initialLocalStateRef.current.turnRecovery);
  const [turnError, setTurnError] = useState('');
  const [notice, setNotice] = useState('');
  const [messageActionStates, setMessageActionStates] = useState({});
  const [searchState, setSearchState] = useState({ query: '', status: 'idle', items: [], error: '', nextCursor: null, hasMore: false });
  const messagesRef = useRef(messages);
  const activeTurnRef = useRef(activeTurn);
  const confirmedSettingsRef = useRef(confirmedSettings);
  const savingKeysRef = useRef(null);
  const initializationStartedRef = useRef(false);
  const pollTimerRef = useRef(null);
  const mountedRef = useRef(true);
  const sessionReadyRef = useRef(false);
  const tombstonesRef = useRef(new Map());
  const lastNudgeAtRef = useRef(0);
  const searchRequestRef = useRef(0);
  const scrollTopRef = useRef(null);
  const timelineCoordinatorRef = useRef(null);
  const turnCoordinatorRef = useRef(null);
  if (savingKeysRef.current === null) savingKeysRef.current = createPerKeySaveLock();
  if (timelineCoordinatorRef.current === null) timelineCoordinatorRef.current = createTimelineCoordinator();
  if (turnCoordinatorRef.current === null) turnCoordinatorRef.current = createTurnConcurrencyCoordinator();

  const settings = useMemo(() => settingValues(confirmedSettings), [confirmedSettings]);
  const settingsReady = settingsLoadState === 'ready';
  const aiName = settings.remark || DEFAULT_AI_NAME;
  const replyTo = useMemo(() => messages.find((message) => message.id === replyToId), [messages, replyToId]);
  const replySender = senderNameFor(replyTo, aiName);
  const isGenerating = activeTurn?.status === 'pending' || activeTurn?.status === 'canceling';

  const hasBlockingTurn = () => isBlockingTurn(activeTurnRef.current);

  const updateMessages = (updater) => {
    const next = typeof updater === 'function' ? updater(messagesRef.current) : updater;
    messagesRef.current = next;
    setMessages(next);
    return next;
  };

  const setActiveTurnState = (value) => {
    activeTurnRef.current = value;
    setActiveTurn(value);
  };

  const applyConfirmedSettings = (incoming) => {
    const next = mergeConfirmedSettings(confirmedSettingsRef.current, incoming);
    confirmedSettingsRef.current = next;
    setConfirmedSettings(next);
    return next;
  };

  const stopPolling = () => {
    if (pollTimerRef.current !== null) window.clearTimeout(pollTimerRef.current);
    pollTimerRef.current = null;
  };

  const saveRecoveryFromResource = (resource, request) => {
    const recovery = createTurnRecovery(request, {
      status: resource.turn.status,
      attemptNo: resource.turn.attemptNo,
      startedAt: activeTurnRef.current?.startedAt ?? resource.turn.createdAt,
    });
    if (activeTurnRef.current?.missingReplayAttempted) {
      recovery.missingReplayAttempted = true;
    }
    repository.saveTurnRecovery(recovery);
    setActiveTurnState(recovery);
    return recovery;
  };

  const adoptTurnResource = (
    resource,
    request,
    expectedClientTurnId,
    { keepCancelGate = false } = {},
  ) => {
    if (!mountedRef.current || expectedClientTurnId !== resource.turn.clientTurnId) return;
    const current = activeTurnRef.current;
    const disposition = classifyTurnResource(
      current,
      resource,
      expectedClientTurnId,
      { keepCancelGate },
    );
    if (disposition === 'stale' || disposition === 'ignore_pending') return;
    updateMessages((items) => applyTurnResource(items, resource, tombstonesRef.current));
    setTurnError('');
    if (resource.turn.status === 'pending') {
      const recovery = saveRecoveryFromResource(resource, request);
      if (disposition === 'cancel_pending') {
        const gatedRecovery = {
          ...recovery,
          status: 'canceling',
          cancelReconciliation: true,
        };
        setActiveTurnState(gatedRecovery);
        scheduleTurnPoll(gatedRecovery);
        return;
      }
      scheduleTurnPoll(recovery);
      return;
    }
    stopPolling();
    if (resource.turn.status === 'failed') {
      saveRecoveryFromResource(resource, request);
      setTurnError('生成没有完成，可以重试');
      return;
    }
    repository.clearTurnRecovery();
    setActiveTurnState(null);
  };

  const recoverTurn = async (
    recovery,
    {
      replayMissing = !recovery?.recoveryQueryFailed,
      keepCancelGate = false,
    } = {},
  ) => {
    if (!recovery || !mountedRef.current) return;
    const outcome = await turnCoordinatorRef.current.recover({
      recovery,
      replayMissing,
      getTurn: (clientTurnId) => repository.getTurn(clientTurnId),
      createTurn: (request) => repository.createTurn(request),
      isCurrent: () => (
        mountedRef.current
        && activeTurnRef.current?.clientTurnId === recovery.clientTurnId
      ),
      onReplayClaimed: (markedRecovery) => {
        const persisted = { ...markedRecovery, status: 'pending' };
        repository.saveTurnRecovery(persisted);
        setActiveTurnState(persisted);
      },
    });
    if (!mountedRef.current || activeTurnRef.current?.clientTurnId !== recovery.clientTurnId) return;
    if (outcome.type === 'resource') {
      adoptTurnResource(
        outcome.result.resource,
        recovery.request,
        recovery.clientTurnId,
        { keepCancelGate },
      );
      return;
    }
    if (outcome.type === 'stale') return;
    const result = outcome.result;
    if (outcome.type === 'replay_failed') {
      const failedReplay = {
        ...outcome.recovery,
        status: 'pending',
        errorKind: result.kind,
        recoveryQueryFailed: true,
      };
      repository.saveTurnRecovery(failedReplay);
      setActiveTurnState({ ...failedReplay, status: 'request_failed' });
      setTurnError(privateMessageError(result.kind));
      return;
    }
    setTurnError(privateMessageError(result.kind));
    if (keepCancelGate && activeTurnRef.current?.status === 'canceling') {
      const persisted = {
        ...activeTurnRef.current,
        status: 'pending',
        errorKind: result.kind,
        recoveryQueryFailed: true,
      };
      repository.saveTurnRecovery(persisted);
      const gatedRecovery = {
        ...persisted,
        status: 'canceling',
        cancelReconciliation: true,
      };
      setActiveTurnState(gatedRecovery);
      scheduleTurnPoll(gatedRecovery);
      return;
    }
    if (result.retryable && !recovery.recoveryQueryFailed) {
      scheduleTurnPoll(recovery);
      return;
    }
    stopPolling();
    const failedRecovery = {
      ...recovery,
      status: 'pending',
      errorKind: result.kind,
      recoveryQueryFailed: true,
    };
    repository.saveTurnRecovery(failedRecovery);
    setActiveTurnState({ ...failedRecovery, status: 'request_failed' });
  };

  function scheduleTurnPoll(recovery) {
    stopPolling();
    if (
      !mountedRef.current
      || (recovery.status !== 'pending' && recovery.status !== 'canceling')
    ) return;
    pollTimerRef.current = window.setTimeout(() => {
      pollTimerRef.current = null;
      const keepCancelGate = recovery.status === 'canceling';
      void recoverTurn(recovery, {
        replayMissing: !keepCancelGate,
        keepCancelGate,
      });
    }, POLL_DELAY_MS);
  }

  const loadTimeline = async ({ preserve = false } = {}) => {
    return timelineCoordinatorRef.current.loadLatest({
      load: () => repository.loadMessagePage(),
      onStart: () => {
        setIsLoadingOlder(false);
        if (!preserve) setTimelineState('loading');
        setTimelineError('');
      },
      onSuccess: (result) => {
        const provisionals = preserve
          ? messagesRef.current.filter((message) => message.isProvisional)
          : [];
        updateMessages(mergeServerMessages(provisionals, result.items, tombstonesRef.current));
        setNextCursor(result.nextCursor);
        setHasMore(result.hasMore);
        setTimelineState('ready');
      },
      onFailure: (result) => {
        setTimelineState('error');
        setTimelineError(privateMessageError(result.kind));
      },
    });
  };

  const initializeApplication = async () => {
    setTimelineState('loading');
    setSettingsLoadState('loading');
    const session = await repository.initializeSession();
    if (!session.ok) {
      sessionReadyRef.current = false;
      setTimelineState('error');
      setTimelineError(privateMessageError(session.kind));
      setSettingsLoadState('error');
      return session;
    }
    sessionReadyRef.current = true;
    const [settingsResult, timelineResult] = await Promise.all([
      repository.loadSettings(),
      loadTimeline(),
    ]);
    if (settingsResult.ok) {
      applyConfirmedSettings(settingsResult.settings);
      setSettingsLoadState('ready');
    } else {
      setSettingsLoadState('error');
    }
    const recovery = initialLocalStateRef.current.turnRecovery;
    if (recovery) {
      setActiveTurnState(recovery.recoveryQueryFailed
        ? { ...recovery, status: 'request_failed' }
        : recovery);
      void recoverTurn(recovery);
    }
    return timelineResult;
  };

  useEffect(() => {
    mountedRef.current = true;
    if (initializationStartedRef.current) {
      return () => {
        mountedRef.current = false;
        stopPolling();
      };
    }
    initializationStartedRef.current = true;
    void initializeApplication();
    return () => {
      mountedRef.current = false;
      stopPolling();
    };
  }, []);

  useEffect(() => {
    repository.saveDraft(draft);
  }, [draft]);

  const initializeSettings = async () => {
    setSettingsLoadState('loading');
    const result = await repository.loadSettings();
    if (!result.ok) {
      setSettingsLoadState('error');
      return result;
    }
    applyConfirmedSettings(result.settings);
    setSettingsLoadState('ready');
    return result;
  };

  const saveSetting = async (key, value) => {
    if (!settingsReady || !savingKeysRef.current.acquire(key)) return { ok: false, kind: 'not_ready', retryable: false };
    const confirmed = confirmedSettingsRef.current[key];
    if (!confirmed) {
      savingKeysRef.current.release(key);
      return { ok: false, kind: 'not_ready', retryable: false };
    }
    if (Object.is(confirmed.value, value)) {
      savingKeysRef.current.release(key);
      setSettingStates((current) => ({ ...current, [key]: { saving: false, error: '', retryable: false } }));
      return { ok: true, setting: confirmed, changed: false };
    }
    setSettingStates((current) => ({ ...current, [key]: { saving: true, error: '', retryable: false, candidate: value } }));
    let result;
    try {
      result = await repository.saveSetting(key, value, confirmed.version);
    } catch {
      result = { ok: false, kind: 'temporarily_unavailable', retryable: true };
    } finally {
      savingKeysRef.current.release(key);
    }
    if (result.ok) {
      applyConfirmedSettings([result.setting]);
      setSettingStates((current) => ({ ...current, [key]: { saving: false, error: '', retryable: false } }));
      return result;
    }
    if (result.kind === 'version_conflict') {
      const refreshed = await repository.loadSettings();
      if (refreshed.ok) applyConfirmedSettings(refreshed.settings);
    }
    setSettingStates((current) => ({
      ...current,
      [key]: {
        saving: false,
        error: settingErrorMessage(result.kind),
        retryable: result.retryable === true,
        candidate: result.retryable === true ? value : undefined,
      },
    }));
    return result;
  };

  const retrySetting = async (key) => {
    const candidate = settingStates[key]?.candidate;
    if (candidate === undefined) return { ok: false, kind: 'not_retryable' };
    return saveSetting(key, candidate);
  };

  const saveBackgroundOverlay = (value) => {
    repository.saveBackgroundOverlay(value);
    setBackgroundOverlay(value);
  };

  const useLocalBackground = (customBackground) => saveBackgroundOverlay({ customBackground, enabled: true });
  const disableLocalBackground = () => saveBackgroundOverlay({ ...backgroundOverlay, enabled: false });
  const selectBackgroundPreset = async (backgroundId) => {
    const result = await saveSetting('backgroundId', backgroundId);
    if (result.ok) disableLocalBackground();
    return result;
  };

  const loadOlderMessages = async () => {
    if (!hasMore || !nextCursor) return;
    return timelineCoordinatorRef.current.loadOlder({
      cursor: nextCursor,
      load: (cursor) => repository.loadMessagePage({ cursor }),
      onStart: () => {
        setIsLoadingOlder(true);
      },
      onSuccess: (result) => {
        setIsLoadingOlder(false);
        updateMessages((current) => (
          mergeServerMessages(current, result.items, tombstonesRef.current)
        ));
        setNextCursor(result.nextCursor);
        setHasMore(result.hasMore);
        setTimelineError('');
      },
      onFailure: (result) => {
        setIsLoadingOlder(false);
        setTimelineError(privateMessageError(result.kind));
      },
    });
  };

  const handleSendText = (content) => {
    if (timelineState !== 'ready') {
      setNotice('服务器消息尚未就绪，输入已保留在草稿中');
      return false;
    }
    if (hasBlockingTurn()) {
      setNotice('上一轮回复仍在生成，输入已保留在草稿中');
      return false;
    }
    const pendingBatchSize = messagesRef.current.filter(
      (message) => message.isProvisional && message.originalRole === CHAT_ROLES.MORI && message.pendingModelSubmission,
    ).length;
    if (pendingBatchSize >= MAX_TURN_MESSAGES) {
      setNotice('这一批已经有 16 条消息，请先让沈砚回复');
      return false;
    }
    if (content.length > MAX_MESSAGE_LENGTH) {
      setNotice('单条消息过长，请缩短后再发送');
      return false;
    }
    const provisional = createProvisionalMessage(content, replyToId || undefined);
    updateMessages((current) => [...current, provisional]);
    setDraft('');
    setReplyToId('');
    setNotice('');
    return true;
  };

  const submitRequest = async (request) => {
    const submission = beginTurnSubmission({
      request,
      getActiveTurn: () => activeTurnRef.current,
      repository,
      setActiveTurn: setActiveTurnState,
    });
    if (!submission.ok) {
      if (submission.kind === 'turn_in_progress') setNotice('上一轮回复仍在生成');
      else setTurnError(privateMessageError(submission.kind));
      return submission;
    }
    const { recovery, resultPromise } = submission;
    setTurnError('');
    const result = await resultPromise;
    if (activeTurnRef.current?.clientTurnId !== recovery.clientTurnId) return result;
    if (result.ok) {
      adoptTurnResource(result.resource, request, recovery.clientTurnId);
      return result;
    }
    if (shouldRetainRequestRecovery(result)) {
      setActiveTurnState({ ...recovery, status: 'request_failed', errorKind: result.kind });
    } else {
      repository.clearTurnRecovery();
      setActiveTurnState(null);
    }
    setTurnError(privateMessageError(result.kind));
    return result;
  };

  const submitBatchForReply = async () => {
    if (hasBlockingTurn()) {
      setNotice('上一轮回复仍在生成');
      return;
    }
    const provisional = messagesRef.current.filter(
      (message) => message.isProvisional && message.originalRole === CHAT_ROLES.MORI && message.pendingModelSubmission,
    );
    if (provisional.length === 0) return;
    const batch = provisional.slice(0, MAX_TURN_MESSAGES);
    if (provisional.length > MAX_TURN_MESSAGES) {
      setNotice('本次先提交前 16 条，其余消息会保留到下一批');
    }
    await submitRequest(createSubmitRequest(batch));
  };

  const retryActiveTurn = async () => {
    const turn = activeTurnRef.current;
    if (!turn || turn.status === 'pending' || turn.status === 'canceling') return;
    setTurnError('');
    if (turn.recoveryQueryFailed) {
      await recoverTurn(turn, { replayMissing: true });
      return;
    }
    if (turn.status === 'request_failed') {
      setActiveTurnState({ ...turn, status: 'pending' });
      const result = await retryTurnRequest(turn, repository);
      if (result.ok) adoptTurnResource(result.resource, turn.request, turn.clientTurnId);
      else {
        if (shouldRetainRequestRecovery(result)) {
          setActiveTurnState({ ...turn, status: 'request_failed', errorKind: result.kind });
        } else {
          repository.clearTurnRecovery();
          setActiveTurnState(null);
        }
        setTurnError(privateMessageError(result.kind));
      }
      return;
    }
    setActiveTurnState({ ...turn, status: 'pending' });
    const result = await retryTurnRequest(turn, repository);
    if (result.ok) adoptTurnResource(result.resource, turn.request, turn.clientTurnId);
    else {
      setActiveTurnState(turn);
      setTurnError(privateMessageError(result.kind));
    }
  };

  const cancelActiveTurn = async () => {
    const turn = activeTurnRef.current;
    if (!turn || turn.status !== 'pending') return;
    stopPolling();
    const cancelingTurn = { ...turn, status: 'canceling' };
    setActiveTurnState(cancelingTurn);
    const cancellation = await turnCoordinatorRef.current.cancel({
      turn,
      cancelTurn: (clientTurnId, attemptNo) => repository.cancelTurn(clientTurnId, attemptNo),
      getActiveTurn: () => activeTurnRef.current,
    });
    if (!cancellation.current) return cancellation.result;
    const { result } = cancellation;
    if (result.ok) {
      adoptTurnResource(result.resource, turn.request, turn.clientTurnId);
      return result;
    }
    setTurnError(privateMessageError(result.kind));
    const reconciliation = {
      ...activeTurnRef.current,
      status: 'canceling',
      cancelReconciliation: true,
    };
    setActiveTurnState(reconciliation);
    await recoverTurn(reconciliation, {
      replayMissing: false,
      keepCancelGate: true,
    });
    return result;
  };

  const triggerNudge = async ({ from = 'mori', to = 'silas', suffix = settings.nudgeSuffix } = {}) => {
    if (timelineState !== 'ready') {
      setNotice('服务器消息尚未就绪，请稍后重试');
      return;
    }
    const now = Date.now();
    if (now - lastNudgeAtRef.current < 420) return;
    lastNudgeAtRef.current = now;
    const candidate = createNudgeMessage({ from, to, suffix, aiName });
    const result = await repository.createNudge({ clientId: createClientUuid(), content: candidate.content, metadata: { from, to } });
    if (result.ok) {
      updateMessages((current) => mergeServerMessages(current, [result.message], tombstonesRef.current));
      setNotice('');
    } else {
      setNotice(privateMessageError(result.kind));
    }
  };

  const setMessageAction = (messageId, state) => setMessageActionStates((current) => ({ ...current, [messageId]: state }));

  const refreshAfterConflict = async () => {
    setNotice('消息已在其他位置更新，请重试');
    await loadTimeline({ preserve: true });
  };

  const mutateFavorite = async (message, isFavorite) => {
    setMessageAction(message.id, { saving: true, error: '' });
    const result = await repository.setFavorite(message.id, isFavorite, message.version);
    if (result.ok) updateMessages((current) => mergeServerMessages(current, [result.message], tombstonesRef.current));
    else if (result.kind === 'version_conflict') await refreshAfterConflict();
    setMessageAction(message.id, { saving: false, error: result.ok ? '' : privateMessageError(result.kind) });
  };

  const recallMessage = async (message) => {
    setMessageAction(message.id, { saving: true, error: '' });
    const result = await repository.recallMessage(message.id, message.version);
    if (result.ok) {
      updateMessages((current) => mergeServerMessages(current, [result.message], tombstonesRef.current).map((item) => (
        item.replyToId === message.id
          ? { ...item, replyPreview: { available: false, content: '原消息不可用', role: null, type: null } }
          : item
      )));
    }
    else if (result.kind === 'version_conflict') await refreshAfterConflict();
    setMessageAction(message.id, { saving: false, error: result.ok ? '' : privateMessageError(result.kind) });
  };

  const deleteMessage = (message) => {
    setConfirmState({
      title: '删除消息',
      message: '删除后，这条消息将在当前会话中不可见。',
      confirmText: '删除',
      onConfirm: async () => {
        setConfirmState(null);
        setMessageAction(message.id, { saving: true, error: '' });
        const result = await repository.deleteMessage(message.id);
        if (result.ok) {
          tombstonesRef.current.set(result.tombstone.id, result.tombstone.version);
          updateMessages((current) => current
            .filter((item) => item.id !== result.tombstone.id)
            .map((item) => (
              item.replyToId === result.tombstone.id
                ? { ...item, replyPreview: { available: false, content: '原消息不可用', role: null, type: null } }
                : item
            )));
          if (replyToId === result.tombstone.id) setReplyToId('');
        }
        setMessageAction(message.id, { saving: false, error: result.ok ? '' : privateMessageError(result.kind) });
      },
    });
  };

  const regenerateFrom = (message) => {
    const latestVisible = [...messagesRef.current].reverse().find(
      (item) => item.isServerConfirmed || item.isProvisional,
    );
    if (
      !latestVisible
      || latestVisible.id !== message.id
      || latestVisible.originalRole !== CHAT_ROLES.SILAS
      || latestVisible.status !== MESSAGE_STATUS.SENT
    ) {
      setNotice('只能重新生成最新一批完整回复');
      return;
    }
    if (hasBlockingTurn()) {
      setNotice('上一轮回复仍在生成');
      return;
    }
    setConfirmState({
      title: '重新生成',
      message: `将由服务器重新生成${aiName}的最新一批回复；成功前会保留当前内容。`,
      confirmText: '继续',
      onConfirm: async () => {
        setConfirmState(null);
        await submitRequest(createRegenerateRequest(message));
      },
    });
  };

  const copyMessage = async (message) => {
    if (![MESSAGE_TYPES.TEXT, MESSAGE_TYPES.LINK].includes(message.type)) return;
    try {
      await navigator.clipboard.writeText(message.content);
    } catch {
      const textarea = document.createElement('textarea');
      textarea.value = message.content;
      document.body.appendChild(textarea);
      textarea.select();
      document.execCommand('copy');
      textarea.remove();
    }
  };

  const handleMenuAction = (action, message) => {
    setActionMenu(null);
    if (messageActionStates[message.id]?.saving) return;
    if (action === 'copy') void copyMessage(message);
    if (action === 'quote') setReplyToId(message.id);
    if (action === 'favorite') void mutateFavorite(message, true);
    if (action === 'unfavorite') void mutateFavorite(message, false);
    if (action === 'recall') void recallMessage(message);
    if (action === 'delete') deleteMessage(message);
    if (action === 'regenerate') regenerateFrom(message);
  };

  const runSearch = async (query, { cursor = null } = {}) => {
    const trimmed = query.trim();
    const requestId = searchRequestRef.current + 1;
    searchRequestRef.current = requestId;
    if (!trimmed) {
      setSearchState({ query: '', status: 'idle', items: [], error: '', nextCursor: null, hasMore: false });
      return;
    }
    setSearchState((current) => ({
      ...current,
      query,
      status: 'loading',
      items: cursor ? current.items : [],
      error: '',
    }));
    const result = await repository.searchMessages({ query, cursor, limit: 50 });
    if (requestId !== searchRequestRef.current) return;
    if (!result.ok) {
      setSearchState((current) => ({ ...current, status: 'error', error: privateMessageError(result.kind) }));
      return;
    }
    const { timeline, items: incoming } = reconcileSearchResults(
      messagesRef.current,
      result.items,
      tombstonesRef.current,
    );
    updateMessages(timeline);
    setSearchState((current) => ({
      query,
      status: 'ready',
      items: cursor ? mergeServerMessages(current.items, incoming, tombstonesRef.current) : incoming,
      error: '',
      nextCursor: result.nextCursor,
      hasMore: result.hasMore,
    }));
  };

  const customBackgroundEnabled = backgroundOverlay.enabled && backgroundOverlay.customBackground.length > 0;
  const backgroundPresetClass = customBackgroundEnabled ? 'chat-bg-custom' : `chat-bg-${settings.backgroundId}`;
  const backgroundStyle = customBackgroundEnabled ? { '--chat-custom-bg': `url(${backgroundOverlay.customBackground})` } : undefined;

  return {
    messages,
    timelineState,
    timelineError,
    hasMore,
    isLoadingOlder,
    settings,
    settingsReady,
    settingsLoadState,
    settingStates,
    backgroundOverlay,
    draft,
    setDraft,
    page,
    actionMenu,
    confirmState,
    activeTurn,
    turnError,
    notice,
    messageActionStates,
    messageActionError: Object.values(messageActionStates).find((state) => state.error)?.error ?? '',
    isMessageActionSaving: Object.values(messageActionStates).some((state) => state.saving),
    searchState,
    legacyRecords: initialLocalStateRef.current.legacyRecords,
    isGenerating,
    aiName,
    replyTo,
    replySender,
    scrollTopRef,
    backgroundPresetClass,
    backgroundStyle,
    retryTimeline: () => (sessionReadyRef.current
      ? loadTimeline({ preserve: messagesRef.current.length > 0 })
      : initializeApplication()),
    loadOlderMessages,
    retrySettings: () => (sessionReadyRef.current ? initializeSettings() : initializeApplication()),
    saveSetting,
    retrySetting,
    retryCustomStatus: (failedKey) => retryCustomStatusSequence(failedKey, settingStates[failedKey]?.candidate, saveSetting),
    saveCustomStatus: (value) => saveCustomStatusSequence(value, saveSetting),
    selectUserStatus: (value) => saveSelectedUserStatus(value, saveSetting),
    clearCurrentUserStatus: () => clearUserStatus(saveSetting),
    useLocalBackground,
    disableLocalBackground,
    selectBackgroundPreset,
    handleSendText,
    handleRetry: retryActiveTurn,
    cancelActiveTurn,
    stopGenerating: cancelActiveTurn,
    submitBatchForReply,
    triggerNudge,
    handleUserNudgeAi: () => triggerNudge(),
    handleMenuAction,
    handleOpenMenu: (message, rect, side) => setActionMenu({ message, side, ...getActionMenuPosition(rect, side) }),
    closeMenuOnBlank: (event) => {
      if (actionMenu && (event.target.classList.contains('chat-message-list') || event.target.classList.contains('chat-message-shell'))) setActionMenu(null);
    },
    runSearch,
    retrySearch: () => runSearch(searchState.query),
    loadMoreSearch: () => runSearch(searchState.query, { cursor: searchState.nextCursor }),
    showAttachmentNotice: () => setNotice('附件将在下一阶段开放'),
    openInfo: () => setPage('info'),
    openPage: setPage,
    backToChat: () => setPage('chat'),
    closeSearch: () => {
      searchRequestRef.current += 1;
      setPage('info');
    },
    closeActionMenu: () => setActionMenu(null),
    clearReply: () => setReplyToId(''),
    cancelConfirm: () => setConfirmState(null),
    clearNotice: () => setNotice(''),
  };
}
