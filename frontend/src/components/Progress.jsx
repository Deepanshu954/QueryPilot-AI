import { AnimatePresence, motion } from 'framer-motion';
import { Brain, CheckCircle, Loader2 } from 'lucide-react';

/** What the server is doing right now. The last step is the one that is running. */
export default function Progress({ steps, sql, showSteps }) {
  const list = steps.length > 0 ? steps : ['Sending the question'];
  return (
    <div className="message assistant" role="status">
      <div className="avatar waiting"><Brain size={18} /></div>
      <motion.div className="message-bubble glass-panel progress" initial={{ opacity: 0, y: 10 }} animate={{ opacity: 1, y: 0 }}>
        <div className={`progress-head ${showSteps ? 'with-steps' : ''}`}>
          <Loader2 size={20} className="spinner" /> Working on it…
        </div>
        {showSteps && (
          <>
            <ol className="steps">
              <AnimatePresence>
                {list.map((step, i) => {
                  const running = i === list.length - 1;
                  return (
                    <motion.li key={`${i}-${step}`} className={running ? 'running' : 'done'} initial={{ opacity: 0, x: -10 }} animate={{ opacity: 1, x: 0 }} transition={{ duration: 0.3 }}>
                      <span className="step-mark">{running ? <span className="live-indicator" /> : <CheckCircle size={14} />}</span>
                      {step}
                    </motion.li>
                  );
                })}
              </AnimatePresence>
            </ol>
            {sql && <pre className="code-block">{sql}</pre>}
          </>
        )}
      </motion.div>
    </div>
  );
}
