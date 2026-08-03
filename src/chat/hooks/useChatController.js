import { useEffect, useMemo, useRef, useState } from 'react';
import { createNudgeMessage } from '../chatEvents.js';
import { CHAT_ROLES, DEFAULT_AI_NAME, MESSAGE_STATUS, MESSAGE_TYPES, createId } from '../chatTypes.js';
import apiChatProvider from '../providers/apiChatProvider.js';
import chatRepository from '../repositories/chatRepository.js';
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
import {
  addGenerationReplyIds,
  createRegenerateGenerationTransaction,
  createSubmitGenerationTransaction,
  recoverInterruptedGeneration,
} from '../generationRecovery.js';

function senderNameFor(message, aiName) {
  if (!message) return '';
  if (message.role === CHAT_ROLES.SILAS) return aiName;
  if (message.role === CHAT_ROLES.MORI) return '我';
  return '系统';
}

function isLinkText(value) {
  return /^https?:\/\/\S+/i.test(value);
}

function createTextMessage(content, replyToId) {
  const isLink = isLinkText(content);
  let linkSource = '';

  if (isLink) {
    try {
      linkSource = new URL(content).hostname;
    } catch {
      linkSource = content;
    }
  }

  return {
    id: createId(isLink ? 'link' : 'mori'),
    role: CHAT_ROLES.MORI,
    type: isLink ? MESSAGE_TYPES.LINK : MESSAGE_TYPES.TEXT,
    content,
    createdAt: Date.now(),
    status: MESSAGE_STATUS.SENT,
    replyToId,
    linkTitle: isLink ? content : undefined,
    linkSource,
    pendingModelSubmission: true,
  };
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

function messageTextForProvider(message) {
  if (typeof message?.content === 'string') return message.content;
  if (typeof message?.fileName === 'string') return message.fileName;
  return '';
}

function combineMessageText(messages) {
  return messages.map(messageTextForProvider).filter(Boolean).join('\n');
}

function isAbortError(error) {
  return error?.name === 'AbortError';
}

export default function useChatController({ repository = chatRepository, provider = apiChatProvider } = {}) {
  const initialLocalStateRef = useRef(null);
  if (initialLocalStateRef.current === null) {
    const storedMessages = repository.loadMessages();
    const interruptedGeneration = repository.loadGeneration();
    let initialMessages = storedMessages;
    if (interruptedGeneration) {
      initialMessages = recoverInterruptedGeneration(storedMessages, interruptedGeneration);
      repository.saveMessages(initialMessages);
      repository.clearGeneration();
    }
    initialLocalStateRef.current = {
      messages: initialMessages,
      draft: repository.loadDraft(),
      backgroundOverlay: repository.loadBackgroundOverlay(),
    };
  }

  const [messages, setMessages] = useState(initialLocalStateRef.current.messages);
  const [confirmedSettings, setConfirmedSettings] = useState({});
  const [settingsLoadState, setSettingsLoadState] = useState('loading');
  const [settingStates, setSettingStates] = useState({});
  const [backgroundOverlay, setBackgroundOverlay] = useState(initialLocalStateRef.current.backgroundOverlay);
  const [draft, setDraft] = useState(initialLocalStateRef.current.draft);
  const [replyToId, setReplyToId] = useState('');
  const [page, setPage] = useState('chat');
  const [actionMenu, setActionMenu] = useState(null);
  const [confirmState, setConfirmState] = useState(null);
  const [isGenerating, setIsGenerating] = useState(false);
  const generationTimersRef = useRef([]);
  const generationAbortRef = useRef(null);
  const activeGenerationRef = useRef(null);
  const messagesRef = useRef(messages);
  const confirmedSettingsRef = useRef(confirmedSettings);
  const savingKeysRef = useRef(null);
  if (savingKeysRef.current === null) savingKeysRef.current = createPerKeySaveLock();
  const initializationStartedRef = useRef(false);
  const lastNudgeAtRef = useRef(0);
  const scrollTopRef = useRef(null);

  const settings = useMemo(() => settingValues(confirmedSettings), [confirmedSettings]);
  const settingsReady = settingsLoadState === 'ready';
  const aiName = settings.remark || DEFAULT_AI_NAME;
  const replyTo = useMemo(() => messages.find((message) => message.id === replyToId), [messages, replyToId]);
  const replySender = senderNameFor(replyTo, aiName);

  const applyConfirmedSettings = (incoming) => {
    const next = mergeConfirmedSettings(confirmedSettingsRef.current, incoming);
    confirmedSettingsRef.current = next;
    setConfirmedSettings(next);
    return next;
  };

  const initializeSettings = async () => {
    setSettingsLoadState('loading');
    const result = await repository.initialize();
    if (!result.ok) {
      setSettingsLoadState('error');
      return result;
    }
    applyConfirmedSettings(result.settings);
    setSettingsLoadState('ready');
    return result;
  };

  useEffect(() => {
    if (initializationStartedRef.current) return;
    initializationStartedRef.current = true;
    void initializeSettings();
  }, []);

  useEffect(() => {
    repository.saveDraft(draft);
  }, [draft]);

  useEffect(() => {
    return () => {
      generationAbortRef.current?.abort();
      generationTimersRef.current.forEach((timer) => window.clearTimeout(timer));
    };
  }, []);

  const saveSetting = async (key, value) => {
    if (!settingsReady || !savingKeysRef.current.acquire(key)) {
      return { ok: false, kind: 'not_ready', retryable: false };
    }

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

    setSettingStates((current) => ({
      ...current,
      [key]: { saving: true, error: '', retryable: false, candidate: value },
    }));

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

  const retryCustomStatus = (failedKey) => retryCustomStatusSequence(
    failedKey,
    settingStates[failedKey]?.candidate,
    saveSetting,
  );

  const saveCustomStatus = (value) => saveCustomStatusSequence(value, saveSetting);
  const selectUserStatus = (value) => saveSelectedUserStatus(value, saveSetting);
  const clearCurrentUserStatus = () => clearUserStatus(saveSetting);

  const saveBackgroundOverlay = (value) => {
    repository.saveBackgroundOverlay(value);
    setBackgroundOverlay(value);
  };

  const useLocalBackground = (customBackground) => {
    saveBackgroundOverlay({ customBackground, enabled: true });
  };

  const disableLocalBackground = () => {
    saveBackgroundOverlay({ ...backgroundOverlay, enabled: false });
  };

  const selectBackgroundPreset = async (backgroundId) => {
    const result = await saveSetting('backgroundId', backgroundId);
    if (result.ok) disableLocalBackground();
    return result;
  };

  const updateMessages = (updater) => {
    const nextMessages = typeof updater === 'function' ? updater(messagesRef.current) : updater;
    messagesRef.current = nextMessages;
    repository.saveMessages(nextMessages);
    setMessages(nextMessages);
    return nextMessages;
  };

  const addMessages = (nextMessages) => {
    updateMessages((current) => [...current, ...nextMessages]);
  };

  const handleSendText = (content) => {
    addMessages([createTextMessage(content, replyToId || undefined)]);
    setDraft('');
    setReplyToId('');
  };

  const handleSendFile = (message) => {
    addMessages([{ ...message, replyToId: replyToId || undefined }]);
    setReplyToId('');
  };

  const handleRetry = (message) => {
    updateMessages((current) =>
      current.map((item) =>
        item.id === message.id
          ? {
              ...item,
              status: MESSAGE_STATUS.SENT,
              pendingModelSubmission: true,
            }
          : item,
      ),
    );
  };

  const restoreGeneration = (generation) => {
    if (!generation) return;
    updateMessages((current) => recoverInterruptedGeneration(current, generation));
    repository.clearGeneration();
  };

  const finishGeneration = (generation) => {
    if (activeGenerationRef.current !== generation) return;
    activeGenerationRef.current = null;
    generationAbortRef.current = null;
    setIsGenerating(false);
  };

  const failGeneration = (error, generation) => {
    if (activeGenerationRef.current !== generation) return;
    restoreGeneration(generation);
    activeGenerationRef.current = null;
    generationAbortRef.current = null;
    setIsGenerating(false);

    if (!isAbortError(error) && import.meta.env.DEV) {
      console.error('Chat reply request failed.', error);
    }
  };

  const scheduleReplies = (replies, generation, initialDelay, interval) => {
    if (!Array.isArray(replies) || replies.length === 0) {
      throw new Error('Chat provider returned no reply messages.');
    }

    Object.assign(
      generation,
      addGenerationReplyIds(
        generation,
        replies.map((reply) => reply.id),
      ),
    );
    repository.saveGeneration(generation);
    generationTimersRef.current = replies.map((reply, index) =>
      window.setTimeout(() => {
        if (activeGenerationRef.current !== generation) return;
        updateMessages((current) => [...current, { ...reply, createdAt: Date.now() }]);
        if (index === replies.length - 1) {
          generationTimersRef.current = [];
          repository.clearGeneration();
          finishGeneration(generation);
        }
      }, initialDelay + index * interval),
    );
  };

  const stopGenerating = () => {
    const generation = activeGenerationRef.current;
    generationAbortRef.current?.abort();
    generationTimersRef.current.forEach((timer) => window.clearTimeout(timer));
    generationTimersRef.current = [];
    restoreGeneration(generation);
    activeGenerationRef.current = null;
    generationAbortRef.current = null;
    setIsGenerating(false);
  };

  const submitBatchForReply = async () => {
    if (isGenerating) return;

    const pendingMessages = messages.filter(
      (message) => message.role === CHAT_ROLES.MORI && message.pendingModelSubmission && message.status === MESSAGE_STATUS.SENT,
    );
    if (pendingMessages.length === 0) return;

    const pendingIds = pendingMessages.map((message) => message.id);
    const pendingIdSet = new Set(pendingIds);
    const generation = createSubmitGenerationTransaction(pendingIds);
    const abortController = new AbortController();

    repository.saveGeneration(generation);
    activeGenerationRef.current = generation;
    generationAbortRef.current = abortController;
    setIsGenerating(true);
    updateMessages((current) =>
      current.map((message) =>
        pendingIdSet.has(message.id) ? { ...message, pendingModelSubmission: false } : message,
      ),
    );

    try {
      const replies = await provider.createReplyMessages({
        message: combineMessageText(pendingMessages),
        signal: abortController.signal,
      });
      if (activeGenerationRef.current !== generation) return;
      scheduleReplies(replies, generation, 650, 650);
    } catch (error) {
      failGeneration(error, generation);
    }
  };

  const triggerNudge = ({ from, to, suffix }) => {
    const now = Date.now();
    if (now - lastNudgeAtRef.current < 420) return;

    lastNudgeAtRef.current = now;
    addMessages([createNudgeMessage({ from, to, suffix, aiName })]);
  };

  const handleUserNudgeAi = () => {
    triggerNudge({
      from: 'mori',
      to: 'silas',
      suffix: settings.nudgeSuffix,
    });
  };

  const copyMessage = async (message) => {
    if (message.type !== MESSAGE_TYPES.TEXT && message.type !== MESSAGE_TYPES.LINK) return;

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

  const recallMessage = (message) => {
    updateMessages((current) =>
      current.map((item) =>
        item.id === message.id
          ? {
              ...item,
              role: CHAT_ROLES.SYSTEM,
              type: MESSAGE_TYPES.RECALL,
              status: MESSAGE_STATUS.RECALLED,
              originalContent: item.originalContent ?? item.content,
              content: `${message.role === CHAT_ROLES.MORI ? '我' : aiName}撤回了一条消息`,
              pendingModelSubmission: false,
            }
          : item,
      ),
    );
  };

  const deleteMessage = (message) => {
    setConfirmState({
      title: '删除消息',
      message: '这条消息只会从当前本地聊天记录中删除。',
      confirmText: '删除',
      onConfirm: () => {
        updateMessages((current) => current.filter((item) => item.id !== message.id));
        setConfirmState(null);
      },
    });
  };

  const regenerateFrom = (message) => {
    setConfirmState({
      title: '重新生成',
      message: `这条消息及之后你和${aiName}的全部消息都会被覆盖，是否继续？`,
      confirmText: '继续',
      onConfirm: async () => {
        const index = messages.findIndex((item) => item.id === message.id);
        if (index < 0) return;

        const snapshot = messages;
        const contextMessages = messages.slice(0, index);
        const latestUserMessage = [...contextMessages].reverse().find((item) => item.role === CHAT_ROLES.MORI);
        const generation = createRegenerateGenerationTransaction(
          snapshot,
          contextMessages.map((item) => item.id),
        );
        const abortController = new AbortController();

        repository.saveGeneration(generation);
        activeGenerationRef.current = generation;
        generationAbortRef.current = abortController;
        updateMessages(contextMessages);
        setConfirmState(null);
        setIsGenerating(true);

        try {
          const replies = await provider.createReplyMessages({
            message: messageTextForProvider(latestUserMessage),
            signal: abortController.signal,
          });
          if (activeGenerationRef.current !== generation) return;
          scheduleReplies(replies, generation, 520, 620);
        } catch (error) {
          failGeneration(error, generation);
        }
      },
    });
  };

  const handleMenuAction = (action, message) => {
    setActionMenu(null);

    if (action === 'copy') copyMessage(message);
    if (action === 'quote') setReplyToId(message.id);
    if (action === 'favorite' || action === 'unfavorite') {
      updateMessages((current) =>
        current.map((item) => (item.id === message.id ? { ...item, isFavorite: !item.isFavorite } : item)),
      );
    }
    if (action === 'recall') recallMessage(message);
    if (action === 'delete') deleteMessage(message);
    if (action === 'regenerate') regenerateFrom(message);
  };

  const handleOpenMenu = (message, rect, side) => {
    setActionMenu({
      message,
      side,
      ...getActionMenuPosition(rect, side),
    });
  };

  const closeMenuOnBlank = (event) => {
    if (!actionMenu) return;
    if (event.target.classList.contains('chat-message-list') || event.target.classList.contains('chat-message-shell')) {
      setActionMenu(null);
    }
  };

  const customBackgroundEnabled = backgroundOverlay.enabled && backgroundOverlay.customBackground.length > 0;
  const backgroundPresetClass = customBackgroundEnabled ? 'chat-bg-custom' : `chat-bg-${settings.backgroundId}`;
  const backgroundStyle = customBackgroundEnabled
    ? { '--chat-custom-bg': `url(${backgroundOverlay.customBackground})` }
    : undefined;

  return {
    messages,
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
    isGenerating,
    aiName,
    replyTo,
    replySender,
    scrollTopRef,
    backgroundPresetClass,
    backgroundStyle,
    retrySettings: initializeSettings,
    saveSetting,
    retrySetting,
    retryCustomStatus,
    saveCustomStatus,
    selectUserStatus,
    clearCurrentUserStatus,
    useLocalBackground,
    disableLocalBackground,
    selectBackgroundPreset,
    handleSendText,
    handleSendFile,
    handleRetry,
    stopGenerating,
    submitBatchForReply,
    submitBatchForMockReply: submitBatchForReply,
    triggerNudge,
    handleUserNudgeAi,
    handleMenuAction,
    handleOpenMenu,
    closeMenuOnBlank,
    openInfo: () => setPage('info'),
    openPage: setPage,
    backToChat: () => setPage('chat'),
    closeSearch: () => setPage('info'),
    closeActionMenu: () => setActionMenu(null),
    clearReply: () => setReplyToId(''),
    cancelConfirm: () => setConfirmState(null),
  };
}
