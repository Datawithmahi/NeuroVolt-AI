# NeuroVolt AI — Project Documentation

## Abstract

NeuroVolt AI is a software demonstration for EV battery condition monitoring, predictive fault screening, explainable maintenance support, and document-grounded assistance. It combines simulated sensor readings, deterministic ML baselines, configured decision thresholds, a FastAPI service, SQLite persistence, and an optional server-side Gemini integration. It is not a battery-management system and has no physical controls.

## Problem statement and objectives

Battery operators need timely visibility into changing pack conditions and traceable maintenance information. This project demonstrates how telemetry, anomaly screening, health estimation, technical documents, and human-approved reporting can be presented in one operator workflow. Objectives are to label simulated values clearly, persist and plot readings, expose validated APIs, retrieve cited document passages, explain decisions, and retain human approval for external notifications.

## Existing and proposed systems

Traditional threshold dashboards display readings but may not connect trend context, model screening, manuals, and maintenance reporting. The proposed prototype integrates those views while separating measured evidence from model inference and generative text. The demo currently uses generated telemetry and lexical retrieval, not a validated fleet pipeline.

## Architecture

```mermaid
flowchart LR
  UI[React + Vite dashboard] -->|REST / JSON| API[FastAPI + Pydantic]
  API --> DB[(SQLite: readings, documents, reports)]
  API --> ML[Isolation Forest + Random Forest demo models]
  API --> DEC[Threshold decision support]
  API --> RET[PDF/TXT extraction + TF-IDF retrieval]
  RET -->|retrieved excerpts only| GEM[Optional Gemini API]
  DEC --> AG[Controlled six-agent workflow]
  AG --> REP[Maintenance report]
  REP -->|explicit approval + configured URL| N8N[n8n webhook]
```

### Data flow

```mermaid
flowchart TD
  S[Simulated sensor sample] --> V[Pydantic validation]
  V --> P[Persist sample]
  P --> M[Isolation Forest + thresholds]
  M --> D[Evidence-based decision]
  D --> H[Dashboard and agent status]
  D --> R[Report generation]
  U[Manual upload] --> X[PDF/text extraction]
  X --> C[Page-tagged chunks]
  C --> Q[TF-IDF retrieval]
  Q --> A[Excerpt-grounded answer and sources]
```

## Use case and sequence

```mermaid
flowchart LR
  Operator((Operator)) --> Monitor[Start/stop simulator]
  Operator --> Fault[Enable abnormal scenario]
  Operator --> Ask[Ask diagnostic question]
  Operator --> Manual[Upload/search manual]
  Operator --> Report[Generate report]
  Report --> Approve[Approve external notification]
```

```mermaid
sequenceDiagram
  actor Operator
  participant UI as React dashboard
  participant API as FastAPI
  participant DB as SQLite
  participant ML as Demo ML + rules
  Operator->>UI: Start simulation
  loop Sample interval
    UI->>API: POST /api/sensors/readings
    API->>ML: Validate and evaluate sample
    API->>DB: Store sample and any event
    API-->>UI: Reading and decision evidence
  end
  Operator->>UI: Ask question
  UI->>API: POST /api/ai/diagnose
  API->>DB: Read latest sample and store answer
  API-->>UI: Gemini response or disclosed fallback
  Operator->>UI: Generate report
  UI->>API: POST /api/reports/generate
  API->>DB: Persist report
  API-->>UI: Report content
```

## Database ER diagram

```mermaid
erDiagram
  USERS
  BATTERY_PROFILES ||--o{ SENSOR_READINGS : has
  BATTERY_PROFILES ||--o{ BATTERY_PREDICTIONS : estimates
  BATTERY_PROFILES ||--o{ ANOMALY_EVENTS : records
  UPLOADED_DOCUMENTS ||--o{ DOCUMENT_CHUNKS : contains
  USERS { string id PK
    string email
    datetime created_at
  }
  BATTERY_PROFILES { string id PK
    string name
    string chemistry
  }
  SENSOR_READINGS { int id PK
    string battery_id FK
    float voltage
    float current
    float temperature
    float soc
    float soh
    boolean simulated
    datetime created_at
  }
  BATTERY_PREDICTIONS { int id PK
    string battery_id FK
    float soh
    string method
  }
  ANOMALY_EVENTS { int id PK
    string battery_id FK
    string severity
    string detail
  }
  AI_DIAGNOSES { int id PK
    string question
    string answer
  }
  UPLOADED_DOCUMENTS { string id PK
    string filename
    string path
  }
  DOCUMENT_CHUNKS { int id PK
    string document_id FK
    int page
    string content
  }
  MAINTENANCE_REPORTS { string id PK
    string title
    string content
  }
  NOTIFICATIONS { int id PK
    string message
    boolean approved
  }
```

## ML methodology and results

An Isolation Forest screens four telemetry features (voltage, current, temperature, SOC). A Random Forest regressor returns a demo SOH estimate. Both train deterministically from synthetic generated data. The `/api/metrics` endpoint computes MAE, RMSE, and R² on a reproducible synthetic holdout; it does not report fabricated NASA/field performance. No classification precision/recall/F1 is claimed. Random synthetic splits do not prevent battery or time leakage in an actual dataset, so the endpoint explicitly warns it cannot establish generalization. Production evaluation requires battery-grouped and time-ordered splits, dataset provenance, and independent validation.

## RAG methodology

PDF pages and UTF-8 text are extracted, whitespace-normalized, and split into overlapping chunks. Chunks and source page references persist in SQLite. TF-IDF lexical similarity retrieves up to three excerpts. If there is no overlap or no indexed text, the answer states that evidence was not found. When Gemini is configured, its prompt limits the answer to retrieved passages and requests citations; otherwise excerpts themselves are returned. This is a lightweight functional RAG alternative, not ChromaDB or dense semantic embeddings.

## AI agent workflow

The status endpoint coordinates six explicit stages: Battery Monitoring, ML Prediction, Fault Diagnosis, RAG Knowledge, Intelligent Decision, and Maintenance Automation. The first, second, third, and fifth stages expose reading/model/rule evidence; RAG runs when queried; report/webhook handling occurs only when requested. The agents cannot control, isolate, charge, discharge, or service a pack.

## Technology stack

React, TypeScript, Vite, custom CSS, Recharts, Lucide, Python 3.12, FastAPI, Pydantic, SQLite, NumPy, scikit-learn, pypdf, optional Gemini REST API, and optional n8n webhook.

## Testing methodology

`backend/tests/test_api.py` covers health, default state, normal and abnormal readings, SOH API transparency, unknown-answer handling, report generation, and text upload/retrieval citations. The frontend is verified by TypeScript compilation and a Vite production build. Browser-based end-to-end testing and deployed URL verification remain future tasks because no deployment is provisioned.

## Results, limitations, and safety

The local dashboard, REST endpoints, simulation, synthetic ML baseline, document ingestion/retrieval, and JSON report generation operate without paid services. Gemini and webhook delivery require optional credentials. Thresholds are demo settings, not universal safety limits. The demo has no authentication or production rate limiting; SQLite and local uploads need persistent, access-controlled storage. Do not use estimates to make safety-critical decisions.

## Deployment

Use the project README and `render.yaml` for the Render API and persistent disk. Deploy the `frontend` directory to Cloudflare Pages with `VITE_API_BASE_URL`. Set the backend CORS origin to the exact Pages origin and put Gemini secrets only in backend environment settings. No live URL is claimed as deployed or verified.

## Future enhancements

Obtain approved public/field battery datasets and build battery-level/temporal evaluations; add dense embeddings/vector storage; implement authentication, role permissions, database migrations, API rate limiting, upload malware scanning, comprehensive browser/E2E tests, and monitored production deployments.
