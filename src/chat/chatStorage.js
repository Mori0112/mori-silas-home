import { readJson, writeJson } from '../utils/storage.js';
import { DEFAULT_CHAT_SETTINGS } from './chatTypes.js';

const KEYS = {
  messages: 'mori-silas-chat-messages-v1',
  settings: 'mori-silas-chat-settings-v1',
  draft: 'mori-silas-chat-draft-v1',
  generation: 'mori-silas-chat-generation-v1',
};

export function loadMessages() {
  const messages = readJson(KEYS.messages);
  return Array.isArray(messages) ? messages : [];
}

export function saveMessages(messages) {
  writeJson(KEYS.messages, messages);
}

export function loadChatSettings() {
  return {
    ...DEFAULT_CHAT_SETTINGS,
    ...(readJson(KEYS.settings) ?? {}),
  };
}

export function saveChatSettings(settings) {
  writeJson(KEYS.settings, {
    ...DEFAULT_CHAT_SETTINGS,
    ...settings,
  });
}

export function loadDraft() {
  return readJson(KEYS.draft)?.value ?? '';
}

export function saveDraft(value) {
  writeJson(KEYS.draft, { value, savedAt: Date.now() });
}

export function loadGeneration() {
  return readJson(KEYS.generation);
}

export function saveGeneration(generation) {
  writeJson(KEYS.generation, generation);
}

export function clearGeneration() {
  writeJson(KEYS.generation, null);
}
