import { useEffect, useRef, useState } from 'react';
import { motion } from 'framer-motion';
import { Brain, Globe, RotateCcw, Send, Square, Table2, TrendingUp, Users } from 'lucide-react';
import { ask } from '../lib/api';
import Answer from './Answer';
import Progress from './Progress';

const DEMO_QUESTIONS = [
  { icon: TrendingUp, title: 'Revenue Forecast', text: 'Estimate the next month from past sales', question: "Forecast next month's revenue" },
  { icon: Globe, title: 'Regional Sales', text: 'Compare the regions in a bar chart', question: 'Show sales by region as a bar chart' },
  { icon: Users, title: 'Category & Outlier Drivers', text: 'Find unusual sales and what goes together with them', question: 'Which product categories and regions drove revenue spikes?' },
];

/** Questions that the connected databases can answer. */
function suggestions(sources) {
  if (sources.length === 0 || sources.some((s) => s.name === 'Demo Sales Warehouse')) return DEMO_QUESTIONS;
  return sources.flatMap((s) => s.tables.map((table) => ({ icon: Table2, title: table, text: `Show the first 10 records of ${table}`, question: `Show the first 10 records of ${table}` }))).slice(0, 3);
}

export default function ChatWorkspace({ sources, showSteps, onShowCharts, onLocked }) {
  const [messages, setMessages] = useState([]);
  const [input, setInput] = useState('');
  const [progress, setProgress] = useState(null); // { steps, sql } while a question runs
  const running = useRef(null); // stops the question that runs
  const nextId = useRef(0);
  const lastQuestion = useRef(null);

  // The question goes to the top, so an answer is read from its beginning however long it is.
  useEffect(() => {
    lastQuestion.current?.scrollIntoView({ behavior: 'smooth', block: 'start' });
  }, [messages.length]);

  // Leaving this conversation also takes back the question that runs.
  useEffect(() => () => running.current?.abort(), []);

  const add = (message) => setMessages((all) => [...all, { ...message, id: (nextId.current += 1) }]);

  const send = async (question) => {
    const query = question.trim();
    if (!query || running.current) return;
    const previous = messages.findLast((m) => m.data)?.data.question;
    const stop = new AbortController();
    running.current = stop;
    add({ role: 'user', content: query });
    setProgress({ steps: [], sql: null });
    try {
      add({ role: 'assistant', data: await ask({ query, previous }, { onProgress: setProgress, signal: stop.signal }) });
    } catch (error) {
      if (error.status === 401) onLocked();
      add({ role: 'assistant', error: error.name === 'AbortError' ? 'Stopped.' : error.message, query });
    }
    running.current = null;
    setProgress(null);
  };

  const sendInput = () => {
    if (running.current || !input.trim()) return; // what was typed stays until it can be sent
    setInput('');
    send(input);
  };

  const change = (id, more) => setMessages((all) => all.map((m) => (m.id === id ? { ...m, data: { ...m.data, ...more } } : m)));

  return (
    <div className="chat-container">
      <div className="messages-area">
        {messages.length === 0 && (
          <motion.div className="start" initial={{ opacity: 0, y: 20 }} animate={{ opacity: 1, y: 0 }} transition={{ duration: 0.6, ease: 'easeOut' }}>
            <div className="start-icon"><Brain size={32} /></div>
            <h2>Decision Intelligence Platform</h2>
            <p>Ask questions about your data in plain words. You get an answer, the numbers behind it, charts and forecasts.</p>
            <div className="start-cards">
              {suggestions(sources).map(({ icon: Icon, title, text, question }) => (
                <button key={question} className="start-card" onClick={() => send(question)}>
                  <Icon size={20} />
                  <strong>{title}</strong>
                  <span>{text}</span>
                </button>
              ))}
            </div>
          </motion.div>
        )}

        {messages.map((message) => (
          <div key={message.id} className={`message ${message.role}`} ref={message.role === 'user' ? lastQuestion : undefined}>
            {message.role === 'assistant' && <div className="avatar assistant">AI</div>}
            <div className="message-bubble">
              {message.content}
              {message.data && <Answer data={message.data} busy={progress !== null} onAsk={send} onShowCharts={onShowCharts} onChange={(more) => change(message.id, more)} />}
              {message.error && (
                <div className="failed" role="alert">
                  <span>{message.error}</span>
                  <button className="link-button" disabled={progress !== null} onClick={() => send(message.query)}><RotateCcw size={14} /> Try again</button>
                </div>
              )}
            </div>
          </div>
        ))}

        {progress && <Progress {...progress} showSteps={showSteps} />}
      </div>

      <div className="ask-bar">
        <input
          className="text-input"
          value={input}
          maxLength={2000}
          aria-label="Your question"
          onChange={(e) => setInput(e.target.value)}
          onKeyDown={(e) => e.key === 'Enter' && !e.nativeEvent.isComposing && sendInput()}
          placeholder="Ask a business question… (e.g. Compare regional performance)"
        />
        {progress
          ? <button className="ask-button" aria-label="Stop" title="Stop" onClick={() => running.current?.abort()}><Square size={14} fill="currentColor" /></button>
          : <button className="ask-button" aria-label="Send" title="Send" disabled={!input.trim()} onClick={sendInput}><Send size={16} /></button>}
      </div>
    </div>
  );
}
