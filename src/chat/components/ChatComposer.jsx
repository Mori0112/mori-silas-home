import { useEffect, useRef, useState } from 'react';
import ReplyPreview from './ReplyPreview.jsx';
import LineIcon from './LineIcon.jsx';

export default function ChatComposer({
  draft,
  setDraft,
  replyTo,
  replySender,
  onClearReply,
  onSendText,
  onSubmitBatch,
  isGenerating,
  onStopGenerating,
  onAttachmentUnavailable,
}) {
  const [attachmentsOpen, setAttachmentsOpen] = useState(false);
  const composerRef = useRef(null);
  const textareaRef = useRef(null);

  useEffect(() => {
    const textarea = textareaRef.current;
    if (!textarea) return;

    textarea.style.height = 'auto';
    textarea.style.height = `${Math.min(textarea.scrollHeight, 126)}px`;
  }, [draft]);

  useEffect(() => {
    if (!attachmentsOpen) return undefined;

    const handlePointerDown = (event) => {
      if (!composerRef.current?.contains(event.target)) {
        setAttachmentsOpen(false);
      }
    };

    document.addEventListener('pointerdown', handlePointerDown);
    return () => document.removeEventListener('pointerdown', handlePointerDown);
  }, [attachmentsOpen]);

  const send = () => {
    if (!draft.trim()) return;
    onSendText(draft.trim());
    setAttachmentsOpen(false);
  };

  const handleKeyDown = (event) => {
    if (event.key === 'Enter' && !event.shiftKey) {
      event.preventDefault();
      send();
    }
  };

  const showAttachmentNotice = () => {
    setAttachmentsOpen(false);
    onAttachmentUnavailable();
  };

  const toggleAttachments = () => {
    const nextOpen = !attachmentsOpen;
    const list = document.querySelector('.chat-message-list');
    const wasNearBottom = list ? list.scrollHeight - list.scrollTop - list.clientHeight < 96 : false;

    setAttachmentsOpen(nextOpen);

    if (nextOpen && wasNearBottom) {
      window.requestAnimationFrame(() => {
        window.requestAnimationFrame(() => {
          const updatedList = document.querySelector('.chat-message-list');
          if (updatedList) {
            updatedList.scrollTop = updatedList.scrollHeight;
          }
        });
      });
    }
  };

  return (
    <footer ref={composerRef} className={`chat-composer ${attachmentsOpen ? 'attachments-open' : ''}`}>
      <ReplyPreview message={replyTo} senderName={replySender} onClose={onClearReply} />
      <div className="composer-float">
        <button
          type="button"
          className={`composer-icon-button ${attachmentsOpen ? 'is-active' : ''}`}
          onClick={toggleAttachments}
          aria-label="添加附件"
        >
          <LineIcon name={attachmentsOpen ? 'close' : 'plus'} />
        </button>
        <div className="composer-input-wrap">
          <textarea
            ref={textareaRef}
            value={draft}
            rows={1}
            placeholder="和哥哥说点什么……"
            onChange={(event) => setDraft(event.target.value)}
            onKeyDown={handleKeyDown}
          />
        </div>
        <button type="button" className="send-button" onClick={send} disabled={!draft.trim()} aria-label="发送">
          <LineIcon name="plane" />
        </button>
        <button
          type="button"
          className={`heart-button ${isGenerating ? 'is-stopping' : ''}`}
          onClick={isGenerating ? onStopGenerating : onSubmitBatch}
          aria-label={isGenerating ? '停止生成' : '让沈砚回复'}
        >
          <LineIcon name={isGenerating ? 'stop' : 'heart'} />
        </button>
      </div>
      {attachmentsOpen && (
        <div className="attachment-panel">
          <button type="button" className="attachment-tool" onClick={showAttachmentNotice}>
            <span>
              <LineIcon name="image" />
            </span>
            <em>图片 / 视频</em>
          </button>
          <button type="button" className="attachment-tool" onClick={showAttachmentNotice}>
            <span>
              <LineIcon name="file" />
            </span>
            <em>文件</em>
          </button>
        </div>
      )}
    </footer>
  );
}
