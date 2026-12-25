# FlowTwin — AI-Powered Digital Twin for Small Businesses

> **Simulate Before You Decide.**

FlowTwin helps small retail businesses evaluate operational decisions before implementing them in real life. Import your sales, product, inventory, and supplier data. Build a digital representation of your business. Modify assumptions, run simulations, compare alternatives, and understand the possible operational and financial consequences.

**Target Market:** Small grocery and convenience stores in India
**Default Currency:** INR (₹)
**Default Locale:** English (architecture supports Indian regional languages)

---

## Features

- **Business Dashboard** — Real-time KPIs calculated from your data
- **Data Import** — CSV/Excel upload with validation, preview, and error reporting
- **Inventory Explorer** — Searchable, sortable product table with risk indicators
- **Simulation Lab** — Configure and run what-if scenarios (demand, lead time, pricing, safety stock)
- **Scenario Comparison** — Compare baseline vs. multiple alternatives with charts
- **AI Business Advisor** — Plain-English explanations of simulation results
- **Reports & Exports** — CSV exports and printable PDF reports

---

## Technology Stack

| Layer | Technology |
|-------|------------|
| Frontend | HTML5, CSS3, Vanilla JavaScript, Chart.js, Jinja2 |
| Backend | Python 3.11+, Flask 3.0, Flask Blueprints |
| Data | Pandas, NumPy |
| Database | MongoDB (PyMongo) |
| File Parsing | Python CSV, openpyxl |
| Testing | pytest |
| Auth | Flask-Login, Flask-WTF (CSRF), Google Auth |

---

## Quick Start (Windows PowerShell)

### Prerequisites

- Python 3.11 or higher
- MongoDB 6.0+ (optional — demo mode works without it)
- Git

### Installation

```powershell
# 1. Clone the repository
git clone <repository-url>
cd flowtwin

# 2. Create virtual environment
python -m venv venv
venv\Scripts\Activate.ps1

# 3. Install dependencies
pip install -r requirements.txt

# 4. Configure environment
Copy-Item .env.example .env
# Edit .env with your settings (see Configuration below)

# 5. Run the application
python app.py
```

The app will be available at `http://localhost:5000`

### Configuration

Edit `.env` with your settings:

```env
# Local development values (also shown in .env.example)
SECRET_KEY=dev-secret-key-change-in-production
FLASK_ENV=development
MONGO_URI=mongodb://localhost:27017/flowtwin
MONGODB_DB_NAME=flowtwin
DEMO_MODE_ENABLED=true
SESSION_COOKIE_SECURE=false
# Optional: enable Google sign-in with a Google Identity Services Web client ID
GOOGLE_CLIENT_ID=your-client-id.apps.googleusercontent.com
```

For production, configure these in your hosting platform, not in a committed file.
Generate a secret key in PowerShell with:

```powershell
python -c "import secrets; print(secrets.token_hex(32))"
```

Set `FLASK_ENV=production`, the generated `SECRET_KEY`, and a valid `MONGO_URI`.
Production startup requires both credentials, enforces secure session cookies,
disables debug and demo mode, and rejects `FLASK_DEBUG=true`. A production `SECRET_KEY`
must contain at least 32 characters and must not be a placeholder or low-variety value.
See the [Deployment Guide](docs/deployment.md) for the complete checklist.

### Google sign-in

FlowTwin uses Google Identity Services' standard sign-in button and posts the
returned ID token to its same-origin Flask callback. The backend verifies Google's
signature and token claims with `google-auth`; it never trusts browser-supplied
profile fields. Only the OAuth **Web application client ID** is needed.
`GOOGLE_CLIENT_ID` is public and may be present in the login page; do not add a
client secret. No Gmail, Drive, or paid Google API access is requested.

Set `GOOGLE_CLIENT_ID` in the local `.env` and in Render's environment settings.
In Google Cloud Console, configure the OAuth consent screen for external users
and add authorized JavaScript origins for each site where FlowTwin runs, such as
`http://localhost:5000` locally and `https://<your-render-service>.onrender.com`
in production. This popup flow does not use an OAuth redirect URI. Google
sign-in for password accounts with the same email is intentionally not linked;
those users should continue with their password.

On Render, use `pip install -r requirements.txt` as the build command and
`gunicorn app:app --workers 2 --bind 0.0.0.0:$PORT` as the start command.

Optional AI Advisor configuration:

```env
AI_ADVISOR_PROVIDER=openai  # or 'rule-based' (local, no API key)
OPENAI_API_KEY=your-key-here
AI_ADVISOR_MODEL=gpt-4o-mini
```

`MONGO_URI` is the canonical database variable. `MONGODB_URI` remains supported for
backward compatibility only when `MONGO_URI` is not set. If both variables are present,
`MONGO_URI` takes precedence.

On Windows PowerShell, configure a local or deployed environment explicitly:

```powershell
$env:MONGO_URI = "mongodb://localhost:27017/flowtwin"
$env:MONGODB_DB_NAME = "flowtwin"
$env:FLASK_ENV = "development"
$env:DEMO_MODE_ENABLED = "true"
python app.py
```

When OpenAI is enabled, FlowTwin sends your question, selected metrics from a fresh
baseline simulation, its structured assumptions, and up to ten at-risk product
summaries to OpenAI. The API key is read from the server environment and is never
included in the prompt or logs. If the key is missing or the provider fails, FlowTwin
uses the rule-based advisor. Metrics and baseline assumptions come from the server;
recommendations are suggestions, and simulated outcomes are not guarantees.

### Demo Mode

For local development, `DEMO_MODE_ENABLED=true` loads a sample Indian grocery dataset
without requiring a database. Production always disables demo mode.
The optional “Save sample data” action is limited to the authenticated demo session,
stores records under a reserved demo-business marker, and leaves existing data
unchanged on repeat requests. There is no demo reset operation; a real business that
already uses the reserved demo slug prevents seeding rather than being modified.

---

## Project Structure

```
flowtwin/
├── app.py                 # Application factory
├── config.py              # Configuration management
├── requirements.txt       # Python dependencies
├── .env.example          # Environment template
├── .gitignore
├── README.md
├── app/
│   ├── __init__.py       # Flask app factory
│   ├── extensions.py     # Flask extensions (login, csrf, mongo)
│   ├── models/           # Data models
│   ├── routes/           # Blueprint routes
│   ├── services/         # Business logic services
│   ├── simulation/       # Simulation engine
│   ├── templates/        # Jinja2 templates
│   └── static/
│       ├── css/          # Stylesheets
│       └── js/           # JavaScript modules
├── data/
│   ├── demo/             # Demo datasets
│   └── templates/        # Import templates
├── tests/                # pytest test suite
└── docs/                 # Documentation
```

---

## Demo Walkthrough

1. **Open Dashboard** — View KPIs, charts, risk indicators from demo data
2. **Inspect Inventory** — Filter by category, supplier, risk status
3. **Open Simulation Lab** — Configure demand increase, lead time changes
4. **Run Simulation** — Execute and view results
5. **Compare Scenarios** — Baseline vs. alternative strategies
6. **Ask AI Advisor** — Get plain-English explanations
7. **Export Report** — Download CSV comparison or printable report

---

## Testing

The project declares **Python 3.11 or newer** as its minimum. Dependencies are
pinned in `requirements.txt` and `requirements-test.txt`; this test run was
verified with Python 3.13.9. The project does not currently define a maximum
supported Python version or a multi-version CI matrix.

Create an isolated environment and install the pinned runtime and test dependencies
from Windows PowerShell:

```powershell
py -3.13 -m venv .venv
.\.venv\Scripts\Activate.ps1
python -m pip install --upgrade pip
python -m pip install -r requirements-test.txt

# Collect first to confirm imports and fixtures resolve
python -m pytest --collect-only -q

# Run all tests
python -m pytest -q

# Select test categories
python -m pytest -m unit -q
python -m pytest -m integration -q

# Optional coverage report
python -m pytest --cov=app --cov-report=html
```

`unit` covers isolated service and simulation logic. `integration` covers Flask
application/routes using test clients and local fakes or mocks; those tests do not
require MongoDB, OpenAI credentials, or other live services. There are currently
no tests against live external services.

---

## Documentation

- [Architecture](docs/architecture.md)
- [Simulation Methodology](docs/simulation_methodology.md)
- [API Reference](docs/api_reference.md)
- [Deployment Guide](docs/deployment.md)

---

## License

MIT License — See LICENSE file for details.

---

## Competition Submission

This project was built for a student technology competition. See `docs/competition_submission.md` for the complete feature checklist, known limitations, and future improvements.# flowtwin
# flowtwin
