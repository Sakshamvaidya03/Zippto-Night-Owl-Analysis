# Zippto Night Owl — decision analysis

**Decision:** Stop the blanket night delivery-fee waiver; retain a tightly monitored night pilot in stronger markets and evaluate consolidation in weak markets. Night orders lose INR 21.52 after store overhead, while free delivery raises frequency by 14.855% but reduces variable CM per assigned user.

## Deliverables
- `report/Zippto_Night_Owl_Report.pdf`: one-page CFO memo, cleaning audit, unit economics, answer table (all 12 queries), experiment readout, dashboard guide, bonus and AI judgement.
- `sql/01_prepare.sql`: reproducible raw-to-clean SQL, IST conversion, refund linking, full store-night ledger.
- `sql/02_answers.sql`: the exact queries used for Q01–Q12.
- `sql/03_audit.sql`: cleaning counts and QA.
- `run_analysis.py`: executes SQL, performs user-level statistical tests, validates the supplied cleaned files when available, creates CSV outputs.
- `results/answer_table.csv`: all questions, answers and executable query text (after setup).
- `results/`: metrics, audit, experiment CIs, bonus outputs.
- `dashboard/Zippto_Night_Owl_Hyper_Extract.twbx`: four Tableau dashboards with a packaged Hyper extract. The original order/customer IDs are not included in the dashboard.

## Reproduce on Windows
1. Extract this submission ZIP into a folder. Open that folder in PowerShell.
2. Install packages:
   ```powershell
   py -m venv .venv
   .\.venv\Scripts\python.exe -m pip install -r requirements.txt
   ```
3. Either extract the official data ZIP into `data/raw/` (with `orders.csv` directly inside it), then run:
   ```powershell
   .\.venv\Scripts\python.exe run_analysis.py
   ```
   Or download it automatically:
   ```powershell
   .\.venv\Scripts\python.exe run_analysis.py --download
   ```
4. Optional cross-check against the uploaded cleaned files:
   ```powershell
   .\.venv\Scripts\python.exe run_analysis.py --cleaned-dir "C:\path\to\cleaned\csvs"
   ```
5. Open the Tableau workbook in Tableau Public. Test all four tabs, the four operational filters (city, hour band, period/week, group), and the store/hour drill-down. Publish with **File > Save to Tableau Public**, copy the public URL and test it in an incognito window.

## Definitions
- Raw order records include refund transactions, duplicate copies and test orders. Deduplicate by ID after standardizing; preserve separate refund IDs. Night is [00:00,04:00) IST.
- 16-week delivery window: 2026-08-03 to 2026-11-22. Launch: 2026-09-28 00:00 IST.
- GMV is the gross delivered order value; net GMV subtracts linked refunds. Cost sheet net revenue = 22% × (GMV - discount) + delivery fee. Refunds are **not** additionally deducted in this specified revenue convention. Report keeps full precision until display; original dashboard rounded per order. Aggregate difference since launch is only INR 0.10.
- Store exposure is 16 enabled stores × 56 nights × INR 2,300 = INR 2,060,800. The grid includes zero-order nights even though none occurred.
- Experiment ITT denominator is every assigned user, including zero-order users. AOV/variable CM per order use customer-clustered ratio uncertainty. Fixed costs are shared infrastructure and allocated descriptively, not assumed incremental.
- 95% confidence intervals are two-sided. P-values and CIs are unadjusted except the separately reported Holm p-values. City/preperiod balance checks are diagnostic, not proof of randomization.

## Public submission checklist
Create a fresh **public** GitHub repository after the brief unlocks. Upload these project files (the original dataset is intentionally not bundled; `data/` is gitignored). Add links to the public PDF in the repo and your published Tableau Public dashboard. Do not submit a localhost URL. Verify both links in incognito and confirm the numbers against your own report. Public publishing requires your own GitHub/Tableau accounts; this package does not itself publish either link.

## AI transparency
AI assisted with SQL, cost logic, report and Tableau workbook construction. Checks were made against the original ZIP, supplied cleaned file IDs and derived columns, a full cost ledger, and independent statistical methods. The initial generated Tableau XML had erroneous shelf syntax and a live data source incompatible with Tableau Public; those issues were corrected, and the user confirmed the revised extract workbook opened. The supplied experiment script also used IID order-level uncertainty for AOV and variable margin per order; this analysis corrects it by using customer-level ratio linearization.
