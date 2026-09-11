import { useEffect, useState } from 'react';
import LineIcon from './LineIcon.jsx';
import { BACKGROUND_PRESETS, DEFAULT_AI_NAME, USER_STATUS_OPTIONS } from '../chatTypes.js';
import {
  clearUserStatusFromEditor,
  isSettingsEntryDisabled,
  selectUserStatusFromEditor,
} from '../settingsState.js';

function PageShell({ title, onBack, children }) {
  return (
    <section className="chat-info-page">
      <header className="chat-info-header">
        <button type="button" onClick={onBack} aria-label="返回">
          ‹
        </button>
        <h2>{title}</h2>
      </header>
      <div className="chat-info-content">{children}</div>
    </section>
  );
}

function MenuRow({ icon, title, value, onClick, disabled = false, children }) {
  if (children) {
    return (
      <div
        className={`info-menu-row info-menu-row-static${disabled ? ' is-disabled' : ''}`}
        aria-disabled={disabled || undefined}
      >
        <span className="info-menu-icon">
          <LineIcon name={icon} />
        </span>
        <span className="info-menu-title">{title}</span>
        {children}
      </div>
    );
  }

  return (
    <button type="button" className="info-menu-row" disabled={disabled} onClick={onClick}>
      <span className="info-menu-icon">
        <LineIcon name={icon} />
      </span>
      <span className="info-menu-title">{title}</span>
      <span className="info-menu-value">{value}</span>
      <span className="info-menu-arrow">
        <LineIcon name="arrow" size={16} />
      </span>
    </button>
  );
}

function SettingsAvailability({ state, onRetry }) {
  if (state === 'ready') return null;
  return (
    <div className={`settings-availability settings-availability-${state}`} role="status">
      <strong>{state === 'loading' ? '设置正在加载…' : '设置暂时不可用'}</strong>
      <span>{state === 'loading' ? '正在读取会话和同步设置。' : '当前只显示临时安全值，设置编辑已禁用。'}</span>
      {state === 'error' && (
        <button type="button" onClick={onRetry}>
          重试
        </button>
      )}
    </div>
  );
}

function SettingFeedback({ state, onRetry }) {
  if (!state?.saving && !state?.error) return null;
  return (
    <p className={`setting-feedback ${state.error ? 'is-error' : ''}`} role="status">
      <span>{state.saving ? '正在保存…' : state.error}</span>
      {state.retryable && !state.saving && (
        <button type="button" onClick={onRetry}>
          重试
        </button>
      )}
    </p>
  );
}

export default function ChatInfoPage({
  page,
  settings,
  settingsReady,
  settingsLoadState,
  settingStates,
  backgroundOverlay,
  aiName,
  onBackChat,
  onOpenPage,
  onRetrySettings,
  onSaveSetting,
  onRetrySetting,
  onRetryCustomStatus,
  onSaveCustomStatus,
  onSelectUserStatus,
  onClearUserStatus,
  onUseLocalBackground,
  onDisableLocalBackground,
  onSelectBackgroundPreset,
  legacyRecordStatus,
}) {
  const [remarkDraft, setRemarkDraft] = useState(settings.remark);
  const [remarkDirty, setRemarkDirty] = useState(false);
  const [statusDraft, setStatusDraft] = useState(settings.userCustomStatus);
  const [statusDirty, setStatusDirty] = useState(false);
  const [editingCustomStatus, setEditingCustomStatus] = useState(settings.userStatus === '自定义');
  const [nudgeDraft, setNudgeDraft] = useState(settings.nudgeSuffix);
  const [nudgeDirty, setNudgeDirty] = useState(false);

  useEffect(() => {
    if (!remarkDirty) setRemarkDraft(settings.remark);
  }, [settings.remark, remarkDirty]);

  useEffect(() => {
    if (!statusDirty) setStatusDraft(settings.userCustomStatus);
    if (settings.userStatus === '自定义') setEditingCustomStatus(true);
  }, [settings.userCustomStatus, settings.userStatus, statusDirty]);

  useEffect(() => {
    if (!nudgeDirty) setNudgeDraft(settings.nudgeSuffix);
  }, [settings.nudgeSuffix, nudgeDirty]);

  const availability = <SettingsAvailability state={settingsLoadState} onRetry={onRetrySettings} />;
  const isSaving = (key) => settingStates[key]?.saving === true;
  const editDisabled = (key) => !settingsReady || isSaving(key);

  if (page === 'remark') {
    const saveRemark = async () => {
      const result = await onSaveSetting('remark', remarkDraft);
      if (result.ok) setRemarkDirty(false);
    };
    return (
      <PageShell title="备注" onBack={() => onOpenPage('info')}>
        {availability}
        <div className="setting-panel">
          <label>
            <span>备注名</span>
            <input
              value={remarkDraft}
              disabled={editDisabled('remark')}
              placeholder={DEFAULT_AI_NAME}
              onChange={(event) => {
                setRemarkDraft(event.target.value);
                setRemarkDirty(true);
              }}
            />
          </label>
          <div className="setting-actions">
            <button type="button" className="setting-secondary" disabled={editDisabled('remark')} onClick={() => {
              setRemarkDraft('');
              setRemarkDirty(true);
            }}>
              清除备注
            </button>
            <button type="button" className="setting-primary" disabled={editDisabled('remark')} onClick={saveRemark}>
              保存
            </button>
          </div>
          <SettingFeedback state={settingStates.remark} onRetry={() => onRetrySetting('remark')} />
        </div>
      </PageShell>
    );
  }

  if (page === 'status') {
    const currentStatus = settings.userStatus === '自定义' ? settings.userCustomStatus || '自定义' : settings.userStatus;
    const statusSaving = isSaving('userStatus') || isSaving('userCustomStatus');
    const chooseStatus = (status) => selectUserStatusFromEditor(
      status,
      onSelectUserStatus,
      setEditingCustomStatus,
    );
    const clearCurrentStatus = () => clearUserStatusFromEditor(
      onClearUserStatus,
      setEditingCustomStatus,
    );
    const saveCustomStatus = async () => {
      const result = await onSaveCustomStatus(statusDraft);
      if (result.ok) setStatusDirty(false);
    };
    const retryCustomStatus = async (failedKey) => {
      const result = await onRetryCustomStatus(failedKey);
      if (result.ok) setStatusDirty(false);
    };

    return (
      <PageShell title="我的状态" onBack={() => onOpenPage('info')}>
        {availability}
        <div className="status-setting-grid">
          {USER_STATUS_OPTIONS.map((status) => (
            <button
              key={status}
              type="button"
              disabled={!settingsReady || statusSaving}
              className={(status === '自定义' ? editingCustomStatus : settings.userStatus === status && !editingCustomStatus) ? 'is-selected' : ''}
              onClick={() => chooseStatus(status)}
            >
              <LineIcon name={status === '忙碌' ? 'coffee' : status === '休息中' ? 'moon' : status === '想安静' ? 'book' : 'smile'} />
              <span>{status}</span>
            </button>
          ))}
        </div>
        {editingCustomStatus && (
          <div className="setting-panel">
            <label>
              <span>自定义状态</span>
              <input
                value={statusDraft}
                disabled={!settingsReady || statusSaving}
                placeholder="写一个状态"
                onChange={(event) => {
                  setStatusDraft(event.target.value);
                  setStatusDirty(true);
                }}
              />
            </label>
            <button type="button" className="setting-primary" disabled={!settingsReady || statusSaving} onClick={saveCustomStatus}>
              保存
            </button>
            <SettingFeedback state={settingStates.userCustomStatus} onRetry={() => retryCustomStatus('userCustomStatus')} />
            <SettingFeedback state={settingStates.userStatus} onRetry={() => retryCustomStatus('userStatus')} />
          </div>
        )}
        <div className="setting-panel">
          <p className="setting-preview">当前：{currentStatus}</p>
          <button
            type="button"
            className="setting-secondary"
            disabled={editDisabled('userStatus')}
            onClick={clearCurrentStatus}
          >
            清除当前状态
          </button>
          {!editingCustomStatus && (
            <SettingFeedback state={settingStates.userStatus} onRetry={() => onRetrySetting('userStatus')} />
          )}
        </div>
      </PageShell>
    );
  }

  if (page === 'background') {
    const handleBackgroundFile = (file) => {
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => {
        if (typeof reader.result === 'string') onUseLocalBackground(reader.result);
      };
      reader.readAsDataURL(file);
    };

    return (
      <PageShell title="聊天背景" onBack={() => onOpenPage('info')}>
        {availability}
        <div className="background-setting-grid">
          {BACKGROUND_PRESETS.map((background) => (
            <button
              key={background.id}
              type="button"
              disabled={editDisabled('backgroundId')}
              className={settings.backgroundId === background.id && !backgroundOverlay.enabled ? 'is-selected' : ''}
              onClick={() => onSelectBackgroundPreset(background.id)}
            >
              <LineIcon name="image" />
              <span>{background.name}</span>
            </button>
          ))}
          <label className={backgroundOverlay.enabled ? 'is-selected' : ''}>
            <LineIcon name="image" />
            <span>本地图片</span>
            <input type="file" accept="image/*" hidden onChange={(event) => handleBackgroundFile(event.target.files?.[0])} />
          </label>
        </div>
        {backgroundOverlay.enabled && (
          <div className="setting-panel">
            <p className="setting-preview">当前使用本机图片；服务器背景预设没有被改写。</p>
            <button type="button" className="setting-secondary" onClick={onDisableLocalBackground}>
              取消本地图片
            </button>
          </div>
        )}
        <div className="settings-feedback-shell">
          <SettingFeedback state={settingStates.backgroundId} onRetry={() => onRetrySetting('backgroundId')} />
        </div>
      </PageShell>
    );
  }

  if (page === 'nudge') {
    const preview = `我 拍了拍${aiName}${nudgeDraft || ''}`;
    const saveNudge = async () => {
      const result = await onSaveSetting('nudgeSuffix', nudgeDraft);
      if (result.ok) setNudgeDirty(false);
    };

    return (
      <PageShell title="拍一拍设置" onBack={() => onOpenPage('info')}>
        {availability}
        <div className="setting-panel">
          <p className="setting-preview">{preview}</p>
          <label>
            <span>后缀</span>
            <input
              value={nudgeDraft}
              disabled={editDisabled('nudgeSuffix')}
              placeholder="例如：的肩膀"
              onChange={(event) => {
                setNudgeDraft(event.target.value);
                setNudgeDirty(true);
              }}
            />
          </label>
          <div className="setting-actions">
            <button type="button" className="setting-secondary" disabled={editDisabled('nudgeSuffix')} onClick={() => {
              setNudgeDraft('');
              setNudgeDirty(true);
            }}>
              恢复默认
            </button>
            <button type="button" className="setting-primary" disabled={editDisabled('nudgeSuffix')} onClick={saveNudge}>
              保存
            </button>
          </div>
          <SettingFeedback state={settingStates.nudgeSuffix} onRetry={() => onRetrySetting('nudgeSuffix')} />
        </div>
      </PageShell>
    );
  }

  const userStatus = settings.userStatus === '自定义' ? settings.userCustomStatus || '自定义' : settings.userStatus;
  const backgroundName = backgroundOverlay.enabled
    ? '本地图片'
    : BACKGROUND_PRESETS.find((item) => item.id === settings.backgroundId)?.name;

  return (
    <PageShell title="聊天信息" onBack={onBackChat}>
      {availability}
      <div className="info-menu-list">
        <MenuRow
          icon="note"
          title="备注"
          value={aiName}
          disabled={isSettingsEntryDisabled(settingsReady, 'remark')}
          onClick={() => onOpenPage('remark')}
        />
        <MenuRow
          icon="user"
          title="我的状态"
          value={userStatus}
          disabled={isSettingsEntryDisabled(settingsReady, 'status')}
          onClick={() => onOpenPage('status')}
        />
        <MenuRow icon="search" title="查找聊天记录" onClick={() => onOpenPage('search')} />
        <MenuRow
          icon="file"
          title="旧本机记录（待导入）"
          value={legacyRecordStatus === 'unreadable' ? '无法读取' : '只读'}
          onClick={() => onOpenPage('legacy')}
        />
        <MenuRow icon="image" title="聊天背景" value={backgroundName} onClick={() => onOpenPage('background')} />
        <MenuRow
          icon="heart"
          title="拍一拍设置"
          value={settings.nudgeSuffix || '默认'}
          disabled={isSettingsEntryDisabled(settingsReady, 'nudge')}
          onClick={() => onOpenPage('nudge')}
        />
        <MenuRow icon="bell" title="消息免打扰" disabled={isSettingsEntryDisabled(settingsReady, 'muted')}>
          <label className="info-row-switch" onClick={(event) => event.stopPropagation()}>
            <input
              type="checkbox"
              disabled={editDisabled('muted')}
              checked={settings.muted}
              onChange={(event) => onSaveSetting('muted', event.target.checked)}
            />
            <span />
          </label>
        </MenuRow>
      </div>
      <div className="settings-feedback-shell">
        <SettingFeedback state={settingStates.muted} onRetry={() => onRetrySetting('muted')} />
      </div>
    </PageShell>
  );
}
