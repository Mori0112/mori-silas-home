import { CHAT_ROLES, MESSAGE_STATUS, MESSAGE_TYPES, createId } from './chatTypes.js';

export function fileToMessage(file) {
  return new Promise((resolve) => {
    const type = file.type.startsWith('image/')
      ? MESSAGE_TYPES.IMAGE
      : file.type.startsWith('video/')
        ? MESSAGE_TYPES.VIDEO
        : MESSAGE_TYPES.FILE;

    const baseMessage = {
      id: createId(type),
      role: CHAT_ROLES.MORI,
      type,
      content: file.name,
      createdAt: Date.now(),
      status: MESSAGE_STATUS.SENT,
      fileName: file.name,
      fileSize: file.size,
      fileType: file.type || 'unknown',
      pendingModelSubmission: true,
    };

    if (type === MESSAGE_TYPES.FILE) {
      resolve(baseMessage);
      return;
    }

    const reader = new FileReader();
    reader.onload = () => resolve({ ...baseMessage, mediaUrl: reader.result });
    reader.onerror = () => resolve(baseMessage);
    reader.readAsDataURL(file);
  });
}

export function formatFileSize(size = 0) {
  if (size < 1024) return `${size} B`;
  if (size < 1024 * 1024) return `${(size / 1024).toFixed(1)} KB`;
  return `${(size / 1024 / 1024).toFixed(1)} MB`;
}
