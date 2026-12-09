"""Retired-card trace check on synthetic trajectories (no model calls). Run: python3 -m unittest tests.test_trace_check"""
import json
import os
import sys
import tempfile
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "eval", "cards"))
import trace_check as T  # noqa: E402

INDEX = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "bench", "versions", "v20114", "qfref", "qfref", "entries", "index.json")
LINES, RETIRED, TITLES = T.load_index(INDEX)


def fake_task(cells, prompt="Solve the task."):
    """cells: list of (code, output). Writes trace/mini.traj.json in the mini-swe format the runs use."""
    d = os.path.join(tempfile.mkdtemp(), "task-x")
    os.makedirs(os.path.join(d, "trace"))
    msgs = [{"role": "system", "content": "You are an agent."}, {"role": "user", "content": prompt}]
    for i, (code, out) in enumerate(cells):
        msgs.append({"role": "assistant", "content": None,
                     "tool_calls": [{"id": f"c{i}", "function": {"arguments": json.dumps({"code": code})}}]})
        msgs.append({"role": "tool", "tool_call_id": f"c{i}", "content": json.dumps({"returncode": 0, "output": out})})
    json.dump({"messages": msgs}, open(os.path.join(d, "trace", "mini.traj.json"), "w"))
    return d


def check(cells, prompt="Solve the task."):
    return T.check_task(fake_task(cells, prompt), LINES, RETIRED, TITLES)


class TraceCheckTests(unittest.TestCase):
    def test_index_has_the_retired_cards(self):
        self.assertEqual(set(RETIRED), {"evt_pot_gpd", "bump_and_revalue"})
        self.assertTrue(all(TITLES[n].startswith("# ") for n in RETIRED))

    def test_show_query_hitting_a_retired_card_by_description_is_a_read(self):
        r = check([("import qfref\nqfref.show('generalized Pareto')", "...")])
        self.assertIn("evt_pot_gpd", {x["card"] for x in r["read"]})

    def test_show_by_exact_name_and_keyword_argument(self):
        r = check([("import qfref\nprint(qfref.show(name=\"bump_and_revalue\"))", "")])
        self.assertEqual([x["card"] for x in r["read"]], ["bump_and_revalue"])

    def test_show_of_other_cards_is_not_a_read(self):
        r = check([("import qfref\nqfref.show('hull_white')\nqfref.show('holdings_concentration_and_flows')", "")])
        self.assertEqual(r["read"], [])
        self.assertEqual([s["query"] for s in r["show_calls"]], ["hull_white", "holdings_concentration_and_flows"])
        self.assertEqual(r["unresolved"], [])

    def test_title_in_output_is_a_read_even_through_a_variable(self):
        title = TITLES["evt_pot_gpd"]
        r = check([("import qfref\nq = 'Pareto'\nqfref.show(q)", title + "\n...")])
        self.assertEqual(r["unresolved"], [{"cell": 1, "arg": "q"}])
        self.assertIn("title in the cell output", {x["how"] for x in r["read"]})

    def test_catalog_is_listed_not_read(self):
        r = check([("import qfref\nqfref.catalog()", "evt_pot_gpd: ... (merged into method_evt_pot_tail_risk ...)")])
        self.assertTrue(r["listed"])
        self.assertEqual(r["read"], [])

    def test_plot_show_is_ignored(self):
        r = check([("import matplotlib.pyplot as plt\nplt.show()", ""), ("fig.show('png')", "")])
        self.assertEqual(r["show_calls"], [])

    def test_card_in_the_first_prompt_is_attached(self):
        r = check([("x = 1", "")], prompt="Reference:\n" + TITLES["bump_and_revalue"] + "\n...")
        self.assertEqual(r["attached"], ["bump_and_revalue"])

    def test_reading_the_file_directly(self):
        r = check([("open('/opt/qfref/qfref/entries/evt_pot_gpd.md').read()", "")])
        self.assertIn("evt_pot_gpd.md in the code", {x["how"] for x in r["read"]})


if __name__ == "__main__":
    unittest.main()
