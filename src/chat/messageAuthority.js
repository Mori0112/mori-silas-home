import { CHAT_ROLES, MESSAGE_STATUS, MESSAGE_TYPES } from './chatTypes.js';

const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;
const MESSAGE_ROLES = new Set(['mori', 'silas']);
const MESSAGE_KINDS = new Set(['text', 'link', 'nudge']);
const MESSAGE_STATES = new Set(['sent', 'recalled', 'failed']);
const TURN_KINDS = new Set(['submit', 'regenerate']);
const TURN_STATES = new Set(['pending', 'completed', 'failed', 'canceled']);
const RECOVERY_VERSION = 1;

function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function isNullableString(value) {
  return value === null || typeof value === 'string';
}

function isNullableInteger(value) {
  return value === null || Number.isSafeInteger(value);
}

function hasOnlyKeys(value, allowed) {
  return Object.keys(value).every((key) => allowed.has(key));
}

function validReplyPreview(value) {
  if (value === null) return true;
  if (!isObject(value)) return false;
  if (!hasOnlyKeys(value, new Set(['available', 'content', 'role', 'type']))) return false;
  if (typeof value.available !== 'boolean' || typeof value.content !== 'string') return false;
  if (value.role !== null && !MESSAGE_ROLES.has(value.role)) return false;
  if (value.type !== null && !MESSAGE_KINDS.has(value.type)) return false;
  if (!value.available && (
    value.content !== '原消息已不可用'
    || value.role !== null
    || value.type !== null
  )) return false;
  return true;
}

function validMoriRequest(value) {
  if (!isObject(value) || !hasOnlyKeys(value, new Set([
    'client_id', 'type', 'content', 'reply_to_id', 'group_id', 'metadata',
  ]))) return false;
  if (typeof value.client_id !== 'string' || !value.client_id.trim() || value.client_id.length > 128) return false;
  if (!['text', 'link'].includes(value.type) || typeof value.content !== 'string' || value.content.length > 65_536) return false;
  if (value.type === 'text' && !value.content.trim()) return false;
  if (value.reply_to_id !== null && !UUID_PATTERN.test(value.reply_to_id)) return false;
  if (value.group_id !== null && (typeof value.group_id !== 'string' || !value.group_id.trim() || value.group_id.length > 128)) return false;
  return isObject(value.metadata);
}

export function validateTurnRequest(value) {
  if (!isObject(value) || !hasOnlyKeys(value, new Set([
    'client_turn_id', 'kind', 'mori_messages',
    'regenerate_from_message_id', 'expected_message_version',
  ]))) return null;
  if (!UUID_PATTERN.test(value.client_turn_id) || !TURN_KINDS.has(value.kind) || !Array.isArray(value.mori_messages)) return null;
  if (value.mori_messages.length > 16 || !value.mori_messages.every(validMoriRequest)) return null;
  const clientIds = value.mori_messages.map((message) => message.client_id);
  if (new Set(clientIds).size !== clientIds.length) return null;
  if (value.kind === 'submit') {
    if (!value.mori_messages.length || value.regenerate_from_message_id !== null || value.expected_message_version !== null) return null;
  } else if (
    value.mori_messages.length
    || !UUID_PATTERN.test(value.regenerate_from_message_id)
    || !Number.isSafeInteger(value.expected_message_version)
    || value.expected_message_version < 1
  ) return null;
  return JSON.parse(JSON.stringify(value));
}

export function validateServerMessage(value) {
  if (!isObject(value)) return null;
  const allowed = new Set([
    'id', 'session_id', 'client_id', 'role', 'type', 'content', 'status',
    'reply_to_id', 'group_id', 'is_favorite', 'original_content', 'metadata',
    'created_at_ms', 'updated_at_ms', 'recalled_at_ms', 'deleted_at_ms',
    'delete_reason', 'turn_id', 'version', 'reply_preview',
  ]);
  if (!hasOnlyKeys(value, allowed)) return null;
  if (!Object.hasOwn(value, 'reply_preview')) return null;
  if (!UUID_PATTERN.test(value.id) || !UUID_PATTERN.test(value.session_id)) return null;
  if (!isNullableString(value.client_id) || !MESSAGE_ROLES.has(value.role)) return null;
  if (value.client_id !== null && (!value.client_id.trim() || value.client_id.length > 128)) return null;
  if (!MESSAGE_KINDS.has(value.type) || typeof value.content !== 'string') return null;
  if (!MESSAGE_STATES.has(value.status) || !isNullableString(value.reply_to_id)) return null;
  if (value.reply_to_id !== null && !UUID_PATTERN.test(value.reply_to_id)) return null;
  if (!isNullableString(value.group_id) || typeof value.is_favorite !== 'boolean') return null;
  if (value.group_id !== null && (!value.group_id.trim() || value.group_id.length > 128)) return null;
  if (value.original_content !== null || !isObject(value.metadata)) return null;
  if (!Number.isSafeInteger(value.created_at_ms) || value.created_at_ms < 0) return null;
  if (!Number.isSafeInteger(value.updated_at_ms) || value.updated_at_ms < value.created_at_ms) return null;
  if (!isNullableInteger(value.recalled_at_ms) || !isNullableInteger(value.deleted_at_ms)) return null;
  if (!isNullableString(value.delete_reason) || !isNullableString(value.turn_id)) return null;
  if (value.turn_id !== null && !UUID_PATTERN.test(value.turn_id)) return null;
  if (!Number.isSafeInteger(value.version) || value.version < 1) return null;
  if (!validReplyPreview(value.reply_preview ?? null)) return null;
  const recalled = value.recalled_at_ms !== null || value.status === 'recalled';
  const deleted = value.deleted_at_ms !== null;
  if ((value.recalled_at_ms !== null) !== (value.status === 'recalled')) return null;
  if (value.recalled_at_ms !== null && (value.recalled_at_ms < value.created_at_ms || value.recalled_at_ms > value.updated_at_ms)) return null;
  if (value.deleted_at_ms !== null && (value.deleted_at_ms < value.created_at_ms || value.deleted_at_ms > value.updated_at_ms)) return null;
  if (deleted !== (typeof value.delete_reason === 'string' && value.delete_reason.length > 0)) return null;
  if ((recalled || deleted) && (Object.keys(value.metadata).length !== 0 || value.reply_preview !== null)) return null;
  if (recalled && value.content !== '消息已撤回') return null;
  if (deleted && !recalled && value.content !== '消息已删除') return null;
  return value;
}

function linkSource(content, metadata) {
  if (typeof metadata.source === 'string') return metadata.source;
  try {
    return new URL(content).hostname;
  } catch {
    return content;
  }
}

export function mapServerMessage(value) {
  const record = validateServerMessage(value);
  if (!record) return null;
  const recalled = record.recalled_at_ms !== null || record.status === 'recalled';
  const mappedType = recalled ? MESSAGE_TYPES.RECALL : record.type;
  const mappedRole = recalled ? CHAT_ROLES.SYSTEM : record.role;
  return {
    id: record.id,
    sessionId: record.session_id,
    clientId: record.client_id,
    role: mappedRole,
    originalRole: record.role,
    type: mappedType,
    originalType: record.type,
    content: record.content,
    status: recalled ? MESSAGE_STATUS.RECALLED : record.status,
    replyToId: record.reply_to_id ?? undefined,
    groupId: record.group_id ?? undefined,
    isFavorite: record.is_favorite,
    metadata: record.metadata,
    createdAt: record.created_at_ms,
    updatedAt: record.updated_at_ms,
    recalledAt: record.recalled_at_ms,
    deletedAt: record.deleted_at_ms,
    deleteReason: record.delete_reason,
    turnId: record.turn_id,
    version: record.version,
    replyPreview: record.reply_preview ? {
      available: record.reply_preview.available,
      content: record.reply_preview.content,
      role: record.reply_preview.role,
      type: record.reply_preview.type,
    } : null,
    linkTitle: record.type === 'link' && typeof record.metadata.title === 'string'
      ? record.metadata.title
      : record.type === 'link' ? record.content : undefined,
    linkSource: record.type === 'link' ? linkSource(record.content, record.metadata) : undefined,
    isServerConfirmed: true,
    isProvisional: false,
    pendingModelSubmission: false,
  };
}

export function validateMessagePage(data) {
  if (!isObject(data) || !hasOnlyKeys(data, new Set(['items', 'next_cursor', 'has_more']))) return null;
  if (!Array.isArray(data.items) || !isNullableString(data.next_cursor) || typeof data.has_more !== 'boolean') return null;
  if (data.has_more !== (typeof data.next_cursor === 'string' && data.next_cursor.length > 0)) return null;
  const items = data.items.map(mapServerMessage);
  if (items.some((item) => item === null)) return null;
  if (items.some((item) => item.deletedAt !== null)) return null;
  if (new Set(items.map((item) => item.id)).size !== items.length) return null;
  for (let index = 1; index < items.length; index += 1) {
    const previous = items[index - 1];
    const current = items[index];
    if (previous.createdAt > current.createdAt) return null;
    if (previous.createdAt === current.createdAt && previous.id.localeCompare(current.id) >= 0) return null;
  }
  return { items, nextCursor: data.next_cursor, hasMore: data.has_more };
}

export function validateMessageCreate(data) {
  if (!isObject(data) || !hasOnlyKeys(data, new Set(['message', 'replayed']))) return null;
  if (typeof data.replayed !== 'boolean') return null;
  const message = mapServerMessage(data.message);
  return message ? { message, replayed: data.replayed } : null;
}

export function validateMessageMutation(data) {
  if (!isObject(data) || !hasOnlyKeys(data, new Set(['message', 'changed']))) return null;
  if (typeof data.changed !== 'boolean') return null;
  const message = mapServerMessage(data.message);
  return message ? { message, changed: data.changed } : null;
}

export function validateMessageTombstone(data) {
  if (!isObject(data) || !hasOnlyKeys(data, new Set([
    'id', 'session_id', 'deleted_at_ms', 'delete_reason', 'version',
  ]))) return null;
  if (!UUID_PATTERN.test(data.id) || !UUID_PATTERN.test(data.session_id)) return null;
  if (!Number.isSafeInteger(data.deleted_at_ms) || data.deleted_at_ms < 0) return null;
  if (typeof data.delete_reason !== 'string' || !data.delete_reason) return null;
  if (!Number.isSafeInteger(data.version) || data.version < 1) return null;
  return {
    id: data.id,
    sessionId: data.session_id,
    deletedAt: data.deleted_at_ms,
    deleteReason: data.delete_reason,
    version: data.version,
  };
}

export function validateTurnResource(data) {
  if (!isObject(data) || !hasOnlyKeys(data, new Set([
    'turn', 'mori_messages', 'silas_messages', 'replayed', 'recovery_required',
  ]))) return null;
  const turn = data.turn;
  if (!isObject(turn) || !hasOnlyKeys(turn, new Set([
    'id', 'client_turn_id', 'session_id', 'kind', 'status', 'attempt_no',
    'error_code', 'replaces_turn_id', 'created_at_ms', 'updated_at_ms',
    'completed_at_ms', 'failed_at_ms', 'canceled_at_ms',
  ]))) return null;
  if (!UUID_PATTERN.test(turn.id) || !UUID_PATTERN.test(turn.client_turn_id) || !UUID_PATTERN.test(turn.session_id)) return null;
  if (!TURN_KINDS.has(turn.kind) || !TURN_STATES.has(turn.status)) return null;
  if (!Number.isSafeInteger(turn.attempt_no) || turn.attempt_no < 1) return null;
  if (!isNullableString(turn.error_code) || !isNullableString(turn.replaces_turn_id)) return null;
  if (turn.replaces_turn_id !== null && !UUID_PATTERN.test(turn.replaces_turn_id)) return null;
  if (!Number.isSafeInteger(turn.created_at_ms) || turn.created_at_ms < 0) return null;
  if (!Number.isSafeInteger(turn.updated_at_ms) || turn.updated_at_ms < turn.created_at_ms) return null;
  if (!isNullableInteger(turn.completed_at_ms) || !isNullableInteger(turn.failed_at_ms) || !isNullableInteger(turn.canceled_at_ms)) return null;
  if (typeof data.replayed !== 'boolean' || typeof data.recovery_required !== 'boolean') return null;
  if (!Array.isArray(data.mori_messages) || !Array.isArray(data.silas_messages)) return null;
  const moriMessages = data.mori_messages.map(mapServerMessage);
  const silasMessages = data.silas_messages.map(mapServerMessage);
  if (moriMessages.some((message) => !message || message.originalRole !== CHAT_ROLES.MORI)) return null;
  if (silasMessages.some((message) => !message || message.originalRole !== CHAT_ROLES.SILAS)) return null;
  if ([...moriMessages, ...silasMessages].some((message) => message.turnId !== turn.id)) return null;
  if ([...moriMessages, ...silasMessages].some((message) => message.sessionId !== turn.session_id)) return null;
  const turnMessageIds = [...moriMessages, ...silasMessages].map((message) => message.id);
  if (new Set(turnMessageIds).size !== turnMessageIds.length) return null;
  if (turn.kind === 'submit' && moriMessages.length === 0) return null;
  if (turn.kind === 'regenerate' && moriMessages.length !== 0) return null;
  if (turn.status === 'completed' && silasMessages.length === 0) return null;
  if (turn.status !== 'completed' && silasMessages.length !== 0) return null;
  if (turn.status === 'failed') {
    if (typeof turn.error_code !== 'string' || !turn.error_code) return null;
  } else if (turn.error_code !== null) return null;
  const terminalTimes = {
    completed: turn.completed_at_ms,
    failed: turn.failed_at_ms,
    canceled: turn.canceled_at_ms,
  };
  if (turn.status === 'pending' && (turn.completed_at_ms !== null || turn.failed_at_ms !== null || turn.canceled_at_ms !== null)) return null;
  if (turn.status !== 'pending') {
    if (terminalTimes[turn.status] === null) return null;
    if (Object.entries(terminalTimes).some(([status, timestamp]) => status !== turn.status && timestamp !== null)) return null;
  }
  if (data.recovery_required !== (turn.status === 'pending')) return null;
  return {
    turn: {
      id: turn.id,
      clientTurnId: turn.client_turn_id,
      sessionId: turn.session_id,
      kind: turn.kind,
      status: turn.status,
      attemptNo: turn.attempt_no,
      errorCode: turn.error_code,
      replacesTurnId: turn.replaces_turn_id,
      createdAt: turn.created_at_ms,
      updatedAt: turn.updated_at_ms,
      completedAt: turn.completed_at_ms,
      failedAt: turn.failed_at_ms,
      canceledAt: turn.canceled_at_ms,
    },
    moriMessages,
    silasMessages,
    replayed: data.replayed,
    recoveryRequired: data.recovery_required,
  };
}

export function createClientUuid() {
  if (globalThis.crypto?.randomUUID) return globalThis.crypto.randomUUID();
  const bytes = new Uint8Array(16);
  globalThis.crypto?.getRandomValues?.(bytes);
  if (bytes.every((value) => value === 0)) {
    for (let index = 0; index < bytes.length; index += 1) bytes[index] = Math.floor(Math.random() * 256);
  }
  bytes[6] = (bytes[6] & 0x0f) | 0x40;
  bytes[8] = (bytes[8] & 0x3f) | 0x80;
  const hex = [...bytes].map((value) => value.toString(16).padStart(2, '0')).join('');
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`;
}

export function createProvisionalMessage(content, replyToId) {
  const clientId = createClientUuid();
  const isLink = /^https?:\/\/\S+$/i.test(content);
  const metadata = isLink ? { title: content, source: linkSource(content, {}) } : {};
  return {
    id: `provisional:${clientId}`,
    clientId,
    role: CHAT_ROLES.MORI,
    originalRole: CHAT_ROLES.MORI,
    type: isLink ? MESSAGE_TYPES.LINK : MESSAGE_TYPES.TEXT,
    originalType: isLink ? MESSAGE_TYPES.LINK : MESSAGE_TYPES.TEXT,
    content,
    status: MESSAGE_STATUS.SENT,
    replyToId: replyToId || undefined,
    metadata,
    createdAt: Date.now(),
    updatedAt: Date.now(),
    version: 0,
    isFavorite: false,
    isServerConfirmed: false,
    isProvisional: true,
    pendingModelSubmission: true,
    linkTitle: isLink ? content : undefined,
    linkSource: isLink ? metadata.source : undefined,
  };
}

export function createSubmitRequest(messages, clientTurnId = createClientUuid()) {
  const provisional = messages.filter((message) => message.isProvisional && message.originalRole === CHAT_ROLES.MORI);
  return {
    client_turn_id: clientTurnId,
    kind: 'submit',
    mori_messages: provisional.map((message) => ({
      client_id: message.clientId,
      type: message.originalType,
      content: message.content,
      reply_to_id: message.replyToId ?? null,
      group_id: message.groupId ?? null,
      metadata: isObject(message.metadata) ? message.metadata : {},
    })),
    regenerate_from_message_id: null,
    expected_message_version: null,
  };
}

export function createRegenerateRequest(message, clientTurnId = createClientUuid()) {
  return {
    client_turn_id: clientTurnId,
    kind: 'regenerate',
    mori_messages: [],
    regenerate_from_message_id: message.id,
    expected_message_version: message.version,
  };
}

export function createTurnRecovery(request, { status = 'pending', attemptNo = 1, startedAt = Date.now() } = {}) {
  const canonicalRequest = validateTurnRequest(request);
  if (!canonicalRequest) return null;
  return {
    version: RECOVERY_VERSION,
    clientTurnId: request.client_turn_id,
    request: canonicalRequest,
    status,
    attemptNo,
    startedAt,
  };
}

export function validateTurnRecovery(value) {
  if (!isObject(value) || value.version !== RECOVERY_VERSION) return null;
  if (!UUID_PATTERN.test(value.clientTurnId) || !isObject(value.request)) return null;
  const request = validateTurnRequest(value.request);
  if (!request || request.client_turn_id !== value.clientTurnId) return null;
  if (!TURN_KINDS.has(value.request.kind) || !TURN_STATES.has(value.status)) return null;
  if (!Number.isSafeInteger(value.attemptNo) || value.attemptNo < 1) return null;
  if (!Number.isSafeInteger(value.startedAt) || value.startedAt < 0) return null;
  return { ...JSON.parse(JSON.stringify(value)), request };
}

export function mergeServerMessages(current, incoming, tombstones = new Map()) {
  const serverById = new Map();
  const provisional = [];
  const confirmedClientIds = new Set(incoming.map((message) => message.clientId).filter(Boolean));
  for (const message of current) {
    if (message.isProvisional) {
      if (!confirmedClientIds.has(message.clientId)) provisional.push(message);
      continue;
    }
    if (message.deletedAt !== null && message.deletedAt !== undefined) {
      tombstones.set(message.id, Math.max(tombstones.get(message.id) ?? 0, message.version));
      continue;
    }
    if ((tombstones.get(message.id) ?? 0) >= message.version) continue;
    serverById.set(message.id, message);
  }
  for (const message of incoming) {
    if (!message?.isServerConfirmed) continue;
    if (message.deletedAt !== null && message.deletedAt !== undefined) {
      tombstones.set(message.id, Math.max(tombstones.get(message.id) ?? 0, message.version));
      serverById.delete(message.id);
      continue;
    }
    if ((tombstones.get(message.id) ?? 0) >= message.version) continue;
    const existing = serverById.get(message.id);
    if (!existing || message.version >= existing.version) serverById.set(message.id, message);
  }
  return [...serverById.values(), ...provisional].sort((left, right) => {
    if (left.createdAt !== right.createdAt) return left.createdAt - right.createdAt;
    return left.id.localeCompare(right.id);
  });
}

export function reconcileSearchResults(current, incoming, tombstones = new Map()) {
  const confirmedVersions = new Map();
  const provisionalClientIds = new Set();
  for (const message of current) {
    if (message.isProvisional) {
      if (message.clientId) provisionalClientIds.add(message.clientId);
    } else if (message.isServerConfirmed) {
      confirmedVersions.set(
        message.id,
        Math.max(confirmedVersions.get(message.id) ?? 0, message.version),
      );
    }
  }

  const serverIncoming = incoming.filter((message) => message?.isServerConfirmed);
  for (const message of serverIncoming) {
    if (message.deletedAt !== null && message.deletedAt !== undefined) {
      tombstones.set(message.id, Math.max(tombstones.get(message.id) ?? 0, message.version));
    }
  }

  const authoritativeById = new Map();
  for (const message of serverIncoming) {
    const existing = authoritativeById.get(message.id);
    const messageDeleted = message.deletedAt !== null && message.deletedAt !== undefined;
    const existingDeleted = existing?.deletedAt !== null && existing?.deletedAt !== undefined;
    const preferred = !existing
      || message.version > existing.version
      || (message.version === existing.version && messageDeleted && !existingDeleted)
      || (message.version === existing.version
        && messageDeleted === existingDeleted
        && message.updatedAt > existing.updatedAt)
      || (message.version === existing.version
        && messageDeleted === existingDeleted
        && message.updatedAt === existing.updatedAt
        && JSON.stringify(message).localeCompare(JSON.stringify(existing)) > 0);
    if (preferred) authoritativeById.set(message.id, message);
  }

  const timelineAuthorityIds = new Set();
  const timelineCandidates = [];
  for (const message of authoritativeById.values()) {
    const matchesConfirmed = confirmedVersions.has(message.id);
    const matchesProvisional = Boolean(message.clientId)
      && provisionalClientIds.has(message.clientId);
    if (!matchesConfirmed && !matchesProvisional) continue;
    timelineAuthorityIds.add(message.id);
    const deleted = message.deletedAt !== null && message.deletedAt !== undefined;
    if (deleted && matchesConfirmed && message.version < confirmedVersions.get(message.id)) continue;
    timelineCandidates.push(message);
  }

  const timeline = mergeServerMessages(current, timelineCandidates, tombstones);
  const timelineById = new Map(timeline.map((message) => [message.id, message]));
  const searchById = new Map();
  for (const message of authoritativeById.values()) {
    if (message.deletedAt !== null && message.deletedAt !== undefined) continue;
    if ((tombstones.get(message.id) ?? 0) >= message.version) continue;
    searchById.set(message.id, message);
  }
  const items = serverIncoming
    .map((message) => (
      timelineAuthorityIds.has(message.id)
        ? timelineById.get(message.id)
        : searchById.get(message.id)
    ))
    .filter(Boolean);
  return { timeline, items };
}

export function applyTurnResource(current, resource, tombstones = new Map()) {
  const retained = resource.turn.kind === 'regenerate'
    && resource.turn.status === 'completed'
    && resource.turn.replacesTurnId
    ? current.filter((message) => !(
      message.turnId === resource.turn.replacesTurnId
      && message.originalRole === CHAT_ROLES.SILAS
    ))
    : current;
  return mergeServerMessages(retained, [...resource.moriMessages, ...resource.silasMessages], tombstones);
}

export function privateMessageError(kind) {
  if (kind === 'version_conflict') return '消息已在其他位置更新，请重试';
  if (kind === 'conflict') return '当前消息状态已经变化，请刷新后重试';
  if (kind === 'not_found') return '这条消息已经不可用';
  if (kind === 'turn_not_found') return '生成记录尚未建立，正在等待重试';
  if (kind === 'contract_error') return '服务端返回了无法识别的结果';
  if (kind === 'session_unavailable') return '当前会话暂时不可用';
  return '网络或数据存储暂时不可用，请重试';
}
