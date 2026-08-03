import localChatRepository from './localChatRepository.js';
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

function classifyFailure(status, body) {
  const code = isObject(body?.error) && typeof body.error.code === 'string' ? body.error.code : '';
  if (status === 409 && code === 'SETTING_VERSION_CONFLICT') {
    return { ok: false, kind: 'version_conflict', retryable: false, status, code };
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

  async function loadSettings() {
    if (!sessionId) {
      return { ok: false, kind: 'session_unavailable', retryable: true, code: 'SESSION_NOT_INITIALIZED' };
    }
    const result = await requestJson(transport, `/api/sessions/${encodeURIComponent(sessionId)}/settings`, { method: 'GET' });
    if (!result.ok) return result;
    if (result.status !== 200) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    const settings = validateSettingList(result.data.items);
    if (!settings) return { ...CONTRACT_ERROR, status: result.status, code: 'INVALID_RESPONSE' };
    return { ok: true, sessionId, settings };
  }

  return {
    loadMessages: (...args) => browserRepository.loadMessages(...args),
    saveMessages: (...args) => browserRepository.saveMessages(...args),
    loadDraft: (...args) => browserRepository.loadDraft(...args),
    saveDraft: (...args) => browserRepository.saveDraft(...args),
    loadGeneration: (...args) => browserRepository.loadGeneration(...args),
    saveGeneration: (...args) => browserRepository.saveGeneration(...args),
    clearGeneration: (...args) => browserRepository.clearGeneration(...args),
    loadBackgroundOverlay: (...args) => browserRepository.loadBackgroundOverlay(...args),
    saveBackgroundOverlay: (...args) => browserRepository.saveBackgroundOverlay(...args),

    async initialize() {
      sessionId = '';
      const sessionsResult = await requestJson(transport, '/api/sessions', { method: 'GET' });
      if (!sessionsResult.ok) return sessionsResult;
      if (sessionsResult.status !== 200) return { ...CONTRACT_ERROR, status: sessionsResult.status, code: 'INVALID_RESPONSE' };
      if (
        typeof sessionsResult.data.default_session_id !== 'string'
        || !UUID_PATTERN.test(sessionsResult.data.default_session_id)
      ) {
        return { ...CONTRACT_ERROR, status: sessionsResult.status, code: 'INVALID_RESPONSE' };
      }
      sessionId = sessionsResult.data.default_session_id;
      return loadSettings();
    },

    loadSettings,

    async saveSetting(key, value, expectedVersion) {
      if (!sessionId) {
        return { ok: false, kind: 'session_unavailable', retryable: true, code: 'SESSION_NOT_INITIALIZED' };
      }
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
  };
}

const chatRepository = createChatRepository();

export default chatRepository;
