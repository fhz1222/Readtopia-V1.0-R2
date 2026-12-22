"""Capture local model answers and source excerpts for manual development-set review."""
import asyncio
import csv
import json
from datetime import datetime

from backend.app.companion import Companion
from backend.app.config import ROOT, Settings
from backend.app.documents import BookAsk
from backend.app.retrieval import Retriever
from backend.app.streaming import StreamChat
from experiments.evaluate_retrieval import load_sources


async def main():
    settings = Settings()
    companion = Companion(settings)
    if companion.status()["state"] != "ready":
        raise SystemExit("Start Ollama and install the configured local model before running this audit")
    service = StreamChat(settings, companion, Retriever())
    books = load_sources()
    results = []
    with (ROOT / "evaluations/questions.csv").open(encoding="utf-8", newline="") as file:
        questions = list(csv.DictReader(file))
    for row in questions:
        if row["集合"] != "开发":
            continue
        sources = books[row["检索范围"]]
        ask = BookAsk(sha=sources[0].sha, question=row["问题"], through_page=max(s.page for s in sources))
        record = {"id": row["题号"], "necessary": row["必要要点或缺失条件"], "claims": [], "status": []}
        async for frame in service.events(ask, sources):
            kind, data = frame.strip().split("\ndata: ", 1)
            obj = json.loads(data)
            if kind == "event: claim":
                record["claims"].append([obj["claim"]["explanation"], {k: v["quote"] for k, v in obj["citations"].items()}])
            elif kind == "event: status":
                record["status"].append(obj["message"])
            elif kind == "event: result":
                record["state"] = obj["state"]
        results.append(record)
        print(record["id"], record["state"], flush=True)
    output = ROOT / ".local/week-2-answers.json"
    output.write_text(json.dumps({
        "run": datetime.now().astimezone().strftime("W2-%Y%m%d-%H%M%S"),
        "model": settings.model, "questions": results,
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(output)


if __name__ == "__main__":
    asyncio.run(main())
