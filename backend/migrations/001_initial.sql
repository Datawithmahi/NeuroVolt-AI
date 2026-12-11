CREATE TABLE IF NOT EXISTS users (
    id TEXT PRIMARY KEY, email TEXT UNIQUE NOT NULL, password_hash TEXT NOT NULL,
    role TEXT NOT NULL DEFAULT 'operator', created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS battery_profiles (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, chemistry TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS sensor_readings (
    id INTEGER PRIMARY KEY AUTOINCREMENT, battery_id TEXT NOT NULL,
    voltage REAL NOT NULL, current REAL NOT NULL, temperature REAL NOT NULL,
    soc REAL NOT NULL, soh REAL NOT NULL, simulated INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS battery_predictions (
    id INTEGER PRIMARY KEY AUTOINCREMENT, battery_id TEXT NOT NULL,
    soh REAL NOT NULL, method TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS anomaly_events (
    id INTEGER PRIMARY KEY AUTOINCREMENT, battery_id TEXT NOT NULL,
    severity TEXT NOT NULL, detail TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS ai_diagnoses (
    id INTEGER PRIMARY KEY AUTOINCREMENT, question TEXT NOT NULL,
    answer TEXT NOT NULL, created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS uploaded_documents (
    id TEXT PRIMARY KEY, filename TEXT NOT NULL, path TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS document_chunks (
    id INTEGER PRIMARY KEY AUTOINCREMENT, document_id TEXT NOT NULL,
    page INTEGER NOT NULL, content TEXT NOT NULL,
    FOREIGN KEY(document_id) REFERENCES uploaded_documents(id)
);
CREATE TABLE IF NOT EXISTS maintenance_reports (
    id TEXT PRIMARY KEY, title TEXT NOT NULL, content TEXT NOT NULL,
    created_at TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS notifications (
    id INTEGER PRIMARY KEY AUTOINCREMENT, message TEXT NOT NULL,
    approved INTEGER NOT NULL DEFAULT 0, created_at TEXT NOT NULL
);
