import { useState } from 'react';
import { formatMessageTime } from '../chatTime.js';

export default function SearchChatPage({ state, onSearch, onRetry, onLoadMore, onClose }) {
  const [keyword, setKeyword] = useState(state.query);

  const submit = (event) => {
    event?.preventDefault();
    void onSearch(keyword);
  };

  return (
    <section className="search-page">
      <header className="search-header">
        <button type="button" onClick={onClose} aria-label="返回聊天信息">‹</button>
        <h2>查找服务器消息</h2>
      </header>
      <form className="server-search-form" onSubmit={submit}>
        <input
          className="search-input"
          value={keyword}
          maxLength={256}
          placeholder="输入关键词"
          onChange={(event) => setKeyword(event.target.value)}
        />
        <button type="submit" disabled={!keyword.trim() || state.status === 'loading'}>搜索</button>
      </form>
      <p className="search-scope-note">只搜索服务器主时间线中的当前可见消息。</p>
      <div className="search-results">
        {state.status === 'loading' && <p className="search-empty">正在搜索…</p>}
        {state.status === 'error' && (
          <div className="search-empty" role="status">
            <p>{state.error}</p>
            <button type="button" onClick={onRetry}>重试</button>
          </div>
        )}
        {state.status === 'ready' && state.items.length === 0 && <p className="search-empty">没有找到匹配消息。</p>}
        {state.items.map((message) => (
          <article key={message.id} className="search-result search-result-static">
            <strong>{message.content}</strong>
            <span>{message.originalRole === 'mori' ? '我' : '沈砚'}</span>
            <em>{formatMessageTime(message.createdAt)}</em>
          </article>
        ))}
        {state.status === 'ready' && state.hasMore && (
          <button type="button" className="load-more-search" onClick={onLoadMore}>加载更多</button>
        )}
      </div>
    </section>
  );
}
