import { useState } from 'react';
import { Lock } from 'lucide-react';
import { request } from '../lib/api';

export default function Login({ onLogin }) {
  const [password, setPassword] = useState('');
  const [error, setError] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (event) => {
    event.preventDefault();
    setBusy(true);
    setError('');
    try {
      onLogin(await request('/api/login', { method: 'POST', body: { password } }));
    } catch (problem) {
      setError(problem.message);
      setBusy(false);
    }
  };

  return (
    <main className="login">
      <form className="glass-panel login-box" onSubmit={submit}>
        <div className="login-icon"><Lock size={24} /></div>
        <h1>Analytics Copilot</h1>
        <p>Please enter the password of this server.</p>
        <label htmlFor="password">Password</label>
        <input id="password" className="text-input" type="password" autoComplete="current-password" value={password} onChange={(e) => setPassword(e.target.value)} />
        {error && <div className="problem" role="alert">{error}</div>}
        <button className="btn btn-primary wide" disabled={busy || !password}>Log in</button>
      </form>
    </main>
  );
}
