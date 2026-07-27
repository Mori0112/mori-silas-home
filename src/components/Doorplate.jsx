import { APP_CONFIG } from '../config/appConfig.js';
import { getWeatherSnapshot } from '../services/weatherService.js';

export default function Doorplate() {
  const weather = getWeatherSnapshot();
  const current = APP_CONFIG.defaultEnvironment;

  return (
    <section className="doorplate-area" aria-label="门牌与当前环境">
      <p className="doorplate-date">
        {current.dateText} · {current.weekday} · {current.timePeriod}
      </p>
      <div className="doorplate">
        <span className="doorplate-mark" aria-hidden="true" />
        <h1>{APP_CONFIG.doorplateName}</h1>
        <span className="doorplate-mark" aria-hidden="true" />
      </div>
      <p className="doorplate-weather">
        {weather.temperature}°C&nbsp;&nbsp; {weather.condition}&nbsp;&nbsp; {weather.minTemperature}～{weather.maxTemperature}°C
      </p>
    </section>
  );
}
