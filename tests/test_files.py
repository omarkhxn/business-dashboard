"""Real-world files that once gave a wrong number with no warning. Five independent reviews on 22 December found them."""
import io
import sys
from datetime import datetime, time
from pathlib import Path

import openpyxl
import pytest

HERE = Path(__file__).parent.parent
sys.path.insert(0, str(HERE))
import dashboard as d  # noqa: E402


def load(t):
    df = d.read_file(t.encode() if isinstance(t, str) else t, "x.csv" if isinstance(t, str) else "x.xlsx")
    for c in df.columns:                                     # what a person answers when asked "Is it money?"
        if d.maybe_money(d.Setup(None, c, [])):
            df.attrs["signs"].setdefault(c, "£")
    return df


def book(rows, merge=(), formats=None):
    wb = openpyxl.Workbook()
    for r in rows:
        wb.active.append(r)
    for m in merge:
        wb.active.merge_cells(m)
    for c, f in (formats or {}).items():
        for cell in wb.active[c][1:]:
            cell.number_format = f
    b = io.BytesIO()
    wb.save(b)
    return b.getvalue()


def total(t, column=None, by=None, **where):
    """What the dashboard shows for "Add up", as text. It must have been sure of the column, or been told."""
    df = load(t)
    s = d.suggest(df)
    assert column or s.sure, "it should not have to ask here"
    _, got = d.pick(df, s, "Add up", column or s.value, by, {k: [v] for k, v in where.items()})
    return got["Answer"].iloc[0] if not by else dict(zip(got[by], got.iloc[:, 1]))


def notes(t):
    return " ".join(load(t).attrs["notes"])


@pytest.mark.parametrize("t,want", [
    ("Category,Amount\nRent,100\nFood,50\nFood,20\nTotal expenses,170\n", "£170"),
    ("Date,Store,Total\n2026-01-03,Leeds,100\n2026-01-05,York,50\n2026-01-20,Leeds,30\n,,180\n", "£180"),
    ("Store,Product,Sales\nLondon,Tea,100\nLondon,Mug,50\nLondon Total,,150\nLeeds,Tea,30\nLeeds,Mug,20\nLeeds Total,,50\nGrand Total,,200\n", "£200"),
    ("Date,Item,Amount\n2026-03-01,Tea,10\n2026-03-02,Mug,20\n2026-03-31,Total,30\n", "£30"),
    ("Product,Sales\nTea,10\nCup,20\nMug,30\nTotal,60\nAverage,20\n", "£60"),
    ("Name,Team,Salary\nAnn,Ops,20000\nBob,Ops,30000\nCat,IT,40000\nTotal,,90000\nAverage salary,,30000\n", "£90,000")])
def test_sums_under_the_table_are_not_data(t, want):
    assert total(t, "Salary" if "Salary" in t else None) == want and "own total" in notes(t)


def test_remarks_under_the_table_are_not_data():
    t = "Name,Ticket,Town\nAnn,VIP,Leeds\nBob,Free,York\nCat,Free,Leeds\nExported from Eventbrite on 4 October 2026,,\n"
    assert len(load(t)) == 3 and "note under the table" in notes(t)
    assert len(load("Item,Note\nTea,a\nCup,\n")) == 2


def test_a_product_with_total_in_its_name_is_kept():
    t = "Product,Sales\nMug,10\nTotal Gym,500\nCup,20\n"
    assert load(t)["Sales"].sum() == 530 and "Row 3" in notes(t)


@pytest.mark.parametrize("t,cols", [("Name,Mon,Tue,Wed\nAnn,8,8,0\nBob,4,4,8\n", ["Mon", "Tue", "Wed"]), ("Date,Cash sales,Card sales\n2026-01-03,100,400\n2026-01-04,50,600\n", ["Cash sales", "Card sales"]),
                                    ("Date,What,Paid out,Paid in\n2026-01-03,Client,,1000\n2026-01-05,Rent,400,\n", ["Paid out", "Paid in"]), ("Shop,Q1,Q2\nA,1,2\nB,1,2\n", ["Q1", "Q2"])])
def test_it_asks_when_more_than_one_number_could_fit(t, cols):
    df = load(t)
    assert not d.suggest(df).sure and d.choices(df) == cols
    d.add_all(df)
    assert df[d.ALL].sum() == sum(df[c].sum() for c in cols)


@pytest.mark.parametrize("t", ["Candidate,Source,Years Experience\nAnn,Indeed,1\nBob,Indeed,9\nCat,Referral,2\n", "Month,Meter Reading\n2026-01-01,10000\n2026-02-01,10200\n", "Pupil,Mark\nAmy,60\nBen,90\n",
                               "Clinic,Rating\nLeeds,3\nYork,5\nLeeds,4\n", "Patient,Room Number\nA,101\nB,102\nA,103\n", "Town,Age\nLeeds,30\nYork,40\nLeeds,50\n", "Team,Zorb\nA,3\nB,4\nA,5\n"])
def test_numbers_that_should_not_be_added_up_never_become_the_headline(t):
    df = load(t)
    s = d.suggest(df)
    assert s.value == d.COUNT or not s.sure


def test_week_and_invoice_numbers_are_not_amounts():
    assert total("Week,Employee,Hours\n1,Ann,40\n1,Bob,10\n2,Ann,38\n3,Bob,9\n", by="Employee") == {"Ann": "78", "Bob": "19"}
    assert total("Invoice,Amount\n" + "".join(f"{1001 + i},{50 + i}\n" for i in range(40))) == "£2,780"
    assert load("Month,Bookings\nJanuary,120\nFebruary,90\n")["Bookings"].sum() == 210


def test_prices():
    assert total("Item,Quantity,Unit Cost,Reorder Level\nChair,10,5,4\nDesk,2,100,3\n") == "£250"
    assert total("Date,Car,Sold Price\n2026-01-03,Ford,6000\n2026-01-05,Audi,11000\n2026-01-20,Ford,5500\n") == "£22,500"
    assert not d.suggest(load("Stylist,Price\nAnn,20\nAnn,30\nBob,90\n")).sure and not d.adds("Price") and not d.adds("Rating") and d.adds("Total")


def test_months_and_years_as_columns():
    t = "Product,Jan,Feb,Mar\nTea,10,20,30\nMugs,15,5,5\nCake,1,100,100\n"
    assert total(t) == "£286" and total(t, by="Month") == {"March": "£135", "February": "£125", "January": "£26"}
    assert total("Product,2024,2025,Total\nTea,10,20,30\nMugs,15,5,20\n") == "£50"
    df = load("Shop,Target,Jan,Feb\nA,100,40,50\nB,200,60,70\n")
    assert "Target" not in df and df["Amount"].sum() == 220


def test_dates_in_every_common_style():
    for v in ("05/01/26", "5 Jan 2026", "05-01-2026", "05.01.2026", "2026-01-05 14:30:00", "2026-01-05T14:30:00Z", "05/01/2026 14:30", "2026/01/05", "Jan 5, 2026"):
        assert total("Date;Shop;Total\n" + "".join(f"{v};{s};{n}\n" for s, n in (("A", 1), ("B", 2), ("A", 3))), by="Month") == {"January 2026": "£6"}, v
    us = "Date,Shop,Total\n01/05/2026,A,10\n01/20/2026,A,20\n02/03/2026,B,30\n02/25/2026,B,40\n"
    assert total(us, by="Month") == {"January 2026": "£30", "February 2026": "£70"} and "US style" in notes(us)


def test_birthdays_are_not_when_it_happened():
    t = "Patient,Date of Birth,Appointment,Fee\nAnn,1985-03-02,2026-01-05,50\nBob,1990-07-11,2026-01-20,60\nCat,1985-03-20,2026-02-05,70\n"
    assert d.suggest(load(t)).date == "Appointment" and "using Appointment" in d.pick(load(t), d.suggest(load(t)), "Add up", "Fee", "Month")[0]


def test_monthly_tables_and_part_months():
    df = load("Month,Shop,Sales\n2026-01-01,A,10\n2026-02-01,A,20\n2026-03-01,A,900\n")
    assert "highest month was March 2026" in " ".join(d.facts(df, d.suggest(df)))
    df = load("Date,Total\n2026-01-02,50\n2026-01-30,50\n2026-02-03,80\n2026-02-27,80\n2026-03-02,5\n")
    assert "lowest was January 2026" in " ".join(d.facts(df, d.suggest(df))) and "not a full month" in " ".join(d.facts(df, d.suggest(df)))


def test_spellings_blanks_and_merged_cells():
    t = "Shop,Total\nLondon,100\nLONDON,50\nlondon,25\nWatford,10\n"
    assert total(t, by="Shop") == {"London": "£175", "Watford": "£10"} and "LONDON" in notes(t)
    assert total("Store,Total\nLeeds,10\nLeeds,20\n,30\n,15\n", by="Store") == {"(missing)": "£45", "Leeds": "£30"}
    x = book([["Store", "Product", "Total"], ["London", "Tea", 100], [None, "Mug", 50], [None, "Cup", 30], ["Leeds", "Tea", 5]], ["A2:A4"])
    assert total(x, by="Store") == {"London": "£180", "Leeds": "£5"}
    x = book([["Order", "Item", "Order Total"], [1001, "Tea", 60], [None, "Cake", None], [1002, "Tea", 10]], ["A2:A3", "C2:C3"])
    assert total(x) == "£70" and list(load(x)["Order"]) == ["1001", "1001", "1002"]


def test_currencies():
    assert total("Shop,Total\nA,$10\nB,$20\n") == "$30" and total(book([["Shop", "Total"], ["A", 5], ["B", 6]], formats={"B": '"$"#,##0.00'})) == "$11"
    mixed = "Shop,Total\nA,£10\nB,€20\nA,$30\n"
    assert "Different currencies" in notes(mixed) and d.suggest(load(mixed)).value == d.COUNT
    assert total("Date,Driver,Total Miles\n2026-01-03,Ann,100\n2026-01-05,Bob,30\n") == "130"


def test_gaps_are_said():
    t = "Client,Amount\nAnn,£100\nBob,£200\nAnn,TBC\nBob,TBC\nAnn,£50\nCat,£70\nCat,TBC\nAnn,£100\n"
    assert total(t, by="Client")["Ann"] == "£250" and "3 values are not a number, like 'TBC'" in notes(t)


def test_hours_written_as_clock_times():
    assert total("Name,Hours\nAnn,7:30\nAnn,8:00\nBob,7:30\nAnn,7:30\n", by="Name")["Ann"] == "23"
    assert total(book([["Name", "Hours"], ["Ann", time(7, 30)], ["Bob", time(8, 0)]])) == "15.50"


@pytest.mark.parametrize("t", ["Page,Sessions,Conversion Rate\nHome,1000,2.1%\nPricing,900,2.45%\nBlog,800,1.82%\n",
                               book([["Page", "Sessions", "Conversion Rate"], ["Home", 1000, .021], ["Pricing", 900, .0245], ["Blog", 800, .0182]], formats={"C": "0.00%"})])
def test_percentages_keep_their_decimals_and_are_never_the_headline(t):
    df = load(t)
    s = d.suggest(df)
    _, got = d.pick(df, s, "Highest", "Conversion Rate", "Page")
    assert s.value == "Sessions" and list(got["Page"]) == ["Pricing", "Home", "Blog"] and got.iloc[0, 1] == "2.45%"
    small = load("Page,CTR\nA,0.0021\nB,0.0025\n")
    assert d.fmt(0.0025, d.with_value(small, d.suggest(small), "CTR")) == "0.0025"


def test_titles_no_headings_and_unquoted_commas():
    x = book([["Period:", "March 2026"], ["Prepared by:", "Ann"], [], ["Date", "Store", "Product", "Total"], [datetime(2026, 3, 1), "A", "Tea", 10], [datetime(2026, 3, 2), "B", "Mug", 20], [datetime(2026, 3, 3), "A", "Tea", 20]])
    assert total(x) == "£50"
    c = '"Account Name:","Business"\n"Account Balance:","£1,200.00"\n\n"Date","Description","Paid out","Paid in"\n"01/03/2026","A","","£10.00"\n"02/03/2026","B","£5.00",""\n"13/03/2026","A","","£20.00"\n'
    assert total(c, "Paid in") == "£30"
    df = load("S-1,Ann,10\nS-2,Bob,20\nS-3,Cat,30\n")
    assert len(df) == 3 and "no headings" in df.attrs["notes"][0]
    assert len(load("Shop,Total\nA,1\n\nB,2\nA,3\nB,4\n")) == 4
    for bad in ("Item,Cost,Note\nChair,5,ok\nDesk,1,200,\nLamp,7,ok\n", "Item,Cost\nA,£5\nB,£1,200\n"):
        with pytest.raises(ValueError, match="Row 3 has more columns"):
            load(bad)


def test_copied_rows_are_pointed_out():
    assert "exact copy" in notes("Order,Shop,Total\n1,A,5\n2,B,6\n2,B,6\n") and not notes("Shop,Total\nA,5\nA,5\nB,1\n")


@pytest.mark.parametrize("data", [b"", b"a,b\n", b"\x00\x01\xff"])
def test_unreadable_files_get_a_plain_message(data):
    with pytest.raises(ValueError):
        d.read_file(data, "x.csv")
