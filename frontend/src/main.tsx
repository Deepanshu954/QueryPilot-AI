import '@fontsource-variable/atkinson-hyperlegible-mono/index.css';
import '@fontsource-variable/atkinson-hyperlegible-next/index.css';
import '@fontsource-variable/gabarito/index.css';
import './styles/tokens.css';
import './styles/base.css';
import './styles/shell.css';
import './styles/start.css';
import './styles/answer.css';
import './styles/charts.css';
import './styles/data.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import App from './App';
import { Boundary } from './ui/Boundary';

const broken = (
  <p className="note note-bad" role="alert">
    Something on this page went wrong. <a className="link" href="/">Load it again</a>
  </p>
);
createRoot(document.getElementById('root')!).render(<StrictMode><Boundary instead={broken}><App /></Boundary></StrictMode>);
