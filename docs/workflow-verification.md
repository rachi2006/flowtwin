# Business Workflow Verification

## Automated coverage

`tests/test_import_workflow.py::test_owner_workflow_imports_runs_saves_compares_advises_and_exports`
exercises the owner journey through Flask routes with isolated in-memory MongoDB
collections and the real simulation engine. It verifies:

- Product CSV preview and confirmation, followed by business-specific dashboard
  and inventory data.
- Baseline and price-alternative runs over the same product set, with the
  alternative changing revenue.
- Saving and reopening both scenarios, comparing saved metrics, and exporting
  a CSV comparison for the business.
- Baseline advisor metrics matching the baseline run and saved-alternative
  advice using that scenario's stored result and assumptions.
- A scenario belonging to another business is not available to the advisor.

The test does not connect to live MongoDB or OpenAI. Advisor-provider payload
handling and fallback behavior are covered separately in `tests/test_advisor.py`.
At verification time, `pytest --collect-only -q` collected 249 tests and
`pytest -q` completed with 249 passed and none skipped.

## Browser checks completed

The local demo flow was exercised without modifying the existing signed-in
business account:

- Demo dashboard and inventory displayed the sample business data and labeled
  the session as demo mode.
- A valid product CSV produced a preview of two accepted rows and no rejected
  rows. Demo mode correctly treated the preview as non-persistent.
- Baseline and price-adjusted simulation runs used the same 25-product dataset;
  the changed price assumption changed the resulting revenue and gross profit.
- Demo scenarios were identified as read-only, and the advisor described
  baseline results without claiming an alternative had been run.
- No browser page errors were observed during these checks.

## Remaining manual checks

- Verify import confirmation, scenario persistence, and recovery from database
  failures against a dedicated non-production MongoDB business. Automated
  storage tests use in-memory collections rather than a live database.
- Inspect the downloaded comparison CSV in a browser and confirm its contents;
  the export route and CSV response are covered by automated tests, but the
  browser download itself was not read back.
- Repeat the complete non-demo owner journey in a dedicated test account,
  including supplier/sales imports and the saved-scenario advisor UI.
- Exercise the OpenAI UI path with a test provider key; ordinary automated
  checks mock provider responses and do not require live credentials.
