import test from 'node:test';
import assert from 'node:assert/strict';
import {
  clearUserStatus,
  clearUserStatusFromEditor,
  createPerKeySaveLock,
  isSettingsEntryDisabled,
  mergeConfirmedSettings,
  normalizeSettingString,
  retryCustomStatusSequence,
  saveCustomStatusSequence,
  saveSelectedUserStatus,
  selectUserStatusFromEditor,
  settingErrorMessage,
  settingValues,
  validateSettingCandidate,
  validateSettingList,
  validateSettingRecord,
} from '../src/chat/settingsState.js';

function record(key, value, version) {
  return { key, value, version, updated_at_ms: version || null, persisted: version > 0 };
}

test('older GET data cannot overwrite a newer PATCH result', () => {
  const current = { remark: record('remark', '新值', 3) };
  const merged = mergeConfirmedSettings(current, [record('remark', '旧值', 2)]);
  assert.equal(merged.remark.value, '新值');
  assert.equal(merged.remark.version, 3);
});

test('conflict refresh merges per key without erasing a newer concurrent save', () => {
  const current = {
    remark: record('remark', '新的备注', 4),
    muted: record('muted', false, 1),
  };
  const refreshed = [
    record('remark', '较旧备注', 3),
    record('muted', true, 2),
  ];
  const merged = mergeConfirmedSettings(current, refreshed);
  assert.equal(merged.remark.value, '新的备注');
  assert.equal(merged.muted.value, true);
});

test('temporary values do not replace absent server records in settingValues', () => {
  const values = settingValues({});
  assert.equal(values.remark, '');
  assert.equal(values.backgroundId, 'default');
  assert.equal(values.userStatus, '在家');
});

test('custom status saves text before selecting the custom status', async () => {
  const calls = [];
  const result = await saveCustomStatusSequence('摸鱼中', async (key, value) => {
    calls.push([key, value]);
    return { ok: true };
  });
  assert.equal(result.ok, true);
  assert.deepEqual(calls, [
    ['userCustomStatus', '摸鱼中'],
    ['userStatus', '自定义'],
  ]);
});

test('custom status stops after the first failed PATCH', async () => {
  const calls = [];
  const result = await saveCustomStatusSequence('摸鱼中', async (key) => {
    calls.push(key);
    return { ok: false, kind: 'temporarily_unavailable' };
  });
  assert.equal(result.ok, false);
  assert.equal(result.failedKey, 'userCustomStatus');
  assert.deepEqual(calls, ['userCustomStatus']);
});

test('custom status reports a second-step failure without pretending atomic success', async () => {
  const calls = [];
  const result = await saveCustomStatusSequence('摸鱼中', async (key) => {
    calls.push(key);
    return key === 'userCustomStatus' ? { ok: true } : { ok: false, kind: 'version_conflict' };
  });
  assert.equal(result.ok, false);
  assert.equal(result.failedKey, 'userStatus');
  assert.deepEqual(calls, ['userCustomStatus', 'userStatus']);
});

test('retry after the first custom-status failure reruns the complete two-step workflow', async () => {
  const calls = [];
  const result = await retryCustomStatusSequence('userCustomStatus', '摸鱼中', async (key, value) => {
    calls.push([key, value]);
    return { ok: true };
  });

  assert.equal(result.ok, true);
  assert.deepEqual(calls, [
    ['userCustomStatus', '摸鱼中'],
    ['userStatus', '自定义'],
  ]);
});

test('retry after the second custom-status failure retries only userStatus', async () => {
  const calls = [];
  const result = await retryCustomStatusSequence('userStatus', 'ignored', async (key, value) => {
    calls.push([key, value]);
    return { ok: true };
  });

  assert.equal(result.ok, true);
  assert.deepEqual(calls, [['userStatus', '自定义']]);
});

test('choosing custom only enters local editing and sends no PATCH', async () => {
  const calls = [];
  const result = await saveSelectedUserStatus('自定义', async (...args) => {
    calls.push(args);
    return { ok: true };
  });
  assert.equal(result.kind, 'edit_custom');
  assert.deepEqual(calls, []);
});

test('ordinary and clear status actions save only userStatus', async () => {
  const calls = [];
  const saveSetting = async (...args) => {
    calls.push(args);
    return { ok: true };
  };
  await saveSelectedUserStatus('忙碌', saveSetting);
  await clearUserStatus(saveSetting);
  assert.deepEqual(calls, [
    ['userStatus', '忙碌'],
    ['userStatus', '在家'],
  ]);
});

test('ordinary status exits custom editing only after a successful save', async () => {
  let resolveSave;
  let editingCustomStatus = true;
  const draft = '还没提交的状态';
  const transition = selectUserStatusFromEditor(
    '忙碌',
    () => new Promise((resolve) => { resolveSave = resolve; }),
    (editing) => { editingCustomStatus = editing; },
  );

  assert.equal(editingCustomStatus, true);
  assert.equal(draft, '还没提交的状态');
  resolveSave({ ok: true });
  await transition;
  assert.equal(editingCustomStatus, false);
  assert.equal(draft, '还没提交的状态');
});

test('ordinary status keeps custom editing and its draft after a failed save', async () => {
  let editingCustomStatus = true;
  const draft = '还没提交的状态';
  const result = await selectUserStatusFromEditor(
    '忙碌',
    async () => ({ ok: false, kind: 'version_conflict' }),
    (editing) => { editingCustomStatus = editing; },
  );

  assert.equal(result.ok, false);
  assert.equal(editingCustomStatus, true);
  assert.equal(draft, '还没提交的状态');
});

test('clear exits custom editing only after the server confirms the default status', async () => {
  let resolveSave;
  let editingCustomStatus = true;
  const draft = '保留的自定义状态';
  const transition = clearUserStatusFromEditor(
    () => new Promise((resolve) => { resolveSave = resolve; }),
    (editing) => { editingCustomStatus = editing; },
  );

  assert.equal(editingCustomStatus, true);
  assert.equal(draft, '保留的自定义状态');
  resolveSave({ ok: true, setting: { key: 'userStatus', value: '在家' } });
  await transition;
  assert.equal(editingCustomStatus, false);
  assert.equal(draft, '保留的自定义状态');
});

test('clear keeps custom editing and its draft after a failed save', async () => {
  let editingCustomStatus = true;
  const draft = '保留的自定义状态';
  const result = await clearUserStatusFromEditor(
    async () => ({ ok: false, kind: 'temporarily_unavailable' }),
    (editing) => { editingCustomStatus = editing; },
  );

  assert.equal(result.ok, false);
  assert.equal(editingCustomStatus, true);
  assert.equal(draft, '保留的自定义状态');
});

test('setting list validation rejects missing and duplicate keys', () => {
  const valid = [
    record('remark', '', 0),
    record('backgroundId', 'default', 0),
    record('nudgeSuffix', '', 0),
    record('muted', false, 0),
    record('aiStatus', '在家', 0),
    record('userStatus', '在家', 0),
    record('userCustomStatus', '', 0),
  ];
  valid.forEach((item) => {
    item.updated_at_ms = null;
    item.persisted = false;
  });
  assert.ok(validateSettingList(valid));
  assert.equal(validateSettingList(valid.slice(0, 6)), null);
  assert.equal(validateSettingList([...valid.slice(0, 6), valid[5]]), null);
});

test('setting metadata must keep default and persisted states coherent', () => {
  const defaultRecord = record('remark', '', 0);
  defaultRecord.updated_at_ms = null;
  defaultRecord.persisted = false;
  const valid = [
    defaultRecord,
    { ...record('backgroundId', 'default', 0), updated_at_ms: null, persisted: false },
    { ...record('nudgeSuffix', '', 0), updated_at_ms: null, persisted: false },
    { ...record('muted', false, 0), updated_at_ms: null, persisted: false },
    { ...record('aiStatus', '在家', 0), updated_at_ms: null, persisted: false },
    { ...record('userStatus', '在家', 0), updated_at_ms: null, persisted: false },
    { ...record('userCustomStatus', '', 0), updated_at_ms: null, persisted: false },
  ];
  assert.ok(validateSettingList(valid));
  assert.equal(validateSettingList([{ ...valid[0], persisted: true }, ...valid.slice(1)]), null);
  assert.equal(validateSettingList([{ ...valid[0], version: 1 }, ...valid.slice(1)]), null);
});

test('candidate length follows server normalization before the limit', () => {
  assert.equal(validateSettingCandidate('remark', `  ${'x'.repeat(64)}  `), true);
  assert.equal(validateSettingCandidate('remark', `  ${'x'.repeat(65)}  `), false);
});

test('setting normalization uses Unicode White_Space without deleting legal format characters', () => {
  const zwjEmoji = '👩‍💻';
  assert.equal(normalizeSettingString('  普通空格  '), '普通空格');
  assert.equal(normalizeSettingString('\u00a0窄边界\u3000'), '窄边界');
  assert.equal(normalizeSettingString('\ufeff保留\ufeff'), '\ufeff保留\ufeff');
  assert.equal(normalizeSettingString(zwjEmoji), zwjEmoji);
  assert.equal(validateSettingCandidate('remark', '\ufeff'), true);
  assert.equal(validateSettingCandidate('remark', zwjEmoji), true);
  assert.ok(validateSettingRecord(record('remark', '\ufeff合法', 1), 'remark'));
  assert.equal(validateSettingRecord(record('remark', ' 普通空格 ', 1), 'remark'), null);
});

test('settings entry availability keeps search and local backgrounds usable during degradation', () => {
  for (const target of ['remark', 'status', 'nudge', 'muted']) {
    assert.equal(isSettingsEntryDisabled(false, target), true);
    assert.equal(isSettingsEntryDisabled(true, target), false);
  }
  assert.equal(isSettingsEntryDisabled(false, 'search'), false);
  assert.equal(isSettingsEntryDisabled(false, 'background'), false);
});

test('a per-key save lock blocks only the same key', () => {
  const lock = createPerKeySaveLock();
  assert.equal(lock.acquire('remark'), true);
  assert.equal(lock.acquire('remark'), false);
  assert.equal(lock.acquire('muted'), true);
  assert.equal(lock.isLocked('remark'), true);
  lock.release('remark');
  assert.equal(lock.acquire('remark'), true);
});

test('setting errors use stable private messages', () => {
  assert.equal(settingErrorMessage('version_conflict'), '设置已在其他位置更新，请重新修改');
  assert.equal(settingErrorMessage('temporarily_unavailable'), '设置保存失败，请重试');
  assert.equal(settingErrorMessage('contract_error'), '设置值无效，未保存');
});
