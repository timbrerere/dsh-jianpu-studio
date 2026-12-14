# Jianpu Studio · dsh-jianpu-studio

[中文](README.md) | English

Turns the recognised scores of Universal Score Studio (`score.json`) into
numbered musical notation (jianpu) and lays them out for reading, printing and
singing. It runs on its own and only reads the score data.

## What it does

- **Conversion**: staff pitches become scale degrees 1–7, rests become `0`;
  out-of-key notes get `#` / `b` derived from the key signature; octave dots;
  duration underlines (1–3) and dots; `-` for held beats; barlines, time/key
  signature, tempo and recognition confidence in the header.
- **Parts**: one row per SATB voice, piano split by clef (or by pitch when there
  is no bass clef), other instruments by part. Voices can be toggled and the
  page re-lays out (not merely hidden).
- **Publication-style layout**: a shared time grid so barlines and beats line up
  across voices, one staff per row with measure numbers, beams joined per beat,
  accidentals written once per measure with a natural sign when the key returns,
  whole-measure rests centred.
- **Lyrics** under each note, shrinking to fit; A4-proportioned SVG pages
  (1160×1642).
- **Panel**: work list, voice chips, beats per row, font size, page turning,
  `Esc` to close.
- **Export**: one SVG for the whole piece, and an HTML page for printing/PDF
  (`@page A4`).

## Install

From GitHub (recommended):

```
github:timbrerere/dsh-jianpu-studio
```

Or **Plugins → Add plugin → local directory**, or
`plugin_manager install_bundle target=<absolute path>`.

Then open **简谱工作室** in the sidebar.

Data defaults: `~/.dsh/dsh-jianpu-studio/` for cache and exports, and
`~/.dsh/dsh-score-studio/` for the recognised scores (read-only; install
Universal Score Studio first). Both can be changed with `config.dataDir` /
`config.scoreDataDir` in `cordis.patch.yml`.

## What is deliberately not implemented

- No jianpu **editor**: you cannot drag notes or edit durations/lyrics and write
  them back.
- No direct **MusicXML / MIDI import**: it only reads `score.json` from Score
  Studio.
- No AI proofreading: recognition mistakes (wrong pitch, wrong rhythm, voices
  crossing) are not corrected here; they are quantified and reported in the
  header.
- Mid-line clef/time changes are not marked separately; key and time signatures
  appear once in the header.
- Lyrics are shown as recognised; one syllable spanning several notes is written
  under the first note only.

## PDF export (A4, vector)

Browser printing lands on the printer's default paper, and an SVG slightly
taller than A4 spills a blank page. The engine can write the PDF directly:

```powershell
python engine/pdf.py --score <score.json> --out <out.pdf> [--parts Bass] [--font 22]
```

Each page SVG is centred on an exact A4 sheet (595.28 × 841.89 pt), as vector
content. The panel's **打印 / PDF** button still uses browser printing.

The engraving rules (beats, rests, inline metre/key changes, lyrics, checklist)
live in [docs/jianpu-rules.zh.md](docs/jianpu-rules.zh.md).

## Engine

`engine/jianpu_engine.py` is pure standard library: conversion, layout and
SVG/HTML rendering. `engine/cli.py` is the host entry point;
`engine/acceptance.py` is the three-sample acceptance script
(`python engine/acceptance.py`).

## Limits

- Jianpu is a transcription of what Score Studio recognised, not a second
  recognition pass; an inaccurate OMR result stays inaccurate here.
- Fonts: the SVG uses the viewer's system font for numbers and lyrics, so line
  breaks may shift slightly between machines.
- Printing depends on the browser's print dialog honouring `@page A4`.

## License

MIT, see [LICENSE](LICENSE).
