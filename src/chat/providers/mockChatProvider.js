import { createMockReplyMessages } from '../mockChatService.js';

const mockChatProvider = {
  createReplyMessages: createMockReplyMessages,
};

export default mockChatProvider;
