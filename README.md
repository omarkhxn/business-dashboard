# Business Dashboard

**Put in a table. Get a dashboard, plain answers to your questions, and a list of what to work on.**

### [Open it and try it](https://omarkhxn.github.io/business-dashboard/)
Press "Try it with an example shop". Nothing to install, and your file is never uploaded anywhere.

![Business Dashboard](docs/screen.png)

## Why I made it
A manager doesn't want a spreadsheet. They want to know what's going well, what isn't, and what to do next.

## What it does
- **Dashboard:** totals, highest month, top product, in plain words
- **What to work on:** suggestions, each one with the number behind it
- **Ask a question:** tap a ready-made one, or build your own from lists: average, of Total, for each Store, only in March
- **Statistics:** average, middle, spread, and whether two numbers move together
- **Make a chart:** bars, lines, dots or a pie
- **One page report** to download and send

## Also in here
- **Power BI:** the same shop as a Power BI dashboard. Download [the zip](powerbi/Shop-Dashboard-Power-BI.zip), unzip it, and open `Shop Dashboard.pbip` in Power BI Desktop.
- **SQL:** 8 everyday business questions answered in SQL, in `sql/questions.sql`.

![Power BI version](docs/power-bi.png)

## How I know it works
A test builds thousands of questions, on the example shop and on 30 made up tables, and works out every answer a second way from the raw file. Another keeps the awkward files that gave a wrong number while I was testing, so those mistakes can't come back. The Power BI and SQL numbers match too.

## What it can't do
It can't say why something happened, or predict what comes next. The file doesn't hold that. If a file has more than one number that could be the total, it asks which one to use and doesn't guess.

## Made with AI
I made this with Claude, an AI assistant. I chose what it should do, and Claude wrote the code and the tests. AI makes mistakes, so nothing here counts as working until a test says so.

**Files:** `dashboard.py` has the sums and answers, `readers.py` opens the files, `app.py` is the screen. To run it yourself: `pip install -r requirements.txt`, then `streamlit run app.py`. The example shop is made up.
