# QueryPilot AI

An advanced, AI-powered Text-to-SQL data analytics platform that allows users to ask natural language questions and instantly receive SQL queries, data visualizations, and automated insights from their connected databases.

##  Key Features
- **Natural Language to SQL**: Talk to your database in plain English. The AI agent classifies intent, resolves ambiguous queries with clarification chips, indexes your schema, and generates dialect-aware **MySQL**, **PostgreSQL**, or **SQLite** SQL using **Google Gemini** (`GEMINI_API_KEY`, with automatic model fallback) or **Groq LLaMA 3.3-70B** (`GROQ_API_KEY`).
- **Automated Insights & Explainability**: Automatically detects Z-Score anomalies, IQR outliers, rolling change-point shifts, and linear trends, with on-demand **XGBoost + SHAP** signed driver attribution (`/api/explain`) and adaptive **Prophet / Holt-Winters / Linear** forecasting (`/api/forecast`).
- **Multi-Database Support**: Native SQLAlchemy drivers included for **PostgreSQL**, **MySQL**, and **SQLite**, with extensible SQLAlchemy dialect support for **Snowflake**, **BigQuery**, and **SQL Server** (install corresponding dialect drivers as needed).
- **Interactive Dashboards & Live Streaming**: Streams LangGraph progress over Server-Sent Events (`/api/chat/stream`), renders Chart.js dashboards (Line, Bar, Pie, Metric KPIs), and exports query results to CSV.
- **AST-Validated Read-Only Guardrails**: Uses `sqlglot` AST parsing to enforce single read-only `SELECT` queries, verify schema tables, apply `LIMIT 1000` caps on `SELECT *`, and self-correct SQL errors for up to 3 attempts.

 <img width="1918" height="915" alt="Screenshot 2026-06-19 204632" src="https://github.com/user-attachments/assets/15bfc67e-46f4-4b0f-9d98-460391ed76dc" />
 <img width="1908" height="917" alt="Screenshot 2026-06-19 212104" src="https://github.com/user-attachments/assets/060fb6f4-0b2a-411d-8da6-d3116e93de83" />
<img width="1918" height="917" alt="Screenshot 2026-06-19 212120" src="https://github.com/user-attachments/assets/eabdd55a-59c9-4f7e-a5e3-cd45b6467e3a" />
  
## Architecture & Workflow
This project is built using a modern full-stack architecture:
- **Frontend**: React.js powered by Vite, with Lucide Icons and a stunning glassmorphism UI.
- **Backend**: Python FastAPI, utilizing LangChain and LangGraph for the AI agent orchestration.
- **Vector Database**: ChromaDB is used locally to index database schemas, allowing the AI to perfectly understand your table structures.


The Copilot utilizes a 7-node LangGraph orchestration pipeline with parallel statistical/dashboard post-analysis and decoupled on-demand ML endpoints (`/api/forecast`, `/api/explain`).

```mermaid
graph TD
    %% Define Styles
    classDef frontend fill:#3b82f6,stroke:#1e3a8a,stroke-width:2px,color:#fff;
    classDef backend fill:#10b981,stroke:#064e3b,stroke-width:2px,color:#fff;
    classDef agent fill:#8b5cf6,stroke:#4c1d95,stroke-width:2px,color:#fff;
    classDef db fill:#f59e0b,stroke:#78350f,stroke-width:2px,color:#fff;
    classDef error fill:#ef4444,stroke:#7f1d1d,stroke-width:2px,color:#fff;

    %% Components
    User((User)) -->|"Natural Language Query"| UI["React 19 + Vite Frontend"]
    UI -->|"POST /api/chat/stream (SSE)"| API["FastAPI Backend"]

    subgraph "LangGraph Orchestration"
        API --> A["1. Clarification & Intent Agent"]
        A -->|"Needs Details / Irrelevant"| API
        A -->|"Data Query"| B["2. Schema Discovery Agent"]
        B -.->|"Cached / RAG Metadata"| VDB[("ChromaDB + RAM Cache")]
        B --> C["3. Plan & SQL Generator (Gemini / LLaMA 3.3-70B)"]

        C --> D{"4. SQL Guardrail (SQLGlot AST)"}
        D -->|"Security Violation"| H
        D -->|"Safe Read-Only"| E["5. Execution Agent"]

        E -.->|"Routed SQL"| DB[("PostgreSQL / MySQL / SQLite")]

        E -->|"Error & retries < 3"| C
        E -->|"Success DataFrame"| G["6. Parallel Post-Analysis<br/>(Stats Insights + Dashboard + Opt. Forecast)"]
        G --> H["7. Synthesis Agent"]
    end

    UI -->|"On-Demand ML"| ML["/api/forecast (Prophet / Holt-Winters / Linear)<br/>/api/explain (XGBoost + SHAP)"]
    ML -.-> DB
    H -->|"Response, Charts & Insights"| API
    API -->|"SSE Progress & Final Payload"| UI

    %% Styling Assignment
    class User,UI frontend;
    class API backend;
    class A,B,C,E,G,H,ML agent;
    class D error;
    class VDB,DB db;
```

# Getting Started

## 1. Environment Setup

Copy `.env.example` to `.env` in the repository root and set your `GEMINI_API_KEY` (or `GROQ_API_KEY`) along with MySQL or PostgreSQL connection settings:

```bash
cp .env.example .env
```

## 2. Backend Setup

```bash
# Create and activate a virtual environment
python -m venv venv

# On Windows
venv\Scripts\activate

# On macOS/Linux
source venv/bin/activate

# On macOS (Apple Silicon / Intel), ensure OpenMP is installed for XGBoost:
# brew install libomp

# Install dependencies
pip install -r requirements.txt

# (Optional) Seed sample 2024-2026 sales & products data into configured MySQL or PostgreSQL database
python -m backend.seed_data

# Start the backend server
uvicorn backend.main:app --reload
```

### 3. Frontend Setup
Open a new terminal window, navigate to the frontend directory, and start the React app:
```bash
cd frontend
npm install
npm run dev
```

### 4. Usage
1. Open your browser to `http://localhost:5173`.
2. Click **Add Connection** in the sidebar to link your SQL database.
3. Ask a question like *"Show monthly revenue by region and product category"* or *"Forecast next month's revenue"*!

## Environment Variables
See [`.env.example`](.env.example) and [`frontend/.env.example`](frontend/.env.example) for required variables (`GEMINI_API_KEY`, `GEMINI_MODEL`, optional `GROQ_API_KEY`, `DATABASE_URL` / `DB_*`, `ALLOWED_ORIGINS`, `VITE_API_BASE_URL`). Health check endpoint: `GET /api/health`.

## Deployment (Vercel Services Full-Stack)
Root [`vercel.json`](vercel.json) configures **Vercel Services (Beta)** to deploy both tiers in one Vercel project:
- **Frontend Service (`frontend/`)**: Vite + React SPA served at `/(.*)` (uses same-origin `/api/*` calls automatically when `VITE_API_BASE_URL` is unset).
- **Backend Service (`backend/`)**: FastAPI ASGI app (`asgi:app`) mounted at `/api/(.*)` with `/tmp/chroma_db` storage when `VERCEL=1`.
- **Environment Variables**: Set `GEMINI_API_KEY`, `GEMINI_MODEL=gemini-flash-lite-latest`, `VERCEL_SUPPORT_LARGE_FUNCTIONS=1` (for the ML stack), and optional cloud `DATABASE_URL` in Vercel Project Settings.

## Running Tests
```bash
# Backend unit & API tests
.venv/bin/python -m unittest discover -s backend/tests -v

# Frontend unit tests, lint & production build
cd frontend && npm test && npm run lint && npm run build

# Live full-stack E2E tests (requires backend on :8000 and frontend on :5173)
cd frontend && npm run test:e2e
```
