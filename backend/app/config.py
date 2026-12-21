import os
import re
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[2]
NORMALIZATION = "pdfjs-5.4.624-n1"
MAX_UPLOAD = 32 * 1024 * 1024
MAX_SOURCE_LENGTH = 6000
SAMPLE_FILES = {
    "zh": ROOT / "output/pdf/lake-report-zh.pdf",
    "en": ROOT / "output/pdf/trail-report-en.pdf",
    "txt": ROOT / "evaluations/samples/reading-note.txt",
}


@dataclass(frozen=True)
class Settings:
    data: Path = field(default_factory=lambda: Path(os.getenv("READTOPIA_DATA", ROOT / "data")).resolve())
    port: int = field(default_factory=lambda: int(os.getenv("READTOPIA_PORT", "8765")))
    ollama: str = field(default_factory=lambda: os.getenv("READTOPIA_OLLAMA", "http://127.0.0.1:11434"))
    model: str = field(default_factory=lambda: os.getenv("READTOPIA_MODEL", "qwen3.5:4b-q4_K_M"))

    def __post_init__(self):
        endpoint = urlsplit(self.ollama)
        if (
            endpoint.scheme != "http" or endpoint.hostname != "127.0.0.1"
            or not endpoint.port or endpoint.netloc != f"127.0.0.1:{endpoint.port}"
            or endpoint.path or endpoint.query or endpoint.fragment
        ):
            raise ValueError("READTOPIA_OLLAMA must be a bare http://127.0.0.1:<port> URL")
        if not re.fullmatch(r"[\w.-]+(?::[\w.-]+)?", self.model, re.ASCII) or "cloud" in self.model.lower():
            raise ValueError("READTOPIA_MODEL must name a local model")
        if not 1024 <= self.port <= 65535:
            raise ValueError("READTOPIA_PORT is out of range")

    @property
    def origin(self):
        return f"http://127.0.0.1:{self.port}"
