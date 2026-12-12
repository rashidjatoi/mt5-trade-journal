"""Trade Journal exporter. READ-ONLY: it never sends, changes or closes an order.

Runs in the Python that has the MetaTrader5 package (on Linux: Wine Python next to the MT5 terminal).
If account files exist (ACC_DIR/*.env with LOGIN, SERVER and optional PASSWORD) it logs the terminal into each of them
in turn; otherwise it uses whatever account the terminal is logged into. For each account it reads the full deal history, rebuilds each position (entry, exit, SL/TP, costs), pulls the price bars
around it and computes the context the journal page uses to explain each trade (MFE/MAE, R, trend, ATR, RSI, session).
Writes journal/data/journal.js  ->  window.JOURNAL = {...}
"""
import MetaTrader5 as mt5, os, sys, json, time, glob, gzip, datetime as dt
from pathlib import Path

HERE = Path(__file__).resolve().parent
OUT = HERE / "data" / "journal.js"
ACC_DIR = os.environ.get("ACC_DIR", "")                      # folder of <login>.env files (optional)
TERMINAL = os.environ.get("MT5_PATH", r"C:\Program Files\MetaTrader 5\terminal64.exe")
NAMES = HERE / "magic_names.json"                               # optional {"12345": "My scalper EA"}
ONLY = set(a for a in sys.argv[1:] if a.isdigit())

REASON = {0: "manual", 1: "mobile", 2: "web", 3: "bot/EA", 4: "stop loss", 5: "take profit", 6: "stop out (margin)",
          7: "rollover", 8: "variation margin", 9: "split"}
TFS = [(mt5.TIMEFRAME_M1, 60, "M1"), (mt5.TIMEFRAME_M5, 300, "M5"), (mt5.TIMEFRAME_M15, 900, "M15"),
       (mt5.TIMEFRAME_H1, 3600, "H1"), (mt5.TIMEFRAME_H4, 14400, "H4"), (mt5.TIMEFRAME_D1, 86400, "D1")]


def log(*a): print(*a, flush=True)


def read_env(p):
    d = {}
    for l in open(p, encoding="utf-8", errors="ignore"):
        if "=" in l:
            k, v = l.strip().split("=", 1); d[k.replace("MT5_", "")] = v.strip()
    return d


def ema(xs, n):
    out, k, e = [], 2 / (n + 1), None
    for x in xs:
        e = x if e is None else x * k + e * (1 - k); out.append(e)
    return out


def atr(bars, n=14):
    trs = []
    for i in range(1, len(bars)):
        h, l, pc = bars[i]["high"], bars[i]["low"], bars[i - 1]["close"]
        trs.append(max(h - l, abs(h - pc), abs(l - pc)))
    if len(trs) < n: return None
    a = sum(trs[:n]) / n
    for t in trs[n:]: a = (a * (n - 1) + t) / n
    return a


def rsi(closes, n=14):
    if len(closes) <= n: return None
    g = l = 0.0
    for i in range(1, n + 1):
        d = closes[i] - closes[i - 1]; g += max(d, 0); l += max(-d, 0)
    g /= n; l /= n
    for i in range(n + 1, len(closes)):
        d = closes[i] - closes[i - 1]
        g = (g * (n - 1) + max(d, 0)) / n; l = (l * (n - 1) + max(-d, 0)) / n
    return 100.0 if l == 0 else 100 - 100 / (1 + g / l)


def rates(sym, tf, t0, t1):
    r = mt5.copy_rates_range(sym, tf, dt.datetime.fromtimestamp(t0, dt.timezone.utc), dt.datetime.fromtimestamp(t1, dt.timezone.utc))  # aware UTC: naive = local time
    if r is None or len(r) == 0: return []
    return [dict(t=int(x["time"]), open=float(x["open"]), high=float(x["high"]), low=float(x["low"]), close=float(x["close"]))
            for x in r]


def context(sym, t_open, side):
    """Trend / volatility / momentum at the moment of entry, on M15 and H1 (bars closed before entry only)."""
    c = {}
    for tf, sec, name in [(mt5.TIMEFRAME_M15, 900, "m15"), (mt5.TIMEFRAME_H1, 3600, "h1")]:
        b = [x for x in rates(sym, tf, t_open - sec * 120, t_open) if x["t"] + sec <= t_open]
        if len(b) < 55: continue
        cl = [x["close"] for x in b]
        e20, e50 = ema(cl, 20)[-1], ema(cl, 50)[-1]
        trend = 1 if (cl[-1] > e20 > e50) else -1 if (cl[-1] < e20 < e50) else 0
        hi20, lo20 = max(x["high"] for x in b[-20:]), min(x["low"] for x in b[-20:])
        c[name] = dict(trend=trend, with_trend=None if trend == 0 else trend == side, atr=atr(b), rsi=rsi(cl),
                       ema20=e20, ema50=e50, pos_in_range=None if hi20 == lo20 else (cl[-1] - lo20) / (hi20 - lo20))
    return c


def build_positions(acc, deals, orders_by_pos, infos):
    by_pos = {}
    for d in deals:
        if d.type not in (0, 1) or d.position_id == 0: continue
        by_pos.setdefault(d.position_id, []).append(d)
    out = []
    for pid, ds in by_pos.items():
        ds.sort(key=lambda d: (d.time_msc, d.ticket))
        ins = [d for d in ds if d.entry in (0, 2)]
        outs = [d for d in ds if d.entry in (1, 2, 3)]
        if not ins or not outs: continue                      # still open, or history cut
        sym = ins[0].symbol; side = 1 if ins[0].type == 0 else -1
        vol_in = sum(d.volume for d in ins)
        p_in = sum(d.price * d.volume for d in ins) / vol_in
        vol_out = sum(d.volume for d in outs) or vol_in
        p_out = sum(d.price * d.volume for d in outs) / vol_out
        gross = sum(d.profit for d in ds); swap = sum(d.swap for d in ds)
        comm = sum(d.commission for d in ds) + sum(getattr(d, "fee", 0.0) for d in ds)
        if abs(vol_out - vol_in) > 1e-9 and ds[-1].entry != 1: continue  # partially closed, still open
        sl = tp = 0.0
        for o in sorted(orders_by_pos.get(pid, []), key=lambda o: o.time_setup):
            if o.sl and not sl: sl = o.sl
            if o.tp and not tp: tp = o.tp
        info = infos.get(sym)
        k = gross / ((p_out - p_in) * side) if abs(p_out - p_in) > 1e-9 and gross else (
            (info.trade_contract_size if info else 100) * vol_in)  # money per 1.0 of price
        if k <= 0: k = (info.trade_contract_size if info else 100) * vol_in
        last = outs[-1]
        out.append(dict(account=acc, id=int(pid), symbol=sym, side="BUY" if side == 1 else "SELL", dir=side,
                        lots=round(vol_in, 2), open_time=int(ins[0].time), close_time=int(last.time),
                        open_price=p_in, close_price=p_out, sl=sl or None, tp=tp or None,
                        profit=round(gross, 2), swap=round(swap, 2), commission=round(comm, 2),
                        net=round(gross + swap + comm, 2), k=k, magic=int(ins[0].magic),
                        comment_in=ins[0].comment, comment_out=last.comment,
                        open_reason=REASON.get(ins[0].reason, str(ins[0].reason)),
                        close_reason=REASON.get(last.reason, str(last.reason)), partial_exits=len(outs),
                        digits=info.digits if info else 2))
    return out


def enrich(p):
    t0, t1 = p["open_time"], p["close_time"]
    dur = max(t1 - t0, 60)
    i0 = next((i for i, (a, b, c) in enumerate(TFS) if (dur * 2.0) / b <= 320), len(TFS) - 1)
    bars = []
    for tf, sec, name in TFS[i0:]:                       # M1 history may be missing far back: try bigger frames
        pad = max(int(dur * 0.6), sec * 30)
        bars = rates(p["symbol"], tf, t0 - pad, t1 + max(int(dur * 0.4), sec * 15))
        if len(bars) >= 10: break
    nd = p["digits"]
    bars = [dict(t=b["t"], open=round(b["open"], nd), high=round(b["high"], nd), low=round(b["low"], nd),
                 close=round(b["close"], nd)) for b in bars]
    inside = [b for b in bars if b["t"] + sec > t0 and b["t"] <= t1] or bars
    e, d = p["open_price"], p["dir"]
    if inside:
        hi, lo = max(b["high"] for b in inside), min(b["low"] for b in inside)
        mfe = (hi - e) if d == 1 else (e - lo); mae = (e - lo) if d == 1 else (hi - e)
        # when was the best point reached
        best = max(inside, key=lambda b: b["high"] if d == 1 else -b["low"])
        p["mfe_time"] = best["t"]
    else:
        mfe = mae = 0.0
    p["mfe_px"], p["mae_px"] = max(mfe, 0.0), max(mae, 0.0)
    p["mfe_usd"], p["mae_usd"] = round(p["mfe_px"] * p["k"], 2), round(p["mae_px"] * p["k"], 2)
    if p["sl"]:
        risk_px = abs(e - p["sl"]); p["risk_px"] = risk_px; p["risk_usd"] = round(risk_px * p["k"], 2)
        p["r"] = round(p["net"] / p["risk_usd"], 2) if p["risk_usd"] > 0 else None
    p["bars"], p["bars_tf"] = [[b["t"], b["open"], b["high"], b["low"], b["close"]] for b in bars], name
    p["ctx"] = context(p["symbol"], t0, d)
    return p


def connect():
    if not mt5.initialize(path=TERMINAL, timeout=60000):
        raise RuntimeError(f"could not start/attach MT5 terminal: {mt5.last_error()}")


def export_account(login, e):
    """Log in (reconnecting once if the terminal dropped), read the history and build the trades. Raises on failure."""
    for attempt in range(3):
        a = mt5.account_info()
        if a and a.login == login: break
        kw = {"password": e["PASSWORD"]} if e.get("PASSWORD") else {}
        if mt5.login(login, server=e.get("SERVER", ""), timeout=60000, **kw):
            time.sleep(3); continue
        err = mt5.last_error()
        if err[0] in (-10001, -10004, -10005) and attempt < 2:     # IPC lost / no connection / timeout: restart the link
            log(f"[{login}] terminal link lost {err}, reconnecting"); mt5.shutdown(); time.sleep(5); connect(); time.sleep(5)
            continue
        raise RuntimeError(f"login failed: {err}")
    a = mt5.account_info()
    if not a or a.login != login: raise RuntimeError("login failed after retries")
    deals = list(mt5.history_deals_get(dt.datetime(2010, 1, 1), dt.datetime.now() + dt.timedelta(days=2)) or [])
    orders = list(mt5.history_orders_get(dt.datetime(2010, 1, 1), dt.datetime.now() + dt.timedelta(days=2)) or [])
    obp = {}
    for o in orders: obp.setdefault(o.position_id, []).append(o)
    syms = {d.symbol for d in deals if d.symbol}
    for s_ in syms: mt5.symbol_select(s_, True)
    infos = {s_: mt5.symbol_info(s_) for s_ in syms}
    ps = build_positions(login, deals, obp, infos)
    log(f"[{login}] {a.server} {'DEMO' if a.trade_mode == 0 else 'REAL'}: {len(deals)} deals -> {len(ps)} closed trades")
    for i, p in enumerate(ps):
        enrich(p)
        if i % 250 == 249: log(f"   ...{i + 1}/{len(ps)}")
    if mt5.account_info() is None: raise RuntimeError("terminal link lost while reading history")
    ops = [dict(account=login, time=int(d.time), amount=d.profit, comment=d.comment) for d in deals if d.type == 2]
    acc = dict(login=login, server=a.server, name=a.name, currency=a.currency, leverage=a.leverage,
               real=a.trade_mode != 0, balance=a.balance, equity=a.equity, company=a.company)
    return acc, ps, ops


def main():
    connect()
    start = mt5.account_info(); start_login = start.login if start else None
    accounts, positions, balance_ops = [], [], []
    files = sorted(glob.glob(os.path.join(ACC_DIR, "*.env"))) if ACC_DIR else []
    envs = [read_env(f) for f in files] or [dict(LOGIN=str(start_login or 0))]   # no files: current account only
    if not files: log("no account files - exporting the account the terminal is logged into")
    cache_dir = OUT.parent / "cache"; cache_dir.mkdir(parents=True, exist_ok=True)
    for e in envs:
        login = int(e.get("LOGIN", "0") or 0)
        if not login or (ONLY and str(login) not in ONLY): continue
        cache = cache_dir / f"{login}.json.gz"
        try:
            acc, ps, ops = export_account(login, e)
            with gzip.open(cache, "wt", encoding="utf-8") as fh: json.dump(dict(account=acc, trades=ps, ops=ops), fh)
        except Exception as ex:
            if not cache.exists(): log(f"[{login}] {ex} - skipped, no earlier data"); continue
            with gzip.open(cache, "rt", encoding="utf-8") as fh: c = json.load(fh)
            acc, ps, ops = c["account"], c["trades"], c["ops"]
            acc["stale"] = True
            log(f"[{login}] {ex} - kept {len(ps)} trades from the last successful update")
        accounts.append(acc); positions += ps; balance_ops += ops
    if start_login and (mt5.account_info() is None or mt5.account_info().login != start_login):
        e = next((x for x in envs if x.get("LOGIN") == str(start_login)), {})
        kw = {"password": e["PASSWORD"]} if e.get("PASSWORD") else {}
        try: mt5.login(start_login, server=e.get("SERVER", ""), **kw)  # put the terminal back where it was
        except Exception: pass
    mt5.shutdown()
    positions.sort(key=lambda p: p["close_time"])
    OUT.parent.mkdir(exist_ok=True)
    bars_dir = OUT.parent / "bars"; bars_dir.mkdir(exist_ok=True)
    for old in bars_dir.glob("*.js"): old.unlink()
    CH = 150                                               # price bars go in chunk files, loaded only when a trade is opened
    for i in range(0, len(positions), CH):
        chunk = {}
        for j, p in enumerate(positions[i:i + CH], start=i):
            chunk[j] = p.pop("bars"); p["chunk"] = i // CH
        (bars_dir / f"c{i // CH}.js").write_text(f"window.JBARS_add({i // CH}," + json.dumps(chunk, separators=(",", ":")) + ");\n")
    for p in positions:
        for kk in ("open_price", "close_price", "mfe_px", "mae_px", "risk_px", "k"):
            if p.get(kk) is not None: p[kk] = round(p[kk], 6)
        for c in p["ctx"].values():
            for kk, v in list(c.items()):
                if isinstance(v, float): c[kk] = round(v, 5)
    names = json.loads(NAMES.read_text()) if NAMES.exists() else {}
    data = dict(generated=int(time.time()), accounts=accounts, trades=positions, balance_ops=balance_ops, magic_names=names)
    OUT.write_text("window.JOURNAL = " + json.dumps(data, separators=(",", ":")) + ";\n", encoding="utf-8")
    log(f"wrote {OUT} - {len(positions)} trades from {len(accounts)} accounts")


if __name__ == "__main__":
    main()
