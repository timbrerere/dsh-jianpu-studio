"""Jianpu Studio conversion engine.

Converts a Universal Score Studio ``score.json`` (five-line staff data) into a
jianpu (numbered notation) model, and renders that model as SVG pages or a
print-ready HTML document.

Pure standard library: no third-party packages, no music fonts, no images.
Everything here is computed from the score's own pitch/duration/lyric data.
"""

from __future__ import annotations

import json
import math
import os
import re
from xml.sax.saxutils import escape as xml_escape

SCHEMA_VERSION = 1

LETTERS = "CDEFGAB"
LETTER_SEMITONE = {"C": 0, "D": 2, "E": 4, "F": 5, "G": 7, "A": 9, "B": 11}
SHARP_ORDER = ["F", "C", "G", "D", "A", "E", "B"]
FLAT_ORDER = ["B", "E", "A", "D", "G", "C", "F"]
MAJOR_NAMES = {
    0: "C", 1: "G", 2: "D", 3: "A", 4: "E", 5: "B", 6: "F#", 7: "C#",
    -1: "F", -2: "Bb", -3: "Eb", -4: "Ab", -5: "Db", -6: "Gb", -7: "Cb",
}

ROLE_LABELS = {
    "soprano": "女高音", "alto": "女低音", "tenor": "男高音", "bass": "男低音",
    "piano": "钢琴", "voice": "人声", "choir": "合唱",
}

# duration in quarter notes -> (underlines, dashes, dotted)
PLAIN_TABLE = [
    (0.125, 3, 0), (0.25, 2, 0), (0.5, 1, 0), (1.0, 0, 0),
    (2.0, 0, 1), (4.0, 0, 3), (6.0, 0, 5), (8.0, 0, 7),
]
DOTTED_TABLE = [
    (0.375, 2, 0), (0.75, 1, 0), (1.5, 0, 0), (3.0, 0, 1), (6.0, 0, 3),
]

FONT = '"Microsoft YaHei", "Segoe UI", "Noto Sans SC", Arial, sans-serif'
SERIF = '"Noto Serif SC", "Songti SC", Georgia, "Microsoft YaHei", serif'


# --------------------------------------------------------------- key / pitch


def key_info(fifths):
    f = int(fifths if fifths is not None else 0)
    f = max(-7, min(7, f))
    name = MAJOR_NAMES[f]
    alter_of = {}
    if f > 0:
        for letter in SHARP_ORDER[:f]:
            alter_of[letter] = 1
    elif f < 0:
        for letter in FLAT_ORDER[: -f]:
            alter_of[letter] = -1
    tonic_letter = name[0]
    tonic_pc = (LETTER_SEMITONE[tonic_letter] + alter_of.get(tonic_letter, 0)) % 12
    return {
        "fifths": f,
        "name": name,
        "tonicLetter": tonic_letter,
        "tonicPc": tonic_pc,
        "alterOf": alter_of,
        "label": "1 = " + name,
    }


def pitch_to_jianpu(pitch, key):
    """Return (degree 1..7, accidental int, octave dots int) for one pitch."""
    step = str(pitch.get("step") or "C").upper()[:1]
    if step not in LETTERS:
        step = "C"
    alter = int(pitch.get("alter") or 0)
    octave = int(pitch.get("octave") or 4)
    letter_idx = LETTERS.index(step)
    tonic_idx = LETTERS.index(key["tonicLetter"])
    diatonic = (octave * 7 + letter_idx) - (4 * 7 + tonic_idx)
    oct_dots = int(math.floor(diatonic / 7.0))
    degree = diatonic - oct_dots * 7 + 1
    accidental = alter - key["alterOf"].get(step, 0)
    return degree, accidental, oct_dots


def accidental_text(value):
    if not value:
        return ""
    if value > 0:
        return "#" * min(2, value)
    return "b" * min(2, -value)


def _group_unit(ts_num, ts_den):
    """How wide one *beat group* is, in quarter notes (used to beam 减时线)."""
    if ts_den == 4:
        return 1.0
    if ts_den == 8:
        return 1.5 if ts_num % 3 == 0 else 0.5
    if ts_den == 2:
        return 2.0
    if ts_den == 16:
        return 0.25
    return 4.0 / max(1, ts_den)


def _dash_unit(ts_num, ts_den):
    """What one 增时线 (-) is worth, in quarter notes."""
    if ts_den == 8 and ts_num % 3 == 0 and ts_num >= 6:
        return 1.5
    if ts_den == 16:
        return 0.25
    if ts_den == 8:
        return 0.5
    return 1.0


def symbol_for(duration, dots=0):
    """Map a quarter-note duration to (underlines, dashes, dotted)."""
    try:
        dur = float(duration)
    except (TypeError, ValueError):
        dur = 1.0
    if dur <= 0:
        dur = 0.25
    tables = [PLAIN_TABLE]
    if int(dots or 0) > 0:
        tables = [DOTTED_TABLE, PLAIN_TABLE]
    best = None
    for table in tables:
        for base, underlines, dashes in table:
            err = abs(dur - base) / max(base, 0.0625)
            dotted = int(dots or 0) > 0 and table is DOTTED_TABLE
            score = err + (0.001 if dotted else 0.0)
            if best is None or score < best[0]:
                best = (score, underlines, dashes, dotted, base, err)
        if best is not None and best[5] <= 0.14:
            break
    _, underlines, dashes, dotted, base, err = best
    return {
        "underlines": underlines,
        "dashes": dashes,
        "dotted": bool(dotted),
        "canonical": base,
        "error": round(err, 3),
        "quantized": err > 0.125,
    }


# ------------------------------------------------------------------- convert


def load_score(path):
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def _events_by_measure(score, part_ids):
    by_part = {}
    for event in score.get("events") or []:
        pid = event.get("partId")
        if pid not in part_ids:
            continue
        by_part.setdefault(pid, {}).setdefault(int(event.get("measure") or 0), []).append(event)
    for pid, measures in by_part.items():
        for mi, events in measures.items():
            events.sort(key=lambda e: (float(e.get("start") or 0), int(e.get("voice") or 1),
                                       _event_number(e)))
    return by_part


def _event_number(event):
    match = re.search(r"(\d+)$", str(event.get("id") or ""))
    return int(match.group(1)) if match else 0


def _choose_parts(score, part_ids):
    parts = list(score.get("parts") or [])
    if not part_ids:
        return parts
    wanted = [str(item) for item in part_ids]
    chosen = []
    for part in parts:
        if str(part.get("id")) in wanted or str(part.get("name")) in wanted:
            chosen.append(part)
    return chosen


def _is_piano(part):
    return (
        str(part.get("role") or "").lower() == "piano"
        or str(part.get("instrument") or "").lower() == "piano"
        or "piano" in str(part.get("name") or "").lower()
        or "钢琴" in str(part.get("name") or "")
    )


def _staff_clefs(score):
    mapping = {}
    for staff in score.get("staves") or []:
        mapping[str(staff.get("id"))] = str(staff.get("clef") or "treble")
    return mapping


def _build_lines(score, parts, part_ids, warnings):
    """Split parts into display lines. Piano gets upper/lower hands."""
    clefs = _staff_clefs(score)
    events = score.get("events") or []
    lines = []
    for part in parts:
        pid = part.get("id")
        part_events = [e for e in events if e.get("partId") == pid]
        piano = _is_piano(part)
        if piano:
            bass_staves = {
                str(e.get("staffId")) for e in part_events
                if clefs.get(str(e.get("staffId"))) == "bass"
            }
            if bass_staves:
                groups = {
                    "U": [e for e in part_events if clefs.get(str(e.get("staffId"))) != "bass"],
                    "L": [e for e in part_events if clefs.get(str(e.get("staffId"))) == "bass"],
                }
                how = "按谱号（高音谱表 = 右手，低音谱表 = 左手）"
            else:
                def low(event):
                    pitches = event.get("pitches") or []
                    if not pitches:
                        return 0
                    return sum(int(p.get("midi") or 60) for p in pitches) / len(pitches)

                groups = {
                    "U": [e for e in part_events if low(e) >= 60],
                    "L": [e for e in part_events if low(e) < 60],
                }
                how = "按音高推断（低于 C4 = 左手；本谱未识别出低音谱号）"
            for suffix, label in (("U", "右手"), ("L", "左手")):
                subset = groups.get(suffix) or []
                name = str(part.get("name") or "钢琴")
                lines.append({
                    "id": str(pid) + "-" + suffix,
                    "partId": pid,
                    "name": name,
                    "label": (("琴·" + ("右" if suffix == "U" else "左")) if ("钢琴" in name or "piano" in name.lower()) else (name + ("·右" if suffix == "U" else "·左"))),
                    "kind": "piano-" + suffix,
                    "group": "piano",
                    "how": how,
                    "eventCount": len(subset),
                    "noteCount": sum(len(e.get("pitches") or []) for e in subset),
                    "lyrics": 0,
                    "color": part.get("color"),
                })
            warnings.append("钢琴声部拆成上下两行：" + how + "。")
        else:
            label = str(part.get("shortName") or part.get("name") or pid)
            cn = ROLE_LABELS.get(str(part.get("role") or "").lower())
            if cn and cn not in label:
                label = label + " " + cn
            role = str(part.get("role") or "").lower()
            if role in ("soprano", "alto", "tenor", "bass", "choir", "voice"):
                group = "choir"
            else:
                group = "part:" + str(pid)
            lines.append({
                "id": str(pid),
                "partId": pid,
                "name": str(part.get("name") or pid),
                "label": label,
                "kind": "part",
                "group": group,
                "how": "",
                "eventCount": len(part_events),
                "noteCount": sum(len(e.get("pitches") or []) for e in part_events),
                "lyrics": sum(1 for e in part_events if e.get("lyric")),
                "color": part.get("color"),
            })
    if not lines:
        raise ValueError("没有可显示的声部")
    return lines


def _line_events(part_events, line, clefs, piano_part):
    """Filter a part's events down to one display line."""
    if not line["id"].endswith(("-U", "-L")):
        return list(part_events)
    suffix = line["id"][-1]
    if line["how"].startswith("按谱号"):
        if suffix == "L":
            return [e for e in part_events if clefs.get(str(e.get("staffId"))) == "bass"]
        return [e for e in part_events if clefs.get(str(e.get("staffId"))) != "bass"]

    def low(event):
        pitches = event.get("pitches") or []
        if not pitches:
            return 0
        return sum(int(p.get("midi") or 60) for p in pitches) / len(pitches)

    if suffix == "L":
        return [e for e in part_events if low(e) < 60]
    return [e for e in part_events if low(e) >= 60]


def _make_cell(event, key, measure_start=0.0):
    dur = event.get("duration")
    symbol = symbol_for(dur, event.get("dots") or 0)
    if event.get("kind") == "rest":
        tones = []
    else:
        tones = []
        for pitch in event.get("pitches") or []:
            degree, accidental, oct_dots = pitch_to_jianpu(pitch, key)
            tones.append({
                "d": degree, "acc": accidental_text(accidental), "oct": oct_dots,
                "ord": oct_dots * 7 + degree,
            })
        if not tones:
            tones = [{"d": 0, "acc": "", "oct": 0, "ord": 0}]
        # highest tone first so the stack reads upwards, like engraved jianpu chords
        tones.sort(key=lambda tone: tone["ord"], reverse=True)
        unique = []
        seen = set()
        for tone in tones:
            key = (tone["d"], tone["oct"], tone["acc"])
            if key in seen:
                continue
            seen.add(key)
            unique.append(tone)
        tones = unique
    beat = float(event.get("start") or 0.0) - float(measure_start or 0.0)
    if beat < 0:
        beat = 0.0
    return {
        "kind": "rest" if event.get("kind") == "rest" else "note",
        "tones": tones,
        "underlines": symbol["underlines"],
        "dashes": symbol["dashes"],
        "dotted": symbol["dotted"],
        "quantized": symbol["quantized"],
        "duration": round(float(dur or 0), 4),
        "beat": round(beat, 4),
        "span": round(float(dur or 0), 4),
        "lyric": (str(event.get("lyric")).strip() if event.get("lyric") else ""),
        "tie": event.get("tie"),
        "confidence": event.get("confidence"),
    }



def _smoothed_measures(measures):
    """Key label per bar, smoothed so a one-bar blip never prints "1 = X"."""
    labels = [m.get("keyLabel") for m in measures]
    out = []
    for index, label in enumerate(labels):
        window = labels[max(0, index - 7): index + 8]
        best = max(window, key=window.count) if window else label
        item = {k: v for k, v in measures[index].items() if k != "lines"}
        item["keyLabel"] = best
        out.append(item)
    return out



def validate_model(model):
    """Check the model against docs/jianpu-rules.zh.md before it is exported.

    Rule 1: every bar holds exactly as many beats as its metre.  A bar that
    falls short silently reads as a miscount, and a bar that overflows breaks
    the page, so both are reported instead of printed.
    """
    problems = []
    for measure in model.get("measures") or []:
        index = measure.get("index")
        beats = float(measure.get("beats") or 0.0)
        lines = (model.get("measureLines") or {}).get(index) or {}
        if not lines:
            continue
        widest = 0.0
        for entry in lines.values():
            cells = entry.get("cells") or []
            if any(cell.get("whole") for cell in cells):
                widest = max(widest, beats)
                continue
            for cell in cells:
                end = float(cell.get("beat") or 0.0) + float(cell.get("span") or 0.0)
                widest = max(widest, end)
        if abs(widest - beats) > 0.01:
            problems.append({
                "measure": measure.get("number"),
                "beats": round(widest, 3),
                "expected": round(beats, 3),
            })
    return problems


def convert(score, *, part_ids=None, target_beats=16, source_path=None, work_id=None):
    """Convert a score dict into a jianpu model (with per-measure cells)."""
    warnings = []
    parts = _choose_parts(score, part_ids)
    if not parts:
        raise ValueError("没有匹配的声部")
    chosen_ids = {p.get("id") for p in parts}
    meta = score.get("meta") or {}
    time_sig = meta.get("timeSignature") or [4, 4]
    try:
        ts_num, ts_den = int(time_sig[0]), int(time_sig[1])
    except (TypeError, ValueError):
        ts_num, ts_den = 4, 4
    beats = ts_num * 4.0 / ts_den
    dash_unit = _dash_unit(ts_num, ts_den)
    key = key_info(meta.get("keyFifths"))

    declared_key = str(meta.get("keyName") or "").strip()
    if declared_key:
        declared_tonic = declared_key.split()[0].replace("♭", "b").replace("♯", "#")
        if declared_tonic.lower() != key["name"].lower():
            warnings.append(
                "识谱标注的调名「" + declared_key + "」与调号（%d 个%s）不一致；"
                "简谱按调号写成 %s，请对照原谱确认。" % (
                    abs(key["fifths"]), "升号" if key["fifths"] > 0 else "降号", key["label"])
            )
    if meta.get("confidence") is not None and float(meta.get("confidence") or 0) < 0.8:
        warnings.append(
            "整份识谱置信度 %.0f%%，简谱是按识别结果换算的，可能有错音、错节奏。" % (
                float(meta.get("confidence") or 0) * 100)
        )
    issues = score.get("issues") or []
    if issues:
        empty = [i for i in issues if i.get("code") == "empty"]
        if empty:
            warnings.append("识谱报告了 %d 个空小节（没有任何音符），简谱里按整小节休止显示。" % len(empty))
        others = [i for i in issues if i.get("code") != "empty"]
        if others:
            warnings.append("识谱报告了 %d 条其他问题，详见页脚计数。" % len(others))

    clefs = _staff_clefs(score)
    lines = _build_lines(score, parts, chosen_ids, warnings)
    for line in lines:
        if line["eventCount"] == 0:
            warnings.append("声部「" + line["name"] + "」在识别结果里没有任何音符，简谱中不显示该行。")
    lines = [line for line in lines if line["eventCount"] > 0]
    if not lines:
        raise ValueError("所选声部在识别结果里没有任何音符，无法生成简谱")

    events_by_part = _events_by_measure(score, chosen_ids)
    part_by_id = {p.get("id"): p for p in parts}

    measures = []
    stats = {
        "measures": 0, "lines": len(lines), "cells": 0, "notes": 0, "chordTones": 0,
        "lyrics": 0, "quantized": 0, "overflowMeasures": 0, "emptyMeasures": 0,
        "restCells": 0, "octaveUp": 0, "octaveDown": 0, "accidentals": 0,
        "confidence": float(meta.get("confidence") or 0),
    }

    line_cells = {line["id"]: {} for line in lines}
    line_events = {}
    for line in lines:
        part_events = events_by_part.get(line["partId"], {})
        flat = [e for events in part_events.values() for e in events]
        line_events[line["id"]] = _line_events(flat, line, clefs, part_by_id.get(line["partId"]))

    for measure in score.get("measures") or []:
        mi = int(measure.get("index") or 0)
        number = str(measure.get("number") or (mi + 1))
        m_ts = measure.get("timeSignature") or time_sig
        try:
            m_beats = int(m_ts[0]) * 4.0 / int(m_ts[1])
        except (TypeError, ValueError, IndexError):
            m_beats = beats
        m_key = key_info(measure.get("keyFifths") if measure.get("keyFifths") is not None else meta.get("keyFifths"))
        entry = {
            "index": mi,
            "number": number,
            "start": float(measure.get("start") or 0),
            "duration": float(measure.get("duration") or m_beats),
            "beats": m_beats,
            "timeSignature": [int(m_ts[0]), int(m_ts[1])],
            "keyLabel": m_key["label"],
            "lines": {},
            "overflow": False,
            "filledBeats": 0.0,
            "empty": True,
        }
        for line in lines:
            lid = line["id"]
            subset = [e for e in line_events[lid] if int(e.get("measure") or 0) == mi]
            subset.sort(key=lambda e: (float(e.get("start") or 0), int(e.get("voice") or 1), _event_number(e)))
            if not subset:
                cells = _empty_rest_cells(m_beats)
                entry["lines"][lid] = {"cells": cells, "empty": True, "voiceSums": []}
                stats["restCells"] += len(cells)
                continue
            entry["empty"] = False
            voice_sums = {}
            for event in subset:
                voice = int(event.get("voice") or 1)
                voice_sums[voice] = voice_sums.get(voice, 0.0) + float(event.get("duration") or 0)
            filled = max(voice_sums.values()) if voice_sums else 0.0
            overflow = filled > m_beats + 0.34
            cells = []
            for event in subset:
                cell = _make_cell(event, m_key, entry["start"])
                _apply_dash_unit(cell, dash_unit)
                if cell["kind"] == "rest" and cell["span"] >= m_beats - 1e-6:
                    cell["whole"] = True
                cells.append(cell)
                stats["cells"] += 1
                if cell["kind"] == "note":
                    # count the source pitches, not the de-duplicated display stack
                    pitches = len(event.get("pitches") or []) or 1
                    stats["notes"] += pitches
                    stats["chordTones"] += max(0, pitches - 1)
                else:
                    stats["restCells"] += 1
                if cell["lyric"]:
                    stats["lyrics"] += 1
                if cell["quantized"]:
                    stats["quantized"] += 1
                for tone in cell["tones"]:
                    if tone["oct"] > 0:
                        stats["octaveUp"] += 1
                    elif tone["oct"] < 0:
                        stats["octaveDown"] += 1
                    if tone["acc"]:
                        stats["accidentals"] += 1
            entry["lines"][lid] = {
                "cells": cells,
                "empty": False,
                "voiceSums": [round(v, 3) for v in voice_sums.values()],
                "filledBeats": round(filled, 3),
                "overflow": overflow,
            }
            entry["filledBeats"] = max(entry["filledBeats"], round(filled, 3))
            if overflow:
                entry["overflow"] = True
                stats["overflowMeasures"] += 1
        if entry["empty"]:
            stats["emptyMeasures"] += 1
        measures.append(entry)
        for line in lines:
            line_cells[line["id"]][mi] = entry["lines"][line["id"]]["cells"]

    stats["measures"] = len(measures)
    stats["declaredBeats"] = round(beats, 3)
    if stats["overflowMeasures"]:
        warnings.append(
            "%d 个小节的音符总时值超过拍号拍数（识谱把两小节并进了一小节，或声部叠在一起），"
            "这些小节在小节号旁标了「!」。" % stats["overflowMeasures"])
    if stats["quantized"]:
        warnings.append(
            "%d 个音符的时值无法按常见时值精确表示，已量化到最近的减时线/附点写法（误差可能半拍）。"
            % stats["quantized"])
    if stats["emptyMeasures"]:
        warnings.append("%d 个小节完全没有音符，按整小节休止显示。" % stats["emptyMeasures"])

    per_row = max(1, int(round(float(target_beats) / max(beats, 0.5))))
    if beats >= 9:
        per_row = 1
    per_row = max(1, min(per_row, 12))
    systems = [list(range(i, min(i + per_row, len(measures)))) for i in range(0, len(measures), per_row)]
    if not systems:
        systems = [[]]

    model = {
        "schemaVersion": SCHEMA_VERSION,
        "work": {
            "id": work_id or score.get("id"),
            "title": score.get("title") or "未命名乐谱",
            "composer": score.get("composer"),
            "arranger": score.get("arranger"),
            "source": score.get("source"),
            "pageCount": score.get("pageCount"),
            "scorePath": source_path,
        },
        "key": key,
        "time": {
            "signature": [ts_num, ts_den],
            "beatsPerMeasure": round(beats, 3),
            "label": "%d/%d" % (ts_num, ts_den),
            "beatUnit": round(4.0 / ts_den, 4),
            "groupUnit": round(_group_unit(ts_num, ts_den), 4),
            "dashUnit": round(_dash_unit(ts_num, ts_den), 4),
        },
        "tempo": meta.get("tempoBpm"),
        "source": {
            "confidence": float(meta.get("confidence") or 0),
            "engine": meta.get("engine"),
            "declaredKeyName": declared_key,
            "issues": issues,
            "warnings": score.get("warnings") or [],
            "stats": score.get("stats") or {},
            "ensemble": score.get("ensemble") or {},
        },
        "parts": [
            {"id": p.get("id"), "name": p.get("name"), "role": p.get("role"),
             "instrument": p.get("instrument"), "confidence": p.get("confidence"),
             "color": p.get("color")}
            for p in parts
        ],
        "lines": [dict(line) for line in lines],
        "measures": _smoothed_measures(measures),
        "rawMeasures": [
            {k: v for k, v in m.items() if k != "lines"} for m in measures
        ],
        "layout": {"systems": systems, "perRow": per_row, "targetBeats": target_beats},
        "stats": stats,
        "warnings": warnings,
        "lineCells": line_cells,
        "measureLines": {m["index"]: m["lines"] for m in measures},
    }
    return model


def _apply_dash_unit(cell, dash_unit):
    """In compound metres one 增时线 is a dotted beat, not a quarter."""
    span = float(cell.get("span") or 0.0)
    if dash_unit <= 0 or span <= 0:
        return cell
    units = span / dash_unit
    if abs(units - round(units)) < 0.06 and round(units) >= 1:
        cell["dashes"] = max(0, int(round(units)) - 1)
    return cell


def _empty_rest_cells(beats):
    """A tacet measure is one whole-measure rest, centred — not a row of 0 -."""
    return [{
        "kind": "rest",
        "tones": [],
        "underlines": 0,
        "dashes": 0,
        "dotted": False,
        "quantized": False,
        "duration": round(float(beats), 4),
        "beat": 0.0,
        "span": round(float(beats), 4),
        "lyric": "",
        "tie": None,
        "confidence": None,
        "whole": True,
    }]


# ------------------------------------------------------------------- summary


def summarize(model):
    """Compact JSON used by the HTTP API / tools (no per-cell payload)."""
    lyric_preview = []
    for index in (15, 16, 17):
        measures = model["measureLines"].get(index)
        if not measures:
            continue
        lines = {}
        has_lyric = False
        for line in model["lines"]:
            cells = measures.get(line["id"], {}).get("cells") or []
            tokens = [c["lyric"] for c in cells if c["lyric"]]
            if tokens:
                has_lyric = True
            lines[line["id"]] = {"label": line["label"], "tokens": tokens}
        if has_lyric:
            lyric_preview.append({"measure": index, "number": model["measures"][index]["number"], "lines": lines})
    return {
        "schemaVersion": SCHEMA_VERSION,
        "work": model["work"],
        "key": model["key"],
        "time": model["time"],
        "tempo": model["tempo"],
        "source": model["source"],
        "parts": model["parts"],
        "lines": model["lines"],
        "layout": model["layout"],
        "stats": model["stats"],
        "warnings": model["warnings"],
        "measures": model["measures"],
        "lyricPreview": lyric_preview,
    }


# -------------------------------------------------------------------- layout
#
# Layout follows the conventions of published jianpu (GB/T 46845 practice):
#
#   * every voice shares one time grid, so notes in different parts line up
#     vertically instead of each part drifting on its own;
#   * 减时线 (beat underlines) join across a beat group instead of being drawn
#     number by number;
#   * 增时线 (-) fall on the following beats of the same voice;
#   * one system holds a whole line of music, with a bracket per part group;
#   * a tacet measure collapses to a single centred 0;
#   * measure numbers sit once, at the head of each system.

INK = "#15171c"
INK_SOFT = "#3c404b"
MUTED = "#767c8a"
ACCENT = "#9a4b2f"
FAINT = "#dfe2e8"
RULE = "#9aa1ad"
ACCENT = "#9c322c"
PASTEL = "#f6f2ea"


# ------------------------------------------------------------- svg fragments


def _attr(value):
    text = str(value)
    return (text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")
            .replace('"', "&quot;").replace("'", "&apos;"))


def _el(tag, attrs, inner=None):
    attrs_text = " ".join(
        '%s="%s"' % (key, _attr(value))
        for key, value in attrs.items()
        if value is not None
    )
    if inner is None:
        return "<" + tag + (" " + attrs_text if attrs_text else "") + "/>"
    return "<" + tag + (" " + attrs_text if attrs_text else "") + ">" + inner + "</" + tag + ">"


def _text(x, y, content, size, fill, anchor="start", weight=None, family=FONT, extra=None):
    attrs = {
        "x": round(x, 1), "y": round(y, 1), "font-size": round(size, 1), "fill": fill,
        "font-family": family, "text-anchor": anchor,
    }
    if weight:
        attrs["font-weight"] = weight
    if extra:
        attrs.update(extra)
    return _el("text", attrs, xml_escape(str(content)))


def _line(x1, y1, x2, y2, stroke, width, cap="butt", dash=None):
    attrs = {
        "x1": round(x1, 1), "y1": round(y1, 1), "x2": round(x2, 1), "y2": round(y2, 1),
        "stroke": stroke, "stroke-width": round(width, 2),
    }
    if cap != "butt":
        attrs["stroke-linecap"] = cap
    if dash:
        attrs["stroke-dasharray"] = dash
    return _el("line", attrs)


def _est_text_width(text, size):
    width = 0.0
    for ch in str(text):
        width += size * (1.0 if ord(ch) > 0x2E80 else 0.56)
    return width


# --------------------------------------------------------------- cell access


def _merge_cells(cells):
    """Two voices of one part may start on the same beat: display them as a chord."""
    if not cells:
        return cells
    ordered = sorted(cells, key=lambda cell: (0 if cell.get("whole") else 1, _cell_rank(cell)))
    merged_cells = []
    for cell in ordered:
        previous = merged_cells[-1] if merged_cells else None
        if (previous is not None and not cell.get("whole") and not previous.get("whole")
                and abs(_cell_rank(cell) - _cell_rank(previous)) <= 0.03):
            merged = dict(previous)
            tones = list(previous.get("tones") or [])
            seen = {(tone.get("d"), tone.get("oct"), tone.get("acc")) for tone in tones}
            for tone in cell.get("tones") or []:
                key = (tone.get("d"), tone.get("oct"), tone.get("acc"))
                if key not in seen:
                    tones.append(tone)
                    seen.add(key)
            tones.sort(key=lambda tone: tone.get("ord", 0), reverse=True)
            merged["tones"] = tones
            merged["dashes"] = max(int(previous.get("dashes") or 0), int(cell.get("dashes") or 0))
            merged["underlines"] = max(int(previous.get("underlines") or 0),
                                       int(cell.get("underlines") or 0))
            merged["dotted"] = bool(previous.get("dotted") or cell.get("dotted"))
            merged["span"] = max(float(previous.get("span") or 0.0), float(cell.get("span") or 0.0))
            if not merged.get("lyric") and cell.get("lyric"):
                merged["lyric"] = cell["lyric"]
            merged_cells[-1] = merged
            continue
        merged_cells.append(cell)
    return merged_cells


def _cells_for(model, line_id, measure_index):
    entry = (model.get("measureLines") or {}).get(measure_index) or {}
    line_entry = entry.get(line_id) or {}
    cells = line_entry.get("cells")
    if cells is None:
        cells = ((model.get("lineCells") or {}).get(line_id) or {}).get(measure_index)
    if not cells:
        cells = _empty_rest_cells(float(model["measures"][measure_index]["beats"]))
    return _merge_cells(cells)


def _cell_rank(cell):
    return float(cell.get("beat") or 0.0)


# ------------------------------------------------------------- measurements


def _measure_density(model, measure_index):
    """Most notes in a measure of any one voice, and the tightest onset gap."""
    most = 1
    tightest = 99.0
    for line in model["lines"]:
        cells = [cell for cell in _cells_for(model, line["id"], measure_index)
                 if not cell.get("whole")]
        most = max(most, len(cells))
        onsets = sorted({round(_cell_rank(cell), 4) for cell in cells})
        for index in range(1, len(onsets)):
            gap = onsets[index] - onsets[index - 1]
            if gap > 1e-6:
                tightest = min(tightest, gap)
    return most, tightest


def _measure_min_width(model, measure_index, font):
    measure = model["measures"][measure_index]
    beats = max(0.5, float(measure["beats"]))
    most, tightest = _measure_density(model, measure_index)
    count_w = most * font * 0.62 + font * 1.25
    gap_w = font * 0.76 * beats / max(tightest, 0.125)
    width = max(min(gap_w, count_w * 2.6), count_w, beats * font * 0.72)
    return max(width, font * 2.30)


def _label_width(model, font):
    widest = 0.0
    for line in model["lines"]:
        widest = max(widest, _est_text_width(line.get("label") or "", font * 0.52))
    return widest + font * 1.30


def _line_profiles(model, font, measure_indexes=None):
    """Per-line vertical metrics: how much room a line needs above/below its baseline."""
    profiles = []
    wanted = None if measure_indexes is None else set(measure_indexes)
    measures = model["measures"]
    for line in model["lines"]:
        chord = 1
        oct_up = 0
        oct_down = 0
        underlines = 0
        has_lyric = False
        line_cells = (model.get("lineCells") or {}).get(line["id"], {})
        for measure_index in line_cells:
            if wanted is not None and measure_index not in wanted:
                continue
            for cell in _cells_for(model, line["id"], measure_index):
                chord = max(chord, len(cell.get("tones") or []))
                underlines = max(underlines, int(cell.get("underlines") or 0))
                for tone in cell.get("tones") or []:
                    if tone.get("oct", 0) > 0:
                        oct_up = max(oct_up, int(tone["oct"]))
                    elif tone.get("oct", 0) < 0:
                        oct_down = max(oct_down, -int(tone["oct"]))
                if cell.get("lyric"):
                    has_lyric = True
        above = (chord - 1) * font * 1.02 + font * 0.78 + oct_up * font * 0.27
        under_top = font * 0.26 + oct_down * font * 0.27
        under_h = max(0, underlines - 1) * font * 0.155
        lyric_offset = under_top + under_h + font * 0.92
        below = (lyric_offset + font * 0.28) if has_lyric else (under_top + under_h + font * 0.28)
        profiles.append({
            "chord": chord, "octUp": oct_up, "octDown": oct_down,
            "underlines": underlines, "hasLyric": has_lyric,
            "underTop": under_top, "lyricOffset": lyric_offset,
            "above": above, "below": below, "height": above + below,
        })
    return profiles


# ------------------------------------------------------------------ packing


def pack_systems(model, font=22.0, width=1160, margin=70, label_w=None):
    """Group measures into systems by real width, never cramming a system."""
    font = float(font)
    if label_w is None:
        label_w = _label_width(model, font)
    avail = width - margin * 2 - label_w
    per_row = max(1, int((model.get("layout") or {}).get("perRow") or 8))
    measures = model["measures"]
    chunks = []
    cursor = 0
    while cursor < len(measures):
        chunk = []
        used = 0.0
        while cursor + len(chunk) < len(measures) and len(chunk) < per_row:
            candidate = cursor + len(chunk)
            natural = _measure_min_width(model, candidate, font)
            if chunk and used + natural > avail:
                break
            chunk.append(candidate)
            used += natural
        # a line that is still mostly empty may take a few more measures
        while (chunk and used < avail * 0.72 and len(chunk) < 12 and
               cursor + len(chunk) < len(measures)):
            candidate = cursor + len(chunk)
            natural = _measure_min_width(model, candidate, font)
            if used + natural > avail:
                break
            chunk.append(candidate)
            used += natural
        # never leave a one-measure line half empty: allow up to 30% compression
        if len(chunk) == 1 and cursor + 1 < len(measures):
            natural = _measure_min_width(model, cursor + 1, font)
            if used + natural <= avail * 1.30:
                chunk.append(cursor + 1)
                used += natural
        if not chunk:
            chunk = [cursor]
        chunks.append(chunk)
        cursor += len(chunk)
    return chunks



def _change_mark(model, measure_index):
    """Text that must be printed before this bar: metre and/or key change."""
    if measure_index <= 0:
        return ""
    measure = model["measures"][measure_index]
    previous = model["measures"][measure_index - 1]
    parts = []
    if tuple(measure.get("timeSignature") or ()) != tuple(previous.get("timeSignature") or ()):
        signature = measure.get("timeSignature") or ()
        if len(signature) == 2:
            parts.append("%d/%d" % (signature[0], signature[1]))
    if measure.get("keyLabel") and measure.get("keyLabel") != previous.get("keyLabel"):
        parts.append(measure["keyLabel"])
    return "  ".join(parts)


def _mark_width(text, font):
    return 0.0 if not text else font * (0.62 * len(text) + 1.5)

def _system_widths(model, chunk, font, avail):
    marks = [_mark_width(_change_mark(model, mi), font) for mi in chunk]
    mins = [_measure_min_width(model, mi, font) + marks[i] for i, mi in enumerate(chunk)]
    total = sum(mins) or 1.0
    if total > avail:
        factor = avail / total
        return [value * factor for value in mins], factor
    extra = avail - total
    beats = [max(0.5, float(model["measures"][mi]["beats"])) for mi in chunk]
    beat_sum = sum(beats) or 1.0
    return [mins[index] + extra * beats[index] / beat_sum for index in range(len(chunk))], 1.0


def _system_layout(model, measure_indexes, font, label_w=None):
    font = float(font)
    profiles = _line_profiles(model, font, measure_indexes)
    lines = model["lines"]
    lead = font * 0.58          # strip above the system for the measure number
    y = lead
    tops, baselines = [], []
    for index, profile in enumerate(profiles):
        if index:
            same = lines[index].get("group") == lines[index - 1].get("group")
            y += font * (0.40 if same else 0.66)
        tops.append(y)
        baselines.append(y + profile["above"])
        y = baselines[-1] + profile["below"]
    return {
        "profiles": profiles,
        "tops": tops,
        "baselines": baselines,
        "chords": [profile["chord"] for profile in profiles],
        "heights": [profile["height"] for profile in profiles],
        "height": y,
        "lead": lead,
    }


def _header_height(font, first_page):
    return font * (3.95 if first_page else 1.35)


def paginate_systems(model, font=22.0, page_height=1642, width=1160, margin=70):
    font = float(font)
    label_w = _label_width(model, font)
    packed = pack_systems(model, font, width, margin, label_w)
    layouts = [_system_layout(model, chunk, font, label_w) for chunk in packed]
    footer = font * 1.15
    gap_between = font * 1.30
    pages = []
    used = 0.0
    for index, layout in enumerate(layouts):
        first_page = not pages
        header = _header_height(font, first_page)
        budget = page_height - header - footer
        add = layout["height"] + (0.0 if first_page else gap_between)
        if first_page or used + add > budget:
            pages.append([index])
            used = layout["height"]
        else:
            pages[-1].append(index)
            used += add
    if not pages:
        pages = [[]]
    return {
        "packed": packed,
        "layouts": layouts,
        "pages": pages,
        "pageCount": len(pages),
        "systems": len(packed),
        "systemsPerRow": max((len(page) for page in pages), default=0),
        "labelWidth": label_w,
        "margin": margin,
    }


def pagination(model, font=22.0, page_height=1642, width=1160, margin=70):
    """Kept for older callers."""
    info = paginate_systems(model, font, page_height, width, margin)
    return {
        "pageSize": info["systemsPerRow"],
        "pageCount": info["pageCount"],
        "systems": info["systems"],
        "systemsPerRow": info["systemsPerRow"],
        "systemHeight": round(info["layouts"][0]["height"], 2) if info["layouts"] else 0.0,
        "packed": info["packed"],
    }


# ------------------------------------------------------------------ drawing


def _credit_lines(model):
    work = model["work"]
    credits = []
    composer = str(work.get("composer") or "").strip()
    arranger = str(work.get("arranger") or "").strip()
    if composer:
        credits.append(composer)
    if arranger:
        credits.append(("编配 " + arranger) if not arranger.endswith(("编配", "编创")) else arranger)
    return credits


def _meta_line(model):
    tempo = model.get("tempo")
    parts = [model["key"]["label"], model["time"]["label"]]
    if tempo not in (None, "", 0):
        parts.append("♩ = %s" % (int(tempo) if float(tempo).is_integer() else tempo))
    return "   ·   ".join(parts)


def _draw_header_first(svg, model, font, width, margin, top, page_label):
    work = model["work"]
    center = width / 2.0
    title = work.get("title") or "未命名乐谱"
    title_size = font * 1.70
    title_y = top + title_size * 0.90
    svg.append(_text(center, title_y, title, title_size, INK, anchor="middle",
                     weight="700", family=SERIF,
                     extra={"letter-spacing": round(font * 0.10, 1)}))

    ensemble = (model.get("source") or {}).get("ensemble") or {}
    subtitle = str(ensemble.get("label") or "").strip()
    sub_y = title_y + font * 0.98
    if subtitle:
        svg.append(_text(center, sub_y, subtitle, font * 0.58, MUTED, anchor="middle",
                         extra={"letter-spacing": round(font * 0.16, 1)}))

    credits = _credit_lines(model)
    credit_y = top + font * 0.95
    for index, credit in enumerate(credits):
        svg.append(_text(width - margin, credit_y + index * font * 0.74, credit,
                         font * 0.55, INK_SOFT, anchor="end"))

    meta_y = sub_y + font * 1.28
    svg.append(_text(margin, meta_y, _meta_line(model), font * 0.62, INK,
                     weight="600", extra={"letter-spacing": round(font * 0.02, 1)}))

    confidence = float((model.get("source") or {}).get("confidence") or 0.0)
    if 0.0 < confidence < 0.999:
        svg.append(_text(width - margin, meta_y, "识谱置信度 %.0f%% · 建议对照原谱" % (confidence * 100),
                         font * 0.50, MUTED, anchor="end"))

    rule_y = meta_y + font * 0.62
    svg.append(_line(margin, rule_y, width - margin, rule_y, FAINT, 1.0))
    return rule_y + font * 0.72


def _draw_header_running(svg, model, font, width, margin, top, page_label):
    y = top + font * 0.82
    svg.append(_text(margin, y, model["work"].get("title") or "未命名乐谱", font * 0.54, MUTED))
    svg.append(_text(width - margin, y, _meta_line(model) + "   ·   " + page_label,
                     font * 0.50, MUTED, anchor="end"))
    rule_y = y + font * 0.46
    svg.append(_line(margin, rule_y, width - margin, rule_y, FAINT, 0.9))
    return rule_y + font * 0.52


def _draw_footer(svg, model, font, width, margin, height, page_label, first_page):
    y = height - font * 0.52
    svg.append(_line(margin, y - font * 0.62, width - margin, y - font * 0.62, FAINT, 0.9))
    left = ("0 休止　·　数字上下的点 = 高/低八度　·　下划线 = 减时线　·　- = 增时线　·　小节号在每行开头"
            if first_page else "简谱 · 由 score.json 换算生成，未人工校对")
    svg.append(_text(margin, y, left, font * 0.44, MUTED))
    svg.append(_text(width - margin, y, page_label, font * 0.46, MUTED, anchor="end"))


def _accidental_glyph(acc):
    text = str(acc or "")
    if not text:
        return ""
    return text.replace("##", "𝄪").replace("#", "♯").replace("bb", "𝄫").replace("b", "♭")


def _draw_cell_digits(svg, cell, center, baseline, size, ink, glyphs=None):
    tones = cell.get("tones") or []
    tones = list(reversed(tones))            # low tone first, drawn at the baseline
    if not tones:
        svg.append(_text(center, baseline, "0", size, ink, anchor="middle", weight="500"))
        return
    step = size * 1.02
    for index, tone in enumerate(tones):
        y = baseline - index * step
        digits = str(tone.get("d") if tone.get("d") is not None else 0)
        if glyphs is None:
            glyph = _accidental_glyph(tone.get("acc"))
        else:
            glyph = glyphs.get(id(tone)) or ""
        if glyph:
            # superscript, so a sharp never lands on the previous number
            svg.append(_text(center - size * 0.29, y - size * 0.27, glyph, size * 0.50, ink,
                             anchor="middle", weight="400",
                             family='"Segoe UI Symbol", "Noto Music", "Arial Unicode MS", ' + FONT))
        svg.append(_text(center, y, digits, size, ink, anchor="middle", weight="500"))
        octave = int(tone.get("oct") or 0)
        for dot in range(abs(octave)):
            if octave > 0:
                cy = y - size * 0.64 - dot * size * 0.28
            else:
                cy = y + size * 0.34 + dot * size * 0.28
            svg.append(_el("circle", {
                "cx": round(center, 1), "cy": round(cy, 1),
                "r": round(max(1.0, size * 0.068), 2), "fill": ink,
            }))
        if cell.get("dotted"):
            svg.append(_el("circle", {
                "cx": round(center + size * 0.46, 1), "cy": round(y - size * 0.30, 1),
                "r": round(max(1.0, size * 0.070), 2), "fill": ink,
            }))


def _draw_measure(svg, model, line, profile, measure_index, mx, mw, baseline, font, info, lyric_cursor=None):
    measure = model["measures"][measure_index]
    beats = max(0.5, float(measure["beats"]))
    pad = font * 0.60
    left = mx + pad
    span = max(font, mw - pad * 2)
    unit = span / beats
    group_unit = float((model.get("time") or {}).get("groupUnit") or 1.0)
    cells = _cells_for(model, line["id"], measure_index)

    centers = []
    for cell in cells:
        if cell.get("whole"):
            centers.append(mx + mw / 2.0)
        else:
            raw = left + _cell_rank(cell) * unit
            centers.append(min(max(raw, mx + pad * 0.75), mx + mw - pad * 0.75))

    # never shrink the digits: one font size for the whole score.  A dense bar
    # already gets a wider column from _measure_min_width, so the digits keep
    # their size and the system stays readable.
    size = font

    lyric_baseline = baseline + profile["lyricOffset"]
    underline_base = baseline + profile["underTop"]

    # 增时线: spread over the beats the note holds, always inside the measure
    for cell, center in zip(cells, centers):
        dashes = int(cell.get("dashes") or 0)
        if dashes <= 0 or cell.get("whole"):
            continue
        span_q = float(cell.get("span") or 0.0)
        for dash in range(dashes):
            px = left + (_cell_rank(cell) + span_q * (dash + 1) / (dashes + 1)) * unit
            px = min(max(px, left + size * 0.30), mx + mw - pad - size * 0.30)
            svg.append(_line(px - size * 0.26, baseline - size * 0.24,
                             px + size * 0.26, baseline - size * 0.24,
                             INK, max(1.2, size * 0.080), cap="round"))

    # an accidental holds for the rest of the measure: repeat it only when it
    # changes, and cancel a previous #/b with a natural sign (standard engraving)
    glyphs = {}
    in_force = {}
    for cell in cells:
        for tone in cell.get("tones") or []:
            key = (tone.get("d"), int(tone.get("oct") or 0))
            current = str(tone.get("acc") or "")
            previous = in_force.get(key, "")
            if current == previous:
                glyphs[id(tone)] = ""
                continue
            in_force[key] = current
            glyphs[id(tone)] = _accidental_glyph(current) or "♮"

    last_lyric_right = lyric_cursor[0] if lyric_cursor is not None else -1e9
    for cell, center in zip(cells, centers):
        if cell.get("whole"):
            # an empty bar prints one rest per beat, at the same size as the notes
            count = max(1, int(round(beats)))
            for beat_index in range(count):
                svg.append(_text(left + (beat_index + 0.5) * unit, baseline, "0", size,
                                 INK, anchor="middle", weight="500"))
            continue
        _draw_cell_digits(svg, cell, center, baseline, size, INK, glyphs)
        lyric = cell.get("lyric") or ""
        if lyric:
            lyric_size = font * 0.74
            text_width = _est_text_width(lyric, lyric_size)
            limit = max(unit * max(1.0, float(cell.get("span") or 1.0)) * 0.88, font * 0.55)
            if text_width > limit > 0:
                lyric_size *= max(0.34, limit / text_width)
                text_width = _est_text_width(lyric, lyric_size)
            # never let two syllables overlap: nudge the later one right
            lyric_x = center
            if lyric_x - text_width / 2.0 < last_lyric_right + 2.0:
                lyric_x = last_lyric_right + 2.0 + text_width / 2.0
            last_lyric_right = lyric_x + text_width / 2.0
            svg.append(_text(lyric_x, lyric_baseline, lyric, lyric_size, INK_SOFT,
                             anchor="middle"))
    if lyric_cursor is not None:
        lyric_cursor[0] = last_lyric_right

    # 减时线: joined inside each beat group, so 5 6 beams as one line
    groups = {}
    order = []
    for cell, center in zip(cells, centers):
        if cell.get("whole"):
            continue
        key = int(math.floor(_cell_rank(cell) / max(0.125, group_unit) + 1e-6))
        if key not in groups:
            groups[key] = []
            order.append(key)
        groups[key].append((cell, center))

    for key in order:
        members = groups[key]
        for depth in (1, 2, 3):
            run = []
            for cell, center in members:
                if int(cell.get("underlines") or 0) >= depth:
                    run.append((cell, center))
                else:
                    _flush_beam(svg, run, depth, underline_base, size, INK)
                    run = []
            _flush_beam(svg, run, depth, underline_base, size, INK)


def _flush_beam(svg, run, depth, base, size, ink):
    if not run:
        return
    y = base + (depth - 1) * size * 0.17
    first = run[0][1]
    last = run[-1][1]
    overhang = size * 0.22
    if len(run) == 1:
        first = last = run[0][1]
    svg.append(_line(first - overhang, y, last + overhang, y, ink,
                     max(1.1, size * 0.075), cap="round"))


def _draw_system(svg, model, chunk, layout, info, x0, y0, font, is_last_system):
    widths, scale = _system_widths(
        model, chunk, font, info["availableWidth"])
    margin = info["margin"]
    lines = model["lines"]
    profiles = layout["profiles"]
    baselines = layout["baselines"]
    tops = layout["tops"]
    lead = layout["lead"]
    height = layout["height"]

    bar_top = y0 + lead + font * 0.04
    bar_bottom = y0 + height - font * 0.10

    positions = []
    x = x0
    for index, measure_index in enumerate(chunk):
        positions.append((x, widths[index], measure_index))
        x += widths[index]

    offsets = {}
    for start, width, measure_index in positions:
        mark = _change_mark(model, measure_index)
        shift = _mark_width(mark, font)
        offsets[measure_index] = shift
        svg.append(_line(start + shift, bar_top, start + shift, bar_bottom, INK, 1.15))
        if mark:
            svg.append(_text(start + shift / 2.0, bar_top + (bar_bottom - bar_top) * 0.46,
                             mark, font * 0.72, ACCENT, anchor="middle", weight="700"))
    end_x = x
    if is_last_system:
        svg.append(_line(end_x - font * 0.16, bar_top, end_x - font * 0.16, bar_bottom, INK, 0.9))
        svg.append(_line(end_x, bar_top, end_x, bar_bottom, INK, 2.6))
    else:
        svg.append(_line(end_x, bar_top, end_x, bar_bottom, INK, 1.15))

    # measure number at the head of the system, plus a flag on overfull measures
    first_measure = model["measures"][chunk[0]]
    number_y = y0 + font * 0.44
    svg.append(_text(positions[0][0], number_y, first_measure["number"], font * 0.46, MUTED,
                     weight="600"))
    total = max(1, len(model["measures"]))
    if model["stats"].get("overflowMeasures", 0) <= total * 0.35:
        for start_x, width, measure_index in positions:
            if model["measures"][measure_index].get("overflow"):
                svg.append(_text(start_x + width - font * 0.30, number_y, "!",
                                 font * 0.40, "#b08442", weight="600"))

    # part labels + group brackets
    bracket_x = x0 - font * 0.42
    label_x = bracket_x - font * 0.22
    for index, line in enumerate(lines):
        svg.append(_text(label_x, y0 + baselines[index] - font * 0.10, line.get("label") or "",
                         font * 0.52, MUTED, anchor="end"))
    start = 0
    for index in range(1, len(lines) + 1):
        if index == len(lines) or lines[index].get("group") != lines[start].get("group"):
            if index - start > 1:
                top = tops[start] + y0 + font * 0.02
                bottom = baselines[index - 1] + y0 + font * 0.16
                svg.append(_line(bracket_x, top, bracket_x, bottom, "#6c7480", 1.4))
                svg.append(_line(bracket_x, top, bracket_x + font * 0.34, top, "#6c7480", 1.4))
                svg.append(_line(bracket_x, bottom, bracket_x + font * 0.34, bottom, "#6c7480", 1.4))
            start = index

    # the music
    for line_index, line in enumerate(lines):
        profile = profiles[line_index]
        baseline = y0 + baselines[line_index]
        lyric_cursor = [-1e9]
        for start_x, width, measure_index in positions:
            shift = offsets.get(measure_index, 0.0)
            _draw_measure(svg, model, line, profile, measure_index,
                          start_x + shift, width - shift,
                          baseline, font, info, lyric_cursor)


def render_svg(model, *, font=22, page=None, page_size=None, page_height=1642,
               width=1160, margin=70, header=True, show_lyrics=True):
    """Render the model to SVG. page=None -> one tall page with every system."""
    font = float(max(12, min(44, font)))
    info = paginate_systems(model, font, page_height, width, margin)
    packed = info["packed"]
    layouts = info["layouts"]
    label_w = info["labelWidth"]
    info["availableWidth"] = width - margin * 2 - label_w

    first_header = _header_height(font, True)
    running_header = _header_height(font, False)
    footer_h = font * 1.15
    gap_between = font * 1.30

    if page is None:
        page_systems = list(range(len(packed)))
        total = sum(layouts[i]["height"] for i in page_systems) + gap_between * max(0, len(page_systems) - 1)
        height = first_header + total + footer_h
        height = max(height, page_height)
        page_label = "共 %d 页" % info["pageCount"]
        first_page = True
    else:
        page_index = max(0, min(info["pageCount"] - 1, int(page)))
        page_systems = info["pages"][page_index]
        height = page_height
        page_label = "第 %d / %d 页" % (page_index + 1, info["pageCount"])
        first_page = page_index == 0

    svg = ["<svg xmlns=\"http://www.w3.org/2000/svg\" width=\"%d\" height=\"%d\" "
           "viewBox=\"0 0 %d %d\">" % (width, int(round(height)), width, int(round(height)))]
    svg.append(_el("rect", {"x": 0, "y": 0, "width": width, "height": round(height), "fill": "#ffffff"}))
    svg.append('<g font-family="%s">' % _attr(FONT))

    if first_page:
        top = _draw_header_first(svg, model, font, width, margin, margin * 0.62, page_label)
    else:
        top = _draw_header_running(svg, model, font, width, margin, margin * 0.62, page_label)

    x0 = margin + label_w
    cursor = top
    last_index = len(packed) - 1
    for position, system_index in enumerate(page_systems):
        layout = layouts[system_index]
        if position:
            cursor += gap_between
        _draw_system(svg, model, packed[system_index], layout, info, x0, cursor,
                     font, system_index == last_index)
        cursor += layout["height"]

    _draw_footer(svg, model, font, width, margin, height, page_label, first_page)
    svg.append("</g>")
    svg.append("</svg>")
    return "".join(svg)


def render_html(model, *, font=22, page_size=None, page_height=1642, width=1160):
    """Print-ready HTML: one A4-proportioned SVG per page, page-break between."""
    info = paginate_systems(model, font, page_height, width)
    page_count = info["pageCount"]
    svgs = [render_svg(model, font=font, page=index, page_height=page_height, width=width)
            for index in range(page_count)]
    title = xml_escape(model["work"].get("title") or "简谱")
    blocks = []
    for index, svg in enumerate(svgs):
        blocks.append('<div class="page">%s</div>' % svg)
    return """<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%s · 简谱</title>
<style>
  @page { size: A4 portrait; margin: 0; }
  html, body { margin: 0; padding: 0; background: #eceef2; }
  .bar { position: sticky; top: 0; z-index: 5; display: flex; gap: 10px; align-items: center;
         padding: 10px 16px; background: #1d2230; color: #fff; font-family: %s; font-size: 13px; }
  .bar button { height: 28px; padding: 0 12px; border-radius: 6px; border: 1px solid #4b5468;
                background: #2a3142; color: #fff; cursor: pointer; font-family: inherit; }
  .bar button:hover { border-color: #8fa4ff; }
  .sheet { max-width: 210mm; margin: 14px auto; }
  /* one .page == exactly one A4 sheet: the SVG is sized by height so it can never
     overflow into a blank extra page when printed */
  .page { background: #fff; box-shadow: 0 2px 18px rgba(0,0,0,.14);
          width: 210mm; height: 296mm; overflow: hidden; display: flex;
          align-items: flex-start; justify-content: center; }
  .page svg { height: 296mm; width: auto; max-width: 210mm; display: block; }
  @media print {
    html, body { background: #fff; }
    .bar { display: none; }
    .sheet { margin: 0; max-width: none; }
    .page { box-shadow: none; page-break-after: always; break-after: page; }
    .page:last-child { page-break-after: auto; break-after: auto; }
  }
</style>
</head>
<body>
<div class="bar">
  <strong>%s</strong>
  <span>%s · %s · 共 %d 页</span>
  <span style="flex:1"></span>
  <button onclick="window.print()">打印 / 另存为 PDF</button>
</div>
<div class="sheet">%s</div>
</body>
</html>
""" % (title, FONT, title, xml_escape(model["key"]["label"]), xml_escape(model["time"]["label"]),
       len(svgs), "".join(blocks))


def svg_page_count(model, font=22, page_height=1642, width=1160):
    info = paginate_systems(model, font, page_height, width)
    return {key: info[key] for key in ("pageCount", "systems", "systemsPerRow")}
