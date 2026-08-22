import localChatRepository from './localChatRepository.js';
import {
  validateMessageCreate,
  validateMessageMutation,
  validateMessagePage,
  validateMessageTombstone,
  validateTurnResource,
  validateTurnRequest,
} from '../messageAuthority.js';
import {
  isSupportedSettingKey,
  SQLITE_MAX_INTEGER,
  validateSettingCandidate,
  validateSettingList,
  validateSettingRecord,
} from '../settingsState.js';

const CONTRACT_ERROR = Object.freeze({ ok: false, kind: 'contract_error', retryable: false });
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[1-8][0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/i;

function isObject(value) {
  return value !== null && typeof value === 'object' && !Array.isArray(value);
}

function hasOnlyKeys(value, allowed) {
  return Object.keys(value).every((key) => allowed.has(key));
}

function validateSessionList(data) {
  if (!isObject(data) || !hasOnlyKeys(data, new Set(['items', 'default_session_id']))) return null;
  if (!UUID_PATTERN.test(data.default_session_id) || !Array.isArray(data.items)) return null;
  const allowed = new Set([
    'id', 'kind', 'title', 'created_at_ms', 'updated_at_ms',
    'last_message_at_ms', 'archived_at_ms',
  ]);
  const items = data.items.map((item) => {
    if (!isObject(item) || !hasOnlyKeys(item, allowed) || !UUID_PATTERN.test(item.id)) return null;
    if (typeof item.kind !== 'string' || typeof item.title !== 'string') return null;
    if (!Number.isSafeInteger(item.created_at_ms) || !Number.isSafeInteger(item.updated_at_ms)) return null;
    if (item.updated_at_ms < item.created_at_ms) return null;
    for (const key of ['last_message_at_ms', 'archived_at_ms']) {
      if (item[key] !== null && !Number.isSafeInteger(item[key])) return null;
    }
    return {
      id: item.id,
      kind: item.kind,
      title: item.title,
      createdAt: item.created_at_ms,
      updatedAt: item.updated_at_ms,
      lastMessageAt: item.last_message_at_ms,
      archivedAt: item.archived_at_ms,
    };
  });
  if (items.some((item) => item === null) || !items.some((item) => item.id === data.default_session_id)) return null;
  return { defaultSessionId: data.default_session_id, items };
}

function classifyFailure(status, body) {
  if (
    !isObject(body)
    || body.ok !== false
    || body.data !== null
    || !isObject(body.error)
    || !hasOnlyKeys(body.error, new Set(['code', 'message']))
    || typeof body.error.code !== 'string'
    || typeof body.error.message !== 'string'
  ) {
    return { ...CONTRACT_ERROR, status, code: 'INVALID_RESPONSE' };
  }
  const code = body.error.code;
  if (status === 409 && ['SETTING_VERSION_CONFLICT', 'MESSAGE_VERSION_CONFLICT'].includes(code)) {
    return { ok: false, kind: 'version_conflict', retryable: false, status, code };
  }
  if (status === 404 && code === 'TURN_NOT_FOUND') {
    return { ok: false, kind: 'turn_not_found', retryable: true, status, code };
  }
  if (status === 503) {
    return { ok: false, kind: 'temporarily_unavailable', retryable: true, status, code: code || 'DATASTORE_UNAVAILABLE' };
  }
  if (status === 404 && code === 'SESSION_NOT_FOUND') {
    return { ok: false, kind: 'session_unavailable', retryable: true, status, code };
  }
  if (status === 400 || status === 422) {
    return { ok: false, kind: 'contract_error', retryable: false, status, code: code || 'VALIDATION_ERROR' };
  }
  if (status === 409) {
    return { ok: false, kind: 'conflict', retryable: false, status, code };
  }
  if (status === 404) {
    return { ok: false, kind: 'not_found', retryable: false, status, code };
  }
  return { ...CONTRACT_ERROR, status, code: code || 'UNEXPECTED_RESPONSE' };
}

async function requestJson(transport, path, options) {
  let response;
  try {
    response = await transport(path, options);
  } catch {
    return { ok: false, kind: 'temporarily_unavailable', retryable: true, code: 'NETWORK_UNAVAILABLE' };
  }

  let body;
  const contentType = response.headers?.get?.('content-type') ?? '';
  if (!contentType.toLowerCase().includes('application/json')) {
    return { ...CONTRACT_ERROR, status: response.status, code: 'INVALID_RESPONSE' };
  }
  try {
    body = await response.json();
  } catch {
    return { ...CONTRACT_ERROR, status: response.status, code: 'INVALID_RESPONSE' };
  }

  if (!response.ok) return classifyFailure(response.status, body);
  if (!isObject(body) || body.ok !== true || !isObject(body.data) || body.error !== null) {
    return { ...CONTRACT_ERROR, status: response.status, code: 'INVALID_RESPONSE' };
  }
  return { ok: true, status: response.status, data: body.data };
}

export function createChatRepository({
  transport = (path, options) => fetch(path, options),
  browserRepository = localChatRepository,
} = {}) {
  let sessionId = '';

  function requireSession() {
    if (sessionId) return null;
    return { ok: false, kind: 'session_unavailable', retryable: true, code: 'SESSION_NOT_INITIALIZED' };
  }

  async function initializeSession() {
    sessionId = '';
    const result = await requestJson(transport, '/api/sessions', { method: 'GET' });
    if (!result.ok) return result;
    if (result.status !== 200) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    const sessions = validateSessionList(result.data);
    if (!sessions) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    sessionId = sessions.defaultSessionId;
    return { ok: true, sessionId, sessions: sessions.items };
  }

  async function loadSettings() {
    const missingSession = requireSession();
    if (missingSession) return missingSession;
    const result = await requestJson(transport, `/api/sessions/${encodeURIComponent(sessionId)}/settings`, { method: 'GET' });
    if (!result.ok) return result;
    if (result.status !== 200) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    const settings = validateSettingList(result.data.items);
    if (!settings) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    return { ok: true, sessionId, settings };
  }

  return {
    loadDraft: (...args) => browserRepository.loadDraft(...args),
    saveDraft: (...args) => browserRepository.saveDraft(...args),
    loadLegacyRecords: (...args) => browserRepository.loadLegacyRecords(...args),
    loadTurnRecovery: (...args) => browserRepository.loadTurnRecovery(...args),
    saveTurnRecovery: (...args) => browserRepository.saveTurnRecovery(...args),
    clearTurnRecovery: (...args) => browserRepository.clearTurnRecovery(...args),
    loadBackgroundOverlay: (...args) => browserRepository.loadBackgroundOverlay(...args),
    saveBackgroundOverlay: (...args) => browserRepository.saveBackgroundOverlay(...args),

    initializeSession,

    async initialize() {
      const initialized = await initializeSession();
      if (!initialized.ok) return initialized;
      return loadSettings();
    },

    loadSettings,

    async saveSetting(key, value, expectedVersion) {
      const missingSession = requireSession();
      if (missingSession) return missingSession;
      if (!isSupportedSettingKey(key)) return { ...CONTRACT_ERROR, code: 'SETTING_KEY_NOT_SUPPORTED' };
      if (!validateSettingCandidate(key, value)) return { ...CONTRACT_ERROR, code: 'INVALID_SETTING_VALUE' };
      if (!Number.isSafeInteger(expectedVersion) || expectedVersion < 0 || expectedVersion > SQLITE_MAX_INTEGER) {
        return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      }

      const result = await requestJson(
        transport,
        `/api/sessions/${encodeURIComponent(sessionId)}/settings/${encodeURIComponent(key)}`,
        {
          method: 'PATCH',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({ value, expected_version: expectedVersion }),
        },
      );
      if (!result.ok) return result;
      if (result.status !== 200) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      if (typeof result.data.changed !== 'boolean') {
        return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      }
      const setting = validateSettingRecord(result.data.setting, key);
      if (!setting) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      return { ok: true, setting, changed: result.data.changed };
    },

    async loadMessagePage({ cursor = null, limit = 50 } = {}) {
      const missingSession = requireSession();
      if (missingSession) return missingSession;
      if (!Number.isSafeInteger(limit) || limit < 1 || limit > 100) return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      if (cursor !== null && typeof cursor !== 'string') return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      const query = new URLSearchParams({ limit: String(limit) });
      if (cursor) query.set('cursor', cursor);
      const result = await requestJson(
        transport,
        `/api/sessions/${encodeURIComponent(sessionId)}/messages?${query}`,
        { method: 'GET' },
      );
      if (!result.ok) return result;
      if (result.status !== 200) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      const page = validateMessagePage(result.data);
      if (!page || page.items.some((message) => message.sessionId !== sessionId)) {
        return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      }
      return { ok: true, ...page };
    },

    async searchMessages({ query: candidate, cursor = null, limit = 50 }) {
      const missingSession = requireSession();
      if (missingSession) return missingSession;
      if (typeof candidate !== 'string' || !candidate.trim() || candidate.length > 256) {
        return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      }
      if (!Number.isSafeInteger(limit) || limit < 1 || limit > 100) return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      if (cursor !== null && typeof cursor !== 'string') return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      const query = new URLSearchParams({ query: candidate, limit: String(limit) });
      if (cursor) query.set('cursor', cursor);
      const result = await requestJson(
        transport,
        `/api/sessions/${encodeURIComponent(sessionId)}/messages/search?${query}`,
        { method: 'GET' },
      );
      if (!result.ok) return result;
      if (result.status !== 200) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      const page = validateMessagePage(result.data);
      if (!page || page.items.some((message) => message.sessionId !== sessionId)) {
        return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      }
      return { ok: true, ...page };
    },

    async createTurn(payload) {
      const missingSession = requireSession();
      if (missingSession) return missingSession;
      const canonicalPayload = validateTurnRequest(payload);
      if (!canonicalPayload) return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      const result = await requestJson(transport, `/api/sessions/${encodeURIComponent(sessionId)}/turns`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(canonicalPayload),
      });
      if (!result.ok) return result;
      if (![200, 201, 202].includes(result.status)) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      const resource = validateTurnResource(result.data);
      if (!resource) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      if (
        resource.turn.sessionId !== sessionId
        || resource.turn.clientTurnId !== canonicalPayload.client_turn_id
        || resource.turn.kind !== canonicalPayload.kind
        || resource.moriMessages.length !== canonicalPayload.mori_messages.length
        || resource.moriMessages.some((message, index) => (
          message.clientId !== canonicalPayload.mori_messages[index].client_id
        ))
      ) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      if ((result.status === 202) !== (resource.turn.status === 'pending')) {
        return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      }
      return { ok: true, status: result.status, resource };
    },

    async getTurn(clientTurnId) {
      return turnAction('GET', clientTurnId);
    },

    async retryTurn(clientTurnId, expectedAttemptNo) {
      return turnAction('POST', clientTurnId, 'retry', expectedAttemptNo);
    },

    async cancelTurn(clientTurnId, expectedAttemptNo) {
      return turnAction('POST', clientTurnId, 'cancel', expectedAttemptNo);
    },

    async createNudge({ clientId, content, metadata = {} }) {
      const missingSession = requireSession();
      if (missingSession) return missingSession;
      const result = await requestJson(transport, `/api/sessions/${encodeURIComponent(sessionId)}/messages`, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ client_id: clientId, type: 'nudge', content, reply_to_id: null, group_id: null, metadata }),
      });
      if (!result.ok) return result;
      if (![200, 201].includes(result.status)) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      const data = validateMessageCreate(result.data);
      if (
        !data
        || data.message.sessionId !== sessionId
        || data.message.clientId !== clientId
        || data.message.originalRole !== 'mori'
        || data.message.originalType !== 'nudge'
        || data.message.turnId !== null
        || (result.status === 200) !== data.replayed
      ) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      return { ok: true, status: result.status, ...data };
    },

    async setFavorite(messageId, isFavorite, expectedVersion) {
      const result = await mutateMessage('PATCH', messageId, 'favorite', { is_favorite: isFavorite, expected_version: expectedVersion });
      if (!result.ok) return result;
      if (result.message.id !== messageId || result.message.sessionId !== sessionId || result.message.isFavorite !== isFavorite) {
        return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      }
      return result;
    },

    async recallMessage(messageId, expectedVersion) {
      const result = await mutateMessage('POST', messageId, 'recall', { expected_version: expectedVersion });
      if (!result.ok) return result;
      if (
        result.message.id !== messageId
        || result.message.sessionId !== sessionId
        || result.message.status !== 'recalled'
      ) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      return result;
    },

    async deleteMessage(messageId) {
      const missingSession = requireSession();
      if (missingSession) return missingSession;
      if (!UUID_PATTERN.test(messageId)) return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      const result = await requestJson(
        transport,
        `/api/sessions/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(messageId)}`,
        { method: 'DELETE' },
      );
      if (!result.ok) return result;
      if (result.status !== 200) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      const tombstone = validateMessageTombstone(result.data);
      if (!tombstone || tombstone.id !== messageId || tombstone.sessionId !== sessionId) {
        return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
      }
      return { ok: true, tombstone };
    },
  };

  async function turnAction(method, clientTurnId, action = '', expectedAttemptNo = null) {
    const missingSession = requireSession();
    if (missingSession) return missingSession;
    if (!UUID_PATTERN.test(clientTurnId)) return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
    const suffix = action ? `/${action}` : '';
    const options = { method };
    if (method === 'POST') {
      if (!Number.isSafeInteger(expectedAttemptNo) || expectedAttemptNo < 1) return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
      options.headers = { 'Content-Type': 'application/json' };
      options.body = JSON.stringify({ expected_attempt_no: expectedAttemptNo });
    }
    const result = await requestJson(
      transport,
      `/api/sessions/${encodeURIComponent(sessionId)}/turns/${encodeURIComponent(clientTurnId)}${suffix}`,
      options,
    );
    if (!result.ok) return result;
    const acceptedStatuses = action === 'retry' ? [200, 202] : [200];
    if (!acceptedStatuses.includes(result.status)) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    const resource = validateTurnResource(result.data);
    if (!resource) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    if (resource.turn.sessionId !== sessionId || resource.turn.clientTurnId !== clientTurnId) {
      return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    }
    if (action === 'retry' && (result.status === 202) !== (resource.turn.status === 'pending')) {
      return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    }
    if (
      action === 'cancel'
      && (resource.turn.status !== 'canceled' || resource.turn.attemptNo !== expectedAttemptNo)
    ) {
      return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    }
    return { ok: true, status: result.status, resource };
  }

  async function mutateMessage(method, messageId, action, payload) {
    const missingSession = requireSession();
    if (missingSession) return missingSession;
    if (!UUID_PATTERN.test(messageId)) return { ...CONTRACT_ERROR, code: 'VALIDATION_ERROR' };
    const result = await requestJson(
      transport,
      `/api/sessions/${encodeURIComponent(sessionId)}/messages/${encodeURIComponent(messageId)}/${action}`,
      {
        method,
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(payload),
      },
    );
    if (!result.ok) return result;
    if (result.status !== 200) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    const data = validateMessageMutation(result.data);
    return data ? { ok: true, status: result.status, ...data } : { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
  }
}

const chatRepository = createChatRepository();

export default chatRepository;
