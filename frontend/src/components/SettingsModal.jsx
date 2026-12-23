import Modal from './Modal';

/** Every change works at once and is remembered in this browser. */
export default function SettingsModal({ settings, onChange, onClose }) {
  return (
    <Modal title="Preferences" onClose={onClose}>
      <div className="modal-body">
        <div>
          <label htmlFor="theme">Theme</label>
          <select id="theme" className="text-input" value={settings.theme} onChange={(e) => onChange({ ...settings, theme: e.target.value })}>
            <option value="dark">Dark</option>
            <option value="light">Light</option>
            <option value="system">Like my computer</option>
          </select>
        </div>
        <label className="check">
          <input type="checkbox" checked={settings.steps} onChange={(e) => onChange({ ...settings, steps: e.target.checked })} />
          <span>Show the steps while a question is running<small>You see what the AI is doing, and the SQL as soon as it is written.</small></span>
        </label>
        <div className="modal-actions"><button className="btn btn-primary" onClick={onClose}>Done</button></div>
      </div>
    </Modal>
  );
}
