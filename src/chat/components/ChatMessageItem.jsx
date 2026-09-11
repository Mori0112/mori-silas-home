import { formatFileSize } from '../fileMessage.js';
import { CHAT_ROLES, MESSAGE_TYPES } from '../chatTypes.js';

function senderLabel(role, aiName) {
  if (role === CHAT_ROLES.SILAS) return aiName;
  if (role === CHAT_ROLES.MORI) return '我';
  return '';
}

export default function ChatMessageItem({ message, quotedMessage, aiName, onOpenMenu, onRetry }) {
  if (message.role === CHAT_ROLES.SYSTEM || message.type === MESSAGE_TYPES.RECALL || message.type === MESSAGE_TYPES.NUDGE) {
    return (
      <div className="system-message">
        <span>{message.content}</span>
      </div>
    );
  }

  const isMine = message.role === CHAT_ROLES.MORI;
  let holdTimer;

  const openMenu = (event, bubbleElement = event.currentTarget) => {
    event.preventDefault();
    if (!message.isServerConfirmed) return;
    onOpenMenu(message, bubbleElement.getBoundingClientRect(), isMine ? 'mine' : 'ai');
  };

  const handleTouchStart = (event) => {
    const bubbleElement = event.currentTarget;
    if (!message.isServerConfirmed) return;
    holdTimer = window.setTimeout(() => {
      onOpenMenu(message, bubbleElement.getBoundingClientRect(), isMine ? 'mine' : 'ai');
    }, 520);
  };

  const clearTouch = () => {
    window.clearTimeout(holdTimer);
  };

  return (
    <article className={`message-row ${isMine ? 'message-row-mine' : 'message-row-ai'}`}>
      <div
        className={`message-bubble ${message.status === 'failed' ? 'message-failed' : ''}`}
        onContextMenu={openMenu}
        onTouchStart={handleTouchStart}
        onTouchEnd={clearTouch}
        onTouchCancel={clearTouch}
      >
        {(quotedMessage || message.replyPreview) && (
          <div className="quoted-block">
            <strong>{quotedMessage ? senderLabel(quotedMessage.role, aiName) : senderLabel(message.replyPreview?.role, aiName)}</strong>
            <span>
              {quotedMessage?.content
                || quotedMessage?.fileName
                || message.replyPreview?.content
                || '原消息不可用'}
            </span>
          </div>
        )}
        {message.type === MESSAGE_TYPES.IMAGE && message.mediaUrl && <img className="chat-media" src={message.mediaUrl} alt={message.fileName || '图片'} />}
        {message.type === MESSAGE_TYPES.VIDEO && message.mediaUrl && <video className="chat-media" src={message.mediaUrl} controls />}
        {message.type === MESSAGE_TYPES.FILE && (
          <div className="file-card">
            <strong>{message.fileName}</strong>
            <span>
              {message.fileType} · {formatFileSize(message.fileSize)}
            </span>
          </div>
        )}
        {message.type === MESSAGE_TYPES.LINK && (
          <a className="link-card" href={message.content} target="_blank" rel="noreferrer">
            <strong>{message.linkTitle || message.content}</strong>
            <span>{message.linkSource || message.content}</span>
          </a>
        )}
        {message.type === MESSAGE_TYPES.TEXT && <p>{message.content}</p>}
      </div>
      <div className="message-meta">
        {message.isFavorite && <span>已收藏</span>}
        {message.status === 'sending' && <span>发送中</span>}
        {message.status === 'failed' && (
          <button type="button" onClick={() => onRetry(message)}>
            发送失败，重试
          </button>
        )}
      </div>
    </article>
  );
}
