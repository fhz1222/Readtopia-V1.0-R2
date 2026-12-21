"""Generate the original, fictional evaluation documents."""
import argparse
import json
from io import BytesIO
from pathlib import Path

from fontTools.ttLib import TTFont as VariableFont
from fontTools.varLib.instancer import instantiateVariableFont
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

ROOT = Path(__file__).resolve().parents[1]


def wrap(text, font, size, width, chinese):
    units = list(text) if chinese else text.split()
    joiner = "" if chinese else " "
    line = ""
    for unit in units:
        candidate = joiner.join(filter(None, (line, unit)))
        if line and pdfmetrics.stringWidth(candidate, font, size) > width:
            yield line
            line = unit
        else:
            line = candidate
    if line:
        yield line


def write_pdf(path, title, pages, chinese, *, chinese_font="ReadtopiaSC"):
    font = chinese_font if chinese else "Helvetica"
    ink = "#182D27"
    canvas = Canvas(str(path), pagesize=(612, 792), invariant=1, pageCompression=1)
    canvas.setTitle(title)
    canvas.setAuthor("Readtopia")
    for number, columns in enumerate(pages, 1):
        canvas.setStrokeColor("#B8CABE")
        canvas.line(45, 693, 567, 693)
        canvas.setFont(font, 11)
        canvas.setFillColor("#385F50")
        canvas.drawString(45, 738, "READTOPIA   /   " + ("评测样本 · 虚构观测" if chinese else "EVALUATION SAMPLE / FICTIONAL DATA"))
        canvas.setFont(font, 24)
        canvas.setFillColor(ink)
        canvas.drawString(45, 706, title)
        for column, paragraphs in enumerate(columns):
            left = 45 + column * 275
            width = 510 if chinese else 244
            y = 654
            for paragraph in paragraphs:
                if paragraph.startswith("# "):
                    canvas.setFillColor("#237854")
                    canvas.setFont(font, 14)
                    canvas.drawString(left, y, paragraph[2:])
                    y -= 28
                    continue
                canvas.setFillColor(ink)
                canvas.setFont(font, 12)
                for line in wrap(paragraph, font, 12, width, chinese):
                    canvas.drawString(left, y, line)
                    y -= 18
                y -= 18
            if y < 60:
                raise ValueError(f"Text overflow in {path.name}, page {number}, column {column + 1}")
        canvas.setFont(font, 10)
        canvas.setFillColor("#385F50")
        canvas.drawRightString(567, 40, f"{number:02d}")
        canvas.showPage()
    canvas.save()


ZH = [
    [[
        "# 观测设计",
        "调查在六月的六个无雨日开展。每天上午八时和下午四时各记录一次水温，所有读数使用同一支经校准的温度计。",
        "岸边站位于树荫下，开放水面站位于栈桥外侧。两处站点均在水面下十厘米处测量，因此比较的是相同深度的水温。",
        "未记录风速。重复读数在同一分钟内采集，最终记录采用三次读数的中位数，以减少单次读数波动的影响。",
        "# 初步结果",
        "岸边站在下午的平均水温为二十三点四摄氏度，开放水面站为二十五点一摄氏度。这个比较只适用于这六个无雨日。",
        "上午两处站点的平均温差没有超过零点五摄氏度。观测设计无法区分日照与水流各自对下午温差的贡献。",
    ]],
    [[
        "# 数据质量",
        "第三天上午的岸边站读数被排除，原因是探头在接触水面前启动了计时。记录中保留原始读数及剔除原因。",
        "未记录风速。因为缺少这项数据，报告无法判断风速变化是否与温差同步。",
        "本报告没有采用显著性检验。下次观测计划延长至四周，并增加阴雨日和有风日。",
        "# 冬季记录附页",
        "冬季附页仅记录设备保养事项。探头每月使用去离子水清洗一次，使用后存放在室内。",
    ]],
]

EN = [
    [
        [
            "# Setup",
            "The pilot compared two motion counters along a forest trail. Both devices logged timestamps in UTC, and the clocks were checked each morning against the same reference clock.",
            "The observation window lasted fourteen days. Only weekday observations between 07:00 and 19:00 were included in the error analysis.",
            "Rainfall was not logged. Manual counts were collected in ten-minute blocks by two volunteers who worked from the same trail marker.",
        ],
        [
            "# Findings",
            "The lower gate registered 96 of 100 manual events. The upper gate registered 89 of 100 manual events under the same inclusion rule.",
            "False triggers were reported separately from missed events. A passing bicycle was counted as one event even when two sensors detected it.",
            "Rainfall was not logged. The authors therefore did not estimate a rainy-day error rate.",
        ],
    ],
    [
        [
            "# Quality control",
            "On day nine, a fallen branch blocked the upper gate for twenty-three minutes. Those minutes were excluded from both devices to preserve a matched comparison.",
            "A secondary review aligned manual notes with sensor timestamps using a tolerance of two seconds.",
        ],
        [
            "# Limits",
            "The pilot did not record visitor identities. The counts describe passages and cannot estimate how many unique individuals used the trail.",
            "A future study would add an independent reference counter. The goal of this pilot was to document procedures and identify sources of error.",
        ],
    ],
]


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--font", type=Path, default=ROOT / ".local/NotoSansSC.ttf")
    parser.add_argument("--heldout", type=Path)
    args = parser.parse_args()
    with VariableFont(args.font) as font:
        static = BytesIO()
        instantiateVariableFont(font, {"wght": 400}, inplace=True).save(static)
        static.seek(0)
        pdfmetrics.registerFont(TTFont("ReadtopiaSC", static))
    output = ROOT / "output/pdf"
    output.mkdir(parents=True, exist_ok=True)
    write_pdf(output / "lake-report-zh.pdf", "湖畔水温观测记录", ZH, True)
    write_pdf(output / "trail-report-en.pdf", "Trail Sensor Pilot", EN, False)
    if args.heldout:
        pdfmetrics.registerFont(TTFont("ReadtopiaSCOriginal", str(args.font)))
        folder = args.heldout.parent
        for key, spec in json.loads(args.heldout.read_text(encoding="utf-8")).items():
            write_pdf(folder / (key + ".pdf"), spec["title"], spec["pages"], spec["chinese"],
                      chinese_font="ReadtopiaSCOriginal")
