# QueryPilot AI

Ask a database in plain words. An AI writes the SQL, the program checks it and runs it read-only, and you get an answer: in words, as a chart you can play with, and with what stands out.

![The start page: a question field above hills made of the shop's real revenue, and the way a question takes](docs/start.webp)

**[Try it](https://querypilot-ai-bice.vercel.app)** with the demo shop or a CSV file of your own. No account is needed.

## What it does

| | |
| --- | --- |
| **Answers in words, charts and tables** | Switch the chart, change its columns, click a bar to look closer, sort and search the rows |
| **Shows how it found the answer** | What was calculated in one sentence, the SQL, and every step with its time |
| **Never changes your data** | Two locks: every query is taken apart and checked, and every connection can only read |
| **Notices things** | Unusual values, new levels and trends, from statistics and not from the AI |
| **Looks ahead** | A forecast with a likely range, and the columns that go together with a number |
| **Lets you take over** | Change the SQL and run it again, without the AI |
| **Knows your data** | PostgreSQL, MySQL, SQLite, or a CSV file you drop on the page. Only you can see it |
| **Asks back** | A vague question gets complete suggestions, and "and by month?" is understood |

![An answer with a chart, the total, and what stands out](docs/answer.webp)

<sub>The words in this picture come from the stand-in for the AI that the tests use. The numbers are the demo shop's.</sub>

## How it works

```mermaid
flowchart LR
    you(["Your question"]) --> tables["Find the<br/>tables"] --> both
    subgraph both["at the same time"]
        direction TB
        clear["<b>AI:</b> is it clear?"]
        write["<b>AI:</b> write the SQL"]
    end
    both --> check["Check<br/>the SQL"]
    check -- "wrong: once more" --> both
    check --> run["Ask the<br/>database,<br/>read-only"]
    run --> analyse["Statistics:<br/>what<br/>stands out"]
    analyse --> words["<b>AI:</b> say it<br/>in words"]
    words --> answer(["Answer"])
```

Every result is shown as soon as it exists. The table is there after one reply of the AI, and everything after two.

The program has four layers with arrows in one direction only: `web` uses `services`, `services` uses `core`, and `adapters` speak to databases and AI models for the core. A new kind of database, SQL rule, finding, forecast or chart is one new class.

- **[High-level design](docs/HLD.md)**: requirements, building blocks, data, safety, failures, growth, and why it is built this way
- **[Low-level design](docs/LLD.md)**: classes, SOLID, patterns, and how to add something

## Run it on your computer

You need Python 3.12 or newer, Node.js 22 or newer, and a [Gemini key](https://aistudio.google.com/apikey) or a [Groq key](https://console.groq.com/keys).

```bash
cp .env.example .env
```

Put your key into `.env`. Nothing else is needed: without a database of your own, you start with the demo shop.

```bash
python -m venv .venv
source .venv/bin/activate        # on Windows: .venv\Scripts\activate
pip install -r requirements.txt
uvicorn backend.main:app
```

On a Mac, XGBoost also needs `brew install libomp`. In a second terminal:

```bash
cd frontend
npm ci
npm run dev
```

Open <http://localhost:5173>. Under **Add data**, you connect a database or drop a file. An account that may only read is the best choice.

To try it with 128,000 sales in your own database, put its address into `.env` and run the line below. It never touches tables called `sales` or `products` that are already there.

```bash
python -m backend.seed_data
```

After `npm run build` in `frontend`, the server also delivers the page itself at <http://localhost:8000>.

## Put it on a server

| Visitor | Without `APP_PASSWORD` | With `APP_PASSWORD` |
| --- | --- | --- |
| On the same computer | Everything | Everything, after the login |
| From elsewhere | The demo shop and own CSV files, 60 questions an hour | Everything, after the login |

- **`APP_PASSWORD`** opens the server to people who know it. Always set it when the server is behind a proxy on the same machine, such as nginx. Everybody shares this one password. There are no user accounts.
- **`SESSION_SECRET`** encrypts the visitors' cookies. The addresses of their databases are kept there and nowhere else.
- All settings are explained in [`.env.example`](.env.example). `GET /api/health` tells whether the server is up.

**Vercel:** [`vercel.json`](vercel.json) puts the page and the server into one project. Set `GEMINI_API_KEY`, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`, and for your own data `DATABASE_URL`, `APP_PASSWORD` and `SESSION_SECRET`. Limits are counted per running instance there, so set a budget in your AI account as well.

## Tests

```bash
python -m unittest discover -s backend/tests -t .
```

```bash
cd frontend && npm test && npm run typecheck && npm run lint && npm run test:e2e
```

- The server tests use SQLite. With `TEST_POSTGRES_URL` and `TEST_MYSQL_URL`, they also attack real servers and make sure that nothing changes. They need `pip install httpx`.
- The browser tests run the whole program on a large and a small screen, with a stand-in for the AI. They need no key. Run `npx playwright install chromium` once.
- `python -m backend.evaluation` asks the real AI 30 questions with known answers and counts how many are right. It needs a key. On 28 December 2026, the real Gemini got all 30 right.

`requirements.txt` lists exact versions, so an installation next year gives the same program. To update them, change `requirements.in` and follow its first lines. A check on GitHub installs everything anew every Monday.

## Good to know

- An AI can misunderstand a question and still write a working query. Read the line **Calculated** before you rely on a number, or open **Show the SQL**.
- The AI sees the names of tables and columns, and up to 20 rows of a result to write the answer. For a CSV file, it also sees the words of every column that has at most 12 different ones, because nobody has described such a file.
- A forecast continues the past. A last month that is not over yet is noticed and left out, but no method can know about next month's big order.
- Drivers show what goes together with a number, not what causes it.
- Snowflake, BigQuery and SQL Server need an extra package and have not been tried with a real server.
