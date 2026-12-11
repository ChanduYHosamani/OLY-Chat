# OLY-Chat — Render Production Deployment Guide

OLY-Chat supports **two database systems** selected automatically via environment variables:

- **Local Development (Default):** XAMPP MySQL (`mysql-connector-python`) when `DATABASE_URL` is not set.
- **Cloud Production (Render):** Aiven PostgreSQL (`psycopg`) when `DATABASE_URL` is set.

---

## 1. Render Web Service Configuration

Create a **Web Service** on Render connected to the GitHub repository (`ChanduYHosamani/OLY-Chat`) with:

- **Runtime / Environment:** Python 3
- **Build Command:**
  ```bash
  pip install -r requirements.txt
  ```
- **Start Command:**
  ```bash
  gunicorn app:app --workers 1 --threads 4 --bind 0.0.0.0:$PORT --timeout 120
  ```
- **Health Check Path:**
  ```text
  /health
  ```

> **Why `--workers 1 --threads 4`?**
> - Keeps a single in-memory Olympic dataset index in RAM (staying safely within Render's 512 MB starter/free memory limits).
> - Keeps `ConversationStore` multi-turn session context consistent across consecutive requests.
> - Starts `preload_index()` in a background daemon thread automatically when imported by Gunicorn (`app:app`), so `/health` responds immediately with HTTP `200`.

---

## 2. Required Environment Variables (Render + Aiven PostgreSQL)

Set these environment variables in **Render Dashboard → Environment**:

| Variable | Required | Description / Example |
| --- | --- | --- |
| `OPENAI_API_KEY` | Yes | Your OpenAI API key |
| `FLASK_SECRET_KEY` | Yes | Long random string used to sign Flask session cookies |
| `DATABASE_URL` | Yes | Aiven PostgreSQL connection URI (`postgres://...` or `postgresql://...`) |
| `OPENAI_MODEL` | Optional | Defaults to `gpt-6-luna` |
| `FLASK_DEBUG` | Optional | Keep unset or `false` in production |
| `DB_CONNECT_TIMEOUT` | Optional | Connection timeout in seconds (defaults to `10`) |
| `PG_SSLMODE` | Optional | Override SSL mode if not already in `DATABASE_URL` (e.g., `require`, `verify-ca`) |
| `PG_SSL_ROOTCERT` | Optional | Mounted path to Aiven CA `.pem` file if using `verify-ca` / `verify-full` |

Render automatically injects `PORT` and `RENDER=true` at runtime.

---

## 3. Aiven PostgreSQL Setup & Schema

1. **Automatic Schema Creation:** When `DATABASE_URL` is set, [database.py](database.py) automatically creates the `users` and `chat_history` tables (`CREATE TABLE IF NOT EXISTS`) and index on the first database connection.
2. **Manual Schema Initialization (Optional):** You can also initialize tables manually using the standalone script:
   ```bash
   python init_postgres_db.py
   ```
3. **PostgreSQL Schema Created:**
   ```sql
   CREATE TABLE IF NOT EXISTS users (
       id SERIAL PRIMARY KEY,
       name VARCHAR(100) NOT NULL,
       email VARCHAR(150) NOT NULL UNIQUE,
       password_hash VARCHAR(255) NOT NULL,
       created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
   );

   CREATE TABLE IF NOT EXISTS chat_history (
       id SERIAL PRIMARY KEY,
       user_id INTEGER NOT NULL REFERENCES users(id) ON DELETE CASCADE,
       message TEXT NOT NULL,
       response TEXT NOT NULL,
       created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
   );

   CREATE INDEX IF NOT EXISTS idx_chat_history_user_id ON chat_history (user_id);
   ```

### Aiven PostgreSQL SSL / TLS Configuration (`PG_SSL_ROOTCERT` / `MYSQL_SSL_CA`)

- Aiven PostgreSQL connection URIs typically end with `?sslmode=require`, which works out of the box with `DATABASE_URL`.
- If you enable strict CA verification (`sslmode=verify-ca` or `sslmode=verify-full`):
  - **Important:** `PG_SSL_ROOTCERT` (and `MYSQL_SSL_CA` for MySQL) expects a **file path on disk**, **not** raw PEM certificate contents. Do **not** paste `-----BEGIN CERTIFICATE----- ...` text directly into an environment variable.
  - Upload Aiven's `ca.pem` via **Render Dashboard → Environment → Secret Files** with filename `ca.pem` (mounted at `/etc/secrets/ca.pem`).
  - Set `PG_SSL_ROOTCERT=/etc/secrets/ca.pem` (and `PG_SSLMODE=verify-ca` if not already in `DATABASE_URL`).

---

## 4. Dataset File Requirement

Ensure `data/athlete_events_through_2026.csv` is committed in the Git repository so it is present in `data/` on Render (verify the actual CSV file is committed rather than a Git LFS pointer).

---

## 5. Local Development (XAMPP MySQL)

Local development uses **XAMPP MySQL** automatically whenever `DATABASE_URL` is not set:

- `MYSQL_HOST=localhost`
- `MYSQL_PORT=3306`
- `MYSQL_USER=root`
- `MYSQL_PASSWORD=` (empty)
- `MYSQL_DATABASE=oly_chat`

Local MySQL schema (`oly_chat`):

```sql
CREATE TABLE IF NOT EXISTS users (
    id INT AUTO_INCREMENT PRIMARY KEY,
    name VARCHAR(100) NOT NULL,
    email VARCHAR(150) NOT NULL UNIQUE,
    password_hash VARCHAR(255) NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP
);

CREATE TABLE IF NOT EXISTS chat_history (
    id INT AUTO_INCREMENT PRIMARY KEY,
    user_id INT NOT NULL,
    message TEXT NOT NULL,
    response TEXT NOT NULL,
    created_at TIMESTAMP NOT NULL DEFAULT CURRENT_TIMESTAMP,
    FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE
);
```

Run locally with:

```powershell
.\venv\Scripts\python.exe app.py
```
