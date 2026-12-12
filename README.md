# MT5 Trade Journal

**See every MetaTrader 5 trade you ever took, and find out *why* you lost or won.**

Most trade journals stop at win rate and an equity curve. This one opens the price chart of every trade and checks it
against a set of rules: did you give back a profit, trade against the trend, risk too much, have no stop loss, revenge-trade
after a loss, get stopped out in seconds? Then it adds up how many dollars each habit cost you or made you.

It is a single HTML page with no server, no account and no internet connection needed. Your data stays on your computer.

> **Try it now:** clone the repo and open `index.html?demo` in a browser. It shows 240 made-up trades.

![Overview](docs/overview.png)

## What you get

| Tab | What it shows |
|---|---|
| **Overview** | Net P&L, win rate, profit factor, expectancy, average win and loss, max drawdown, streaks, margin stop-outs, trades without a stop loss, costs. Equity curve with drawdown, daily P&L, P&L by symbol, by how the trade closed (TP, SL, manual, stop-out…) and by who opened it (phone, desktop, each EA by magic number). |
| **Why I lose** | The main reason behind each losing trade and how many dollars each reason cost. A "profit I gave back" chart. With-trend vs against-trend results. The 15 biggest losses, explained. |
| **How I win** | Where the profit came from (take-profit hit, with the trend, clean entry, trailing stop…), how much of each move you captured vs left on the table, and the R-multiple distribution. |
| **Time & habits** | P&L by hour, weekday, session, holding time and trades per day, plus "after a loss vs after a win" (revenge trading shows up here). |
| **All trades** | A sortable, filterable table. Click any trade to open its candle chart with entry, exit, SL, TP and the best price reached, plus the written explanation. |

Filter everything by account, symbol, side, who opened the trade, and date range.

![Why I lose](docs/why-i-lose.png)
![Trade detail](docs/trade-detail.png)

<details><summary>More screenshots</summary>

![How I win](docs/how-i-win.png)
![Time and habits](docs/time-and-habits.png)
</details>

## How the "why" works

For each closed position the exporter saves the price bars around the trade (M1 for short trades, bigger timeframes for
long ones), the trade's best and worst point (MFE/MAE), the stop and target from the order, and the M15/H1 trend, RSI and
ATR at the moment of entry, using only candles that had already closed. The page then checks each trade against these rules:

| Losing-trade checks | Rule |
|---|---|
| Margin stop-out | the broker closed it for lack of margin |
| No stop loss | no SL on the position |
| Risked too much | the loss was ≥ 5% of the balance before the trade |
| Gave back profit | it was in profit by at least half the final loss (or 0.3R) and still closed red |
| Wrong from the start | best point < 15% of the worst point |
| Stopped out in seconds | hit SL within 2 minutes |
| Stop too tight | SL distance < 0.5 × M15 ATR |
| Against the trend | M15 close / EMA20 / EMA50 stacked the other way |
| Chased the move | bought in the top 10% of the last 20 M15 candles or above RSI 70 (mirror for sells) |
| Revenge / rushed entry | opened within 5 minutes of a losing trade closing |
| Overtrading day | 30+ trades that day on the account |
| Costs ate the profit | price made money, commission + swap made it a loss |
| Closed at the worst point | closed by hand within 10% of the trade's worst point |
| Rollover hours | opened 21:00–24:00 UTC |

| Winning-trade checks | Rule |
|---|---|
| Take-profit hit, trailed/protected | closed by TP, or by a stop already moved into profit |
| With the trend, bought the dip | M15 trend agreed with the trade; RSI on the pullback side of 50 |
| Clean entry | worst point ≤ 25% of the best point |
| Took most of the move / left money on the table | kept ≥ 75% of the best point, or left more than was taken |
| Survived a big drawdown | was down more than twice the final profit before recovering |
| Big R win | ≥ 2R |

These are rules of thumb, not certainties. Use them to spot patterns across hundreds of trades, not to judge one trade.
The thresholds live in the `diagnose()` function in `index.html`, so change them to fit your style.

## Install

### Requirements
- MetaTrader 5 with the account(s) you want to analyse.
- Python 3.8+ **with the [`MetaTrader5`](https://pypi.org/project/MetaTrader5/) package in the same environment as the terminal.** On Windows that is normal Python. On Linux, MT5 runs under Wine, so you need Windows Python inside the same Wine prefix (`wine python-3.12-amd64.exe`, then `wine python -m pip install MetaTrader5`).
- Any modern browser.

### Linux (MT5 under Wine)
```bash
git clone https://github.com/rashidjatoi/mt5-trade-journal.git
cd mt5-trade-journal
cp journal.conf.example journal.conf     # set your Wine prefix, Python and terminal paths
./journal.sh update                      # first export, then the page opens
./install.sh                             # menu + desktop shortcuts and a daily auto-update at 07:00
```
`./install.sh 21:30` picks another time, and `./install.sh --remove` uninstalls. The daily update is a systemd user
timer. If the computer was off at that time, it runs at your next login. Check it with
`systemctl --user list-timers trade-journal.timer`.

### Windows
```bat
pip install MetaTrader5
python export_history.py
```
Then open `index.html`. To refresh it daily, create a Task Scheduler task that runs `python export_history.py` in this folder.

### Several accounts
By default the exporter reads only the account your terminal is logged into. To export several, make a folder with one
file per account, set `ACC_DIR` in `journal.conf` (or the `ACC_DIR` environment variable on Windows), and the
exporter logs into each in turn:
```ini
# ~/.config/mt5-accounts/12345678.env
LOGIN=12345678
SERVER=YourBroker-Server
PASSWORD=your-investor-password   # optional if the terminal remembers it; the read-only investor password is enough
```
If one account fails to log in, its data from the last successful update is kept, and the page marks it as not updated.

If an Expert Advisor or script uses the same terminal, set `SKIP_IF` in `journal.conf` to its process name. The daily
update then waits instead of switching the terminal to another account while the bot is trading.

### Naming your EAs
Copy `magic_names.example.json` to `magic_names.json` and map magic numbers to names, e.g. `{"123456": "Scalper v3"}`.

## Safety
- **Read-only.** The exporter only calls `history_deals_get`, `history_orders_get`, `copy_rates_range`, `symbol_info` and
  `account_info`. It never sends, changes or closes an order.
- Your trade history (`data/`), logs, `journal.conf` and `magic_names.json` are in `.gitignore`. Account files with passwords
  live outside the repo, so keep them there.
- Cent accounts (currency `USC`) are converted to dollars so all accounts can be compared.

## Files
| File | Purpose |
|---|---|
| `index.html` | the journal page (plain HTML/JS, canvas charts, no libraries) |
| `export_history.py` | MT5 → `data/journal.js` (trades) + `data/bars/*.js` (price bars, loaded only when you open a trade) |
| `journal.sh` | launcher: open, `update`, or `auto` (used by the timer) |
| `install.sh` | shortcuts + daily systemd timer |
| `make_demo_data.py` | builds the made-up `demo/` data set |

## License
MIT
