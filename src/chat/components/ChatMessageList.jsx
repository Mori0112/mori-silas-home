import { useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react';
import ChatMessageItem from './ChatMessageItem.jsx';
import { formatDateDivider, formatMessageTime, shouldShowDate, shouldShowTime } from '../chatTime.js';
import { CHAT_ROLES } from '../chatTypes.js';

export default function ChatMessageList({
  messages,
  aiName,
  onOpenMenu,
  onRetry,
  onScrollStart,
  scrollTopRef,
  timelineState,
  timelineError,
  onRetryTimeline,
  hasMore,
  isLoadingOlder,
  onLoadOlder,
}) {
  const scrollerRef = useRef(null);
  const nearBottomRef = useRef(true);
  const didInitialScrollRef = useRef(false);
  const previousMessagesRef = useRef(messages);
  const previousScrollHeightRef = useRef(0);
  const [showBottomButton, setShowBottomButton] = useState(false);

  const messagesById = useMemo(() => new Map(messages.map((message) => [message.id, message])), [messages]);

  const syncNearBottom = (scroller) => {
    const threshold = Math.max(160, scroller.clientHeight * 0.2);
    const distanceFromBottom = scroller.scrollHeight - scroller.scrollTop - scroller.clientHeight;
    const nearBottom = distanceFromBottom <= threshold;
    nearBottomRef.current = nearBottom;
    setShowBottomButton(!nearBottom);
  };

  const scrollToBottom = () => {
    const scroller = scrollerRef.current;
    if (!scroller) return;

    scroller.scrollTop = scroller.scrollHeight;
    nearBottomRef.current = true;
    setShowBottomButton(false);
    if (scrollTopRef) {
      scrollTopRef.current = scroller.scrollTop;
    }
  };

  useLayoutEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller) return;

    if (!didInitialScrollRef.current) {
      if (Number.isFinite(scrollTopRef?.current)) {
        scroller.scrollTop = scrollTopRef.current;
        syncNearBottom(scroller);
      } else {
        scrollToBottom();
      }
      didInitialScrollRef.current = true;
      previousMessagesRef.current = messages;
      previousScrollHeightRef.current = scroller.scrollHeight;
      return;
    }

    const previousMessages = previousMessagesRef.current;
    const previousFirstId = previousMessages[0]?.id;
    const previousLastId = previousMessages.at(-1)?.id;
    const isOlderPagePrepend = previousFirstId
      && messages.findIndex((message) => message.id === previousFirstId) > 0
      && messages.at(-1)?.id === previousLastId;
    if (isOlderPagePrepend) {
      scroller.scrollTop += scroller.scrollHeight - previousScrollHeightRef.current;
      previousMessagesRef.current = messages;
      previousScrollHeightRef.current = scroller.scrollHeight;
      syncNearBottom(scroller);
      return;
    }

    const wasNearBottom = nearBottomRef.current;
    const previousIds = new Set(previousMessagesRef.current.map((message) => message.id));
    const addedMessages = messages.filter((message) => !previousIds.has(message.id));
    const hasNewUserMessage = addedMessages.some((message) => message.role === CHAT_ROLES.MORI);

    if (hasNewUserMessage || (addedMessages.length > 0 && wasNearBottom)) {
      scrollToBottom();
    }

    previousMessagesRef.current = messages;
    previousScrollHeightRef.current = scroller.scrollHeight;
  }, [messages]);

  useEffect(() => {
    const scroller = scrollerRef.current;
    if (!scroller || typeof ResizeObserver === 'undefined') return undefined;

    const observer = new ResizeObserver(() => {
      if (nearBottomRef.current) {
        scrollToBottom();
      }
    });

    observer.observe(scroller);
    scroller.querySelectorAll('.message-block, .empty-chat').forEach((element) => observer.observe(element));

    return () => observer.disconnect();
  }, [messages]);

  const handleScroll = () => {
    const scroller = scrollerRef.current;
    if (!scroller) return;

    if (scrollTopRef) {
      scrollTopRef.current = scroller.scrollTop;
    }
    onScrollStart?.();
    syncNearBottom(scroller);
  };

  return (
    <section className="chat-message-shell">
      <div className="chat-message-list" ref={scrollerRef} onScroll={handleScroll} aria-label="聊天消息">
        {timelineState === 'loading' && messages.length === 0 && (
          <div className="timeline-availability" role="status">
            <strong>正在加载服务器消息…</strong>
          </div>
        )}
        {timelineState === 'error' && (
          <div className="timeline-availability is-error" role="status">
            <strong>{timelineError || '消息暂时不可用'}</strong>
            <button type="button" onClick={onRetryTimeline}>重试</button>
          </div>
        )}
        {timelineState === 'ready' && hasMore && (
          <button type="button" className="load-older-messages" disabled={isLoadingOlder} onClick={onLoadOlder}>
            {isLoadingOlder ? '正在加载更早消息…' : '加载更早消息'}
          </button>
        )}
        {timelineState === 'ready' && messages.length === 0 && (
          <div className="empty-chat">
            <p>这里还很安静。</p>
            <span>可以先发一条消息，或者点爱心让沈砚回应这一批话。</span>
          </div>
        )}
        {messages.map((message, index) => {
          const previous = messages[index - 1];
          const showDate = shouldShowDate(previous, message);
          const showTime = shouldShowTime(previous, message);

          return (
            <div key={message.id} className="message-block">
              {showDate && <div className="date-divider">{formatDateDivider(message.createdAt)}</div>}
              {!showDate && showTime && <div className="time-divider">{formatMessageTime(message.createdAt)}</div>}
              <ChatMessageItem
                message={message}
                quotedMessage={message.replyToId ? messagesById.get(message.replyToId) : null}
                aiName={aiName}
                onOpenMenu={onOpenMenu}
                onRetry={onRetry}
              />
            </div>
          );
        })}
      </div>
      {showBottomButton && (
        <button type="button" className="back-to-bottom" onClick={scrollToBottom}>
          回到底部
        </button>
      )}
    </section>
  );
}
