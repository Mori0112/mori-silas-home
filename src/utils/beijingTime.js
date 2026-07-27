import { APP_CONFIG } from '../config/appConfig.js';

const TIME_PERIODS = [
  { key: 'morning', label: '早晨', start: 6 * 60, end: 11 * 60 + 30 },
  { key: 'daytime', label: '白天', start: 11 * 60 + 31, end: 17 * 60 + 59 },
  { key: 'evening', label: '晚上', start: 18 * 60, end: 23 * 60 + 59 },
  { key: 'lateNight', label: '深夜', start: 0, end: 5 * 60 + 59 },
];

export function getBeijingDateParts(date = new Date()) {
  const formatter = new Intl.DateTimeFormat('zh-CN', {
    timeZone: APP_CONFIG.timezone,
    year: 'numeric',
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
    weekday: 'long',
  });

  const parts = Object.fromEntries(formatter.formatToParts(date).map((part) => [part.type, part.value]));
  const minutes = Number(parts.hour) * 60 + Number(parts.minute);
  const matchedPeriod = TIME_PERIODS.find((period) => minutes >= period.start && minutes <= period.end);

  return {
    year: Number(parts.year),
    month: Number(parts.month),
    day: Number(parts.day),
    hour: parts.hour,
    minute: parts.minute,
    timeText: `${parts.hour}:${parts.minute}`,
    dateText: `${Number(parts.month)}月${Number(parts.day)}日`,
    weekday: parts.weekday,
    timePeriod: matchedPeriod?.label ?? '白天',
    messagePeriodKey: matchedPeriod?.key ?? 'daytime',
  };
}
