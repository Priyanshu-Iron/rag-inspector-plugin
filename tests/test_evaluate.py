import io
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

from scripts.evaluate import evaluate, inspect

ROOT = Path(__file__).resolve().parents[1]


def check(ids, k=2, **fields):
    return inspect(dict(id="query", retrieved=[{"id": item} for item in ids], **fields), k)


class TraceTests(unittest.TestCase):
    def test_sample(self):
        with (ROOT / "examples/sample.jsonl").open() as sample:
            report = evaluate(sample, 2)
            self.assertEqual((report["labeled"], report["rows"]), (3, 4))
            self.assertEqual(report["metrics"],
                             dict(hit_rate=0.666667, recall=0.5, precision=0.333333, mrr=0.5))
            self.assertEqual(report["example_lines"]["retrieval_miss"], [3])
            sample.seek(0)
            wider = evaluate(sample, 3)
            self.assertEqual(wider["metrics"]["recall"], 0.666667)
            self.assertNotIn("citation_outside_top_k", wider["flags"])
            self.assertEqual(wider["flags"]["number_not_in_context"], 1)

    def test_duplicate_ids_take_slots(self):
        score, flags = check(["a", "a", "b"], relevant=["a", "a", "b"])
        self.assertEqual(score, dict(hit_rate=1, recall=0.5, precision=0.5, mrr=1))
        self.assertEqual(set(flags), {"partial_recall", "duplicate_id"})

    def test_rank_and_missing_slots(self):
        score, _ = check(["x", "a"], k=4, relevant=["a"])
        self.assertEqual(score["mrr"], 0.5)
        self.assertEqual(score["precision"], 0.25)

    def test_missing_citations_opt_in(self):
        row = dict(id="query", retrieved=[{"id": "a"}], answer="A response.")
        self.assertEqual(inspect(row, 1)[1], [])
        for fields, expected in [
            ({}, ["missing_citations"]),
            ({"citations": []}, ["missing_citations"]),
            ({"citations": ["a"]}, []),
            ({"citations": ["b"]}, ["citation_outside_top_k"]),
            ({"answer": "   "}, []),
        ]:
            with self.subTest(fields=fields):
                _, flags = inspect(dict(row, **fields), 1, require_citations=True)
                self.assertEqual(flags, expected)

    def test_cli_requires_citations(self):
        cmd = [sys.executable, str(ROOT / "scripts/evaluate.py"), "--json",
               "-k", "2", "--require-citations", "--", str(ROOT / "examples/sample.jsonl")]
        report = json.loads(subprocess.check_output(cmd))
        self.assertEqual(report["example_lines"]["missing_citations"], [4])
        self.assertEqual(report["metrics"]["recall"], 0.5)

    def test_empty_and_unlabeled(self):
        self.assertEqual(check([]), (None, ["no_results"]))
        score, flags = check([], relevant=["a"])
        self.assertEqual(sum(score.values()), 0)
        self.assertIn("retrieval_miss", flags)
        self.assertIsNone(evaluate(io.StringIO('{"id":"x","retrieved":[]}'), 3)["metrics"])

    def test_number_scope_and_duplicates(self):
        row = dict(id="x", retrieved=[dict(id="a", text="Cost 5.5%"),
                                      dict(id="b", text="  cost   5.5% "),
                                      dict(id="c", text="20%")], answer="5.5% or 20%")
        self.assertEqual(inspect(row, 2)[1], ["duplicate_text", "number_not_in_context"])
        self.assertEqual(inspect(row, 3)[1], ["duplicate_text"])
        self.assertEqual(check(["x"], answer="20%")[1], ["number_check_unavailable"])

    def test_invalid_input(self):
        valid = dict(id="x", retrieved=[])
        for row in [None, {}, dict(valid, id=" "), dict(valid, relevant=[]),
                    dict(valid, citations="abc"), dict(valid, answer=2),
                    dict(valid, retrieved=[{"id": "a", "text": None}])]:
            with self.subTest(row=row), self.assertRaisesRegex(ValueError, "line 2"):
                evaluate(io.StringIO("\n" + json.dumps(row)), 2)
        with self.assertRaisesRegex(ValueError, "duplicate trace id"):
            evaluate(io.StringIO((json.dumps(valid) + "\n") * 2), 2)
        for stream, k in [("", 1), ("not json", 2), ("", 0)]:
            with self.assertRaises(ValueError):
                evaluate(io.StringIO(stream), k)

    def test_cli_does_not_echo_input(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp, "path with spaces.jsonl")
            cmd = [sys.executable, str(ROOT / "scripts/evaluate.py"), "--json", "--", str(path)]
            for raw, status in [('{"id":"PRIVATE","retrieved":[]}', 0), ("PRIVATE", 2)]:
                path.write_text(raw, encoding="utf-8")
                p = subprocess.run(cmd, cwd=tmp, capture_output=True, text=True)
                self.assertEqual(p.returncode, status)
                self.assertNotIn("PRIVATE", p.stdout + p.stderr)
                if not status:
                    self.assertEqual(json.loads(p.stdout)["rows"], 1)


if __name__ == "__main__":
    unittest.main()
