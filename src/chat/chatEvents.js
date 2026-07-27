import { CHAT_ROLES, MESSAGE_STATUS, MESSAGE_TYPES, createId } from './chatTypes.js';

export function createNudgeMessage({ from, to, suffix = '', aiName = '沈砚' }) {
  const fromLabel = from === 'silas' ? aiName : '我';
  const toLabel = to === 'silas' ? aiName : to;
  const spacer = suffix ? ' ' : '';

  return {
    id: createId('nudge'),
    role: CHAT_ROLES.SYSTEM,
    type: MESSAGE_TYPES.NUDGE,
    content: `${fromLabel} 拍了拍 ${toLabel}${spacer}${suffix}`.replace(/\s+/g, ' ').trim(),
    createdAt: Date.now(),
    status: MESSAGE_STATUS.SENT,
    nudge: { from, to, suffix },
  };
}
