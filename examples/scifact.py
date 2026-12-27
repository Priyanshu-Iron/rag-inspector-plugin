"""Generate ranked JSONL traces from the BEIR SciFact test split using SQLite FTS5."""
import argparse
import csv
import io
import json
import re
import sqlite3
from collections import defaultdict
from contextlib import closing
from pathlib import Path
from zipfile import BadZipFile, ZipFile


def retrieve(db, claim):
    # Quote each term so punctuation and FTS operators in claims are data.
    terms = dict.fromkeys(re.findall(r"[^\W_]+", claim.lower()))
    if not terms:
        return []
    expression = " OR ".join(f'"{term}"' for term in terms)
    results = db.execute(
        "SELECT id, title, text FROM docs WHERE docs MATCH ? ORDER BY bm25(docs), id LIMIT 10",
        (expression,),
    )
    return [{"id": key, "text": title + "\n" + text} for key, title, text in results]


def extract(claim, text):
    """Pick the first sentence with the most distinct words in common with the claim."""
    words = set(re.findall(r"\w+", claim.lower()))
    sentences = re.split(r"(?<=[.!?])\s+|\n", text)
    return max(sentences, key=lambda s: len(words.intersection(re.findall(r"\w+", s.lower()))))


def traces(archive, stem=False):
    with archive.open("scifact/qrels/test.tsv") as labels:
        relevant = defaultdict(set)
        for row in csv.DictReader(io.TextIOWrapper(labels, encoding="utf-8"), delimiter="\t"):
            if int(row["score"]) > 0:
                relevant[row["query-id"]].add(row["corpus-id"])

    with closing(sqlite3.connect(":memory:")) as db:
        tokenizer = "porter unicode61" if stem else "unicode61"
        db.execute("CREATE VIRTUAL TABLE docs USING fts5("
                   f"id UNINDEXED, title, text, tokenize='{tokenizer}')")
        with archive.open("scifact/corpus.jsonl") as corpus:
            db.executemany("INSERT INTO docs VALUES (?, ?, ?)", (
                (doc["_id"], doc["title"], doc["text"]) for doc in map(json.loads, corpus)
            ))

        with archive.open("scifact/queries.jsonl") as queries:
            for query in map(json.loads, queries):
                qid = query["_id"]
                if qid not in relevant:
                    continue
                chunks = retrieve(db, query["text"])
                trace = {"id": qid, "relevant": sorted(relevant.pop(qid)), "retrieved": chunks}
                if chunks:
                    trace["answer"] = extract(query["text"], chunks[0]["text"])
                    trace["citations"] = [chunks[0]["id"]]
                yield trace
        if relevant:
            raise ValueError("missing test queries in queries.jsonl")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="path to BEIR's scifact.zip")
    parser.add_argument("--stem", action="store_true", help="use the Porter stemmer")
    args = parser.parse_args()
    try:
        with ZipFile(args.archive) as archive:
            for trace in traces(archive, args.stem):
                print(json.dumps(trace))
    except (BadZipFile, OSError, KeyError, ValueError, sqlite3.Error) as exc:
        parser.error(str(exc))


if __name__ == "__main__":
    main()
