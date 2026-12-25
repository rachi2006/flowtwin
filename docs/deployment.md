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
- `GOOGLE_CLIENT_ID`: the OAuth 2.0 Web application client ID from Google Cloud
  (optional; omit it to disable Google sign-in)

For a Render Web Service, use `pip install -r requirements.txt` as the build
command and `gunicorn app:app --workers 2 --bind 0.0.0.0:$PORT` as the start
command. Add the values above in Render Dashboard -> your service -> Environment.
Do not use `python app.py` for production; the project intentionally rejects the
built-in development server under the production profile.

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

## Google Identity Services

Create or use an OAuth 2.0 **Web application** client in Google Cloud Console.
Configure its authorized JavaScript origins:

- Local development: `http://localhost:5000` (or the exact origin/port used locally)
- Render: `https://<your-render-service>.onrender.com` (replace with the service's
  actual HTTPS origin)

The FlowTwin button uses Google's popup mode and sends its ID token to the same
origin, so no authorized redirect URI is required. Add every deployed custom
domain as an authorized JavaScript origin as well. If the consent screen is in
testing mode, Google restricts sign-in to its test users; publish/configure the
external app for the intended eligible visitors.
In production, the browser origin must be HTTPS and use the same host as the
FlowTwin request; the callback's CSRF token is also required, including behind
Render's HTTPS proxy.

Set `GOOGLE_CLIENT_ID` to the Web client ID in local `.env` and in Render's
Environment settings (Render Dashboard -> your web service -> Environment ->
Add Environment Variable). The client ID is public. This flow verifies ID tokens and
does not need a client secret, access token, billing, or additional Google API
scopes. Never put a client secret in `.env.example`, HTML, JavaScript, or a
browser response. Rotate any client secret that has been exposed and remove
local credential notes from the project directory.

On the first authentication or account registration, FlowTwin ensures these
unique indexes on the existing `users` collection:

```javascript
db.users.createIndex({ email: 1 }, { unique: true, name: "uniq_users_email" })
db.users.createIndex(
  { google_sub: 1 },
  {
    unique: true,
    partialFilterExpression: { google_sub: { $type: "string" } },
    name: "uniq_users_google_sub"
  }
)
```

Existing password users are not linked to Google by matching email. Resolve
duplicate existing email values before enabling the unique email index; index
creation reports a database error rather than authenticating ambiguously. New
Google users receive their own business and all business records remain scoped
to that business ID.

## Google sign-in verification

Run the focused automated tests with:

```powershell
pytest tests/test_auth.py
```

After configuring a real Google client and MongoDB, also verify manually:

1. Sign in with an existing email/password account.
2. Sign in with a new Google account and confirm a user and business are created.
3. Sign in again with that Google account and confirm no duplicate is created.
4. Sign in with a second Google account and confirm it receives a separate business.
5. Confirm both methods land on the dashboard; sign out and confirm private routes
   return to sign-in.
6. Confirm each account sees only its own imported business data.
7. Submit an invalid/expired credential and verify the generic sign-in error.
8. Repeat using the configured local origin and the deployed HTTPS origin.
