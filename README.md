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
| Auth | Flask-Login, Flask-WTF (CSRF) |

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
# Required for production
SECRET_KEY=generate-with-python -c "import secrets; print(secrets.token_hex(32))"
MONGO_URI=mongodb://localhost:27017/flowtwin
MONGODB_DB_NAME=flowtwin

# Optional: Enable the OpenAI-powered AI Advisor
AI_ADVISOR_PROVIDER=openai  # or 'rule-based' (local, no API key)
OPENAI_API_KEY=your-key-here
AI_ADVISOR_MODEL=gpt-4o-mini

# Optional: Session security (requires HTTPS)
SESSION_COOKIE_SECURE=false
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

For production, set `FLASK_ENV=production`, `SECRET_KEY`, and `MONGO_URI` in the
hosting platform's environment settings. Do not commit the URI or place credentials
in repository files. The application does not log database credentials and startup
fails safely when the production database configuration is missing or malformed.
`SECRET_KEY` must be at least 32 characters and must not use a development placeholder.

When OpenAI is enabled, FlowTwin sends your question and a summary of the current
simulation (including its highest-risk products) to OpenAI to generate the answer.
The API key is read from the server environment and is never included in the prompt.
Without an OpenAI key, keep `AI_ADVISOR_PROVIDER=rule-based`.

### Demo Mode

If MongoDB is not available or `DEMO_MODE_ENABLED=true`, FlowTwin loads a sample Indian grocery dataset automatically. No database setup required for evaluation.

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

```powershell
# Run all tests
pytest

# Run with coverage
pytest --cov=app --cov-report=html

# Run specific test module
pytest tests/test_simulation.py -v
```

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
