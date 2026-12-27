import io
import json
import os
import sqlite3
import unittest
from contextlib import closing
from zipfile import ZipFile

from examples.scifact import traces
from scripts.evaluate import evaluate, inspect


class SciFactTests(unittest.TestCase):
    def test_local_archive(self):
        try:
            with closing(sqlite3.connect(":memory:")) as db:
                db.execute("CREATE VIRTUAL TABLE docs USING fts5(text)")
        except sqlite3.OperationalError as exc:
            if "no such module: fts5" not in str(exc):
                raise
            self.skipTest(str(exc))

        def records(*rows):
            return "".join(json.dumps(row) + "\n" for row in rows)

        with ZipFile(io.BytesIO(), "w") as archive:
            archive.writestr("scifact/corpus.jsonl", records(
                dict(_id="b", title="Dogs", text="Dogs sleep 12 hours."),
                dict(_id="a", title="Cats", text="Cats sleep 14 hours."),
            ))
            archive.writestr("scifact/queries.jsonl", records(
                dict(_id="1", text='"cat" OR hours?'),
                dict(_id="2", text="fish"),
                dict(_id="train", text="dogs"),
            ))
            archive.writestr("scifact/qrels/test.tsv",
                             "query-id\tcorpus-id\tscore\n1\ta\t1\n1\tb\t0\n2\tb\t1\n")
            rows = list(traces(archive, stem=True))

        self.assertEqual([r["id"] for r in rows], ["1", "2"])
        self.assertEqual(rows[0]["relevant"], ["a"])
        self.assertEqual(rows[0]["answer"], "Cats sleep 14 hours.")
        self.assertEqual(rows[0]["citations"], ["a"])
        self.assertEqual(rows[1]["retrieved"], [])
        report = evaluate(io.StringIO(records(*rows)), 1)
        self.assertEqual(report["metrics"]["recall"], 0.5)
        self.assertEqual(report["flags"], {"no_results": 1, "retrieval_miss": 1})

    @unittest.skipUnless(os.getenv("SCIFACT_ZIP"), "set SCIFACT_ZIP for the full benchmark")
    def test_benchmark_faults(self):
        faults = ("citation_outside_top_k", "number_not_in_context", "duplicate_text")
        with ZipFile(os.environ["SCIFACT_ZIP"]) as archive:
            rows = list(traces(archive, stem=True))
        self.assertEqual(len(rows), 300)
        for i, row in enumerate(rows):
            with self.subTest(query=row["id"]):
                chunks = row["retrieved"]
                self.assertEqual(len(chunks), 10)
                self.assertIn(row["answer"], chunks[0]["text"])
                self.assertEqual(row["citations"], [chunks[0]["id"]])
                _, clean = inspect(row, 5)
                self.assertLessEqual(set(clean), {"retrieval_miss", "partial_recall"})
                if i % 3 == 0:
                    row["citations"] = [chunks[5]["id"]]
                elif i % 3 == 1:
                    row["answer"] += " 99999999999999."
                else:
                    chunks[4] = dict(chunks[0], id="copy")
                _, flagged = inspect(row, 5)
                self.assertEqual(set(flagged).intersection(faults), {faults[i % 3]})
