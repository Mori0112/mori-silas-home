import { useEffect, useState } from 'react';
import { getBeijingDateParts } from '../utils/beijingTime.js';

export default function SystemStatusBar() {
  const [time, setTime] = useState(() => getBeijingDateParts().timeText);

  useEffect(() => {
    const update = () => setTime(getBeijingDateParts().timeText);
    update();
    const timer = window.setInterval(update, 30 * 1000);

    return () => window.clearInterval(timer);
  }, []);

  return (
    <header className="status-bar" aria-label="系统状态">
      <time className="status-time">{time}</time>
      <div className="status-icons" aria-hidden="true">
        <span className="signal-icon">
          <i />
          <i />
          <i />
          <i />
        </span>
        <span className="wifi-icon" />
        <span className="battery-icon">
          <span />
        </span>
      </div>
    </header>
  );
}
