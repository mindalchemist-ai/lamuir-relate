"""Nested template-key check of the agent's output check (bench/versions/v20114, `nested_key_problems`). Synthetic statements only."""
import json
import os
import tempfile
import unittest
from pathlib import Path

os.environ.setdefault("LAMUIR_COLCHECK_VERSION", "v20114")
from test_listed_columns import load_solver  # noqa: E402

S = load_solver()

ST = ('Save `/app/output/results.json`:\n\n```json\n{\n  "allocation": {"XLK": float, "XLF": float, ..., "CASH": float},\n'
      '  "snapshot": {"XLK": float, "XLF": float, ..., "CASH": float}\n}\n```\n')


def run(statement, obj):
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "results.json"
        p.write_text(json.dumps(obj))
        return S.nested_key_problems(p, statement)


class NestedKeys(unittest.TestCase):
    def test_object_keyed_by_other_identifiers(self):
        fs = run(ST, {"allocation": {"XLK": 1, "XLF": 2, "CASH": 3}, "snapshot": {"VGT": 1, "IYF": 2, "CASH": 3}})
        self.assertEqual(len(fs), 1)
        self.assertEqual(fs[0]["field"], "snapshot")
        self.assertIn("VGT", fs[0]["msg"])

    def test_all_template_keys_present(self):
        self.assertEqual(run(ST, {"allocation": {"XLK": 1, "XLF": 2, "XLB": 0, "CASH": 3},
                                  "snapshot": {"XLK": 1, "XLF": 2, "XLB": 0, "CASH": 3}}), [])

    def test_example_keys_the_data_cannot_have(self):
        st = 'Save `results.json`:\n```json\n{"weights": {"AAPL": float, "MSFT": float, ...}}\n```\n'
        self.assertEqual(run(st, {"weights": {"IBM": 0.5, "ORCL": 0.5}}), [])

    def test_missing_keys_found_elsewhere_in_file(self):
        st = 'Save `results.json`:\n```json\n{"a": {"x1": float, "x2": float}, "b": {"x1": float, "x2": float}}\n```\n'
        self.assertEqual(len(run(st, {"a": {"x1": 1, "x2": 2}, "b": {"y1": 1, "y2": 2}})), 1)

    def test_single_key_template_ignored(self):
        st = 'Save `results.json`:\n```json\n{"meta": {"seed": int}}\n```\n'
        self.assertEqual(run(st, {"meta": {"rng": 1}}), [])

    def test_keys_called_examples(self):
        st = ('Save `results.json`:\n```json\n{"weights": {"AAPL": float, "MSFT": float}}\n```\n'
              'The tickers shown are only examples; use the tickers in the data.\n')
        self.assertEqual(run(st, {"weights": {"AAPL": 0.5, "IBM": 0.5}}), [])

    def test_template_of_an_input_file(self):
        st = ('Read `/app/data/prices.json`:\n```json\n{"weights": {"AAPL": float, "MSFT": float}}\n```\n\n'
              'Save `/app/output/results.json`:\n```json\n{"weights": {"AAPL": float, "IBM": float}}\n```\n')
        self.assertEqual(run(st, {"weights": {"AAPL": 0.5, "IBM": 0.5}}), [])

    def test_template_of_another_output_file(self):
        st = ('Save `/app/output/other.json`:\n```json\n{"weights": {"AAPL": float, "MSFT": float}}\n```\n\n'
              'Save `/app/output/results.json` with a `weights` object keyed by ticker.\n')
        self.assertEqual(run(st, {"weights": {"AAPL": 0.5, "IBM": 0.5}}), [])

    def test_conflicting_templates(self):
        st = ('Save `results.json`:\n```json\n{"weights": {"AAPL": float, "MSFT": float}}\n```\n'
              'Later, `results.json` again:\n```json\n{"weights": {"AAPL": float, "IBM": float}}\n```\n')
        self.assertEqual(run(st, {"weights": {"AAPL": 0.5, "IBM": 0.5}}), [])

    def test_no_section_for_this_file(self):
        st = '```json\n{"weights": {"AAPL": float, "MSFT": float}}\n```\n'
        self.assertEqual(run(st, {"weights": {"AAPL": 0.5, "IBM": 0.5}}), [])

    def test_csv_ignored(self):
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "x.csv"
            p.write_text("a,b\n1,2\n")
            self.assertEqual(S.nested_key_problems(p, ST), [])


if __name__ == "__main__":
    unittest.main()
