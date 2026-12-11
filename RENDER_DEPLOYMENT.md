# OLY-Chat — Render Production Deployment Guide

This guide describes how to deploy **OLY-Chat** on Render while keeping local XAMPP development working cleanly.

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
> - Keeps a single in-memory Olympic dataset index in RAM (instead of duplicating it across multiple worker processes), staying safely within Render's 512 MB starter/free memory limits.
> - Keeps `ConversationStore` multi-turn session context consistent across consecutive user requests.
> - Starts `preload_index()` in a background daemon thread automatically when imported by Gunicorn (`app:app`), so `/health` responds immediately with HTTP `200` while the dataset finishes indexing.

---

## 2. Required Environment Variables

Set these environment variables in the **Render Dashboard → Environment**:

| Variable | Required | Description / Example |
| --- | --- | --- |
| `OPENAI_API_KEY` | Yes | Your OpenAI API key |
| `FLASK_SECRET_KEY` | Yes | Long random string used to sign Flask session cookies |
| `MYSQL_HOST` | Yes | Hostname of your external MySQL server |
| `MYSQL_PORT` | Yes | MySQL port (typically `3306`, or provider-assigned port) |
| `MYSQL_USER` | Yes | External MySQL username |
| `MYSQL_PASSWORD` | Yes | External MySQL password |
| `MYSQL_DATABASE` | Yes | Database name (e.g., `oly_chat`) |
| `OPENAI_MODEL` | Optional | Defaults to `gpt-6-luna` |
| `FLASK_DEBUG` | Optional | Keep unset or `false` in production |
| `MYSQL_CONNECT_TIMEOUT` | Optional | Connection timeout in seconds (defaults to `10`) |
| `MYSQL_SSL_CA` | Optional | Path to CA certificate `.pem` if your MySQL host requires TLS verification |

Render automatically injects `PORT` and `RENDER=true` at runtime.

---

## 3. External MySQL Database Requirements

Render does not provide a built-in managed MySQL service, so OLY-Chat requires an **external MySQL database** reachable over the internet (for example: Aiven, Railway MySQL, DigitalOcean Managed MySQL, AWS RDS, or SkySQL).

1. **Network Access:** Allow inbound connections from Render (or configure TLS with `MYSQL_SSL_CA` as explained below).
2. **Schema Setup:** Create the `users` and `chat_history` tables in your external MySQL database matching your exact local schema:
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
3. **Dataset File:** Ensure `data/athlete_events_through_2026.csv` is committed in the Git repository so it is present in `data/` on Render (verify the actual CSV file is committed rather than a Git LFS pointer).

---

## 4. MySQL SSL / TLS Configuration (`MYSQL_SSL_CA`)

Many managed cloud MySQL providers (such as Aiven, DigitalOcean Managed MySQL, SkySQL, and AWS RDS) require TLS/SSL using a Certificate Authority (CA) certificate.

- **Important:** `MYSQL_SSL_CA` expects a **file path on disk**, **not** raw PEM certificate contents. Do **not** paste `-----BEGIN CERTIFICATE----- ...` text directly into the `MYSQL_SSL_CA` environment variable.
- **Uploading the CA Certificate via Render Secret Files:**
  1. Download your provider's CA certificate file (for example, `ca.pem`).
  2. In the **Render Dashboard**, open your Web Service and go to **Environment → Secret Files**.
  3. Click **Add Secret File**, set the filename to `ca.pem`, and paste the full PEM certificate contents into the Secret File editor.
  4. Render mounts Secret Files at `/etc/secrets/<filename>` (for example, `/etc/secrets/ca.pem`).
- **Configuring `MYSQL_SSL_CA`:**
  1. In **Environment Variables**, add `MYSQL_SSL_CA` with the mounted file path:
     ```text
     MYSQL_SSL_CA=/etc/secrets/ca.pem
     ```
  2. When `MYSQL_SSL_CA` is set, [database.py](database.py) passes `ssl_ca` directly to `mysql.connector.connect(...)`. When left unset (such as in local XAMPP development), standard local connections work without an SSL certificate file.

---

## 5. Local XAMPP Development

For local development with XAMPP MySQL, `database.py` defaults to:

- `MYSQL_HOST=localhost`
- `MYSQL_PORT=3306`
- `MYSQL_USER=root`
- `MYSQL_PASSWORD=` (empty)
- `MYSQL_DATABASE=oly_chat`

You can run locally using:

```powershell
.\venv\Scripts\python.exe app.py
```

Or copy `.env.example` to `.env` and fill in your local values (never commit `.env` to Git).
