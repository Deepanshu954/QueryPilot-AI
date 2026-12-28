# Low-level design

The classes inside QueryPilot AI, how they work together, and where to add something new.
The big picture is in the [high-level design](HLD.md).

1. [Layers](#1-layers)
2. [What the core expects from outside](#2-what-the-core-expects-from-outside)
3. [The parts in detail](#3-the-parts-in-detail)
4. [SOLID, and where to find it](#4-solid-and-where-to-find-it)
5. [Objects, and what they are for](#5-objects-and-what-they-are-for)
6. [Patterns](#6-patterns)
7. [How to add something](#7-how-to-add-something)
8. [Things that happen at the same time](#8-things-that-happen-at-the-same-time)
9. [Problems and status codes](#9-problems-and-status-codes)
10. [The page](#10-the-page)
11. [Tests](#11-tests)

## 1. Layers

```mermaid
flowchart LR
    web["<b>web</b><br/>FastAPI"] --> services["<b>services</b><br/>LangGraph"] --> core["<b>core</b><br/>only rules"]
    adapters["<b>adapters</b><br/>SQLAlchemy, Gemini,<br/>Groq, Chroma"] --> core
    container["<b>container.py</b><br/>builds everything once"] -.-> web
    container -.-> services
    container -.-> adapters
```

An arrow means "may use". The core uses nobody. `Container` is the only class that knows both sides: it creates the parts and hands them to each other.

`backend/tests/test_layers.py` reads every import. It fails when an import goes against an arrow, when a library such as `sqlalchemy` shows up outside of its layer, or when a file grows too long to have only one job.

## 2. What the core expects from outside

The core never says "Gemini" or "PostgreSQL". It says what it needs, in four small interfaces in `backend/core/ports.py`:

```mermaid
classDiagram
    class LanguageModel {
        <<interface>>
        +ask(prompt) str
    }
    class Database {
        <<interface>>
        +language
        +read_tables() dict
        +run(sql, most, seconds) QueryResult
        +quote(name) str
        +close()
    }
    class TableSearch {
        <<interface>>
        +closest(source, question, count) list
        +forget(source)
    }
    class SourceDirectory {
        <<interface>>
        +demo() DataSource
        +first() DataSource
        +open(saved) DataSource
        +connect(saved) DataSource
    }
    LanguageModel <|.. GeminiModel
    LanguageModel <|.. GroqModel
    LanguageModel <|.. Patient
    LanguageModel <|.. FirstToAnswer
    LanguageModel <|.. NoModel
    Database <|.. SqlAlchemyDatabase
    TableSearch <|.. MeaningSearch
    TableSearch <|.. WordSearch
    TableSearch <|.. WithReserve
    SourceDirectory <|.. SourcePool
```

## 3. The parts in detail

### AI models (`backend/adapters/ai`)

A model turns a prompt into a reply. Combinations of models are models again, so they fit together like bricks:

```mermaid
flowchart LR
    all["FirstToAnswer"] --> gemini["FirstToAnswer<br/>ends early when the key is wrong"]
    all --> groq["GroqModel"]
    gemini --> patient["Patient<br/>asks again after 1 and 2 seconds"] --> main["GeminiModel"]
    gemini --> more["three more<br/>GeminiModel"]
```

`language_model()` in `factory.py` builds this from the settings. Without any key it returns `NoModel`, which explains what is missing. So nobody has to ask "is there a model?".

### Databases (`backend/adapters/databases`)

```mermaid
classDiagram
    class SqlAlchemyDatabase {
        +run(sql, most, seconds)
        the same steps for every kind
    }
    class Driver {
        <<abstract>>
        +language
        +schemes
        +create(url)
        +protect(connection)
        +limit_time(connection, seconds)
        +fetch(connection, result, count, seconds)
        +release(connection)
        +describe(database, tables)
    }
    class Connector {
        +kinds()
        +address(kind, fields)
        +parse(address)
        +connect(name, kind, address) DataSource
    }
    class SourcePool {
        keeps the 50 used last open
    }
    Connector o-- Driver : knows a list of
    Connector ..> SqlAlchemyDatabase : makes
    SqlAlchemyDatabase --> Driver : asks what is special
    SourcePool --> Connector
    Driver <|-- PostgreSql
    Driver <|-- MySql
    Driver <|-- Sqlite
    Driver <|-- Untested
    Sqlite <|-- CsvFile
    Untested <|-- SqlServer
    Untested <|-- Snowflake
    Untested <|-- BigQuery
```

- `SqlAlchemyDatabase.run` has the steps that are the same everywhere: open, limit the time, run, fetch, close. Where kinds differ, it asks its `Driver`.
- `protect` is the second lock. Every driver knows how its database is told to only read.
- A CSV file is written into a small SQLite file by `FileShelf`. `CsvFile` only adds where to find it. Everything else is inherited from `Sqlite`.

### The guard (`backend/core/sql`)

`SqlGuard` takes a statement apart with sqlglot and asks one `Rule` after the other: `OnlyQueries`, `NothingThatChanges`, `HarmlessFunctions`. The first objection counts. `QueryRouter` finds the one database that has all tables of the statement.

### The pipeline (`backend/services/pipeline`)

```mermaid
stateDiagram-v2
    direction LR
    [*] --> find_tables
    find_tables --> understand
    find_tables --> write_sql
    understand --> check_sql
    write_sql --> check_sql
    check_sql --> run_query
    check_sql --> write_sql : wrong
    run_query --> write_sql : wrong
    check_sql --> summarise : not allowed
    run_query --> analyse
    analyse --> summarise
    summarise --> [*]
```

- Every step is a class of its own: `FindTables`, `Understand`, `WriteSql`, `CheckSql`, `RunQuery`, `Analyse`, `Summarise`. Each one says what it does (`says`), does it (`work`), and says what the page may already show (`shows`).
- `Station` decides once for all of them when they report, and stops when nobody waits any more.
- `State` is the record that travels along. Stations keep nothing in themselves, so one pipeline serves all visitors at once.
- `QuestionPipeline` only knows the order.

### The analysis (`backend/core/analysis`)

```mermaid
classDiagram
    class Analyst {
        +study() Study
        +forecast() Forecast
        +drivers() DriverReport
    }
    class Reading {
        which column is the time,
        which one the number
    }
    class Findings {
        +look(reading, unit)
    }
    class Detector {
        <<abstract>>
        +look(series) Finding
    }
    class Forecaster {
        +forecast(reading, unit)
    }
    class Method {
        <<abstract>>
        +fits(past)
        +futures(past, horizon)
    }
    Analyst --> UnfinishedPeriods
    Analyst --> Findings
    Analyst --> Forecaster
    Analyst --> DriverFinder
    Findings --> Reading
    Findings o-- Detector
    Detector <|-- UnusualValues
    Detector <|-- LevelShift
    Detector <|-- Trend
    Forecaster o-- Method
    Method <|-- StraightLine
    Method <|-- Smoothing
    Method <|-- Prophet
    Prophet <|-- SeasonalProphet
    Prophet <|-- TrendProphet
```

`Analyst` is the one door to all statistics. First `UnfinishedPeriods` leaves out a last month that is not over yet. Then each `Detector` looks for one kind of thing. For a forecast, the first `Method` that fits the past is used, and it says why.

### Visitors (`backend/web`, `backend/services/workspace.py`)

`Reception` is there once: limits, the `Seal` for cookies, the `AccessPolicy`. For every request it makes a `Visitor`, who has a `Workspace`: the databases this person may use. The addresses in `backend/web/routes` ask for one of three doors: `Anybody`, `Welcome` (logged in or a guest) or `Owner`.

`Jobs` keeps questions that are on their way. A `Job` writes down everything it reports, so a page that lost its line can listen again from the beginning.

## 4. SOLID, and where to find it

| Principle | In one sentence | Here |
| --- | --- | --- |
| **S**ingle responsibility | A class has one reason to change | `SqlGuard` decides what may run, `QueryRouter` decides where, `SqlAlchemyDatabase` runs it. A new forbidden function changes only the first |
| **O**pen for more, closed for change | New behaviour is new code, not changed code | `SqlGuard`, `Findings`, `Forecaster` and `Connector` get a list. A new `Rule`, `Detector`, `Method` or `Driver` is one more class in it |
| **L**iskov substitution | What works with the parent works with every child | `Patient`, `FirstToAnswer` and `NoModel` stand where any `LanguageModel` stands. `CsvFile` stands where any `Driver` stands. The tests put a `ScriptedModel` there |
| **I**nterface segregation | Nobody depends on things they do not use | Four small interfaces in `ports.py`. The pipeline sees `ask`, and never keys, models or retries |
| **D**ependency inversion | Rules do not depend on details | `Understand` gets a `LanguageModel` in its constructor. `Container` decides that it is Gemini. The import goes from `adapters` to `core`, never back |

## 5. Objects, and what they are for

| Idea | Here |
| --- | --- |
| **Encapsulation** | `Limit` hides its list of times and offers one question: `allow`. `Seal` hides the key. `FileShelf` hides where files lie |
| **Abstraction** | `Database` has four methods. Behind them are three kinds of servers, files, locks and time limits |
| **Inheritance**, sparingly | Only where a child *is* its parent: `CsvFile` is a `Sqlite` database, `SeasonalProphet` is a `Prophet` method. Nothing goes deeper than two steps below an interface |
| **Polymorphism** | `for rule in rules: rule.objection(statement)`. Nowhere in the core stands "if it is PostgreSQL" |
| **Composition before inheritance** | `Patient` *has* a model and asks it again. It does not inherit from Gemini, so it works for every model |

Things that never change once they are made are frozen dataclasses: `Finding`, `Forecast`, `Statement`, `ColumnInfo`, `SavedDatabase`.

## 6. Patterns

| Pattern | Where | What it saves |
| --- | --- | --- |
| Ports and adapters | `ports.py`, `adapters/` | The core can be tested without a network |
| Dependency injection | `Container` | One place decides who works with whom |
| Strategy | `Driver`, `Method`, `Detector`, `Rule` | Long chains of `if` |
| Template method | `SqlAlchemyDatabase.run`, `Station.__call__` | The same steps written again and again |
| Decorator | `Patient` | Retry code in every model |
| Chain of responsibility | `FirstToAnswer`, `SqlGuard` | A caller that knows all candidates |
| Null object | `NoModel` | "Is there a model?" everywhere |
| Facade | `Analyst`, `Calculations` | Callers that know five statistics classes |
| Object pool | `SourcePool` | A new connection for every question |
| Observer | `Job.listen` | Work that depends on who is watching |

A pattern is here because it removes something. Where a function is enough, there is a function: `simple_name`, `amount`, `cells`.

## 7. How to add something

| What | Do this | Files to touch |
| --- | --- | --- |
| A kind of database | A class in `drivers.py`, and its name in `Connector.STANDARD`. The form on the page appears by itself | 2 |
| A rule for SQL | A `Rule` in `guard.py`, and its name in `SqlGuard.STANDARD` | 1 |
| A finding | A `Detector` in `findings.py`, and its name in the list of `Findings` | 1 |
| A way to forecast | A `Method` in `forecasting.py`, and its name in the list of `Forecaster` | 1 |
| An AI provider | A `LanguageModel` in `models.py`, a line in `factory.py`, a key in `settings.py` | 3 |
| A chart | One entry in `KINDS` in `frontend/src/features/view/kinds.tsx`, and the drawing | 2 |
| A step on the way | A `Station` in `stations.py`, its place in `pipeline.py`, its name on the page in `flight.ts` | 3 or 4 |

For example, a rule that keeps salaries out of every answer:

```python
class NoSalaries(Rule):
    """Nobody asks this server what others earn."""

    def objection(self, statement: Statement) -> Optional[Refused]:
        asked = {column.name.lower() for column in statement.tree.find_all(exp.Column)}
        return Refused("Salaries are not shown here.", "security") if "salary" in asked else None
```

## 8. Things that happen at the same time

- **Every question has a thread of its own** (`Job`). The web part only waits for events, so an open page costs almost nothing.
- **Two stations run side by side.** LangGraph gives `understand` and `write_sql` a thread each. They fill in different fields of the record, so they cannot get in each other's way.
- **Nothing about a question is kept in a shared object.** `backend/tests/services/test_pipeline.py` asks 24 different questions at once and compares every answer.
- **Large libraries are loaded one at a time** (`backend/core/libraries.py`). Two threads that import pandas or Prophet at the same moment can block each other.
- **SQLite reads for one question at a time.** It hands over Python's lock after every row, and eight threads that do this together need twenty times as long.
- **Opening a database locks only its own place** in `SourcePool`. A server that does not answer keeps nobody else waiting.

## 9. Problems and status codes

Everything that can go wrong is a `Problem` with a sentence for people. The core does not know HTTP, so `backend/web/problems.py` translates:

| Problem | Means | Status |
| --- | --- | --- |
| `Refused` ("security") | The query would do more than read | 403 |
| `Refused` ("sql"), `QueryFailed` ("sql", "timeout") | The query does not work | 400 |
| `QueryFailed` ("connection") | The database does not answer | 503 |
| `DatabaseProblem` | It cannot be connected | 400 |
| `NotPossible` | The data does not allow this calculation | 400 |
| `NotFound` | The visitor has no such database or table | 404 |
| `FilesNeeded` | The server has lost a file, and the page should send it again | 410 |
| `LoginNeeded`, `NotAllowed`, `TooMuch` | Who, what and how often | 401, 403, 429 |

Inside the pipeline, problems do not stop the program. They become part of the record, and the road decides: another try, or a sentence for the user.

## 10. The page

```mermaid
flowchart LR
    features["<b>features</b><br/>start, answer, view, data, shell"] --> ui["<b>ui</b><br/>window, choice, logo"]
    features --> domain["<b>domain</b><br/>results, numbers, conversations"]
    features --> api["<b>api</b><br/>Api, files"]
    domain -. "types" .-> api
```

- `Api` is the only class that talks to the server. It puts the pieces of an answer together, asks again when the line breaks, and sends lost files again. A test gives it a `fetch` of its own.
- `Result` reads rows: which columns there are, and what a chart of them looks like. `ConversationStore` keeps questions in the browser. Neither knows React.
- Every way to show a result is a `ChartKind`: it says how well it fits, how many points in time it has room for, and draws itself. The best one is shown first. When points are left out, the page says how many it shows.
- `Frame` turns values into places on the screen. The parts of a chart over time ask it, and draw.

## 11. Tests

| Level | What runs | How many |
| --- | --- | --- |
| Rules and classes | Core, adapters and services, each alone. The AI is a `ScriptedModel` | most of `backend/tests` |
| Real databases | The same queries and attacks on PostgreSQL, MySQL and SQLite | `backend/tests/adapters/test_servers.py` |
| The server | HTTP requests of owners, guests and other websites | `backend/tests/web` |
| The design | Imports, sizes of files, and the names in this document | `test_layers.py`, `test_docs.py` |
| The page | Logic, components, and the whole page with a pretended server | `frontend/src` |
| Everything together | Browser, server and database, on a laptop and on a phone | `frontend/e2e` |
| The AI | 30 questions with known answers, run by hand with a real key. For one thing among many, a longer list is right when the words name it first | `python -m backend.evaluation` |
