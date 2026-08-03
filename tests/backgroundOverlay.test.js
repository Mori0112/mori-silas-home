import test from 'node:test';
import assert from 'node:assert/strict';
import { loadBackgroundOverlay, saveBackgroundOverlay } from '../src/chat/chatStorage.js';

function installStorage(initial = {}, { throwOnRead = false } = {}) {
  const values = new Map(Object.entries(initial));
  global.window = {
    localStorage: {
      getItem(key) {
        if (throwOnRead) throw new Error('storage unavailable');
        return values.has(key) ? values.get(key) : null;
      },
      setItem(key, value) {
        values.set(key, value);
      },
      removeItem(key) {
        values.delete(key);
      },
    },
  };
  return values;
}

test('legacy compatibility reads only custom background and its enabled marker', () => {
  const oldSettings = {
    remark: '不得接管',
    backgroundId: 'custom',
    nudgeSuffix: '不得导入',
    muted: true,
    customBackground: 'data:image/png;base64,local-only',
  };
  installStorage({ 'mori-silas-chat-settings-v1': JSON.stringify(oldSettings) });

  assert.deepEqual(loadBackgroundOverlay(), {
    customBackground: 'data:image/png;base64,local-only',
    enabled: true,
  });
});

test('a dedicated overlay takes precedence over the legacy object', () => {
  installStorage({
    'mori-silas-chat-settings-v1': JSON.stringify({ backgroundId: 'custom', customBackground: 'old' }),
    'mori-silas-chat-background-overlay-v1': JSON.stringify({ enabled: false, customBackground: 'new' }),
  });
  assert.deepEqual(loadBackgroundOverlay(), { customBackground: 'new', enabled: false });
});

test('a corrupt dedicated overlay fails closed instead of reviving the legacy background', () => {
  const legacy = JSON.stringify({ backgroundId: 'custom', customBackground: 'must-not-return' });
  for (const dedicated of [
    '{broken',
    JSON.stringify([]),
    JSON.stringify('wrong-shape'),
    JSON.stringify({ enabled: true, customBackground: 42 }),
  ]) {
    const values = installStorage({
      'mori-silas-chat-settings-v1': legacy,
      'mori-silas-chat-background-overlay-v1': dedicated,
    });

    assert.deepEqual(loadBackgroundOverlay(), { customBackground: '', enabled: false });
    assert.equal(values.get('mori-silas-chat-background-overlay-v1'), dedicated);
    assert.equal(values.get('mori-silas-chat-settings-v1'), legacy);
  }
});

test('unavailable storage fails closed because dedicated-key absence cannot be proven', () => {
  installStorage({}, { throwOnRead: true });
  assert.deepEqual(loadBackgroundOverlay(), { customBackground: '', enabled: false });
});

test('saving a background writes only the dedicated overlay key', () => {
  const old = JSON.stringify({ remark: 'keep', backgroundId: 'custom', customBackground: 'old' });
  const values = installStorage({ 'mori-silas-chat-settings-v1': old });

  saveBackgroundOverlay({ customBackground: 'new', enabled: true });

  assert.equal(values.get('mori-silas-chat-settings-v1'), old);
  assert.deepEqual(JSON.parse(values.get('mori-silas-chat-background-overlay-v1')), {
    customBackground: 'new',
    enabled: true,
  });
});
