# Prize Bond Checker

A small web app that checks your Pakistani National Prize Bonds against the
official draw results published by National Savings at
<https://savings.gov.pk/download-draws/>.

Keep your bonds in an Excel file (one sheet per bond price), upload it, and
the app tells you which bonds won, which prize, and how much — for the latest
draw or any older draw you choose.

---

## Features

- **Excel upload** — one workbook, one sheet per bond price (Rs 200, Rs 750, …).
- **Latest draw by default** — each sheet is checked against the most recent
  draw for its bond price; any older draw can be picked from a dropdown.
- **All prize tiers** — 1st, 2nd and 3rd prizes with their amounts.
- **Clear results** — total winnings, a table of winning bonds per sheet, and a
  link to the official result file for verification.
- **Excel export** — download the results as a workbook (Winners + Summary).
- **Sample file** — download a ready-made template from the page.
- **Input checks** — warns about sheets with no bond price in the name,
  entries that are not bond numbers, and duplicates.
- **Leading zeros handled** — `12345` (Excel drops the zero) is read as `012345`.
- **No data stored** — uploaded files are processed in memory and never saved.

## Supported bonds

| Bond price | Sheet name examples |
|---|---|
| Rs 100 | `Rs 100`, `100` |
| Rs 200 | `Rs 200`, `200` |
| Rs 750 | `Rs 750`, `750` |
| Rs 1,500 | `Rs 1500`, `Rs 1,500`, `1500` |
| Rs 25,000 Premium | `Rs 25000`, `Premium 25000` |
| Rs 40,000 Premium | `Rs 40000`, `Premium 40000` |

---

## Getting started

### Requirements

- Python **3.13+**
- [uv](https://docs.astral.sh/uv/) (recommended) or pip
- Internet access (draw results are downloaded from savings.gov.pk)

### Install and run (uv)

```bash
git clone https://github.com/IrhaNaveed/PrizeBondChecker.git
cd PrizeBondChecker
uv sync
uv run uvicorn main:app
```

Open **http://127.0.0.1:8000** in your browser.

### Install and run (pip)

```bash
python -m venv .venv
source .venv/bin/activate          # Windows: .venv\Scripts\activate
pip install fastapi uvicorn httpx openpyxl python-multipart beautifulsoup4 certifi
uvicorn main:app
```

### Deploy to Render (free)

The repository includes a [`render.yaml`](render.yaml) Blueprint.

1. Push the code to GitHub.
2. Sign in to [render.com](https://render.com) with GitHub.
3. Click **New → Blueprint**, select this repository and click **Apply**.
4. Render builds the app and gives you a public link such as
   `https://prizebondchecker.onrender.com`.

Every push to `main` redeploys automatically. On the free plan the app sleeps
after 15 minutes without visitors; the next visit takes about a minute to wake
it up.

---

## How to use

1. **Prepare your Excel file** — or click **Download sample file** on the page
   and fill it in.
2. **Upload** the file (click or drag & drop). The app lists every sheet with
   its bond price and number of bonds.
3. **Choose the draw** for each sheet — the latest is selected; pick an older
   date to check a past draw.
4. Click **Check my bonds**.
5. Review the results and, if you like, click **Download results (Excel)**.

A demo workbook with real winning numbers is included at
[`demo/demo-prize-bonds.xlsx`](demo/demo-prize-bonds.xlsx). Its winners are
from the draws current in December 2026; for later draws, select those dates
in the dropdowns.

### Excel file format

- **Sheet name** must contain the bond price, e.g. `Rs 200`.
- **Bond numbers** go in a column whose header contains the word **Bond**
  (e.g. `Bond Number` or `Prize Bond No.`), one number per row. Other columns
  (serial number, notes) are ignored.
- If no "Bond" header is found, every 6-digit number in the sheet is used.
- Bond numbers have 6 digits. Format the column as **Text** in Excel if you
  want leading zeros to stay visible — the app reads them correctly either way.

Example sheet named `Rs 200`:

| Sr.No. | Prize Bond No. |
|---|---|
| 1 | 787247 |
| 2 | 094953 |
| 3 | 182583 |

---

## How it works

```
Browser                        Server (FastAPI)                    savings.gov.pk
───────                        ────────────────                    ──────────────
upload file ── /api/inspect ─► read sheets, bond price from
                               sheet name, clean bond numbers
            ◄── sheet list ───
for each bond price:
            ── /api/draws/200 ► list_draws(200) ─────────────────► draw page (HTML)
            ◄── draw dates ───  newest first                        ◄─ links to .txt files
Check       ── /api/check ────► for each sheet: load the chosen ──► draw result (.txt)
                               draw, parse winners, match bonds
            ◄── results ──────
Download    ── /api/export ───► build results workbook
```

1. **Reading the workbook** (`pricebond/excel_io.py`) — finds the bond price in
   each sheet name and reads the bond column. Numbers are cleaned (spaces and
   dashes removed, padded to 6 digits), invalid entries are reported and
   duplicates are checked once.
2. **Finding draws** (`pricebond/scraper.py`) — opens the bond price's page on
   savings.gov.pk, collects the links to the result `.txt` files and reads
   each draw's date (the site uses several date styles), newest first.
3. **Parsing results** (`pricebond/draw_parser.py`) — the result files are
   hand-made and their layout varies. The parser reads them line by line:
   prize headings ("First Prize of Rs.750,000/-", "(2394 Prizes of Rs.1250/-)")
   open a prize tier and give its amount; the 6-digit numbers that follow
   belong to that tier. It also handles typos ("Third Price"), numbers on
   heading lines, dropped leading zeros and premium-bond files that have no
   3rd-prize heading. It has been checked against every draw published on the
   site (2019 onwards).
4. **Matching** (`pricebond/app.py`) — each bond is looked up in the draw's
   winners; matches are returned with the prize tier and amount.

### Caching

- Draw lists are cached for 30 minutes.
- Parsed draw results are cached until the server restarts (published results
  do not change).
- Nothing is written to disk.

---

## API

| Method | Endpoint | Description |
|---|---|---|
| `GET` | `/` | The web page |
| `GET` | `/api/denominations` | Supported bond prices |
| `GET` | `/api/draws/{denomination}` | All draws for a bond price, newest first |
| `GET` | `/api/sample` | Sample Excel file |
| `POST` | `/api/inspect` | Form field `file`: lists the sheets, bond prices and bond counts |
| `POST` | `/api/check` | Form fields `file` and `selections` (JSON `{"sheet name": "YYYY-MM-DD"}`; missing sheets use the latest draw): returns the winners |
| `POST` | `/api/export` | JSON body = the `/api/check` response: returns the results workbook |

Interactive API docs are available at **http://127.0.0.1:8000/docs** while the
server is running.

---

## Project structure

```
PrizeBondChecker/
├── main.py                     # entry point (uvicorn main:app)
├── pricebond/
│   ├── app.py                  # FastAPI routes
│   ├── scraper.py              # draw lists and result downloads
│   ├── draw_parser.py          # parser for the result .txt files
│   ├── excel_io.py             # read uploads, build sample/results workbooks
│   ├── certs/
│   │   └── gogetssl-intermediate.pem
│   └── static/
│       └── index.html          # the front-end
├── tests/
│   └── test_parser.py
├── demo/
│   └── demo-prize-bonds.xlsx
├── test_main.http              # sample API requests
├── render.yaml                 # Render deployment Blueprint
├── requirements.txt            # pinned dependencies (exported from uv.lock)
└── pyproject.toml
```

---

## Testing

```bash
uv run pytest
```

The tests cover the different draw-file layouts, bond number normalisation,
draw date parsing, sheet name detection and the sample workbook.

---

## Notes

- **SSL certificate** — savings.gov.pk serves an incomplete certificate chain,
  which makes normal HTTPS verification fail. Instead of turning verification
  off, the missing intermediate certificate (GoGetSSL RSA DV SSL CA 2, issued
  by Sectigo) is bundled in `pricebond/certs/`, so connections stay verified.
- **Premium bond 3rd prize** — the Rs 25,000 and Rs 40,000 result files do not
  state the 3rd-prize amount. It is taken from the nearest draw that does and
  marked with `*` on the results page.
- **Website errors** — the site occasionally returns server errors for some
  files; the app retries automatically. If a draw still cannot be downloaded,
  only that sheet shows an error.
- **Verify before claiming** — always confirm a win against the official list
  (linked on the results page) or with your bank before claiming a prize.

## Troubleshooting

| Problem | Fix |
|---|---|
| "Could not open this file" | Save the file as **Excel Workbook (.xlsx)**; old `.xls` files are not supported. |
| A sheet is skipped | Rename it so it contains the bond price, e.g. `Rs 750`. |
| "No bond numbers found" | Make sure the bond column header contains the word "Bond". |
| "Could not download from savings.gov.pk" | Check your internet connection and try again; the site may be temporarily down. |

---

## Author

**Irha Naveed** — [@IrhaNaveed](https://github.com/IrhaNaveed)
