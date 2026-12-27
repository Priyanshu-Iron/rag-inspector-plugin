# RAG Inspector 0.2.0

## Citation coverage

Use `--require-citations` to find answers with missing or empty citation lists. The evaluator reports these separately from citations that reference chunks outside the cutoff. The flag applies to every nonblank answer, including abstentions. Existing commands keep their previous behavior.

```sh
python3 scripts/evaluate.py -k 2 --require-citations examples/sample.jsonl
```

In the sample, line 2 cites a chunk below the cutoff and line 4 has no citations. Raising the cutoff to 3 resolves only the first finding.

## Benchmark and installation

- Compare two SQLite BM25 configurations with the [SciFact walkthrough](README.md#benchmark-a-retriever-on-scifact). The optional test checks 300 queries with and without injected faults.
- Install through the repository's Claude Code marketplace or load a local checkout. The evaluator still requires only Python 3.9+ and the standard library.
