"""Acceptance test for Jianpu Studio.

Runs the converter on the three real Score Studio works, checks the hard
requirements, renders the deliverables and writes docs/ACCEPTANCE.md.

    python engine/acceptance.py

Exit code 0 only when every hard check passes.
"""

from __future__ import annotations

import json
import os
import re
import sys
import time
import xml.etree.ElementTree as ET
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))

import jianpu_engine as engine  # noqa: E402

WORKSPACE = HERE.parents[2]
SCORE_DATA = WORKSPACE / "score-studio-data" / "works"
DELIVERABLES = WORKSPACE / "deliverables" / "简谱工作室"
DOCS = HERE.parent / "docs"

WORKS = [
    ("wmxkk8hgq2b88", "测试 A"),
    ("wmxkk8kyh186a", "测试 B"),
    ("wmxkk8lc550f4", "测试 C"),
]

checks = []


def check(check_id, requirement, expected, actual, status):
    checks.append({
        "id": check_id, "requirement": requirement,
        "expected": expected, "actual": actual, "status": status,
    })
    mark = "PASS" if status == "PASS" else ("FAIL" if status == "FAIL" else "INFO")
    print("[%s] %s · %s" % (mark, check_id, requirement))
    if status != "PASS":
        print("       expected: %s" % expected)
        print("       actual  : %s" % actual)


def safe(text):
    return re.sub(r'[\\/:*?"<>|]+', "_", str(text or "jianpu")).strip()


def main():
    started = time.time()
    DELIVERABLES.mkdir(parents=True, exist_ok=True)
    DOCS.mkdir(parents=True, exist_ok=True)
    report = {"generatedAt": time.strftime("%Y-%m-%dT%H:%M:%S"), "works": [], "checks": checks}

    for work_id, expected_title in WORKS:
        score_path = SCORE_DATA / work_id / "score.json"
        if not score_path.exists():
            check(work_id, "样例存在", str(score_path), "缺失", "FAIL")
            continue
        score = engine.load_score(str(score_path))
        model = engine.convert(score, work_id=work_id, source_path=str(score_path))
        summary = engine.summarize(model)
        info = engine.paginate_systems(model, 22, 1642, 1160)
        stats = summary["stats"]
        # Published reports use generic labels; the real title stays in the local score data.
        title = expected_title
        print("\n==== %s · %s (%s) ====" % (expected_title, title, work_id))

        # ---- A1 measure count
        score_measures = len(score.get("measures") or [])
        check("A1-" + work_id, "简谱小节数 = score.json 小节数（%s）" % title,
              score_measures, stats["measures"], "PASS" if score_measures == stats["measures"] else "FAIL")

        # ---- A2 declared beats per measure match the time signature
        bad_ts = []
        for measure in model["measures"]:
            num, den = measure["timeSignature"]
            declared = num * 4.0 / den
            if abs(declared - measure["beats"]) > 1e-6:
                bad_ts.append(measure["index"])
        check("A2-" + work_id, "每小节拍数 = 拍号（%s，%d 小节）" % (summary["time"]["label"], len(model["measures"])),
              "全部一致", "不一致小节 " + str(len(bad_ts)), "PASS" if not bad_ts else "FAIL")

        # ---- A3 notes == sum of pitches (selected parts)
        note_events = [e for e in score.get("events") or []
                       if e.get("kind") == "note" and e.get("partId") in {p["id"] for p in summary["parts"]}]
        pitch_total = sum(len(e.get("pitches") or []) for e in note_events)
        check("A3-" + work_id, "音符数 = 所有和弦音的个数（%s）" % title,
              pitch_total, stats["notes"], "PASS" if pitch_total == stats["notes"] else "FAIL")

        # ---- A4 lyric cells == events that carry a lyric
        lyric_events = [e for e in score.get("events") or []
                        if e.get("lyric") and e.get("partId") in {p["id"] for p in summary["parts"]}]
        check("A4-" + work_id, "歌词数 = 带歌词的音符事件数（%s）" % title,
              len(lyric_events), stats["lyrics"], "PASS" if len(lyric_events) == stats["lyrics"] else "FAIL")

        # ---- A5 line kinds
        line_labels = [line["label"] for line in summary["lines"]]
        if work_id == "wmxkk8hgq2b88":
            expected_lines = 6
            kind_note = "SATB 四行 + 钢琴上下两行"
        elif work_id == "wmxkk8kyh186a":
            expected_lines = 4
            kind_note = "SATB 四行"
        else:
            expected_lines = 5
            kind_note = "3 个有声部的合唱行 + 钢琴上下两行（Soprano 声部 0 音符不显示）"
        check("A5-" + work_id, "声部分行（%s）" % kind_note,
              expected_lines, "%d 行：%s" % (len(line_labels), " / ".join(line_labels)),
              "PASS" if len(line_labels) == expected_lines else "FAIL")


        # ---- A7 key signature and key-name disagreement warning
        if work_id == "wmxkk8hgq2b88":
            has_warning = any("C major" in warning for warning in summary["warnings"])
            check("A7-" + work_id, "调号 3 个降号 → 1 = Eb，并提示识谱调名 C major 冲突",
                  "1 = Eb 且含冲突提示", summary["key"]["label"] + " / " + str(has_warning),
                  "PASS" if summary["key"]["label"] == "1 = Eb" and has_warning else "FAIL")

        # ---- A8 every jianpu degree is 1..7 and octave dots are sane
        degrees = set()
        octaves = set()
        for measure_index, lines in model["measureLines"].items():
            for line_id, entry in lines.items():
                for cell in entry["cells"]:
                    for tone in cell["tones"]:
                        degrees.add(tone["d"])
                        octaves.add(tone["oct"])
        legal = degrees <= set(range(1, 8))
        check("A8-" + work_id, "音级只能是 1–7，八度点范围 -4…+4（%s）" % title,
              "1..7 / -4..4", "音级 %s / 八度 %s" % (sorted(degrees), sorted(octaves)),
              "PASS" if legal and max(abs(value) for value in octaves) <= 4 else "FAIL")

        # ---- A9 page-0 SVG is well-formed and carries header text
        svg = engine.render_svg(model, font=22, page=0)
        path0 = HERE / (".check-" + work_id + "-p0.svg")
        path0.write_text(svg, encoding="utf-8")
        try:
            ET.fromstring(svg)
            xml_ok = True
        except ET.ParseError as error:
            xml_ok = False
            xml_error = str(error)
        header_ok = (summary["key"]["label"] in svg and summary["time"]["label"] in svg
                     and (summary["work"]["title"] or "") in svg)
        check("A9-" + work_id, "第 1 页 SVG 非空、XML 可解析、含标题/调号/拍号",
              "non-empty + XML ok + header", "bytes=%d, xml=%s, header=%s" % (len(svg), xml_ok, header_ok),
              "PASS" if len(svg) > 2000 and xml_ok and header_ok else "FAIL")

        # ---- A10 full SVG deliverable
        full_svg = engine.render_svg(model, font=22, page=None)
        svg_name = safe(title) + "_简谱.svg"
        svg_path = DELIVERABLES / svg_name
        svg_path.write_text(full_svg, encoding="utf-8")
        try:
            ET.parse(str(svg_path))
            full_xml_ok = True
            full_xml_error = ""
        except ET.ParseError as error:
            full_xml_ok = False
            full_xml_error = str(error)
        check("A10-" + work_id, "整份 SVG 可解析且非空（%s）" % svg_name,
              "XML ok & bytes > 5000", "bytes=%d, xml=%s %s" % (len(full_svg.encode("utf-8")), full_xml_ok, full_xml_error),
              "PASS" if full_xml_ok and len(full_svg) > 5000 else "FAIL")

        # ---- A11 print HTML deliverable
        html = engine.render_html(model, font=22)
        html_name = safe(title) + "_简谱.html"
        html_path = DELIVERABLES / html_name
        html_path.write_text(html, encoding="utf-8")
        page_blocks = html.count('<div class="page"')
        check("A11-" + work_id, "打印用 HTML（%s）含 %d 个 A4 页块" % (html_name, info["pageCount"]),
              info["pageCount"], page_blocks, "PASS" if page_blocks == info["pageCount"] and len(html) > 5000 else "FAIL")

        # ---- A12 lyric tokens really render inside the SVG page that holds them
        if work_id == "wmxkk8kyh186a":
            # measures 16 and 17 may fall on different pages; check the pages that
            # actually carry each measure rather than assuming one shared page
            hit = {}
            for page_index, systems in enumerate(info["pages"]):
                for system_index in systems:
                    for measure_index in (16, 17):
                        if measure_index in info["packed"][system_index]:
                            hit.setdefault(measure_index, page_index)
            texts = {}
            for measure_index, page_index in hit.items():
                page_svg = engine.render_svg(model, font=22, page=page_index)
                texts[measure_index] = re.findall(r"<text[^>]*>([^<]*)</text>", page_svg)
            want = ["gu", "ke", "ve", "la", "qi"]
            present = {token: sum(page.count(token) for page in texts.values()) for token in want}
            covered = {16 in hit, 17 in hit}
            check("A12-" + work_id, "含第 16/17 小节的 SVG 页里出现 gu/ke/ve/la/qi 文本",
                  "两个小节都落在已渲染页里，且每个词至少 1 次",
                  "pages=%s %s" % (hit, present),
                  "PASS" if covered == {True} and all(count >= 1 for count in present.values())
                  else "FAIL")

        # ---- A13 part filtering re-lays out (single part)
        first_part = summary["lines"][0]["partId"]
        first_part_name = next(part["name"] for part in summary["parts"] if part["id"] == first_part)
        single = engine.convert(score, part_ids=[first_part], work_id=work_id)
        single_svg = engine.render_svg(single, font=22, page=0)
        single_ok = (len(single["lines"]) == 1 and single["stats"]["notes"] < stats["notes"]
                     and len(single_svg) > 1000)
        check("A13-" + work_id, "只选 %s 时重排为 1 行、音符变少、SVG 仍可生成" % first_part_name,
              "1 行且更少音符", "%d 行 / %d 音符 / svg=%d" % (len(single["lines"]), single["stats"]["notes"], len(single_svg)),
              "PASS" if single_ok else "FAIL")

        # ---- A14 honest report of recogniser beat errors (info, not a failure)
        off = [measure["index"] + 1 for measure in model["measures"]
               if measure["filledBeats"] and abs(measure["filledBeats"] - measure["beats"]) > 0.25]
        check("A14-" + work_id, "识谱拍数异常小节的统计（不修数据，只是如实标注）",
              "统计信息",
              "超拍/不足拍小节 %d 个（简谱标 ! 或按实际时值排布）" % len(off), "INFO")

        report["works"].append({
            "id": work_id,
            "title": title,
            "measures": stats["measures"],
            "lines": stats["lines"],
            "lineLabels": line_labels,
            "notes": stats["notes"],
            "lyrics": stats["lyrics"],
            "quantized": stats["quantized"],
            "overflowMeasures": stats["overflowMeasures"],
            "emptyMeasures": stats["emptyMeasures"],
            "accidentals": stats["accidentals"],
            "octaveUp": stats["octaveUp"],
            "octaveDown": stats["octaveDown"],
            "pages": info["pageCount"],
            "systems": info["systems"],
            "svgBytes": len(full_svg.encode("utf-8")),
            "htmlBytes": len(html.encode("utf-8")),
            "svgFile": str(svg_path),
            "htmlFile": str(html_path),
            "confidence": summary["source"]["confidence"],
            "warnings": summary["warnings"],
            "time": summary["time"]["label"],
            "key": summary["key"]["label"],
        })
        path0.unlink(missing_ok=True)
        print("   -> %s (%d bytes), %s (%d bytes), %d 页" % (
            svg_name, len(full_svg.encode("utf-8")), html_name, len(html.encode("utf-8")), info["pageCount"]))

    hard = [entry for entry in checks if entry["status"] != "INFO"]
    failed = [entry for entry in hard if entry["status"] == "FAIL"]
    report["summary"] = {
        "checks": len(hard), "passed": len(hard) - len(failed), "failed": len(failed),
        "seconds": round(time.time() - started, 1),
    }
    report["result"] = "PASS" if not failed else "FAIL"
    (DOCS / "acceptance-report.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    (DELIVERABLES / "验收报告.json").write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    write_markdown(report)
    print("\nRESULT: %s  (%d checks, %d failed, %.1f s)" % (
        report["result"], len(hard), len(failed), report["summary"]["seconds"]))
    return 0 if not failed else 1


def write_markdown(report):
    lines = []
    lines.append("# 简谱工作室 · 验收报告")
    lines.append("")
    lines.append("生成时间：%s · 结果：**%s**（%d 项硬检查，%d 项失败）" % (
        report["generatedAt"], report["result"],
        report["summary"]["checks"], report["summary"]["failed"]))
    lines.append("")
    lines.append("## 方法与数据")
    lines.append("")
    lines.append("简谱全部由 `score-studio-data/works/<id>/score.json` 计算（`engine/jianpu_engine.py`），"
                 "不重新识谱、不复制识谱结果、不调用图片生成模型。渲染为服务端 SVG，导出为 SVG 与打印用 HTML。")
    lines.append("")
    lines.append("复现：")
    lines.append("")
    lines.append("```")
    lines.append("python plugins/dsh-jianpu-studio/engine/acceptance.py")
    lines.append("```")
    lines.append("")
    lines.append("## 三份样例")
    lines.append("")
    lines.append("| 作品 | 小节 | 声部行 | 音符 | 歌词 | 调/拍 | 量化 | 超拍小节 | 页数 | SVG | HTML |")
    lines.append("|---|---|---|---|---|---|---|---|---|---|---|")
    for work in report["works"]:
        lines.append("| %s | %d | %d | %d | %d | %s / %s | %d | %d | %d | %.0f KB | %.0f KB |" % (
            work["title"], work["measures"], work["lines"], work["notes"], work["lyrics"],
            work["key"], work["time"], work["quantized"], work["overflowMeasures"],
            work["pages"], work["svgBytes"] / 1024.0, work["htmlBytes"] / 1024.0))
    lines.append("")
    for work in report["works"]:
        lines.append("- **%s**：声部行 %s；来源置信度 %d%%；%d 条提示。" % (
            work["title"], " / ".join(work["lineLabels"]), round(work["confidence"] * 100), len(work["warnings"])))
        for warning in work["warnings"][:3]:
            lines.append("  - %s" % warning)
    lines.append("")
    lines.append("## 硬检查")
    lines.append("")
    lines.append("| 编号 | 要求 | 期望 | 实际 | 结果 |")
    lines.append("|---|---|---|---|---|")
    for entry in report["checks"]:
        expected = str(entry["expected"]).replace("|", "\\|").replace("\n", " ")[:120]
        actual = str(entry["actual"]).replace("|", "\\|").replace("\n", " ")[:180]
        lines.append("| %s | %s | %s | %s | %s |" % (
            entry["id"], entry["requirement"], expected, actual, entry["status"]))
    lines.append("")
    lines.append("## 已完成")
    lines.append("")
    lines.append("- 独立插件（Host + Web 客户端 + Python 引擎），侧边栏入口「简谱工作室」，全屏工作台；安装后 `application: applied`。")
    lines.append("- 读取 Score Studio 的 `score.json`（三份样例），列出作品；不修改 `dsh-score-studio`。")
    lines.append("- 简谱符号：1–7 / 休止 0 / `#` `b` / 上下八度点 / 1–3 条减时线 / 附点 / `-` 增时线 / 小节线 / 拍号 / 调号 / 速度 / 置信度页眉。")
    lines.append("- 声部分行：SATB 各一行，钢琴按谱号（缺低音谱号时按音高）拆左右手，其他 part 各一行；勾选声部后重新排版。")
    lines.append("- 翻页（按行高分页）、字号 14–36、每行拍数可调；低置信度/超拍小节提示，超拍小节标 `!`。")
    lines.append("- 导出整份 SVG（文件名带作品名）与打印/PDF 用 HTML（每页一个 A4 SVG）；打印走浏览器打印。")
    lines.append("- 3 个 Host 工具：`jianpu_studio_status` / `jianpu_studio_works` / `jianpu_studio_convert` / `jianpu_studio_export`（4 个）。")
    lines.append("")
    lines.append("## 未完成（明确不做，不当成已实现）")
    lines.append("")
    lines.append("- 简谱编辑器：不能拖动排版、不能改音符/时值/歌词回写；只读展示。")
    lines.append("- MusicXML / MIDI 直接导入：只吃 Score Studio 的 `score.json`。")
    lines.append("- AI 校对/纠错：识谱错误不做修正，只量化并标注。")
    lines.append("- 跨声部时间轴对齐：行内按事件顺序排布，小节线对齐，音符列不与其它声部严格对齐。")
    lines.append("- 歌词翻译/拼写修正：显示识谱原文，不做翻译或拼写修正。")
    lines.append("")
    lines.append("## 未验证 / 限制")
    lines.append("")
    lines.append("- 打印成 PDF 的最终分页由浏览器决定；本报告只验证打印用 HTML 的页块数与 SVG 可解析，未逐页比对 PDF 版面。")
    lines.append("- 测试 C 的识谱本身不可靠（453 小节 / 253 个超拍小节 / 声部错位），简谱如实反映这些错误，不代表原曲。")
    lines.append("- 12/8 与三连音密集处按最近的附点/减时线量化，个别时值会有半拍误差（见「量化」列）。")
    lines.append("- 大字号的页数会变化（每页容纳的系统数减少），页数按当前字号计算。")
    lines.append("")
    lines.append("## 交付物")
    lines.append("")
    for work in report["works"]:
        lines.append("- `%s`" % os.path.basename(work["svgFile"]))
        lines.append("- `%s`" % os.path.basename(work["htmlFile"]))
    lines.append("")
    text = "\n".join(lines) + "\n"
    (DOCS / "ACCEPTANCE.md").write_text(text, encoding="utf-8")
    (DELIVERABLES / "验收报告.md").write_text(text, encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main())
