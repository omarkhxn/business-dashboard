"""Every number on the dashboard is worked out again here with plain Python over the raw file, no pandas."""
import csv
import itertools
import random
import statistics as py
import sys
from collections import defaultdict
from pathlib import Path

import pandas as pd
import pytest

HERE = Path(__file__).parent.parent
sys.path.insert(0, str(HERE))
import dashboard as d  # noqa: E402

FILE = HERE / "examples/shop_sales.csv"
RAW = list(csv.DictReader(open(FILE, encoding="utf-8")))
DF = d.read_file(FILE.read_bytes(), "x.csv")
DF.attrs["signs"].update({"Total": "£", "Unit Price": "£"})
S = d.suggest(DF)


def add(key, rows=RAW):
    out = defaultdict(float)
    for r in rows:
        out[key(r)] += float(r["Total"])
    return dict(out)


def money(n):
    return f"£{n:,.0f}" if abs(n - round(n)) < .005 else f"£{n:,.2f}"


def test_columns_are_picked_sensibly():
    assert (S.date, S.value, S.sure) == ("Date", "Total", True) and S.groups[0] == "Product" and "Order ID" not in S.groups


def test_facts_and_suggestions():
    m, p, total = add(lambda r: r["Date"][:7]), add(lambda r: r["Product"]), sum(float(r["Total"]) for r in RAW)
    name = lambda k: f"{d.MONTHS[int(k[5:]) - 1].title()} {k[:4]}"      # noqa: E731
    best, worst, top, low = max(m, key=m.get), min(m, key=m.get), max(p, key=p.get), min(p, key=p.get)
    f = " ".join(d.facts(DF, S))
    assert f"By Date, the highest month was {name(best)} ({money(m[best])}). The lowest was {name(worst)} ({money(m[worst])})." in f
    t = " ".join(a for a, _ in d.suggestions(DF, S))
    assert f"{top} is {100 * p[top] / total:.0f}%" in t and f"{low} is the smallest product, at {money(p[low])}" in t and "because" not in t
    assert f"{name(worst)} was the lowest month, {100 * (1 - m[worst] / (sum(m.values()) / len(m))):.0f}% below" in t
    assert b"What to work on" in d.report(DF, S)


def test_quick_questions():
    q = dict(d.quick(DF, S))
    p = sorted(add(lambda r: r["Product"]).items(), key=lambda x: -x[1])
    m, total = add(lambda r: r["Date"][:7]), sum(float(r["Total"]) for r in RAW)
    assert q["What are the top 3 for product?"].startswith("; ".join(f"{k}: {money(v)}" for k, v in p[:3]))
    assert q[f"How do {p[0][0]} and {p[1][0]} compare?"].endswith(f"{p[0][0]} is ahead by {money(p[0][1] - p[1][1])}.")
    assert q[f"What share is {p[0][0]}?"].startswith(f"{100 * p[0][1] / total:.0f}% of all Total")
    assert f"down {100 * (1 - m['2026-11'] / m['2026-10']):.0f}% on October 2026" in q["Is it going up or down?"]
    assert q["Which month had the most Total?"].startswith("October 2026, with £650.")


def test_statistics_match_pythons_own():
    x = [float(r["Total"]) for r in RAW]
    got = d.stats(DF, "Total")
    assert got["Average"] == pytest.approx(py.mean(x)) and got["Middle (median)"] == pytest.approx(py.median(x))
    assert got["Usual spread (standard deviation)"] == pytest.approx(py.stdev(x)) and (got["Lowest"], got["Highest"]) == (min(x), max(x))
    r, words = d.related(DF, "Quantity", "Total")
    assert r == pytest.approx(py.correlation([float(q["Quantity"]) for q in RAW], x)) and "doesn't prove" in words


FNS = {"Add up": sum, "Average": lambda v: sum(v) / len(v), "Highest": max, "Lowest": min}


def check(df, s, raw, do, col, by, where, months, datecol):
    """One question from the lists against plain Python. Returns how many numbers were compared."""
    title, got = d.pick(df, s, do, col, by, where, months)
    mon = lambda r: f"{d.MONTHS[int(r[datecol][5:7]) - 1].title()} {r[datecol][:4]}"      # noqa: E731
    rows = [r for r in raw if all(not v or r[c] in v for c, v in (where or {}).items()) and (not months or mon(r) in months)]
    groups = defaultdict(list)
    for r in rows:
        groups[None if not by else mon(r) if by == "Month" else r[by]].append(r)
    if not by:
        groups.setdefault(None, [])
    assert len(got) == len(groups), title
    # one answer is a part of everything (in those months, if a limit is set too); a list is parts of the rows picked, adding to 100%
    limited = any((where or {}).values())
    base = rows if by else [r for r in raw if not limited or not months or mon(r) in months]
    whole = sum(float(r[col]) for r in base)
    for _, row in got.iterrows():
        rs = groups[row[by] if by else None]
        v = [float(r[col]) for r in rs]
        want = len(rs) if do == "Count the rows" else len(set(v)) if do.startswith("Count how") else (100 * sum(v) / whole if v and whole > 0 else None) if do.startswith("Share") else FNS[do](v) if v else None
        assert (want is None and pd.isna(row["Number"])) or row["Number"] == pytest.approx(want), (title, row.to_dict(), want)
    return len(got)


def test_every_list_question_on_the_shop():
    n = 0
    for do, col, by, store, months in itertools.product(d.DO, ("Total", "Quantity"), (None, "Month", "Product", "Payment"), (None, ["London"], ["London", "Online"]), (None, ["March 2026", "May 2026"])):
        n += check(DF, S, RAW, do, col, by, {"Store": store} if store else None, months, "Date")
    assert n > 1000


def test_list_questions_on_thirty_made_up_tables():
    """Clinics, staff, events, web pages ... random columns and random numbers, thousands of answers."""
    rnd, n = random.Random(22), 0
    kinds = [("Clinic", ["Leeds", "York", "Hull"]), ("Page", ["Home", "Blog", "Pricing"]), ("Team", ["Ops", "IT", "Sales"]), ("Type", ["VIP", "Free"]), ("Status", ["Won", "Lost", "Open"])]
    for _ in range(30):
        gs = rnd.sample(kinds, 2)
        val = rnd.choice(["Fee", "Views", "Hours", "Donation", "Deal Value", "Rating"])
        raw = [{"When": f"2026-{rnd.randint(1, 6):02}-{rnd.randint(1, 28):02}", **{g: rnd.choice(v) for g, v in gs}, val: f"{rnd.choice([rnd.randint(1, 90), round(rnd.random() * 50, 2)])}"} for _ in range(rnd.randint(15, 80))]
        text = ",".join(raw[0]) + "\n" + "\n".join(",".join(r.values()) for r in raw)
        df = d.read_file(text.encode(), "x.csv")
        s = d.suggest(df)
        for do, by, some, months in itertools.product(d.DO, (None, "Month", gs[0][0]), (None, gs[1][1][:1]), (None, ["February 2026"])):
            n += check(df, s, raw, do, val, by, {gs[1][0]: some} if some else None, months, "When")
        d.report(df, s), d.quick(df, s)
    assert n > 3000


def test_text_from_the_file_cannot_run_as_code_in_the_report():
    df = pd.DataFrame({"Shop": ["<script>x</script>", "B"], "Total": [5, 1]})
    assert b"<script>" not in d.report(df, d.suggest(df), "<b>hi")
