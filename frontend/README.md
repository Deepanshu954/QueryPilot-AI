# The page

React and TypeScript, built with Vite. The charts are drawn by the page itself, so there is no chart library.

```bash
npm install
npm run dev        # http://localhost:5173, asks the server on port 8000
npm test           # logic and components
npm run typecheck
npm run lint
npm run test:e2e   # builds the page and tests it with the real server in a browser
```

## Where things are

| Folder | What is in it | May use |
| --- | --- | --- |
| `src/api` | the only code that talks to the server | – |
| `src/domain` | rules without any React: numbers, results, conversations, SQL colours | types of `api` |
| `src/ui` | small parts without a meaning of their own: window, choice, logo | – |
| `src/features` | the visible page: `start`, `answer`, `view`, `data`, `shell` | all of the above |
| `src/styles` | colours and sizes in `tokens.css`, then one file per feature | – |
| `e2e` | tests in a real browser, with a stand-in for the AI | – |

## A new kind of chart

Every way to show a result is one entry in `src/features/view/kinds.tsx`:

```tsx
const funnel: ChartKind = {
  id: 'funnel',
  label: 'Funnel',
  fit: ({ result }) => (result.rows.length < 6 ? 7 : 0), // how well it fits; 0 means not at all
  Draw: ({ result }) => <Funnel rows={result.rows} />,
};
```

Add it to `KINDS`. The buttons, the first choice and the suggestions of the AI work with it from then on.
