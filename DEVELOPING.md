# Developing

## Get the code
```powershell
git clone https://github.com/ShafiqahNabila/c1-price-change-explainer.git
cd c1-price-change-explainer
```
To suggest a change to someone else's copy: fork it on GitHub, clone your fork, work on a branch, open a pull request.

## Requirements
- Python **3.12** (3.11 to 3.13 work). Windows 10/11, macOS or Linux.
- An OpenAI API key, only for real AI answers (tests do not need one).
- The legacy system's folders (`exports`, `company_files`), or the included `sample_data/`.

## Run from source (Windows PowerShell)
1. Settings. Copy the template and fill in your key and folders. Never share or commit `.env`.
   ```powershell
   Copy-Item .env.example .env
   notepad .env
   ```
2. Install and start:
   ```powershell
   python -m venv .venv
   .venv\Scripts\Activate.ps1
   pip install -r requirements-dev.txt
   $env:PYTHONPATH = "src"
   python -m pce
   ```
   Open the address printed in the window, normally http://127.0.0.1:8765 (the next free port if that one is busy).
3. Data: in `.env` set `SAP_EXPORT_DIR` to the legacy `exports` folder and `COMPANY_FILES_DIR` to `company_files`,
   or set `USE_SAMPLE_DATA=true` to use `sample_data/`. Without these, the first-run pop-up asks for them.

Settings are read from environment variables / `.env` first, then from the user's settings file
(`%APPDATA%\PriceChangeExplainer\settings.json`), which the pop-up writes. Same names in both (see `.env.example`).

## Tests
```powershell
python -m pytest -q tests
```
64 tests, about 6 seconds. They use the stand-in model (`LLM_PROVIDER=fake`), so they need no key and cost nothing.
They cover the cleaning rules, all four price-list layouts, the costing rule (re-costing reproduces SAP), contributions
adding up, conflict and contradiction flags, malformed and formula files, the AI answer checks with a deliberately lying
model, prompt injection, fallback without AI, the settings order, local-only access and CSRF.

## Evaluation and cost (uses your key, costs a few US cents)
```powershell
python scripts/evaluate.py --models gpt-5-mini gpt-4.1-mini   # needs the FULL folders, not the sample
python scripts/cost_from_log.py                               # tokens, time and cost per question from logs/run_log.jsonl
python scripts/evaluate.py --fake                             # free dry run
```
Results go to `submission/eval_results.json` and `submission/evaluation_results.md`.

## Sample data
`sample_data/` is cut from the full folders by a script (never edited by hand):
```powershell
python sample_data/make_sample.py --exports C:\legacy\exports --company C:\legacy\company_files
```
It keeps products 200001, 200004 and 200006. Products 200009 to 200012 are kept out for the evaluation.

## Build the Windows installer
Automatic: push a tag and `.github/workflows/release.yml` builds on a Windows runner, runs the tests, freezes with
PyInstaller, checks the bundle for keys, builds the installer with Inno Setup and attaches
`PriceChangeExplainer-Setup-<version>.exe` to the GitHub Release.
```powershell
git tag v1.0.0
git push origin v1.0.0
```
By hand, on Windows (Inno Setup 6 installed):
```powershell
pip install -r requirements-dev.txt
pyinstaller --noconfirm installer/PriceChangeExplainer.spec
& "C:\Program Files (x86)\Inno Setup 6\ISCC.exe" /DAppVersion=1.0.0 installer\PriceChangeExplainer.iss
# result: installer\Output\PriceChangeExplainer-Setup-1.0.0.exe
```
Test it on a clean Windows PC or virtual machine without Python: install, open, wrong key rejected by Test key, right key
plus folders or sample data, ask a question, close and reopen (settings kept), uninstall (asks about data).

The installer contains Python, the libraries, the page templates, the prompts, `sample_data/` and the licence. It does
**not** contain `.env`, keys, logs, tests or the full company data.

## Working rules
- Work on a branch, merge through a pull request that says what changed and how you checked it. Commit small.
- Never commit `.env`, a key, installer files or the company's files. Before pushing, both must print nothing:
  ```powershell
  git ls-files | Select-String -Pattern '(^|/)\.env$'
  git grep -n -I -E "sk-[A-Za-z0-9_-]{20,}"
  ```
- If you change an endpoint, port or permission, update ARCHITECTURE.md in the same pull request.

## Where things live
| To change | Edit |
| --- | --- |
| The AI prompt (new version: copy to `explain_v2.md`, change the first line) | `prompts/explain_v1.md`, `load_prompt()` in `src/pce/llm.py` |
| Model, timeout, daily limit | `.env` / settings (`LLM_MODEL`, `LLM_TIMEOUT_SECONDS`, `DAILY_AI_CALL_LIMIT`) |
| Model prices for the cost figures | `PRICES` in `src/pce/llm.py` |
| Reading SAP downloads | `src/pce/sap_reader.py` |
| Reading price lists / old BOMs, column names | `PRICE_COLUMNS`, `OLD_BOM_COLUMNS` in `src/pce/excel_reader.py` |
| Number, date and supplier-name cleaning, vague remarks | `src/pce/clean.py` |
| The costing rule, comparison, flags, themes | `src/pce/analysis.py` |
| What is sent to the AI and how the answer is checked | `src/pce/explain.py` |
| File type and size limits | `src/pce/safe_files.py` |
| Pages | `src/pce/templates/`, routes in `src/pce/app.py` |
| Settings loader, where settings are saved | `src/pce/config.py` |
| Installer | `installer/PriceChangeExplainer.spec`, `installer/PriceChangeExplainer.iss`, `.github/workflows/release.yml` |
