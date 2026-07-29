import {
  clearGeneration,
  loadChatSettings,
  loadDraft,
  loadGeneration,
  loadMessages,
  saveChatSettings,
  saveDraft,
  saveGeneration,
  saveMessages,
} from '../chatStorage.js';

const localChatRepository = {
  loadMessages,
  saveMessages,
  loadSettings: loadChatSettings,
  saveSettings: saveChatSettings,
  loadDraft,
  saveDraft,
  loadGeneration,
  saveGeneration,
  clearGeneration,
};

export default localChatRepository;
