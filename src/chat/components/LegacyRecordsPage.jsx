import { useMemo, useState } from 'react';
import { formatMessageTime } from '../chatTime.js';
import { MESSAGE_TYPES } from '../chatTypes.js';
import { formatFileSize } from '../fileMessage.js';

export default function LegacyRecordsPage({ records, onClose }) {
  const [keyword, setKeyword] = useState('');
  const messages = useMemo(() => {
    const query = keyword.trim();
    if (!query) return records.messages;
    return records.messages.filter((message) => {
      const text = [message.content, message.fileName, message.linkTitle, message.linkSource]
        .filter((value) => typeof value === 'string')
        .join('\n');
      return text.includes(query);
    });
  }, [keyword, records.messages]);

  return (
    <section className="search-page legacy-records-page">
      <header className="search-header">
        <button type="button" onClick={onClose} aria-label="返回聊天信息">‹</button>
        <h2>旧本机记录（待导入）</h2>
      </header>
      <div className="legacy-records-notice" role="status">
        <strong>仅保存在本机，尚未备份</strong>
        <span>这些记录不会混入服务器聊天，也不能在这里继续发送或执行消息操作。</span>
      </div>
      {records.status === 'unreadable' ? (
        <p className="search-empty">旧本机记录无法读取；服务器聊天不受影响。</p>
      ) : (
        <>
          <input className="search-input" value={keyword} placeholder="仅搜索旧本机记录" onChange={(event) => setKeyword(event.target.value)} />
          <div className="search-results">
            {messages.length === 0 && <p className="search-empty">没有旧本机记录。</p>}
            {messages.map((message, index) => (
              <article key={message.id || `legacy-${index}`} className="search-result search-result-static legacy-record">
                {message.type === MESSAGE_TYPES.IMAGE && message.mediaUrl && <img src={message.mediaUrl} alt={message.fileName || '旧图片'} />}
                {message.type === MESSAGE_TYPES.VIDEO && message.mediaUrl && <video src={message.mediaUrl} controls />}
                {message.type === MESSAGE_TYPES.FILE ? (
                  <>
                    <strong>{message.fileName || '旧文件'}</strong>
                    <span>{formatFileSize(message.fileSize)}</span>
                  </>
                ) : (
                  <strong>{message.content || message.fileName || '[旧媒体记录]'}</strong>
                )}
                {Number.isFinite(message.createdAt) && <em>{formatMessageTime(message.createdAt)}</em>}
              </article>
            ))}
          </div>
        </>
      )}
    </section>
  );
}
