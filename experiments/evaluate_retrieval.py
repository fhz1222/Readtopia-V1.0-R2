"""Compare the three retrieval routes on development questions only."""
import csv
import json
import sys
import time
from pathlib import Path

from backend.app.config import ROOT
from backend.app.retrieval import Retriever, chunks


def covered(gold, results):
    lo, hi = int(gold["起始偏移"]), int(gold["结束偏移"])
    offsets = set()
    for source in results:
        if (source.sha == gold["文档SHA256"] and str(source.page) == gold["文件页序"]
                and source.version == gold["规范化版本"]):
            offsets.update(range(max(lo, source.start), min(hi, source.end)))
    return len(offsets) / (hi - lo) >= .8


def load_sources():
    by_book = {}
    for key, book in (("zh", "lake-report-zh.pdf"), ("en", "trail-report-en.pdf")):
        export = json.loads((ROOT / ".local" / (key + ".json")).read_text(encoding="utf-8"))
        by_book[book] = [c for p in export["pages"] for c in
                         chunks(export["sha"], p["text"], p["page"], p["reverseMap"])]
    return by_book


def main():
    directory = ROOT / "evaluations"
    gold = list(csv.DictReader((directory / "evidence.csv").open(encoding="utf-8", newline="")))
    questions = list(csv.DictReader((directory / "questions.csv").open(encoding="utf-8", newline="")))
    by_book = load_sources()
    model = Retriever()
    results = []
    for entry in questions:
        if entry["集合"] != "开发":
            continue
        qid = entry["题号"]
        evidence = [row for row in gold if row["题号"] == qid]
        began = time.perf_counter()
        ranked = model.rank(entry["问题"], by_book[entry["检索范围"]])
        if model.unavailable:
            raise SystemExit("Install the embedding cache before evaluating vector retrieval")
        result = {"id": qid, "ms": round((time.perf_counter() - began) * 1000), "required": len(evidence)}
        for method, top in zip(("bm25", "dense", "rrf"), ranked):
            missed = [row["证据编号"] for row in evidence if not covered(row, top)]
            result[method] = {"hit": len(evidence) - len(missed), "missed": missed}
        results.append(result)
    scored = [row for row in results if row["required"]]
    report = {
        "recall_at_5": {mode: round(sum(r[mode]["hit"] / r["required"] for r in scored) / len(scored), 4)
                        for mode in ("bm25", "dense", "rrf")},
        "questions": results,
    }
    output = Path(sys.argv[1]) if len(sys.argv) > 1 else directory / "week-2-retrieval.json"
    output.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(report["recall_at_5"])


if __name__ == "__main__":
    main()
