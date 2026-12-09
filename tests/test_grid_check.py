"""Row-grid check of the agent's output check (bench/versions/v20113, `grid_problems`). Synthetic statements only."""
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("LAMUIR_COLCHECK_VERSION", "v20114")
from test_listed_columns import load_solver  # noqa: E402

S = load_solver()

ST = ("### `ar.csv`\n\nOne row per (ticker, event_date, relative_day). Columns:\n```\nticker,event_date,relative_day,ar\n```\n\n"
      "- `relative_day`: integer from -2 to +2\n")


def run(statement, text):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "ar.csv"
        p.write_text(text)
        return S.grid_problems(p, statement)


def grid(events, days, key_of_row=None):
    rows = ["ticker,event_date,relative_day,ar"]
    for t, e in events:
        for k, rd in enumerate(days):
            rows.append(f"{t},{key_of_row(e, k) if key_of_row else e},{rd},0.1")
    return "\n".join(rows) + "\n"


EV = [("A", "2020-01-10"), ("A", "2020-04-10"), ("B", "2020-01-15")]


class GridCheck(unittest.TestCase):
    def test_complete_grid_passes(self):
        self.assertEqual(run(ST, grid(EV, range(-2, 3))), [])

    def test_per_row_date_in_key_column(self):
        # every row's own date written in the event_date column: each event "has" one row
        found = run(ST, grid(EV, range(-2, 3), key_of_row=lambda e, k: f"{e[:-2]}{10 + k:02d}"))
        self.assertEqual(len(found), 1)
        self.assertIn("each (ticker, event_date) should have 5 rows", str(found[0]))

    def test_missing_days(self):
        self.assertEqual(len(run(ST, grid(EV, [-1, 0, 1]))), 1)

    def test_value_outside_range(self):
        self.assertIn("outside the range", str(run(ST, grid(EV, range(-3, 3)))[0]))

    def test_partial_windows_allowed(self):
        st = ST + "\nEvents near the sample edge may have fewer rows.\n"
        self.assertEqual(run(st, grid(EV, [-1, 0, 1])), [])

    def test_no_range_declared(self):
        self.assertEqual(run(ST.replace("- `relative_day`: integer from -2 to +2\n", ""), grid(EV, [0])), [])

    def test_key_not_in_header(self):
        self.assertEqual(run(ST, grid(EV, [0]).replace("event_date", "evt", 1)), [])

    def test_duplicates_alone_not_flagged(self):
        st = "### `ar.csv`\nColumns: K, T, type, v (one row per (K, T) point)\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "ar.csv"
            p.write_text("K,T,type,v\n1,1,call,2\n1,1,put,3\n2,1,call,2\n")
            self.assertEqual(S.grid_problems(p, st), [])


if __name__ == "__main__":
    unittest.main()
