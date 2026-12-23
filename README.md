# QueryPilot AI

Ask a database questions in plain words. An AI writes the SQL, the program checks it and runs it read-only, and you get an answer with the numbers behind it, charts, unusual values, a forecast and the likely drivers.

![An answer with a summary, totals, the table and the query](docs/answer.webp)

![Charts beside the conversation, in the light theme](docs/charts.webp)

## What it does

- **From words to SQL.** Google Gemini writes the query for PostgreSQL, MySQL or SQLite. When a model is busy or out of quota, other Gemini models and then Groq (Llama 3.3 70B) step in. A vague question gets complete suggestions to choose from, and a follow-up such as "and by month?" is read together with the question before.
- **Two locks on your data.** `sqlglot` takes every statement apart: only a single reading statement on known tables passes, and functions that wait, count up or reach files are refused. In addition, every connection is opened read-only, with 15 seconds per query and at most 1,000 rows on the page.
- **Mistakes are corrected.** An error from the database goes back to the AI, up to three tries in all.
- **Numbers that are calculated, not guessed.** Outliers, level shifts and trends come from plain statistics. Forecasts cover about the next 30 days with Prophet, exponential smoothing or a straight line, and a range that should hold in 80% of the cases. XGBoost and SHAP show which columns go together with a number, if there are at least 30 rows and the model really explains something.
- **Several databases at once.** Each visitor has their own list. The AI names the database it wants, and one query uses one database. Snowflake, BigQuery and SQL Server need an extra driver and have not been tested. There, only the first lock applies, so use an account that may only read.
- **Live progress.** The page shows every step while it happens. If the connection breaks, it picks up the same question again, and the AI is not paid twice.

## How it works

```mermaid
graph TD
    User((You)) --> Page["Page (React, Vite)"]
    Page -->|"POST /api/chat/stream"| API["Server (FastAPI)"]
    API --> A["1. clarify"]
    A -->|"greeting, off topic, or too vague"| Page
    A --> B["2. schema"]
    B --> C["3. plan_and_sql (Gemini or Groq)"]
    C --> D{"4. sql_guard"}
    D -->|"wrong, up to 3 tries"| C
    D -->|"would change data"| H
    D --> E["5. execute"]
    E <-->|"read-only"| DB[("PostgreSQL, MySQL, SQLite")]
    E -->|"error, up to 3 tries"| C
    E --> G["6. post_analysis: findings, charts, forecast"]
    G --> H["7. synthesize"]
    H --> Page
    Page -->|"on request"| ML["/api/forecast, /api/explain"]
```

| File | Its job |
| --- | --- |
| `backend/agent_graph.py` | The seven stations and the prompts |
| `backend/sql_guard.py`, `backend/database.py` | The two locks: checking the text, and read-only connections with limits |
| `backend/data_sources.py`, `backend/vector_store.py` | Connected databases, and what the AI is told about them |
| `backend/analysis.py`, `backend/periods.py`, `backend/columns.py` | Findings, forecasts and drivers, unfinished months, and what may be added up |
| `backend/ai.py` | Gemini and Groq, with retries |
| `backend/access.py`, `backend/jobs.py`, `backend/main.py` | Visitors, running questions, the API |
| `frontend/src` | The page |

The AI sees the names of tables and columns, and up to 20 rows of a result to write the summary. With more than 30 tables, ChromaDB picks the ones closest to the question.

## Run it on your computer

You need Python 3.12 or newer, Node.js 22 or newer, and a [Gemini key](https://aistudio.google.com/apikey) or a [Groq key](https://console.groq.com/keys).

```bash
cp .env.example .env
```

Put your key into `.env`. Nothing else is needed: without a database of your own, you start with a demo shop.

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

Open <http://localhost:5173>. With **Add Connection**, you connect your own database. An account that may only read is the best choice.

To try it with 128,000 sales in your own database, put its address into `.env` and run the line below. It never touches tables called `sales` or `products` that are already there.

```bash
python -m backend.seed_data
```

After `npm run build` in `frontend`, the server also delivers the page itself at <http://localhost:8000>.

## Put it on a server

| Visitor | Without `APP_PASSWORD` | With `APP_PASSWORD` |
| --- | --- | --- |
| On the same computer | Everything | Everything, after the login |
| From elsewhere | Only the demo shop, 60 questions an hour | Everything, after the login |

- **`APP_PASSWORD`** opens the server to people who know it. Always set it when the server is behind a proxy on the same machine, such as nginx. Everybody shares this one password. There are no user accounts.
- **`SESSION_SECRET`** encrypts the visitors' cookies. The addresses of their databases are kept there and nowhere else.
- All settings are explained in [`.env.example`](.env.example). `GET /api/health` tells whether the server is up.

**Vercel:** [`vercel.json`](vercel.json) puts the page and the server into one project. Set `GEMINI_API_KEY`, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1`, and for your own data `DATABASE_URL`, `APP_PASSWORD` and `SESSION_SECRET`. Limits are counted per running instance there, so set a budget in your AI account as well.

## Packages

`requirements.txt` lists exact versions, so an installation next year gives the same program. To update them, change `requirements.in` and follow its first lines. A check on GitHub installs everything anew every Monday.

## Tests

```bash
python -m unittest discover -s backend/tests -t .
```

```bash
cd frontend && npm test && npm run lint && npm run test:e2e
```

- The server tests use SQLite. With `TEST_POSTGRES_URL` and `TEST_MYSQL_URL`, they also try to write to real servers and make sure that nothing changes. They need `pip install httpx`.
- The browser tests run the whole program on a large and a small screen, with a stand-in for the AI. They need no key. Run `npx playwright install chromium` once.

## Good to know

- An AI can misunderstand a question and still write a working query. Look at **SQL Transparency** before you rely on a number.
- A forecast continues the past. A last month that is not over yet is noticed and left out, but no method can know about next month's big order.
- Drivers show what goes together with a number, not what causes it.
