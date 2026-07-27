import { useMemo, useState } from 'react';
import Doorplate from './Doorplate.jsx';
import { APP_CONFIG } from '../config/appConfig.js';
import { welcomeMessages } from '../data/welcomeMessages.js';
import { getBeijingDateParts } from '../utils/beijingTime.js';
import { getLastWelcome, rememberDoorForToday, setLastWelcome } from '../utils/storage.js';
import { sha256Hex } from '../utils/password.js';

function pickWelcomeMessage(periodKey) {
  const pool = [...welcomeMessages.common, ...(welcomeMessages[periodKey] ?? [])];
  const last = getLastWelcome(APP_CONFIG.storageKeys.lastWelcome);
  const candidates = pool.length > 1 ? pool.filter((message) => message !== last) : pool;
  const message = candidates[Math.floor(Math.random() * candidates.length)] ?? pool[0];
  setLastWelcome(APP_CONFIG.storageKeys.lastWelcome, message);
  return message;
}

export default function WelcomeGate({ onDoorOpened }) {
  const environment = useMemo(() => getBeijingDateParts(), []);
  const welcome = useMemo(() => pickWelcomeMessage(environment.messagePeriodKey), [environment.messagePeriodKey]);
  const [password, setPassword] = useState('');
  const [rememberToday, setRememberToday] = useState(false);
  const [error, setError] = useState('');
  const [isChecking, setIsChecking] = useState(false);

  const handleSubmit = async (event) => {
    event.preventDefault();
    setError('');
    setIsChecking(true);

    const digest = await sha256Hex(password.trim());
    if (digest !== APP_CONFIG.doorPasswordHash) {
      setIsChecking(false);
      setError('门还没认出这个暗号。');
      return;
    }

    if (rememberToday) {
      rememberDoorForToday(APP_CONFIG.storageKeys.doorPass);
    }

    onDoorOpened();
  };

  return (
    <div className="gate-page">
      <Doorplate environment={environment} />

      <section className="welcome-panel" aria-label="进门">
        <p className="welcome-message">{welcome}</p>
        <form className="door-form" onSubmit={handleSubmit}>
          <label className="password-label" htmlFor="door-password">
            暗号
          </label>
          <input
            id="door-password"
            className="password-input"
            type="password"
            value={password}
            autoComplete="current-password"
            placeholder="轻轻敲门"
            onChange={(event) => setPassword(event.target.value)}
            aria-describedby={error ? 'door-error' : undefined}
          />
          <label className="remember-row">
            <input
              type="checkbox"
              checked={rememberToday}
              onChange={(event) => setRememberToday(event.target.checked)}
            />
            <span>{APP_CONFIG.rememberLabel}</span>
          </label>
          {error && (
            <p id="door-error" className="door-error" role="alert">
              {error}
            </p>
          )}
          <button className="open-door-button" type="submit" disabled={isChecking}>
            {isChecking ? '听一听...' : '开门'}
          </button>
        </form>
      </section>
    </div>
  );
}
