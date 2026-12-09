"""Column-list parser of the agent's output check (bench/versions/v20112, `listed_columns`).

Synthetic statements only (no QF-Bench text). The parser feeds a definite check that tells the model to drop columns,
so the tests cover both the forms it must read and the forms where it must return nothing.
"""
import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
VERSION = os.environ.get("LAMUIR_COLCHECK_VERSION", "v20114")   # the frozen submission version


def load_solver():
    stubs = ["litellm", "jinja2", "minisweagent", "minisweagent.agents", "minisweagent.agents.default",
             "minisweagent.exceptions", "minisweagent.models", "minisweagent.models.litellm_textbased_model",
             "minisweagent.models.utils", "minisweagent.models.utils.actions_toolcall"]
    with mock.patch.dict(sys.modules, {m: mock.MagicMock() for m in stubs}):
        exc = sys.modules["minisweagent.exceptions"]
        exc.FormatError = type("FormatError", (Exception,), {})
        exc.Submitted = type("Submitted", (Exception,), {})
        sys.modules["minisweagent.agents.default"].DefaultAgent = type("DefaultAgent", (), {})
        sys.modules["minisweagent.models.litellm_textbased_model"].LitellmTextbasedModel = type("M", (), {})
        path = ROOT / "bench" / "versions" / VERSION / "solver_agent_v205l.py"
        spec = importlib.util.spec_from_file_location(f"solver_{VERSION}", path)
        mod = importlib.util.module_from_spec(spec)
        argv, sys.argv = sys.argv, [sys.argv[0]]
        try:
            spec.loader.exec_module(mod)
        finally:
            sys.argv = argv
    return mod


S = load_solver()


def cols(statement, fname="out.csv"):
    return S.listed_columns(statement, fname)[0]


class ReadsListedColumns(unittest.TestCase):
    def test_heading_bullets(self):
        st = "### `out.csv`\nOne row per day.\n\nColumns:\n- `date`\n- `ret` — daily return\n- `vol`: rolling\n\nNotes.\n"
        self.assertEqual(cols(st), ["date", "ret", "vol"])

    def test_same_line_backtick_list(self):
        st = "### `out.csv`\n\nColumns: `date, year, value`. Sorted by date.\n"
        self.assertEqual(cols(st), ["date", "year", "value"])

    def test_separate_backticks_wrapped_and_described(self):
        st = ("2. **`out.csv`** — Columns: `rating`, `h_1`,\n   `h_2` (in years), `p`. Seven rows.\n\n"
              "3. **`other.csv`** — Columns: `x`, `y`.\n")
        self.assertEqual(cols(st), ["rating", "h_1", "h_2", "p"])
        self.assertEqual(cols(st, "other.csv"), ["x", "y"])

    def test_one_span_over_two_lines(self):
        st = "### `out.csv`\n\nColumns: `a, b,\nc, d`. Two rows.\n"
        self.assertEqual(cols(st), ["a", "b", "c", "d"])

    def test_fenced_block_after_sentence(self):
        st = "### `/app/output/out.csv`\n\nSave one row per trade with columns:\n\n```text\nid,qty,\nprice\n```\n"
        self.assertEqual(cols(st), ["id", "qty", "price"])

    def test_indented_block(self):
        st = "Save to `/app/output/out.csv` with columns:\n\n    date,cumulative_return\n\nThe series starts at 1.\n"
        self.assertEqual(cols(st), ["date", "cumulative_return"])

    def test_block_with_example_rows_keeps_header(self):
        st = "### out.csv\n3 rows, columns:\n```\nT,price\n0.5,1.2\n1.0,1.9\n```\n"
        self.assertEqual(cols(st), ["T", "price"])

    def test_table(self):
        st = "#### 1. `out.csv`\n\n| Column | Description |\n|---|---|\n| `copula` | name |\n| `VaR` | USD |\n"
        self.assertEqual(cols(st), ["copula", "VaR"])

    def test_plain_list_in_bold_item(self):
        st = "4. **out.csv**: Columns: K, T, moneyness (K/S0), local_vol\n5. **b.csv**: Columns: x, y\n"
        self.assertEqual(cols(st), ["K", "T", "moneyness", "local_vol"])

    def test_numbered_ellipsis_becomes_pattern(self):
        st = "### `out.csv`\n\nColumns: `date`, `S_01`, ..., `S_20`.\n"
        names, pats = S.listed_columns(st, "out.csv")
        self.assertEqual(names, ["date", "S_01", "S_20"])
        self.assertTrue(any(p.fullmatch("S_07") for p in pats))


class StaysSilentWhenUnsure(unittest.TestCase):
    def test_not_exhaustive_wording(self):
        for lead in ("Required columns:", "It must contain at least these columns:", "Columns include:",
                     "Each file must contain these columns:"):
            with self.subTest(lead=lead):
                self.assertEqual(cols(f"### `out.csv`\n\n{lead}\n\n`a, b, c`\n"), [])

    def test_dynamic_columns(self):
        self.assertEqual(cols("1. **`out.csv`** — Columns: `S`, then time values as headers.\n"), [])
        self.assertEqual(cols("### `out.csv`\nColumns: `year`, `AAA`, ..., `CCC`.\n"), [])
        self.assertEqual(cols("Save `out.csv` with columns:\n\n- `date`: end date\n- One column per ticker\n"), [])

    def test_input_file_ignored(self):
        st = "- `/app/data/out.csv` — columns: `a`, `b`.\n"
        self.assertEqual(cols(st), [])

    def test_disagreeing_lists(self):
        st = "### `out.csv`\nColumns: `a, b`.\n\n### Notes on `out.csv`\nColumns: `a, b, c`.\n"
        self.assertEqual(cols(st), [])

    # Counterexamples from Codex's review (2026-12-07): each would have made the check ask to drop a legal column.
    def test_unreadable_item_voids_the_list(self):
        self.assertEqual(cols("### out.csv\nColumns:\n- `date`\n- `value`\n- weight: observation weight\n"), [])
        self.assertEqual(cols("### out.csv\nColumns:\n- `date`\n- `value`\n- One column per ticker\n"), [])

    def test_wording_before_the_list(self):
        self.assertEqual(cols("### out.csv\nColumns: at least `date`, `value`.\n"), [])
        self.assertEqual(cols("### out.csv\nAt least the following fields are required.\nColumns:\n- `date`\n- `value`\n"), [])
        self.assertEqual(cols("### out.csv\nRequired fields:\n| Column | Description |\n|---|---|\n| date | d |\n| value | v |\n"), [])

    def test_heading_scope_stops_at_another_file(self):
        st = "### out.csv\nWrite the aggregated results here.\n\n- detail.csv — Columns: `date`, `value`.\n"
        self.assertEqual(cols(st), [])
        self.assertEqual(cols(st, "detail.csv"), ["date", "value"])

    def test_name_shared_with_an_input(self):
        st = ("## Inputs\n- out.csv — Columns: `date`, `value`.\n\n## Outputs\n"
              "- /app/output/out.csv: Copy the input and append a weight field.\n")
        self.assertEqual(cols(st), [])
        self.assertEqual(cols("- `/app/data/output_history/out.csv` — Columns: `date`, `value`.\n"), [])

    def test_conflicting_lists_in_one_section(self):
        st = "### out.csv\nColumns: `date`, `value`.\n\nThe final schema is:\nColumns: `date`, `value`, `weight`.\n"
        self.assertEqual(cols(st), [])

    # Near variants and Codex's second and third rounds (2026-12-07). Each case stands alone; abstaining means exactly [].
    SILENT = {
        "parenthesised_at_least": "### out.csv\nColumns (at least):\n- `date`\n- `value`\n",
        "must_include": "### out.csv\nThe file must include these columns: `date`, `value`.\n",
        "input_under_data_heading": "## Data\n- out.csv \u2014 Columns: `date`, `value`.\n\n## Deliverables\n### out.csv\nOne row per day.\n",
        "read_verb": "Read `out.csv` (columns: `date`, `value`) and write results.\n",
        "nested_sub_bullet": "### out.csv\nColumns:\n- `date`\n- `value`\n  - one more per ticker\n- per-ticker weights\n",
        "block_with_ellipsis_words": "### out.csv\nColumns:\n```\ndate,AAA,...,CCC\n```\n",
        "may_add_after_list": "### out.csv\nColumns: `date`, `value`. You may add diagnostic columns.\n",
        "append_after_list": "### out.csv\nColumns: `date`, `value`. Also append `weight` to every row.\n",
        "plus_in_parentheses": "### out.csv\nColumns: `date`, `value` (plus `weight`).\n",
        "blank_line_inside_list": "### out.csv\nColumns:\n- `date`\n- `value`\n\n- `weight`\n",
        "deeper_subheading_adds_fields": "### out.csv\nColumns:\n- `date`\n- `value`\n\n#### Additional fields\n- `weight`\n",
        "deeper_subheading_lists_fields": "### out.csv\nColumns:\n- `date`\n- `value`\n\n#### Fields\n- `weight`: a weight\n",
        "second_list_same_paragraph": "### out.csv\nColumns: `date`, `value`.\nFinal columns: `date`, `value`, `weight`.\n",
        # Codex round 3: a colon after extending wording, a second list on the same line, a sibling item
        "append_colon_backticked": "### out.csv\nColumns: `date`, `value`. Also append: `weight`.\n",
        "append_colon_plain": "### out.csv\nColumns: `date`, `value`. Also append: weight.\n",
        "append_colon_list": "### out.csv\nColumns: `date`, `value`.\n\nAlso append:\n- `weight`\n",
        "append_colon_block": "### out.csv\nColumns: `date`, `value`.\n\nAlso append:\n```\nweight\n```\n",
        "second_list_same_line": "### out.csv\nColumns: `date`, `value`. Final columns: `date`, `value`, `weight`.\n",
        "second_list_after_semicolon": "### out.csv\nColumns: `date`, `value`; final schema: `date`, `value`, `weight`.\n",
        "header_line_later": "### out.csv\nColumns: `date`, `value`.\n\nThe header row is `date,value,weight`.\n",
        "sibling_item_appends": "- out.csv \u2014 Columns: `date`, `value`.\n- Also append `weight` to every row.\n",
        "sibling_item_plain": "- out.csv \u2014 Columns: `date`, `value`.\n- Also write weight for every row.\n",
        "numbered_sibling_appends": "1. **out.csv** \u2014 Columns: `date`, `value`.\n2. Also append `weight` to every row.\n",
        "nested_item_plus": "- out.csv \u2014 Columns: `date`, `value`.\n  - plus weight\n",
        "input_under_nested_heading": ("## Inputs\n### Market series\n- out.csv \u2014 Columns: `date`, `value`.\n\n## Outputs\n"
                                       "- /app/output/out.csv: Copy the input and append a weight field.\n"),
    }

    def test_silent_cases(self):
        for name, st in self.SILENT.items():
            with self.subTest(name=name):
                self.assertEqual(cols(st), [])

    def test_value_lists_in_section_are_not_columns(self):
        st = ("### out.csv\nColumns: `date`, `kind`, `value`.\n\n- `kind` is one of:\n  - `up_10`\n  - `down_10`\n\n"
              "Rows must appear in this order:\n\n1. `base`\n2. `shock`\n\nInclude one row per scenario.\n")
        self.assertEqual(cols(st), ["date", "kind", "value"])

    def test_subheading_without_columns_keeps_list(self):
        st = "### out.csv\nColumns: `date`, `value`.\n\n#### Notes\nSorted by `date`, ascending.\n"
        self.assertEqual(cols(st), ["date", "value"])
        # extending wording is never read for negation: "add nothing else" also abstains (safe direction)
        self.assertEqual(cols(st.replace("ascending.", "add nothing else.")), [])

    def test_other_files_list_stays_out_of_section(self):
        st = "### out.csv\nColumns: `date`, `value`.\n\nColumns of `detail.csv`: `date`, `value`, `w`.\n"
        self.assertEqual(cols(st), ["date", "value"])
        self.assertNotEqual(cols(st, "detail.csv"), ["date", "value"])

    def test_wording_after_the_list_does_not_matter(self):
        st = "### `out.csv`\nOne row per ticker.\n\nColumns:\n\n1. `ticker`\n2. `value`\n\nSort by value, then ticker; other files differ.\n"
        self.assertEqual(cols(st), ["ticker", "value"])

    def test_no_list(self):
        self.assertEqual(cols("### `out.csv`\nOne row per date, sorted.\n"), [])
        self.assertEqual(cols("Write `out.csv`. Round numeric columns to 6 decimals.\n"), [])


class ExtraColumnCheck(unittest.TestCase):
    def test_flags_extra_column(self):
        st = "### `out.csv`\n\nColumns: `date, value`.\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "out.csv"
            p.write_text("date,value,day\n2020-01-01,1,Wed\n")
            found = S.extra_column_problems(p, st)
            self.assertEqual(len(found), 1)
            self.assertIn("day", str(found[0]))
            p.write_text("date,value\n2020-01-01,1\n")
            self.assertEqual(S.extra_column_problems(p, st), [])

    def test_misnamed_column_asks_for_rename(self):
        st = "### `out.csv`\n\nColumns: `date, row_diff, value_diff`.\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "out.csv"
            p.write_text("date,entry_diff,value_diff\n2020-01-01,0,1\n")
            msg = str(S.extra_column_problems(p, st)[0])
            self.assertIn("entry_diff", msg)
            self.assertIn("listed columns missing from out.csv: row_diff", msg)
            self.assertIn("rename", msg)

    def test_missing_listed_column(self):
        st = "### `out.csv`\n\nColumns: `date, value`.\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "out.csv"
            p.write_text("date\n2020-01-01\n")
            msg = str(S.extra_column_problems(p, st)[0])
            self.assertIn("listed columns missing from out.csv: value", msg)
            self.assertNotIn("drop", msg)

    def test_numbered_pattern_columns_present(self):
        st = "### `out.csv`\n\nColumns: `date`, `S_01`, ..., `S_03`.\n"
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "out.csv"
            p.write_text("date,S_01,S_02,S_03\n2020-01-01,1,2,3\n")
            self.assertEqual(S.extra_column_problems(p, st), [])


if __name__ == "__main__":
    unittest.main()
