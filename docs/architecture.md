# FlowTwin Architecture Documentation

## Overview

FlowTwin is a Flask-based web application that provides a digital twin for small retail businesses. It enables users to import business data, run what-if simulations, compare scenarios, and receive AI-powered recommendations.

## High-Level Architecture

```
┌─────────────────────────────────────────────────────────────────┐
│                        FlowTwin Application                      │
├─────────────────────────────────────────────────────────────────┤
│  Frontend (Jinja2 + Vanilla JS + Chart.js)                     │
│  ├── Dashboard          ├── Inventory Explorer                 │
│  ├── Data Import        ├── Simulation Lab                     │
│  ├── Scenario Comparison├── AI Business Advisor                │
│  └── Reports & Exports                                           │
├─────────────────────────────────────────────────────────────────┤
│  Backend (Flask 3.0 + Blueprints)                              │
│  ├── app/routes/main.py        - Landing page, health check     │
│  ├── app/routes/auth.py        - Flask-Login + Google ID token auth │
│  ├── app/routes/dashboard.py   - KPIs, charts, risk indicators  │
│  ├── app/routes/inventory.py   - Product table, detail views    │
│  ├── app/routes/import_data.py - CSV/Excel upload & validation  │
│  ├── app/routes/simulation.py  - What-if scenario execution     │
│  ├── app/routes/scenarios.py   - Comparison, persistence        │
│  ├── app/routes/advisor.py     - AI advisor (rule-based/LLM)    │
│  ├── app/routes/reports.py     - CSV exports, printable reports │
│  └── app/routes/api.py         - JSON API endpoints             │
├─────────────────────────────────────────────────────────────────┤
│  Services Layer                                                 │
│  ├── app/services/demo_data.py   - Indian grocery demo dataset  │
│  ├── app/services/business_data.py - Business-scoped data loader│
│  ├── app/services/inventory.py   - KPI calculations, metrics    │
│  └── app/services/import_service.py - File parsing & validation │
├─────────────────────────────────────────────────────────────────┤
│  Simulation Engine (Independent of Flask)                       │
│  ├── app/simulation/engine.py    - Daily event loop, formulas   │
│  └── app/simulation/replenishment.py - (s, Q) policies         │
├─────────────────────────────────────────────────────────────────┤
│  Data Models                                                    │
│  ├── app/models/user.py          - Password/Google user identity │
│  ├── app/models/business.py      - Multi-tenant business        │
│  ├── app/models/product.py       - Inventory items              │
│  ├── app/models/sales.py         - Daily sales records          │
│  ├── app/models/supplier.py      - Supplier information         │
│  ├── app/models/purchase_order.py - Incoming orders             │
│  └── app/models/scenario.py      - Scenarios & results          │
├─────────────────────────────────────────────────────────────────┤
│  Data Layer (MongoDB via PyMongo)                               │
│  ├── users, businesses, products, sales_records                 │
│  ├── suppliers, purchase_orders, import_batches, scenarios       │
│  └── simulation_results                                         │
└─────────────────────────────────────────────────────────────────┘
```

## Design Principles

### Separation of Concerns
Each layer has a single responsibility:
- **Routes**: HTTP handling, request/response, template rendering
- **Services**: Business logic, calculations, data transformation
- **Simulation**: Pure Python engine, no framework dependencies
- **Models**: Data structure, serialization, validation
- **Templates**: Presentation only, no business logic

### Simulation Engine Independence
The simulation engine (`app/simulation/engine.py`) can be used directly from Python without Flask:
```python
from app.simulation.engine import SimulationEngine
from app.models.scenario import ScenarioAssumptions

engine = SimulationEngine()
result = engine.run_simulation(products, suppliers, pos, sales, assumptions)
```

This enables:
- Unit testing without HTTP overhead
- Batch simulation runs
- Integration with other tools (Jupyter, scripts)
- Easy validation of methodology

### Demo Mode Fallback
Only the explicit `demo-user` session uses `DemoDataService`. Authenticated business users read records filtered by their associated `business_id`; a missing or unavailable business does not fall back to demo data. Demo users can preview imports but cannot persist them.

### Business Data Imports
Imports support the selectable products, suppliers, sales, and purchase-order schemas in UTF-8 CSV and XLSX. Combined workbooks use the selected entity's matching sheet. Files are limited to 10 MiB and 10,000 data rows; duplicate, missing, and unexpected headers are rejected, and malformed rows, duplicate records, invalid references, and formula-like cells are reported before confirmation. Imports are append-only: existing records are never replaced. Each confirmation is revalidated against current business data, repeated file submissions are blocked by a business-scoped content hash, and unique compound indexes protect logical record keys. MongoDB transactions are not assumed; if an insert fails, the importer deletes only the exact IDs it planned to insert and reports if rollback itself is incomplete.

## Data Flow

### Dashboard Request
```
GET /dashboard/
    → dashboard_bp.index()
    → BusinessDataService.get_current_data()
    → business_id-scoped MongoDB records, or demo data for demo-user
    → InventoryService.enrich_products_with_metrics()
    → InventoryService.calculate_revenue_and_profit()
    → InventoryService.get_daily_sales_chart_data()
    → InventoryService.get_category_breakdown()
    → render_template('dashboard/index.html', ...)
```

### Simulation Request
```
POST /simulation/run
    → simulation_bp.run_simulation()
    → Parse form data → ScenarioAssumptions
    → BusinessDataService.get_current_data()
    → SimulationEngine.run_simulation()
    → SimulationResult.to_dict()
    → jsonify(result)
```

### Import Validation
```
POST /import/preview
    → import_bp.preview_import()
    → ImportService.parse_file()
    → ImportService.validate_and_preview()
    → Returns file-level errors separately from row-specific {accepted, rejected, errors, preview_data}

POST /import/confirm
    → require an active, authorized business and supported import role
    → re-parse and re-validate the uploaded CSV/XLSX against that business
    → reserve an idempotency record and enforce business-scoped unique keys
    → insert model-shaped documents; roll back only this request's inserted IDs on failure
```

### AI Advisor Data Flow (Audit Baseline)
```
GET /advisor/ or POST /advisor/ask
    → require an authenticated session
    → BusinessDataService.get_current_data()
    → active user's business_id-scoped records, or demo data for the explicit demo-user
    → create default 30-day ScenarioAssumptions
    → run a new SimulationEngine baseline (saved scenarios are not loaded)
    → send a compact metric summary to OpenAI, or use the rule-based response
```

The question endpoint accepts a question only; it does not accept a business or
scenario identifier. Thus a caller cannot select another tenant's data through this
route, and no previously saved scenario is implied by a response. At audit time,
OpenAI received calculated baseline metrics but not the assumptions, while rule-based
responses included generic what-if claims that were not simulated. Provider errors
also did not use the rule-based fallback.

### AI Advisor Data Flow (Issue 17)
The advisor still loads through `BusinessDataService`, so business requests remain
scoped to the authenticated user's active business; only the explicit demo session
uses demo data. Each request runs a fresh 30-day baseline using the current business
data and records the `SimulationResult` assumptions. The advisor does not read saved
scenarios and does not accept a business or scenario selector. If products are
missing or a baseline cannot be calculated, it reports that no simulation is
available instead of presenting zeroes as results.

OpenAI receives an allow-listed set of baseline metrics, the structured assumptions,
and up to ten at-risk product summaries. Its output is restricted to qualitative
recommendation, trade-off, and next-action text. The server supplies the displayed
metrics, assumptions, and “no alternative scenario was run” comparison directly
from the simulation; generated output cannot replace those fields. Quantified or
unrun-scenario claims in the generated advice are rejected. Missing credentials,
timeouts, rate limits, provider errors, and invalid output use the rule-based answer.
Logs include only the exception type, never the API key, prompt, or business payload.
Recommendations remain suggestions; simulation results are not guaranteed outcomes.

## Database Schema

### Collections
| Collection | Purpose | Key Indexes |
|------------|---------|-------------|
| `users` | Authentication | `email` (unique), `business_id` |
| `businesses` | Multi-tenancy | `owner_id` |
| `products` | Inventory items | `business_id`, `product_id` (unique per business) |
| `sales_records` | Daily sales | `business_id`, `product_id`, `date` |
| `suppliers` | Supplier info | `business_id`, `supplier_id` (unique per business) |
| `purchase_orders` | Incoming orders | `business_id`, `order_id`, `status` |
| `scenarios` | What-if scenarios | `business_id`, `is_baseline` |
| `simulation_results` | Cached results | `scenario_id` |

### Ownership Enforcement
All queries include `business_id` filter to ensure multi-tenant isolation:
```python
products = mongo.db.products.find({'business_id': ObjectId(business_id)})
```

## Frontend Architecture

### CSS Design System
- **CSS Custom Properties**: All colors, spacing, typography defined in `:root`
- **Dark Theme**: Navy/charcoal base with teal/cyan accents
- **Responsive**: Mobile-first, sidebar collapses on <1024px
- **Print Styles**: Dedicated `@media print` for reports

### JavaScript Module (`static/js/main.js`)
- **FlowTwin namespace**: Single global object with utilities
- **Chart.js wrapper**: `createChart()`, `destroyChart()` for lifecycle management
- **API helpers**: `apiGet()`, `apiPost()` with consistent error handling
- **UI components**: Sidebar toggle, modals, flash messages, table sorting

### Chart Strategy
- **Chart.js 4.x** via CDN
- **Consistent theming**: Uses CSS variables via Chart.js scriptable options
- **Destroy on navigation**: Prevents memory leaks in SPA-like navigation

## Security

### Authentication
- **Flask-Login** for session management
- **Werkzeug** password hashing (PBKDF2 with SHA-256)
- **Protected routes**: `@login_required` decorator

### CSRF Protection
- **Flask-WTF** CSRF protection on all forms
- **Exemptions**: API endpoints use token-based auth (future)

### Input Validation
- **File uploads**: Size limit (16MB), extension whitelist
- **Data import**: Row-level validation, type checking, reference integrity
- **SQL injection**: Not applicable (MongoDB), but NoSQL injection prevented by using PyMongo's parameterized queries

### Data Privacy
- **Demo mode**: No real data persisted
- **External AI**: Customer data never sent to LLM APIs (rule-based fallback default)

## Configuration

### Environment Variables
| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `SECRET_KEY` | Yes (prod) | local-only dev key | Flask session secret; production needs a non-placeholder, high-variety key of at least 32 characters |
| `MONGO_URI` | Yes (prod) | localhost | Canonical MongoDB connection string; legacy fallback remains supported |
| `MONGODB_URI` | No | - | Legacy fallback for MONGO_URI |
| `MONGODB_DB_NAME` | No | flowtwin | Database name |
| `FLASK_ENV` | No | development | Environment name |
| `DEMO_MODE_ENABLED` | No | true in development | Enable demo dataset; forcibly disabled in production |
| `SESSION_COOKIE_SECURE` | No | false in development | Secure cookie flag; forcibly enabled in production |
| `FLASK_DEBUG` | No | false | Must not enable debug mode in production |
| `AI_ADVISOR_PROVIDER` | No | rule-based | AI provider type |
| `OPENAI_API_KEY` | No | - | OpenAI API key |
| `ANTHROPIC_API_KEY` | No | - | Anthropic API key |

### Configuration Classes
- `DevelopmentConfig`: Debug=True, demo mode, local MongoDB
- `TestingConfig`: local test database, CSRF disabled, isolated from external MongoDB environment settings
- `ProductionConfig`: Debug=False, secure cookies, no demo mode, validated secret and required MongoDB URI
- Unknown `FLASK_ENV` values fail startup instead of falling back to development.

## Deployment Considerations

### Development
```bash
python -m venv venv
venv\Scripts\Activate.ps1
pip install -r requirements.txt
copy .env.example .env
python app.py
```

### Production
- Use WSGI server (Gunicorn/uWSGI)
- Set `FLASK_ENV=production`
- Configure `SECRET_KEY` and `MONGO_URI`
- `MONGO_URI` wins if both `MONGO_URI` and legacy `MONGODB_URI` are set
- Use a generated secret of at least 32 characters; production rejects placeholders and low-variety values.
- Production enforces secure session cookies, disables demo mode, and rejects `FLASK_DEBUG=true`.
- Run behind reverse proxy (Nginx)

### Docker (Future)
```dockerfile
FROM python:3.11-slim
WORKDIR /app
COPY requirements.txt .
RUN pip install -r requirements.txt
COPY . .
EXPOSE 5000
CMD ["gunicorn", "-b", "0.0.0.0:5000", "app:app"]
```

## Extensibility Points

### Adding New Simulation Parameters
1. Extend `ScenarioAssumptions` dataclass
2. Update `_apply_assumptions()` in engine
3. Add form fields in `simulation/index.html`
4. Update API schema in `api.py`

### Adding New Replenishment Policies
1. Subclass `ReplenishmentPolicy`
2. Implement `calculate_order_quantity()`
3. Register in `get_policy()` factory

### Adding New AI Providers
1. Implement `AdvisorProvider` interface
2. Add to `AI_ADVISOR_PROVIDER` config
3. Update `advisor_bp.ask_advisor()`

### Adding New Export Formats
1. Add route in `reports_bp`
2. Implement formatter (CSV, PDF, Excel)
3. Add button in `reports/index.html`

## Performance Considerations

### Simulation Engine
- **O(products × days)** complexity
- Typical: 25 products × 60 days = 1,500 iterations
- Runs in <100ms on modern hardware
- No database calls during simulation

### Database
- **Indexes** on all foreign keys and query fields
- **Projection** to limit fields in list views
- **Pagination** for large result sets

### Frontend
- **Chart destruction** on navigation
- **Debounced** search/filter inputs
- **CDN** for Chart.js and fonts

## Monitoring & Debugging

### Health Check
```
GET /health → {"status": "ok", "service": "FlowTwin"}
```

### Logging
- Flask default logging
- Simulation engine uses Python logging
- Structured error responses in API

### Testing
```bash
pytest                    # All tests
pytest tests/test_simulation.py -v  # Simulation tests
pytest tests/test_services.py -v    # Service tests
pytest --cov=app --cov-report=html  # Coverage report
```