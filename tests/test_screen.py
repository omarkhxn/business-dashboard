"""Runs the real screen with many kinds of files and tries every option. Any error box on the screen fails the test."""
import random
from pathlib import Path
from unittest.mock import patch

import pytest

pytest.importorskip("streamlit")
from streamlit.testing.v1 import AppTest  # noqa: E402

APP = str(Path(__file__).parent.parent / "app.py")
SHOP = (Path(__file__).parent.parent / "examples/shop_sales.csv").read_bytes()
rnd = random.Random(2)
FILES = {
    "shop": SHOP,
    "survey, no numbers": b"Town,Happy\nWatford,Yes\nLondon,No\nWatford,Yes\n",
    "numbers only": b"a,b\n" + b"".join(b"%d,%d\n" % (i, i * i % 17) for i in range(40)),
    "one row": b"Item,Price\nTea,3\n",
    "one column": b"Name\nA\nB\n",
    "dates only": b"When\n2026-01-01\n2026-02-01\n",
    "with gaps and refunds": b"Date,Shop,Amount\n2026-01-01,A,\n,B,-5\n2026-03-01,,7\n2026-03-02,A,0\n",
    "clinic bookings": b"Booked,Clinic,Treatment,Minutes,Fee\n" + b"".join(
        b"2026-%02d-%02d,%s,%s,%d,%d\n" % (rnd.randint(1, 12), rnd.randint(1, 28), rnd.choice([b"Chelsea", b"Bayswater"]),
                                            rnd.choice([b"Check-up", b"Filling", b"Whitening $5"]), rnd.choice([20, 40, 60]), rnd.randint(40, 300)) for _ in range(120)),
    "one column for each day": b"Name,Mon,Tue,Wed\nAnn,8,8,0\nBob,4,4,8\n",
    "bank": b"Date,Description,Paid out,Paid in\n2026-01-03,Client,,1000\n2026-01-05,Rent,400,\n2026-01-20,Client,,500\n",
    "no headings": b"S-1,Ann,10\nS-2,Bob,20\n",
    "bad pound signs": "Item,Cost\nA,£5\nB,£1,200\n".encode(),
    "not a table": b"\x00\x01\x02\xff\xfe",
    "empty": b"",
}


def upload(data):
    class F:
        name = "file.csv"
        getvalue = staticmethod(lambda: data)
    return patch("streamlit.file_uploader", return_value=F())


@pytest.mark.parametrize("name", FILES)
def test_every_option_on_every_file(name):
    with upload(FILES[name]):
        at = AppTest.from_file(APP, default_timeout=60).run()
        assert not at.exception, at.exception
        if at.error:
            assert name in ("not a table", "empty", "bad pound signs"), at.error[0].value
            return
        def every(skip=()):
            for key in [b.key for b in at.selectbox if b.key not in skip]:
                if key not in [b.key for b in at.selectbox]:
                    continue
                for opt in list(at.selectbox(key=key).options):
                    if opt in at.selectbox(key=key).options:
                        at.selectbox(key=key).select(opt).run()
                        assert not at.exception, (key, opt, at.exception)
                        unit()
        def unit():                                                # it asks what the number is, and shows nothing until told
            for r in at.radio:
                if str(r.key).startswith("unit ") and r.value is None:
                    assert not at.metric
                    r.set_value("£ pounds").run()
        for r in list(at.radio):
            if str(r.key).startswith("how "):
                assert not at.metric
                r.set_value("All of them, they belong together").run()
        unit()
        keys = [b.key for b in at.selectbox]
        if "first_value" in keys:                                  # it asks which number to use, and shows nothing until told
            assert not at.metric
            opts = list(at.selectbox(key="first_value").options)
            for o in opts:
                at.selectbox(key="first_value").select(o).run()
                unit()
                assert not at.exception and at.metric, (o, at.exception)
            at.selectbox(key="first_value").select(opts[0]).run()
            unit()
        kinds = list(at.selectbox(key="kind").options) if "kind" in [b.key for b in at.selectbox] else []
        every(skip=("kind", "first_value"))
        for k in kinds:
            at.selectbox(key="kind").select(k).run()
            assert not at.exception, (k, at.exception)
            every(skip=("kind", "first_value", "date", "lead", "number", "by", "other", "b_do", "b_by", "b_only", "b_date", *[k for k in [b.key for b in at.selectbox] if str(k).startswith("value ")]))


def test_example_button():
    at = AppTest.from_file(APP, default_timeout=60).run()
    at.button[0].click().run()
    assert not at.exception and at.metric[0].value == "£5,803"
    at.selectbox(key="b_do").select("Average").run()
    at.selectbox(key="b_by").select("Store").run()
    at.selectbox(key="b_only").select("Payment").run()
    at.multiselect(key="b_vals Payment").select("Cash").run()
    at.multiselect(key="b_months Date").select("March 2026").run()
    assert not at.exception and any("Average Total for each store, where Payment is Cash and Date is in March 2026" in m.value for m in at.markdown)
