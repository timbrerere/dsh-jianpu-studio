"""Jianpu Studio — A4 PDF export.

Renders the jianpu pages with the same engine as the viewer, then places each
page SVG on an exact A4 sheet (595.28 × 841.89 pt) as vector content.

    python engine/pdf.py --score path/score.json --out out.pdf [--parts p4]
                         [--font 22] [--title 标题]

The last stdout line is one JSON object, like cli.py.

Why not print the HTML: the browser print path lands on the printer's default
paper (Letter on many installs) and an SVG that is 0.1% taller than the sheet
spills a blank page; placing the SVG on an A4 page ourselves removes both.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import jianpu_engine as engine  # noqa: E402

A4 = (595.2756, 841.8898)


def pages_to_pdf(svg_pages):
    """Turn a list of page SVG strings into one A4 PDF (vector, one sheet each)."""
    import pymupdf

    out = pymupdf.open()
    for svg in svg_pages:
        source = pymupdf.open("svg", svg.encode("utf-8"))
        source_pdf = pymupdf.open("pdf", source.convert_to_pdf())
        source.close()
        rect = source_pdf[0].rect
        scale = min(A4[0] / rect.width, A4[1] / rect.height)
        width, height = rect.width * scale, rect.height * scale
        left = (A4[0] - width) / 2.0
        top = (A4[1] - height) / 2.0
        page = out.new_page(width=A4[0], height=A4[1])
        page.show_pdf_page(pymupdf.Rect(left, top, left + width, top + height), source_pdf, 0)
        source_pdf.close()
    stream = out.tobytes(garbage=4, deflate=True)
    out.close()
    return stream


def build_pdf(score_path, parts=None, font=22, target_beats=16):
    score = engine.load_score(score_path)
    model = engine.convert(score, part_ids=parts, target_beats=target_beats,
                           source_path=os.path.abspath(score_path))
    info = engine.paginate_systems(model, float(font))
    svgs = [engine.render_svg(model, font=font, page=index) for index in range(info["pageCount"])]
    return pages_to_pdf(svgs), model, info


def main(argv):
    parser = argparse.ArgumentParser(prog="jianpu-pdf")
    parser.add_argument("--score", required=True)
    parser.add_argument("--out", required=True)
    parser.add_argument("--parts")
    parser.add_argument("--font", type=float, default=22)
    parser.add_argument("--beats", type=float, default=16)
    parser.add_argument("--title")
    args = parser.parse_args(argv)

    parts = [item.strip() for item in str(args.parts or "").split(",") if item.strip()] or None
    pdf, model, info = build_pdf(args.score, parts=parts, font=args.font, target_beats=args.beats)
    out = os.path.abspath(args.out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    with open(out, "wb") as handle:
        handle.write(pdf)
    print(json.dumps({
        "ok": True,
        "path": out,
        "bytes": len(pdf),
        "pages": info["pageCount"],
        "lines": [line["label"] for line in model["lines"]],
        "title": model["work"]["title"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as error:  # noqa: BLE001 - the Host reads this JSON
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
