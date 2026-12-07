from lib import SVG
s = SVG(1600, 860)
s.text(30, 42, 'Scenario 1 · Price change explainer', 24, 700, '#0F2A47')
s.text(30, 66, 'Architecture and data flow: reads the legacy files, re-costs like SAP, explains each change from the suppliers’ own remarks', 13.5, 400, '#4A5A6A')

# legacy
s.band(30, 95, 340, 650, 'legacy', 'LEGACY SYSTEM', 'unchanged · only its files are read')
s.box(50, 160, 175, 92, 'legacy', 'SAP (display only)', ['MM03 · CS03 · ME13', 'SE16 · EXPORT screen'])
s.cyl(245, 160, 105, 100, 'danger', 'SQL Server', ['NO ACCESS', '(rule)'])
s.add('<path d="M225,206 L245,206" stroke="#C0392B" stroke-width="1.5" stroke-dasharray="4 3"/>')
s.box(50, 330, 300, 170, 'legacy', 'exports/  (SAP downloads)', ['`SAP_EXPORT_COSTED_BOM.csv`', '`SAP_EXPORT_BOM.csv`', '`SAP_EXPORT_PRICE_CONDITIONS.csv`', '`SE16_LFA1.txt`  suppliers', '`SE16_MARA.txt`  items', '`SE16_TCURR.txt` exchange rates'])
s.box(50, 540, 300, 120, 'legacy', 'company_files/  (Excel)', ['`price_lists/PriceList_*.xlsx`', '  49 files, 4 layouts, remarks', '`Old Product Bom/OldBOM_FY2025_*.xlsx`', '  12 frozen costing sheets'])
s.arrow([(137, 252), (137, 328)], 'EXPORT', lx=170, ly=294)

# new system
s.band(400, 95, 990, 650, 'new', 'NEW · PRICE CHANGE EXPLAINER', 'one program on the user’s own computer · web page on 127.0.0.1 · Python + Flask')
s.box(425, 160, 290, 120, 'core', 'Read safely', ['`safe_files.py`', 'type and size limits, zip-bomb check', 'formulas never run, bad files reported'], num=1)
s.box(425, 330, 290, 150, 'core', 'Clean', ['`sap_reader.py` · `excel_reader.py`', 'comma decimals, trailing minus,', 'SAP dates, 4 price-list layouts,', 'text prices, typed supplier names,', 'yellow “no reply” rows'], num=2)
s.box(745, 160, 300, 120, 'core', 'Link', ['`dataset.py`', 'supplier names → SAP vendor list', 'remark: blank / vague / specific / suspect'], num=3)
s.box(745, 330, 300, 150, 'core', 'Re-cost and compare', ['`analysis.py`  (all maths in code)', 'item cost = average of suppliers’', 'price ÷ per × TCURR rate', '✓ reproduces SAP for 12 of 12 products', 'last year vs now · price vs FX split'], num=4)
s.box(1075, 160, 290, 140, 'core', 'Explain', ['`explain.py` · prompt `explain_v1`', 'sends only changed items + remarks', 'checks every reason, number, word', 'rule-based answer if the AI fails'], num=5)
s.box(1075, 360, 290, 120, 'core', 'Call the AI', ['`llm.py`', 'timeout · retries · daily limit', 'run log: tokens, time, cost'], num=6)
s.box(745, 540, 620, 120, 'core', 'Show the answer', ['`app.py` + templates · summary · reasons by theme · item by item', 'every reason quoted with file / sheet / row · CSV download · data checks page', 'first-run setup: key, folders or sample data'], num=7)
s.box(425, 540, 290, 120, 'muted', 'Settings and logs', ['`config.py`', '.env first, then settings.json in', '%APPDATA%\\PriceChangeExplainer', 'run log: logs/run_log.jsonl (no key)'])

# external + user
s.box(1420, 360, 160, 120, 'ext', 'OpenAI API', ['model set in settings', '(gpt-6-luna)'])
s.box(1420, 555, 160, 90, 'user', 'Procurement', ['officer in the', 'browser'])

# arrows
s.arrow([(350, 415), (385, 415), (385, 220), (423, 220)], 'read only', lx=378, ly=300, anchor='end')
s.arrow([(350, 600), (385, 600), (385, 415)])
s.arrow([(570, 280), (570, 328)])
s.arrow([(715, 405), (730, 405), (730, 220), (743, 220)])
s.arrow([(895, 280), (895, 328)])
s.arrow([(1045, 405), (1060, 405), (1060, 235), (1073, 235)])
s.arrow([(1220, 300), (1220, 358)])
s.arrow([(1365, 405), (1418, 405)], 'HTTPS', lx=1392, ly=398)
s.arrow([(1418, 440), (1365, 440)], 'JSON', lx=1392, ly=456)
s.arrow([(895, 480), (895, 538)])
s.arrow([(1220, 480), (1220, 538)])
s.arrow([(1365, 590), (1418, 590)])
s.arrow([(1418, 625), (1365, 625)], 'question', lx=1392, ly=642)
s.arrow([(715, 600), (743, 600)], dashed=True)

# footer
s.legend(30, 785, [('legacy', 'legacy, read only'), ('new', 'new system'), ('ext', 'outside service'), ('user', 'user'), ('danger', 'not allowed')])
s.text(30, 832, 'Rules kept: no database access · legacy files never changed · no manual edits. Protection: key only in settings (never logged or shown) · supplier text sent as data, never followed · local only (127.0.0.1).', 12, 400, '#4A5A6A')
open(__import__('os').path.join(__import__('os').path.dirname(__file__), '..', 'architecture.svg'), 'w', encoding='utf-8').write(s.render())
