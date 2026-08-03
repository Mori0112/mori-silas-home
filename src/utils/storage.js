function safeReadResult(key) {
  try {
    const raw = window.localStorage.getItem(key);
    return raw === null ? { status: 'missing' } : { status: 'found', raw };
  } catch {
    return { status: 'unavailable' };
  }
}

function safeWrite(key, value) {
  try {
    window.localStorage.setItem(key, value);
  } catch {
    // The door still works if local storage is unavailable.
  }
}

function safeRemove(key) {
  try {
    window.localStorage.removeItem(key);
  } catch {
    // Ignore unavailable local storage.
  }
}

function beijingDateKey(date = new Date()) {
  const parts = Object.fromEntries(
    new Intl.DateTimeFormat('en-CA', {
      timeZone: 'Asia/Shanghai',
      year: 'numeric',
      month: '2-digit',
      day: '2-digit',
    })
      .formatToParts(date)
      .map((part) => [part.type, part.value]),
  );

  return `${parts.year}-${parts.month}-${parts.day}`;
}

export function readJson(key) {
  const result = readJsonResult(key);
  return result.status === 'valid' ? result.value : null;
}

export function readJsonResult(key) {
  const result = safeReadResult(key);
  if (result.status !== 'found') return result;

  try {
    return { status: 'valid', value: JSON.parse(result.raw) };
  } catch {
    return { status: 'corrupt' };
  }
}

export function writeJson(key, value) {
  safeWrite(key, JSON.stringify(value));
}

export function clearLegacyDoorPasses(currentKey) {
  ['mori-silas-door-pass', 'mori-silas-door-pass-v2', 'mori-silas-door-pass-v3', 'mori-silas-door-pass-v4'].forEach((key) => {
    if (key !== currentKey) {
      safeRemove(key);
    }
  });
}

export function isDoorRememberedToday(key, now = new Date()) {
  const saved = readJson(key);
  if (!saved) return false;

  const today = beijingDateKey(now);
  const savedDate = saved.schema === 'door-pass:v1' ? saved.validForDate : saved.date;
  const isValid = saved.opened === true && savedDate === today;

  if (!isValid) {
    safeRemove(key);
    return false;
  }

  return true;
}

export function rememberDoorForToday(key, now = new Date()) {
  writeJson(key, {
    schema: 'door-pass:v1',
    validForDate: beijingDateKey(now),
    opened: true,
    savedAt: Date.now(),
  });
}

export function getLastWelcome(key) {
  return readJson(key)?.message ?? null;
}

export function setLastWelcome(key, message) {
  writeJson(key, { message, savedAt: Date.now() });
}
