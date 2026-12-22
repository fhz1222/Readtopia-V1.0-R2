"""Export the project-supplied terrace and static character sheet for local use."""
import base64
import re
from io import BytesIO
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parents[1]
SOURCE = ROOT / "docs/Readtopia.html"
OUT = ROOT / ".local/week3-art"
ANIMALS = ("mochi", "moss", "blue", "sesame", "yolk", "tea", "chestnut", "rice")


def main():
    html = SOURCE.read_text(encoding="utf-8")
    layers = dict(re.findall(r"--(pet|land):url\(data:image/png;base64,([\w+/=]+)", html))
    OUT.mkdir(parents=True, exist_ok=True)
    with Image.open(BytesIO(base64.b64decode(layers["land"]))) as image:
        image.save(OUT / "terrace.webp", quality=88)
    with Image.open(BytesIO(base64.b64decode(layers["pet"]))) as sheet:
        w, h = sheet.size
        for i, key in enumerate((*ANIMALS, "sunflower")):
            x, y = i % 3, i // 3
            tile = sheet.crop((x * w // 3, y * h // 3, (x + 1) * w // 3, (y + 1) * h // 3))
            tile.thumbnail((260, 260))
            tile.save(OUT / (key + ".webp"), quality=90)
            if key in ANIMALS:
                tile.resize((64, 64)).save(OUT / (key + "-preview.png"))


if __name__ == "__main__":
    main()
