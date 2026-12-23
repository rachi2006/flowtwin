# FlowTwin Deployment Guide

## Local development on Windows

Use the repository's example environment file and local MongoDB defaults:

```powershell
Copy-Item .env.example .env
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
python app.py
```

The development-only secret key, localhost MongoDB URI, debug mode, and demo mode
make the application convenient to run locally. Do not reuse the development key
or enable debug mode on a public server.

## Production settings

Set these in the hosting platform's secret/environment manager:

- `FLASK_ENV=production`
- `SECRET_KEY`: generate a unique key with
  `python -c "import secrets; print(secrets.token_hex(32))"`
- `MONGO_URI`: a valid `mongodb://` or `mongodb+srv://` URI for the production
  database. `MONGODB_URI` is accepted only as a legacy fallback.
- `MONGODB_DB_NAME` (optional; defaults to `flowtwin`)

Production startup rejects a missing or weak `SECRET_KEY`, a missing or malformed
MongoDB URI, unknown environment names, and `FLASK_DEBUG=true`. Configuration errors
are generic and do not include secret values. The configured URI is validated before
MongoDB initialization; database network availability is handled by the MongoDB
driver when the application first accesses the database.

Production always sets `DEBUG=False`, disables demo mode, keeps CSRF enabled, and
forces session and remember cookies to use `Secure`. Serve the app over HTTPS behind
a production WSGI server and trusted reverse proxy. Do not put credentials in the
repository or log the full MongoDB URI. `python app.py` refuses to start the
development server under the production profile.

The app's environment is selected by `FLASK_ENV` (`development`, `testing`, or
`production`). Invalid names fail startup rather than silently selecting the
development configuration.
