"""The screen for the Business Dashboard. The sums, the answers and the report are in dashboard.py."""
from pathlib import Path

import altair as alt
import pandas as pd
import streamlit as st

import dashboard as d
from readers import TYPES

EXAMPLE = Path(__file__).parent / "examples" / "shop_sales.csv"
BLUE = "#1f5f8b"
st.set_page_config(page_title="Business Dashboard", page_icon="📊", layout="wide")
st.title("Business Dashboard")
st.write("Put in any table: sales, bookings, a survey. See what's going on, ask it a question, and download a one page report.")

file = st.file_uploader("Your file (Excel, CSV, text or JSON)", type=TYPES)
if st.button("Try it with an example shop"):
    st.session_state.example = True
if file:
    st.session_state.example = False
    data, name = file.getvalue(), file.name
elif st.session_state.get("example"):
    data, name = EXAMPLE.read_bytes(), "Example shop.csv"
    st.caption("Example: January to November sales for a made up shop.")
else:
    st.stop()

# every new file starts with nothing answered: a choice made for the last file must not be carried over
if st.session_state.get("seen") != (mark := hash((name, data))):
    st.session_state.seen, st.session_state.turn = mark, st.session_state.get("turn", 0) + 1


def K(key: str) -> str:
    tab = (globals().get("sheet") or "")                    # another sheet of the same workbook starts fresh too
    return key + (f" #{st.session_state.turn}" if st.session_state.turn > 1 else "") + (f" [{tab}]" if tab else "")


try:
    sheets = d.sheet_names(data, name)
    sheet = st.selectbox("Which sheet?", sheets, index=None, placeholder="Choose a sheet", key=K("sheet")) if len(sheets) > 1 else None
    if len(sheets) > 1 and sheet is None:
        st.stop()
    df = d.read_file(data, name, sheet)
    if sheet:
        df.attrs["choices"] = [f"This is the sheet called {sheet}, not the whole workbook."]
except ValueError as e:
    st.error(str(e))
    st.stop()
except Exception:
    st.error("I couldn't read this file. Open it, save it as .xlsx or .csv, and try again.")
    st.stop()

for note in df.attrs.get("notes", []):
    st.info(note.replace("$", "\\$"))
if name == "Example shop.csv":
    df.attrs["signs"].update({"Total": "£", "Unit Price": "£"})
asked = ()
while mix := d.mixed_rows(df, asked):
    asked += (mix.column,)
    st.subheader("Which rows should I add together?")
    st.write(f"**{mix.column}** has {', '.join(mix.names[:8])}{' and more' if len(mix.names) > 8 else ''}. {mix.why}".replace("$", "\\$"))
    how = st.radio("Which rows?", ["Only some", "All of them, they belong together"] if mix.all_ok else ["Only some"], index=None if mix.all_ok else 0, key=K(f"how {mix.column}"), label_visibility="collapsed")
    keep = None
    if how == "Only some":
        keep = st.multiselect("Pick the rows", mix.names, mix.start, key=K(f"rows {mix.column}"), placeholder="Choose the ones that belong together")
    if how is None or keep == []:
        st.dataframe(df.head(20), hide_index=True, width="stretch")
        st.stop()
    if keep:
        df = d.only_rows(df, mix.column, keep)
s = d.suggest(df)
could = d.choices(df)
if not s.sure:
    together = [d.ALL] if d.same_kind(df) else []
    st.subheader("Which number should I use?")
    if len(could) > 1:
        st.write(f"This file has more than one: {', '.join(could[:8])}. Pick the one you want to add up.".replace("$", "\\$"))
    else:
        st.write(f"The only number I could add up is {could[0]}. Pick it if adding it up makes sense. If not, count the rows.")
    chosen = st.selectbox("Which number should I use?", [*could, *together, d.COUNT], index=None, placeholder="Choose one", key=K("first_value"), label_visibility="collapsed")
    if chosen is None:
        st.dataframe(df.head(20), hide_index=True, width="stretch")
        st.stop()
    if chosen == d.ALL:
        d.add_all(df)
    elif chosen in d.worked(df):
        d.times(df, chosen)
    elif chosen == d.COUNT:
        df[d.COUNT] = 1
    s = d.with_value(df, s, chosen)

dates, nums, _ = d.options(df)
groups = list(s.groups)
with st.expander("Which columns are being used"):
    x, y, z = st.columns(3)
    s = d.with_value(df, s, x.selectbox("Number to add up", nums, nums.index(s.value), key=K(f"value {s.value}")))
    if dates:
        none = "(no months)"
        s.date = y.selectbox("Date", [none, *dates], dates.index(s.date) + 1 if s.date else 0, key=K("date"))
        s.date = None if s.date == none else s.date
    if groups:
        lead = z.selectbox("Split by", s.groups, key=K("lead"))
        s.groups = [lead] + [g for g in s.groups if g != lead]

if ref := d.repeated(df, s.value):
    twin = df[df[ref].duplicated(keep=False) & df[ref].notna()].iloc[0]
    st.subheader(f"Is it one {s.value} written again, or a new one each time?".replace("$", "\\$"))
    st.write(f"{ref} {twin[ref]} is on {int((df[ref] == twin[ref]).sum())} rows, and each one says {s.value} {d.fmt(twin[s.value], s)}. Others are the same.".replace("$", "\\$"))
    way = st.radio("Count it how?", [f"The same one again: count it once for each {ref}", "A new one each time: count every row"], index=None, key=K(f"once {s.value}"), label_visibility="collapsed")
    if way is None:
        st.stop()
    if way.startswith("The same"):
        df = d.once(df, s.value, ref)
        s.groups = groups = [g for g in s.groups if g not in df.attrs["inside"]]
    else:
        df.attrs["new_each"] = ref                          # the same answer holds for the other numbers on those rows
elif ref := d.first_line_only(df, s.value):
    df = d.once(df, s.value, ref)
    s.groups = groups = [g for g in s.groups if g not in df.attrs["inside"]]
    if df.attrs["inside"]:
        st.info(f"{s.value} is only on the first line of each {ref}, so it can't be split by {', '.join(df.attrs['inside'][:4])}.".replace("$", "\\$"))
df, shared = d.share_once(df, s.value)
if shared:
    st.info(f"{' and '.join(shared)} {'is' if len(shared) == 1 else 'are'} the same on every line of each {df.attrs['ref']}, so {'it is' if len(shared) == 1 else 'they are'} counted once for each {df.attrs['ref']}.".replace("$", "\\$"))
if s.value != d.COUNT and not s.sign_seen and not s.percent and not d.clear(s.value, d.CLEAR_COUNT) and d.maybe_money(s):
    st.subheader(f"Is {s.value} money?".replace("$", "\\$"))
    unit = st.radio("Is it money?", ["£ pounds", "$ dollars", "€ euros", "No, it's not money"], index=None, key=K(f"unit {s.value}"), horizontal=True, label_visibility="collapsed", format_func=lambda x: x.replace("$", "\\$"))
    if unit is None:
        st.stop()
    if unit[0] in "£$€":
        df.attrs["signs"][s.value] = unit[0]
        s = d.with_value(df, s, s.value)
if dates and not s.date:
    st.info(f"{' and '.join(dates)} {'does' if len(dates) == 1 else 'do'} not look like the day each row happened, so nothing is shown by month. You can choose a date just above.".replace("$", "\\$"))
months = d.by_month(df, s) if s.date else pd.Series(dtype=float)
part = d.part_months(df, s) if s.date else []
full = months[~months.index.isin(part)]
counting = s.value == d.COUNT
cards = [("Rows", f"{len(df):,}")]
if not counting:
    cards = [(f"{s.value} added up", d.fmt(df[s.value].sum(), s)), *cards, ("Average", d.fmt(df[s.value].mean(), s))]
if len(full) >= 2:
    if (top := d.high_low(full)) and full.max() > full.min():
        cards.append((f"Highest month ({s.date})", d.ties(full, top[0])))
for col, (k, v) in zip(st.columns(len(cards)), cards):
    col.metric(k, v)

money = d.is_money(s)
number = alt.Axis(labelExpr=(f"'{s.sign}' + " if money else "") + "format(datum.value, ',.0f')", title=None, tickCount=5)


def tall_bars(names: list[str], values: list[float], full_names: list[str]):
    t = pd.DataFrame({"Name": names, "Amount": values, "Full": full_names})
    return alt.Chart(t).mark_bar(color=BLUE, cornerRadiusEnd=2).encode(
        x=alt.X("Name:N", sort=names, title=None, axis=alt.Axis(labelAngle=-45 if len(names) > 6 else 0)), y=alt.Y("Amount:Q", axis=number),
        tooltip=[alt.Tooltip("Full:N", title="Name"), alt.Tooltip("Amount:Q", format=",.2f")]).properties(height=280)


def wide_bars(g: pd.Series, text: list[str]):
    t = pd.DataFrame({"Name": g.index.astype(str), "Amount": g.values, "Text": text})
    base = alt.Chart(t).encode(y=alt.Y("Name:N", sort=list(t["Name"]), title=None, axis=alt.Axis(labelLimit=160)),
                               x=alt.X("Amount:Q", axis=None, scale=alt.Scale(domainMax=max(float(g.max()) * 1.2, 1e-9), domainMin=min(0.0, float(g.min())))),
                               tooltip=["Name", "Text"])
    return (base.mark_bar(color=BLUE, cornerRadiusEnd=2) + base.mark_text(align="left", dx=4).encode(text="Text")).properties(height=max(120, 31 * len(t)))


overview, statistics, chart, table = st.tabs(["Overview", "Statistics", "Make a chart", "See the data"])

with overview:
    shown = [k for k in ("month", "group") if (k == "month" and len(months) > 1) or (k == "group" and s.groups)]
    for box, k in zip(st.columns(len(shown)) if shown else [], shown):
        if k == "month":
            box.subheader(f"{s.value} by month ({s.date})")
            box.altair_chart(tall_bars([p.strftime("%b %y") for p in months.index], list(months.values), [d.month_name(p) for p in months.index]), width="stretch")
        else:
            g = d.by_group(df, s, s.groups[0]).head(10)
            box.subheader(f"{s.value} by {s.groups[0].lower()}")
            box.altair_chart(wide_bars(g.abs() if (g <= 0).all() else g, [d.fmt(v, s) for v in g.values]), width="stretch")
    st.subheader("In plain words")
    st.write("\n".join(f"- {f.replace('$', chr(92) + '$')}" for f in d.facts(df, s)))

    tips = d.suggestions(df, s)
    if tips:
        st.subheader("What to work on")
        for fact, idea in tips:
            st.markdown(f"**{idea}**  \n{fact}".replace("$", "\\$"))
        st.caption("The file shows where to look, not why it happened. Talk to the people who run it before deciding.")

    st.subheader("Ask a question")
    ready = d.quick(df, s)
    if ready:
        asked = st.pills("Quick questions", [q for q, _ in ready], key=K("quick"), label_visibility="collapsed")
        if asked in dict(ready):
            st.success(dict(ready)[asked].replace("$", "\\$"))
    st.write("**Or build your own.** Pick from each list and the answer updates.")
    names = [c for c in df.columns if c not in (d.COUNT, d.ALL)]
    numbers = [c for c in nums if c != d.COUNT]
    texts = [c for c in names if c not in numbers and c not in dates and c not in df.attrs.get("inside", [])]
    do_box, col_box, by_box = st.columns(3)
    do = do_box.selectbox("Work out", d.DO if numbers else ["Count the rows", "Count how many different"], key=K("b_do"))
    can = [] if do == "Count the rows" else names if do == "Count how many different" else numbers
    column = col_box.selectbox("Of", can, index=(can.index(s.value) if s.value in can else 0) if can else None, key=K(f"b_col {'rows' if do == 'Count the rows' else do == 'Count how many different'}"), disabled=not can)
    by = by_box.selectbox("For each", ["(all together)", *(["Month"] if s.date and "Month" not in texts else []), *texts], key=K("b_by"))
    where = {}
    limits = [c for c in texts if 2 <= df[c].nunique() <= 200]
    if limits:
        only_box, is_box = st.columns([1, 2])
        only = only_box.selectbox("Only where", ["(no limit)", *limits], key=K("b_only"))
        if only != "(no limit)":
            where[only] = is_box.multiselect("is", sorted(df[only].dropna().unique()), key=K(f"b_vals {only}"))
    when = []
    if len(months):
        date_box, month_box = st.columns([1, 2]) if len(dates) > 1 else (st, st)
        ask_date = date_box.selectbox("Months from", dates, dates.index(s.date), key=K("b_date")) if len(dates) > 1 else s.date
        ask_s = d.replace(s, date=ask_date)
        when = month_box.multiselect("Only in these months", [d.month_name(p) for p in d.by_month(df, ask_s).index], key=K(f"b_months {ask_date}"))
    else:
        ask_s = s
    if column and (no := d.no_split(df, column, [by, *where])):
        st.warning(f"{column} belongs to the whole {df.attrs['ref']}, so it can't be split by {no}. Choose something else.".replace("$", "\\$"))
    elif can or do == "Count the rows":
        if do in ("Add up", "Share of the total") and not d.adds(column):
            st.warning(f"Adding up {column} may not mean anything. Average is usually safer.")
        said, result = d.pick(df, ask_s, do, column, None if by == "(all together)" else by, where, when)
        st.write(f"**{said}**".replace("$", "\\$"))
        if by == "(all together)":
            st.metric("Answer", result["Answer"].iloc[0], label_visibility="collapsed")
            st.caption(f"Rows used: {result['Rows used'].iloc[0]}")
        elif result.empty:
            st.write("There are no rows for that.")
        else:
            st.dataframe(result.drop(columns="Number"), hide_index=True, width="stretch")

    st.subheader("Send it to someone")
    title = st.text_input("Report title", Path(name).stem.replace("_", " ").capitalize(), key=K("title"))
    st.download_button("Download the one page report", d.report(df, s, title), "report.html", "text/html", type="primary")
    st.caption("Opens in any browser. Print it to save it as a PDF.")

real = [c for c in nums if c != d.COUNT]
with statistics:
    if not real:
        st.write("This file has no columns of numbers, so there are no averages to show. The Overview tab counts the rows instead.")
    else:
        pick = st.selectbox("Which number?", real, real.index(s.value) if s.value in real else 0, key=K("number"))
        for col, (k, v) in zip(st.columns(5), list(d.stats(df, pick).items())[:5]):
            col.metric(k, f"{v:,.0f}" if k == "How many" else d.fmt(v, d.with_value(df, s, pick)))
        st.write(d.stats_words(df, pick))
        x = df[[pick]].dropna().rename(columns={pick: "v"})
        st.altair_chart(alt.Chart(x).mark_bar(color=BLUE).encode(x=alt.X("v:Q", bin=alt.Bin(maxbins=20), title=pick), y=alt.Y("count()", title="How many rows")).properties(height=240), width="stretch")
        if groups:
            by = st.selectbox("Compare the average by", groups, groups.index(s.groups[0]) if s.groups else 0, key=K("by"))
            if d.no_split(df, pick, [by]):
                st.warning(f"{pick} belongs to the whole {df.attrs['ref']}, so it can't be split by {by}.".replace("$", "\\$"))
            else:
                table_ = d.compare(df, pick, by)
                for c in ("Average", "Middle", "Lowest", "Highest"):
                    table_[c] = [d.fmt(v, d.with_value(df, s, pick)) for v in table_[c]]
                st.dataframe(table_, hide_index=True, width="stretch")
        others = [c for c in real if c != pick]
        if others:
            other = st.selectbox("Does it move with another number?", others, key=K("other"))
            st.write(d.related(df, other, pick)[1])

with chart:
    kinds = {"Bars": groups, "Line over time": dates, "Dots (two numbers)": real if len(real) > 1 else [], "Shares (pie)": groups}
    kinds = {k: v for k, v in kinds.items() if v}
    if not kinds:
        st.write("This file doesn't have the right columns for a chart.")
    else:
        i, j, k = st.columns(3)
        kind = i.selectbox("Chart", list(kinds), key=K("kind"))
        across = j.selectbox("Split by" if kind != "Dots (two numbers)" else "Across", kinds[kind], key=K(f"across {kind}"))
        if kind == "Dots (two numbers)":
            up = k.selectbox("Up", [c for c in real if c != across], key=K("up"))
            t = df[[across, up]].dropna().set_axis(["a", "b"], axis=1).head(5000)
            st.altair_chart(alt.Chart(t).mark_circle(color=BLUE, opacity=.5, size=50).encode(x=alt.X("a:Q", title=across), y=alt.Y("b:Q", title=up)).properties(height=360), width="stretch")
        else:
            what = k.selectbox("Show", [f"{n}: {w}" for n in real for w in ("total", "average")] + ["How many rows"], key=K("show"))
            n, w = what.rsplit(": ", 1) if ": " in what else (None, "count")
            key = df[across].dt.to_period("M") if kind == "Line over time" else df[across].fillna("(missing)").astype(str)
            grouped = df.groupby(key)
            g = grouped.size() if w == "count" else grouped[n].mean() if w == "average" else grouped[n].sum()
            g = g.dropna()
            if n and d.no_split(df, n, [across]):
                st.warning(f"{n} belongs to the whole {df.attrs['ref']}, so it can't be split by {across}.".replace("$", "\\$"))
            elif kind == "Line over time":
                t = pd.DataFrame({"Month": [p.to_timestamp() for p in g.index], "Amount": g.values})
                st.altair_chart(alt.Chart(t).mark_line(color=BLUE, point=alt.OverlayMarkDef(color=BLUE)).encode(
                    x=alt.X("Month:T", title=None, axis=alt.Axis(format="%b %y")), y=alt.Y("Amount:Q", title=what)).properties(height=360), width="stretch")
            else:
                g = d.biggest_first(g)
                if kind == "Bars":
                    g = g.head(20)
                    st.altair_chart(wide_bars(g.abs() if (g <= 0).all() else g, [f"{v:,.0f}" if v == round(v) else f"{v:,.2f}" for v in g.values]), width="stretch")
                elif w == "average" or (g < 0).any() or g.sum() <= 0:
                    st.info("A pie shows shares of a total, so it only works with totals above zero. Pick a total, or use bars.")
                else:
                    if len(g) > 6:
                        g = pd.concat([g.head(5), pd.Series({"Everything else": g.iloc[5:].sum()})])
                    t = pd.DataFrame({"Name": [f"{a} ({b / g.sum():.0%})" for a, b in g.items()], "Amount": g.values, "o": range(len(g))})
                    st.altair_chart(alt.Chart(t).mark_arc(innerRadius=60, stroke="white", strokeWidth=2).encode(
                        theta=alt.Theta("Amount:Q", stack=True), order="o:Q",
                        color=alt.Color("Name:N", sort=list(t["Name"]), title=None, scale=alt.Scale(range=["#1f5f8b", "#e08e45", "#4f9d69", "#8a6fb0", "#c9556b", "#9aa5b1"])),
                        tooltip=["Name", alt.Tooltip("Amount:Q", format=",.2f")]).properties(height=340), width="stretch")

with table:
    st.dataframe(df.drop(columns=d.COUNT, errors="ignore").head(500), hide_index=True, width="stretch")
    if len(df) > 500:
        st.caption("Showing the first 500 rows.")
st.caption("Made by Omar Khan with AI (Claude). Your file stays on your own computer.")
