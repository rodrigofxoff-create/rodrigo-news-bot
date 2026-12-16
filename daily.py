# Daily zones: every weekday at 5 PM New York time (the forex daily close),
# posts a summary and the zones to watch for gold, EURUSD, GBPUSD, NAS100 and
# US30, with one chart per market.
import io, json, os, sys
from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Rectangle
import requests

TZ = ZoneInfo("America/New_York")
STATE = os.path.join(os.path.dirname(os.path.abspath(__file__)), "daily-state.json")
WEBHOOK = os.environ.get("DAILY_WEBHOOK")
DRY = os.environ.get("DRY_RUN") == "1"
FORCE = os.environ.get("FORCE") == "1"
UA = {"User-Agent": "Mozilla/5.0 (rodrigo.trades daily zones)"}

# Gold and US30 futures are shifted onto the spot / cash price so the levels
# match a broker's CFD chart ("cash" is the Yahoo symbol, or "gold-api" for spot
# gold). NAS100 stays on the futures price.
MARKETS = [
    {"key": "xau", "name": "Gold (XAUUSD)", "emoji": "🟡", "symbol": "GC=F", "cash": "gold-api", "dp": 2},
    {"key": "eur", "name": "EURUSD", "emoji": "🇪🇺", "symbol": "EURUSD=X", "cash": None, "dp": 5},
    {"key": "gbp", "name": "GBPUSD", "emoji": "🇬🇧", "symbol": "GBPUSD=X", "cash": None, "dp": 5},
    {"key": "nas", "name": "NAS100 (NQ futures)", "emoji": "💻", "symbol": "NQ=F", "cash": None, "dp": 2, "tick": 0.25},
    {"key": "us30", "name": "US30", "emoji": "🏛️", "symbol": "YM=F", "cash": "^DJI", "dp": 0},
]

BG, FG, MUTED, GRID = "#0f1117", "#e6e8ee", "#8a90a2", "#1c2030"
UP, DOWN, RES, SUP = "#2ecc71", "#e5484d", "#e5484d", "#2ecc71"


def yahoo(symbol, interval, rng):
    r = requests.get(f"https://query1.finance.yahoo.com/v8/finance/chart/{symbol}",
                     params={"interval": interval, "range": rng}, headers=UA, timeout=20)
    r.raise_for_status()
    res = r.json()["chart"]["result"][0]
    q = res["indicators"]["quote"][0]
    bars = [{"t": datetime.fromtimestamp(t, TZ), "o": o, "h": h, "l": l, "c": c}
            for t, o, h, l, c in zip(res["timestamp"], q["open"], q["high"], q["low"], q["close"])
            if None not in (o, h, l, c)]
    return bars, res["meta"]


def basis(m, hourly):
    """Difference between the spot/cash price and the futures price."""
    if not m["cash"]:
        return 0.0
    if m["cash"] == "gold-api":
        spot = requests.get("https://api.gold-api.com/price/XAU", headers=UA, timeout=20).json()["price"]
        return spot - hourly[-1]["c"]
    _, meta = yahoo(m["cash"], "1d", "5d")
    when = datetime.fromtimestamp(meta["regularMarketTime"], TZ)
    fut = [b for b in hourly if b["t"] <= when][-1]
    return meta["regularMarketPrice"] - fut["c"]


def session(t):
    # A trading day runs from 5 PM to 5 PM New York time.
    return (t - timedelta(hours=17)).date() + timedelta(days=1)


def group(bars, key):
    days = {}
    for b in bars:
        d = days.setdefault(key(b["t"]), {"o": b["o"], "h": b["h"], "l": b["l"], "c": b["c"], "t": b["t"]})
        d["h"], d["l"], d["c"] = max(d["h"], b["h"]), min(d["l"], b["l"]), b["c"]
    return [days[k] for k in sorted(days)]


def ema(values, n):
    k, out = 2 / (n + 1), values[0]
    for v in values[1:]:
        out = v * k + out * (1 - k)
    return out


def zones(hourly, atr, price):
    """Supply and demand zones from 1H swing highs / lows, merged when they overlap."""
    raw = []
    for i in range(3, len(hourly) - 3):
        b, near = hourly[i], hourly[i - 3:i] + hourly[i + 1:i + 4]
        if b["h"] >= max(x["h"] for x in near):
            raw.append([max(b["o"], b["c"]), b["h"], "res"])
        if b["l"] <= min(x["l"] for x in near):
            raw.append([b["l"], min(b["o"], b["c"]), "sup"])
    lo_w, hi_w = atr * 0.08, atr * 0.3
    for z in raw:
        mid = (z[0] + z[1]) / 2
        w = min(max(z[1] - z[0], lo_w), hi_w) / 2
        z[0], z[1] = mid - w, mid + w
    raw.sort(key=lambda z: z[0])
    merged = []
    for z in raw:
        if merged and z[0] <= merged[-1][1] + atr * 0.05 and max(z[1], merged[-1][1]) - merged[-1][0] <= atr * 0.35:
            merged[-1][1] = max(merged[-1][1], z[1])
            merged[-1][3] += 1
        elif merged and z[0] <= merged[-1][1]:
            merged[-1][3] += 1  # too wide to merge: count it as a touch of the zone it overlaps
        else:
            merged.append([z[0], z[1], z[2], 1])
    def pick(zs):
        out = []
        for z in zs:
            if not out or min(abs(z[0] - out[-1][1]), abs(out[-1][0] - z[1])) >= atr * 0.25:
                out.append(z)
        return out[:2]
    return pick([z for z in merged if z[0] > price]), pick([z for z in merged if z[1] < price][::-1])


def fmt(v, dp):
    return f"{v:,.{dp}f}"


def analyse(m):
    hourly, _ = yahoo(m["symbol"], "1h", "1mo")
    daily_raw, _ = yahoo(m["symbol"], "1h", "6mo")
    shift = basis(m, hourly)
    for b in hourly + daily_raw:
        for k in "ohlc":
            b[k] += shift

    days = group(daily_raw, lambda t: session(t))
    today, prev = days[-1], days[-2]
    trs = [max(d["h"] - d["l"], abs(d["h"] - p["c"]), abs(d["l"] - p["c"])) for p, d in zip(days[-15:-1], days[-14:])]
    atr = sum(trs) / len(trs)
    closes = [d["c"] for d in days]
    e20, e50 = ema(closes, 20), ema(closes, 50)
    price = today["c"]

    day = session(today["t"])
    week = [b for b in hourly if session(b["t"]) >= day - timedelta(days=day.weekday())]
    wk_h, wk_l = max(b["h"] for b in week), min(b["l"] for b in week)

    recent = [b for b in hourly if session(b["t"]) >= session(days[-20]["t"])] if len(days) >= 20 else hourly
    above, below = zones(recent, atr, price)
    if m.get("tick"):  # show zones on real price ticks (0.25 for NQ)
        for zz in above + below:
            zz[0], zz[1] = (round(v / m["tick"]) * m["tick"] for v in zz[:2])

    change = (price / prev["c"] - 1) * 100
    rng = today["h"] - today["l"]
    pos = (price - today["l"]) / rng if rng else 0.5
    where = "near the high" if pos >= 0.75 else "near the low" if pos <= 0.25 else "mid-range"
    size = "big day" if rng > atr * 1.3 else "quiet day" if rng < atr * 0.7 else "normal range"
    if price > e20 > e50:
        bias = "Bullish 🟢 (above the 20 & 50 day EMAs)"
    elif price < e20 < e50:
        bias = "Bearish 🔴 (below the 20 & 50 day EMAs)"
    else:
        bias = "Mixed 🟡 (between the 20 & 50 day EMAs)"

    dp = m["dp"]
    z = lambda zs: " · ".join(f"{fmt(a, dp)} – {fmt(b, dp)}" + (" ⭐" if n > 1 else "") for a, b, _, n in zs) or "none nearby"
    text = "\n".join([
        f"**{fmt(price, dp)}** ({change:+.2f}%) · closed {where} · {size}",
        f"**Bias:** {bias}",
        f"🔴 **Resistance:** {z(above)}",
        f"🟢 **Support:** {z(below)}",
        f"📍 **Today H / L:** {fmt(today['h'], dp)} / {fmt(today['l'], dp)} · **Week H / L:** {fmt(wk_h, dp)} / {fmt(wk_l, dp)}",
    ])
    chart = draw(m, [b for b in hourly if session(b["t"]) >= session(days[-5]["t"])] if len(days) >= 5 else hourly,
                 above, below, today, prev)
    return text, chart


def draw(m, bars, above, below, today, prev):
    fig, ax = plt.subplots(figsize=(12, 6), dpi=110)
    fig.patch.set_facecolor(BG)
    ax.set_facecolor(BG)
    w = 0.6
    for i, b in enumerate(bars):
        col = UP if b["c"] >= b["o"] else DOWN
        ax.vlines(i, b["l"], b["h"], color=col, linewidth=1)
        ax.add_patch(Rectangle((i - w / 2, min(b["o"], b["c"])), w, max(abs(b["c"] - b["o"]), 1e-9),
                               facecolor=col, edgecolor=col))
    n = len(bars)
    for zs, col, label in ((above, RES, "Resistance"), (below, SUP, "Support")):
        for a, b2, _, _ in zs:
            ax.add_patch(Rectangle((-0.5, a), n + 24, b2 - a, facecolor=col, alpha=0.18, edgecolor=col, linewidth=0.8))
            ax.text(n + 23, (a + b2) / 2, f"{label}\n{fmt(a, m['dp'])}–{fmt(b2, m['dp'])}", color=col,
                    fontsize=8.5, va="center", ha="right", linespacing=1.3)
    for lvl, label in ((today["h"], "Today high"), (today["l"], "Today low")):
        ax.axhline(lvl, color=MUTED, linestyle="--", linewidth=0.8)
        ax.text(n, lvl, f" {label} {fmt(lvl, m['dp'])}", color=MUTED, fontsize=8, va="bottom")
    # Day separators at 5 PM New York.
    for i in range(1, n):
        if session(bars[i]["t"]) != session(bars[i - 1]["t"]):
            ax.axvline(i - 0.5, color=GRID, linewidth=1)
            ax.text(i, ax.get_ylim()[0], session(bars[i]["t"]).strftime(" %a"), color=MUTED, fontsize=8, va="bottom")
    lows = [b["l"] for b in bars] + [z[0] for z in below]
    highs = [b["h"] for b in bars] + [z[1] for z in above]
    pad = (max(highs) - min(lows)) * 0.05
    ax.set_ylim(min(lows) - pad, max(highs) + pad)
    ax.set_xlim(-1, n + 24)
    ax.set_xticks([])
    ax.tick_params(colors=MUTED, labelsize=9)
    ax.yaxis.tick_right()
    ax.grid(axis="y", color=GRID, linewidth=0.6)
    for s in ax.spines.values():
        s.set_visible(False)
    ax.set_title(f"{m['name']} · 1H · zones to watch · {datetime.now(TZ):%a %b %d}", color=FG, fontsize=13, loc="left")
    fig.text(0.99, 0.01, "rodrigo.trades", color=MUTED, fontsize=9, ha="right", alpha=0.6)
    buf = io.BytesIO()
    fig.savefig(buf, format="png", facecolor=BG, bbox_inches="tight")
    plt.close(fig)
    return buf.getvalue()


def main():
    if not WEBHOOK and not DRY:
        sys.exit("DAILY_WEBHOOK is not set")
    now = datetime.now(TZ)
    today = now.strftime("%Y-%m-%d")
    state = json.load(open(STATE)) if os.path.exists(STATE) else {}
    if not FORCE:
        if now.weekday() > 4 or now.hour < 17:
            return print("not a weekday after 5 PM ET, skipping")
        if state.get("lastPosted") == today:
            return print("already posted today")

    embeds, files = [], {}
    for i, m in enumerate(MARKETS):
        try:
            text, chart = analyse(m)
        except Exception as e:
            print(f"{m['name']} failed: {e}", file=sys.stderr)
            continue
        files[f"files[{i}]"] = (f"{m['key']}.png", chart, "image/png")
        embeds.append({"title": f"{m['emoji']} {m['name']}", "description": text, "color": 0x1F4FF5,
                       "image": {"url": f"attachment://{m['key']}.png"}})
    if not embeds:
        sys.exit("no market data")
    embeds[-1]["footer"] = {"text": "Zones from 1H swing highs / lows · ⭐ = tested more than once · "
                                    "Levels may differ slightly from your broker · Not financial advice"}
    body = {"username": "rodrigo.trades Zones",
            "content": f"## 🎯 Zones to watch · {now:%A %b %d}\nDaily close recap. Plan your trades around these levels for tomorrow.",
            "embeds": embeds}

    if DRY:
        out = os.environ.get("DRY_OUT", ".")
        for name, data, _ in files.values():
            open(os.path.join(out, name), "wb").write(data)
        print(json.dumps(body, indent=2, ensure_ascii=False))
    else:
        r = requests.post(WEBHOOK, data={"payload_json": json.dumps(body)}, files=files, timeout=60)
        if not r.ok:
            sys.exit(f"Discord {r.status_code} {r.text}")
        json.dump({"lastPosted": today}, open(STATE, "w"))
    print(f"{len(embeds)} markets posted")


main()
