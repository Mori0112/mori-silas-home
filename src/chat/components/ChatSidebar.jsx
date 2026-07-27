import { useState } from 'react';
import { AI_STATUS_OPTIONS, BACKGROUND_PRESETS, DEFAULT_AI_NAME, USER_STATUS_OPTIONS } from '../chatTypes.js';

export default function ChatSidebar({ open, settings, aiName, onClose, onUpdateSettings, onOpenSearch }) {
  const [localRemark, setLocalRemark] = useState(settings.remark);
  const [customStatus, setCustomStatus] = useState(settings.userCustomStatus);

  const saveRemark = () => {
    onUpdateSettings({ remark: localRemark.trim() });
  };

  const handleBackgroundFile = (file) => {
    if (!file) return;

    const reader = new FileReader();
    reader.onload = () => {
      onUpdateSettings({ customBackground: reader.result, backgroundId: 'custom' });
    };
    reader.readAsDataURL(file);
  };

  return (
    <div className={`chat-sidebar-layer ${open ? 'is-open' : ''}`} aria-hidden={!open}>
      <button type="button" className="sidebar-scrim" onClick={onClose} aria-label="关闭聊天信息" />
      <aside className="chat-sidebar" aria-label="聊天信息">
        <div className="sidebar-heading">
          <div>
            <strong>聊天信息</strong>
            <span>{aiName || DEFAULT_AI_NAME}</span>
          </div>
          <button type="button" onClick={onClose} aria-label="关闭">
            ×
          </button>
        </div>

        <section className="sidebar-section">
          <h3>备注</h3>
          <div className="sidebar-inline-form">
            <input value={localRemark} placeholder={DEFAULT_AI_NAME} onChange={(event) => setLocalRemark(event.target.value)} />
            <button type="button" onClick={saveRemark}>
              保存
            </button>
          </div>
        </section>

        <section className="sidebar-section">
          <button type="button" className="sidebar-entry" onClick={onOpenSearch}>
            查找聊天记录
          </button>
        </section>

        <section className="sidebar-section">
          <h3>聊天背景设置</h3>
          <div className="background-options">
            {BACKGROUND_PRESETS.map((background) => (
              <button
                key={background.id}
                type="button"
                className={settings.backgroundId === background.id ? 'is-selected' : ''}
                onClick={() => onUpdateSettings({ backgroundId: background.id, customBackground: '' })}
              >
                {background.name}
              </button>
            ))}
            <label className={settings.backgroundId === 'custom' ? 'is-selected' : ''}>
              本地图片
              <input type="file" accept="image/*" hidden onChange={(event) => handleBackgroundFile(event.target.files?.[0])} />
            </label>
          </div>
        </section>

        <section className="sidebar-section">
          <h3>拍一拍设置</h3>
          <input
            value={settings.nudgeSuffix}
            placeholder="例如：的肩膀"
            onChange={(event) => onUpdateSettings({ nudgeSuffix: event.target.value })}
          />
        </section>

        <section className="sidebar-section">
          <label className="sidebar-switch">
            <span>消息免打扰</span>
            <input type="checkbox" checked={settings.muted} onChange={(event) => onUpdateSettings({ muted: event.target.checked })} />
          </label>
        </section>

        <section className="sidebar-section">
          <h3>沈砚的状态</h3>
          <p className="sidebar-muted-text">当前：{settings.aiStatus}</p>
          <div className="status-chips">
            {AI_STATUS_OPTIONS.slice(0, 6).map((status) => (
              <span key={status}>{status}</span>
            ))}
          </div>
        </section>

        <section className="sidebar-section">
          <h3>我的状态</h3>
          <select value={settings.userStatus} onChange={(event) => onUpdateSettings({ userStatus: event.target.value })}>
            {USER_STATUS_OPTIONS.map((status) => (
              <option key={status} value={status}>
                {status}
              </option>
            ))}
          </select>
          {settings.userStatus === '自定义' && (
            <div className="sidebar-inline-form">
              <input value={customStatus} placeholder="写一个状态" onChange={(event) => setCustomStatus(event.target.value)} />
              <button type="button" onClick={() => onUpdateSettings({ userCustomStatus: customStatus.trim() })}>
                保存
              </button>
            </div>
          )}
        </section>
      </aside>
    </div>
  );
}
