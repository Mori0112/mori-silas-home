export const CHAT_ROLES = {
  MORI: 'mori',
  SILAS: 'silas',
  SYSTEM: 'system',
};

export const MESSAGE_TYPES = {
  TEXT: 'text',
  IMAGE: 'image',
  VIDEO: 'video',
  FILE: 'file',
  LINK: 'link',
  NUDGE: 'nudge',
  RECALL: 'recall',
  DATE_DIVIDER: 'date-divider',
};

export const MESSAGE_STATUS = {
  SENDING: 'sending',
  SENT: 'sent',
  FAILED: 'failed',
  RECALLED: 'recalled',
};

export const AI_STATUS_OPTIONS = ['在家', '出门', '忙碌', '睡觉', '看书', '听歌', '运动', '发呆', '心情不错', '有点烦', '想你', '勿扰'];

export const USER_STATUS_OPTIONS = ['在家', '忙碌', '休息中', '想安静', '心情不错', '自定义'];

export const BACKGROUND_PRESETS = [
  { id: 'default', name: '默认', className: 'chat-bg-default' },
  { id: 'linen', name: '亚麻', className: 'chat-bg-linen' },
  { id: 'paper', name: '信纸', className: 'chat-bg-paper' },
  { id: 'warm', name: '暖灯', className: 'chat-bg-warm' },
];

export const DEFAULT_AI_NAME = '沈砚';
export const DEFAULT_USER_NAME = '我';

export const DEFAULT_CHAT_SETTINGS = {
  remark: '',
  backgroundId: 'default',
  customBackground: '',
  nudgeSuffix: '',
  muted: false,
  aiStatus: '在家',
  userStatus: '在家',
  userCustomStatus: '',
};

export function createId(prefix = 'msg') {
  return `${prefix}-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 8)}`;
}
