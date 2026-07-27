export default function ReplyPreview({ message, senderName, onClose }) {
  if (!message) return null;

  return (
    <div className="reply-preview">
      <div>
        <span>{senderName}</span>
        <p>{message.content || message.fileName || '[非文本消息]'}</p>
      </div>
      <button type="button" onClick={onClose} aria-label="取消引用">
        ×
      </button>
    </div>
  );
}
