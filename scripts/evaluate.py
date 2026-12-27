"""Offline evaluation of ranked RAG traces. No dependencies beyond Python 3.9+."""
import argparse
import json
import re
import sys
from collections import Counter
from pathlib import Path
from statistics import mean

NUMBER = re.compile(r"(?<!\w)[+-]?\d+(?:[.,]\d+)*%?(?!\w)")
METRICS = ("hit_rate", "recall", "precision", "mrr")


def require(condition, message):
    if not condition:
        raise ValueError(message)


def valid_id(value):
    return isinstance(value, str) and bool(value.strip())


def id_set(row, key):
    values = row[key]
    require(isinstance(values, list) and all(map(valid_id, values)),
            f"{key} must be an array of nonblank string IDs")
    return set(values)


def inspect(row, k, *, require_citations=False):
    require(isinstance(row, dict), "expected a JSON object")
    require(valid_id(row.get("id")), "expected a nonblank string id")
    chunks = row.get("retrieved")
    require(isinstance(chunks, list), "retrieved must be an array")
    for chunk in chunks:
        require(isinstance(chunk, dict) and valid_id(chunk.get("id")),
                "each retrieved chunk needs a nonblank string id")
        require(isinstance(chunk.get("text", ""), str), "chunk text must be a string")

    top = chunks[:k]
    ranked = [chunk["id"] for chunk in top]
    found = set(ranked)
    texts = [chunk.get("text", "") for chunk in top]
    normalized = [" ".join(t.casefold().split()) for t in texts if t.strip()]
    flags = []
    if not top:
        flags.append("no_results")
    if len(found) < len(top):
        flags.append("duplicate_id")
    if len(set(normalized)) < len(normalized):
        flags.append("duplicate_text")

    metrics = None
    if "relevant" in row:
        expected = id_set(row, "relevant")
        require(expected, "relevant must be nonempty or omitted for unlabeled rows")
        hits = len(found & expected)
        first = next((i for i, value in enumerate(ranked, 1) if value in expected), None)
        metrics = dict(hit_rate=int(hits > 0), recall=hits / len(expected),
                       precision=hits / k, mrr=1 / first if first else 0)
        if not hits:
            flags.append("retrieval_miss")
        elif hits < len(expected):
            flags.append("partial_recall")

    citations = id_set(row, "citations") if "citations" in row else set()
    if citations - found:
        flags.append("citation_outside_top_k")
    answer = row.get("answer", "")
    require(isinstance(answer, str), "answer must be a string")
    if require_citations and answer.strip() and not citations:
        flags.append("missing_citations")
    numbers = set(NUMBER.findall(answer))
    if numbers:
        if len(normalized) != len(top) or not top:
            flags.append("number_check_unavailable")
        elif numbers - set(NUMBER.findall("\n".join(texts))):
            flags.append("number_not_in_context")
    return metrics, flags


def evaluate(stream, k, *, require_citations=False):
    require(k > 0, "k must be positive")
    seen, scores, flags = set(), [], Counter()
    examples = {}
    for line, raw in enumerate(stream, 1):
        if not raw.strip():
            continue
        try:
            row = json.loads(raw)
            metrics, findings = inspect(row, k, require_citations=require_citations)
            require(row["id"] not in seen, "duplicate trace id")
        except json.JSONDecodeError as exc:
            raise ValueError(f"line {line}: invalid JSON at column {exc.colno}") from None
        except ValueError as exc:
            raise ValueError(f"line {line}: {exc}") from None
        seen.add(row["id"])
        if metrics is not None:
            scores.append(metrics)
        flags.update(findings)
        for flag in findings:
            sample = examples.setdefault(flag, [])
            if len(sample) < 5:
                sample.append(line)
    require(seen, "no trace rows found")
    return {
        "rows": len(seen), "labeled": len(scores), "k": k,
        "metrics": {key: round(mean(s[key] for s in scores), 6)
                    for key in METRICS} if scores else None,
        "flags": dict(flags.most_common()), "example_lines": examples,
    }


def render(report):
    lines = [f"RAG Inspector | top {report['k']} | {report['rows']} traces | "
             f"{report['labeled']} labeled"]
    if report["metrics"]:
        lines.extend(f"{key:12} {value:.4f}" for key, value in report["metrics"].items())
    else:
        lines.append("Retrieval metrics unavailable (no relevance labels).")
    for flag, count in report["flags"].items():
        examples = ", ".join(map(str, report["example_lines"][flag]))
        lines.append(f"{flag}: {count} (lines {examples})")
    if not report["flags"]:
        lines.append("No checks flagged a row.")
    return "\n".join(lines)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path)
    parser.add_argument("-k", "--k", type=int, default=5, help="rank cutoff (default 5)")
    parser.add_argument("--json", action="store_true", help="emit a JSON summary")
    parser.add_argument("--require-citations", action="store_true",
                        help="flag nonblank answers without citation IDs")
    args = parser.parse_args()
    try:
        with args.trace.open(encoding="utf-8-sig") as stream:
            report = evaluate(stream, args.k, require_citations=args.require_citations)
    except UnicodeDecodeError:
        parser.error("expected a UTF-8 trace")
    except OSError as exc:
        parser.error(f"cannot read trace: {exc.strerror}")
    except ValueError as exc:
        parser.error(str(exc))
    print(json.dumps(report, indent=2) if args.json else render(report))


if __name__ == "__main__":
    main()
