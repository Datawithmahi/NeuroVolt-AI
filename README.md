# NeuroVolt AI

An agentic-style EV battery monitoring and maintenance decision-support demonstration. Measurements in the included demo are simulated; the software does not connect to vehicle hardware or perform safety-critical operations.

## Architecture and development plan

1. **Workspace and architecture:** React/Vite dashboard → FastAPI REST API → SQLite persistence. Isolation Forest and Random Forest baselines operate on explicitly synthetic development data. Gemini is an optional backend-only integration; document retrieval remains local and grounded.
2. **Dashboard:** responsive battery overview, live software simulator, controllable abnormal scenario, trend chart, health estimate, document search, assistant, report download, and workflow status.
3. **API and storage:** validated REST models, SQLite tables for users, battery profiles, readings, predictions, anomaly events, diagnoses, documents/chunks, reports, and notifications.
4. **ML:** reproducible demo baselines. Do not interpret metrics as field performance. Replace the synthetic generator with verified public/field data, split by battery and time, and then train/evaluate before making engineering claims.
5. **RAG and agents:** PDF/text extraction, page-aware chunking, local TF-IDF retrieval, source references, unknown-answer behavior, and a controlled six-stage decision-support workflow. Gemini only receives retrieved excerpts for document Q&A.
6. **Automation and safety:** report generation is local by default. An outbound n8n webhook is only attempted when explicitly approved and configured. No automated battery action is implemented.
7. **Verification and delivery:** run backend tests and production frontend build, configure deployment manifests, then configure credentials and verify deployments separately. No live deployment is claimed.

## Run locally

```bash
python -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cp .env.example .env
uvicorn backend.app.main:app --reload
```

In another terminal:

```bash
cd frontend
npm install
npm run dev
```

Open `http://localhost:5173`; FastAPI docs are at `http://localhost:8000/docs`. Gemini is optional. Set `GEMINI_API_KEY` in the backend environment to enable Gemini explanations; keys are never sent to the browser. Without a key, diagnostic requests use a disclosed rule-based fallback, while RAG returns its retrieved excerpts with page citations.

## API

| Endpoint | Purpose |
|---|---|
| `GET /health` | Service health |
| `POST /api/sensors/readings` | Validate and persist a measurement; return threshold and anomaly evidence |
| `GET /api/battery/status` | Latest reading and decision |
| `GET /api/battery/history` | Bounded historical samples |
| `POST /api/predict/soh` | Demonstration SOH regression |
| `POST /api/detect/anomaly` | Isolation Forest result and uncalibrated score |
| `POST /api/ai/diagnose` | Cautious Gemini explanation or local fallback |
| `POST /api/rag/query` | Grounded retrieval with document/page sources |
| `POST /api/documents/upload` | Validate and index PDF/TXT (12 MiB maximum) |
| `GET /api/documents` | List indexed documents |
| `GET /api/agents/status` | Agent workflow and safety boundary |
| `GET /api/reports` | Recent report records |
| `POST /api/reports/generate` | Persist a report; webhook requires request approval and configured URL |
| `GET /api/metrics` | Reproducible, clearly labeled synthetic holdout metrics |
| `POST /api/auth/register` | Create an operator account |
| `POST /api/auth/login` | Return a bearer token |
| `GET /api/auth/me` | Inspect the authenticated account or local auth mode |

### Authentication and persistence

Set `AUTH_REQUIRED=true` to require bearer JWT authentication on `/api` routes. Register an operator with `/api/auth/register`, obtain a token with `/api/auth/login`, and send `Authorization: Bearer <token>`. Set a stable, high-entropy `JWT_SECRET` in production. `AUTH_REQUIRED=false` preserves the local demo and is not suitable for a public deployment.

The application supports SQLite by default and PostgreSQL when `DATABASE_URL` is set. PostgreSQL URLs commonly begin with `postgresql://` or `postgresql+psycopg://`. Neon/Render PostgreSQL users should set the provider connection URL directly. The startup migration creates the schema; use a migration tool for managed evolution before production. Uploaded files remain a separate persistent-volume/object-store concern.

## ML, RAG, and limitations

The initial Isolation Forest and Random Forest are trained deterministically on generated demonstration data. The metrics endpoint computes MAE, RMSE, and R² on a held-out synthetic set; these are **not battery dataset results**, and random splitting does not establish temporal or battery-level generalization. Precision/recall/F1 are not applicable to this regression endpoint and are not fabricated. No NASA dataset is bundled or silently represented as evaluated. Before research or production use, obtain a documented dataset, use battery-level and temporal splits, publish the exact preprocessing and evaluation protocol, and validate estimates against qualified engineering review.

Retrieval uses page-tagged text chunks and lexical TF-IDF similarity stored in SQLite. This avoids an external vector database and keeps local development lightweight, but it is not semantic embedding retrieval or ChromaDB. Gemini answers are constrained to retrieved excerpts, but generative output still requires human review. If evidence is absent, retrieval returns an explicit unknown.

Thresholds (55 °C attention, 65 °C anomaly, and 250–450 V demo pack range) are demonstration configuration, not universal battery safety limits. The displayed score is not a calibrated probability. The API has an in-process per-IP limiter (120 requests/minute), but no authentication is enabled; this limiter is not shared across workers and is not sufficient production protection. Do not expose it publicly without identity, authorization, distributed rate limiting, secret management, and security review. Uploads are size/type limited but should be further hardened for production (malware scanning, isolation, retention policy).

## Tests

```bash
pytest -q
```

## Deployment preparation

- **Cloudflare Pages:** set the Pages root directory to `frontend`, build command `npm run build`, output directory `dist`, and `VITE_API_BASE_URL` to the backend URL.
- **Render:** create a Python web service rooted at this project, build with `pip install -r requirements.txt`, start with `uvicorn backend.app.main:app --host 0.0.0.0 --port $PORT`; set `DATABASE_PATH`, `UPLOAD_DIR`, `FRONTEND_ORIGIN`, and optional secrets.
- **Persistence:** SQLite is development-only on an ephemeral container filesystem. Configure a persistent disk or migrate to managed PostgreSQL before production. Uploaded documents also require persistent storage.
- **Gemini / n8n:** both are optional external services. Configure a Gemini key server-side. Configure an n8n webhook only if needed; external notification sending is gated by an explicit report request approval.
- **Free-tier limits:** provider sleep, execution quotas, transient storage, and external API limits vary. No hosted URL has been provisioned or verified.

## Project documentation

The architecture, data flow, agent boundaries, ML methodology, RAG design, test methodology, deployment checklist, results caveats, and limitations are documented in [`docs/PROJECT_DOCUMENTATION.md`](docs/PROJECT_DOCUMENTATION.md), including Mermaid architecture, data-flow, use-case, sequence, and ER diagrams. Use-case: an operator monitors simulated pack readings, reviews threshold/model evidence, asks for a cautious explanation, retrieves a manual excerpt, and generates a maintenance report. Sequence: simulator → validated API → SQLite → ML/threshold decision → optional Gemini/RAG → report; notification delivery requires approval.

### Future work

Add authentication/role-based access, Alembic migrations and PostgreSQL, Chroma/embedding retrieval, verified battery datasets with battery- and time-separated evaluation, richer diagnostic schema validation, audit trails, abuse/rate controls, frontend automated tests, and deployment smoke tests against provisioned URLs.
