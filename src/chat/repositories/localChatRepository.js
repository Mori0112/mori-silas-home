import {
  loadChatSettings,
  loadDraft,
  loadMessages,
  saveChatSettings,
  saveDraft,
  saveMessages,
} from '../chatStorage.js';

const localChatRepository = {
  loadMessages,
  saveMessages,
  loadSettings: loadChatSettings,
  saveSettings: saveChatSettings,
  loadDraft,
  saveDraft,
};

export default localChatRepository;
