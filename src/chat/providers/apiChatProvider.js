import { CHAT_ROLES, MESSAGE_STATUS, MESSAGE_TYPES, createId } from '../chatTypes.js';

async function readReply(response) {
  if (!response.ok) {
    throw new Error(`Chat API returned HTTP ${response.status}.`);
  }

  const contentType = response.headers.get('content-type') ?? '';
  if (!contentType.toLowerCase().includes('application/json')) {
    throw new Error('Chat API did not return JSON.');
  }

  let data;
  try {
    data = await response.json();
  } catch (error) {
    throw new Error('Chat API returned invalid JSON.', { cause: error });
  }

  if (
    !data
    || Array.isArray(data)
    || typeof data !== 'object'
    || data.ok !== true
    || !data.data
    || Array.isArray(data.data)
    || typeof data.data !== 'object'
    || typeof data.data.reply !== 'string'
  ) {
    throw new Error('Chat API response must include data.reply as a string.');
  }

  return data.data.reply;
}

const apiChatProvider = {
  async createReplyMessages({ message, signal } = {}) {
    const response = await fetch('/api/chat', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
      },
      body: JSON.stringify({ message: typeof message === 'string' ? message : '' }),
      signal,
    });
    const reply = await readReply(response);
    const groupId = createId('reply');

    return [
      {
        id: createId('silas'),
        role: CHAT_ROLES.SILAS,
        type: MESSAGE_TYPES.TEXT,
        content: reply,
        createdAt: Date.now(),
        status: MESSAGE_STATUS.SENT,
        groupId,
        pendingModelSubmission: false,
      },
    ];
  },
};

export default apiChatProvider;
