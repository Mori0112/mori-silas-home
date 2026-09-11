import { readJson, readJsonResult, writeJson } from '../utils/storage.js';
import { recoverInterruptedGeneration } from './generationRecovery.js';
import { validateTurnRecovery } from './messageAuthority.js';

const KEYS = {
  messages: 'mori-silas-chat-messages-v1',
  settings: 'mori-silas-chat-settings-v1',
  backgroundOverlay: 'mori-silas-chat-background-overlay-v1',
  draft: 'mori-silas-chat-draft-v1',
  generation: 'mori-silas-chat-generation-v1',
  turnRecovery: 'mori-silas-chat-turn-recovery-v1',
};

export function loadBackgroundOverlay() {
  const stored = readJsonResult(KEYS.backgroundOverlay);
  if (stored.status === 'valid') {
    const value = stored.value;
    if (
      !value
      || typeof value !== 'object'
      || Array.isArray(value)
      || typeof value.customBackground !== 'string'
      || typeof value.enabled !== 'boolean'
    ) {
      return { customBackground: '', enabled: false };
    }
    const customBackground = value.customBackground;
    return {
      customBackground,
      enabled: value.enabled && customBackground.length > 0,
    };
  }

  // A corrupt or unreadable dedicated key is authoritative evidence that the
  // migration already ran. Fail closed instead of reviving deprecated data.
  if (stored.status !== 'missing') return { customBackground: '', enabled: false };

  // Compatibility is deliberately limited to the old local background fields.
  // The seven synchronized values in this object are never read or imported here.
  const legacy = readJson(KEYS.settings);
  const customBackground = typeof legacy?.customBackground === 'string' ? legacy.customBackground : '';
  return {
    customBackground,
    enabled: legacy?.backgroundId === 'custom' && customBackground.length > 0,
  };
}

export function saveBackgroundOverlay(value) {
  const customBackground = typeof value?.customBackground === 'string' ? value.customBackground : '';
  writeJson(KEYS.backgroundOverlay, {
    customBackground,
    enabled: value?.enabled === true && customBackground.length > 0,
  });
}

export function loadDraft() {
  return readJson(KEYS.draft)?.value ?? '';
}

export function saveDraft(value) {
  writeJson(KEYS.draft, { value, savedAt: Date.now() });
}

function loadGeneration() {
  return readJson(KEYS.generation);
}

export function loadLegacyRecords() {
  const stored = readJsonResult(KEYS.messages);
  if (stored.status === 'missing') return { status: 'empty', messages: [] };
  if (stored.status !== 'valid' || !Array.isArray(stored.value)) {
    return { status: 'unreadable', messages: [] };
  }
  const messages = recoverInterruptedGeneration(stored.value, loadGeneration());
  return { status: 'ready', messages };
}

export function loadTurnRecovery() {
  return validateTurnRecovery(readJson(KEYS.turnRecovery));
}

export function saveTurnRecovery(recovery) {
  const validated = validateTurnRecovery(recovery);
  if (validated) writeJson(KEYS.turnRecovery, validated);
}

export function clearTurnRecovery() {
  writeJson(KEYS.turnRecovery, null);
}
