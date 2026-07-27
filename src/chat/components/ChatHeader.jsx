import { useRef } from 'react';

export default function ChatHeader({ aiName, aiStatus, muted, onBack, onOpenSidebar, onNudge }) {
  const lastTapRef = useRef(0);

  const handlePointerUp = () => {
    const now = Date.now();
    if (now - lastTapRef.current < 320) {
      onNudge();
    }
    lastTapRef.current = now;
  };

  return (
    <header className="chat-header">
      <button type="button" className="chat-header-button" onClick={onBack} aria-label="返回主页">
        ‹
      </button>
      <button type="button" className="chat-person" onDoubleClick={onNudge} onPointerUp={handlePointerUp}>
        <span className="chat-avatar" aria-hidden="true">
          砚
        </span>
        <span className="chat-person-text">
          <strong>{aiName}</strong>
          <small>
            {aiStatus}
            {muted ? ' · 免打扰' : ''}
          </small>
        </span>
      </button>
      <button type="button" className="chat-header-button chat-more-button" onClick={onOpenSidebar} aria-label="聊天信息">
        •••
      </button>
    </header>
  );
}
