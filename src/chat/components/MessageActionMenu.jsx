import LineIcon from './LineIcon.jsx';
import { CHAT_ROLES } from '../chatTypes.js';

const ACTIONS = {
  copy: { label: '复制', icon: 'copy' },
  quote: { label: '引用', icon: 'quote' },
  favorite: { label: '收藏', icon: 'star' },
  unfavorite: { label: '取消收藏', icon: 'star' },
  recall: { label: '撤回', icon: 'undo' },
  delete: { label: '删除', icon: 'trash' },
  regenerate: { label: '重新生成', icon: 'refresh' },
};

export default function MessageActionMenu({ menu, onAction, onClose }) {
  if (!menu) return null;

  const isAiMessage = menu.message.role === CHAT_ROLES.SILAS;
  const actionIds = ['copy', 'quote', menu.message.isFavorite ? 'unfavorite' : 'favorite'];
  if (!isAiMessage) actionIds.push('recall');
  actionIds.push('delete');
  if (isAiMessage) actionIds.push('regenerate');

  return (
    <div className="message-menu-backdrop" role="presentation" onMouseDown={onClose}>
      <div
        className={`message-action-menu ${menu.side === 'mine' ? 'align-right' : 'align-left'} ${menu.placement === 'below' ? 'is-below' : ''}`}
        style={{ left: menu.x, top: menu.y }}
        role="menu"
        aria-label="消息操作"
        onMouseDown={(event) => event.stopPropagation()}
      >
        {actionIds.map((id) => (
          <button key={id} type="button" role="menuitem" onClick={() => onAction(id, menu.message)}>
            <LineIcon name={ACTIONS[id].icon} size={15} />
            <span>{ACTIONS[id].label}</span>
          </button>
        ))}
      </div>
    </div>
  );
}
