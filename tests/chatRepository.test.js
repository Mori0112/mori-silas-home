import test from 'node:test';
import assert from 'node:assert/strict';
import { createChatRepository } from '../src/chat/repositories/chatRepository.js';
import { SYNC_SETTING_KEYS } from '../src/chat/settingsState.js';

const DEFAULT_VALUES = ['', 'default', '', false, '在家', '在家', ''];
const SESSION_ID = '123e4567-e89b-42d3-a456-426614174000';

function settingItems(overrides = {}) {
  return SYNC_SETTING_KEYS.map((key, index) => ({
    key,
    value: Object.hasOwn(overrides, key) ? overrides[key] : DEFAULT_VALUES[index],
    version: 0,
    updated_at_ms: null,
    persisted: false,
  }));
}

function jsonResponse(status, data) {
  return {
    ok: status >= 200 && status < 300,
    status,
    headers: { get: () => 'application/json; charset=utf-8' },
    async json() {
      return data;
    },
  };
}

function success(data) {
  return jsonResponse(200, { ok: true, data, error: null });
}

function browserRepositoryStub() {
  return {
    loadMessages: () => ['local-message'],
    saveMessages: () => {},
    loadDraft: () => 'draft',
    saveDraft: () => {},
    loadGeneration: () => ({ type: 'local-generation' }),
    saveGeneration: () => {},
    clearGeneration: () => {},
    loadBackgroundOverlay: () => ({ customBackground: '', enabled: false }),
    saveBackgroundOverlay: () => {},
  };
}

test('initialize strictly loads sessions before settings and never sends PATCH', async () => {
  const calls = [];
  const transport = async (path, options) => {
    calls.push([path, options]);
    if (path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
    return success({ items: settingItems() });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });

  const result = await repository.initialize();

  assert.equal(result.ok, true);
  assert.deepEqual(calls.map(([path]) => path), ['/api/sessions', `/api/sessions/${SESSION_ID}/settings`]);
  assert.deepEqual(calls.map(([, options]) => options.method), ['GET', 'GET']);
  assert.deepEqual(result.settings.map(({ key }) => key), SYNC_SETTING_KEYS);
});

test('a session failure does not request settings', async () => {
  const calls = [];
  const transport = async (path) => {
    calls.push(path);
    return jsonResponse(503, {
      ok: false,
      data: null,
      error: { code: 'DATASTORE_UNAVAILABLE', message: '暂时不可用' },
    });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });

  const result = await repository.initialize();

  assert.equal(result.kind, 'temporarily_unavailable');
  assert.deepEqual(calls, ['/api/sessions']);
});

test('an invalid default session id stops before the settings request', async () => {
  const calls = [];
  const transport = async (path) => {
    calls.push(path);
    return success({ default_session_id: 'not-a-session-id', items: [] });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });

  const result = await repository.initialize();

  assert.equal(result.kind, 'contract_error');
  assert.deepEqual(calls, ['/api/sessions']);
});

test('settings GET requires all seven keys in their fixed order', async () => {
  const transport = async (path) => {
    if (path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
    const reversed = settingItems().reverse();
    return success({ items: reversed });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });

  const result = await repository.initialize();

  assert.deepEqual(result, { ok: false, kind: 'contract_error', retryable: false, status: 200, code: 'INVALID_RESPONSE' });
});

test('settings GET strictly validates value, version, time and persistence types', async () => {
  for (const mutate of [
    (items) => { items[3].value = 'false'; },
    (items) => { items[0].version = -1; },
    (items) => { items[0].updated_at_ms = 'now'; },
    (items) => { items[0].persisted = 1; },
  ]) {
    const transport = async (path) => {
      if (path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
      const items = settingItems();
      mutate(items);
      return success({ items });
    };
    const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
    const result = await repository.initialize();
    assert.equal(result.kind, 'contract_error');
  }
});

test('settings GET preserves legal FEFF and ZWJ but rejects unnormalized ordinary boundary spaces', async () => {
  const legalTransport = async (path) => {
    if (path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
    return success({ items: settingItems({ remark: '\ufeff合法', userCustomStatus: '👩‍💻' }) });
  };
  const legalRepository = createChatRepository({ transport: legalTransport, browserRepository: browserRepositoryStub() });
  const legalResult = await legalRepository.initialize();

  assert.equal(legalResult.ok, true);
  assert.equal(legalResult.settings[0].value, '\ufeff合法');
  assert.equal(legalResult.settings[6].value, '👩‍💻');

  const spacedTransport = async (path) => {
    if (path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
    return success({ items: settingItems({ remark: ' 普通空格 ' }) });
  };
  const spacedRepository = createChatRepository({ transport: spacedTransport, browserRepository: browserRepositoryStub() });
  const spacedResult = await spacedRepository.initialize();
  assert.equal(spacedResult.kind, 'contract_error');
});

test('saveSetting sends the current expected version and adopts only the server result', async () => {
  const calls = [];
  const transport = async (path, options) => {
    calls.push([path, options]);
    if (path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
    if (options.method === 'GET') return success({ items: settingItems() });
    return success({
      changed: true,
      setting: {
        key: 'remark',
        value: '服务端规范值',
        version: 4,
        updated_at_ms: 123,
        persisted: true,
      },
    });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initialize();

  const result = await repository.saveSetting('remark', '  候选值  ', 3);
  const patch = calls.at(-1);

  assert.equal(result.ok, true);
  assert.equal(result.setting.value, '服务端规范值');
  assert.equal(patch[0], `/api/sessions/${SESSION_ID}/settings/remark`);
  assert.equal(patch[1].method, 'PATCH');
  assert.deepEqual(JSON.parse(patch[1].body), { value: '  候选值  ', expected_version: 3 });
});

test('PATCH preserves FEFF, ZWJ and ordinary boundary spaces for server normalization', async () => {
  const candidates = [
    ['\ufeff合法\ufeff', '\ufeff合法\ufeff'],
    ['👩‍💻', '👩‍💻'],
    ['  普通空格  ', '普通空格'],
  ];

  for (const [candidate, canonical] of candidates) {
    const calls = [];
    const transport = async (path, options) => {
      calls.push([path, options]);
      if (path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
      if (options.method === 'GET') return success({ items: settingItems() });
      return success({
        changed: true,
        setting: {
          key: 'remark',
          value: canonical,
          version: 1,
          updated_at_ms: 123,
          persisted: true,
        },
      });
    };
    const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
    await repository.initialize();

    const result = await repository.saveSetting('remark', candidate, 0);

    assert.equal(result.ok, true);
    assert.equal(result.setting.value, canonical);
    assert.equal(JSON.parse(calls.at(-1)[1].body).value, candidate);
  }
});

test('custom background values are rejected before transport', async () => {
  const calls = [];
  const transport = async (path, options) => {
    calls.push([path, options]);
    if (path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
    return success({ items: settingItems() });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initialize();

  const result = await repository.saveSetting('backgroundId', 'custom', 0);

  assert.equal(result.kind, 'contract_error');
  assert.equal(result.code, 'INVALID_SETTING_VALUE');
  assert.equal(calls.length, 2);
});

test('409, network, 503, 404 and validation failures remain distinct', async () => {
  const cases = [
    [409, 'SETTING_VERSION_CONFLICT', 'version_conflict', false],
    [503, 'DATASTORE_UNAVAILABLE', 'temporarily_unavailable', true],
    [404, 'SESSION_NOT_FOUND', 'session_unavailable', true],
    [422, 'INVALID_SETTING_VALUE', 'contract_error', false],
  ];

  for (const [status, code, kind, retryable] of cases) {
    let initialized = false;
    const transport = async (path, options) => {
      if (!initialized && path === '/api/sessions') return success({ default_session_id: SESSION_ID, items: [] });
      if (!initialized && options.method === 'GET') {
        initialized = true;
        return success({ items: settingItems() });
      }
      return jsonResponse(status, { ok: false, data: null, error: { code, message: 'private-value' } });
    };
    const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
    await repository.initialize();
    const result = await repository.saveSetting('remark', 'private-value', 0);
    assert.equal(result.kind, kind);
    assert.equal(result.retryable, retryable);
    assert.doesNotMatch(JSON.stringify(result), /private-value/);
  }
});

test('network failures do not expose the thrown exception', async () => {
  const transport = async () => {
    throw new Error('private request body and database path');
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });

  const result = await repository.initialize();

  assert.equal(result.kind, 'temporarily_unavailable');
  assert.doesNotMatch(JSON.stringify(result), /private|database/);
});

test('the unified repository keeps local message methods behind the same object', () => {
  const browser = browserRepositoryStub();
  const repository = createChatRepository({ browserRepository: browser, transport: async () => success({}) });
  assert.deepEqual(repository.loadMessages(), ['local-message']);
  assert.equal(repository.loadDraft(), 'draft');
  assert.deepEqual(repository.loadGeneration(), { type: 'local-generation' });
});
