import { ChartColumn, ChartLine, Hash, Plus, Table2, TrendingUp } from 'lucide-react';
import type { ReactNode, Ref } from 'react';
import type { Database, Idea } from '../../api/types';
import { AskBar, type AskBarHandle } from './AskBar';
import { Landscape } from './Landscape';

const DEMO = 'Demo shop';
const ICONS: Record<Idea['shows'], ReactNode> = {
  bars: <ChartColumn size={17} />,
  line: <ChartLine size={17} />,
  forecast: <TrendingUp size={17} />,
  table: <Table2 size={17} />,
  number: <Hash size={17} />,
};

export function IdeaButton({ idea, onAsk, disabled }: { idea: Idea; onAsk: (question: string) => void; disabled?: boolean }) {
  return <button type="button" className="idea" disabled={disabled} onClick={() => onAsk(idea.text)}>{ICONS[idea.shows] ?? ICONS.table} {idea.text}</button>;
}

interface Props {
  databases: Database[];
  ideas: Idea[];
  onAsk: (question: string) => void;
  onAddData: () => void;
  askBar: Ref<AskBarHandle>;
}

export function StartPage({ databases, ideas, onAsk, onAddData, askBar }: Props) {
  const names = databases.map((d) => d.name);
  return (
    <div className="start">
      <div className="start-top">
        <h1>What do you want to know?</h1>
        <AskBar ref={askBar} large onAsk={onAsk} placeholder={ideas[0] ? `For example: ${ideas[0].text}` : 'Ask in plain words'} />
        <p className="start-about">
          {names.length > 0 && <span>You are asking <strong>{names.length > 3 ? `${names.length} databases` : names.join(', ')}</strong>. Nothing in there can be changed from here.</span>}
          <button type="button" className="link start-add" onClick={onAddData}><Plus size={15} /> Use my own data</button>
        </p>
        <div className="ideas" role="group" aria-label="Questions to start with">
          {ideas.map((idea) => <IdeaButton key={idea.text} idea={idea} onAsk={onAsk} />)}
        </div>
      </div>
      <Landscape real={names.includes(DEMO)} onAsk={onAsk} />
    </div>
  );
}
