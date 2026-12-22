"""Files where the sums are easy but the meaning is not: hire dates, ratings, profit rows. It must ask, or leave it out."""
import sys
from pathlib import Path
from unittest.mock import patch

import pytest

HERE = Path(__file__).parent.parent
sys.path.insert(0, str(HERE))
import dashboard as d  # noqa: E402

def load(t, pounds=True):
    df = d.read_file(t.encode(), "x.csv")
    for c in df.columns:                                     # what a person answers when asked "Is it money?"
        if pounds and d.maybe_money(d.Setup(None, c, [])):
            df.attrs["signs"].setdefault(c, "£")
    return df


STAFF = "Name,Start date,Salary\nAnn,03/02/2021,30000\nBob,17/05/2021,25000\nCy,20/03/2021,40000\n"
PROFIT = "Item,Jan,Feb\nSales,1000,1200\nCosts,600,700\nProfit,400,500\n"


def test_a_share_with_a_limit_is_a_share_of_everything():
    df = load("Supplier,Cost\nEDF,60\nOctopus,40\n")
    title, got = d.pick(df, d.suggest(df), "Share of the total", "Cost", None, {"Supplier": ["EDF"]})
    assert got["Answer"][0] == "60.0%" and "out of £100, all of Cost in the file" in title


@pytest.mark.parametrize("t", [STAFF, "Member,Date of birth\nAnn,03/02/1962\nBob,17/05/1981\nCy,20/03/1990\n", "Client,Renewal due,Fee\nA,03/02/2026,5\nB,03/03/2026,9\n"])
def test_a_hire_date_or_a_birthday_is_not_when_something_happened(t):
    df = load(t)
    s = d.suggest(df)
    assert s.date is None and "month" not in " ".join(d.facts(df, s)).lower()


@pytest.mark.parametrize("t", ["Branch,Service,Value for money\nHayes,4,3\nEaling,5,5\nHayes,3,4\n", "Customer,Orders,Average order value\nAnn,3,20\nBob,10,35\nCy,2,50\n",
                               "Client,Payment terms\nA,30\nB,60\nA,30\n", "Name,Hourly pay\nA,12\nB,14\n", "Month,Running total\nJan,5\nFeb,9\n", "Shop,Sales growth %\nA,5\nB,9\n",
                               "Name,Salary band\nA,5\nB,9\n", "Branch,Stock\nA,5\nB,9\n", "Shop,Sales,Cost of sales,Net sales\nA,5,3,1\nB,9,4,2\n"])
def test_ratings_codes_and_averages_are_never_the_headline(t):
    s = d.suggest(load(t))
    assert s.value in (d.COUNT, "Orders", "Sales") or not s.sure, s


def test_cost_centre_is_a_code():
    s = d.suggest(load("Employee,Cost centre,Hours\nAnn,410,8\nBob,420,6\nAnn,410,7\n"))
    assert s.value == "Hours" and s.sure


@pytest.mark.parametrize("t,want", [
    ("Region,Product,Sales\nNorth,Mugs,100\nNorth,Cards,50\nNorth,Total,150\nSouth,Mugs,70\nSouth,Cards,30\nSouth,Total,100\n", 250),
    ("Region,Product,Sales\nNorth,Mugs,100\nNorth,Total,100\nSouth,Mugs,70\nSouth,Cards,30\nSouth,Total,100\nAll,Grand Total,200\n", 200)])
def test_a_total_under_each_region_is_not_data(t, want):
    assert load(t)["Sales"].sum() == want


def test_a_profit_and_loss_sheet_asks_which_rows():
    df = load(PROFIT)
    mix = d.mixed_rows(df)
    col = mix.column
    assert (col, mix.names, mix.start) == ("Item", ["Sales", "Costs", "Profit"], [])
    assert d.only_rows(df, col, ["Sales"])["Amount"].sum() == 2200
    assert d.mixed_rows(load("Shop,Sales\nLeeds,5\nYork,4\nTarget,20\n")).start == ["Leeds", "York"]
    assert d.mixed_rows(load("Date,Type,Amount\n2026-01-01,Income,5\n2026-01-02,Expense,4\n")).start == []
    assert d.mixed_rows(load((HERE / "examples/shop_sales.csv").read_text())) is None


def test_advice_goes_the_right_way():
    t = "Date,Client,{}\n05/01/2026,A,900\n28/01/2026,B,100\n05/02/2026,A,800\n27/02/2026,C,200\n05/03/2026,A,300\n30/03/2026,B,200\n"
    for col, good in (("Paid in", True), ("Amount paid", True), ("Paid out", False), ("Cost", False)):
        df = load(t.format(col))
        words = " ".join(b for _, b in d.suggestions(df, d.suggest(df)))
        assert ("savings" in words) != good and ("before it carries on" in words) == good, (col, words)


def test_the_currency_in_the_heading_is_used():
    for head, want in (("Revenue (USD)", "$350"), ("Amount ($)", "$350"), ("Sales EUR", "€350"), ("Sales", "£350")):
        df = load(f"Client,{head}\nA,100\nB,250\n")
        assert f"adds up to {want} " in d.facts(df, d.with_value(df, d.suggest(df), head))[0]


def test_the_screen_asks_and_explains():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest

    def run(t):
        class F:
            name = "f.csv"
            getvalue = staticmethod(lambda: t.encode())
        return patch("streamlit.file_uploader", return_value=F())
    with run(PROFIT):
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60).run()
        assert not at.metric and not at.exception
        at.radio(key="how Item").set_value("Only some").run()
        at.multiselect(key="rows Item").select("Costs").run()
        assert not at.metric and not at.exception
        at.radio(key="unit Amount").set_value("£ pounds").run()
        assert not at.exception and at.metric[0].value == "£1,300"
    with run(STAFF):
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60).run()
        at.selectbox(key="first_value").select("Salary").run()
        at.radio(key="unit Salary").set_value("£ pounds").run()
        assert not at.exception and not any("month" in m.label for m in at.metric) and any("Start date does not look like" in i.value for i in at.info)
        at.selectbox(key="date").select("Start date").run()
        assert not at.exception and any(m.label == "Highest month (Start date)" for m in at.metric)


def ask(t):
    return d.mixed_rows(load(t))


@pytest.mark.parametrize("t,column", [
    ("Item,Jan,Feb\nOpening balance,500,700\nSales,1000,1200\nRent,300,300\nWages,500,500\nClosing balance,700,1100\n", "Item"),
    ("Item,Amount\nSales,1000\nRent,300\nInsurance,50\n", "Item"), ("Site,Jan,Feb\nHayes,300,400\nEaling,200,100\n", "Site"),
    ("Date,Details,In / Out,Amount\n2026-01-05,Sale,In,100\n2026-01-28,Milk,Out,40\n", "In / Out"), ("Date,Type,Amount\n2026-01-05,Credit,100\n2026-01-28,Debit,40\n", "Type"),
    ("Date,Type,Amount\n2026-01-05,Sale,100\n2026-01-28,Refund,40\n", "Type"), ("Customer,Currency,Amount\nAnn,GBP,100\nBob,USD,100\n", "Currency")])
def test_it_asks_before_adding_different_things_together(t, column):
    mix = ask(t)
    assert mix.column == column and mix.start == [] and mix.all_ok == (column != "Currency")


@pytest.mark.parametrize("t", ["Date,Type,Amount\n2026-01-05,Sale,100\n2026-01-28,Refund,-40\n", "Date,Payment,Total\n2026-01-05,Card,100\n2026-01-28,Cash,40\n", "Region,Sales\nNorth,5\nSouth,6\n"])
def test_it_does_not_ask_when_there_is_no_need(t):
    assert ask(t) is None


def test_no_pound_sign_unless_the_file_or_a_person_says_so():
    for t in ("Employee,Mon,Tue,Total\nAnn,8,8,16\nBob,4,8,12\n", "Rep,Sales\nAnn,12\nBob,9\n"):
        df = load(t, pounds=False)
        assert "£" not in " ".join(d.facts(df, d.suggest(df)))
    df = load("Customer,Currency,Amount\nAnn,USD,100\nBob,usd,50\n", pounds=False)
    assert "$150" in d.facts(df, d.suggest(df))[0]


def test_a_price_list_is_not_added_up():
    for t, name, want in (("Product,Selling price,Stock\nLamp,20,5\nChair,50,2\n", "Stock x Selling price", 200), ("Item,Quantity,Cost\nGlasses,10,2\nPlates,5,4\n", "Quantity x Cost", 40),
                          ("Product,Quantity,Unit cost,Unit price\nMug,10,2,5\nCard,10,1,3\n", "Quantity x Unit price", 80), ("Product,Quantity,VAT rate,Unit price\nMug,10,20,5\nCard,10,20,3\n", "Quantity x Unit price", 80)):
        df = load(t)
        s = d.suggest(df)
        if name not in df:
            assert not s.sure and name in d.choices(df)
            d.times(df, name)
        assert df[name].sum() == want
    assert not d.suggest(load("Product,Selling price\nLamp,20\nChair,50\n")).sure
    assert "Price" in d.choices(load("Client,Duration (mins),Price\nA,30,20\nB,45,35\n")) and "Job price" in d.choices(load("Client,Job price,Materials cost\nA,250,40\nB,400,60\n"))


@pytest.mark.parametrize("t,column,start", [
    ("Date,Category,Amount\n2026-01-05,Sales,900\n2026-01-06,Rent,1200\n2026-01-07,Wages,700\n2026-01-08,Sales,800\n", "Category", []),
    ("Number,Type,Amount\nINV-1,Invoice,100\nINV-2,Invoice,100\nCN-1,Credit note,100\n", "Type", ["Invoice"]), ("Order no,Status,Total\n#1,Completed,100\n#2,Completed,100\n#3,Cancelled,100\n", "Status", ["Completed"]),
    ("Ref,Payment status,Amount\na1,Paid,5\na2,Failed,5\na3,Refunded,5\n", "Payment status", ["Paid"]), ("Ref,Type,Amount\na1,Alpha,5\na2,Beta,5\n", "Type", [])])
def test_it_asks_about_kinds_of_row(t, column, start):
    mix = ask(t)
    assert (mix.column, mix.start) == (column, start) and d.mixed_rows(load(t), (column,)) is None


def test_a_small_table_underneath_is_not_data():
    df = load("Date,Category,Amount\n2026-01-05,Food,20\n2026-01-06,Power,30\n2026-01-07,Food,10\n2026-01-08,Food,1\n2026-01-09,Food,1\n,,\n,Food,32\n,Power,30\n")
    assert df["Amount"].sum() == 62 and "under the main one" in " ".join(df.attrs["notes"])
    assert load("Date,Shop,Sales\n2026-01-05,A,20\n2026-01-06,B,30\n,,50\n2026-02-05,A,1\n2026-02-06,B,2\n,,3\n")["Sales"].sum() == 53
    assert load("Date,Category,Amount\n2026-01-05,Food,20\n2026-01-06,Power,30\n2026-01-07,Food,10\n,,\n,Food,30\n,Power,30\n")["Amount"].sum() == 60
    assert load("Date,Shop,Sales\n2026-01-05,A,20\n2026-01-06,B,30\n,,\n2026-02-05,A,1\n")["Sales"].sum() == 51


def test_an_order_total_on_every_line_is_counted_once():
    df = load("Order no,Date,Product,Order total\n5001,2026-01-05,Mug,30\n5001,2026-01-05,Card,30\n5002,2026-01-06,Mug,10\n")
    assert d.repeated(df, "Order total") == "Order no"
    one = d.once(df, "Order total", "Order no")
    assert one["Order total"].sum() == 40 and one.attrs["inside"] == ["Product"] and "counted once for each Order no" in " ".join(d.facts(one, d.suggest(one)))
    assert d.repeated(load((HERE / "examples/shop_sales.csv").read_text()), "Total") is None


def test_count_the_rows_then_add_up_does_not_crash():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60).run()
    at.button[0].click().run()
    for do in ("Count the rows", "Add up", "Count the rows", "Average", "Count how many different", "Share of the total"):
        at.selectbox(key="b_do").select(do).run()
        assert not at.exception, do


def test_quarter_rows_and_a_side_table_are_not_data():
    t = "Month,Sales\nJanuary,10\nFebruary,20\nMarch,30\nQ1,60\nApril,1\nMay,2\nJune,3\nQ2,6\nH1,66\n"
    assert load(t)["Sales"].sum() == 66
    assert load("Quarter,Sales\nQ1,10\nQ2,20\nQ3,30\n")["Sales"].sum() == 60
    side = "Date,Type,Amount,,Type,Total\n" + "".join(f"2026-01-{i:02},Food,{i},,{'Food,55' if i == 1 else ','}\n" for i in range(1, 11))
    df = load(side)
    assert list(df.columns) == ["Date", "Type", "Amount"] and df["Amount"].sum() == 55 and "second, smaller table" in df.attrs["notes"][0]


def test_only_like_numbers_can_be_added_together():
    assert d.same_kind(load("Date,Cash sales,Card sales\n2026-01-03,100,400\n")) and d.same_kind(load("Name,Mon,Tue\nAnn,8,8\nBob,4,3\n"))
    for t in ("Client,Duration (mins),Price\nA,30,20\nB,45,35\n", "Date,Paid out,Paid in\n2026-01-03,4,5\n", "Item,Quantity,Cost\nA,10,2\nB,5,4\n"):
        assert not d.same_kind(load(t))


@pytest.mark.parametrize("t,column,start", [
    ("Order no,Date,Total,Refunded\n1001,01/03/2026,20,No\n1002,02/03/2026,30,No\n1003,03/03/2026,50,Yes\n", "Refunded", ["No"]), ("Order no,Total,Cancelled?\na1,20,\na2,30,Yes\n", "Cancelled?", ["(blank)"]),
    ("Ref,Total,Status\na1,20,\na2,30,Cancelled\n", "Status", ["(blank)"]), ("Ref,Total,Delivery status\na1,20,Delivered\na2,30,Cancelled by customer\n", "Delivery status", ["Delivered"]),
    ("Patient,Fee,Attendance\nAnn,20,Attended\nBob,30,DNA\nCat,30,Late cancellation\n", "Attendance", ["Attended"]), ("Deal,Value,Stage\na,5,Won\nb,6,Closed lost\nc,7,Fell through\n", "Stage", ["Won"])])
def test_cancelled_and_refunded_rows_are_asked_about(t, column, start):
    mix = ask(t)
    assert (mix.column, mix.start) == (column, start)


def test_rows_with_a_blank_status_can_be_kept():
    df = load("Date,Amount,Status\n02/03/2026,100,Paid\n14/03/2026,40,\n20/03/2026,30,Failed\n")
    mix = d.mixed_rows(df)
    assert mix.start == ["Paid", "(blank)"] and d.only_rows(df, "Status", mix.start)["Amount"].sum() == 140


def test_a_refund_date_says_it_by_being_filled_in():
    rows = "".join(f"a{i},{i},{f'2026-03-{i:02}' if i > 8 else ''}\n" for i in range(1, 29))
    df = load("Ref,Total,Refund date\n" + rows)
    mix = d.mixed_rows(df)
    assert mix.start == ["(blank)"] and d.only_rows(df, mix.column, mix.start)["Total"].sum() == 36


def test_names_from_other_programs():
    df = load("InvoiceNumber,ContactName,Total,Description\nINV-1,Acme,240,Design\nINV-1,Acme,240,Hosting\nINV-2,Birch,60,Support\n")
    assert d.repeated(df, "Total") == "Invoice Number"
    assert d.repeated(load("order_id,Total,What\n1,5,a\n1,5,b\n2,6,c\n"), "Total") == "order id"
    assert d.repeated(load("Employee No,Date,Gross pay\n101,2026-01-31,900\n101,2026-02-28,900\n102,2026-01-31,800\n"), "Gross pay") is None


def test_a_total_on_the_first_line_is_not_split_by_product():
    df = load("Name,Total,Lineitem quantity,Lineitem name,Lineitem price\n#1001,40,1,Mug,5\n#1001,,1,Kettle,35\n#1002,30,1,Mug,5\n#1002,,1,Lamp,25\n#1003,35,1,Kettle,35\n")
    assert d.first_line_only(df, "Total") == "Name"
    one = d.once(df, "Total", "Name")
    assert "Lineitem name" in one.attrs["inside"] and one["Total"].sum() == 105


def test_a_month_on_its_own_line_is_a_heading():
    df = load("Date,Item,Amount\nJanuary,,\n2026-01-05,Tea,5\n2026-01-06,Milk,6\nFebruary,,\n2026-02-05,Tea,7\n2026-02-06,Tea,7\n")
    assert len(df) == 4 and "only a heading" in " ".join(df.attrs["notes"])


def test_advice_is_about_things_that_can_be_worked_on():
    rows = "".join(f"#10{i // 2:02},2026-0{1 + i // 20}-1{i // 2 % 9},{['Ann', 'Bob', 'Cat', 'Dev'][i // 2 % 4]},{'Mug' if i % 2 else 'Cap'},{20 + i // 2},{i % 3 + 1}\n" for i in range(60))
    df = load("Order,Order date,Customer,Product,Order total,Quantity\n" + rows)
    s = d.suggest(df)
    assert "Order" not in s.groups and d.repeated(df, "Order total") == "Order"
    one = d.once(df, "Order total", "Order")
    s.groups = [g for g in s.groups if g not in one.attrs["inside"]]
    words = " ".join(a + b for a, b in d.suggestions(one, s))
    assert "missing in" not in words and "never runs out" not in words and "Look after" in words


def test_the_status_of_an_order_covers_all_its_lines():
    df = load("Name,Financial Status,Paid at,Total,Lineitem name\n#1001,paid,2026-01-05,40,Mug\n#1001,,,,Kettle\n#1002,refunded,2026-01-06,30,Mug\n#1002,,,,Lamp\n#1003,paid,2026-02-05,35,Kettle\n")
    mix = d.mixed_rows(df)
    assert (mix.names, mix.start) == (["paid", "refunded"], ["paid"])
    kept = d.only_rows(df, mix.column, mix.start)
    assert len(kept) == 3 and kept["Total"].sum() == 75 and d.first_line_only(kept, "Total") == "Name"
    assert "Lineitem name" in d.once(kept, "Total", "Name").attrs["inside"]
    assert load("Order,Note,Total\na-101,x,5\na-102,,6\n")["Note"].isna().sum() == 1


@pytest.mark.parametrize("t,start", [("Ref,Amount,Approved\na,5,Yes\nb,6,No\n", ["Yes"]), ("Ref,Amount,Accepted\na,5,Yes\nb,6,No\nc,7,Pending\n", ["Yes"]), ("Ref,Fee,Attendance\na,5,Attended\nb,6,Not attended\n", ["Attended"])])
def test_rows_marked_no_are_asked_about(t, start):
    assert ask(t).start == start


@pytest.mark.parametrize("t", ["Donor,Amount,Gift aid\nAnn,5,Yes\nBob,6,No\n", "Name,Days,Return to work done\nAnn,5,Yes\nBob,6,No\n"])
def test_harmless_yes_no_columns_are_left_alone(t):
    assert ask(t) is None


LINES = "Order no,Product,Line total,Delivery charge,Order total\n1,Mug,10,5,30\n1,Cap,20,5,30\n2,Mug,10,5,10\n3,Cap,20,5,30\n3,Mug,10,5,30\n4,Mug,10,5,40\n4,Cap,30,5,40\n"


def test_every_number_that_belongs_to_the_order_counts_once():
    df = load(LINES)
    out, shared = d.share_once(df, "Line total")
    assert shared == ["Delivery charge", "Order total"] and out["Order total"].sum() == 110 and out["Delivery charge"].sum() == 20 and out["Line total"].sum() == 110
    assert d.no_split(out, "Order total", ["Product"]) == "Product" and d.no_split(out, "Line total", ["Product"]) is None and d.no_split(out, "Order total", ["Order no"]) is None
    one, shared = d.share_once(d.once(df, "Order total", "Order no"), "Order total")
    assert shared == ["Delivery charge"] and one["Delivery charge"].sum() == 20 and one["Order total"].sum() == 110


def test_highest_month_with_minus_amounts_and_level_months():
    df = load("Date,Paid out\n2026-01-01,-100\n2026-02-01,-900\n2026-03-01,-300\n")
    assert "highest month was February 2026 (-£900). The lowest was January 2026 (-£100)" in " ".join(d.facts(df, d.suggest(df)))
    df = load("Date,Rent,Tenant\n2026-01-01,500,A\n2026-02-01,500,A\n2026-03-01,500,A\n")
    assert "every month is the same" in " ".join(d.facts(df, d.with_value(df, d.suggest(df), "Rent")))


def test_the_report_says_what_was_left_out():
    df = load("Ref,Fee,Status\na,5,Seen\nb,6,DNA\nc,7,Cancelled\nd,8,DNA\n")
    kept = d.only_rows(df, "Status", ["Seen"])
    assert "Left out because of Status: DNA (2 rows), Cancelled (1 row)." in d.report(kept, d.suggest(kept)).decode()


def test_net_and_gross_are_never_added_together():
    for t in ("Name,Gross pay,Net pay\nA,5,4\nB,6,5\n", "Project,Requested,Awarded\nA,5,4\nB,6,5\n", "Name,Gross pay,NI,Pension\nA,5,4,1\nB,6,5,1\n"):
        assert not d.same_kind(load(t))


def test_people_are_not_dropped_or_run_out():
    rows = "".join(f"2026-0{i % 6 + 1}-0{i % 8 + 1},{['Ann', 'Bob', 'Cat', 'Dev'][i * i % 4 if i % 5 else 3]},{(i % 4 + 1) * 10}\n" for i in range(60))
    for who in ("Candidate", "Worker", "Booked by"):
        df = load(f"Date,{who},Fee\n" + rows)
        words = " ".join(b for _, b in d.suggestions(df, d.suggest(df)))
        assert "Look after" in words and "drop it" not in words and "runs out" not in words


def test_a_second_file_starts_with_nothing_answered():
    pytest.importorskip("streamlit")
    from streamlit.testing.v1 import AppTest
    one = "Ref,Total,Status\na,5,Paid\nb,6,Refunded\n"
    now = {"t": one}

    class F:
        name = "f.csv"
        getvalue = staticmethod(lambda: now["t"].encode())
    with patch("streamlit.file_uploader", return_value=F()):
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60).run()
        at.radio(key="how Status").set_value("All of them, they belong together").run()
        at.radio(key="unit Total").set_value("$ dollars").run()
        assert at.metric[0].value == "$11"
        now["t"] = one + "c,7,Paid\n"
        at.run()
        assert not at.metric and not at.exception and at.radio[0].value is None


def test_a_workbook_with_several_sheets_asks_which():
    pytest.importorskip("streamlit")
    import io

    import pandas as pd
    from streamlit.testing.v1 import AppTest
    b = io.BytesIO()
    with pd.ExcelWriter(b) as w:
        for m, n in (("January", 5), ("February", 9)):
            pd.DataFrame({"Shop": ["A", "B"], "Visitors": [n, n]}).to_excel(w, sheet_name=m, index=False)

    class F:
        name = "f.xlsx"
        getvalue = staticmethod(b.getvalue)
    with patch("streamlit.file_uploader", return_value=F()):
        at = AppTest.from_file(str(HERE / "app.py"), default_timeout=60).run()
        assert not at.metric and not at.exception
        at.selectbox(key="sheet").select("February").run()
        assert at.metric[0].value == "18" and any("sheet called February" in m.value for m in at.markdown)


def test_order_numbers_that_start_at_one():
    rows = "Order no,Date,Customer,Product,Line total,Order total\n1,05/01/2026,Ann,Mug,10,60\n1,05/01/2026,Ann,Lamp,20,60\n1,05/01/2026,Ann,Rug,30,60\n2,20/01/2026,Bob,Mug,10,30\n2,20/01/2026,Bob,Lamp,20,30\n"
    for head in ("Order no", "Order", "Order ID", "Invoice number"):
        df = load(rows.replace("Order no", head))
        ref = d.repeated(df, "Order total")
        assert ref == head and d.once(df, "Order total", ref)["Order total"].sum() == 90
    assert load("Day,Number of orders\nMon,1\nTue,1\nWed,2\n")["Number of orders"].sum() == 4


def test_a_dispatch_date_does_not_hide_a_repeated_total():
    df = load("Order no,Order date,Dispatch date,Product,Order total\nSO-1001,05/01/2026,06/01/2026,Mug,60\nSO-1001,05/01/2026,09/01/2026,Lamp,60\nSO-1002,20/01/2026,21/01/2026,Mug,30\nSO-1002,20/01/2026,22/01/2026,Rug,30\n")
    assert d.repeated(df, "Order total") == "Order no" and d.repeated(df, "Order total", True) == "Order no"


def test_minus_amounts_are_ranked_by_size():
    df = load("Date,Payee,Amount\n05/01/2026,Landlord,-900\n06/01/2026,EDF,-120\n07/01/2026,BT,-40\n08/01/2026,Tesco,-5\n")
    s = d.suggest(df)
    q = dict(d.quick(df, s))
    assert q["What are the top 3 for payee?"].startswith("Landlord: -£900; EDF: -£120; BT: -£40") and "Payee: Landlord is the biggest, -£900, about 85%" in " ".join(d.facts(df, s))
    assert "savings in Landlord" in " ".join(b for _, b in d.suggestions(df, s)) and b'width:100.0%' in d.report(df, s)
    assert list(d.pick(df, s, "Add up", "Amount", "Payee")[1]["Payee"]) == ["Landlord", "EDF", "BT", "Tesco"]


@pytest.mark.parametrize("name,start", [("Attended", ["Yes"]), ("Cancelled", ["No"]), ("Refunded", ["No"])])
def test_one_and_nought_mean_yes_and_no(name, start):
    assert ask(f"Date,Member,Fee,{name}\n05/01/2026,Ann,40,1\n06/01/2026,Bob,40,0\n07/01/2026,Cal,40,1\n").start == start


def test_vat_on_the_whole_order_counts_once():
    df = load("Order no,Date,Product,Line total,VAT\nSO-1001,05/01/2026,Mug,10,12\nSO-1001,05/01/2026,Lamp,20,12\nSO-1001,05/01/2026,Rug,30,12\nSO-1002,20/01/2026,Mug,10,6\nSO-1002,20/01/2026,Lamp,20,6\nSO-1003,21/01/2026,Mug,10,4\nSO-1003,21/01/2026,Lamp,10,4\n")
    out, shared = d.share_once(df, "Line total")
    assert shared == ["VAT"] and out["VAT"].sum() == 22


def test_what_a_customer_buys_is_income():
    t = "Date,{},{}\n" + "".join(f"2026-0{i % 5 + 1}-05,{'ABCD'[i % 4]},{(i % 4 + 1) * 10}\n" for i in range(40))
    for who, what, saving in (("Customer", "Purchase Amount", False), ("Client", "Amount billed", False), ("Client", "Total bill", False), ("Supplier", "Purchase amount", True)):
        df = load(t.format(who, what))
        assert ("savings" in " ".join(b for _, b in d.suggestions(df, d.with_value(df, d.suggest(df), what)))) == saving, what


def test_months_that_tie_are_both_named():
    df = load("Date,Sales\n2026-01-01,9\n2026-02-01,5\n2026-03-01,9\n")
    assert "highest month was January 2026 and March 2026 (£9)" in " ".join(d.facts(df, d.suggest(df)))


def test_a_new_payment_each_month_is_never_counted_once():
    t = "Contract no,Start date,Invoice date,Client,Net,VAT\n" + "".join(f"CN-{c},10/01/2025,15/0{m}/2026,{w},{n},{n // 5}\n" for c, w, n in ((1001, "Ann Ltd", 400), (1002, "Bob Ltd", 250), (1003, "Cy Ltd", 100)) for m in range(1, 7))
    df = load(t)
    out, shared = d.share_once(df, "Net")
    assert shared == [] and out["VAT"].sum() == 900
    df = load("Invoice no,Invoice date,Payment date,Customer,Invoice total,Amount paid\nINV-1,05/01/2026,15/01/2026,Ann,300,100\nINV-1,05/01/2026,15/02/2026,Ann,300,100\nINV-1,05/01/2026,15/03/2026,Ann,300,100\nINV-2,20/01/2026,25/01/2026,Bob,200,100\nINV-2,20/01/2026,25/02/2026,Bob,200,100\n")
    out, shared = d.share_once(d.once(df, "Invoice total", "Invoice no"), "Invoice total")
    assert out["Amount paid"].sum() == 500 and out["Invoice total"].sum() == 500


def test_the_same_product_twice_is_two_sales():
    df = load("Order no,Product code,Product,Quantity,Line total,VAT\nSO-1,P101,Mug,1,10,2\nSO-1,P102,Lamp,1,20,4\nSO-2,P101,Mug,1,10,2\nSO-2,P103,Rug,1,30,6\nSO-3,P102,Lamp,1,20,4\nSO-3,P103,Rug,1,30,6\n")
    out, shared = d.share_once(df, "Line total")
    assert shared == [] and out["VAT"].sum() == 24 and d.repeated(df, "Line total") is None


def test_household_bills_and_purchases_are_costs():
    rows = "".join(f"2026-0{i % 5 + 1}-05,{['Leeds', 'Hull', 'York'][i % 3]},{(i % 3 + 1) * 10}\n" for i in range(30))
    for what in ("Electricity bill", "Purchases", "Purchase price"):
        df = load(f"Date,Shop,{what}\n" + rows)
        assert d.money_way(df, d.with_value(df, d.suggest(df), what)) == (True, False), what


def test_share_when_everything_is_minus():
    df = load("Date,Payee,Amount\n05/01/2026,Landlord,-900\n06/01/2026,EDF,-100\n")
    got = d.pick(df, d.suggest(df), "Share of the total", "Amount", "Payee")[1]
    assert list(got.iloc[:, 1]) == ["90.0%", "10.0%"]


def test_a_count_headed_number_is_a_count():
    df = load("Reason for leaving,Number\nPay,12\nHours,9\nMoved,9\nOther,8\n")
    assert df["Number"].sum() == 38
    assert load("Number,Customer,Amount\n1,Ann,5\n2,Bob,6\n3,Cy,7\n")["Number"].tolist() == ["1", "2", "3"]
