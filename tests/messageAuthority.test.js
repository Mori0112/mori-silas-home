import test from 'node:test';
import assert from 'node:assert/strict';
import {
  applyTurnResource,
  createProvisionalMessage,
  createRegenerateRequest,
  createSubmitRequest,
  createTurnRecovery,
  mapServerMessage,
  mergeServerMessages,
  privateMessageError,
  reconcileSearchResults,
  validateMessagePage,
  validateServerMessage,
  validateTurnRecovery,
  validateTurnResource,
} from '../src/chat/messageAuthority.js';

const SESSION_ID = '123e4567-e89b-42d3-a456-426614174000';
const MESSAGE_ID = '223e4567-e89b-42d3-a456-426614174000';
const MESSAGE_ID_2 = '323e4567-e89b-42d3-a456-426614174000';
const TURN_ID = '423e4567-e89b-42d3-a456-426614174000';
const CLIENT_TURN_ID = '523e4567-e89b-42d3-a456-426614174000';

function serverMessage(overrides = {}) {
  return {
    id: MESSAGE_ID,
    session_id: SESSION_ID,
    client_id: 'client-message-1',
    role: 'mori',
    type: 'text',
    content: '服务端正文',
    status: 'sent',
    reply_to_id: null,
    group_id: null,
    is_favorite: false,
    original_content: null,
    metadata: {},
    created_at_ms: 100,
    updated_at_ms: 100,
    recalled_at_ms: null,
    deleted_at_ms: null,
    delete_reason: null,
    turn_id: TURN_ID,
    version: 1,
    reply_preview: null,
    ...overrides,
  };
}

function deletedMessage(overrides = {}) {
  return {
    ...mapServerMessage(serverMessage()),
    content: 'deleted',
    updatedAt: 120,
    deletedAt: 120,
    deleteReason: 'user',
    version: 2,
    ...overrides,
  };
}

function turnResource(overrides = {}) {
  const turn = {
    id: TURN_ID,
    client_turn_id: CLIENT_TURN_ID,
    session_id: SESSION_ID,
    kind: 'submit',
    status: 'completed',
    attempt_no: 1,
    error_code: null,
    replaces_turn_id: null,
    created_at_ms: 100,
    updated_at_ms: 120,
    completed_at_ms: 120,
    failed_at_ms: null,
    canceled_at_ms: null,
    ...overrides.turn,
  };
  return {
    turn,
    mori_messages: [serverMessage({ turn_id: TURN_ID })],
    silas_messages: [serverMessage({
      id: MESSAGE_ID_2,
      client_id: null,
      role: 'silas',
      content: '服务器回复',
      created_at_ms: 110,
      updated_at_ms: 110,
      turn_id: TURN_ID,
    })],
    replayed: false,
    recovery_required: false,
    ...overrides,
    turn,
  };
}

test('server messages map snake_case to explicit internal fields', () => {
  const mapped = mapServerMessage(serverMessage({ is_favorite: true, version: 3 }));
  assert.equal(mapped.sessionId, SESSION_ID);
  assert.equal(mapped.isFavorite, true);
  assert.equal(mapped.version, 3);
  assert.equal(mapped.isServerConfirmed, true);
});

test('message validation rejects unknown response fields', () => {
  assert.equal(validateServerMessage(serverMessage({ private_path: '/secret.db' })), null);
});

test('recalled resources reject original content and map to the server placeholder', () => {
  const leaked = serverMessage({ status: 'recalled', content: '消息已撤回', updated_at_ms: 120, recalled_at_ms: 120, original_content: '秘密' });
  assert.equal(validateServerMessage(leaked), null);
  assert.equal(validateServerMessage({ ...leaked, original_content: null, metadata: { source: 'https://secret.example' } }), null);
  const safe = mapServerMessage({ ...leaked, original_content: null, metadata: {} });
  assert.equal(safe.type, 'recall');
  assert.deepEqual(safe.metadata, {});
  assert.doesNotMatch(JSON.stringify(safe), /秘密/);
});

test('private reply previews reject hidden target content and identity', () => {
  assert.equal(validateServerMessage(serverMessage({
    reply_to_id: MESSAGE_ID_2,
    reply_preview: { available: false, content: '秘密正文', role: 'mori', type: 'text' },
  })), null);
  assert.ok(validateServerMessage(serverMessage({
    reply_to_id: MESSAGE_ID_2,
    reply_preview: { available: false, content: '原消息已不可用', role: null, type: null },
  })));
});

test('message pages require ascending server created_at_ms and id order', () => {
  const page = { items: [serverMessage(), serverMessage({ id: MESSAGE_ID_2, created_at_ms: 101, updated_at_ms: 101 })], next_cursor: null, has_more: false };
  assert.ok(validateMessagePage(page));
  assert.equal(validateMessagePage({ ...page, items: [...page.items].reverse() }), null);
  assert.equal(validateMessagePage({
    ...page,
    items: [serverMessage({
      content: '消息已删除',
      updated_at_ms: 120,
      deleted_at_ms: 120,
      delete_reason: 'user',
      version: 2,
    })],
  }), null);
});

test('a stale page cannot overwrite a newer message version', () => {
  const newer = mapServerMessage(serverMessage({ version: 4, content: '新版', updated_at_ms: 140 }));
  const stale = mapServerMessage(serverMessage({ version: 3, content: '旧版', updated_at_ms: 130 }));
  assert.equal(mergeServerMessages([newer], [stale])[0].content, '新版');
});

test('a newer server version replaces the confirmed message', () => {
  const old = mapServerMessage(serverMessage());
  const newer = mapServerMessage(serverMessage({ version: 2, content: '新版', updated_at_ms: 130 }));
  assert.equal(mergeServerMessages([old], [newer])[0].content, '新版');
});

test('search reconciliation keeps unknown hits out of the main timeline and preserves duplicates', () => {
  const existing = mapServerMessage(serverMessage());
  const unknown = mapServerMessage(serverMessage({
    id: MESSAGE_ID_2,
    client_id: null,
    content: '仅搜索可见',
    created_at_ms: 200,
    updated_at_ms: 200,
  }));
  const result = reconcileSearchResults([existing], [unknown, unknown]);
  assert.deepEqual(result.timeline.map((message) => message.id), [MESSAGE_ID]);
  assert.deepEqual(result.items.map((message) => message.id), [MESSAGE_ID_2, MESSAGE_ID_2]);
});

test('a newer search copy refreshes an existing timeline message and supplies the display copy', () => {
  const old = mapServerMessage(serverMessage());
  const newer = mapServerMessage(serverMessage({ version: 2, content: '搜索新版', updated_at_ms: 130 }));
  const result = reconcileSearchResults([old], [newer]);
  assert.equal(result.timeline[0].content, '搜索新版');
  assert.strictEqual(result.items[0], result.timeline[0]);
});

test('an older search copy cannot roll back an existing timeline message', () => {
  const newer = mapServerMessage(serverMessage({ version: 3, content: '时间线新版', updated_at_ms: 140 }));
  const older = mapServerMessage(serverMessage({ version: 2, content: '搜索旧版', updated_at_ms: 130 }));
  const result = reconcileSearchResults([newer], [older]);
  assert.equal(result.timeline[0].content, '时间线新版');
  assert.strictEqual(result.items[0], result.timeline[0]);
});

test('a stale search tombstone records its fence without removing a newer timeline copy', () => {
  const current = mapServerMessage(serverMessage({ version: 3, content: 'current-v3', updated_at_ms: 130 }));
  const tombstones = new Map();
  const result = reconcileSearchResults([current], [deletedMessage({ version: 2 })], tombstones);
  assert.deepEqual(result.timeline, [current]);
  assert.strictEqual(result.items[0], current);
  assert.equal(tombstones.get(MESSAGE_ID), 2);
});

test('an equal or newer search tombstone suppresses an existing timeline message', () => {
  for (const version of [3, 4]) {
    const current = mapServerMessage(serverMessage({ version: 3, updated_at_ms: 130 }));
    const tombstones = new Map();
    const result = reconcileSearchResults([current], [deletedMessage({ version })], tombstones);
    assert.deepEqual(result.timeline, []);
    assert.deepEqual(result.items, []);
    assert.equal(tombstones.get(MESSAGE_ID), version);
  }
});

test('a higher-version live search occurrence wins over a lower tombstone in either order', () => {
  const live = mapServerMessage(serverMessage({ version: 5, content: 'live-v5', updated_at_ms: 150 }));
  const deleted = deletedMessage({ version: 4, updatedAt: 140 });
  for (const incoming of [[live, deleted], [deleted, live]]) {
    const tombstones = new Map();
    const result = reconcileSearchResults([], incoming, tombstones);
    assert.deepEqual(result.timeline, []);
    assert.deepEqual(result.items.map((message) => message.content), ['live-v5', 'live-v5']);
    assert.equal(tombstones.get(MESSAGE_ID), 4);
  }
});

test('a higher-version tombstone wins over a lower live search occurrence in either order', () => {
  const live = mapServerMessage(serverMessage({ version: 4, content: 'live-v4', updated_at_ms: 140 }));
  const deleted = deletedMessage({ version: 5, updatedAt: 150 });
  for (const incoming of [[live, deleted], [deleted, live]]) {
    const tombstones = new Map();
    const result = reconcileSearchResults([], incoming, tombstones);
    assert.deepEqual(result.timeline, []);
    assert.deepEqual(result.items, []);
    assert.equal(tombstones.get(MESSAGE_ID), 5);
  }
});

test('a same-version tombstone wins its authority tie with a live search occurrence', () => {
  const live = mapServerMessage(serverMessage({ version: 5, content: 'live-v5', updated_at_ms: 150 }));
  const deleted = deletedMessage({ version: 5, updatedAt: 150 });
  const result = reconcileSearchResults([], [live, deleted]);
  assert.deepEqual(result.timeline, []);
  assert.deepEqual(result.items, []);
});

test('same-state search authority uses the higher updatedAt independent of occurrence order', () => {
  const older = mapServerMessage(serverMessage({ version: 5, content: 'older', updated_at_ms: 140 }));
  const newer = mapServerMessage(serverMessage({ version: 5, content: 'newer', updated_at_ms: 150 }));
  for (const incoming of [[older, newer], [newer, older]]) {
    const result = reconcileSearchResults([], incoming);
    assert.deepEqual(result.items.map((message) => message.content), ['newer', 'newer']);
  }
});

test('a search tombstone fence suppresses a later stale pagination copy', () => {
  const tombstones = new Map();
  reconcileSearchResults([], [deletedMessage({ version: 4 })], tombstones);
  const stalePage = mapServerMessage(serverMessage({ version: 4, updated_at_ms: 140 }));
  assert.equal(tombstones.get(MESSAGE_ID), 4);
  assert.deepEqual(mergeServerMessages([], [stalePage], tombstones), []);
});

test('an unknown incoming search tombstone is recorded but not displayed', () => {
  const tombstones = new Map();
  const result = reconcileSearchResults([], [deletedMessage({
    id: MESSAGE_ID_2,
    clientId: null,
    version: 2,
  })], tombstones);
  assert.deepEqual(result.timeline, []);
  assert.deepEqual(result.items, []);
  assert.equal(tombstones.get(MESSAGE_ID_2), 2);
});

test('a confirmed search clientId replaces its provisional without admitting unrelated hits', () => {
  const provisional = createProvisionalMessage('pending Mori');
  const confirmed = mapServerMessage(serverMessage({
    id: MESSAGE_ID_2,
    client_id: provisional.clientId,
    content: 'confirmed Mori',
    updated_at_ms: 110,
  }));
  const unrelated = mapServerMessage(serverMessage({
    client_id: null,
    content: 'search only',
    created_at_ms: 200,
    updated_at_ms: 200,
  }));
  const result = reconcileSearchResults([provisional], [confirmed, unrelated]);
  assert.deepEqual(result.timeline.map((message) => message.id), [MESSAGE_ID_2]);
  assert.strictEqual(result.items[0], result.timeline[0]);
  assert.equal(result.items[1].id, MESSAGE_ID);
});

test('normal pagination merge still adds previously unknown messages to the timeline', () => {
  const existing = mapServerMessage(serverMessage());
  const incoming = mapServerMessage(serverMessage({
    id: MESSAGE_ID_2,
    client_id: null,
    created_at_ms: 200,
    updated_at_ms: 200,
  }));
  assert.deepEqual(
    mergeServerMessages([existing], [incoming]).map((message) => message.id),
    [MESSAGE_ID, MESSAGE_ID_2],
  );
});

test('a tombstoned search hit is suppressed and never resurrected in the timeline', () => {
  const existing = mapServerMessage(serverMessage());
  const tombstonedHit = mapServerMessage(serverMessage({
    id: MESSAGE_ID_2,
    client_id: null,
    version: 2,
    created_at_ms: 200,
    updated_at_ms: 200,
  }));
  const result = reconcileSearchResults(
    [existing],
    [tombstonedHit],
    new Map([[MESSAGE_ID_2, 2]]),
  );
  assert.deepEqual(result.timeline.map((message) => message.id), [MESSAGE_ID]);
  assert.deepEqual(result.items, []);
});

test('server client_id replaces exactly the matching provisional Mori message', () => {
  const provisional = createProvisionalMessage('待确认');
  const other = createProvisionalMessage('另一条');
  const confirmed = mapServerMessage(serverMessage({ client_id: provisional.clientId, content: '规范正文' }));
  const merged = mergeServerMessages([provisional, other], [confirmed]);
  assert.equal(merged.some((message) => message.id === provisional.id), false);
  assert.equal(merged.some((message) => message.id === other.id), true);
  assert.equal(merged.some((message) => message.content === '规范正文'), true);
});

test('a tombstone prevents stale pages from reviving a deleted message', () => {
  const incoming = mapServerMessage(serverMessage({ version: 2 }));
  assert.deepEqual(mergeServerMessages([], [incoming], new Map([[MESSAGE_ID, 2]])), []);
});

test('a deleted message returned by a turn removes the visible copy and records its version', () => {
  const visible = mapServerMessage(serverMessage());
  const deleted = mapServerMessage(serverMessage({
    content: '消息已删除',
    updated_at_ms: 140,
    deleted_at_ms: 140,
    delete_reason: 'user',
    version: 2,
  }));
  const tombstones = new Map();
  assert.deepEqual(mergeServerMessages([visible], [deleted], tombstones), []);
  assert.equal(tombstones.get(MESSAGE_ID), 2);
  assert.deepEqual(mergeServerMessages([], [visible], tombstones), []);
});

test('merged messages are ordered only by server time and id', () => {
  const later = mapServerMessage(serverMessage({ id: MESSAGE_ID_2, created_at_ms: 200, updated_at_ms: 200 }));
  const earlier = mapServerMessage(serverMessage({ created_at_ms: 100, updated_at_ms: 100 }));
  assert.deepEqual(mergeServerMessages([], [later, earlier]).map((message) => message.id), [MESSAGE_ID, MESSAGE_ID_2]);
});

test('submit requests preserve stable client ids and supported semantic fields', () => {
  const provisional = createProvisionalMessage('https://example.com', MESSAGE_ID);
  const request = createSubmitRequest([provisional], CLIENT_TURN_ID);
  assert.equal(request.client_turn_id, CLIENT_TURN_ID);
  assert.deepEqual(request.mori_messages[0], {
    client_id: provisional.clientId,
    type: 'link',
    content: 'https://example.com',
    reply_to_id: MESSAGE_ID,
    group_id: null,
    metadata: provisional.metadata,
  });
});

test('regenerate requests carry only the server target and expected version', () => {
  assert.deepEqual(createRegenerateRequest({ id: MESSAGE_ID, version: 7 }, CLIENT_TURN_ID), {
    client_turn_id: CLIENT_TURN_ID,
    kind: 'regenerate',
    mori_messages: [],
    regenerate_from_message_id: MESSAGE_ID,
    expected_message_version: 7,
  });
});

test('turn recovery keeps a canonical request and validates its identity', () => {
  const request = createRegenerateRequest({ id: MESSAGE_ID, version: 2 }, CLIENT_TURN_ID);
  const recovery = createTurnRecovery(request, { attemptNo: 3, startedAt: 123 });
  assert.deepEqual(validateTurnRecovery(recovery), recovery);
  assert.equal(validateTurnRecovery({ ...recovery, clientTurnId: TURN_ID }), null);
});

test('completed turn resources require terminal timestamps and matching turn ids', () => {
  assert.ok(validateTurnResource(turnResource()));
  assert.equal(validateTurnResource(turnResource({ turn: { completed_at_ms: null } })), null);
  const wrong = turnResource();
  wrong.silas_messages[0].turn_id = CLIENT_TURN_ID;
  assert.equal(validateTurnResource(wrong), null);
  const wrongSession = turnResource();
  wrongSession.silas_messages[0].session_id = '623e4567-e89b-42d3-a456-426614174000';
  assert.equal(validateTurnResource(wrongSession), null);
});

test('pending turns require 202-compatible nonterminal data', () => {
  const resource = turnResource({
    turn: { status: 'pending', updated_at_ms: 100, completed_at_ms: null },
    silas_messages: [],
    recovery_required: true,
  });
  assert.equal(validateTurnResource(resource).turn.status, 'pending');
});

test('adopting a completed turn merges Mori and Silas without duplication', () => {
  const resource = validateTurnResource(turnResource());
  const twice = applyTurnResource(applyTurnResource([], resource), resource);
  assert.deepEqual(twice.map((message) => message.id), [MESSAGE_ID, MESSAGE_ID_2]);
});

test('completed regeneration removes only the replaced Silas batch after server success', () => {
  const oldSilas = mapServerMessage(serverMessage({
    id: MESSAGE_ID,
    client_id: null,
    role: 'silas',
    turn_id: TURN_ID,
    content: '旧回复',
  }));
  const unrelatedMori = mapServerMessage(serverMessage({ id: MESSAGE_ID_2, turn_id: TURN_ID, content: '保留的 Mori' }));
  const raw = turnResource({
    turn: {
      id: '623e4567-e89b-42d3-a456-426614174000',
      kind: 'regenerate',
      replaces_turn_id: TURN_ID,
    },
    mori_messages: [],
    silas_messages: [serverMessage({
      id: '723e4567-e89b-42d3-a456-426614174000',
      client_id: null,
      role: 'silas',
      content: '新回复',
      turn_id: '623e4567-e89b-42d3-a456-426614174000',
    })],
  });
  const resource = validateTurnResource(raw);
  const result = applyTurnResource([oldSilas, unrelatedMori], resource);
  assert.deepEqual(result.map((message) => message.content), ['保留的 Mori', '新回复']);
});

test('domain error copy never includes response bodies, queries, or exception text', () => {
  const serialized = ['version_conflict', 'turn_not_found', 'contract_error', 'temporarily_unavailable']
    .map(privateMessageError)
    .join(' ');
  assert.doesNotMatch(serialized, /secret|query|database|traceback/i);
});
