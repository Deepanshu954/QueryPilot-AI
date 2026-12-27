import { type FormEvent, useState } from 'react';
import type { Api } from '../../api/api';
import { Logo } from '../../ui/Logo';

export function Login({ api, onLogin }: { api: Api; onLogin: () => void }) {
  const [password, setPassword] = useState('');
  const [problem, setProblem] = useState('');
  const [busy, setBusy] = useState(false);

  const submit = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true);
    setProblem('');
    try {
      await api.login(password);
      onLogin();
    } catch (error) {
      setProblem((error as Error).message);
      setBusy(false);
    }
  };

  return (
    <main className="login">
      <form onSubmit={submit}>
        <h1><Logo size={40} /> QueryPilot</h1>
        <label className="field">Password<input type="password" autoComplete="current-password" autoFocus value={password} onChange={(event) => setPassword(event.target.value)} /><small>The password of this server. Whoever runs it can tell you.</small></label>
        {problem && <p className="note note-bad" role="alert">{problem}</p>}
        <button className="button button-route" disabled={busy || !password}>Log in</button>
      </form>
    </main>
  );
}
