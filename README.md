# Capstone 1 - Price Change Explainer (Scenario 1)

## About this project
This is **Scenario 1** of my Capstone 1 project for **Randicor Epic Sdn Bhd**: a Windows desktop tool for the **procurement** team that answers one question, **"why did this product's cost change since last year?"**, in under a minute instead of over an hour by hand. It works with the company's existing way of working (suppliers email prices, the item manager keeps one Excel price list per item) and leaves the legacy SAP system untouched.

- **Reads, never writes:** it reads the six SAP export files and the 61 company Excel workbooks (four different price-list layouts) and cleans them in code. There is no database access and no source file is edited.
- **Re-costs with SAP's own rule** (average of valid supplier prices ÷ per × exchange rate on the costing date). This reproduces SAP's costed BOM for **all 12 products**, shown as a "Checked" label.
- **Splits each change item by item** against last year's frozen BOM, into the effect of supplier prices and the effect of exchange rates. Items are sorted by effect and share of the change.
- **Explain with AI** (OpenAI, `gpt-6-luna`) turns the suppliers' own remarks into reasons grouped by theme. Every reason, number and source (file, sheet and row) is checked before it is shown, and a rule-based answer is used if the AI fails or is switched off.
- **Gaps are shown honestly:** blank remarks show as "no specific reason", vague remarks are listed as cautions, and Excel prices that disagree with SAP are flagged (for example item 100018). A Data checks page lists every row that needs attention.
- **Packaged for users:** a Windows installer with a first-run setup for the OpenAI key, a daily AI limit and a run log of every AI call.

**Results:** the AI evaluation found 13/13 expected reasons and 8/8 cautions with gpt-6-luna, with no made-up reasons, at about USD 0.0019 and 13.4 s per question ([submission/evaluation.md](submission/evaluation.md)).

- Author: Shafiqah Nabila
- Licence: MIT ([LICENSE](LICENSE))

## Which scenario fits you?
This is **Scenario 1**: the company does not change how it works. Suppliers keep emailing prices and the item
manager keeps the Excel price lists, and this tool finds the reasons behind a price change.
If your company is **ready to adopt a new supplier price submission system**, go to
[Price change explainer extended](https://github.com/ShafiqahNabila/c1-price-change-explainer-extended) (Scenario 2).

## Problem

When a product's price goes up, distributors and customers ask why. The people affected are **procurement**, who must
answer, and the **item manager**, who keeps one Excel master price list per item. Today procurement answers one question by hand:

1. download the new costed BOM from SAP;
2. open last year's frozen BOM in `Old Product Bom` and line the 15 to 20 items up against it;
3. work out which items changed price, up or down, and by how much;
4. open each changed item's price list (four different layouts) and read this year's (2026) supplier remarks.

That takes over an hour per product, and it is easy to miss that part of an increase is only the exchange rate, that a
remark contradicts its price, or that the Excel and SAP prices disagree. **"Fast"** means one click per product, an answer
in under a minute, with each reason quoted and traceable, and the gaps (blank or vague remarks) shown honestly.

## The rules, and how they are kept

| Rule | How |
| --- | --- |
| No direct database access | The tool never connects to SQL Server. It only **reads** the files in the SAP `exports` folder and the `company_files` folder. |
| Legacy system unchanged | Nothing is written to either folder. Results live in the tool's page, a CSV download and the run log. |
| Source files not edited by hand | Every file is cleaned by code (`src/pce/sap_reader.py`, `src/pce/excel_reader.py`), with formulas never evaluated. |

## What it does

**Built and working**
- Reads all six SAP downloads (semicolon lists with report headers, comma decimals, trailing minus signs, `1.000` as
  one thousand, 18-digit codes, SAP's reversed exchange-rate dates) and all 61 company workbooks (four different price list
  layouts, three date formats, prices typed as text such as `CNY 3.74`, `pc` for per 1, supplier names written several
  ways, names only on the first row of a block, yellow "no reply yet" rows, merged cells in the old BOM sheets).
- **Works out SAP's costing rule and checks it.** Item cost = simple average over all suppliers with a price valid on the
  costing date of price ÷ per × TCURR rate. Re-costing from the price lists reproduces SAP's costed BOM for every item of
  all 12 products; where it cannot, the Excel and SAP prices disagree and that is flagged (2 planted conflicts found).
- Compares the new costed BOM with last year's BOM per item: change per unit, effect on the product, share of the change,
  and a split of each item's change into **supplier price movement** and **exchange-rate movement**, per supplier.
- Links every changed item to its suppliers and to each 2026 price-list row (price before and after, change %, the remark as written) with
  `file / sheet / row`.
- Judges each remark in code: blank, vague (`price up`, `General cost increase`, `see email`), "no change", pending, or a
  specific reason. Flags remarks that contradict the price, mention another currency, carry a question mark, or look
  like an instruction to the AI.
- **AI answer** (OpenAI, model set in configuration): a headline, reasons by theme, and one line per item, every reason
  cited by its evidence id. The answer is **checked in code** before it is shown (see *AI judgement* below). If the AI is
  slow, off or wrong, a rule-based answer from the same data is shown, and the comparison is always there.
- Next year: the 2027 quotes received so far re-cost the product at today's rates; missing replies are flagged.
- Data checks page, CSV export per product, first-run pop-up, Windows installer scripts.

**Designed only / not done**
- Not tested on a clean Windows machine by me (the build runs in GitHub Actions; see *Install*).
- Supplier emails are not read; only what the item manager wrote in Excel can be found.

## Install and use (user copy)

1. **Download** `PriceChangeExplainer-Setup-<version>.exe` from the [Releases page](https://github.com/ShafiqahNabila/c1-price-change-explainer/releases).
2. **Run it.** Windows may say "Windows protected your PC" because the installer is not code-signed: click **More info**, then **Run anyway**. Then Next, Finish.
3. **Open** *Price Change Explainer* from the Start menu or the desktop. A small window opens (closing it stops the
   program) and your browser opens the page.
4. **First time only:** paste your OpenAI key and press **Test key**; choose the folder with the SAP export files and the
   folder with the company Excel files (or press **Use sample data**); press **Save and start**.

   ![First-run pop-up](docs/img/setup.png)
5. **Use it:** choose a product. The comparison appears at once; press **Explain with AI** for the written answer.

**Your key, your cost.** The key is yours and OpenAI charges your account: about **USD 0.002 per question** with
`gpt-6-luna` (see [submission/cost_estimate.md](submission/cost_estimate.md)). Settings are saved in
`%APPDATA%\PriceChangeExplainer\settings.json` on your computer only; the page never shows the key again in full.
**Uninstall** from Windows Settings > Apps; it asks whether to remove your data too (default: no).

**Sample data:** products 200001 Rice Cooker 1.8L, 200004 Air Fryer 4L and 200006 Standing Fan 16in. Ask first:
*"Why did 200001 Rice Cooker 1.8L go up?"* (it includes an Excel/SAP price conflict and a fully unexplained item).

**Troubleshooting**
| Problem | What to do |
| --- | --- |
| The page does not open | Look at the small window for the address (for example `http://127.0.0.1:8765`) and open it in your browser. |
| Key rejected | Copy the whole key again; check the OpenAI account has credit. Settings > Test key. |
| Port in use | Nothing to do: the program picks the next free port and shows it in the window. |
| Folder not accepted | Choose the folder that directly contains `SAP_EXPORT_BOM.csv`, and the folder that contains `price_lists` and `Old Product Bom`. |
| Numbers look old | Press **Re-create SAP downloads** in SAP's EXPORT screen, then **Reload the files**. |

## Demo video
Why the Rice Cooker 1.8L cost rose 6.17%, the AI answer with its sources, the blank-remark and price-conflict hard cases, and the data checks. (2:46, silent with captions)

<video src="https://raw.githubusercontent.com/ShafiqahNabila/c1-price-change-explainer/main/docs/demo/demo.mp4" controls width="100%"></video>

If the player does not appear, [open the video here](docs/demo/demo.mp4).

## Architecture

![Architecture](docs/architecture.png)

Legacy (yellow) is only read; everything blue is new. Details, both layouts (from source and installed) and the protection
points: [ARCHITECTURE.md](ARCHITECTURE.md).

## Run from source (developers)
Full steps in [DEVELOPING.md](DEVELOPING.md). In short (Windows PowerShell, Python 3.12):

```powershell
python -m venv .venv; .venv\Scripts\Activate.ps1
pip install -r requirements-dev.txt
Copy-Item .env.example .env      # then put your key and the two folders in .env
python -m pytest -q tests         # 64 tests, no key needed, no cost
$env:PYTHONPATH="src"; python -m pce
```
Open the address it prints (normally http://127.0.0.1:8765). Data: point `SAP_EXPORT_DIR` at the legacy system's `exports`
folder and `COMPANY_FILES_DIR` at its `company_files` folder, or set `USE_SAMPLE_DATA=true`.

## Example

**Question:** why did 200001 Rice Cooker 1.8L cost more than last year?

![Product page](docs/img/product.png)

- Material cost MYR 58.0214 → 61.6005 (+3.5791, +6.17%): MYR 3.0729 from supplier prices, MYR 0.5062 from exchange rates.
- Largest driver: 100018 Air Fryer Basket, +1.2567 (35% of the change). Reasons quoted: "labour cost" (Bintang, Sinar),
  "tariff - US trade tension" (Dongguan), "DUTY UP, SHARED 50/50" (Texas Polymer), "stainless steel nickel price higher",
  "Aluminium price increase", each with its row, e.g. `PriceList_100018_AIR_FRYER_BASKET.xlsx / prices / row 22`.
  Flag: the price list says Dongguan USD 2.64 from 1 Sep 2026, SAP says USD 2.46; SAP's price is used.
- 100012 Copper Heating Coil fell 0.6018 and **no reason is recorded**: all three suppliers' 2026 remarks are blank.

The answer, as tables (themes, then one row per item with its status, explanation and sources):

![Reasons by theme](docs/img/answer_themes.png)

![Item by item](docs/img/answer_items.png)

![Item detail](docs/img/items.png)

## Time saved

Assumptions: one product of 18 items, 12 of which changed price, 3 to 4 suppliers per item; the person knows SAP and
Excel well. "Before" minutes are my estimate of the manual steps in the README of the legacy system. "After" was measured
on the prototype: loading all 67 files 3.0 s, comparison 0.01 s, page 0.01 s; the AI answer time is from the evaluation
run (see [submission/evaluation_results.md](submission/evaluation_results.md)).

| Step | Before implementation (minutes) | After implementation (minutes) |
| --- | --- | --- |
| Download the new costed BOM from SAP | 5 | 2 (EXPORT screen, only when prices changed) |
| Open last year's BOM, line up the items | 15 | 0 (automatic) |
| Find changed items, work out each one's contribution and the exchange-rate part | 15 | 0.1 (automatic, measured < 5 s) |
| Open each changed item's price list, find this year's rows, read the remarks (12 items × 2.5 min) | 30 | 0.5 (AI answer, measured; remarks listed with sources) |
| Check doubtful remarks and conflicting prices | 10 | 3 (only the flagged rows) |
| Write the answer to the distributor | 10 | 3 (edit the generated answer) |
| **Total** | **85** | **8.6** |

Time saved: **about 76 minutes per question (90%)**.

## Cost estimate
`gpt-6-luna`, about 6,000 input and 2,500 output tokens (output includes reasoning tokens) per question: about **USD 0.002 per question**,
about USD 0.19 a month at 100 questions. Price source and the check against the run log: [submission/cost_estimate.md](submission/cost_estimate.md).

## Evaluation
8 test questions on products kept unseen while building (200009 to 200012), including blank and vague remarks, several
suppliers, a remark that contradicts its price, an exchange-rate-driven change, a single fixed supplier and a planted
prompt injection. Two models compared. Method: [submission/evaluation.md](submission/evaluation.md); results:
[submission/evaluation_results.md](submission/evaluation_results.md).

## AI judgement: how invented reasons are prevented
- All arithmetic is done in code; the model only summarises. It receives only changed items, their price changes and the remarks (no file paths, vendor numbers or addresses).
- Each reason must cite an evidence id. In code: an id that does not exist, belongs to another item, or points at a blank or vague
  remark is removed; a theme without a real remark is dropped; a number not in the input, or a word in the explanation
  that appears in none of the cited remarks (for example "subsidy"), makes the tool replace that line with the rule-based
  text. The answer shows whether all checks passed.
- Blank or vague remarks are reported as "no specific reason recorded". Changes no remark accounts for are called unexplained.
- Exchange-rate effects are calculated and named separately, so they are never mistaken for a supplier reason.

## Security
- **Files:** only `.csv`/`.txt`/`.xlsx` are read; 10 MB limit per file; zip-bomb check; symbolic links refused; malformed files
  are reported and skipped, not crashed on; formulas are never evaluated (cached values only, and flagged). CSV output is
  protected against formula injection.
- **Prompt injection:** supplier text is sent only as a JSON data field the prompt calls untrusted; text that looks like an
  instruction is flagged in code and never used as a reason; the answer checks above stop injected claims from reaching the user (tested).
- **Secrets:** no key in the code, repository or installer; `.env` is ignored; the key lives in `.env` (developers) or the
  user's own settings file, is only sent to OpenAI, never logged and never sent back to the browser (masked). The page
  listens on 127.0.0.1 only, refuses other addresses, and uses CSRF tokens, CSP and anti-framing headers.

## Failure handling and load
If the AI is slow (40 s timeout, 3 tries), unavailable, out of credit or over the daily limit (`DAILY_AI_CALL_LIMIT`), the user
still gets the full comparison, the raw remarks with sources and a rule-based summary. One installed copy serves one
user on their own computer; a page answers in about 10 ms after a 3-second load, so one copy per buyer is enough. A shared
server copy would need sign-in, which is Scenario 2's job.

## Assumptions, risks and limits
- **Assumptions:** "this year" is the costing year of the SAP costed BOM (2026); last year is the frozen FY2025 sheet;
  dates written as `01/10/2025` are day-first; a price list without a "per" column uses SAP's "per" for that supplier.
- **When not to trust the answer:**
  - any item marked *partly* or *no specific reason*;
  - rows flagged *price differs from SAP*, *contradicts price*, *mentions another currency* or *question mark*;
  - anything the item manager typed wrongly but consistently in Excel and SAP;
  - reasons that were only given by email and never typed into Excel.
- **Risks:** supplier names that cannot be matched to SAP's vendor list are flagged and left out of the cost. A new price-list
  layout with unknown column names would be reported as "no price table found". OpenAI may change model names or prices.

## Improvement plan

**My prototype.** Weakest points: (1) the vague-remark list and theme keywords are hand-written, so a new phrasing may be
misjudged; next I would let the item manager confirm or correct a remark's class on the page and keep that as a rule;
(2) the grounding check is word-based and can reject a correct paraphrase (it then falls back to the rule text, which is
safe but less fluent); (3) one product at a time: a "compare all products" report for the yearly price round would help
sales; (4) the installer is built by CI but not yet tried on a clean PC.

**The company's way of working.** The tool can only find reasons someone wrote down; today 62 of the 192 price-list rows for 2026
(about a third) have a blank or vague remark. Cheap changes that would fix most of it:
- a fixed **reason list** in a drop-down column in every price list (raw material, labour, freight, exchange rate, duty, energy, discount, other + free text);
- one **standard price-list template** instead of four layouts;
- the item manager rejects a price change email that has no reason, and records the email date;
- a monthly check that the Excel price equals SAP's price (this tool's *Data checks* page already lists the gaps).

**Plan.**
1. Weeks 1 to 2: roll out the template and reason list. Effort is about 3 days for the item manager, with no software cost. The item manager has to change how they work. The risk is old habits.
2. Weeks 2 to 4: install this tool for procurement, about 1 day. Train for 30 minutes.
3. Month 2: review the remarks still classed as vague with the item manager and update the rules, about 1 day.
4. From next year's price round: move to Scenario 2 if suppliers accept a portal. That means the suppliers have to change, and the risk is low adoption.

Running cost is under USD 1 a month in AI usage.

## AI assistance
Built with the help of an AI coding assistant (Claude) for code, tests and documentation drafts. I reviewed the code
and can explain each part: the cleaning rules, the costing rule check, the comparison maths, and the answer checks.

## License
MIT. See [LICENSE](LICENSE).
