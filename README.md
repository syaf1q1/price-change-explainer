# Price change explainer
## How it works

```mermaid
flowchart LR
    A[SAP export files<br>BOM, costed BOM, prices, FX, vendors] --> C
    B[Company Excel files<br>price lists, old product BOMs] --> C
    C[1. Read and clean<br>read only, never changed] --> D[2. Rebuild SAP's cost<br>and compare with last year]
    D --> E[3. Check every supplier remark<br>blank, vague, contradicting, unconfirmed]
    E --> F[4. AI groups the usable remarks<br>into themes]
    F --> G[5. Checker verifies the AI answer<br>against the data]
    G --> H[Answer for procurement<br>themes, MYR, sources]
```

1. **First run:** the user pastes their own AI key (checked with **Test key**) and selects the SAP export folder and
   the company's Excel folder, or presses **Use sample data**.
2. **Read and clean:** the program reads the files without changing them. In code, never by the AI, it converts
   prices per 1, 100 or 1000, foreign currencies with SAP's rates, SAP's number formats and unreadable dates.
   Anything that does not add up (Excel vs SAP price conflicts, unknown suppliers) goes to the **Data problems** page.
3. **Compare:** for each product, it rebuilds SAP's costed BOM exactly, compares it with last year's BOM sheet, and
   works out how much each item, exchange rate and supplier change contributed, in MYR per product.
4. **Check the remarks:** every 2026 supplier remark is checked. Blank, vague, contradicting ("discount" on a price
   increase), unconfirmed ("?") or instruction-like remarks are flagged and never used as reasons.
5. **AI explains:** only the relevant rows are sent to the AI, which groups the usable remarks into themes (metal
   prices, labour, tariffs and so on). The numbers stay the program's own.
6. **Check the answer:** every remark the AI cites must exist and belong to that item. If the AI is slow, wrong or
   unavailable, the user still gets the full comparison and the suppliers' remarks.
7. **Answer:** one clear answer per product, by theme with the MYR amount, the part no reason explains, cautions,
   and each supplier's own words with their file, sheet and row.
   
**Author:** Mohamad Syafiq Syazwan Bin Mohamad Salim · Capstone 1, Scenario 1 · Licence: [MIT](LICENSE)

> ## Which scenario fits you?
> This is **Scenario 1**: the company does not change how it works. Suppliers keep emailing prices and the item
> manager keeps the Excel price lists, and this tool finds the reasons behind a price change.
> If your company is **ready to adopt a new supplier price submission system**, go to
> [Price change explainer extended](https://github.com/syaf1q1/price-change-explainer-extended) (Scenario 2).

**Demo video (2 minutes, captions, no sound):**

https://github.com/user-attachments/assets/944667ad-d7fb-4eb2-aed8-0512919b9b0a


## The problem

Randicor Epic Sdn Bhd builds each finished product from 15 to 20 purchased items, most of them bought from several
local and overseas suppliers. When a product costs more than last year, distributors and customers ask **why**.
Today procurement answers by hand: download the new BOM from SAP, line it up against last year's frozen costing
sheet in the *Old Product Bom* folder, find the items that moved, then open each item's Excel price list and read
what every supplier said in 2026. That takes well over an hour per product, and the answer depends on who does it.

**Who is affected:** procurement (answers the question), the item manager (keeps the price lists), sales and
distributors (wait for the answer).
**"Fast" means:** procurement picks a product and, within a minute, reads which items went up or down, how many
ringgit each contributes, and the supplier's own words for each change, with the file, sheet and row to check it.

## What this tool does

- **Cleans** the SAP downloads and the Excel files without editing them: paged SAP reports with German number format,
  four different price-list layouts, prices typed as text (`CNY 3.74`), mixed date styles, supplier names typed in
  several ways, yellow "no reply yet" rows, merged cells in the old BOM sheets. Output: plain CSV tables, every row
  with its source file, sheet and row ([sample](#cleaned-data)).
- **Links** each product to its items, each item to its suppliers' prices and to the remark written for each change.
- **Rebuilds SAP's cost** from the files (SAP takes the simple average of all suppliers' prices valid on the costing
  date, converted at SAP's exchange rate). It reproduces **all 214 BOM lines of all 12 products exactly**, so the
  breakdown adds up to SAP's figure to the last sen.
- **Compares** this year's costed BOM with last year's BOM and splits each item's change into supplier price
  changes, exchange-rate changes and supplier-list changes, in ringgit per product.
- **Explains** the change with AI, from the **2026 remarks only**, grouped by theme, with every reason quoting the
  supplier's original words and its file, sheet and row. A blank or vague remark is shown as
  *no reason recorded* and the amount is listed as unexplained, never guessed.
- **Flags** what does not add up: Excel prices that disagree with SAP, suppliers SAP does not know, contradictory
  remarks ("Volume discount" on a price increase), unconfirmed remarks ("labour cost ?"), instruction-like text.
- **Looks ahead:** the 2027 quotes in the price lists give the likely next cost (with "no reply yet" suppliers kept
  at today's price).

![Product report with the AI answer for 200001 RICE COOKER 1.8L](docs/screenshot_report.png)

## Use it (Windows)

1. **Download** `PriceChangeExplainer-Setup-<version>.exe` from the
   [Releases page](https://github.com/syaf1q1/price-change-explainer/releases).
2. **Run it** and follow the screens (Next, Next, Finish). The installer is not code-signed, so Windows may show
   *"Windows protected your PC"*: click **More info**, then **Run anyway**.
3. **Open the system** from the Start menu or the desktop icon *Price Change Explainer*. A small console window opens
   (closing it stops the program) and your browser opens the page.
4. **First time only:** paste your OpenAI key and press **Test key**; select the folder with the SAP export files and
   the folder with the company's Excel files (the one that contains `price_lists` and `Old Product Bom`), or press
   **Use sample data**; press **Save and start**.

   ![First-run pop-up with the sample data selected](docs/screenshot_setup.png)

5. **Use it:** choose a product and read why its price changed. Start with **200001 RICE COOKER 1.8L** in the sample
   (cost up 3.5791 MYR, 6.17%); its biggest item, the air fryer basket, also shows an Excel-vs-SAP price conflict.

**Sample data** (built in): products 200001 RICE COOKER 1.8L, 200003 ELECTRIC KETTLE 1.7L and 200006 STANDING FAN 16IN,
with only the items, suppliers, price lists and old BOM sheets they use. Cut from the course's fictional legacy files
by [sample_data/make_sample.py](sample_data/make_sample.py).

**Your key, your cost.** The key is yours and the AI service charges your account: about
**US$0.007 (about RM 0.03) per question** with the default model gpt-4.1-mini ([submission/cost_estimate.md](submission/cost_estimate.md)). The program
caps AI calls per day (300 by default) and, without a key or when the AI fails, still shows the full comparison and the
suppliers' remarks.

**Where your data lives:** settings (key, folders) in `%APPDATA%\PriceChangeExplainer\settings.json`; AI run log in
`%APPDATA%\PriceChangeExplainer\logs\`; exported clean tables in `%APPDATA%\PriceChangeExplainer\clean_data\`. Your
SAP and Excel folders are only read, never changed. The browser never receives your full key.

**Uninstall:** Windows Settings → Apps → *Price Change Explainer* → Uninstall. It asks *"Also remove my data?"*
(default **No**). A silent uninstall (`unins000.exe /SILENT`, for example by IT tools) never deletes your data.

### Troubleshooting

| Problem | What to do |
| --- | --- |
| The page does not open | Look at the console window: it prints the address (e.g. http://127.0.0.1:8765). Open it by hand. If the window closed at once, run the program again from the Start menu. |
| Key rejected | **Test key** shows the reason. Check the key at platform.openai.com/api-keys and that the account has credit. If a saved key stops working later, the page tells you and opens Settings. |
| Port in use | The program picks the next free port by itself and prints it in the console window. |
| Folder not accepted | The pop-up says what is missing. The export folder must hold `SAP_EXPORT_*.csv` and `SE16_*.txt`; the company folder must contain `price_lists` and `Old Product Bom` with `.xlsx` files. |
| An answer says "Answer without AI" | The AI was slow, unreachable, over the daily limit or its answer failed the checks. The numbers and quotes are still correct; press **Ask the AI again** later. |

## Assumptions

- **This year's cost** is SAP's costed BOM export (costing date 01.12.2026); **last year's** is the frozen
  *Old Product Bom* sheet (costing date 31.12.2025). The comparison is of **material cost**; labour and overhead are
  fixed percentages of it (8% and 12% on the old sheets), so they move in proportion.
- **SAP's costing rule** (worked out from CS03 and the exports, and confirmed by the note on the old sheets): unit cost =
  simple average over all suppliers with a price condition valid on the costing date of price ÷ price unit × MYR rate
  valid on that date. Verified: 214 of 214 lines reproduced to 5 decimals.
- **SAP is the truth for the cost.** The SAP price export rounds to 2 decimals, so full prices come from the Excel price
  lists when they agree with SAP; when they disagree, SAP's price is used and the conflict is shown.
- **"This year's remarks"** = price-list rows with an effective date after the old costing date and up to the new costing
  date (1 Jan 2026 to 1 Dec 2026). 2027 rows are only used for the outlook.
- A change of one supplier's price is shared across its 2026 steps in proportion to each step; the ringgit per theme
  are summed from those shares in code.
- Supplier names in Excel are matched to the SAP vendor master by their leading words ("Ho Chi" → HO CHI MINH HARDWARE
  JSC); a name that does not match exactly one vendor is flagged, not guessed.
- Price lists without a "per" column use the price unit of the SAP info record (e.g. screws per 1000).

## Risks, and when not to trust the answer

- **The tool can only find reasons someone wrote down.** A blank, "-", "see email" or "TBC" remark gives *no reason
  recorded*. In the full data about one remark in five is blank or vague.
- **Remarks are the supplier's claim**, copied by the item manager, sometimes with typos or a "?" (unconfirmed). The
  tool shows the original words; it does not check that copper prices really rose.
- **Contradictory remarks** (a discount on a price increase) are flagged and not used as reasons; read them yourself.
- **Excel-vs-SAP conflicts** mean someone typed a different price in one place. The cost follows SAP; check which is
  right before quoting the reason to a customer.
- **Do not trust** the AI's theme names or sentences on their own for a formal letter: use the ringgit and quotes in
  the table (computed and copied by the program) and click through to the source rows for any figure you send out.
- **New layouts:** the readers find columns by their header names. A price list with unfamiliar column names is
  reported as "unrecognised layout" and its item cannot be explained until a name is added in
  [pricelists.py](src/pce/pricelists.py).
- **2027 outlook** uses today's exchange rates and keeps "no reply yet" suppliers at today's price; it is an estimate.

## Built and only designed

| Built and working | Only designed / simulated |
| --- | --- |
| Cleaning scripts and CSV export, linking, SAP cost reproduction, comparison and attribution, remark checks, AI answer with checker and fallback, local web page with first-run pop-up, sample data, tests, evaluation harness, run log, PyInstaller build | Windows installer is built by GitHub Actions (Inno Setup); the v1.0.2 installer was installed and run on the developer PC with Python and Node.js hidden from it and an empty settings folder (first-run pop-up, wrong key rejected, sample data, AI answer, bad-key fallback, uninstall keeps data). Code signing is not done. The demo video is recorded separately. |

## Time saved

Assumptions: one product with 15-20 items, of which about 15 changed price (11 up, 4 down for the rice cooker), each
item with 1-4 suppliers; the person knows SAP and Excel; files are already exported.

| Step | Before (minutes) | After (minutes) |
| --- | --- | --- |
| Download the current BOM from SAP (CS03 / EXPORT) | 5 | 2 (refresh the export folder) |
| Open last year's BOM sheet and line up the 15-20 items | 10 | 0 |
| Find which items changed and by how much (incl. per-1000 prices, FX) | 15 | 0 |
| Open each changed item's price list and find the 2026 rows of each supplier (~15 items × 3 min) | 45 | 0 |
| Make sense of vague, misspelt or contradictory remarks; group them | 10 | 2 (read the flagged ones) |
| Open the tool, choose the product, wait for the AI answer | 0 | 1 (the AI answer takes about 20 s) |
| Check two or three reasons against the source rows | 0 | 3 |
| Write the answer for the distributor | 15 | 4 (adapt the headline and theme table) |
| **Total** | **100** | **12** |

Time saved: **88 minutes (88%)** per question. Measured on the prototype: loading all the files takes 2.5 s once,
each product report is ready in about 10 ms; the AI answer took 19 s on average (slowest 26 s) with gpt-4.1-mini on the full data. The "before" minutes are an
estimate from doing steps 2-4 by hand for one product while building this tool.

## Cost and load

See [submission/cost_estimate.md](submission/cost_estimate.md) (model, published price with date, tokens per question
from the run log, cost per question and per month). Load: the comparison is computed in about 10 ms per product
and the page is served by waitress with 8 threads, so one installed copy serves its user instantly; the limit is the AI
service (a few seconds per answer, cached per product for the session). As a desktop tool, each procurement user runs
their own copy; 20 people asking 10 questions a day is about 200 AI calls a day, well within the default daily cap
per copy.

## Evaluation

See [submission/evaluation.md](submission/evaluation.md): 6 test questions on 4 products kept unseen while building,
including blank reasons, several suppliers, an Excel/SAP conflict, contradictory remarks and a prompt-injection attempt;
reasons found and reasons made up; two models compared. Result: both gpt-4.1-mini and gpt-5.6-luna got all totals right, cited only real remarks of the right item in the final answers (the checker removed 7 made-up or misplaced citations and numbers before display), listed every unexplained item and ignored the injected instruction.

## Improvement plan

**My prototype.** Weak points and next steps, in order:
1. *Reasons live in free text.* Add a reason code next to the remark (Labour, Metal, Resin, Freight, FX, Duty, Discount,
   Other) as a drop-down in the price-list template, so the theme no longer depends on guessing from words.
2. *New Excel layouts break silently into "unrecognised layout".* Add a small mapping screen where the item manager
   names the columns of a new layout once.
3. *Only material cost is compared.* Add labour and overhead from the costing sheets when the company wants the full
   selling-price story.
4. *Desktop only.* If more than a few people use it, run one copy on a shared server behind the company sign-on.
5. *Evaluation is small.* Grow the test set every time procurement corrects an answer.

**The company's way of working (Scenario 1).** The tool can only find reasons someone wrote down. To capture them
properly in the first place: (a) a standard price-list template (one layout, a "per" column, a reason-code drop-down
and a required free-text reason, no merged cells); (b) a rule that a new price is not entered in SAP without a reason,
checked by whoever keys it in; (c) suppliers asked to state the reason in their price letter, using the same codes;
(d) "see email" replaced by pasting the sentence from the email; (e) a monthly check that SAP and Excel agree (the tool's
conflict list does this in seconds).

**Plan.**

| Order | What | Why first | Effort and cost | Who changes | Risk |
| --- | --- | --- | --- | --- | --- |
| 1 | Roll out this tool to procurement as it is | Saves time now, no process change | 1 day setup + training; AI about the cost per question above | Procurement | Users over-trust the AI sentences → train to use the quotes and sources |
| 2 | Standard price-list template with reason codes | Biggest gain in answer quality | 3-5 days to design and convert 49 files (scripted) | Item manager | Old habits; keep the old files read-only |
| 3 | Monthly SAP-vs-Excel conflict check | Stops wrong prices reaching quotes | 1 hour a month | Item manager, costing | Ignored if nobody owns it |
| 4 | Ask suppliers for reasons in a fixed form | Fewer "see email" / blank reasons | Letter + follow-up, 2 weeks | Purchasing, suppliers | Some suppliers will not comply |
| 5 | If the company is ready: move to the supplier submission page (Scenario 2) | Reasons captured at the source | See the Scenario 2 repository | Suppliers, item manager, IT | Adoption by suppliers |

## Cleaned data

`python -m pce clean ...` (or **Export cleaned data** on the page) writes: `materials.csv`, `vendors.csv`,
`fx_rates.csv`, `bom.csv`, `costed_bom.csv`, `price_conditions.csv`, `price_list_entries.csv` (every Excel row with
canonical supplier, price, unit, date, original remark, remark quality and theme, source file/sheet/row),
`old_bom_lines.csv`, `old_bom_supplier_prices.csv`, `product_comparison.csv` and `issues.csv`.

## How it fits together

![Architecture and data flow](docs/architecture.png)

Details, step by step with the file for each step: [ARCHITECTURE.md](ARCHITECTURE.md).

## More

- [ARCHITECTURE.md](ARCHITECTURE.md): diagram, data flow step by step, protection points, both layouts.
- [DEVELOPING.md](DEVELOPING.md): run from source, tests, build the installer, where things live.
- [prompts/](prompts/) the versioned prompt · [logs/](logs/) the AI run log · [submission/](submission/) cost and evaluation.
- Rules respected: no connection to the SAP database (exported files only), the legacy system is unchanged, the source
  files are never edited (the tool reads them and writes its own outputs elsewhere).
