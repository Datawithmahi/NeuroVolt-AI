from __future__ import annotations

import json
import logging
import math
import os
import sqlite3
import threading
import time
import uuid
from collections import defaultdict, deque
from contextlib import asynccontextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen

import numpy as np
from fastapi import Depends, FastAPI, File, HTTPException, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field
from pypdf import PdfReader
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from jose import JWTError, jwt
from passlib.context import CryptContext
from sklearn.ensemble import IsolationForest, RandomForestRegressor
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.metrics import mean_absolute_error, mean_squared_error, r2_score
from sklearn.model_selection import train_test_split

from backend.database import Database

logging.basicConfig(level=os.getenv("LOG_LEVEL", "INFO"))
logger = logging.getLogger("neurovolt")
ROOT = Path(__file__).resolve().parents[1]
DATABASE_PATH = Path(os.getenv("DATABASE_PATH", str(ROOT / "data/neurovolt.db")))
UPLOAD_DIR = Path(os.getenv("UPLOAD_DIR", str(ROOT / "uploads")))
MAX_UPLOAD_BYTES = 12 * 1024 * 1024
ALLOWED_EXTENSIONS = {".pdf", ".txt"}
DATABASE = Database(DATABASE_PATH)
AUTH_REQUIRED = os.getenv("AUTH_REQUIRED", "false").lower() == "true"
JWT_SECRET = os.getenv("JWT_SECRET", "change-this-in-production")
JWT_EXPIRE_MINUTES = int(os.getenv("JWT_EXPIRE_MINUTES", "480"))
password_context = CryptContext(schemes=["pbkdf2_sha256"], deprecated="auto")
bearer_scheme = HTTPBearer(auto_error=False)


def utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def connect() -> sqlite3.Connection:
    return DATABASE.connect()


def init_db() -> None:
    with connect() as db:
        migration_name = "001_initial_postgres.sql" if DATABASE.dialect == "postgresql" else "001_initial.sql"
        migration = ROOT / "migrations" / migration_name
        db.executescript(migration.read_text(encoding="utf-8"))
        db.execute(
            "INSERT OR IGNORE INTO battery_profiles VALUES (?, ?, ?, ?)",
            ("demo-pack", "Demo EV pack", "Lithium-ion (simulated)", utc_now()),
        )


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_db()
    yield


app = FastAPI(
    title="NeuroVolt AI",
    description="Safety-bounded EV battery monitoring and maintenance decision support.",
    version="1.0.0",
    lifespan=lifespan,
)
origins = [
    origin.strip()
    for origin in os.getenv(
        "FRONTEND_ORIGIN",
        "http://localhost:5173,http://127.0.0.1:5173,http://localhost:4173,http://127.0.0.1:4173",
    ).split(",")
    if origin.strip()
]
app.add_middleware(
    CORSMiddleware,
    allow_origins=origins,
    allow_credentials=False,
    allow_methods=["GET", "POST"],
    allow_headers=["Content-Type"],
)
_rate_buckets: dict[str, deque[float]] = defaultdict(deque)
_rate_lock = threading.Lock()


@app.middleware("http")
async def api_rate_limit(request: Request, call_next):
    if request.url.path.startswith("/api/"):
        if AUTH_REQUIRED and not request.url.path.startswith("/api/auth/"):
            authorization = request.headers.get("Authorization", "")
            scheme, _, token = authorization.partition(" ")
            if scheme.lower() != "bearer" or not token:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Authentication required."},
                    headers={"WWW-Authenticate": "Bearer"},
                )
            try:
                payload = jwt.decode(token, JWT_SECRET, algorithms=["HS256"])
                if not payload.get("sub"):
                    raise JWTError("missing subject")
            except JWTError:
                return JSONResponse(
                    status_code=401,
                    content={"detail": "Invalid or expired authentication token."},
                    headers={"WWW-Authenticate": "Bearer"},
                )
        client = request.client.host if request.client else "unknown"
        now = time.monotonic()
        with _rate_lock:
            bucket = _rate_buckets[client]
            while bucket and now - bucket[0] >= 60:
                bucket.popleft()
            if len(bucket) >= 120:
                return JSONResponse(
                    status_code=429,
                    content={"detail": "API request limit reached; retry after one minute."},
                    headers={"Retry-After": "60"},
                )
            bucket.append(now)
    return await call_next(request)


class Reading(BaseModel):
    voltage: float = Field(ge=0, le=1000)
    current: float = Field(ge=-1000, le=1000)
    temperature: float = Field(ge=-80, le=250)
    soc: float = Field(ge=0, le=100)
    soh: float = Field(ge=0, le=100)
    simulated: bool = True
    battery_id: str = "demo-pack"


class DiagnosisRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)
    reading: Reading | None = None


class RagRequest(BaseModel):
    question: str = Field(min_length=3, max_length=2000)


class ReportRequest(BaseModel):
    title: str = Field(default="Battery maintenance report", min_length=3, max_length=120)
    approve_notification: bool = False


class RegisterRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=12, max_length=128)


class LoginRequest(BaseModel):
    email: str = Field(min_length=3, max_length=254)
    password: str = Field(min_length=1, max_length=128)


def create_access_token(subject: str) -> str:
    expires = datetime.now(timezone.utc) + timedelta(minutes=JWT_EXPIRE_MINUTES)
    return jwt.encode(
        {"sub": subject, "exp": expires, "iat": datetime.now(timezone.utc)},
        JWT_SECRET,
        algorithm="HS256",
    )


def require_auth(credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme)):
    if not AUTH_REQUIRED:
        return None
    if credentials is None:
        raise HTTPException(status_code=401, detail="Authentication required.", headers={"WWW-Authenticate": "Bearer"})
    try:
        payload = jwt.decode(credentials.credentials, JWT_SECRET, algorithms=["HS256"])
        subject = payload.get("sub")
        if not subject:
            raise HTTPException(status_code=401, detail="Invalid authentication token.")
        return subject
    except JWTError as exc:
        raise HTTPException(status_code=401, detail="Invalid or expired authentication token.") from exc


@app.post("/api/auth/register")
def register(request: RegisterRequest):
    email = request.email.strip().lower()
    if "@" not in email or "." not in email.rsplit("@", 1)[-1]:
        raise HTTPException(status_code=422, detail="A valid email address is required.")
    with connect() as db:
        existing = db.execute("SELECT id FROM users WHERE email = ?", (email,)).fetchone()
        if existing:
            raise HTTPException(status_code=409, detail="An account with this email already exists.")
        user_id = str(uuid.uuid4())
        db.execute(
            "INSERT INTO users (id, email, password_hash, role, created_at) VALUES (?, ?, ?, ?, ?)",
            (user_id, email, password_context.hash(request.password), "operator", utc_now()),
        )
    return {"id": user_id, "email": email, "role": "operator"}


@app.post("/api/auth/login")
def login(request: LoginRequest):
    email = request.email.strip().lower()
    with connect() as db:
        row = db.execute(
            "SELECT id, email, password_hash, role FROM users WHERE email = ?",
            (email,),
        ).fetchone()
    if not row or not password_context.verify(request.password, row["password_hash"]):
        raise HTTPException(status_code=401, detail="Invalid email or password.")
    token = create_access_token(row["id"])
    return {"access_token": token, "token_type": "bearer", "expires_in_minutes": JWT_EXPIRE_MINUTES}


@app.get("/api/auth/me")
def auth_me(subject: str | None = Depends(require_auth)):
    if subject is None:
        return {"authenticated": False, "auth_required": AUTH_REQUIRED}
    with connect() as db:
        row = db.execute(
            "SELECT id, email, role FROM users WHERE id = ?",
            (subject,),
        ).fetchone()
    if not row:
        raise HTTPException(status_code=401, detail="User no longer exists.")
    return {"authenticated": True, "auth_required": AUTH_REQUIRED, "user": dict(row)}


def classify(reading: Reading, anomaly: bool = False) -> dict[str, Any]:
    issues: list[str] = []
    if reading.temperature >= 55:
        issues.append("Temperature exceeds the configured 55 C attention threshold")
    if reading.voltage < 250 or reading.voltage > 450:
        issues.append("Pack voltage is outside the configured 250-450 V demo range")
    if reading.soc <= 5 or reading.soc >= 98:
        issues.append("State of charge is near a configured operating boundary")
    if anomaly:
        issues.append("Isolation Forest marked this measurement as anomalous")
    status = "ANOMALY DETECTED" if anomaly or reading.temperature >= 65 else (
        "ATTENTION REQUIRED" if issues else "NORMAL"
    )
    return {
        "status": status,
        "issues": issues,
        "measurements": reading.model_dump(),
        "possible_causes": (
            ["Thermal load, cooling-system limitation, sensor error, or operating conditions; verify with qualified inspection."]
            if issues
            else ["No configured threshold exceeded in this sample."]
        ),
        "recommended_inspection": (
            "Pause demonstration use and have an appropriately qualified technician inspect the pack and sensors. "
            "This software does not control or isolate a battery."
            if issues
            else "Continue monitoring; confirm sensor calibration and operating conditions."
        ),
        "evidence_note": "Threshold-based decision support, not a safety certification or probability.",
    }


def model_bundle() -> tuple[IsolationForest, RandomForestRegressor]:
    rng = np.random.default_rng(42)
    # Development-only synthetic baseline. Replace with battery-level, time-aware
    # public or validated field data before drawing real-world conclusions.
    n = 1200
    x = np.column_stack(
        [
            rng.normal(360, 12, n),
            rng.normal(0, 35, n),
            rng.normal(27, 5, n),
            rng.uniform(10, 95, n),
        ]
    )
    health = np.clip(100 - rng.uniform(0, 1400, n) * 0.012 - rng.normal(0, 1.2, n), 55, 100)
    detector = IsolationForest(contamination=0.035, random_state=42).fit(x)
    regressor = RandomForestRegressor(n_estimators=120, min_samples_leaf=2, random_state=42)
    regressor.fit(x, health)
    return detector, regressor


ANOMALY_MODEL, SOH_MODEL = model_bundle()


def feature_row(reading: Reading) -> list[list[float]]:
    return [[reading.voltage, reading.current, reading.temperature, reading.soc]]


def store_reading(reading: Reading) -> None:
    with connect() as db:
        db.execute(
            """INSERT INTO sensor_readings
               (battery_id, voltage, current, temperature, soc, soh, simulated, created_at)
               VALUES (?, ?, ?, ?, ?, ?, ?, ?)""",
            (
                reading.battery_id, reading.voltage, reading.current,
                reading.temperature, reading.soc, reading.soh,
                int(reading.simulated), utc_now(),
            ),
        )


def latest_reading() -> Reading:
    with connect() as db:
        row = db.execute("SELECT * FROM sensor_readings ORDER BY id DESC LIMIT 1").fetchone()
    if row:
        return Reading(
            voltage=row["voltage"], current=row["current"], temperature=row["temperature"],
            soc=row["soc"], soh=row["soh"], simulated=bool(row["simulated"]),
            battery_id=row["battery_id"],
        )
    return Reading(voltage=356.4, current=18.2, temperature=29.1, soc=78, soh=96.8)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok", "service": "neurovolt-api"}


@app.post("/api/sensors/readings")
def create_reading(reading: Reading) -> dict[str, Any]:
    store_reading(reading)
    anomaly = bool(ANOMALY_MODEL.predict(feature_row(reading))[0] == -1)
    decision = classify(reading, anomaly)
    if anomaly or decision["status"] != "NORMAL":
        with connect() as db:
            db.execute(
                "INSERT INTO anomaly_events (battery_id, severity, detail, created_at) VALUES (?, ?, ?, ?)",
                (reading.battery_id, decision["status"], "; ".join(decision["issues"]), utc_now()),
            )
    return {"reading": reading.model_dump(), "decision": decision, "anomaly": anomaly}


@app.get("/api/battery/status")
def battery_status() -> dict[str, Any]:
    reading = latest_reading()
    anomaly = bool(ANOMALY_MODEL.predict(feature_row(reading))[0] == -1)
    return {"reading": reading.model_dump(), "decision": classify(reading, anomaly), "simulated": reading.simulated}


@app.get("/api/battery/history")
def battery_history(limit: int = 60) -> dict[str, Any]:
    if not 1 <= limit <= 500:
        raise HTTPException(status_code=422, detail="limit must be between 1 and 500")
    with connect() as db:
        rows = db.execute(
            "SELECT voltage, current, temperature, soc, soh, simulated, created_at FROM sensor_readings ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
    return {"readings": [dict(row) for row in reversed(rows)]}


@app.post("/api/predict/soh")
def predict_soh(reading: Reading) -> dict[str, Any]:
    prediction = float(np.clip(SOH_MODEL.predict(feature_row(reading))[0], 0, 100))
    with connect() as db:
        db.execute(
            "INSERT INTO battery_predictions (battery_id, soh, method, created_at) VALUES (?, ?, ?, ?)",
            (reading.battery_id, prediction, "synthetic-demo-random-forest", utc_now()),
        )
    return {
        "soh_estimate": round(prediction, 2),
        "method": "Random Forest baseline trained on synthetic demonstration data",
        "validated_for_real_batteries": False,
    }


@app.post("/api/detect/anomaly")
def detect_anomaly(reading: Reading) -> dict[str, Any]:
    score = float(ANOMALY_MODEL.decision_function(feature_row(reading))[0])
    is_anomaly = bool(ANOMALY_MODEL.predict(feature_row(reading))[0] == -1)
    return {
        "anomaly": is_anomaly,
        "model": "Isolation Forest",
        "score": round(score, 4),
        "score_note": "Uncalibrated model decision score; not an anomaly probability.",
        "training_data": "Synthetic demonstration data only",
    }


def gemini_answer(prompt: str) -> str | None:
    api_key = os.getenv("GEMINI_API_KEY")
    if not api_key:
        return None
    body = json.dumps({"contents": [{"parts": [{"text": prompt}]}]}).encode()
    request = Request(
        "https://generativelanguage.googleapis.com/v1beta/models/gemini-2.0-flash:generateContent",
        data=body,
        headers={"Content-Type": "application/json", "x-goog-api-key": api_key},
        method="POST",
    )
    try:
        with urlopen(request, timeout=20) as response:
            payload = json.loads(response.read())
        return payload["candidates"][0]["content"]["parts"][0]["text"]
    except (HTTPError, URLError, TimeoutError, KeyError, IndexError, json.JSONDecodeError) as exc:
        logger.warning("Gemini request failed: %s", exc)
        raise HTTPException(status_code=502, detail="The configured Gemini service did not return a usable response.") from exc


@app.post("/api/ai/diagnose")
def diagnose(request: DiagnosisRequest) -> dict[str, Any]:
    reading = request.reading or latest_reading()
    decision = classify(reading)
    prompt = (
        "You are a cautious EV battery maintenance assistant. Explain only plausible causes and safe visual/"
        "documentation checks. Never instruct the user to open, modify, charge, discharge, or service a pack. "
        "Do not claim certainty. Return a JSON object with keys summary, possible_causes, inspection_steps, "
        "limitations. Treat measurements as simulated if indicated.\\n"
        f"Question: {request.question}\\nMeasurements: {json.dumps(reading.model_dump())}\\n"
        f"Rule evidence: {json.dumps(decision)}"
    )
    answer = gemini_answer(prompt)
    if answer is None:
        answer = json.dumps({
            "summary": "Gemini is not configured. This rule-based summary uses the submitted measurements.",
            "possible_causes": decision["possible_causes"],
            "inspection_steps": [decision["recommended_inspection"]],
            "limitations": "No generative model was called; this is not a validated diagnosis.",
        })
    with connect() as db:
        db.execute(
            "INSERT INTO ai_diagnoses (question, answer, created_at) VALUES (?, ?, ?)",
            (request.question, answer, utc_now()),
        )
    return {"answer": answer, "decision": decision, "provider": "Gemini" if os.getenv("GEMINI_API_KEY") else "local-rule-fallback"}


def split_text(text: str, size: int = 900, overlap: int = 120) -> list[str]:
    clean = " ".join(text.split())
    return [clean[start : start + size] for start in range(0, len(clean), size - overlap) if clean[start : start + size].strip()]


@app.post("/api/documents/upload")
async def upload_document(file: UploadFile = File(...)) -> dict[str, Any]:
    suffix = Path(file.filename or "").suffix.lower()
    if suffix not in ALLOWED_EXTENSIONS:
        raise HTTPException(status_code=415, detail="Only PDF and plain-text documents are supported.")
    content = await file.read(MAX_UPLOAD_BYTES + 1)
    if len(content) > MAX_UPLOAD_BYTES:
        raise HTTPException(status_code=413, detail="Document exceeds the 12 MiB limit.")
    if not content:
        raise HTTPException(status_code=400, detail="The uploaded document is empty.")
    doc_id = str(uuid.uuid4())
    UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
    path = UPLOAD_DIR / f"{doc_id}{suffix}"
    path.write_bytes(content)
    chunks: list[tuple[int, str]] = []
    try:
        if suffix == ".pdf":
            reader = PdfReader(str(path))
            if reader.is_encrypted:
                raise HTTPException(status_code=400, detail="Encrypted PDFs are not supported.")
            for index, page in enumerate(reader.pages, start=1):
                chunks.extend((index, chunk) for chunk in split_text(page.extract_text() or ""))
        else:
            text = content.decode("utf-8", errors="strict")
            chunks = [(1, chunk) for chunk in split_text(text)]
    except UnicodeDecodeError as exc:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=400, detail="Text documents must be valid UTF-8.") from exc
    except Exception:
        path.unlink(missing_ok=True)
        raise
    if not chunks:
        path.unlink(missing_ok=True)
        raise HTTPException(status_code=422, detail="No extractable text was found in the document.")
    with connect() as db:
        db.execute(
            "INSERT INTO uploaded_documents (id, filename, path, created_at) VALUES (?, ?, ?, ?)",
            (doc_id, Path(file.filename or "document").name, str(path), utc_now()),
        )
        db.executemany(
            "INSERT INTO document_chunks (document_id, page, content) VALUES (?, ?, ?)",
            [(doc_id, page, chunk) for page, chunk in chunks],
        )
    return {"id": doc_id, "filename": Path(file.filename or "document").name, "chunks": len(chunks)}


@app.get("/api/documents")
def list_documents() -> dict[str, Any]:
    with connect() as db:
        rows = db.execute(
            """SELECT d.id, d.filename, d.created_at, COUNT(c.id) AS chunks
               FROM uploaded_documents d LEFT JOIN document_chunks c ON c.document_id = d.id
               GROUP BY d.id ORDER BY d.created_at DESC"""
        ).fetchall()
    return {"documents": [dict(row) for row in rows]}


@app.post("/api/rag/query")
def rag_query(request: RagRequest) -> dict[str, Any]:
    with connect() as db:
        rows = db.execute(
            """SELECT c.content, c.page, d.filename FROM document_chunks c
               JOIN uploaded_documents d ON d.id = c.document_id"""
        ).fetchall()
    if not rows:
        return {"answer": "I cannot answer from uploaded documents because none are available.", "sources": [], "grounded": False}
    texts = [row["content"] for row in rows]
    vectors = TfidfVectorizer(stop_words="english")
    try:
        matrix = vectors.fit_transform(texts + [request.question])
    except ValueError:
        return {"answer": "I could not find supporting text in the uploaded documents.", "sources": [], "grounded": False}
    scores = (matrix[-1] @ matrix[:-1].T).toarray()[0]
    best = np.argsort(scores)[::-1][:3]
    matches = [
        {"text": texts[i], "filename": rows[i]["filename"], "page": rows[i]["page"], "score": float(scores[i])}
        for i in best if scores[i] > 0
    ]
    if not matches:
        return {"answer": "I could not find supporting information in the uploaded documents.", "sources": [], "grounded": False}
    context = "\n".join(f"[{m['filename']}, page {m['page']}] {m['text']}" for m in matches)
    prompt = (
        "Answer the question using only the supplied document excerpts. If they do not contain the answer, "
        "say you do not know. Cite the source filename and page. Do not infer safety procedures beyond the text."
        f"\nExcerpts:\n{context}\nQuestion: {request.question}"
    )
    answer = gemini_answer(prompt)
    if answer is None:
        answer = "Relevant uploaded-document excerpts (Gemini not configured):\n" + "\n".join(
            f"- {m['text']} (source: {m['filename']}, page {m['page']})" for m in matches
        )
    return {
        "answer": answer,
        "sources": [{"filename": m["filename"], "page": m["page"]} for m in matches],
        "grounded": True,
        "retrieval": "TF-IDF lexical similarity over extracted, page-tagged chunks",
    }


def recent_readings(limit: int = 24) -> list[dict[str, Any]]:
    with connect() as db:
        return [dict(row) for row in db.execute(
            "SELECT voltage, current, temperature, soc, soh, simulated, created_at FROM sensor_readings ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()]


@app.get("/api/reports")
def reports() -> dict[str, Any]:
    with connect() as db:
        rows = db.execute("SELECT id, title, created_at, content FROM maintenance_reports ORDER BY created_at DESC LIMIT 30").fetchall()
    return {"reports": [dict(row) for row in rows]}


@app.post("/api/reports/generate")
def generate_report(request: ReportRequest) -> dict[str, Any]:
    reading = latest_reading()
    anomaly = bool(ANOMALY_MODEL.predict(feature_row(reading))[0] == -1)
    decision = classify(reading, anomaly)
    content = {
        "generated_at": utc_now(),
        "simulated_data": reading.simulated,
        "measurements": reading.model_dump(),
        "decision": decision,
        "recommendation": decision["recommended_inspection"],
        "safety": "Decision support only. No safety-critical actions or external notifications are performed automatically.",
    }
    report_id = str(uuid.uuid4())
    with connect() as db:
        db.execute(
            "INSERT INTO maintenance_reports (id, title, content, created_at) VALUES (?, ?, ?, ?)",
            (report_id, request.title, json.dumps(content, indent=2), utc_now()),
        )
    notification = "Anomaly review requested" if decision["status"] != "NORMAL" else "Routine battery summary ready"
    delivery = "not_requested"
    if request.approve_notification and os.getenv("N8N_WEBHOOK_URL"):
        body = json.dumps({"title": request.title, "message": notification, "report_id": report_id}).encode()
        try:
            with urlopen(Request(os.environ["N8N_WEBHOOK_URL"], data=body, headers={"Content-Type": "application/json"}, method="POST"), timeout=10) as response:
                delivery = f"sent:{response.status}"
        except (HTTPError, URLError, TimeoutError) as exc:
            logger.warning("Approved notification webhook failed: %s", exc)
            delivery = "failed"
    return {"id": report_id, "title": request.title, "content": content, "notification_delivery": delivery}


@app.get("/api/agents/status")
def agent_status() -> dict[str, Any]:
    reading = latest_reading()
    anomaly = bool(ANOMALY_MODEL.predict(feature_row(reading))[0] == -1)
    decision = classify(reading, anomaly)
    return {
        "workflow": [
            {"agent": "Battery Monitoring Agent", "status": "complete", "detail": f"Latest reading: {reading.temperature:.1f} C"},
            {"agent": "ML Prediction Agent", "status": "complete", "detail": f"Isolation Forest anomaly={anomaly}"},
            {"agent": "Fault Diagnosis Agent", "status": "complete", "detail": decision["status"]},
            {"agent": "RAG Knowledge Agent", "status": "ready", "detail": "Grounded retrieval runs on query"},
            {"agent": "Intelligent Decision Agent", "status": "complete", "detail": decision["evidence_note"]},
            {"agent": "Maintenance Automation Agent", "status": "approval_required", "detail": "Report generation is available; outbound delivery requires approval"},
        ],
        "decision": decision,
        "safety_boundary": "No agent controls, isolates, charges, discharges, or services a battery.",
    }


@app.get("/api/metrics")
def metrics() -> dict[str, Any]:
    rng = np.random.default_rng(2025)
    features = np.column_stack(
        [rng.normal(360, 12, 1000), rng.normal(0, 35, 1000), rng.normal(27, 5, 1000), rng.uniform(10, 95, 1000)]
    )
    targets = np.clip(100 - rng.uniform(0, 1400, 1000) * 0.012 - rng.normal(0, 1.2, 1000), 55, 100)
    x_train, x_test, y_train, y_test = train_test_split(features, targets, test_size=0.2, random_state=42)
    model = RandomForestRegressor(n_estimators=80, random_state=42).fit(x_train, y_train)
    predicted = model.predict(x_test)
    return {
        "dataset": "Synthetic development data (not NASA or field measurements)",
        "split": "Random holdout split; not suitable for battery-level or temporal generalization claims",
        "mae": round(float(mean_absolute_error(y_test, predicted)), 3),
        "rmse": round(float(math.sqrt(mean_squared_error(y_test, predicted))), 3),
        "r2": round(float(r2_score(y_test, predicted)), 3),
        "precision_recall_f1": None,
    }
