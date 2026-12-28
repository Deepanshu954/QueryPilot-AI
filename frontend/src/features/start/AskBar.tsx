import { Square } from 'lucide-react';
import { forwardRef, useEffect, useImperativeHandle, useLayoutEffect, useRef, useState } from 'react';

interface Props {
  onAsk: (question: string) => void;
  /** Set while a question runs. */
  onStop?: () => void;
  placeholder: string;
  large?: boolean;
  /** The question asked before, for the arrow key. */
  last?: string;
}
export interface AskBarHandle {
  focus: () => void;
}

/** Where a question is typed. Enter sends it, and Shift with Enter begins a new line. */
export const AskBar = forwardRef<AskBarHandle, Props>(function AskBar({ onAsk, onStop, placeholder, large = false, last }, ref) {
  const [text, setText] = useState('');
  const [waits, setWaits] = useState(false); // it was sent while another question was running
  const running = onStop !== undefined;
  const field = useRef<HTMLTextAreaElement>(null);
  useImperativeHandle(ref, () => ({ focus: () => field.current?.focus() }), []);

  // The field grows with its text.
  useLayoutEffect(() => {
    const area = field.current!;
    area.style.height = 'auto';
    area.style.height = `${area.scrollHeight}px`;
  }, [text]);

  const send = () => {
    if (!text.trim()) return;
    setWaits(running);
    if (running) return;
    onAsk(text.trim());
    setText('');
  };

  // The words of an answer can take seconds longer than its table. Nobody has to press Enter twice because of that.
  useEffect(() => {
    if (waits && !running) send();
  }, [waits, running]); // eslint-disable-line react-hooks/exhaustive-deps -- only when the way becomes free

  return (
    <form
      className={large ? 'ask ask-large' : 'ask'}
      onSubmit={(event) => {
        event.preventDefault();
        send();
      }}
    >
      <textarea
        ref={field}
        rows={1}
        value={text}
        maxLength={2000}
        aria-label="Your question"
        placeholder={placeholder}
        onChange={(event) => {
          setText(event.target.value);
          setWaits(false); // it is not what was sent any more
        }}
        onKeyDown={(event) => {
          if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) {
            event.preventDefault();
            send();
          }
          if (event.key === 'ArrowUp' && !text && last) {
            event.preventDefault();
            setText(last);
          }
        }}
      />
      {waits && <p className="ask-waits" role="status">Asked when this answer is complete.</p>}
      {onStop ? (
        <button type="button" className="button button-main ask-button" onClick={onStop}><Square size={13} fill="currentColor" /> Stop</button>
      ) : (
        <button className="button button-route ask-button" disabled={!text.trim()}>Ask</button>
      )}
    </form>
  );
});
