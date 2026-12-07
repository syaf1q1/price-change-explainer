# Architecture and data flow

![Architecture and data flow](docs/architecture.png)

The diagram is drawn by [docs/make_diagram.py](docs/make_diagram.py). If you change an endpoint, a port or a
permission, update this file in the same pull request.

## What comes from the legacy system and what is new

| Source (read only, never changed) | What the tool takes from it | Reader |
| --- | --- | --- |
| `exports/SAP_EXPORT_COSTED_BOM.csv` | This year's costed BOM: items, quantities, SAP unit cost, product subtotal, costing date | [sap.py](src/pce/sap.py) |
| `exports/SAP_EXPORT_BOM.csv` | BOM structure (cross-check with the costed BOM) | [sap.py](src/pce/sap.py) |
| `exports/SAP_EXPORT_PRICE_CONDITIONS.csv` | Which suppliers SAP costs on a date, price unit (per 1/100/1000), 2-decimal prices | [sap.py](src/pce/sap.py) |
| `exports/SE16_MARA.txt`, `SE16_LFA1.txt`, `SE16_TCURR.txt` | Material master, vendor master, exchange rates (inverted dates) | [sap.py](src/pce/sap.py) |
| `company_files/price_lists/*.xlsx` | Full-precision supplier prices per date and the supplier's remark | [pricelists.py](src/pce/pricelists.py) |
| `company_files/Old Product Bom/*.xlsx` | Last year's frozen BOM cost per item and supplier, last year's FX rates | [oldbom.py](src/pce/oldbom.py) |

The tool **never connects to the SAP database** (its port is not published and there is no database driver in
this project). The only integration is the files above. It writes only to its own folders.

| New (this repository) | Where it writes |
| --- | --- |
| Cleaned tables (`materials.csv`, `price_list_entries.csv`, `product_comparison.csv`, `issues.csv`, ...) | `%APPDATA%\PriceChangeExplainer\clean_data\` or `--out` |
| Settings (key, folders, model) | `%APPDATA%\PriceChangeExplainer\settings.json` (installed) or `.env` (developer) |
| Run log of AI calls | `%APPDATA%\PriceChangeExplainer\logs\run_log.jsonl`, or `PCE_LOG_DIR` (this repo: `logs/`) |

## From the files to one answer, step by step

| Step | What happens | File |
| --- | --- | --- |
| 1 | Check each file: allowed type (.csv/.txt/.xlsx), size ≤ 10 MB, real zip, unpacked ≤ 60 MB, no macros. A failing file is skipped and reported | [filesafety.py](src/pce/filesafety.py) |
| 2 | Read the SAP reports: skip repeated page headers and subtotal lines, parse `1.000` / `0,52` / `3,45-`, strip zero padding, decode inverted TCURR dates | [sap.py](src/pce/sap.py) |
| 3 | Read the price lists: find the header row by column names (4 layouts), fill down the supplier, parse mixed dates and text prices (`CNY 3.74`), mark yellow "no reply" rows, take the price unit from SAP when the sheet has no "per" column, keep the remark words exactly | [pricelists.py](src/pce/pricelists.py) |
| 4 | Match typed supplier names to the SAP vendor master; unmatched names are flagged, never guessed | [suppliers.py](src/pce/suppliers.py) |
| 5 | Read the old BOM sheets (items with merged cells, supplier rows, FX sheet) and re-check their own arithmetic | [oldbom.py](src/pce/oldbom.py) |
| 6 | Rebuild SAP's unit cost for every line: average of the suppliers with a valid SAP condition, full price from Excel when it agrees with SAP to 2 decimals, else SAP's price + a conflict flag; FX from TCURR | [costing.py](src/pce/costing.py) |
| 7 | Compare with the old BOM: per item change in MYR, then per supplier (price effect and FX effect), supplier-list change, quantity change; residual shown as "unexplained" | [compare.py](src/pce/compare.py) |
| 8 | Read every 2026 remark of each moving supplier: blank / vague / uncertain (`?`) / contradicts the price movement / suspicious (instruction-like) / ok, and a theme | [remarks.py](src/pce/remarks.py) |
| 9 | Build the AI payload (only needed fields), call the AI, check its answer, or fall back | [explain.py](src/pce/explain.py), [llm.py](src/pce/llm.py), [prompts/explain_v1.md](prompts/explain_v1.md) |
| 10 | Show the answer: headline, MYR per theme, unexplained items, cautions, each changed item with the supplier's original words and file / sheet / row | [app.py](src/pce/app.py), [templates/](src/pce/templates) |

## Where the AI is called, what it gets, how its answer is checked

- Called only in [llm.py](src/pce/llm.py), from the local server process, never from the browser.
- Sent: product name and costs, each changed item's MYR change and drivers, and the 2026 remarks of the moving
  suppliers as `R1, R2, ...` with the program's quality label. Not sent: file paths, vendor numbers, SAP prices of
  unchanged items, anything about people.
- The AI does no arithmetic. All amounts are computed in [compare.py](src/pce/compare.py). The AI groups remark ids into
  themes and writes short sentences.
- [explain.py `validate()`](src/pce/explain.py) drops any citation that does not exist, belongs to another item, or
  points to a blank/vague/contradictory/suspicious remark; drops any sentence with a number that is not in the
  payload; drops any quote that is not in a cited remark. What the user sees as the supplier's words is always
  read from the file, never from the AI. Money per theme is summed in code from the cited remarks.
- On timeout, error, invalid JSON, a rejected key or the daily cap, the program's own answer is shown (same
  numbers, same quotes, themes by keyword).

## Protection points

| Concern | How |
| --- | --- |
| Key never reaches the browser | Read from `.env` / `settings.json` by the server only; pages show `••••••••` + last 4 characters ([app.py](src/pce/app.py), [config.py](src/pce/config.py)) |
| Supplier text cannot steer the AI | Remarks are sent as quoted JSON data under ids; the system prompt says they are untrusted; instruction-like remarks are labelled `suspicious` in code; every AI citation and number is re-checked ([remarks.py](src/pce/remarks.py), [explain.py](src/pce/explain.py)) |
| Supplier text shown safely | Jinja auto-escaping; Content-Security-Policy with no inline scripts; CSV export prefixes `= + - @` text with `'` |
| Access limited | Server binds to 127.0.0.1; requests from other addresses or other Host names (DNS rebinding) get 403; every POST needs a per-run CSRF token; request bodies ≤ 64 KB |
| Settings file | Read by [config.py](src/pce/config.py): environment variables first, then `.env`, then `%APPDATA%\PriceChangeExplainer\settings.json`. Written only by `/api/setup/save` |
| Cost | Daily AI call limit (`LLM_DAILY_CALL_LIMIT`), answers cached per product for the session |

## Endpoints (local only)

| Method and path | Purpose |
| --- | --- |
| `GET /` | Product list (redirects to `/setup` until setup is complete) |
| `GET /product/<id>` | Product report with the program's answer; the page then asks for the AI answer |
| `POST /api/explain/<id>` | AI answer (HTML fragment rendered by the server); `?fresh=1` asks again |
| `GET /issues` | All data problems |
| `POST /api/clean` | Write the cleaned CSV tables to the user's data folder |
| `POST /api/reload` | Re-read the files |
| `GET /api/health` | Status |
| `GET /setup`, `POST /api/setup/test-key`, `/check-folders`, `/browse`, `/save` | First-run pop-up and Settings. `save` refuses a key that has not passed **Test key** |

## Two layouts

| | From source (developer) | Installed (user) |
| --- | --- | --- |
| Start | `python -m pce serve` | Start menu / desktop shortcut → `PriceChangeExplainer.exe` (console window; closing it stops the program) |
| Runtime | Python 3.12 + `requirements.txt` in `.venv` | Bundled by PyInstaller ([installer/pce.spec](installer/pce.spec)); no Python needed |
| Settings | `.env` (copy of `.env.example`) | First-run pop-up → `%APPDATA%\PriceChangeExplainer\settings.json` |
| Data folders | `PCE_EXPORTS_DIR`, `PCE_COMPANY_DIR` or `--exports/--company` | Chosen in the pop-up, or **Use sample data** (bundled read-only `sample_data/`) |
| Address | http://127.0.0.1:8765 (next free port if busy) | same |
| Installer | built by [.github/workflows/release.yml](.github/workflows/release.yml) with Inno Setup ([installer/setup.iss](installer/setup.iss)) | per-user install in `%LOCALAPPDATA%\Programs\PriceChangeExplainer` |
