# Frontend control audit checklist

Status describes the current implementation. “Verified” means the control was traced to its route or handler and covered by tests or browser inspection; “intentionally disabled” describes a deliberate prerequisite or read-only state. No known broken controls remain in the audited paths.

| Page / area | Visible control | Status | Verification / behavior |
|---|---|---|---|
| Shared shell | Skip-to-content link | Verified | Targets `#mainContent`. |
| Shared shell | Brand link and Dashboard, Inventory, Data Import, Simulation Lab, Scenarios, AI Advisor, and Reports navigation links | Verified | Each resolves to its registered Flask route; active page uses `aria-current`. |
| Shared shell | Mobile navigation toggle and overlay | Verified | Opens/closes the sidebar, updates `aria-expanded`, closes on Escape and desktop resize. |
| Shared shell | Sign In, Get Started, Sign Out, and flash-message dismiss controls | Verified | Route-backed links/forms; dismiss buttons remove their own flash. The data-source badge distinguishes Sample Data from Your Business Data based on the active session. |
| Landing page | How-it-works / benefits anchors; account and sign-in links | Verified | Anchors target existing sections and account links use auth routes. |
| Landing page | Explore sample store forms | Verified | POST to the demo-login route with CSRF token. |
| Landing page | Example outcome card and illustrated sales chart | Intentionally disabled | Explicitly labeled “Example only”; these are explanatory content, not live data or controls. |
| Login / registration | Login, remember-me, registration fields, submit buttons, and cross-links | Verified | Native validation plus server-side validation and flash feedback. Demo login is shown only when demo mode is enabled. |
| Dashboard | Try a business decision, inventory, import, review-products, and first-simulation links | Verified | Route-backed navigation. Reorder KPI now filters by the same reorder-point predicate used for its count. |
| Dashboard | KPI values and four charts | Verified | Values and chart series are calculated from the active business/demo dataset; charts use server-provided data and show guidance when products or sales history are missing. |
| Dashboard | Pending-order table sorting | Verified | Click, Enter, and Space sort; numeric columns parse formatted currency/count values. |
| Dashboard | Recent Saved Scenarios | Verified | Reads completed scenarios scoped to the signed-in business. Demo and empty accounts show an honest empty state rather than placeholder results. |
| Inventory | Search, category, supplier, risk, and below-reorder filters; Filter and Clear | Verified | GET filters are applied by the inventory route. Below-reorder matches the dashboard KPI. |
| Inventory | Product links and first/previous/next/last pagination | Verified | Preserve active filters; malformed page values fall back safely; unavailable page links are disabled. |
| Inventory | Inventory CSV export | Verified | Downloads the current business inventory, not an empty product-import template. |
| Inventory | Sortable product table | Verified | Headers support pointer and keyboard sorting; formatted numeric values sort numerically. |
| Product detail | Breadcrumb, Back to Inventory, Overview / Sales History / Purchase Orders tabs | Verified | Route-backed navigation and working tabs with linked tab/panel labels. Historical sales use recorded unit prices. |
| Product detail | Sales chart and sortable sales / purchase-order tables | Verified | Chart and tables are populated from this product’s actual records; chart money values use INR formatting. |
| Data Import | Data type, Browse files, drag/drop, Remove file, Preview & Validate | Verified | Uses the existing import preview API; errors and row-level results are announced. |
| Data Import | Confirm Import | Intentionally disabled | Disabled until a valid preview has accepted rows and no rejected rows; demo mode is preview-only. Re-enabled after a recoverable request error and remains disabled after success. |
| Data Import | Import templates and Save sample data | Verified | Template links download templates; sample-data POST is scoped to the isolated demo business and reports success/failure via flashes. |
| Simulation Lab | Six scenario presets, horizon and demand-baseline selects, assumption sliders, elasticity, and demand-spike fields | Verified | Controls update assumptions; server validates all values. Presets only fill fields and do not run automatically. Slider values use associated output elements, with explanations beside assumption controls. |
| Simulation Lab | Run this scenario and Reset to Defaults | Verified | Run uses the simulation route with loading/error states and real returned results; reset restores form defaults. Duplicate requests are blocked. |
| Simulation Lab | Over time / By Product / Cash Flow tabs | Verified | All tabs switch panels and resize the visible chart; activation confirmed in browser. |
| Simulation Lab | KPI results, three charts, forecast details, and product-results table | Verified | Rendered from the API response; forecast evaluation appears only when the moving-average method was requested. |
| Scenarios | Create/save and edit/rerun forms; rerun and delete actions; Ask Advisor links | Verified | Persisted scenario routes are business-scoped; destructive delete requires confirmation; POST forms disable duplicate submission. |
| Scenarios | Baseline and alternative selection | Verified | Baseline is checked and locked; incompatible alternatives are disabled. |
| Scenarios | Compare Selected and Show all scenarios | Verified | Compare calls the server and filters only after a successful response; loading/errors are announced. Show all restores hidden columns/cards. |
| Scenarios | Comparison and trade-off tables | Verified | Use stored simulation results and calculated baseline comparisons; incompatible or missing runs are explained. No saved runs shows an empty state and next actions. |
| AI Advisor | Quick questions, question field, and Send | Verified | Requests the advisor endpoint; duplicate requests are guarded, controls show pending state, and unreadable/server errors are visible. |
| AI Advisor | Simulation context | Verified | Displays calculated business-scoped baseline metrics and assumptions; no alternative run is implied. |
| Reports | Standard Scenario Comparison CSV and Current Inventory CSV | Verified | Both generate downloads from the active business/demo data; comparison runs share one start date and configured methodology version. Comparison export reports when products are unavailable. |
| Reports | Printable Report link and Print / Save as PDF | Verified | Printable page is generated from current data, skips simulation when there are no products, and shows an empty-data state; invokes the browser print dialog. |
| Shared data presentation | Dates, currency, and chart labels | Verified | Visible dates use `DD Mon YYYY`; monetary values use INR formatting; chart titles, units, tooltips, and theme colors are explicit. |
| 404 page | Go to Dashboard | Verified | Links to the Dashboard route. |

## Manual browser verification still recommended

- Check the signed-in **MongoDB-backed business** flows (scenario history, compare, save/edit/delete, and both CSV downloads) against a non-demo account. Automated tests use isolated in-memory repositories rather than a live business database.
- Exercise the browser print dialog and save-to-PDF workflow; automated tests can verify the report response but cannot validate the operating-system print UI.
- Repeat the keyboard and responsive checks with the project’s supported browsers and assistive technologies. The Issue 19 visual smoke check was limited to a 1372px browser viewport; tablet/mobile rendering of the refinements and full assistive-technology behavior still need manual verification.
