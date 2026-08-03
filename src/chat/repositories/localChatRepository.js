import {
  clearGeneration,
  loadBackgroundOverlay,
  loadDraft,
  loadGeneration,
  loadMessages,
  saveBackgroundOverlay,
  saveDraft,
  saveGeneration,
  saveMessages,
} from '../chatStorage.js';

const localChatRepository = {
  loadMessages,
  saveMessages,
  loadBackgroundOverlay,
  saveBackgroundOverlay,
  loadDraft,
  saveDraft,
  loadGeneration,
  saveGeneration,
  clearGeneration,
};

export default localChatRepository;
