"""Builds demo/journal.js with made-up trades on a random-walk price, so the journal can be tried without MT5.
Plain Python 3, no packages:  python3 make_demo_data.py   then open index.html?demo
"""
import json, math, random, time
from pathlib import Path

random.seed(7)
HERE = Path(__file__).resolve().parent
OUT = HERE / "demo"; (OUT / "bars").mkdir(parents=True, exist_ok=True)
for f in (OUT / "bars").glob("*.js"): f.unlink()

DAYS, START = 45, int(time.time()) // 86400 * 86400 - 45 * 86400
price, t, bars = 2400.0, START, []                       # one M1 series for "XAUUSD"
while t < START + DAYS * 86400:
    if time.gmtime(t).tm_wday < 5:
        vol = 0.35 * (1.8 if 12 <= time.gmtime(t).tm_hour < 17 else 1.0)
        o = price; c = o + random.gauss(0.002, vol)
        h = max(o, c) + abs(random.gauss(0, vol * 0.6)); l = min(o, c) - abs(random.gauss(0, vol * 0.6))
        bars.append([t, round(o, 2), round(h, 2), round(l, 2), round(c, 2)]); price = c
    t += 60
idx = {b[0]: i for i, b in enumerate(bars)}


def ema(xs, n):
    k, e, out = 2 / (n + 1), None, []
    for x in xs: e = x if e is None else x * k + e * (1 - k); out.append(e)
    return out


def ctx(i, step):
    sub = bars[max(0, i - step * 120):i:step]
    if len(sub) < 55: return None
    cl = [b[4] for b in sub]; e20, e50 = ema(cl, 20)[-1], ema(cl, 50)[-1]
    tr = 1 if cl[-1] > e20 > e50 else -1 if cl[-1] < e20 < e50 else 0
    rng = [max(b[2] for b in bars[j:j + step]) - min(b[3] for b in bars[j:j + step]) for j in range(i - step * 14, i, step)]
    g = [max(cl[j] - cl[j - 1], 0) for j in range(-14, 0)]; ls = [max(cl[j - 1] - cl[j], 0) for j in range(-14, 0)]
    rsi = 100 - 100 / (1 + (sum(g) / (sum(ls) or 1e-9)))
    hi, lo = max(b[2] for b in bars[i - step * 20:i]), min(b[3] for b in bars[i - step * 20:i])
    return dict(trend=tr, atr=sum(rng) / len(rng), rsi=rsi, ema20=e20, ema50=e50, pos_in_range=(cl[-1] - lo) / ((hi - lo) or 1))


trades, i, balance = [], 6000, 1000.0
while i < len(bars) - 600 and len(trades) < 700:
    i += random.randint(5, 140)
    side = random.choice([1, -1]); lots = random.choice([0.01, 0.02, 0.05, 0.1, 0.1, 0.2, 0.5])
    src = random.choices(["bot/EA", "mobile", "manual"], [5, 3, 2])[0]
    sl_d = random.choice([None, 1.5, 2.5, 4.0, 6.0]) if src != "bot/EA" else random.choice([2.5, 4.0])
    tp_d = (sl_d or 3) * random.choice([1.0, 1.5, 2.0]) if random.random() < 0.8 else None
    e = bars[i][4]; sl = e - side * sl_d if sl_d else None; tp = e + side * tp_d if tp_d else None
    j, reason, x = i, "manual", None
    limit = i + random.randint(2, 400)
    while j < min(limit, len(bars) - 1):
        j += 1; b = bars[j]
        if sl and ((side == 1 and b[3] <= sl) or (side == -1 and b[2] >= sl)): x, reason = sl, "stop loss"; break
        if tp and ((side == 1 and b[2] >= tp) or (side == -1 and b[3] <= tp)): x, reason = tp, "take profit"; break
    if x is None: x = bars[j][4]; reason = {"bot/EA": "bot/EA", "mobile": "mobile", "manual": "manual"}[src]
    k = 100 * lots; net = round((x - e) * side * k, 2)
    inside = bars[i:j + 1]
    mfe = max((b[2] - e) if side == 1 else (e - b[3]) for b in inside); mae = max((e - b[3]) if side == 1 else (b[2] - e) for b in inside)
    best = max(inside, key=lambda b: b[2] if side == 1 else -b[3])
    c15, c60 = ctx(i, 15), ctx(i, 60)
    for c in (c15, c60):
        if c: c["with_trend"] = None if c["trend"] == 0 else c["trend"] == side
    pad = max((j - i) * 6 // 10, 30)
    t_ = dict(account=10001, id=500000 + len(trades), symbol="XAUUSD", side="BUY" if side == 1 else "SELL", dir=side, lots=lots,
              open_time=bars[i][0] + random.randint(0, 50), close_time=bars[j][0] + random.randint(0, 50), open_price=e, close_price=round(x, 2),
              sl=round(sl, 2) if sl else None, tp=round(tp, 2) if tp else None, profit=net, swap=0.0, commission=round(-0.07 * lots * 10, 2),
              net=round(net - 0.07 * lots * 10, 2), k=k, magic=777 if src == "bot/EA" else 0, comment_in="demo", comment_out="",
              open_reason=src, close_reason=reason, partial_exits=1, digits=2, mfe_px=max(mfe, 0), mae_px=max(mae, 0),
              mfe_usd=round(max(mfe, 0) * k, 2), mae_usd=round(max(mae, 0) * k, 2), mfe_time=best[0], bars_tf="M1",
              ctx={kk: v for kk, v in (("m15", c15), ("h1", c60)) if v})
    if sl:
        t_["risk_px"] = abs(e - sl); t_["risk_usd"] = round(t_["risk_px"] * k, 2); t_["r"] = round(t_["net"] / t_["risk_usd"], 2)
    t_["bars"] = bars[max(0, i - pad):min(len(bars), j + pad // 2 + 15)]
    trades.append(t_); i = j

trades.sort(key=lambda p: p["close_time"])
for n in range(0, len(trades), 150):
    chunk = {}
    for m, p in enumerate(trades[n:n + 150], start=n): chunk[m] = p.pop("bars"); p["chunk"] = n // 150
    (OUT / "bars" / f"c{n // 150}.js").write_text(f"window.JBARS_add({n // 150}," + json.dumps(chunk, separators=(",", ":")) + ");\n")
data = dict(generated=int(time.time()), magic_names={"777": "Demo EA"},
            accounts=[dict(login=10001, server="Demo-Server", name="Demo account", currency="USD", leverage=500, real=False,
                           balance=1000 + sum(p["net"] for p in trades), equity=0, company="Demo")],
            trades=trades, balance_ops=[dict(account=10001, time=START, amount=1000.0, comment="demo deposit")])
(OUT / "journal.js").write_text("window.JOURNAL = " + json.dumps(data, separators=(",", ":")) + ";\n")
print(f"demo: {len(trades)} trades -> {OUT}")
