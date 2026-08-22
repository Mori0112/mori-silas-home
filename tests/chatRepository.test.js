import test from 'node:test';
import assert from 'node:assert/strict';
import { createChatRepository } from '../src/chat/repositories/chatRepository.js';
import { SYNC_SETTING_KEYS } from '../src/chat/settingsState.js';

const DEFAULT_VALUES = ['', 'default', '', false, '在家', '在家', ''];
const SESSION_ID = '123e4567-e89b-42d3-a456-426614174000';
const MESSAGE_ID = '223e4567-e89b-42d3-a456-426614174000';
const MESSAGE_ID_2 = '523e4567-e89b-42d3-a456-426614174000';
const TURN_ID = '323e4567-e89b-42d3-a456-426614174000';
const CLIENT_TURN_ID = '423e4567-e89b-42d3-a456-426614174000';

function sessionList() {
  return {
    default_session_id: SESSION_ID,
    items: [{
      id: SESSION_ID,
      kind: 'direct',
      title: '我们家',
      created_at_ms: 1,
      updated_at_ms: 1,
      last_message_at_ms: null,
      archived_at_ms: null,
    }],
  };
}

function messageData(overrides = {}) {
  return {
    id: MESSAGE_ID,
    session_id: SESSION_ID,
    client_id: 'client-message-1',
    role: 'mori',
    type: 'text',
    content: '服务端消息',
    status: 'sent',
    reply_to_id: null,
    group_id: null,
    is_favorite: false,
    original_content: null,
    metadata: {},
    created_at_ms: 10,
    updated_at_ms: 10,
    recalled_at_ms: null,
    deleted_at_ms: null,
    delete_reason: null,
    turn_id: TURN_ID,
    version: 1,
    reply_preview: null,
    ...overrides,
  };
}

function turnData({ status = 'completed', attemptNo = 1 } = {}) {
  const terminal = status === 'completed' ? 20 : null;
  return {
    turn: {
      id: TURN_ID,
      client_turn_id: CLIENT_TURN_ID,
      session_id: SESSION_ID,
      kind: 'submit',
      status,
      attempt_no: attemptNo,
      error_code: status === 'failed' ? 'PROVIDER_UNAVAILABLE' : null,
      replaces_turn_id: null,
      created_at_ms: 10,
      updated_at_ms: 20,
      completed_at_ms: terminal,
      failed_at_ms: status === 'failed' ? 20 : null,
      canceled_at_ms: status === 'canceled' ? 20 : null,
    },
    mori_messages: [messageData()],
    silas_messages: status === 'completed' ? [messageData({
      id: MESSAGE_ID_2,
      client_id: null,
      role: 'silas',
      content: '服务端回复',
      created_at_ms: 11,
      updated_at_ms: 11,
    })] : [],
    replayed: false,
    recovery_required: status === 'pending',
  };
}

function turnRequest(overrides = {}) {
  return {
    client_turn_id: CLIENT_TURN_ID,
    kind: 'submit',
    mori_messages: [{
      client_id: 'client-message-1',
      type: 'text',
      content: '候选消息',
      reply_to_id: null,
      group_id: null,
      metadata: {},
    }],
    regenerate_from_message_id: null,
    expected_message_version: null,
    ...overrides,
  };
}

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
    loadDraft: () => 'draft',
    saveDraft: () => {},
    loadLegacyRecords: () => ({ status: 'ready', messages: ['local-message'] }),
    loadTurnRecovery: () => null,
    saveTurnRecovery: () => {},
    clearTurnRecovery: () => {},
    loadBackgroundOverlay: () => ({ customBackground: '', enabled: false }),
    saveBackgroundOverlay: () => {},
  };
}

test('initialize strictly loads sessions before settings and never sends PATCH', async () => {
  const calls = [];
  const transport = async (path, options) => {
    calls.push([path, options]);
    if (path === '/api/sessions') return success(sessionList());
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
    return success({ ...sessionList(), default_session_id: 'not-a-session-id' });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });

  const result = await repository.initialize();

  assert.equal(result.kind, 'contract_error');
  assert.deepEqual(calls, ['/api/sessions']);
});

test('settings GET requires all seven keys in their fixed order', async () => {
  const transport = async (path) => {
    if (path === '/api/sessions') return success(sessionList());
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
      if (path === '/api/sessions') return success(sessionList());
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
    if (path === '/api/sessions') return success(sessionList());
    return success({ items: settingItems({ remark: '\ufeff合法', userCustomStatus: '👩‍💻' }) });
  };
  const legalRepository = createChatRepository({ transport: legalTransport, browserRepository: browserRepositoryStub() });
  const legalResult = await legalRepository.initialize();

  assert.equal(legalResult.ok, true);
  assert.equal(legalResult.settings[0].value, '\ufeff合法');
  assert.equal(legalResult.settings[6].value, '👩‍💻');

  const spacedTransport = async (path) => {
    if (path === '/api/sessions') return success(sessionList());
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
    if (path === '/api/sessions') return success(sessionList());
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
      if (path === '/api/sessions') return success(sessionList());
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
    if (path === '/api/sessions') return success(sessionList());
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
      if (!initialized && path === '/api/sessions') return success(sessionList());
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

test('the unified repository exposes browser state without exposing legacy messages as the main timeline', () => {
  const browser = browserRepositoryStub();
  const repository = createChatRepository({ browserRepository: browser, transport: async () => success({}) });
  assert.equal(repository.loadMessages, undefined);
  assert.equal(repository.saveMessages, undefined);
  assert.equal(repository.loadDraft(), 'draft');
  assert.deepEqual(repository.loadLegacyRecords(), { status: 'ready', messages: ['local-message'] });
});

test('initializeSession validates the complete session resource before enabling message reads', async () => {
  const repository = createChatRepository({ transport: async () => success(sessionList()), browserRepository: browserRepositoryStub() });
  const result = await repository.initializeSession();
  assert.equal(result.ok, true);
  assert.equal(result.sessionId, SESSION_ID);

  const invalid = createChatRepository({
    transport: async () => success({ ...sessionList(), items: [{ ...sessionList().items[0], private_field: true }] }),
    browserRepository: browserRepositoryStub(),
  });
  assert.equal((await invalid.initializeSession()).kind, 'contract_error');
});

test('main timeline loading uses only the server page and opaque cursor', async () => {
  const calls = [];
  const transport = async (path, options) => {
    calls.push([path, options]);
    if (path === '/api/sessions') return success(sessionList());
    return success({ items: [messageData()], next_cursor: 'opaque+/=', has_more: true });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const page = await repository.loadMessagePage({ cursor: 'older+/=', limit: 25 });
  assert.equal(page.ok, true);
  assert.equal(page.items[0].content, '服务端消息');
  assert.match(calls.at(-1)[0], /cursor=older%2B%2F%3D/);
});

test('an invalid message page is a contract error and never becomes an empty success', async () => {
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : success({ items: [{ body: 'wrong' }], next_cursor: null, has_more: false });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.loadMessagePage();
  assert.equal(result.kind, 'contract_error');
});

test('server search encodes its query and returns only validated resources', async () => {
  let searchPath = '';
  const transport = async (path) => {
    if (path === '/api/sessions') return success(sessionList());
    searchPath = path;
    return success({ items: [messageData()], next_cursor: null, has_more: false });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.searchMessages({ query: '私密 词&值', limit: 50 });
  assert.equal(result.ok, true);
  assert.match(searchPath, /query=%E7%A7%81%E5%AF%86\+%E8%AF%8D%26%E5%80%BC/);
  assert.doesNotMatch(JSON.stringify(result), /query=/);
});

test('turn creation accepts completed 201 and adopts the server resource', async () => {
  const transport = async (path) => path === '/api/sessions' ? success(sessionList()) : jsonResponse(201, { ok: true, data: turnData(), error: null });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.createTurn(turnRequest());
  assert.equal(result.ok, true);
  assert.equal(result.resource.turn.status, 'completed');
});

test('turn creation accepts pending 202 but rejects pending resources under 201', async () => {
  let status = 202;
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : jsonResponse(status, { ok: true, data: turnData({ status: 'pending' }), error: null });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  assert.equal((await repository.createTurn(turnRequest())).ok, true);
  status = 201;
  assert.equal((await repository.createTurn(turnRequest())).kind, 'contract_error');
});

test('turn creation rejects a Mori message count that differs from the request', async () => {
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : jsonResponse(202, { ok: true, data: turnData({ status: 'pending' }), error: null });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const first = turnRequest().mori_messages[0];
  const result = await repository.createTurn(turnRequest({
    mori_messages: [first, { ...first, client_id: 'client-message-2', content: '另一条' }],
  }));
  assert.deepEqual(result, { ok: false, kind: 'contract_error', retryable: false, status: 202, code: 'INVALID_RESPONSE' });
});

test('turn creation rejects reordered Mori client ids', async () => {
  const data = turnData({ status: 'pending' });
  data.mori_messages = [
    messageData({ id: MESSAGE_ID_2, client_id: 'client-message-2' }),
    messageData(),
  ];
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : jsonResponse(202, { ok: true, data, error: null });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const first = turnRequest().mori_messages[0];
  const result = await repository.createTurn(turnRequest({
    mori_messages: [first, { ...first, client_id: 'client-message-2', content: '另一条' }],
  }));
  assert.deepEqual(result, { ok: false, kind: 'contract_error', retryable: false, status: 202, code: 'INVALID_RESPONSE' });
});

test('turn creation rejects a Mori client id that differs from the request', async () => {
  const data = turnData({ status: 'pending' });
  data.mori_messages[0].client_id = 'wrong-client-message';
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : jsonResponse(202, { ok: true, data, error: null });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.createTurn(turnRequest());
  assert.deepEqual(result, { ok: false, kind: 'contract_error', retryable: false, status: 202, code: 'INVALID_RESPONSE' });
});

test('duplicate Mori client ids are rejected before transport', async () => {
  let turnCalls = 0;
  const transport = async (path) => {
    if (path === '/api/sessions') return success(sessionList());
    turnCalls += 1;
    return jsonResponse(201, { ok: true, data: turnData(), error: null });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const first = turnRequest().mori_messages[0];
  const result = await repository.createTurn(turnRequest({ mori_messages: [first, { ...first, content: '另一条' }] }));
  assert.equal(result.kind, 'contract_error');
  assert.equal(turnCalls, 0);
});

test('GET turn keeps TURN_NOT_FOUND distinct for safe same-request replay', async () => {
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : jsonResponse(404, { ok: false, data: null, error: { code: 'TURN_NOT_FOUND', message: 'private body' } });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.getTurn(CLIENT_TURN_ID);
  assert.equal(result.kind, 'turn_not_found');
  assert.equal(result.retryable, true);
  assert.doesNotMatch(JSON.stringify(result), /private body/);
});

test('failed retry sends only current expected_attempt_no and never Mori payload', async () => {
  let requestBody;
  const transport = async (path, options) => {
    if (path === '/api/sessions') return success(sessionList());
    requestBody = options.body;
    return jsonResponse(202, { ok: true, data: turnData({ status: 'pending', attemptNo: 3 }), error: null });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.retryTurn(CLIENT_TURN_ID, 2);
  assert.equal(result.ok, true);
  assert.deepEqual(JSON.parse(requestBody), { expected_attempt_no: 2 });
  assert.doesNotMatch(requestBody, /mori_messages|content/);
});

test('cancel waits for and returns the server terminal resource', async () => {
  const transport = async (path, options) => path === '/api/sessions'
    ? success(sessionList())
    : jsonResponse(200, { ok: true, data: turnData({ status: 'canceled', attemptNo: JSON.parse(options.body).expected_attempt_no }), error: null });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.cancelTurn(CLIENT_TURN_ID, 4);
  assert.equal(result.resource.turn.status, 'canceled');
  assert.equal(result.resource.turn.attemptNo, 4);
});

test('cancel rejects a successful resource that is not the requested canceled attempt', async () => {
  for (const data of [
    turnData({ status: 'completed', attemptNo: 4 }),
    turnData({ status: 'canceled', attemptNo: 5 }),
  ]) {
    const transport = async (path) => path === '/api/sessions'
      ? success(sessionList())
      : jsonResponse(200, { ok: true, data, error: null });
    const repository = createChatRepository({
      transport,
      browserRepository: browserRepositoryStub(),
    });
    await repository.initializeSession();

    const result = await repository.cancelTurn(CLIENT_TURN_ID, 4);

    assert.deepEqual(result, {
      ok: false,
      kind: 'contract_error',
      retryable: false,
      status: 200,
      code: 'INVALID_RESPONSE',
    });
  }
});

test('nudge uses the independent message endpoint and adopts only the server message', async () => {
  let call;
  const transport = async (path, options) => {
    if (path === '/api/sessions') return success(sessionList());
    call = [path, JSON.parse(options.body)];
    return jsonResponse(201, { ok: true, data: { message: messageData({ client_id: 'nudge-1', type: 'nudge', turn_id: null, content: '我 拍了拍 沈砚' }), replayed: false }, error: null });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.createNudge({ clientId: 'nudge-1', content: '候选拍一拍', metadata: {} });
  assert.equal(result.message.content, '我 拍了拍 沈砚');
  assert.match(call[0], /\/messages$/);
  assert.equal(call[1].type, 'nudge');
});

test('favorite sends expected_version and adopts canonical server state', async () => {
  let body;
  const transport = async (path, options) => {
    if (path === '/api/sessions') return success(sessionList());
    body = JSON.parse(options.body);
    return success({ message: messageData({ is_favorite: true, version: 3 }), changed: true });
  };
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.setFavorite(MESSAGE_ID, true, 2);
  assert.deepEqual(body, { is_favorite: true, expected_version: 2 });
  assert.equal(result.message.version, 3);
});

test('recall rejects any server resource that leaks original content', async () => {
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : success({ message: messageData({ status: 'recalled', content: '消息已撤回', updated_at_ms: 20, recalled_at_ms: 20, original_content: 'secret' }), changed: true });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.recallMessage(MESSAGE_ID, 1);
  assert.equal(result.kind, 'contract_error');
  assert.doesNotMatch(JSON.stringify(result), /secret/);
});

test('message and turn resources must retain the initialized session and request identity', async () => {
  const otherSession = '623e4567-e89b-42d3-a456-426614174000';
  let responseData = { items: [messageData({ session_id: otherSession })], next_cursor: null, has_more: false };
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : jsonResponse(200, { ok: true, data: responseData, error: null });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  assert.equal((await repository.loadMessagePage()).kind, 'contract_error');

  responseData = turnData();
  responseData.turn.client_turn_id = '723e4567-e89b-42d3-a456-426614174000';
  const turnResult = await repository.createTurn(turnRequest());
  assert.equal(turnResult.kind, 'contract_error');
});

test('message mutations reject a valid resource for the wrong message identity', async () => {
  const otherMessage = '723e4567-e89b-42d3-a456-426614174000';
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : success({ message: messageData({ id: otherMessage, is_favorite: true }), changed: true });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  assert.equal((await repository.setFavorite(MESSAGE_ID, true, 1)).kind, 'contract_error');
});

test('delete returns a validated versioned tombstone', async () => {
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : success({ id: MESSAGE_ID, session_id: SESSION_ID, deleted_at_ms: 30, delete_reason: 'user', version: 4 });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.deleteMessage(MESSAGE_ID);
  assert.deepEqual(result.tombstone, { id: MESSAGE_ID, sessionId: SESSION_ID, deletedAt: 30, deleteReason: 'user', version: 4 });
});

test('MESSAGE_VERSION_CONFLICT remains explicit without leaking the error message', async () => {
  const transport = async (path) => path === '/api/sessions'
    ? success(sessionList())
    : jsonResponse(409, { ok: false, data: null, error: { code: 'MESSAGE_VERSION_CONFLICT', message: 'secret current row' } });
  const repository = createChatRepository({ transport, browserRepository: browserRepositoryStub() });
  await repository.initializeSession();
  const result = await repository.setFavorite(MESSAGE_ID, true, 1);
  assert.equal(result.kind, 'version_conflict');
  assert.doesNotMatch(JSON.stringify(result), /secret current row/);
});
