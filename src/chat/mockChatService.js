import { CHAT_ROLES, MESSAGE_STATUS, MESSAGE_TYPES, createId } from './chatTypes.js';

const MOCK_REPLIES = [
  ['我在。', '刚才把灯调暗了一点，你可以慢慢说。'],
  ['嗯，我听见了。', '这几句先放在这里，等正式模型接入后，我会接着往下想。'],
  ['回来就好。', '今天这屋子先安静一点，留给你。'],
];

export function createMockReplyMessages() {
  const groupId = createId('reply');
  const selected = MOCK_REPLIES[Math.floor(Math.random() * MOCK_REPLIES.length)];

  return selected.map((content) => ({
    id: createId('silas'),
    role: CHAT_ROLES.SILAS,
    type: MESSAGE_TYPES.TEXT,
    content,
    createdAt: Date.now(),
    status: MESSAGE_STATUS.SENT,
    groupId,
    pendingModelSubmission: false,
  }));
}
