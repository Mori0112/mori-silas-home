const DATE_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  month: 'numeric',
  day: 'numeric',
});

const DATE_KEY_FORMATTER = new Intl.DateTimeFormat('en-CA', {
  timeZone: 'Asia/Shanghai',
  year: 'numeric',
  month: '2-digit',
  day: '2-digit',
});

const TIME_FORMATTER = new Intl.DateTimeFormat('zh-CN', {
  timeZone: 'Asia/Shanghai',
  hour: '2-digit',
  minute: '2-digit',
  hour12: false,
});

function dateKey(timestamp) {
  return DATE_KEY_FORMATTER.format(new Date(timestamp));
}

export function formatMessageTime(timestamp) {
  return TIME_FORMATTER.format(new Date(timestamp));
}

export function formatDateDivider(timestamp, now = Date.now()) {
  const current = dateKey(timestamp);
  const today = dateKey(now);
  const yesterday = dateKey(now - 24 * 60 * 60 * 1000);

  if (current === today) return '今天';
  if (current === yesterday) return '昨天';
  return DATE_FORMATTER.format(new Date(timestamp));
}

export function shouldShowTime(previousMessage, message) {
  if (!previousMessage) return true;
  if (dateKey(previousMessage.createdAt) !== dateKey(message.createdAt)) return true;
  return message.createdAt - previousMessage.createdAt > 2 * 60 * 1000;
}

export function shouldShowDate(previousMessage, message) {
  if (!previousMessage) return true;
  return dateKey(previousMessage.createdAt) !== dateKey(message.createdAt);
}
