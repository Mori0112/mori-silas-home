import { DEFAULT_CHAT_SETTINGS } from './chatTypes.js';

export const SQLITE_MAX_INTEGER = 9_223_372_036_854_775_807;

export const SYNC_SETTING_DEFINITIONS = Object.freeze([
  { key: 'remark', kind: 'string', maxLength: 64, strip: true },
  { key: 'backgroundId', kind: 'string', values: ['default', 'linen', 'paper', 'warm'] },
  { key: 'nudgeSuffix', kind: 'string', maxLength: 64, strip: true },
  { key: 'muted', kind: 'boolean' },
  { key: 'aiStatus', kind: 'string', values: ['在家', '出门', '忙碌', '睡觉', '看书', '听歌', '运动', '发呆', '心情不错', '有点烦', '想你', '勿扰'] },
  { key: 'userStatus', kind: 'string', values: ['在家', '忙碌', '休息中', '想安静', '心情不错', '自定义'] },
  { key: 'userCustomStatus', kind: 'string', maxLength: 64, strip: true },
]);

export const SYNC_SETTING_KEYS = Object.freeze(SYNC_SETTING_DEFINITIONS.map(({ key }) => key));

const DEFINITION_BY_KEY = new Map(SYNC_SETTING_DEFINITIONS.map((definition) => [definition.key, definition]));
const BOUNDARY_WHITE_SPACE_PATTERN = /^\p{White_Space}+|\p{White_Space}+$/gu;

function isValidInteger(value) {
  return Number.isSafeInteger(value) && value >= 0 && value <= SQLITE_MAX_INTEGER;
}

export function isSupportedSettingKey(key) {
  return DEFINITION_BY_KEY.has(key);
}

export function normalizeSettingString(value) {
  return value.replace(BOUNDARY_WHITE_SPACE_PATTERN, '');
}

export function validateSettingCandidate(key, value) {
  const definition = DEFINITION_BY_KEY.get(key);
  if (!definition) return false;
  if (definition.kind === 'boolean') return typeof value === 'boolean';
  if (typeof value !== 'string') return false;
  if (/[\p{Cc}\p{Zl}\p{Zp}]/u.test(value)) return false;
  const normalized = definition.strip ? normalizeSettingString(value) : value;
  if (definition.values && !definition.values.includes(normalized)) return false;
  return definition.maxLength === undefined || [...normalized].length <= definition.maxLength;
}

export function validateSettingRecord(record, expectedKey) {
  if (!record || Array.isArray(record) || typeof record !== 'object') return null;
  if (record.key !== expectedKey) return null;

  const definition = DEFINITION_BY_KEY.get(expectedKey);
  if (!definition) return null;
  if (!validateSettingCandidate(expectedKey, record.value)) return null;
  if (definition.strip && record.value !== normalizeSettingString(record.value)) return null;
  if (!isValidInteger(record.version)) return null;
  if (record.updated_at_ms !== null && !isValidInteger(record.updated_at_ms)) return null;
  if (typeof record.persisted !== 'boolean') return null;
  if (record.version === 0 && (record.updated_at_ms !== null || record.persisted)) return null;
  if (record.version > 0 && (record.updated_at_ms === null || !record.persisted)) return null;

  return {
    key: record.key,
    value: record.value,
    version: record.version,
    updated_at_ms: record.updated_at_ms,
    persisted: record.persisted,
  };
}

export function validateSettingList(items) {
  if (!Array.isArray(items) || items.length !== SYNC_SETTING_KEYS.length) return null;

  const records = [];
  for (let index = 0; index < SYNC_SETTING_KEYS.length; index += 1) {
    const record = validateSettingRecord(items[index], SYNC_SETTING_KEYS[index]);
    if (!record) return null;
    records.push(record);
  }
  return records;
}

export function mergeConfirmedSettings(current, incoming) {
  const next = { ...current };
  for (const record of incoming) {
    const previous = next[record.key];
    if (!previous || record.version >= previous.version) {
      next[record.key] = record;
    }
  }
  return next;
}

export function settingValues(confirmed) {
  const values = { ...DEFAULT_CHAT_SETTINGS };
  for (const key of SYNC_SETTING_KEYS) {
    if (confirmed[key]) values[key] = confirmed[key].value;
  }
  return values;
}

export async function saveCustomStatusSequence(value, saveSetting) {
  const customResult = await saveSetting('userCustomStatus', value);
  if (!customResult.ok) {
    return { ok: false, failedKey: 'userCustomStatus', result: customResult };
  }

  const statusResult = await saveSetting('userStatus', '自定义');
  if (!statusResult.ok) {
    return { ok: false, failedKey: 'userStatus', result: statusResult };
  }

  return { ok: true, customResult, statusResult };
}

export async function retryCustomStatusSequence(failedKey, candidate, saveSetting) {
  if (failedKey === 'userCustomStatus' && candidate !== undefined) {
    return saveCustomStatusSequence(candidate, saveSetting);
  }
  if (failedKey === 'userStatus') {
    const statusResult = await saveSetting('userStatus', '自定义');
    if (!statusResult.ok) {
      return { ok: false, failedKey: 'userStatus', result: statusResult };
    }
    return { ok: true, statusResult };
  }
  return { ok: false, kind: 'not_retryable' };
}

export function saveSelectedUserStatus(value, saveSetting) {
  if (value === '自定义') return Promise.resolve({ ok: true, kind: 'edit_custom' });
  return saveSetting('userStatus', value);
}

export function clearUserStatus(saveSetting) {
  return saveSetting('userStatus', '在家');
}

export async function selectUserStatusFromEditor(value, selectUserStatus, setEditingCustomStatus) {
  const result = await selectUserStatus(value);
  if (result?.kind === 'edit_custom') {
    setEditingCustomStatus(true);
  } else if (result?.ok === true) {
    setEditingCustomStatus(false);
  }
  return result;
}

export async function clearUserStatusFromEditor(clearCurrentUserStatus, setEditingCustomStatus) {
  const result = await clearCurrentUserStatus();
  if (result?.ok === true) setEditingCustomStatus(false);
  return result;
}

export function createPerKeySaveLock() {
  const lockedKeys = new Set();
  return {
    acquire(key) {
      if (lockedKeys.has(key)) return false;
      lockedKeys.add(key);
      return true;
    },
    release(key) {
      lockedKeys.delete(key);
    },
    isLocked(key) {
      return lockedKeys.has(key);
    },
  };
}

export function isSettingsEntryDisabled(settingsReady, target) {
  return settingsReady !== true && target !== 'search' && target !== 'background';
}

export function settingErrorMessage(kind) {
  if (kind === 'version_conflict') return '设置已在其他位置更新，请重新修改';
  if (kind === 'temporarily_unavailable' || kind === 'session_unavailable') return '设置保存失败，请重试';
  return '设置值无效，未保存';
}
