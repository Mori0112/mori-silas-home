import { useState } from 'react';
import { APP_CONFIG } from './config/appConfig.js';
import { clearLegacyDoorPasses, isDoorRememberedToday } from './utils/storage.js';
import SystemStatusBar from './components/SystemStatusBar.jsx';
import WelcomeGate from './components/WelcomeGate.jsx';
import EntryAnimation from './components/EntryAnimation.jsx';
import Home from './components/Home.jsx';
import ChatPage from './chat/ChatPage.jsx';

export default function App() {
  const [doorUnlocked, setDoorUnlocked] = useState(() => {
    clearLegacyDoorPasses(APP_CONFIG.storageKeys.doorPass);
    return isDoorRememberedToday(APP_CONFIG.storageKeys.doorPass);
  });
  const [view, setView] = useState(() => (isDoorRememberedToday(APP_CONFIG.storageKeys.doorPass) ? 'home' : 'gate'));

  const handleDoorOpened = () => {
    setDoorUnlocked(true);
    setView('entering');
  };

  const safeView = doorUnlocked || view === 'gate' || view === 'entering' ? view : 'gate';

  return (
    <div className="app-shell">
      <SystemStatusBar />
      <main className={`app-main ${safeView === 'chat' ? 'app-main-chat' : ''}`}>
        {safeView === 'gate' && <WelcomeGate onDoorOpened={handleDoorOpened} />}
        {safeView === 'entering' && <EntryAnimation onComplete={() => setView('home')} />}
        {safeView === 'home' && <Home onOpenChat={() => setView('chat')} />}
        {safeView === 'chat' && <ChatPage onBackHome={() => setView('home')} />}
      </main>
    </div>
  );
}
