import { APP_CONFIG } from '../config/appConfig.js';
import { getBeijingDateParts } from './beijingTime.js';
import { getWeatherSnapshot } from '../services/weatherService.js';

export function getCurrentEnvironmentContext() {
  const now = getBeijingDateParts();
  const weather = getWeatherSnapshot();

  return {
    timezone: APP_CONFIG.timezone,
    currentDate: `${now.year}-${String(now.month).padStart(2, '0')}-${String(now.day).padStart(2, '0')}`,
    currentTime: now.timeText,
    weekday: now.weekday,
    timePeriod: now.timePeriod,
    weather,
  };
}

export function formatEnvironmentForModel(context = getCurrentEnvironmentContext()) {
  const weather = context.weather;

  return [
    '[当前环境]',
    `当前北京时间：${context.currentDate} ${context.weekday} ${context.currentTime}，${context.timePeriod}。`,
    `用户设置的天气城市：${weather.city}。`,
    `当前天气：${weather.condition}，${weather.temperature}°C，今日最低${weather.minTemperature}°C，最高${weather.maxTemperature}°C。`,
    `天气数据更新时间：${weather.updatedAt}。`,
  ].join('\n');
}
