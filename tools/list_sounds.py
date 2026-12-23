#!/usr/bin/env python3
"""Writes sounds.json from the MP3 files in sounds/adhan and sounds/pre. The app shows the file name as the title."""
import json, pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent


def entries(kind):
    folder = ROOT / "sounds" / kind
    files = sorted(f.name for f in folder.glob("*") if f.suffix.lower() == ".mp3") if folder.is_dir() else []
    return [{"name": name.rsplit(".", 1)[0].strip(), "file": name} for name in files]


data = {"adhan": entries("adhan"), "pre": entries("pre")}
(ROOT / "sounds.json").write_text(json.dumps(data, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
print(data)
