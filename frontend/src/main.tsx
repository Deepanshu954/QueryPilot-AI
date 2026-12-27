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

createRoot(document.getElementById('root')!).render(<StrictMode><App /></StrictMode>);
