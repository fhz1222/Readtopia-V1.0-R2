import json
import math
import re
import threading
from collections import Counter, OrderedDict
from pathlib import Path

import jieba
import numpy as np
from fastapi import HTTPException
from sqlalchemy import text

from .config import NORMALIZATION, ROOT
from .documents import Anchor, find_book, original, paragraph_spans

MODEL = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"
CACHE = ROOT / ".local/embeddings"
LIMIT = 5
TERMS = re.compile(r"[\u3400-\u9fff]+|[A-Za-z0-9]+(?:[._:-][A-Za-z0-9]+)*")


def terms(value):
    for token in TERMS.findall(value):
        if token.isascii():
            yield token.lower()
        else:
            yield from jieba.cut_for_search(token, HMM=False)


def chunks(sha, content, page=None, reverse=None, *, window_start=0, window_end=None):
    for relative_start, relative_end in paragraph_spans(content[window_start:window_end], limit=300):
        start, end = window_start + relative_start, window_start + relative_end
        while start < end and (content[start].isspace() or (reverse is not None and not reverse[start])):
            start += 1
        while end > start and (content[end - 1].isspace() or (reverse is not None and not reverse[end - 1])):
            end -= 1
        if start == end:
            continue
        yield Anchor(
            sha=sha, page=page, version=NORMALIZATION if page else "txt-raw-v1",
            start=start, end=end, quote=content[start:end], before=content[max(0, start - 48):start],
            after=content[end:end + 48], first=reverse[start][0] if reverse else None,
            last=reverse[end - 1][1] if reverse else None, rects=[],
        )


def book_chunks(engine, directory, ask, *, through_anchor=None):
    page_limit = through_anchor.page if through_anchor else ask.through_page
    offset_limit = through_anchor.end if through_anchor and through_anchor.page is None else ask.through_offset
    with engine.connect() as connection:
        book = find_book(connection, ask.sha)
        if book["kind"] == "txt":
            if page_limit is not None:
                raise HTTPException(422, "TXT 使用字符范围")
            content = original(directory, book).read_bytes().decode("utf-8")
            return list(chunks(ask.sha, content[:offset_limit]))
        if offset_limit is not None or page_limit is None:
            raise HTTPException(422, "请选择 PDF 阅读范围")
        rows = list(connection.execute(text(
            "SELECT page,payload FROM pages WHERE sha=:sha AND version=:version AND page<=:last ORDER BY page"
        ), {"sha": ask.sha, "version": NORMALIZATION, "last": page_limit}))
    if not through_anchor and len(rows) != page_limit:
        raise HTTPException(409, "阅读范围尚未完成索引，请重试")
    result = []
    for number, payload in rows:
        raw = json.loads(payload)
        reverse = raw.get("reverseMap")
        if reverse is None:
            if through_anchor:
                continue
            raise HTTPException(409, "请重新索引此 PDF")
        end = through_anchor.end if through_anchor and number == page_limit else None
        result.extend(chunks(ask.sha, raw["text"][:end], number, reverse))
    return result


def keyword_rank(query, texts):
    docs = [Counter(terms(value)) for value in texts]
    avg = sum(sum(doc.values()) for doc in docs) / max(1, len(docs)) or 1
    scores = np.zeros(len(texts))
    for word in set(terms(query)):
        freq = sum(word in doc for doc in docs)
        if not freq:
            continue
        weight = math.log1p((len(docs) - freq + .5) / (freq + .5))
        for i, doc in enumerate(docs):
            if count := doc[word]:
                scores[i] += weight * count * 2.2 / (count + 1.2 * (.25 + .75 * sum(doc.values()) / avg))
    return [int(i) for i in np.argsort(-scores, kind="stable")[:15] if scores[i] > 0]


class Retriever:
    def __init__(self, cache: Path = CACHE):
        self.cache = cache
        self.model = None
        self.lock = threading.Lock()
        self.vectors = OrderedDict()
        self.unavailable = False

    def encode(self, values):
        from fastembed import TextEmbedding
        with self.lock:
            if self.model is None:
                self.model = TextEmbedding(MODEL, cache_dir=str(self.cache), threads=2, local_files_only=True)
            missing = list(dict.fromkeys(value for value in values if value not in self.vectors))
            self.vectors.update(zip(missing, self.model.embed(missing, batch_size=32)) if missing else [])
            matrix = np.array([self.vectors[value] for value in values], dtype=np.float32)
            for value in values:
                self.vectors.move_to_end(value)
            while len(self.vectors) > 8192:
                self.vectors.popitem(last=False)
            return matrix / np.maximum(np.linalg.norm(matrix, axis=1, keepdims=True), 1e-8)

    def rank(self, query, sources):
        if not sources:
            return [], [], []
        quotes = [source.quote for source in sources]
        lexical = keyword_rank(query, quotes)
        dense = []
        if not self.unavailable:
            try:
                matrix = self.encode([query, *quotes])
                scores = matrix[1:] @ matrix[0]
                dense = np.argsort(-scores, kind="stable")[:15].tolist()
            except (ValueError, OSError, RuntimeError):
                self.unavailable = True
        fused = Counter()
        for ranking in (lexical, dense):
            for i, index in enumerate(ranking, 1):
                fused[index] += 1 / (60 + i)
        ordered = [index for index, _ in fused.most_common()]
        def unique(ranking):
            seen = set()
            result = []
            for index in ranking:
                key = quotes[index]
                if key not in seen:
                    seen.add(key)
                    result.append(sources[index])
                if len(result) == LIMIT:
                    break
            return result

        return unique(lexical), unique(dense), unique(ordered)


if __name__ == "__main__":
    from fastembed import TextEmbedding
    model = TextEmbedding(MODEL, cache_dir=str(CACHE), threads=2)
    next(model.embed(["Readtopia"]))
    print("Local embedding model ready")
