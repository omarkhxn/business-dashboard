"""The SQL gives the same answers as the dashboard."""
import os
import sys
from pathlib import Path

import pytest

duckdb = pytest.importorskip("duckdb")
HERE = Path(__file__).parent.parent
sys.path.insert(0, str(HERE))
import dashboard as d  # noqa: E402


def test_sql_and_dashboard_agree():
    here = os.getcwd()
    os.chdir(HERE)
    try:
        text = "\n".join(x for x in (HERE / "sql/questions.sql").read_text().splitlines() if not x.startswith("--"))
        con, out = duckdb.connect(), []
        for stmt in [x for x in text.split(";") if x.strip()]:
            out.append(con.execute(stmt).fetchall())
    finally:
        os.chdir(here)
    df = d.read_file((HERE / "examples/shop_sales.csv").read_bytes(), "x.csv")
    s = d.suggest(df)
    out = out[1:]
    top = lambda by: d.pick(df, s, "Add up", "Total", by)[1]      # noqa: E731
    assert out[0][0][0] == df["Total"].sum() and out[0][0][1] == len(df)
    assert out[1][0][0] == "2026-10" and "highest month was October 2026" in " ".join(d.facts(df, s))
    assert [r[0] for r in out[2]] == list(top("Product")["Product"][:3]) and [r[0] for r in out[3]] == list(top("Store")["Store"])
    assert out[5][-1][2] == -21 and len(out[6]) == 6 and out[7] == []
