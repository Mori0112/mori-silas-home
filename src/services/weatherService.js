import { APP_CONFIG } from '../config/appConfig.js';

export function getWeatherSnapshot() {
  return {
    ...APP_CONFIG.defaultEnvironment.weather,
    source: 'static-placeholder',
  };
}
