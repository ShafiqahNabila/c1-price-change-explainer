# Architecture and data flow

![Architecture](docs/architecture.png)

(Source: `docs/architecture.svg`, drawn by `docs/diagram/draw.py`; run `python docs/diagram/draw.py` to redraw the SVG.)

## What comes from the legacy system (read only) and what is new

| Source (legacy, read only) | Read by | Used for |
| --- | --- | --- |
| `exports/SAP_EXPORT_COSTED_BOM.csv` | `sap_reader.read_costed_bom` | this year's unit cost, quantity and value per item; costing date; SAP's product total |
| `exports/SAP_EXPORT_BOM.csv` | `sap_reader.read_bom` | cross-check of quantities |
| `exports/SAP_EXPORT_PRICE_CONDITIONS.csv` | `sap_reader.read_conditions` | SAP's price per supplier and date, to check the Excel prices and find conflicts |
| `exports/SE16_LFA1.txt` | `sap_reader.read_vendors` | official supplier names; matching the names typed in Excel |
| `exports/SE16_MARA.txt` | `sap_reader.read_materials` | item descriptions, unknown-item check |
| `exports/SE16_TCURR.txt` | `sap_reader.read_fx` | MYR exchange rates (SAP reversed dates `99999999 - YYYYMMDD`) |
| `company_files/price_lists/PriceList_*.xlsx` | `excel_reader.read_price_list` | every supplier's price history and remark, with sheet and row |
| `company_files/Old Product Bom/OldBOM_FY2025_*.xlsx` | `excel_reader.read_old_bom` | last year's unit costs, supplier prices and exchange rates |

**New:** everything in `src/pce/`, the prompts, the run log, the page. The system never connects to the SQL Server database
and never writes to the two folders. When prices change, the user presses *Re-create SAP downloads* in SAP's EXPORT screen and
*Reload the files* in this tool.

## The path from the files to one answer

| Step | What happens | File |
| --- | --- | --- |
| 1 | File checks: type, size, zip size, symbolic links; Excel opened for cached values only | `safe_files.py` |
| 2 | SAP lists and SE16 tables parsed: header found under the dashed line, `*` subtotal lines kept as totals, comma decimals, trailing minus, `1.000` = 1000, leading zeros removed | `sap_reader.py` |
| 3 | Price lists: header row found by column names (4 layouts), year divider rows skipped, supplier carried down, dates and text prices parsed, yellow rows = no reply yet | `excel_reader.py`, `clean.py` |
| 4 | Old BOM sheets: header found, item rows and supplier rows below them, totals, labour/overhead %, FX sheet | `excel_reader.py` |
| 5 | Supplier names matched to SAP's vendor list (exact, prefix, fuzzy); remarks classed blank / vague / no change / pending / specific / suspect | `dataset.py`, `clean.py` |
| 6 | **Re-costing** each item on SAP's costing date = average of (price ÷ per × rate) over suppliers valid that day, compared with SAP; Excel vs SAP price conflicts flagged and SAP's price used | `analysis.supplier_prices_on` |
| 7 | Old vs new per item: unit change, effect on product, share, split per supplier into price effect, exchange-rate effect and supplier-mix effect (they add up to the change) | `analysis.compare_product` |
| 8 | This year's price-list rows per item = evidence with id `material:row`, change %, remark, flags; next year's quotes = outlook | `analysis._evidence` |
| 9 | Minimal JSON payload (changed items, changes, remarks as `supplier_text`) + versioned prompt `prompts/explain_v1.md` | `explain.build_payload`, `llm.load_prompt` |
| 10 | OpenAI call with timeout, retries, daily limit; logged to `logs/run_log.jsonl` (input, output, tokens, time, cost) | `llm.Client.chat_json` |
| 11 | Answer checked: ids exist and belong to the item and are real reasons, themes from the fixed list, numbers present in the input, words grounded in cited remarks; failing lines replaced by rule text | `explain.validate` |
| 12 | Page: totals, AI answer with quotes and `file / sheet / row`, item table, supplier table, evidence table, flags; CSV download | `app.py`, `templates/` |

## Two layouts

| | Running from source (developer) | Installed system (user) |
| --- | --- | --- |
| Program | `python -m pce` with Python 3.12 and `requirements.txt` | `PriceChangeExplainer.exe` (PyInstaller bundle: Python + libraries) installed by Inno Setup into `Program Files` or the user's programs folder |
| Settings | `.env` / environment variables, then settings file | `%APPDATA%\PriceChangeExplainer\settings.json`, written by the first-run pop-up |
| Templates, prompts, sample data | repository folders | inside the install folder, read only |
| Data | folders named in `.env`, or `sample_data/` | folders chosen in the pop-up, or the built-in sample |
| Run log | `logs/run_log.jsonl` | `%APPDATA%\PriceChangeExplainer\logs\run_log.jsonl` |
| Address | `http://127.0.0.1:8765` (next free port if busy) | same; the launcher opens the browser; closing the window stops it |

## Endpoints (all refuse requests not from 127.0.0.1)

| Endpoint | Purpose | Protection |
| --- | --- | --- |
| `GET /setup` | first-run pop-up / settings | key shown masked only |
| `POST /setup/test-key` | one tiny request to OpenAI (`GET /models`, no tokens) | CSRF token |
| `POST /setup/check-folders` | says in plain words what was found in the two folders | CSRF token |
| `POST /setup/pick-folder` | opens the Windows folder dialog on the user's own computer | CSRF token |
| `POST /setup/save` | writes only the settings file; only after a passed key test | CSRF token |
| `GET /` | product list | redirects to setup until configured |
| `GET /product/<id>` | comparison page | numeric id only |
| `POST /api/explain/<id>` | AI or rule-based answer | CSRF token, cached per product |
| `GET /product/<id>.csv` | CSV download | formula-injection safe |
| `GET /issues` | data checks | |
| `POST /reload` | re-read the files | CSRF token |

## Protection points
- **Key:** in `.env` (developer) or the user's settings file only. Read by `config.py`, used by `llm.py` in the
  `Authorization` header to OpenAI, never logged, never returned to the browser (masked to the last four characters).
- **Supplier text:** never followed as instructions. It is sent as the JSON field `supplier_text` that the prompt declares
  untrusted, it is cut to 200 characters, and text that looks like an instruction is classed `suspect` in code (shown, never
  used as a reason). Every AI statement is checked against the data before display (step 11).
- **Access:** the server binds to 127.0.0.1 and rejects any other client address; state-changing requests need a session
  CSRF token; security headers (CSP, `X-Frame-Options: DENY`, `nosniff`, no-referrer, no-store).
- **Files:** read only, type and size limits, no formula evaluation, malformed files reported not crashed on.
- **Settings file:** read by `config.get_settings()` (environment first, then the file); written only by `/setup/save`.
