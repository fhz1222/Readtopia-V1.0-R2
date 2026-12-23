def card_source(anchor):
    return ":".join(str(anchor[field]) for field in ("sha", "version", "page", "start", "end"))
