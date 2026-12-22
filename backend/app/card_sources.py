import re


def card_source(anchor):
    return ":".join(str(anchor[field]) for field in ("sha", "version", "page", "start", "end"))


def recall_prompt(quote):
    sentence = re.split(r"[。！？!?]|\.(?=\s|$)", " ".join(quote.split()), maxsplit=1)[0]
    if len(sentence) < 10:
        return "回想一下，这段原文说了什么？"
    sentence = sentence[:100]
    words = sentence.split()
    stem = " ".join(words[:-3]) if len(words) >= 7 else sentence[:len(sentence) * 2 // 3]
    return "补全这段原文开头：" + stem + "……"
