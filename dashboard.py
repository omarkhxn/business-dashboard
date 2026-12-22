"""Business Dashboard: takes a table (sales, bookings, a survey) and turns it into clear facts, charts, simple statistics
and a one page report.

It also answers plain questions ("which month was best?"). The answers are worked out from the file by the rules below.
It never guesses: if it does not understand a question, or a word is not in the file, it says so.
"""
from __future__ import annotations

import html
import re
from collections import Counter
from dataclasses import dataclass, replace
from datetime import date

import pandas as pd

from readers import split_names, BELOW, BESIDE, below, BLANKS, HEAD_SIGNS, currency_column, head_sign, main_table, ID_NAME, NO_HEADINGS, best_spelling, end_notes, is_id, looks_like_code, number, read, read_dates, same_key, sheet_names, tidy_headings, total_rows  # noqa: F401

COUNT = "Number of rows"
ALL = "All of them added together"
COSTS = re.compile(r"cost|spend|spent|expense|expenditure|paid out|money out|outgoing|debit", re.I)
MONTHS = ["january", "february", "march", "april", "may", "june", "july", "august", "september", "october", "november", "december"]
M3 = {m[:3]: i for i, m in enumerate(MONTHS, 1)}


@dataclass
class Setup:
    date: str | None      # the date column, if there is one
    value: str            # the number to add up, for example Total
    groups: list[str]     # columns to split by, for example Product and Store
    sign: str = "£"       # the currency sign, when the number is money
    sign_seen: bool = False
    percent: bool = False
    sure: bool = True     # False when more than one column could be "the" number: then a person has to choose


# ---------------------------------------------------------------- reading

def read_file(data: bytes, name: str, sheet: str | None = None) -> pd.DataFrame:
    """The table, ready to add up. df.attrs["notes"] says everything that was assumed while reading it."""
    raw = tidy_headings(split_names(main_table(read(data, name, sheet))))
    first, notes = raw.attrs.get("first_row", 2), []
    shown = {raw.columns[i]: x for i, x in raw.attrs.get("cell_signs", {}).items() if i < len(raw.columns)}
    if raw.attrs.get("no_headings"):
        notes.append(NO_HEADINGS)
    if raw.attrs.get("beside"):
        notes.append(BESIDE)
    raw = raw.map(lambda x: None if x is None or x is pd.NaT or x != x or isinstance(x, str) and x.strip().lower() in BLANKS else x.strip() if isinstance(x, str) else x)
    raw = raw.astype(object).where(raw.notna(), None)
    raw.index = range(first, first + len(raw))
    if small := below(raw):
        notes.append(f"Row {small[0] + first} to {small[-1] + first} {BELOW}" if len(small) > 1 else f"Row {small[0] + first} {BELOW}")
        raw = raw.drop(index=[raw.index[i] for i in small])
    raw = raw.dropna(how="all")
    if under := end_notes(raw):
        notes.append(f"Row {', '.join(str(raw.index[i]) for i in sorted(under))} looks like a note under the table, so it is not counted.")
        raw = raw.drop(index=[raw.index[i] for i in under])
    sums, unsure = total_rows(raw)
    if unsure:
        notes.append(f"Row {', '.join(str(raw.index[i]) for i in unsure)} says 'total' but doesn't add up to the rows above, so it is counted. If it is a total, delete it first.")
    if sums:
        notes.append(f"Row {', '.join(str(raw.index[i]) for i in sums)} looks like the sheet's own total, so it is not counted.")
        raw = raw.drop(index=[raw.index[i] for i in sums])
    filled = raw.notna().sum(axis=1)
    heads = [r for r in raw.index if filled[r] == 1 and filled.median() >= 3 and isinstance(v := raw.loc[r].dropna().iloc[0], str) and number(v)[0] is None]
    if heads:                                               # "January" on a line of its own
        notes.append(f"Row {', '.join(map(str, heads[:6]))}{' and more' if len(heads) > 6 else ''} is only a heading between the lines, so it is not counted.")
        raw = raw.drop(index=heads)
    before = len(raw.columns), len(raw)
    raw = _months_down(raw, notes)
    turned = "Amount" in raw.columns and (len(raw.columns), len(raw)) != before
    raw = raw.dropna(how="all")
    if raw.empty:
        raise ValueError("This file has headings but no rows.")
    df, signs, skip, percent = pd.DataFrame(index=raw.index), {}, [], []
    for c in raw.columns:
        have = raw[c].dropna()
        vals = list(have)
        if not vals:
            df[c] = raw[c]
            continue
        if re.search(r"hour|duration|worked|length", c, re.I) and sum(_clock(v) is not None for v in vals) >= .8 * len(vals):
            df[c] = pd.Series({r: _clock(v) for r, v in have.items()}, dtype=float).reindex(raw.index)      # 7:30 is seven and a half hours
            notes.append(f"{c} is written like 7:30, so it was read as hours: 7:30 is 7.5.")
            continue
        rate = [re.fullmatch(r"(-?\d+(?:\.\d+)?)\s*%", v) if isinstance(v, str) else None for v in vals]
        if sum(x is not None for x in rate) >= .8 * len(vals) or shown.get(c) == {"%"}:
            df[c] = pd.Series({r: float(x[1]) / 100 if x else v if isinstance(v, (int, float)) else None for r, v, x in zip(have.index, vals, rate)}, dtype=float).reindex(raw.index)
            percent.append(c)
            continue
        nums = [number(v) for v in vals]
        if all(n in (0, 1) for n, _ in nums) and (MUST_BE_YES.search(c) or MUST_BE_NO.search(c)):       # Attended: 1 or 0
            df[c] = raw[c].map(lambda v: None if v is None else "Yes" if number(v)[0] else "No")
            continue
        good = sum(n is not None for n, _ in nums)
        if re.search(r"\byear\b", c, re.I) and all(n is not None and 1900 <= n <= 2100 for n, _ in nums):
            df[c] = raw[c].map(lambda v: None if v is None else str(int(number(v)[0])))      # 2025 is a name for a group, not an amount
            continue
        if good == len(vals) and is_id(c, vals) and not shown.get(c):
            df[c] = raw[c].map(lambda v: None if v is None else str(int(number(v)[0])))        # an invoice number is a name, not an amount
            continue
        if good >= .5 * len(vals) and not looks_like_code(c, vals):
            sign = {x for _, x in nums if x} | (shown.get(c, set()) - {"%"})
            if len(sign) > 1:
                notes.append(f"{c} mixes {' and '.join(sorted(sign))}. Different currencies can't be added together, so it is not used as a number.")
                df[c] = raw[c].astype(str).where(raw[c].notna(), None)
                skip.append(c)
                continue
            if sign:
                signs[c] = sign.pop()
            elif head_sign(c):
                signs[c] = head_sign(c)
            if good < len(vals):
                bad = [r for r, (n, _) in zip(have.index, nums) if n is None]
                notes.append(f"{c}: {len(bad)} value{'s are' if len(bad) > 1 else ' is'} not a number, like '{have[bad[0]]}' (row {', '.join(map(str, bad[:5]))}{' and more' if len(bad) > 5 else ''}). {'They are' if len(bad) > 1 else 'It is'} not counted.")
            if all(isinstance(v, str) and re.fullmatch(r"\D*\d{1,3}\.\d{3}\D*", v) for v in vals):
                notes.append(f"{c} is written like {vals[0]}. That was read as {nums[0][0]:g}. If it means thousands, fix the file first.")
            df[c] = pd.Series({r: n for r, (n, _) in zip(have.index, nums) if n is not None}, dtype=float).reindex(raw.index)
            continue
        found = read_dates(vals, c)
        ok = sum(x is not None for x in found.values)
        if ok >= .8 * len(vals):
            if found.both:
                notes.append(f"{c} mixes day/month and month/day. The unclear dates were read as day/month (UK).")
            elif found.unclear:
                notes.append(f"{c} could be day/month or month/day. It was read as day/month (UK).")
            elif not found.day_first:
                notes.append(f"{c} is month/day (US style), and was read that way.")
            if ok < len(vals):
                notes.append(f"{c}: {len(vals) - ok} value{'s are' if len(vals) - ok > 1 else ' is'} not a real date, so {'they are' if len(vals) - ok > 1 else 'it is'} left out of anything by month.")
            df[c] = pd.to_datetime(pd.Series(dict(zip(have.index, found.values)), dtype="datetime64[ns]")).reindex(raw.index)
            continue
        # one name for LONDON, london and London
        spell: dict[str, Counter] = {}
        for v in vals:
            if isinstance(v, str):
                spell.setdefault(same_key(v), Counter())[v] += 1
        same = {k: best_spelling(n) for k, n in spell.items()}
        joined = [sorted({" ".join(v.split()) for v in n} - {same[k]}) for k, n in spell.items() if len(n) > 1]
        joined = [f"{' and '.join(v)} as {same[k]}" for (k, n), v in zip([x for x in spell.items() if len(x[1]) > 1], joined) if v]
        if joined:
            notes.append(f"{c}: counted {', '.join(joined[:4])}{' and more' if len(joined) > 4 else ''}.")
        df[c] = [same[same_key(v)] if isinstance(v, str) else None if v is None or v != v else str(v) for v in raw[c]]
    copies = int(df.duplicated().sum())
    if copies and any(df[c].notna().all() and df[c][~df.duplicated()].is_unique and re.search(r"\b(id|ref|reference|no|number|order|invoice|booking|receipt)\b", c, re.I)
                      and not pd.api.types.is_datetime64_any_dtype(df[c]) for c in df.columns):       # it has an ID, so a copy really is a copy
        notes.append(f"{copies} row{'s are exact copies' if copies > 1 else ' is an exact copy'} of another row, ID and all, and {'they are' if copies > 1 else 'it is'} being counted. Put the file through the Data Cleaner first.")
    qty = next((c for c in df.columns if QTY.search(c) and pd.api.types.is_numeric_dtype(df[c])), None)
    price = next((c for c in df.columns if re.search(r"\b(unit|item)? ?price\b|\b(unit|item) cost\b|\bcost (per|each)\b|^(unit )?rate$", c, re.I) and not re.search(r"total|sold|sale", c, re.I) and pd.api.types.is_numeric_dtype(df[c])), None)
    prices = [c for c in df.columns if PRICE.search(c) and pd.api.types.is_numeric_dtype(df[c])]
    if qty and price and set(prices) <= {price} and not any(_score(c) > 0 for c in df.columns if c not in (qty, price) and pd.api.types.is_numeric_dtype(df[c]) and _score(c) >= 3):
        df[f"{qty} x {price}"] = df[qty] * df[price]
        notes.append(f"There is no total column, so {qty} x {price} was used.")
        if price in signs:
            signs[f"{qty} x {price}"] = signs[price]
    df = _fill_orders(df.reset_index(drop=True))
    df.attrs = {"notes": notes, "signs": signs, "not_groups": skip, "percent": percent, "turned": turned}
    return df


def _fill_orders(df: pd.DataFrame) -> pd.DataFrame:
    """Shop exports write the date, the customer and the status on the first line of an order only. The other lines of
    that order belong to them too. Amounts are left alone, or they would be counted again."""
    for c in [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c]) and df[c].notna().all()]:
        if not is_ref(df, c) or not (df[c] == df[c].shift()).any() or df[c].nunique() != (df[c] != df[c].shift()).sum():
            continue
        for x in [x for x in df.columns if x != c and not pd.api.types.is_numeric_dtype(df[x]) and df[x].isna().any() and df[x].notna().any()]:
            later = df[c] == df[c].shift()
            if df.loc[later, x].isna().all():
                df[x] = df.groupby(c)[x].transform("first")
        break
    return df


def _clock(v) -> float | None:
    if hasattr(v, "hour") and not hasattr(v, "year"):
        return v.hour + v.minute / 60 + v.second / 3600
    m = re.fullmatch(r"\s*(\d{1,3}):([0-5]\d)(?::([0-5]\d))?\s*", v) if isinstance(v, str) else None
    return int(m[1]) + int(m[2]) / 60 + int(m[3] or 0) / 3600 if m else None


class _Qty:
    """Is this column a number of things? "Sold" and "Units sold" are; "Sold Price" is not."""
    @staticmethod
    def search(c: str) -> bool:
        return bool(re.search(r"\b(quantity|qty|units|count|pieces|sold)\b", c, re.I)) and not re.search(r"price|cost|value|amount|date|by\b|to\b", c, re.I)


QTY = _Qty()
MONTH_HEAD = re.compile(r"(jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\.?[\s\-/']*(\d{4}|\d{2})?", re.I)


def _months_down(raw: pd.DataFrame, notes: list[str]) -> pd.DataFrame:
    """A table with a column for each month (or year) is turned so each month is a row, or only January would be added up."""
    def period(c):
        c = str(c).strip()
        if re.fullmatch(r"(19|20)\d\d", c):
            return "Year", c
        if re.fullmatch(r"(19|20)\d\d-\d\d-\d\d( 00:00:00)?", c):
            return "Date", c[:10]
        m = MONTH_HEAD.fullmatch(c)
        if m and MONTHS[M3[m[1].lower()] - 1].startswith(re.match(r"[a-z]+", c.lower())[0].replace("sept", "sep")):
            if m[2]:
                y = int(m[2]) + (2000 if len(m[2]) == 2 else 0)
                return "Date", f"{y}-{M3[m[1].lower()]:02}-01"
            return "Month", MONTHS[M3[m[1].lower()] - 1].title()
        return None
    wide = {c: period(c) for c in raw.columns if period(c)}
    kinds = {k for k, _ in wide.values()}
    if len(wide) < 2 or len(kinds) != 1 or sum(number(v)[0] is not None for c in wide for v in raw[c].dropna()) < .5 * max(1, raw[list(wide)].notna().sum().sum()):
        return raw
    kind = kinds.pop()
    keep = [c for c in raw.columns if c not in wide and not re.fullmatch(r"(grand |overall |row )?total|average|avg", c.strip(), re.I)]
    once = [c for c in keep if raw[c].notna().any() and all(number(v)[0] is not None for v in raw[c].dropna()) and not ID_NAME.search(c)]
    if once and len(once) < len(keep):                      # a yearly target would be counted once for every month
        keep = [c for c in keep if c not in once]
        notes.append(f"{', '.join(once)} {'is' if len(once) == 1 else 'are'} one number for the whole row, not for each {'year' if kind == 'Year' else 'month'}, so left out here.")
    name = kind if kind not in keep else f"{kind} of amount"
    parts = [raw[keep].assign(**{name: wide[c][1], "Amount": raw[c]}) for c in wide]
    notes.append(f"This file has a column for each {'year' if kind == 'Year' else 'month'}, so each one was turned into rows. The numbers are now in one column called Amount.")
    out = pd.concat(parts)
    out = out[out["Amount"].notna()]
    out.index = range(len(out))
    return out.astype(object).where(out.notna(), None)


NEVER_ADDED = re.compile(r"value for money|cost cent(re|er)|cost code|\b(average|avg|mean|median|running|cumulative|to date|ytd|growth|change|hourly|daily|percent|percentage|share|margin|band|terms|target|rate|ratio|per)\b|%", re.I)
# names that can only mean one thing. Anything else is asked about, because a wrong guess looks just like a right answer
CLEAR = re.compile(r"(grand |order |sales |line |invoice |booking )?total( sales| amount| price| paid| cost| spend)?|(total |net |gross )?(revenue|sales|takings|income|turnover)|amount( paid)?|"
                   r"costs?|spend|spent|expenses?|fees?|paid( in| out)?|(sold|sale|selling) price", re.I)
CLEAR_COUNT = re.compile(r"(total )?(hours|units|quantity|qty|visits|visitors|bookings|orders|tickets|downloads|clicks|views|guests|miles|kwh|parcels|sign ?ups|appointments|donations?)( worked| sold| used)?", re.I)


def is_worked(c: str) -> bool:
    return bool(re.fullmatch(r"\S.* x \S.*", c))              # Quantity x Unit Price: made here, one row at a time


def clear(c: str, rest: re.Pattern = CLEAR) -> bool:
    return c == ALL or is_worked(c) or bool(rest.fullmatch(" ".join(re.sub(r"\(.*?\)|[£$€]|\b(GBP|USD|EUR)\b", " ", c).split())))


def _score(c: str) -> int:
    """How likely a number is the one to add up. Adding up ages, prices or order numbers means nothing."""
    if c == ALL or is_worked(c):
        return 6
    n = c.casefold()
    if NEVER_ADDED.search(n):
        return -5
    if not re.search(r"\btotal\b|sales|amount|value|£", n) and re.search(r"\b(ids?|no|number|ref|year|month|week|weekday|day|table|room|level|line|row|floor|page|rank|position|column 1|age|ages|experience|tenure|readings?|ctr|satisfaction|marks?|grades?|happiness|nps|stars?|target|budget|goal|rating|score|temperature|percent|percentage|rate|average|avg|postcode|latitude|longitude)\b|%", n) or re.search(r"\b(unit|item|list|each)\b.*\b(price|cost)\b|^price$|\b(price|cost) (per|each)\b", n):
        return -5
    if re.search(r"\b(vat|tax|taxes|discount|shipping|balance|deposit|tip)\b", n):
        return -1
    return 5 if re.fullmatch(r"(grand |order |sales |line )?total( sales| amount| price)?|revenue|sales|takings", n) else \
        4 if re.search(r"\btotal\b|revenue|sales|takings|income", n) and "sub" not in n else \
        3 if re.search(r"amount|value|gross|net|fee|cost|(sold|sale|selling) price|spend|spent|paid|payment|donation|salary|wage|pay\b|budgeted|subtotal|£", n) else \
        2 if QTY.search(n) or THINGS.search(n) or re.search(r"views?|clicks?|sessions?|visitors?|downloads?|sign ?ups?|used|usage|kwh|signups?|parcels?|goals?", n) else 1


def options(df: pd.DataFrame) -> tuple[list[str], list[str], list[str]]:
    """Which columns could be the date, the number and the groups."""
    dates = [c for c in df.columns if pd.api.types.is_datetime64_any_dtype(df[c]) and df[c].notna().any()]
    nums = [c for c in df.columns if pd.api.types.is_numeric_dtype(df[c]) and not pd.api.types.is_bool_dtype(df[c]) and df[c].notna().any()]
    skip = df.attrs.get("not_groups", [])
    groups = [c for c in df.columns if c not in dates + nums + skip and 2 <= df[c].nunique() <= max(12, min(500, .6 * len(df)))]
    return dates, nums, groups


NOT_WHEN = re.compile(r"birth|\bdob\b|born|expir|\bdue\b|start|join|hire|leav|left|\bend\b|finish|renew|since|review|\blast\b|\bnext\b|updated|registered|deadline|member", re.I)
WORKED = re.compile(r"(gross |net |operating )?(profit|loss|margin|surplus|deficit)( / loss| or loss)?|(sales |monthly |annual )?(target|budget|difference|variance)|(last|previous|prior) year|(plus |inc |less )?vat|((opening|closing|bank|cash|final|starting|start|end) )*balance( .*)?|net( cash)?( flow| position| movement)?|cash flow", re.I)
MONEY_IN = re.compile(r"(total |net |gross |other )?(sales|revenue|income|incomings?|turnover|takings|money in|paid in|receipts)", re.I)
MONEY_OUT = re.compile(r"(total |other |running )?(costs?|expenses?|expenditure|outgoings?|money out|paid out|spend|spending|cost of (sales|goods))", re.I)


FLOW_IN = re.compile(r"in|credits?|cr|sales?|income|deposits?|receipts?|received|money in|paid in|cash in|sell|sold|incoming", re.I)
FLOW_OUT = re.compile(r"out|debits?|dr|refund(s|ed)?|returns?|expenses?|expenditure|withdrawals?|payments?|purchases?|costs?|money out|paid out|cash out|buy|bought|outgoing|credit notes?", re.I)


NOT_COUNTED = re.compile(r"\b(cancel\w*|failed|refund\w*|void\w*|declined|no[- ]?shows?|dna|did not attend|didn't attend|lost|fell through|fallen through|drafts?|rejected|credit notes?|return(ed|s)?|written off|"
                         r"write[- ]offs?|disputed|chargebacks?|expired|withdrawn|quotes?|abandoned|reversed|deleted|unsuccessful|not (?!known|applicable|sure|specified|given|provided|stated|set|required|needed)\w+|unattended|unconfirmed|unapproved|unpaid|absent|missed)\b", re.I)
# a Yes / No column whose NO rows usually don't count (Approved), and one whose YES rows don't (Refunded)
MUST_BE_YES = re.compile(r"approv|accept|attend|complet|confirm|authori[sz]|success|fulfil|delivered|honoured|convert|signed|cleared|\bvalid\b|billable|\bwon\b|\bpaid\b\??$|received|show(ed)? up|turned up", re.I)
MUST_BE_NO = re.compile(r"^(is |was |has been )?(cancel\w*|refund\w*|void\w*|declin\w*|reject\w*|returned|lost|no[- ]?show|dna|disputed?|written off|withdrawn|deleted|expired|failed)\b", re.I)
YES, NO = re.compile(r"yes|y|true|x|1|✓|✔", re.I), re.compile(r"no|n|false|0|none|not .*", re.I)
BLANK = "(blank)"


def labels(df: pd.DataFrame, c: str) -> pd.Series:
    """What each row says in this column. A column called Cancelled or Refund date says it by being filled in."""
    s = df[c].map(lambda v: BLANK if v is None or v is pd.NaT or v != v else str(v))
    return s.where(s == BLANK, "filled in") if s.nunique() > 15 and MUST_BE_NO.search(c) else s


@dataclass
class Mixed:
    column: str
    names: list[str]
    start: list[str]          # the ones to begin with, when some clearly don't belong
    why: str
    all_ok: bool = True       # False when adding every row can never be right (two currencies)


def mixed_rows(df: pd.DataFrame, asked: tuple = ()) -> Mixed | None:
    """Rows that may not belong in one total: money in with money out, sales with costs, pounds with dollars, an opening
    balance with the takings. The file can't say, so a person has to."""
    dates, nums, _ = options(df)
    dates = [c for c in dates if not MUST_BE_NO.search(c)]
    texts = [c for c in df.columns if c not in dates + nums and c not in asked and df[c].nunique() + df[c].isna().any() > 1]
    if (cur := currency_column(df)) in texts:
        return Mixed(cur, sorted(df[cur].dropna().unique()), [], "They are different currencies, so they can't be added together. Pick one.", False)
    kind = None
    for c in texts:
        lab = labels(df, c)
        names = sorted(lab.unique(), key=lambda v: v == BLANK)
        in_, out = [n for n in names if FLOW_IN.fullmatch(n.strip())], [n for n in names if FLOW_OUT.fullmatch(n.strip())]
        minus = any((df.loc[lab.isin(g), n].dropna() <= 0).all() for n in nums for g in (in_, out) if g and df.loc[lab.isin(g), n].notna().any())
        off = [n for n in names if len(n.split()) <= 5 and NOT_COUNTED.search(n)] if len(names) <= 40 else []
        said = [n for n in names if n != BLANK]
        if MUST_BE_NO.search(c):                            # Refunded: Yes / No
            off = [n for n in said if not NO.fullmatch(n.strip())]
        elif MUST_BE_YES.search(c) and not re.search(r"deposit|gift aid|gdpr|marketing|terms", c, re.I) and any(YES.fullmatch(n.strip()) for n in said):          # Approved: Yes / No / Pending
            off = [n for n in names if not YES.fullmatch(n.strip())]
        if off and any((df.loc[lab.isin(off), n].dropna() < 0).all() and df.loc[lab.isin(off), n].notna().any() for n in nums):
            off, minus = [], True
        if in_ and out and not minus:                       # already minus: then the total is right as it is
            return Mixed(c, names, [], "Some look like money coming in and some like money going out.")
        worked, in_, out = ([n for n in names if p.fullmatch(n.strip())] for p in (WORKED, MONEY_IN, MONEY_OUT))
        if off and len(off) < len(names):
            return Mixed(c, names, [n for n in names if n not in off], f"The rows marked {', '.join(off[:3])} may not belong in the total.")
        if in_ and len(names) > len(in_) and not minus and not re.search(r"department|dept|team|role|job", c, re.I):
            return Mixed(c, names, [], "Sales, costs and profit don't belong in one total.")
        if worked and len(names) > len(worked):
            return Mixed(c, names, [n for n in names if n not in worked], f"{', '.join(worked[:3])} may already be worked out from the others.")
        if not minus and 2 <= len([n for n in names if n != BLANK]) <= 15 and re.fullmatch(r"(transaction |entry |record |payment |order |movement |trans\.? )?(type|status|state|direction)|in ?/ ?out|dr ?/ ?cr", c.strip(), re.I):
            kind = kind or Mixed(c, names, [], "Should they all go in one total?")
    if kind:
        return kind
    if df.attrs.get("turned") and texts and not asked:
        return Mixed(texts[0], [str(v) for v in df[texts[0]].dropna().unique()], [], "Each row of this sheet has its own name, so check they are the same kind of thing.")
    return None


def only_rows(df: pd.DataFrame, col: str, names: list[str]) -> pd.DataFrame:
    out = df[labels(df, col).isin(names)].reset_index(drop=True)
    gone = labels(df, col).value_counts().drop(names, errors="ignore")
    out.attrs = {**df.attrs, "choices": [*df.attrs.get("choices", []), f"Left out because of {col}: " + ", ".join(f"{k} ({v} row{'s' if v > 1 else ''})" for k, v in gone.head(6).items()) + (" and more" if len(gone) > 6 else "") + "."] if len(gone) else df.attrs.get("choices", [])}
    return out


def suggest(df: pd.DataFrame) -> Setup:
    dates, nums, groups = options(df)
    prices = [c for c in nums if _score(c) <= 0 and PRICE.search(c)]
    if nums and max(map(_score, nums)) <= 0 and prices:       # only a Price: adding it up is right when each row is one sale, so ask
        return with_value(df, Setup(None, prices[0], groups), prices[0], False) if not dates else with_value(df, Setup(dates[0], prices[0], groups), prices[0], False)
    nums = [c for c in nums if c not in df.attrs.get("percent", [])]
    if not nums or max(map(_score, nums)) <= 0:      # a survey or a list of people: nothing to add up, so count the rows
        df[COUNT] = 1
        nums = [COUNT]
        groups = [c for c in groups if df[c].nunique() < df[c].notna().sum()]      # every name different: nothing to count

    def when(c):                                            # the date something happened, not a birthday or a due date
        n = c.casefold()
        return (-5 if NOT_WHEN.search(n) else 0) + (2 if re.fullmatch(r"date|when", n) else 1 if re.search(r"order|sale|appointment|booked|booking|visit|paid|invoice|date", n) else 0)
    dates = sorted(dates, key=lambda c: -when(c))
    groups = [c for c in groups if not is_ref(df, c)] or groups                # "order #1026 is the biggest" helps nobody
    order = sorted(groups, key=lambda c: 0 if re.search(r"product|item|service|treatment", c, re.I) else 1)
    value = max(nums, key=lambda c: (_score(c), -nums.index(c)))
    percent = df.attrs.get("percent", [])
    could = [c for c in nums if _score(c) > 0 and c not in percent]
    best = _score(value)
    alone = len(could) == 1 and clear(value, CLEAR_COUNT) and not prices
    sure = value == COUNT or alone or (clear(value) and sum(_score(c) == best for c in could) == 1)
    each = re.search(r"price", value, re.I) and not dates or any(value in p for p in worked(df).values())       # a list of things for sale: adding up its prices means nothing
    sure = sure and (is_worked(value) or not (each and PRICE.search(value)))
    return with_value(df, Setup(dates[0] if dates and when(dates[0]) >= 0 else None, value, order), value, sure)


def choices(df: pd.DataFrame) -> list[str]:
    """The columns a person can choose from when more than one could be the number to add up."""
    _, nums, _ = options(df)
    could = [c for c in nums if _score(c) > 0 and c not in (COUNT, ALL, *df.attrs.get("percent", []))]
    could += [c for c in nums if c not in could and PRICE.search(c) and not re.search(r"average|avg", c, re.I)]
    return could + [c for c in worked(df) if c not in df]


PRICE = re.compile(r"price|fee\b|charge|cost(?! cent)", re.I)


def worked(df: pd.DataFrame) -> dict[str, tuple[str, str]]:
    """How many there are times the price of one, for each price in the file. Named after its columns, because what
    things cost and what they sell for are different answers."""
    nums = options(df)[1]
    many = next((c for c in nums if QTY.search(c) or re.search(r"\b(stock|on hand|counted)\b", c, re.I) and not re.search(r"value|price|cost", c, re.I)), None)
    ones = [c for c in nums if PRICE.search(c) and not is_worked(c) and not re.search(r"total|average|avg|delivery|shipping", c, re.I)] if many else []
    return {f"{many} x {c}": (many, c) for c in ones}


def times(df: pd.DataFrame, name: str) -> None:
    many, one = worked(df)[name]
    df[name] = df[many] * df[one]
    if one in df.attrs["signs"]:
        df.attrs["signs"][name] = df.attrs["signs"][one]


PEOPLE = re.compile(r"employee|staff|customer|client|member|patient|account|tenant|student|supplier|person|driver|donor|payroll|guest|contact|payee|candidate|worker|carer|nurse|doctor|clinician|therapist|stylist|consultant|agent\b|\brep\b|applicant|attendee|volunteer|resident|teacher|pupil|learner|engineer|owner|manager|landlord|buyer|seller|user\b|colleague|\b(by|assigned to|who)$|^(full |first |last |shipping |billing )?name$", re.I)


def is_ref(df: pd.DataFrame, c: str) -> bool:
    """An order, an invoice, a booking. Not a person or a customer, who can really pay the same amount twice."""
    have = [str(v) for v in df[c].dropna()]
    if have and all(v.startswith("#") for v in have):
        return True
    if PEOPLE.search(c) or re.search(r"product|sku|\bitem|stock|barcode|\bpart\b|department|cost cent", c, re.I):
        return False
    return bool(have) and (bool(ID_NAME.search(c)) or sum(bool(re.fullmatch(r"#?[A-Za-z]{0,5}-?\d{3,}", v)) for v in have) >= .9 * len(have))


def first_line_only(df: pd.DataFrame, value: str) -> str | None:
    """Other shop exports write the total on the first line of the order and leave it blank on the rest."""
    for c in [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]:
        if value == COUNT or not is_ref(df, c) or not df[value].isna().any():
            continue
        g = df.groupby(c)[value]
        many = g.size() > 1
        if many.any() and (g.count()[many] <= 1).all() and (g.count() <= 1).all():
            return c
    return None


def repeated(df: pd.DataFrame, value: str, certain: bool = False) -> str | None:
    """Shop exports write the order's total on every line of the order. Gives back the order column when that is so."""
    for c in options(df)[2] + [c for c in df.columns if not pd.api.types.is_numeric_dtype(df[c])]:
        if value == COUNT or not is_ref(df, c):
            continue
        days = options(df)[0]
        g = df.dropna(subset=[value]).groupby(c)[value]
        changing = [x for x in days if (df.groupby(c)[x].nunique() > 1).any()]
        if certain and (c == df.attrs.get("new_each") or any(re.search(r"pay|paid|due|invoice|bill|instal", x, re.I) for x in changing)):
            continue
        if certain and days and all((df.groupby(c)[x].nunique() > 1).any() for x in days):       # every date changes: it may be a new payment each time
            continue
        many = g.size() > 1
        if many.any() and (g.nunique()[many] == 1).all() and (many.sum() >= 3 or re.search(r"total|order|invoice|basket|booking|amount|paid", value, re.I)):
            return c
    return None


def once(df: pd.DataFrame, value: str, ref: str) -> pd.DataFrame:
    """Keeps the number on the first line of each order. Columns that change inside an order can't split it any more."""
    out = df.copy()
    out[value] = out[value].where(~(out[ref].duplicated() & out[ref].notna()))
    out.attrs = {**df.attrs, "once": ref, "ref": ref, "shared": [value], "inside": [c for c in df.columns if c not in (ref, value) and (df.groupby(ref)[c].nunique() > 1).any()]}
    return out


def share_once(df: pd.DataFrame, value: str) -> tuple[pd.DataFrame, list[str]]:
    """The other numbers that belong to a whole order (its delivery charge, its total), when the headline is something else."""
    found = [(c, ref) for c in options(df)[1] if c not in (value, COUNT, ALL) and re.search(r"total|order|invoice|basket|booking|delivery|shipping|postage|deposit|discount|amount|paid|charge|fee|vat|tax|\btips?\b|gratuity|surcharge|service", c, re.I) and (ref := repeated(df, c, True))]
    if not found:
        return df, []
    old, ref = dict(df.attrs), df.attrs.get("once") or found[0][1]
    out = df.copy()
    for c, _ in found:
        out[c] = out[c].where(~(out[ref].duplicated() & out[ref].notna()))
    out.attrs = {**old, "ref": ref, "shared": [*old.get("shared", []), *(c for c, _ in found)]}
    return out, [c for c, _ in found]


def no_split(df: pd.DataFrame, column: str, by: list[str]) -> str | None:
    """A delivery charge for the whole order says nothing about one product inside it. Gives back the column at fault."""
    if column not in df.attrs.get("shared", []):
        return None
    ref = df.attrs["ref"]
    return next((c for c in by if c in df and c != ref and (df.groupby(ref)[c].nunique() > 1).any()), None)


def high_low(m: pd.Series) -> tuple | None:
    """The months with the most and the least. Money going out is written as minus, and then -900 is more than -100."""
    if m.empty:
        return None
    size = m.abs() if (m <= 0).all() else m
    return size.idxmax(), size.idxmin()


def ties(m: pd.Series, one) -> str:
    """October 2026, or October 2026 and May 2026 when they are level."""
    same = [month_name(p) for p in m.index[m == m[one]]]
    return " and ".join(same) if len(same) < 3 else f"{same[0]} and {len(same) - 1} other months"


def same_kind(df: pd.DataFrame) -> bool:
    """Mon + Tue + Wed, or cash sales + card sales. Not net + gross, not hours + price, not money in + money out."""
    cols = choices(df)
    last = {c.split()[-1].lower() for c in cols if c.split()}
    alike = all(re.fullmatch(r"(mon|tue|wed|thu|fri|sat|sun)[a-z]*|(week|day|quarter|q|wk|month)\s?\d+", c.strip(), re.I) for c in cols) \
        or all(re.search(r"cash|card|paypal|cheque|online|in[- ]?store|voucher|transfer|delivery|takeaway|bar|food|drinks?", c, re.I) for c in cols) and (len(last) == 1 or all(len(c.split()) == 1 for c in cols))
    if not alike:
        return False
    return len(cols) > 1 and all(len({bool(p.search(c)) for c in cols}) == 1 for p in (PRICE, THINGS, COSTS, re.compile("total", re.I))) and not worked(df) \
        and len({df.attrs.get("signs", {}).get(c, "") for c in cols}) == 1


def add_all(df: pd.DataFrame) -> None:
    """One total per row: Mon + Tue + Wed, or Cash + Card."""
    cols = choices(df)
    df[ALL] = df[cols].sum(axis=1, min_count=1)
    signs = {df.attrs.get("signs", {}).get(c, "") for c in cols}
    if len(signs) == 1 and "" not in signs:
        df.attrs["signs"][ALL] = signs.pop()


# ---------------------------------------------------------------- the facts

THINGS = re.compile(r"guest|people|visit|hour|minute|unit|qty|quantity|order|booking|customer|point|call|day|mile|km|kg|gram|litre|step|weight|height|distance|"
                    r"stock|ticket|seat|cover|student|member|score|number|count", re.I)
MONEY = re.compile(r"^(grand |order |line |sales |overall )?total$| x .*(price|cost|rate)|revenue|sales|amount|price|cost|value|paid|money|spend|spent|fee|income|takings|"
                   r"salary|wage|donation|payment|gross|\bnet\b|\bvat\b|\btax|discount|expense|£", re.I)


def is_money(s: Setup) -> bool:
    """Only when the file shows a currency, or a person said so. "Total" can be hours, and "Sales" can be a count."""
    return s.sign_seen


def maybe_money(s: Setup) -> bool:
    if re.search(r"\b(order|booking|line|invoice|basket|ticket|receipt|visit) (total|value|amount)\b", s.value, re.I):
        return True
    if THINGS.search(s.value) and not re.search(r"£|value|amount|price|cost", s.value, re.I):
        return False
    return bool(MONEY.search(s.value))


def fmt(n: float, s: Setup) -> str:
    if s.percent:
        return f"{100 * n:.2f}".rstrip("0").rstrip(".") + "%"
    if 0 < abs(n) < 1 and not is_money(s):                  # 0.0245 must not become 0.02
        return f"{n:.3g}"
    whole = abs(n - round(n)) < 0.005
    t = f"{abs(n):,.0f}" if whole else f"{abs(n):,.2f}"
    return ("-" if n < 0 and t != "0" else "") + (s.sign if is_money(s) else "") + t


def with_value(df: pd.DataFrame, s: Setup, value: str, sure: bool = True) -> Setup:
    """The same setup, adding up another column, with that column's own currency."""
    sign = df.attrs.get("signs", {}).get(value)
    cur = currency_column(df) if not sign else None
    if cur and maybe_money(Setup(None, value, [])) and len(kinds := {str(v).strip().lower() for v in df[cur].dropna()}) == 1:
        sign = HEAD_SIGNS[kinds.pop()]
    return replace(s, value=value, sign=sign or "£", sign_seen=bool(sign), percent=value in df.attrs.get("percent", []), sure=sure)


def by_month(df: pd.DataFrame, s: Setup, whole: pd.DataFrame | None = None, how: str = "sum") -> pd.Series:
    """One number per month. Months with nothing in them show as 0 and are not left out. `whole` is the full file, so
    that a product which stopped selling still shows its empty months."""
    d, span = df.dropna(subset=[s.date]), (df if whole is None else whole)[s.date].dropna()
    if span.empty:
        return pd.Series(dtype=float)
    m = d.groupby(d[s.date].dt.to_period("M"))[s.value].agg(how) if len(d) else pd.Series(dtype=float, index=pd.PeriodIndex([], freq="M"))
    return m.reindex(pd.period_range(span.min().to_period("M"), span.max().to_period("M"), freq="M"), fill_value=0)


def by_group(df: pd.DataFrame, s: Setup, col: str) -> pd.Series:
    return biggest_first(df.groupby(df[col].fillna("(missing)").astype(str))[s.value].sum())


def biggest_first(g: pd.Series) -> pd.Series:
    """Money going out is often written as minus: then -900 is the biggest and -5 the smallest."""
    minus = len(g) and (g <= 0).all()
    return g.sort_values(ascending=bool(minus), kind="stable")


def month_name(p: pd.Period) -> str:
    return f"{MONTHS[p.month - 1].title()} {p.year}"


def part_months(df: pd.DataFrame, s: Setup) -> list[pd.Period]:
    """A last month that stops early (or a first one that starts late) should not be called a bad month."""
    d = df[s.date].dropna()
    out = []
    per = d.dt.normalize().groupby(d.dt.to_period("M")).nunique()
    if len(d) and per.median() > 1:                    # one line a month (the 1st, or the last day) is a monthly table: every month is full
        first, last = d.min(), d.max()
        if first.day > 7:
            out.append(first.to_period("M"))
        if last.day < last.days_in_month - 6 and last.to_period("M") not in out:
            out.append(last.to_period("M"))
    return out


def facts(df: pd.DataFrame, s: Setup) -> list[str]:
    """The few sentences a manager would want first."""
    out = [*df.attrs.get("choices", []), f"There are {len(df):,} rows." if s.value == COUNT else f"{s.value} adds up to {fmt(df[s.value].sum(), s)} across {len(df):,} rows."]
    if s.date:
        m, part = by_month(df, s), part_months(df, s)
        full = m[~m.index.isin(part)]
        if len(full) >= 2 and full.max() == full.min():
            out.append(f"By {s.date}, every month is the same ({fmt(full.max(), s)}).")
        elif len(full) >= 2:
            hi, lo = high_low(full)
            out.append(f"By {s.date}, the highest month was {ties(full, hi)} ({fmt(full[hi], s)}). The lowest was {ties(full, lo)} ({fmt(full[lo], s)}).")
        if part and len(m) > 1:
            out.append(f"{' and '.join(month_name(p) for p in part)} {'is' if len(part) == 1 else 'are'} not a full month in this file, so {'it is' if len(part) == 1 else 'they are'} left out of highest and lowest.")
    for col in s.groups[:2]:
        g = by_group(df, s, col)
        if len(g) >= 2 and g.sum() != 0 and ((g >= 0).all() or (g <= 0).all()):
            out.append(f"{col}: {g.index[0]} is the biggest, {fmt(g.iloc[0], s)}, about {round(100 * g.iloc[0] / g.sum())}% of everything.")
    gone = int(df[s.value].isna().sum())
    if df.attrs.get("once"):
        out.append(f"{s.value} is counted once for each {df.attrs['once']}, not once for each line.")
    elif gone:
        out.append(f"{gone} row{'s have' if gone > 1 else ' has'} no {s.value}, so {'they are' if gone > 1 else 'it is'} not counted.")
    return out


# ---------------------------------------------------------------- what to work on

def money_way(df: pd.DataFrame, s: Setup) -> tuple[bool, bool]:
    """(is it money going out, is it money coming in). Both False when the names do not settle it: "Amount paid" could be
    either, and advice to cut your best customer is worse than plain advice."""
    n, heads = s.value, " | ".join(map(str, df.columns))
    if COSTS.search(n) and not re.search(r"paid in|money in", n, re.I):
        return True, False
    if re.search(r"purchase|\bbill", n, re.I) and re.search(r"supplier|vendor|paid to|payee|purchase order|\bpo\b", heads, re.I):
        return True, False
    if not re.search(r"customer|client|buyer|guest|patient|member", heads, re.I) and re.search(r"purchase|(electric\w*|gas|energy|water|phone|broadband|utility|fuel) bill", n, re.I):
        return True, False
    if re.search(r"sales|revenue|income|takings|turnover|paid in|money in|donation|(sold|sale|selling) price", n, re.I):
        return False, True
    buying = re.search(r"supplier|vendor|expense|paid to|payee|purchase order", heads, re.I)
    selling = re.search(r"product|customer|client|treatment|stylist|donor|attendee|\bstore\b|\bshop\b", heads, re.I)
    return False, bool(is_money(s) and selling and not buying)


def suggestions(df: pd.DataFrame, s: Setup) -> list[tuple[str, str]]:
    """(what the file shows, what to do about it). Every one starts from a number in the file. None of them says WHY
    something happened, because the file does not know; they say where to look first."""
    out: list[tuple[str, str]] = []
    cost, sales = money_way(df, s)
    if is_money(s) and (df[s.value].dropna() <= 0).all():
        cost, sales = True, False
    for col in s.groups[:2]:
        g = by_group(df, s, col).drop("(missing)", errors="ignore")
        if len(g) < 3 or g.sum() == 0 or (g < 0).any() and (g > 0).any():
            continue
        share = 100 * g / g.sum()
        top, low, person = g.index[0], g.index[-1], bool(PEOPLE.search(col))
        fact = f"{top} is {share.iloc[0]:.0f}% of {'the money' if sales or cost else 'everything'} by {col.lower()} ({fmt(g.iloc[0], s)})."
        if cost:
            out.append((fact, f"Look for savings in {top} first. A small saving there is worth more than a big one elsewhere."))
        elif person:
            out.append((fact, f"Look after {top} first, because they matter most to this total."))
            continue
        elif share.iloc[0] >= 30 and share.iloc[0] >= 150 / len(g):
            out.append((fact, f"That is a lot to rest on one {col.lower()}. Protect {top}, and build up {g.index[1]}, which is next."))
        elif col == s.groups[0]:
            out.append((fact, f"Do more of what already works: make sure {top} never runs out or gets overlooked." if sales else f"Start with {top}, because it is the biggest group."))
        if not cost and share.iloc[-1] < 60 / len(g):
            out.append((f"{low} is the smallest {col.lower()}, at {fmt(g.iloc[-1], s)} ({share.iloc[-1]:.0f}%).",
                        f"Decide if {low} earns its place. Promote it for a month, then keep it or drop it." if sales else f"Check whether {low} needs more attention, or is meant to be small."))
    if sales:
        for col in s.groups:                                # only places and people: a mug and a card differ because of their price
            if not re.search(r"store|branch|shop|clinic|site|staff|rep\b|region|channel|location|town|city|team|agent", col, re.I):
                continue
            t = compare(df, s.value, col)
            t = t[(t["How many"] >= 20) & (t[col] != "(missing)")]
            if len(t) >= 2 and t["Average"].iloc[-1] > 0 and t["Average"].iloc[0] >= 1.15 * t["Average"].iloc[-1]:
                a, b = t.iloc[0], t.iloc[-1]
                out.append((f"{col}: {b[col]} averages {fmt(round(b['Average'], 2), s)} a time, against {fmt(round(a['Average'], 2), s)} for {a[col]}.",
                            f"See what {a[col]} does differently, and try it with {b[col]}. Bundles or add-ons are an easy first test."))
                break
    if s.date:
        m = by_month(df, s)
        m = m[~m.index.isin(part_months(df, s))]
        if len(m) >= 6 and m.mean() > 0 and m.min() < 0.85 * m.mean() and not cost:
            q = m.idxmin()
            out.append((f"{month_name(q)} was the lowest month, {100 * (1 - m.min() / m.mean()):.0f}% below the average month.",
                        f"Plan something for {MONTHS[q.month - 1].title()} early: an offer, or fewer costs. One year doesn't prove it happens every year, so check the year before too."))
        if len(m) >= 3 and m.iloc[-2] > 0:
            ch = 100 * (m.iloc[-1] - m.iloc[-2]) / m.iloc[-2]
            if abs(ch) >= 10:
                bad = (ch > 0) == cost
                if not cost and not sales:
                    out.append((f"{month_name(m.index[-1])} was {'up' if ch > 0 else 'down'} {abs(ch):.0f}% on {month_name(m.index[-2])}.", "Find out what changed, and whether it is a good thing."))
                    return _with_gaps(df, out)
                out.append((f"{month_name(m.index[-1])} was {'up' if ch > 0 else 'down'} {abs(ch):.0f}% on {month_name(m.index[-2])}.",
                            "Find out what changed before it carries on." if bad else "Find out what worked, and do it again."))
    return _with_gaps(df, out)


def _with_gaps(df: pd.DataFrame, out: list[tuple[str, str]]) -> list[tuple[str, str]]:
    skip = [c for c in df.columns if df.attrs.get("once") and df[c].groupby(df[df.attrs["once"]]).count().max() <= 1 or MUST_BE_NO.search(c) or c in df.attrs.get("shared", [])]
    gaps = [(c, int(df[c].isna().sum())) for c in df.columns if c not in skip and df[c].isna().sum() >= max(3, .02 * len(df))]
    if gaps:
        c, n = max(gaps, key=lambda x: x[1])
        out.append((f"{c} is missing in {n} rows.", f"Start filling in {c} every time. Decisions are only as good as what gets written down."))
    return out[:6]


# ---------------------------------------------------------------- simple statistics

def stats(df: pd.DataFrame, col: str) -> dict[str, float]:
    x = df[col].dropna()
    return {"How many": len(x), "Average": x.mean(), "Middle (median)": x.median(), "Lowest": x.min(), "Highest": x.max(),
            "Usual spread (standard deviation)": x.std() if len(x) > 1 else 0.0}


def stats_words(df: pd.DataFrame, col: str) -> str:
    """What the average and the middle say together, in one sentence."""
    x, t = df[col].dropna(), with_value(df, Setup(None, col, []), col)
    if len(x) < 5 or x.std() == 0:
        return "There are too few different values to say much."
    gap = (x.mean() - x.median()) / x.std()
    half = f"Half of the values are between {fmt(x.quantile(.25), t)} and {fmt(x.quantile(.75), t)}."
    if gap > .15:
        return half + " The average is higher than the middle, because a few big values pull it up. The middle is the fairer 'typical' value."
    if gap < -.15:
        return half + " The average is lower than the middle, because a few small values pull it down. The middle is the fairer 'typical' value."
    return half + " The average and the middle are close, so the average is a fair 'typical' value."


def compare(df: pd.DataFrame, col: str, group: str) -> pd.DataFrame:
    g = df.dropna(subset=[col]).groupby(df[group].fillna("(missing)").astype(str))[col]
    t = pd.DataFrame({"How many": g.size(), "Average": g.mean(), "Middle": g.median(), "Lowest": g.min(), "Highest": g.max()})
    return t.sort_values("Average", ascending=False, kind="stable").rename_axis(group).reset_index()


def related(df: pd.DataFrame, a: str, b: str) -> tuple[float | None, str]:
    """Do two numbers move together? (Pearson's r, from -1 to 1)"""
    d = df[[a, b]].dropna() if a != b else pd.DataFrame()
    if len(d) < 10 or d[a].std() == 0 or d[b].std() == 0:
        return None, "Not enough different values to say."
    r = float(d[a].corr(d[b]))
    size = "strongly " if abs(r) >= .7 else "" if abs(r) >= .4 else "slightly " if abs(r) >= .2 else None
    if size is None:
        return r, f"{a} and {b} don't clearly move together (r = {r:.2f})."
    way = "goes up" if r > 0 else "goes down"
    return r, f"When {a} goes up, {b} {size}{way} too (r = {r:.2f}). That doesn't prove one causes the other." if r > 0 else \
        f"When {a} goes up, {b} {size}{way} (r = {r:.2f}). That doesn't prove one causes the other."


# ---------------------------------------------------------------- questions
# Nothing is typed. Every part of a question is picked from a list, so it means exactly what it says.

def _plural(w: str) -> str:
    return w if w.endswith("s") else w[:-1] + "ies" if re.search(r"[^aeiou]y$", w) else w + "s"


DO = ["Add up", "Average", "Highest", "Lowest", "Count the rows", "Count how many different", "Share of the total"]


def adds(column: str) -> bool:
    """False for ratings, ages, rates and prices, where adding them up means nothing."""
    return _score(column) > 0


def pick(df: pd.DataFrame, s: Setup, do: str, column: str | None = None, by: str | None = None, where: dict[str, list[str]] | None = None,
         months: list[str] | None = None) -> tuple[str, pd.DataFrame]:
    """The question in words, and the answer as a table. "Number" holds the plain value, for charts and checks."""
    d, said = df, []
    for c, vs in (where or {}).items():
        if vs:
            d = d[d[c].isin(vs)]
            said.append(f"{c} is {' or '.join(vs)}")
    month = df[s.date].dt.to_period("M") if s.date else None
    if months and s.date:
        d = d[month.loc[d.index].map(lambda p: p is not pd.NaT and month_name(p) in months)]
        said.append(f"{s.date} is in {' or '.join(months)}")
    t = with_value(df, s, column) if column in df and pd.api.types.is_numeric_dtype(df[column]) else s
    whole, of, minus_all = 0.0, "", False
    if do == "Share of the total":                          # one number: its part of everything. A list: each one's part of the rows picked, so it adds to 100%
        base = d if by or not (where and any(where.values())) else df if not months or not s.date else df[month.map(lambda p: p is not pd.NaT and month_name(p) in months)]
        base = df if not by and not (where and any(where.values())) else base
        whole, minus_all = float(base[column].sum()), bool((base[column].dropna() <= 0).all())
        of = f" (out of {fmt(whole, t)}, {'all of ' + column + ' in the file' if len(base) == len(df) else 'the total for those months' if not by else 'the total for the rows picked'})"

    def number_of(x: pd.DataFrame) -> float | None:
        if do == "Count the rows":
            return float(len(x))
        v = x[column].dropna()
        if do == "Count how many different":
            return float(v.nunique())
        if v.empty:
            return None
        if do == "Share of the total":
            return 100 * float(v.sum()) / whole if whole > 0 or whole < 0 and minus_all else None
        return float({"Add up": v.sum, "Average": v.mean, "Highest": v.max, "Lowest": v.min}[do]())

    def show(n: float | None) -> str:
        return "nothing there" if n is None else f"{n:,.0f}" if do.startswith("Count") else f"{n:.1f}%" if do == "Share of the total" else fmt(n, t)
    what = do if do == "Count the rows" else f"{do} of {column}" if do == "Share of the total" else f"{do} {column}"
    title = what + (f" for each {by.lower()}" + (f" (using {s.date})" if by == "Month" and by not in df else "") if by else "") + (f", where {' and '.join(said)}" if said else "") + of
    if not by:
        n = number_of(d)
        return title, pd.DataFrame({"Answer": [show(n)], "Rows used": [f"{len(d):,} of {len(df):,}"], "Number": [n]})
    if by == "Month" and by not in df:
        groups = [(month_name(p), x) for p, x in d.groupby(month.loc[d.index])]
    else:
        groups = list(d.groupby(d[by].fillna("(missing)")))
    rows = [{by: name, what: show(n := number_of(x)), "Rows used": len(x), "Number": n} for name, x in groups]
    if by != "Month" or by in df:
        minus = do in ("Add up", "Average") and all((x["Number"] or 0) <= 0 for x in rows)
        rows.sort(key=lambda x: (x["Number"] is None, (x["Number"] or 0) * (1 if do == "Lowest" or minus else -1)))
    return title, pd.DataFrame(rows, columns=[by, what, "Rows used", "Number"])


def quick(df: pd.DataFrame, s: Setup) -> list[tuple[str, str]]:
    """Ready-made questions for this file, each with its answer. Only the ones this file can really answer."""
    out: list[tuple[str, str]] = []
    what = "the most rows" if s.value == COUNT else f"the most {s.value}"
    if s.date:
        m = by_month(df, s)
        m = m[~m.index.isin(part_months(df, s))]
        if len(m) >= 3 and m.max() > m.min():
            most = m[high_low(m)[0]]
            best = [month_name(p) for p in m.index[m == most]]
            out.append((f"Which month had {what}?", f"{' and '.join(best[:3])}, with {fmt(most, s)}. Months are taken from {s.date}."))
            if m.iloc[-2] > 0 and m.iloc[-1] >= 0:
                ch = 100 * (m.iloc[-1] - m.iloc[-2]) / m.iloc[-2]
                way = "about the same as" if abs(ch) < 1 else f"{'up' if ch > 0 else 'down'} {abs(ch):.0f}% on"
                out.append(("Is it going up or down?", f"{month_name(m.index[-1])} was {way} {month_name(m.index[-2])} ({fmt(m.iloc[-1], s)} against {fmt(m.iloc[-2], s)}). "
                            f"The average month is {fmt(m.mean(), s)}. One month up or down is not a trend on its own."))
    for col in s.groups[:2]:
        g = by_group(df, s, col).drop("(missing)", errors="ignore")
        if len(g) >= 3:
            out.append((f"What are the top 3 for {col.lower()}?", "; ".join(f"{k}: {fmt(v, s)}" for k, v in g.head(3).items()) + f". Added up {s.value}."))
        if len(g) >= 2 and ((g >= 0).all() or (g <= 0).all()) and g.sum() != 0:
            a, b = g.index[0], g.index[1]
            out.append((f"How do {a} and {b} compare?", f"{a}: {fmt(g.iloc[0], s)}. {b}: {fmt(g.iloc[1], s)}. " + ("They are level." if g.iloc[0] == g.iloc[1] else f"{a} is ahead by {fmt(abs(g.iloc[0] - g.iloc[1]), s)}.")))
            out.append((f"What share is {a}?", f"{100 * g.iloc[0] / by_group(df, s, col).sum():.0f}% of {'all the rows' if s.value == COUNT else 'all ' + s.value} ({fmt(g.iloc[0], s)} of {fmt(by_group(df, s, col).sum(), s)})."))
    return out[:8]


# ---------------------------------------------------------------- the one page report

def _bars(rows: list[tuple[str, float]], s: Setup) -> str:
    top, minus = max((abs(v) for _, v in rows), default=0) or 1, all(v <= 0 for _, v in rows)
    return "".join(f'<div class="r"><span>{html.escape(str(k))}</span><i><b style="width:{(abs(v) if minus else max(0, v)) / top * 100:.1f}%"></b></i><em>{fmt(v, s)}</em></div>' for k, v in rows)


def report(df: pd.DataFrame, s: Setup, title: str = "Business report", today: date | None = None) -> bytes:
    """One page of HTML that opens in any browser and prints to PDF."""
    parts = [f"<h1>{html.escape(title)}</h1><p class='d'>{len(df):,} rows, {html.escape(s.value)}. Made {(today or date.today()).strftime('%d %B %Y').lstrip('0')}.</p>",
             "<ul>" + "".join(f"<li>{html.escape(f)}</li>" for f in facts(df, s)) + "</ul>"]
    if tips := suggestions(df, s):
        parts.append("<h2>What to work on</h2><ul>" + "".join(f"<li>{html.escape(a)} <strong>{html.escape(b)}</strong></li>" for a, b in tips[:4]) + "</ul>")
    if s.date and len(m := by_month(df, s)) > 1:
        parts.append(f"<h2>{html.escape(s.value)} by month</h2>" + _bars([(month_name(k), v) for k, v in m.tail(12).items()], s))
    for col in s.groups[:2]:
        parts.append(f"<h2>{html.escape(s.value)} by {html.escape(col.lower())}</h2>" + _bars(list(by_group(df, s, col).head(6).items()), s))
    css = ("body{font:14px/1.5 system-ui,sans-serif;color:#1c2430;max-width:720px;margin:32px auto;padding:0 20px}h1{font-size:26px;margin:0}"
           "h2{font-size:15px;margin:22px 0 6px}.d{color:#5b6675;margin:2px 0 14px}ul{padding-left:18px}.r{display:grid;grid-template-columns:150px 1fr 90px;"
           "gap:10px;align-items:center;margin:3px 0}.r i{background:#eef1f5;height:14px;border-radius:3px}.r b{display:block;height:14px;background:#1f5f8b;"
           "border-radius:3px;-webkit-print-color-adjust:exact;print-color-adjust:exact}.r em{font-style:normal;text-align:right;font-variant-numeric:tabular-nums}"
           "@media print{body{margin:0 auto}}")
    return f"<!doctype html><html lang='en'><meta charset='utf-8'><title>{html.escape(title)}</title><style>{css}</style>{''.join(parts)}</html>".encode()
