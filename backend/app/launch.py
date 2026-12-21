import sys
import threading
import time
import webbrowser
from urllib.request import ProxyHandler, build_opener

from .config import Settings
from .main import run


def open_when_ready(url):
    opener = build_opener(ProxyHandler({}))
    for _ in range(60):
        try:
            with opener.open(url, timeout=1):
                webbrowser.open(url)
                return
        except OSError:
            time.sleep(0.25)


if __name__ == "__main__":
    settings = Settings()
    if "--browser" in sys.argv:
        threading.Thread(target=open_when_ready, args=(settings.origin,), daemon=True).start()
    run()
