import ChatHeader from './components/ChatHeader.jsx';
import ChatMessageList from './components/ChatMessageList.jsx';
import ChatComposer from './components/ChatComposer.jsx';
import ChatInfoPage from './components/ChatInfoPage.jsx';
import MessageActionMenu from './components/MessageActionMenu.jsx';
import ConfirmDialog from './components/ConfirmDialog.jsx';
import SearchChatPage from './components/SearchChatPage.jsx';
import useChatController from './hooks/useChatController.js';

export default function ChatPage({ onBackHome }) {
  const chat = useChatController();

  if (chat.page === 'search') {
    return <SearchChatPage messages={chat.messages} onClose={chat.closeSearch} />;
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
      />
      <ChatComposer
        draft={chat.draft}
        setDraft={chat.setDraft}
        replyTo={chat.replyTo}
        replySender={chat.replySender}
        onClearReply={chat.clearReply}
        onSendText={chat.handleSendText}
        onSendFile={chat.handleSendFile}
        onSubmitBatch={chat.submitBatchForMockReply}
        isGenerating={chat.isGenerating}
        onStopGenerating={chat.stopGenerating}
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
