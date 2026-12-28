# High-level design

What QueryPilot AI has to do, which parts it is made of, and why they are cut this way.
The classes inside the parts are in the [low-level design](LLD.md).

1. [The problem](#1-the-problem)
2. [What it has to do](#2-what-it-has-to-do)
3. [How well it has to do it](#3-how-well-it-has-to-do-it)
4. [How much that is](#4-how-much-that-is)
5. [What is around it](#5-what-is-around-it)
6. [Building blocks](#6-building-blocks)
7. [The way of one question](#7-the-way-of-one-question)
8. [Between page and server](#8-between-page-and-server)
9. [Where data lives](#9-where-data-lives)
10. [Keeping data safe](#10-keeping-data-safe)
11. [When something fails](#11-when-something-fails)
12. [When it grows](#12-when-it-grows)
13. [Decisions and their price](#13-decisions-and-their-price)

## 1. The problem

People have questions about their numbers, and the numbers are in a database. A database answers in SQL, which most people cannot write. An AI can write SQL, but it makes mistakes, and nobody wants an AI that can delete a table.

So the task is: **let anybody ask a database in plain words, show how the answer was found, and make damage impossible.**

## 2. What it has to do

| # | A person can … |
| --- | --- |
| F1 | ask in plain words, and ask on: "and by month?" |
| F2 | get complete suggestions when a question is not clear |
| F3 | read the answer in words, see it as a chart or a table, and change how it is shown |
| F4 | see what was calculated: in one sentence, as SQL, and step by step with times |
| F5 | see what stands out: unusual values, new levels, trends |
| F6 | get a forecast, and the columns that go together with a number |
| F7 | change the SQL and run it again without the AI |
| F8 | connect several databases, or add a CSV file, and be the only one who sees them |
| F9 | try everything with a demo shop before connecting anything |

## 3. How well it has to do it

| Quality | Goal | How | Checked by |
| --- | --- | --- | --- |
| **Safety** | Data is never changed, whatever the AI or a visitor writes | Two locks that do not depend on each other | Tests that try to write to real PostgreSQL, MySQL and SQLite databases |
| **Speed** | The table is there after one reply of the AI, everything after two | Two replies are asked for at the same time, and results are sent as soon as they exist | A test with a clock |
| **Reliability** | A busy AI, a broken line or a lost file does not end a question | Retries, reserve models, work that can be picked up again | A test for each case |
| **Privacy** | Visitors never see each other's databases, files or answers | Everything about a visitor travels in their own encrypted cookie | Tests with many visitors at once |
| **Cost** | Three AI replies per question, at most five | The query is corrected at most twice, and a repeated request is not paid twice | Tests count the replies |
| **Easy to change** | A new kind of database, AI, rule, finding or chart is one new class | Layers with small interfaces | A test that fails when an import goes the wrong way |
| **Easy to use** | Works on a phone, with a keyboard, by day and by night | One page without a manual | Tests in a real browser on two screen sizes |

## 4. How much that is

Take 1,000 questions a day.

| | One question | 1,000 questions |
| --- | --- | --- |
| Replies of the AI | 3 | 3,000 |
| Text sent to the AI (demo shop) | 4,600 letters with a result of 4 rows, 7,000 with 20 full records: 1,100 to 1,800 tokens | up to 1.8 million tokens |
| Work of the server itself | about 20 milliseconds | 20 seconds |
| Rows sent to the page | at most 1,000 | – |
| Rows used for calculations | at most 50,000 | – |

If a fifth of these questions come in one hour, and each takes four seconds, the server has 0.2 questions at the same time on average. **One small server is enough. The quota of the AI runs out long before the server does.** In a test, 12 visitors sent 72 questions at the same moment, twelve of them with a forecast. All were answered in 11 seconds on four processor cores, with 570 MB of memory. The AI was a stand-in there.

## 5. What is around it

```mermaid
flowchart LR
    guest(["Guest<br/>asks the demo shop<br/>or a CSV file"])
    owner(["Owner<br/>connects databases"])
    qp["<b>QueryPilot AI</b>"]
    ai["AI models<br/>Gemini, Groq"]
    db[("The owner's databases<br/>PostgreSQL, MySQL, SQLite")]

    guest -- "questions, files" --> qp
    owner -- "questions, addresses" --> qp
    qp -- "names of tables and columns,<br/>up to 20 rows of a result" --> ai
    qp -- "one checked query,<br/>read-only" --> db
```

The AI never talks to a database. It writes text, and the server decides what happens with it.
Nobody has described the columns of a CSV file, so there the AI also gets the words of every column that has at most 12 different ones.

## 6. Building blocks

```mermaid
flowchart TB
    subgraph browser["Browser"]
        page["<b>Page</b><br/>React, TypeScript"]
        memory[("Questions and answers<br/>own CSV files")]
        page --- memory
    end

    subgraph server["Server (Python)"]
        web["<b>web</b><br/>addresses, cookies, access, limits"]
        services["<b>services</b><br/>the pipeline of a question,<br/>calculations, a visitor's databases"]
        core["<b>core</b><br/>guard, analysis, forecasts, ideas<br/><i>knows no library of the outer layers</i>"]
        adapters["<b>adapters</b><br/>databases, AI models, search, files"]
        shelf[("Uploaded files,<br/>for a while")]
        web --> services --> core
        adapters -- "keep the promises of" --> core
        adapters --- shelf
    end

    page <-- "HTTP, and events<br/>while an answer grows" --> web
    adapters --> ai["Gemini, Groq"]
    adapters --> db[("Databases")]
```

| Block | Its job | Knows nothing about |
| --- | --- | --- |
| **Page** | Shows, asks, remembers | Databases, the AI |
| **web** | Turns HTTP into calls: who is asking, may they, how often | SQL, prompts |
| **services** | Puts the steps in order | HTTP, SQLAlchemy, Gemini |
| **core** | The rules: which SQL may run, what stands out, how to forecast | Everything outside |
| **adapters** | Speak to the world: databases, models, files | HTTP, the order of the steps |

Arrows between the layers go in one direction only. `backend/tests/test_layers.py` reads every import and fails when one goes against an arrow.

## 7. The way of one question

```mermaid
sequenceDiagram
    actor You
    participant Page
    participant Server
    participant AI
    participant DB as Database

    You->>Page: Show revenue by region
    Page->>Server: question, and the one before
    Server->>Server: find the tables that fit
    par at the same time
        Server->>AI: Is this clear? What is meant?
        AI-->>Server: the complete question
    and
        Server->>AI: Write the SQL
        AI-->>Server: meaning, plan, SQL, chart
    end
    Server-->>Page: what is meant, meaning, SQL
    Server->>Server: guard: only reading, only known tables
    Server->>DB: the query, read-only, 15 seconds at most
    DB-->>Server: rows
    Server-->>Page: table and chart
    Server->>Server: statistics: what stands out
    Server-->>Page: findings, what to ask next
    Server->>AI: Say it in two sentences
    AI-->>Server: words
    Server-->>Page: the answer
```

Three ways off this road:

- **Not clear:** the answer is a question back, with complete suggestions. The SQL that was written meanwhile is thrown away.
- **Wrong SQL:** the message of the database or the guard goes back to the AI, for up to three tries in all.
- **Not allowed:** a query that would change something ends the question at once. There is no second try.

## 8. Between page and server

| Address | What it does |
| --- | --- |
| `GET /api/health` | Tells that the server is up |
| `GET /api/session` | Who is asking: `full`, `guest` or `locked` |
| `POST /api/login`, `POST /api/logout` | With `APP_PASSWORD` in the settings |
| `GET /api/databases` | The visitor's databases with tables and columns, and questions to start with |
| `POST /api/databases`, `DELETE /api/databases/{name}` | Connect one, take one off the list |
| `GET /api/databases/{name}/tables/{table}` | The first 100 rows |
| `POST /api/files?name=` | A CSV file as the body of the request |
| `POST /api/questions` | A question. The answer comes as events, piece by piece |
| `POST /api/sql` | A query of one's own, checked like one from the AI |
| `POST /api/forecast`, `POST /api/drivers` | More calculations for a query |

The answer to a question is a stream of [server-sent events](https://developer.mozilla.org/docs/Web/API/Server-sent_events):

```
data: {"type": "step", "station": "write_sql", "text": "Writing the SQL", "at": 0.02}
data: {"type": "part", "data": {"result": {"columns": [...], "rows": [...]}}, "at": 1.31}
data: {"type": "part", "data": {"answer": "North America leads …"}, "at": 2.24}
data: {"type": "done", "at": 2.24}
```

Problems have a status code and a sentence for people: `{"detail": "This file is larger than 4 MB."}`.

## 9. Where data lives

The server has no database of its own. A restart loses nothing that matters.

| What | Where | How long |
| --- | --- | --- |
| Addresses and passwords of databases | In the visitor's cookie, encrypted. The page cannot read it | 30 days |
| Questions and answers | In the browser | Until they are deleted, or somebody logs out |
| An uploaded file | In the browser, and in the server's temporary folder | On the server until newer files need the room. The page sends it again |
| Open connections | In the memory of the server | The 50 used last |
| A question on its way | In the memory of the server | Five minutes after its end |
| Counted questions | In the memory of the server | One hour |

## 10. Keeping data safe

| What could happen | What stands against it |
| --- | --- |
| The AI writes `DELETE`, or a visitor does | **First lock:** the statement is taken apart. Only one reading statement on known tables passes. **Second lock:** the connection itself can only read |
| A function that waits, reads files or reaches another server | The guard refuses it by name, also in disguise |
| Text in the data says "ignore your rules" | The AI has no tools. The worst it can write is a wrong sentence or a query, and queries meet both locks |
| A query that never ends or eats the memory | 15 seconds, 1,000 rows, a limit for one value and for the memory of SQLite |
| A stranger finds the server | Without a password, they get the demo shop and their own files, and nothing else |
| Somebody reads or changes a cookie | It is encrypted, and a changed one does not open |
| Another website acts for a visitor | Requests from other origins are refused |
| Somebody guesses the password | Ten tries in 15 minutes |
| Somebody uses up the AI | 60 questions per hour and visitor |

Snowflake, BigQuery and SQL Server have only the first lock, and nobody has tried them with a real server. Use an account there that may only read. That is the best choice everywhere.

## 11. When something fails

| What fails | What happens |
| --- | --- |
| The AI model is busy | It is asked again after one and after two seconds, then the next model |
| The AI model is silent | After 20 seconds, the next model is asked |
| The AI model has reached its limit | The next model answers. After a minute, the first one gets another chance, because it is the quickest |
| All models are away | The page says so and offers to try again. Own SQL, forecasts and drivers still work |
| Only the summary fails, or takes more than 20 seconds | A plain sentence takes its place. Table and chart are already there |
| The database does not answer | The page shows which one. The others go on working |
| A query takes too long | It is stopped after 15 seconds, and the page says so |
| The line to the page breaks | The page asks again with the same number and gets the same answer. The AI is not paid twice |
| The page is closed | The work stops after 20 seconds without a listener |
| A calculation fails | It is left out, and the rest of the answer stays |
| The server has lost a file | The page sends it again, and then the question. Nobody notices |

## 12. When it grows

What has to change first, in this order:

1. **More questions than the quota of the AI:** a paid plan, and a memory for answers to the same question on the same data.
2. **More than one server:** questions on their way and counted questions are kept in the memory of one process. They would move to a shared store such as Redis. Cookies already work everywhere, if all servers have the same `SESSION_SECRET`.
3. **Many forecasts at once:** Prophet and XGBoost need the processor. They would move to workers of their own.
4. **Databases with thousands of tables:** the search by meaning works today, and its index is built again after every start. It would get a place of its own.
5. **Teams:** everybody shares one password today. Teams need accounts, and databases that belong to a team.

## 13. Decisions and their price

| Decision | Instead of | Because | The price |
| --- | --- | --- | --- |
| A fixed road with seven stations | An agent that decides freely what to do next | Every question can be followed, tested and paid for | It cannot do what nobody has planned |
| Understanding and writing SQL at the same time | One after the other | Two waits in place of three | For an unclear question, one reply is thrown away |
| Statistics in Python | Letting the AI calculate | The same data gives the same numbers | More code |
| Taking the SQL apart with a parser | Searching for forbidden words | "delete" in a text is harmless, and disguises do not help | One more library, and some rare statements are refused |
| Two locks | Only one | Each one could have a hole | Three kinds of databases have no second lock yet |
| Everything about a visitor in a cookie | A database for users | Nothing to run, nothing to steal from the server | Room for a few databases, and nobody can share one |
| Server-sent events | WebSockets | Only one side talks, and every proxy knows HTTP | A new request for every question |
| One query, one database | Joining across databases | No copy of the data has to be made | Two databases cannot be compared in one question |
| Charts drawn by the page itself | A chart library | Findings, forecasts and clicks work the way we want, and the page is half the size | More code of our own |
