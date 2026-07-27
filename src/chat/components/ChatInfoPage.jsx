import { useState } from 'react';
import LineIcon from './LineIcon.jsx';
import { BACKGROUND_PRESETS, DEFAULT_AI_NAME, USER_STATUS_OPTIONS } from '../chatTypes.js';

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

function MenuRow({ icon, title, value, onClick, children }) {
  if (children) {
    return (
      <div className="info-menu-row info-menu-row-static">
        <span className="info-menu-icon">
          <LineIcon name={icon} />
        </span>
        <span className="info-menu-title">{title}</span>
        {children}
      </div>
    );
  }

  return (
    <button type="button" className="info-menu-row" onClick={onClick}>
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

export default function ChatInfoPage({ page, settings, aiName, onBackChat, onOpenPage, onUpdateSettings }) {
  const [remarkDraft, setRemarkDraft] = useState(settings.remark);
  const [statusDraft, setStatusDraft] = useState(settings.userCustomStatus);
  const [nudgeDraft, setNudgeDraft] = useState(settings.nudgeSuffix);

  if (page === 'remark') {
    return (
      <PageShell title="备注" onBack={() => onOpenPage('info')}>
        <div className="setting-panel">
          <label>
            <span>备注名</span>
            <input value={remarkDraft} placeholder={DEFAULT_AI_NAME} onChange={(event) => setRemarkDraft(event.target.value)} />
          </label>
          <div className="setting-actions">
            <button type="button" className="setting-secondary" onClick={() => setRemarkDraft('')}>
              清除备注
            </button>
            <button type="button" className="setting-primary" onClick={() => onUpdateSettings({ remark: remarkDraft.trim() })}>
              保存
            </button>
          </div>
        </div>
      </PageShell>
    );
  }

  if (page === 'status') {
    const currentStatus = settings.userStatus === '自定义' ? settings.userCustomStatus || '自定义' : settings.userStatus;

    return (
      <PageShell title="我的状态" onBack={() => onOpenPage('info')}>
        <div className="status-setting-grid">
          {USER_STATUS_OPTIONS.map((status) => (
            <button
              key={status}
              type="button"
              className={settings.userStatus === status ? 'is-selected' : ''}
              onClick={() => onUpdateSettings({ userStatus: status })}
            >
              <LineIcon name={status === '忙碌' ? 'coffee' : status === '休息中' ? 'moon' : status === '想安静' ? 'book' : 'smile'} />
              <span>{status}</span>
            </button>
          ))}
        </div>
        {settings.userStatus === '自定义' && (
          <div className="setting-panel">
            <label>
              <span>自定义状态</span>
              <input value={statusDraft} placeholder="写一个状态" onChange={(event) => setStatusDraft(event.target.value)} />
            </label>
            <button type="button" className="setting-primary" onClick={() => onUpdateSettings({ userCustomStatus: statusDraft.trim() })}>
              保存
            </button>
          </div>
        )}
        <div className="setting-panel">
          <p className="setting-preview">当前：{currentStatus}</p>
          <button
            type="button"
            className="setting-secondary"
            onClick={() => onUpdateSettings({ userStatus: '', userCustomStatus: '' })}
          >
            清除当前状态
          </button>
        </div>
      </PageShell>
    );
  }

  if (page === 'background') {
    const handleBackgroundFile = (file) => {
      if (!file) return;
      const reader = new FileReader();
      reader.onload = () => onUpdateSettings({ customBackground: reader.result, backgroundId: 'custom' });
      reader.readAsDataURL(file);
    };

    return (
      <PageShell title="聊天背景" onBack={() => onOpenPage('info')}>
        <div className="background-setting-grid">
          {BACKGROUND_PRESETS.map((background) => (
            <button
              key={background.id}
              type="button"
              className={settings.backgroundId === background.id && !settings.customBackground ? 'is-selected' : ''}
              onClick={() => onUpdateSettings({ backgroundId: background.id, customBackground: '' })}
            >
              <LineIcon name="image" />
              <span>{background.name}</span>
            </button>
          ))}
          <label className={settings.customBackground ? 'is-selected' : ''}>
            <LineIcon name="image" />
            <span>本地图片</span>
            <input type="file" accept="image/*" hidden onChange={(event) => handleBackgroundFile(event.target.files?.[0])} />
          </label>
        </div>
      </PageShell>
    );
  }

  if (page === 'nudge') {
    const preview = `我 拍了拍${aiName}${nudgeDraft || ''}`;

    return (
      <PageShell title="拍一拍设置" onBack={() => onOpenPage('info')}>
        <div className="setting-panel">
          <p className="setting-preview">{preview}</p>
          <label>
            <span>后缀</span>
            <input value={nudgeDraft} placeholder="例如：的肩膀" onChange={(event) => setNudgeDraft(event.target.value)} />
          </label>
          <div className="setting-actions">
            <button type="button" className="setting-secondary" onClick={() => setNudgeDraft('')}>
              恢复默认
            </button>
            <button type="button" className="setting-primary" onClick={() => onUpdateSettings({ nudgeSuffix: nudgeDraft })}>
              保存
            </button>
          </div>
        </div>
      </PageShell>
    );
  }

  const userStatus = settings.userStatus === '自定义' ? settings.userCustomStatus || '自定义' : settings.userStatus || '未设置';

  return (
    <PageShell title="聊天信息" onBack={onBackChat}>
      <div className="info-menu-list">
        <MenuRow icon="note" title="备注" value={aiName} onClick={() => onOpenPage('remark')} />
        <MenuRow icon="user" title="我的状态" value={userStatus} onClick={() => onOpenPage('status')} />
        <MenuRow icon="search" title="查找聊天记录" onClick={() => onOpenPage('search')} />
        <MenuRow icon="image" title="聊天背景" value={settings.customBackground ? '本地图片' : BACKGROUND_PRESETS.find((item) => item.id === settings.backgroundId)?.name} onClick={() => onOpenPage('background')} />
        <MenuRow icon="heart" title="拍一拍设置" value={settings.nudgeSuffix || '默认'} onClick={() => onOpenPage('nudge')} />
        <MenuRow icon="bell" title="消息免打扰">
          <label className="info-row-switch" onClick={(event) => event.stopPropagation()}>
            <input type="checkbox" checked={settings.muted} onChange={(event) => onUpdateSettings({ muted: event.target.checked })} />
            <span />
          </label>
        </MenuRow>
      </div>
    </PageShell>
  );
}
