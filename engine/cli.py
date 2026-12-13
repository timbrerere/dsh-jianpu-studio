"""Command line interface for the Jianpu Studio engine.

Invoked by the Host plugin (index.js) and by the acceptance test script:

  cli.py summary --score path/score.json [--parts p1,p2]
  cli.py svg     --score path/score.json --out file.svg [--page N | --all]
                 [--font 22] [--beats 16]
  cli.py html    --score path/score.json --out file.html [--font 22]

The last stdout line is always one JSON object.
"""

from __future__ import annotations

import argparse
import json
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import jianpu_engine as engine  # noqa: E402


def _parts(value):
    if not value:
        return None
    return [item.strip() for item in str(value).split(",") if item.strip()]


def main(argv):
    parser = argparse.ArgumentParser(prog="jianpu")
    sub = parser.add_subparsers(dest="command", required=True)

    for name in ("summary", "svg", "html"):
        cmd = sub.add_parser(name)
        cmd.add_argument("--score", required=True)
        cmd.add_argument("--out")
        cmd.add_argument("--parts")
        cmd.add_argument("--font", type=float, default=22)
        cmd.add_argument("--beats", type=float, default=16)
        if name == "svg":
            cmd.add_argument("--page", type=int)
            cmd.add_argument("--all", action="store_true")
            cmd.add_argument("--width", type=int, default=1160)
            cmd.add_argument("--page-height", type=int, default=1642)

    args = parser.parse_args(argv)
    score = engine.load_score(args.score)
    model = engine.convert(
        score,
        part_ids=_parts(args.parts),
        target_beats=args.beats,
        source_path=os.path.abspath(args.score),
    )
    summary = engine.summarize(model)

    if args.command == "summary":
        print(json.dumps({"ok": True, "summary": summary}, ensure_ascii=False))
        return 0

    if args.command == "svg":
        page = None if getattr(args, "all", False) else args.page
        if page is None and not getattr(args, "all", False):
            page = 0
        svg = engine.render_svg(model, font=args.font, page=page,
                                width=args.width, page_height=args.page_height)
        out = os.path.abspath(args.out or "jianpu.svg")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as handle:
            handle.write(svg)
        meta = engine.svg_page_count(model, font=args.font, page_height=args.page_height)
        print(json.dumps({
            "ok": True, "path": out, "bytes": os.path.getsize(out),
            "page": page, "all": bool(getattr(args, "all", False)),
            "pages": meta, "stats": summary["stats"],
        }, ensure_ascii=False))
        return 0

    if args.command == "html":
        html = engine.render_html(model, font=args.font)
        out = os.path.abspath(args.out or "jianpu.html")
        os.makedirs(os.path.dirname(out), exist_ok=True)
        with open(out, "w", encoding="utf-8") as handle:
            handle.write(html)
        meta = engine.svg_page_count(model, font=args.font)
        print(json.dumps({
            "ok": True, "path": out, "bytes": os.path.getsize(out),
            "pages": meta, "stats": summary["stats"],
        }, ensure_ascii=False))
        return 0

    print(json.dumps({"ok": False, "error": "unknown command"}, ensure_ascii=False))
    return 2


if __name__ == "__main__":
    try:
        sys.exit(main(sys.argv[1:]))
    except Exception as error:  # noqa: BLE001 - the Host reads this JSON
        print(json.dumps({"ok": False, "error": str(error)}, ensure_ascii=False))
        sys.exit(1)
