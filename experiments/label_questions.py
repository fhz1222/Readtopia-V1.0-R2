"""Resolve hand-authored evidence quotes against the pinned PDF.js export."""
import argparse
import csv
import hashlib
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
FIELDNAMES = ["题号", "集合", "类别", "可回答", "问题", "检索范围", "必要要点或缺失条件", "状态"]
EVIDENCE = ["题号", "证据编号", "文档SHA256", "规范化版本", "文件页序", "起始偏移", "结束偏移", "原句", "前后文"]

# Each link is (file key, one-based file page, manually selected supporting quote).
DEVELOPMENT = [
    ("D01", "中文", "调查在哪种天气下做了几天？", "六月，六个无雨日", "zh", [
        ("zh", 1, "调查在六月的六个无雨日开展。"),
    ]),
    ("D02", "中文", "每天在哪两个时刻测水温？使用什么设备？", "上午八时、下午四时；同一支经校准的温度计", "zh", [
        ("zh", 1, "每天上午八时和下午四时各记录一次水温，所有读数使用同一支经校准的温度计。"),
    ]),
    ("D03", "中文", "两个站点的测量深度是否一致？", "两处都是水下十厘米", "zh", [
        ("zh", 1, "两处站点均在水面下十厘米处测量，因此比较的是相同深度的水温。"),
    ]),
    ("D04", "中文", "如何减少单次水温读数波动？", "一分钟内测三次，取中位数", "zh", [
        ("zh", 1, "重复读数在同一分钟内采集，最终记录采用三次读数的中位数，以减少单次读数波动的影响。"),
    ]),
    ("D05", "中文", "下午两处站点各自的平均温度是多少？比较可推广到什么时候？", "岸边23.4℃、开放水面25.1℃；仅这六个无雨日", "zh", [
        ("zh", 1, "岸边站在下午的平均水温为二十三点四摄氏度，开放水面站为二十五点一摄氏度。这个比较只适用于这六个无雨日。"),
    ]),
    ("D06", "中文", "第三天哪个站点的数据被剔除？原因是什么？", "第三天上午岸边站；探头在接触水面前启动计时", "zh", [
        ("zh", 2, "第三天上午的岸边站读数被排除，原因是探头在接触水面前启动了计时。"),
    ]),
    ("D07", "中文", "日照和水流能用本实验区分吗？报告做了显著性检验吗？", "不能区分二者各自的贡献；未做显著性检验", "zh", [
        ("zh", 1, "观测设计无法区分日照与水流各自对下午温差的贡献。"),
        ("zh", 2, "本报告没有采用显著性检验。"),
    ]),
    ("D08", "英文", "Which time standard did the two trail counters use?", "Both used UTC", "en", [
        ("en", 1, "Both devices logged timestamps in UTC, and the clocks were checked each morning against the same reference clock."),
    ]),
    ("D09", "英文", "What window qualified for the error analysis?", "Weekdays, 07:00–19:00", "en", [
        ("en", 1, "Only weekday observations between 07:00 and 19:00 were included in the error analysis."),
    ]),
    ("D10", "英文", "How long was a manual counting block, and who collected it?", "Ten minutes; two volunteers working from the same marker", "en", [
        ("en", 1, "Manual counts were collected in ten-minute blocks by two volunteers who worked from the same trail marker."),
    ]),
    ("D11", "英文", "How many of the 100 manual events did each gate register?", "Lower: 96; upper: 89", "en", [
        ("en", 1, "The lower gate registered 96 of 100 manual events. The upper gate registered 89 of 100 manual events under the same inclusion rule."),
    ]),
    ("D12", "英文", "How was one bicycle counted if both sensors registered it?", "As one event", "en", [
        ("en", 1, "A passing bicycle was counted as one event even when two sensors detected it."),
    ]),
    ("D13", "英文", "Why were minutes removed on day nine, how many, and from which devices?", "Branch at upper gate; 23 minutes; removed from both devices", "en", [
        ("en", 2, "On day nine, a fallen branch blocked the upper gate for twenty-three minutes. Those minutes were excluded from both devices to preserve a matched comparison."),
    ]),
    ("D14", "英文", "What tolerance was allowed when aligning timestamps?", "Two seconds", "en", [
        ("en", 2, "A secondary review aligned manual notes with sensor timestamps using a tolerance of two seconds."),
    ]),
    ("D15", "资料不足", "第二天的平均风速是多少？", "原文没有记录风速，缺少计算日均值的原始记录", "zh", []),
    ("D16", "资料不足", "How many unique individuals visited on day five?", "Identities were not recorded; passages cannot identify unique visitors", "en", []),
]


def label(rows, dataset, exports, sources, output):
    output.mkdir(parents=True, exist_ok=True)
    questions = []
    evidence = []
    for number, language, question, necessary, key, links in rows:
        questions.append([
            number, dataset, language, "是" if links else "否", question, sources[key].name,
            necessary, "已封存" if dataset == "封存" else "已标注",
        ])
        for index, (reference, page, quote) in enumerate(links, 1):
            export = exports[reference]
            document = export["pages"][page - 1]
            content = document["text"]
            if document["page"] != page or not quote or content.count(quote) != 1:
                raise ValueError(f"Select a unique, verbatim quote for {number}/{index}")
            start = content.index(quote)
            end = start + len(quote)
            context = json.dumps([content[max(0, start - 48):start], content[end:end + 48]], ensure_ascii=False)
            evidence.append([number, f"E{index}", export["sha"], export["version"], page, start, end, quote, context])
    return questions, evidence


def write(path, fields, rows):
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(fields)
        writer.writerows(rows)


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def export_for(directory, sources):
    exports = {}
    for key, source in sources.items():
        export = json.loads((directory / (key + ".json")).read_text(encoding="utf-8"))
        if export["sha"] != digest(source):
            raise ValueError(f"Re-export changed sample {source.name}")
        exports[key] = export
    return exports


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exports", type=Path, default=ROOT / ".local")
    parser.add_argument("--seal", action="store_true")
    parser.add_argument("--verify-seal", action="store_true")
    args = parser.parse_args()
    evaluations = ROOT / "evaluations"
    heldout = evaluations / "heldout"
    seal = evaluations / "heldout.sha256"
    names = ["held-zh.pdf", "held-en.pdf", "questions.csv", "evidence.csv"]
    if args.verify_seal:
        expected = seal.read_text(encoding="utf-8").splitlines()
        if [digest(heldout / name) + "  " + name for name in names] != expected:
            raise SystemExit("Held-out cohort checksum mismatch")
        print("Held-out cohort checksums verified")
        return
    if args.seal:
        if seal.exists():
            raise SystemExit("Held-out cohort is already sealed. Use --verify-seal.")
        private = json.loads((heldout / "labels.json").read_text(encoding="utf-8"))
        files = {key: heldout / (key + ".pdf") for key in ("held-zh", "held-en")}
        questions, evidence = label(private, "封存", export_for(args.exports, files), files, heldout)
        write(heldout / "questions.csv", FIELDNAMES, questions)
        write(heldout / "evidence.csv", EVIDENCE, evidence)
        seal.write_text("".join(digest(heldout / name) + "  " + name + "\n" for name in names), encoding="utf-8", newline="\n")
        return

    files = {"zh": ROOT / "output/pdf/lake-report-zh.pdf", "en": ROOT / "output/pdf/trail-report-en.pdf"}
    questions, evidence = label(DEVELOPMENT, "开发", export_for(args.exports, files), files, evaluations)
    existing = list(csv.reader((evaluations / "questions.csv").read_text(encoding="utf-8").splitlines()))
    for row in existing[1:]:
        if row[1] == "封存":
            row[4:7] = ["", "", ""]
            row[-1] = "已封存" if seal.exists() else "待封存"
        if row[1] != "开发":
            questions.append(row)
    write(evaluations / "questions.csv", FIELDNAMES, questions)
    write(evaluations / "evidence.csv", EVIDENCE, evidence)


if __name__ == "__main__":
    main()
