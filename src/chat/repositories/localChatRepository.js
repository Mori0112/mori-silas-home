import {
  clearTurnRecovery,
  loadBackgroundOverlay,
  loadDraft,
  loadLegacyRecords,
  loadTurnRecovery,
  saveBackgroundOverlay,
  saveDraft,
  saveTurnRecovery,
} from '../chatStorage.js';

const localChatRepository = {
  loadBackgroundOverlay,
  saveBackgroundOverlay,
  loadDraft,
  saveDraft,
  loadLegacyRecords,
  loadTurnRecovery,
  saveTurnRecovery,
  clearTurnRecovery,
};

export default localChatRepository;
