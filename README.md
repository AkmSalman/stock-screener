# Stage 2 Breakout Screener: your own website

Every weekday evening this screens the Nifty 500 against the five filters from *Beyond Options*
(52-week high → flat-base breakout → strong industry → fundamentals → entry, stop and size, with
Weinstein's Stage 2 test and Minervini's trend template) and publishes the result as a web page you
can open on your phone. GitHub runs it for you, free. Nothing is installed on your computer.

**You need:** a free GitHub account, and about 15 minutes on a computer (not a phone) for the one-time setup.

## Set it up

1. **Create an account** at github.com if you don't have one.
2. **Create a repository.** Click **+** at the top right, then **New repository**. Name it `stock-screener`,
   choose **Public**, and click **Create repository**.
3. **Upload these files.** On the new repository's page click **uploading an existing file**. On your
   computer, open the unzipped folder, select *everything inside it* (Ctrl+A, or Cmd+A on a Mac) and drag
   it onto the page. When the list appears, click **Commit changes**.

   Check the repository's front page. It should list `.github`, `web`, `README.md`, `requirements.txt`
   and `screener.py`.
   - If you see one single folder instead, you dragged the folder rather than its contents. Delete the
     repository (Settings, bottom of the page) and repeat steps 2 and 3.
   - If `.github` is missing: Macs hide folders whose names start with a dot. In Finder press
     **Cmd+Shift+.** to show it, then upload that folder the same way.
4. **Switch on the website.** Go to **Settings → Pages**. Under *Build and deployment*, set **Source** to
   **GitHub Actions**.
5. **Run it the first time.** Go to the **Actions** tab, click **Daily screen** on the left, then
   **Run workflow → Run workflow**. It takes about 5 to 10 minutes. A green tick means it worked.
6. **Open your site** at `https://YOUR-USERNAME.github.io/stock-screener/` (the exact address is also
   shown in Settings → Pages). Bookmark it, or add it to your phone's home screen.

From then on it runs by itself, Monday to Friday, at about 4:45 pm and again at 8:00 pm IST. GitHub can
start scheduled jobs late when it is busy, sometimes by an hour.

## Using the page

- **Shortlist**: stocks that pass every chart rule today. Each one shows the five filters with a tick
  or a cross, a six-month chart with the flat base and its range top, and the stop and share count.
- Type **your capital**, risk per trade and stop distance at the top of the page. The share count is
  worked out in your browser and remembered there. It is never sent anywhere or stored in this repository.
- **Watchlist**: stocks in an uptrend that are still inside a flat base, with the level a breakout
  would have to close above.
- **At 52-week highs**, **Industries**, **All stocks** (search any stock to see why it is not on the
  shortlist) and **Rules** (the exact definition behind every filter).

## Changing a rule

Open `screener.py`, click the pencil icon, change a number in the SETTINGS block at the top, and click
**Commit changes**. The next run uses it.

## If something goes wrong

Open the **Actions** tab. A red cross marks a failed run: click it, then click **Run the screen** to
read the message at the bottom.

| Message | What to do |
|---|---|
| `Could not download ind_nifty500list.csv from NSE` | NSE blocked GitHub's servers. Open the link in the message in your own browser to download the file. On your computer make a folder named `universe`, put the file in it, and upload that folder to the repository (Add file → Upload files). Then run the workflow again. |
| `STOPPED: usable prices arrived for only ...` | Yahoo Finance was rate-limiting. Nothing was published and the site keeps its last results. The next scheduled run tries again, or run it by hand later. |
| `Get Pages site failed` | Step 4 was skipped. Set Settings → Pages → Source to GitHub Actions and run again. |
| The page says the results are several days old | The schedule has stopped. GitHub pauses schedules in repositories with no activity for 60 days. Go to Actions → Daily screen and click **Enable workflow**. |

## Good to know

- **The site is public.** GitHub's free plan only hosts websites from public repositories, so anyone who
  has the address can see the lists. The page asks search engines not to index it.
- Prices and financial statements come from Yahoo Finance through the `yfinance` library. They can be
  late, missing or wrong. If fewer than 80% of the stocks come back, the run stops rather than publish
  partial results.
- Each day's shortlist and watchlist are also saved in `results/latest.json`; the file's history keeps
  the earlier days.

**This is a study tool, not investment advice.** It shows which stocks meet the rules today. It cannot
tell which will keep rising, and many breakouts fail. Confirm every figure on NSE or in the company's
filings before acting.
