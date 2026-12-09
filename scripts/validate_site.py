#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static integrity checks for FYWATCH; no third-party Python packages required."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["index.html", "national.html", "national-logic.html", "margin.html", "margin-logic.html", "fund.html", "unlock.html", "industry.html"]
errors = []


def require(condition, message):
    if not condition:
        errors.append(message)


def json_after(text, marker):
    start = text.index(marker) + len(marker)
    return json.JSONDecoder().raw_decode(text[start:].lstrip())[0]


for name in PAGES:
    path = ROOT / name
    require(path.exists() and path.stat().st_size > 1000, f"missing or empty page: {name}")
    if not path.exists():
        continue
    text = path.read_text(encoding="utf-8")
    require('/page/page_comm/inject.js' not in text, f"host injection remains in {name}")
    require('assets/site.js' in text, f"refresh script missing in {name}")
    for ref in re.findall(r'(?:src|href)="([^"]+)"', text):
        if ref.startswith(("http://", "https://", "#", "mailto:", "javascript:")):
            continue
        clean = ref.split("?", 1)[0].split("#", 1)[0]
        if clean and not clean.startswith("/"):
            require((ROOT / clean).exists(), f"broken local reference in {name}: {clean}")

national = (ROOT / "national.html").read_text(encoding="utf-8")
margin = (ROOT / "margin.html").read_text(encoding="utf-8")
logic = (ROOT / "national-logic.html").read_text(encoding="utf-8")
fund = (ROOT / "fund.html").read_text(encoding="utf-8")
unlock = (ROOT / "unlock.html").read_text(encoding="utf-8")
industry = (ROOT / "industry.html").read_text(encoding="utf-8")
home_page = (ROOT / "index.html").read_text(encoding="utf-8")
home_script = (ROOT / "assets/home.js").read_text(encoding="utf-8")
require('id="summaryData"' in home_page, "inline summary data missing")
require('refreshSummary();' in home_script, "immediate summary refresh missing")
require('id="national-star50"' in home_page and 'id="national-chinext"' in home_page, "independent growth colors missing")
require('data-sec="4"' in national and 'data-sec="10"' in national, "national sections 4/10 missing")
require('data-sec="8"' in logic and 'fy-logic-primer' in logic, "national logic content missing")
for element in ["estVal", "offVal", "c_main", "t_recent", "chart2a", "chart2b", "chart2d"]:
    require(f'id="{element}"' in margin, f"margin element missing: {element}")
require("第一部分｜行业仓位周报" in fund and "第二部分｜Q3末重仓科技" in fund, "fund report sections missing")
for element in ["chart-month", "chart-dec", "chart-ind", "tbl-top", "unlock-event-chart"]:
    require(f'id="{element}"' in unlock, f"unlock element missing: {element}")
require("70 起" in unlock and "+22.5%" in unlock and "-4.1%" in unlock, "unlock history study missing")
for element in ["overview", "stocks", "crowding", "method", "stockBody", "indBody", "drawer"]:
    require(f'id="{element}"' in industry, f"industry element missing: {element}")
require("function openStock" in industry and "function openIndustry" in industry, "industry click interactions missing")
require('<button data-page="dividends">' not in industry and '<button data-page="top50">' not in industry, "hidden industry tabs still present")

margin_data = json_after((ROOT / "data/margin.js").read_text(encoding="utf-8"), "var DATA = ")
series = margin_data["series"]
require(len(series["dates"]) == len(series["wb"]) == len(series["csi"]), "margin series length mismatch")
require(series["dates"][-1] == margin_data["kpi"]["official_date"], "margin official date mismatch")
require(series["dates"][-1] == "2026-12-08" or series["dates"][-1] > "2026-12-08", "unexpected stale margin fixture")
summary = json.loads((ROOT / "data/summary.json").read_text(encoding="utf-8"))
for key in ["national", "margin", "fund", "unlock", "industry"]:
    require(key in summary, f"summary section missing: {key}")
require(summary["national"]["date"] == json_after(national, "var NC = ")["dates"][-1], "national summary date mismatch")
require(summary["unlock"]["date"] == json_after(unlock, "const D =")["cutoff"], "unlock summary date mismatch")
require(f'"asof":"{summary["industry"]["date"]}"' in industry, "industry summary date mismatch")

node = shutil.which("node")
if node:
    with tempfile.TemporaryDirectory() as tmp:
        scripts = []
        for name in PAGES:
            text = (ROOT / name).read_text(encoding="utf-8")
            for i, code in enumerate(re.findall(r'<script(?![^>]*\bsrc=)(?![^>]*type="application/json")[^>]*>(.*?)</script>', text, re.S | re.I)):
                if code.strip():
                    scripts.append((f"{name}.{i}.js", code))
        scripts.extend((str(p.relative_to(ROOT)), p.read_text(encoding="utf-8")) for p in
                       [ROOT / "assets/home.js", ROOT / "assets/site.js", ROOT / "data/summary.js", ROOT / "data/margin.js"])
        for i, (name, code) in enumerate(scripts):
            target = Path(tmp) / f"check_{i}.js"
            target.write_text(code, encoding="utf-8")
            result = subprocess.run([node, "--check", str(target)], capture_output=True, text=True)
            require(result.returncode == 0, f"JavaScript syntax error in {name}: {(result.stderr or result.stdout)[:500]}")
else:
    print("[warn] node not found; JavaScript syntax check skipped")

if errors:
    print("VALIDATION FAILED")
    for error in errors:
        print("-", error)
    raise SystemExit(1)
print(f"VALIDATION OK: {len(PAGES)} pages, {len(series['dates'])} margin days, official {series['dates'][-1]}")
