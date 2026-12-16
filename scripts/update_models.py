#!/usr/bin/env python3
"""Refresh data/models.json from the Artificial Analysis leaderboard.

Rule: take domestic-vendor models whose AA Intelligence Index is strictly higher
than the highest DeepSeek model, plus that top DeepSeek model itself.
"""
from __future__ import annotations

import html
import json
import re
import sys
import urllib.request
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
URL = "https://artificialanalysis.ai/leaderboards/models"

DOMESTIC_VENDORS = {
    "DeepSeek", "MiniMax", "Kimi", "Moonshot", "Alibaba", "Qwen", "Z AI", "Zhipu",
    "Tencent", "Baidu", "Xiaomi", "StepFun", "InclusionAI", "ByteDance",
    "Huawei", "iFlytek", "01.AI", "Baichuan", "Shanghai Innovation Institute",
    "Joy Future Academy", "Ant Group", "Meituan", "Kuaishou",
}
VENDOR_CN = {
    "Kimi": "月之暗面", "Moonshot": "月之暗面", "Alibaba": "阿里", "Qwen": "阿里",
    "Z AI": "智谱", "Zhipu": "智谱", "Tencent": "腾讯", "Baidu": "百度",
}


def fetch(url: str) -> str:
    scripts = str(Path.home() / "AppData/Local/hermes/scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)
    try:
        from netutil import safe_urlopen
        r = safe_urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30)
    except Exception:
        r = urllib.request.urlopen(urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"}), timeout=30)
    return r.read().decode("utf-8", "ignore")


def parse_rows(page: str) -> list[dict]:
    rows = []
    for tr in re.findall(r"<tr\b[^>]*>(.*?)</tr>", page, re.S):
        tds = re.findall(r"<td\b[^>]*>(.*?)</td>", tr, re.S)
        if len(tds) < 2:
            continue
        alt = re.search(r'<img[^>]*alt="([^"]*)"', tds[0])
        if not alt:
            continue
        name = re.sub(r"<!--.*?-->", "", tds[0])
        name = html.unescape(re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", name))).strip()
        score_txt = re.sub(r"<[^>]+>", " ", tds[1]).strip()
        if not re.fullmatch(r"[\d.]+", score_txt):
            continue
        rows.append({"score": float(score_txt), "vendor": alt.group(1), "name": name})
    return rows


def slug(name: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")
    return re.sub(r"-+", "-", s)


def main() -> int:
    try:
        page = fetch(URL)
    except Exception as e:  # noqa: BLE001
        print(f"[error] fetch failed: {type(e).__name__}: {e}")
        return 1
    rows = parse_rows(page)
    if len(rows) < 10:
        print(f"[error] parsed only {len(rows)} rows")
        return 1
    ds = [r for r in rows if r["vendor"] == "DeepSeek"]
    if not ds:
        print("[error] no DeepSeek row found")
        return 1
    top_ds = max(ds, key=lambda r: r["score"])
    threshold = top_ds["score"]

    picked = []
    seen = set()
    for r in rows:
        if r["vendor"] == "DeepSeek":
            continue
        if r["vendor"] not in DOMESTIC_VENDORS:
            continue
        if r["score"] <= threshold:
            continue
        if r["name"] in seen:
            continue
        seen.add(r["name"])
        picked.append({
            "id": slug(r["name"]),
            "name": r["name"],
            "score": int(r["score"]) if float(r["score"]).is_integer() else r["score"],
            "vendor": VENDOR_CN.get(r["vendor"], r["vendor"]),
            "domestic": True,
        })
    picked.sort(key=lambda x: (-x["score"], x["name"]))
    picked.append({
        "id": slug(top_ds["name"]),
        "name": top_ds["name"],
        "score": int(top_ds["score"]) if float(top_ds["score"]).is_integer() else top_ds["score"],
        "vendor": "DeepSeek",
        "domestic": True,
    })

    out = {
        "source": URL,
        "metric": "Artificial Analysis Intelligence Index",
        "captured_at": datetime.now().astimezone().strftime("%Y-%m-%d"),
        "rule": "国内厂商中 AA 分高于最高分 DeepSeek 模型的模型，加最高分 DeepSeek 模型",
        "deepseek_top_score": int(threshold) if float(threshold).is_integer() else threshold,
        "models": picked,
    }
    path = DATA / "models.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {path}: {len(picked)} models, threshold={threshold}")
    for m in picked:
        print(f"  {m['score']} | {m['vendor']} | {m['name']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
