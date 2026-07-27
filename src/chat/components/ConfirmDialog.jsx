export default function ConfirmDialog({ title = '确认操作', message, confirmText = '确认', cancelText = '取消', onConfirm, onCancel }) {
  return (
    <div className="chat-dialog-backdrop" role="presentation" onMouseDown={onCancel}>
      <section className="chat-dialog" role="dialog" aria-modal="true" aria-label={title} onMouseDown={(event) => event.stopPropagation()}>
        <h3>{title}</h3>
        <p>{message}</p>
        <div className="chat-dialog-actions">
          <button type="button" className="chat-ghost-button" onClick={onCancel}>
            {cancelText}
          </button>
          <button type="button" className="chat-danger-button" onClick={onConfirm}>
            {confirmText}
          </button>
        </div>
      </section>
    </div>
  );
}
