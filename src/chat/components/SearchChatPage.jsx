import { useMemo, useState } from 'react';
import LineIcon from './LineIcon.jsx';
import { formatFileSize } from '../fileMessage.js';
import { formatMessageTime } from '../chatTime.js';
import { MESSAGE_TYPES } from '../chatTypes.js';

const CATEGORIES = [
  { id: 'text', label: '文字消息', icon: 'search' },
  { id: 'media', label: '图片 / 视频', icon: 'image' },
  { id: 'file', label: '文件', icon: 'file' },
  { id: 'link', label: '链接', icon: 'note' },
];

export default function SearchChatPage({ messages, onClose }) {
  const [activeCategory, setActiveCategory] = useState('');
  const [keyword, setKeyword] = useState('');
  const [preview, setPreview] = useState(null);

  const results = useMemo(() => {
    const visible = messages.filter((message) => message.status !== 'recalled');

    if (activeCategory === 'text') {
      const trimmed = keyword.trim();
      if (!trimmed) return [];
      return visible.filter((message) => message.type === MESSAGE_TYPES.TEXT && message.content.includes(trimmed));
    }
    if (activeCategory === 'media') {
      return visible.filter((message) => message.type === MESSAGE_TYPES.IMAGE || message.type === MESSAGE_TYPES.VIDEO);
    }
    if (activeCategory === 'file') {
      return visible.filter((message) => message.type === MESSAGE_TYPES.FILE);
    }
    if (activeCategory === 'link') {
      return visible.filter((message) => message.type === MESSAGE_TYPES.LINK);
    }
    return [];
  }, [activeCategory, keyword, messages]);

  const currentCategory = CATEGORIES.find((category) => category.id === activeCategory);

  const goBack = () => {
    if (activeCategory) {
      setActiveCategory('');
      setKeyword('');
      return;
    }
    onClose();
  };

  return (
    <section className="search-page">
      <header className="search-header">
        <button type="button" onClick={goBack} aria-label={activeCategory ? '返回查找首页' : '返回聊天'}>
          ‹
        </button>
        <h2>{currentCategory?.label ?? '查找聊天记录'}</h2>
      </header>

      {!activeCategory && (
        <div className="search-home">
          <input
            className="search-input"
            value={keyword}
            placeholder="搜索文字消息"
            onChange={(event) => {
              setKeyword(event.target.value);
              if (event.target.value.trim()) {
                setActiveCategory('text');
              }
            }}
          />
          <div className="search-category-list">
            {CATEGORIES.map((category) => (
              <button
                key={category.id}
                type="button"
                className="search-category-row"
                onClick={() => {
                  setActiveCategory(category.id);
                }}
              >
                <span>
                  <LineIcon name={category.icon} />
                </span>
                <strong>{category.label}</strong>
                <LineIcon name="arrow" size={16} />
              </button>
            ))}
          </div>
        </div>
      )}

      {activeCategory && (
        <>
          {activeCategory === 'text' && (
            <input className="search-input" value={keyword} placeholder="输入关键词后搜索" onChange={(event) => setKeyword(event.target.value)} />
          )}
          <div className="search-results">
            {results.length === 0 && (
              <p className="search-empty">
                {activeCategory === 'text' && !keyword.trim() ? '输入关键词后显示匹配结果。' : '暂时没有对应记录。'}
              </p>
            )}
            {results.map((message) => (
              <button key={message.id} type="button" className="search-result" onClick={() => setPreview(message)}>
                {activeCategory === 'media' && (
                  <>
                    {message.type === MESSAGE_TYPES.IMAGE && message.mediaUrl ? <img src={message.mediaUrl} alt={message.fileName || '图片'} /> : <span>视频</span>}
                    <em>{formatMessageTime(message.createdAt)}</em>
                  </>
                )}
                {activeCategory === 'file' && (
                  <>
                    <strong>{message.fileName}</strong>
                    <span>
                      {message.fileType} · {formatFileSize(message.fileSize)}
                    </span>
                    <em>{formatMessageTime(message.createdAt)}</em>
                  </>
                )}
                {activeCategory === 'link' && (
                  <>
                    <strong>{message.linkTitle || message.content}</strong>
                    <span>{message.linkSource || message.content}</span>
                    <em>{formatMessageTime(message.createdAt)}</em>
                  </>
                )}
                {activeCategory === 'text' && (
                  <>
                    <strong>{message.content}</strong>
                    <em>{formatMessageTime(message.createdAt)}</em>
                  </>
                )}
              </button>
            ))}
          </div>
        </>
      )}

      {preview && (
        <div className="media-preview" role="presentation" onMouseDown={() => setPreview(null)}>
          <div onMouseDown={(event) => event.stopPropagation()}>
            {preview.type === MESSAGE_TYPES.IMAGE && preview.mediaUrl && <img src={preview.mediaUrl} alt={preview.fileName || '图片'} />}
            {preview.type === MESSAGE_TYPES.VIDEO && preview.mediaUrl && <video src={preview.mediaUrl} controls />}
            {(!preview.mediaUrl || (preview.type !== MESSAGE_TYPES.IMAGE && preview.type !== MESSAGE_TYPES.VIDEO)) && <p>{preview.content}</p>}
          </div>
        </div>
      )}
    </section>
  );
}
