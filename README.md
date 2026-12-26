# Yusor — HR Multi-Agent Assistant

**Yusor** [(يُسر)](https://drive.google.com/drive/folders/1OD2wvYFTHIAyO9OaUVcE1hvelW9TOnow?usp=sharing) is a bilingual (Arabic / English), policy-grounded HR assistant built as a multi-agent system. Employees ask questions and submit requests in plain language. Specialist agents answer from the HR database and from Saudi Labor Law and company policy documents. A supervisor agent checks every answer before the user sees it, and risky actions wait for human approval.

> All employee data in this repository is **synthetic**. The project is a demo and portfolio piece, not a production HR system (see [Security notes](#security-notes)).

## Highlights

- **Four cooperating agents** with frozen input/output contracts: an Orchestrator routes each request to the HR Agent, the Consultant Agent, or both, and the Manager Agent validates the result (PASS / FAIL).
- **Hybrid RAG with citations**: query expansion → Qdrant vector search + BM25 keyword search → Reciprocal Rank Fusion. Answers cite their sources as `[Source: ID]`, and the Manager Agent rejects answers that cite a source that wasn't retrieved, state a number the sources don't contain, or share too little wording with them.
- **Human in the loop**: leave, bank/IBAN changes, new hires and terminations become *proposed actions*. Nothing is written until an HR manager approves it, with help from an AI **Decision Brief**.
- **Governance layer**: role-based access, prompt-injection detection, PII masking, risk classification and an audit log.
- **Fully bilingual**: Arabic questions are answered in Arabic and the UI switches to right-to-left.
- **Evaluation harness**: golden test cases per agent, 160+ offline unit tests run in CI, LLM-as-judge and Ragas RAG metrics.

### RAG evaluation

Ragas means over the 29 golden policy questions ([per-question scores](eval/golden/ragas_results.jsonl)):

| Faithfulness | Context precision | Context recall | Answer relevancy |
|---|---|---|---|
| 0.94 | 0.91 | 0.91 | 0.83 |

This is a small set written by the team, so read it as a regression baseline rather than a benchmark.

## Features

- **Ask Yusor** chat in Arabic or English: leave balance, payroll, attendance, profile, and policy / labor-law questions with `[Source: ID]` citations.
- **Self-service requests** through chat: leave, personal-info update, bank/IBAN change, certificate. Each one becomes a proposed action for approval.
- **Approvals** with an AI **Decision Brief** (employee context, historical precedent, policy citation, termination profile).
- **Grievances** (anonymous or named), reviewed by HR.
- **Onboarding & Offboarding**: new hire (with CV auto-fill) and termination (notice period, final settlement per Labor Law Art. 74–88).
- **Regulation Update Agent**: watches laws.boe.gov.sa / hrsd.gov.sa, proposes text updates, needs four-eyes approval, then re-indexes the RAG store.
- **Team Insights** (experience gap per department) and **Growth Opportunities** (CV-based growth plans).
- **Records** archive, **Payroll** PDFs, Excel/PDF exports, plus **Users** and **Audit log** pages for admins.

## Architecture

```mermaid
flowchart TD
    U[User: employee / HR / admin] --> UI[Streamlit UI<br/>bilingual, RTL]
    UI -->|JWT| API[FastAPI backend<br/>auth + RBAC]
    API --> O[Orchestrator Agent<br/>language · guardrail · intent routing]
    O -->|HR facts & requests| HR[HR Agent<br/>deterministic, SQLite]
    O -->|policy / law questions| C[Consultant Agent<br/>RAG + LLM]
    HR --> M[Manager Agent<br/>governance, PASS / FAIL]
    C --> M
    M -->|risky action| AQ[Human approval queue]
    M --> O
    HR --- DB[(SQLite)]
    C --- Q[(Qdrant<br/>policy + labor-law vectors)]
    C --- LLM[LLM provider<br/>OpenAI-compatible]
```

The full component list, data flow and role permissions are in **[ARCHITECTURE.md](ARCHITECTURE.md)**.

## Tech stack

| Layer | Technology |
|---|---|
| Frontend | Streamlit (custom theme, Arabic RTL) |
| Backend | FastAPI, Pydantic, PyJWT |
| Agents | Plain Python classes with a shared `run(input) -> dict` contract |
| Retrieval | Qdrant (in-process or server), `all-MiniLM-L6-v2` embeddings on ONNX (fastembed), in-memory BM25, RRF |
| LLM | Any OpenAI-compatible API (developed on Groq `openai/gpt-oss-120b`), with multi-key rotation and 429 failover |
| Data | SQLite (synthetic HR data), 176 policy / labor-law / WPS documents in `policy_texts/` |
| Documents | fpdf2 + uharfbuzz (Arabic PDFs), openpyxl, pypdf |

## Project structure

```text
app/
  agents/       Orchestrator, HR, Consultant, Manager, Regulation agents and helpers
  api/          FastAPI app and routers (auth, agent, approvals, leave, payroll, ...)
  db/           SQLite data-access helpers, one module per domain
  rag/          ingest, embeddings, hybrid retrieval, answer generation
  security/     JWT tokens, password hashing, governance checks
  ui/           Streamlit app, pages, styles, i18n (Arabic / English)
policy_texts/   Source documents indexed for RAG
eval/           Golden cases, eval runners, unit tests, saved results
docs/           Team workflow and the project report
agentic_hr.db   Synthetic demo database
```

## Getting started

### Prerequisites

- Python 3.11+
- An API key for an OpenAI-compatible LLM provider (for example Groq or OpenAI)

### Install

```bash
git clone https://github.com/ShahadBusaleh/YusrAgent.git
cd YusrAgent
python -m venv .venv
# Windows: .venv\Scripts\activate    macOS/Linux: source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env        # Windows PowerShell: copy .env.example .env
```

### Configure

Fill in `.env` (it is git-ignored, so never commit it): `JWT_SECRET` and `LLM_API_KEY`. Generate `JWT_SECRET` with `python -c "import secrets; print(secrets.token_urlsafe(48))"`. If it is missing or left as the example value, the API still starts, but it uses a random secret that changes on every restart and logs you out. Make sure `LLM_BASE_URL` and `LLM_MODEL` belong to the same provider (both Groq or both OpenAI). A mismatch causes 404 errors from the agent pipeline.

Optional settings:

| Variable | Default | What it does |
|---|---|---|
| `LLM_API_KEYS` | — | Several keys, comma-separated. Overrides `LLM_API_KEY`. `app/llm.py` rotates them and moves on when one hits a rate limit. Only adds capacity if each key is from a different organization. |
| `LLM_FAST_REASONING_EFFORT` | `low` | Reasoning effort for short calls (intent, translation). `""` turns it off. |
| `REGULATION_AUTO_CHECK` | `1` | `0` turns off the daily Labor Law check (laws.boe.gov.sa). |
| `REGULATION_SOURCE` | real sites | `simulated` = demo data. Only runs with a demo `SQLITE_PATH`, a demo `QDRANT_COLLECTION` and a `REGULATION_DEMO_POLICY_DIR` outside `policy_texts/`. |
| `YUSOR_PREFETCH_TRANSLATIONS` | `1` | `0` stops background Arabic translation of stored text (the eval harness does this). |
| `SHOW_DEMO_LOGINS` | `0` | `1` lists the demo accounts on the login page (`.env.example` and the Docker image set it). |
| `AI_REQUESTS_PER_MINUTE` | `10` | Calls each user can make to LLM-backed endpoints per minute. |
| `LOGIN_FAILURES_PER_MINUTE` | `10` | Failed sign-ins allowed per username per minute. |
| `CORS_ORIGINS` | `http://localhost:8501,http://127.0.0.1:8501` | Browser origins allowed to call the API, comma-separated. The Streamlit UI calls the API server-side, so it doesn't need this. `*` allows all. |

### Policy index

Nothing to set up: when `QDRANT_URL` is empty, the API embeds `policy_texts/` into an in-process Qdrant each time it starts. The index lives in memory and is rebuilt from the files on every restart.

To use a [Qdrant](https://qdrant.tech/) server instead, set `QDRANT_URL` and `QDRANT_API_KEY`, then run this once, and again after files under `policy_texts/` change:

```bash
python -m app.rag.ingest
```

To check retrieval and generation from the command line:

```bash
python -m app.rag.retrieve "What is the minimum annual leave per year?"   # expected top hit: LAW037
python -m app.rag.generate "What is the minimum annual leave per year?"
```

## Running the app

Yusor runs as two processes. Start each one in its own terminal from the project root and leave both open.

**Terminal 1 — backend (FastAPI, port 8000):**
```bash
uvicorn app.api.main:app --reload
```
Wait for `Application startup complete.`

**Terminal 2 — frontend (Streamlit, port 8501):**
```bash
streamlit run app/ui/streamlit_app.py
```
Streamlit opens `http://localhost:8501` in your browser. It reaches the backend through `API_BASE_URL` in `.env`, and chat requests go to `POST /agent/query` → `OrchestratorAgent.run`.

**Check that the backend is up:**
```bash
curl http://127.0.0.1:8000/health      # {"status":"ok","llm_keys":{...}}
```
`llm_keys` shows how many LLM keys are configured and how many are resting after a rate limit. It never shows the key values.

### Demo accounts

Every seeded account uses the password `ChangeMe123!`. The HR manager accounts other than `EMP-0001` are deactivated:

| Role | Username | Persona |
|---|---|---|
| Employee | `EMP-0002` | Rana Al Harbi |
| HR manager | `EMP-0001` | Mona Saleh |
| Admin | `EMP-0048` | Sara Al Ghamdi |

The language button (on the login page and in the sidebar) switches the UI to Arabic. You can also just ask Yusor in Arabic. For a guided 8-minute tour, see **[DEMO_SCENARIO.md](DEMO_SCENARIO.md)**.

### Stopping

Press **Ctrl+C** in each terminal. If the terminals are gone, free the ports instead (Windows PowerShell):

```powershell
Get-NetTCPConnection -LocalPort 8000,8501 -State Listen -ErrorAction SilentlyContinue |
    ForEach-Object { Stop-Process -Id $_.OwningProcess -Force }
```

On macOS/Linux: `kill $(lsof -t -i:8000 -i:8501)`.

## Deployment

One container runs both processes and fits in 512 MB of memory:

```bash
docker build -f deploy/Dockerfile -t yusor .
docker run -p 7860:7860 -e LLM_API_KEY=... -e LLM_BASE_URL=... -e LLM_MODEL=... -e ADMIN_PASSWORD=... yusor
```

Without `ADMIN_PASSWORD`, admin sign-in is disabled. The demo database resets when the container restarts.

## Testing and evaluation

```bash
pip install -r requirements-eval.txt                  # test and evaluation packages
python -m unittest discover -s eval -p "test_*.py"   # offline unit tests, model calls mocked
python -m eval.run_eval --offline                     # HR + Manager golden cases, no API calls
python -m eval.run_eval                               # full pipeline (needs an LLM key)
```

LLM-as-judge and Ragas scoring (faithfulness, context precision/recall, answer relevancy) are described in **[eval/README.md](eval/README.md)**. Saved results are in `eval/results/` and `eval/golden/`.

## Troubleshooting

- **UI loads but every query fails with LLM errors**: check that `LLM_BASE_URL` and `LLM_MODEL` in `.env` belong to the same provider. `.env.example` shows the Groq pairing.
- **429 / quota errors**: the provider's rate limit or daily quota is used up. Wait for the reset, or add keys from other organizations to `LLM_API_KEYS`. This is not a code issue.
- **First request is slow**: the embedding model loads at API start, and the Qdrant and LLM connections warm up on first use. Later requests are faster.
- **Port already in use**: an earlier run is still bound to 8000 or 8501 (see [Stopping](#stopping)), or another app is using the port.

## Security notes

This is a demo with synthetic data, so a few things are deliberately simple:

- Seeded accounts share one documented password, and `app/security/passwords.py` uses unsalted SHA-256 hashing (isolated in one module so bcrypt/argon2 can replace it). Replace both before any real use.
- Rate limits are in memory, per account and per minute. They stop bursts, not slow use of the daily LLM quota.
- CORS allows only the local Streamlit origins by default (`CORS_ORIGINS`).
- If `JWT_SECRET` is missing or left as a placeholder, the API signs tokens with a random per-process secret, so a published default can never be used to forge a login.
- Secrets (JWT secret, Qdrant and LLM keys) are read from environment variables only. See `.env.example`.

## Documentation

| Document | Contents |
|---|---|
| [ARCHITECTURE.md](ARCHITECTURE.md) | Components, data flow, diagrams |
| [DATABASE_SCHEMA.md](DATABASE_SCHEMA.md) | Tables, columns, seeded data |
| [DEMO_SCENARIO.md](DEMO_SCENARIO.md) | Step-by-step demo script |
| [eval/README.md](eval/README.md) | Evaluation harness and metrics |
| [docs/TEAM.md](docs/TEAM.md) | Team workflow, ownership and frozen agent contracts |
| [docs/HR_Multi-Agent_Assistant_Report.md](docs/HR_Multi-Agent_Assistant_Report.md) | Project report |

## Development conventions

- Don't change the columns of existing tables. Add new tables only (see `DATABASE_SCHEMA.md`).
- RAG is shared infrastructure used by the Consultant Agent, not a separate agent.
- Don't rename the frozen agent contract keys in [docs/TEAM.md](docs/TEAM.md).

## Team

Built by a four-person team:
[@ShahadBusaleh](https://github.com/ShahadBusaleh) ·
[@aeshahs22-ops](https://github.com/aeshahs22-ops) ·
[@AmalAlbaraiki](https://github.com/AmalAlbaraiki) ·
[@ghaidaaljahmi-ux](https://github.com/ghaidaaljahmi-ux)

## License

Released under the [MIT License](LICENSE).
