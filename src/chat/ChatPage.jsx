import ChatHeader from './components/ChatHeader.jsx';
import ChatMessageList from './components/ChatMessageList.jsx';
import ChatComposer from './components/ChatComposer.jsx';
import ChatInfoPage from './components/ChatInfoPage.jsx';
import MessageActionMenu from './components/MessageActionMenu.jsx';
import ConfirmDialog from './components/ConfirmDialog.jsx';
import SearchChatPage from './components/SearchChatPage.jsx';
import LegacyRecordsPage from './components/LegacyRecordsPage.jsx';
import useChatController from './hooks/useChatController.js';

export default function ChatPage({ onBackHome }) {
  const chat = useChatController();

  if (chat.page === 'search') {
    return (
      <SearchChatPage
        state={chat.searchState}
        onSearch={chat.runSearch}
        onRetry={chat.retrySearch}
        onLoadMore={chat.loadMoreSearch}
        onClose={chat.closeSearch}
      />
    );
  }

  if (chat.page === 'legacy') {
    return <LegacyRecordsPage records={chat.legacyRecords} onClose={chat.closeSearch} />;
  }

  if (chat.page !== 'chat') {
    return (
      <ChatInfoPage
        page={chat.page}
        settings={chat.settings}
        settingsReady={chat.settingsReady}
        settingsLoadState={chat.settingsLoadState}
        settingStates={chat.settingStates}
        backgroundOverlay={chat.backgroundOverlay}
        aiName={chat.aiName}
        onBackChat={chat.backToChat}
        onOpenPage={chat.openPage}
        onRetrySettings={chat.retrySettings}
        onSaveSetting={chat.saveSetting}
        onRetrySetting={chat.retrySetting}
        onRetryCustomStatus={chat.retryCustomStatus}
        onSaveCustomStatus={chat.saveCustomStatus}
        onSelectUserStatus={chat.selectUserStatus}
        onClearUserStatus={chat.clearCurrentUserStatus}
        onUseLocalBackground={chat.useLocalBackground}
        onDisableLocalBackground={chat.disableLocalBackground}
        onSelectBackgroundPreset={chat.selectBackgroundPreset}
        legacyRecordStatus={chat.legacyRecords.status}
      />
    );
  }

  return (
    <section className={`chat-page ${chat.backgroundPresetClass}`} style={chat.backgroundStyle} onMouseDown={chat.closeMenuOnBlank}>
      <ChatHeader
        aiName={chat.aiName}
        aiStatus={chat.settings.aiStatus}
        muted={chat.settings.muted}
        onBack={onBackHome}
        onOpenSidebar={chat.openInfo}
        onNudge={chat.handleUserNudgeAi}
      />
      <ChatMessageList
        messages={chat.messages}
        aiName={chat.aiName}
        onRetry={chat.handleRetry}
        onOpenMenu={chat.handleOpenMenu}
        onScrollStart={chat.closeActionMenu}
        scrollTopRef={chat.scrollTopRef}
        timelineState={chat.timelineState}
        timelineError={chat.timelineError}
        onRetryTimeline={chat.retryTimeline}
        hasMore={chat.hasMore}
        isLoadingOlder={chat.isLoadingOlder}
        onLoadOlder={chat.loadOlderMessages}
      />
      {(chat.notice || chat.turnError || chat.messageActionError || chat.isMessageActionSaving) && (
        <div className="chat-operation-feedback" role="status">
          <span>{chat.turnError || chat.messageActionError || chat.notice || '正在保存消息操作…'}</span>
          {chat.activeTurn && !chat.isGenerating && <button type="button" onClick={chat.handleRetry}>重试</button>}
          {chat.notice && <button type="button" onClick={chat.clearNotice}>关闭</button>}
        </div>
      )}
      <ChatComposer
        draft={chat.draft}
        setDraft={chat.setDraft}
        replyTo={chat.replyTo}
        replySender={chat.replySender}
        onClearReply={chat.clearReply}
        onSendText={chat.handleSendText}
        onSubmitBatch={chat.submitBatchForReply}
        isGenerating={chat.isGenerating}
        onStopGenerating={chat.stopGenerating}
        onAttachmentUnavailable={chat.showAttachmentNotice}
      />
      <MessageActionMenu menu={chat.actionMenu} onAction={chat.handleMenuAction} onClose={chat.closeActionMenu} />
      {chat.confirmState && (
        <ConfirmDialog
          title={chat.confirmState.title}
          message={chat.confirmState.message}
          confirmText={chat.confirmState.confirmText}
          onCancel={chat.cancelConfirm}
          onConfirm={chat.confirmState.onConfirm}
        />
      )}
    </section>
  );
}
