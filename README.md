# RAG Inspector

Compare a retriever’s ranked results with expected chunk IDs. Inspect missed evidence, repeated chunks, broken citation references and numbers that need a second look. The evaluator runs locally with Python 3.9+ and the standard library. Use it in a terminal, in CI or as a Claude Code skill.

## Try it

From this folder, compare two cutoffs on the same four synthetic traces.

```sh
python3 scripts/evaluate.py -k 2 examples/sample.jsonl
python3 scripts/evaluate.py -k 3 --json examples/sample.jsonl
```

At k=2, three traces have relevance labels. Two find at least one expected chunk. Mean recall is 0.5000 and MRR is 0.5000. At k=3, recall rises to 0.6667 because the missing express shipping policy enters the context. The answer still mentions a delivery time that neither policy gives. The support trace still misses the expected hours because both retrieved chunks repeat the same contact instructions.

## Install in Claude Code

Run this command in Claude Code 2.1.275 or later.

```text
/plugin install rag-inspector --marketplace Priyanshu-Iron/rag-inspector-plugin
```

To try a checkout without installing it, start a local session from this directory.

```sh
claude --plugin-dir "$PWD"
```

From a checkout, enter the following in Claude Code. For an installed copy, replace the example path with the path to a local trace.

```text
/rag-inspector:inspect examples/sample.jsonl 2
```

The skill asks Claude Code to run the evaluator and explain the summary. Approve the local command if prompted. The evaluator reads the trace locally and prints aggregate metrics, counts and line numbers. It makes no network requests. Claude Code can send your prompt, file path and summary to your configured provider. Use the Python command alone for offline analysis.

## Bring a trace

Use UTF-8 JSON Lines with one object per request. Put the best match first. Use the same chunk IDs across rankings, labels and citations. Pass only chunks eligible for context, in the order being evaluated.

```json
{"id":"q1","retrieved":[{"id":"p1","text":"Shipping takes 5 days."}],"relevant":["p1"],"answer":"Shipping takes 3 days.","citations":["p1"]}
```

| Field | Meaning |
| --- | --- |
| `id` | Unique nonblank request ID string. |
| `retrieved` | Required array of objects with a string `id` and optional string `text`. Empty arrays count as no results. |
| `relevant` | Optional nonempty list of expected chunk IDs. Omit for unlabeled queries. |
| `answer` | Optional answer string for checking numeric literals. |
| `citations` | Optional list of chunk IDs referenced by the answer. |

If answers must cite evidence, run `python3 scripts/evaluate.py --require-citations -k 2 examples/sample.jsonl` or append `--require-citations` to the skill invocation. The `missing_citations` flag counts nonblank answers with an absent or empty citation list. This includes abstentions such as the fourth sample. A citation outside the cutoff is reported separately. Map inline references to chunk IDs before evaluation and remove citation markers from the answer to keep them out of numeric checks.

## Reading a report

The cutoff defaults to 5. Scores are averages over labeled queries only. Each relevant chunk earns credit once. Duplicates still occupy rank positions.

| Metric | Per-query calculation at k |
| --- | --- |
| Hit rate | 1 when at least one expected ID appears, otherwise 0 |
| Recall | Distinct expected IDs found divided by distinct expected IDs |
| Precision | Distinct expected IDs found divided by k. Unfilled slots earn no credit. |
| MRR | Reciprocal of the first relevant rank, or 0 on a miss |

Each flag counts affected queries, with at most five example file line numbers. Repeated text is compared after case folding and whitespace normalization. A citation outside the cutoff may simply need a larger context. Number checks compare literal tokens against all top-k text and skip incomplete contexts. Dates, units, formatting and arithmetic can produce false alarms. These checks cannot establish factual correctness, semantic support or an overall hallucination rate.

Malformed input exits with status 2. Findings alone return 0. Compare JSON metrics for the same query set and cutoff before changing a retriever.

## Benchmark a retriever on SciFact

The [SciFact example](examples/scifact.py) runs SQLite FTS5 BM25 over 5,183 scientific documents for the 300 labeled test claims in [BEIR](https://github.com/beir-cellar/beir). Each title and abstract forms one chunk. The example retrieves ten chunks, extracts a sentence from the first result by word overlap and cites that result. Relevance labels are used for scoring only.

Download the public archive once. The remaining commands work offline with Python and SQLite built with FTS5. Generated traces contain document text, so keep them outside the plugin directory.

```sh
work=$(mktemp -d)
curl -fL https://public.ukp.informatik.tu-darmstadt.de/thakur/BEIR/datasets/scifact.zip -o "$work/scifact.zip"
python3 examples/scifact.py "$work/scifact.zip" > "$work/baseline.jsonl"
python3 examples/scifact.py --stem "$work/scifact.zip" > "$work/stem.jsonl"
python3 scripts/evaluate.py -k 5 "$work/baseline.jsonl"
python3 scripts/evaluate.py -k 5 "$work/stem.jsonl"
```

Measured with SQLite 3.50.4 on the same queries at **k = 5**.

| BM25 tokenizer | Hit rate | Recall | Precision | MRR | Misses | Partial recall |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Unicode61 | 0.7533 | 0.7276 | 0.1580 | 0.6269 | 74 | 16 |
| Unicode61 with Porter stemming | 0.7633 | 0.7443 | 0.1607 | 0.6404 | 71 | 12 |

Stemming recovered 12 misses and lost 9 previous hits. Raising the stemmed cutoff to 10 reduced misses to 46 and lowered precision to 0.0907. These scores measure retrieval against SciFact labels. A sentence can match its cited text and still come from the wrong document.

To exercise the checks, run the full test suite with the archive. The integration test checks the original 300 stemmed traces and then introduces one fault per trace in memory. It tests 100 rank-six citations at k = 5, 100 added numbers and 100 duplicate passages.

```sh
SCIFACT_ZIP="$work/scifact.zip" python3 -m unittest discover -s tests -v
```

## Verify locally

```sh
python3 -m unittest discover -s tests -v
claude plugin validate . --profile directory --strict
claude plugin validate .claude-plugin/plugin.json --strict
```

## License

[MIT](LICENSE) © 2026 Priyanshu Kumar Singh.
