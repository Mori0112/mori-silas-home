export default function Home({ onOpenChat }) {
  return (
    <section className="home-page" aria-label="主页">
      <p className="home-kicker">Mori & Silas</p>
      <h2>欢迎回家</h2>
      <button type="button" className="home-chat-button" onClick={onOpenChat}>
        进聊天
      </button>
    </section>
  );
}
