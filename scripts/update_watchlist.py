#!/usr/bin/env python3
"""Refresh data/watchlist.json from the source community avoid-list repo.

Sources (union, deduped):
  1. data/scores.json overseas items whose readme.tier contains 避坑
  2. data/scores.json domestic items whose readme.grade contains 避坑,
     or whose summary contains a 计费避坑 warning
  3. docs/coding-plans.md section 3.3 black-box warnings (xKiro etc.)

Matching rules stay conservative: a badge only hits a provider name when
the source entity is the same product line. Hand-verified aliases live in
ALIASES below (e.g. source "华为云 MaaS 个人版" == our "华为云 Token Plan",
verified by identical tier prices 59/149/399/799).
"""
from __future__ import annotations

import json
import re
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
OUT = DATA / "watchlist.json"
BASE = "https://raw.githubusercontent.com/jundestiny-bit/ai-subscription/main/"
REPO = "https://github.com/jundestiny-bit/ai-subscription"
UA = "Mozilla/5.0 (ai-plan-price-tracker watchlist refresh)"
CST = timezone(timedelta(hours=8))

# Hand-verified aliases: source name -> (match, also_match, label)
ALIASES = {
    "charmhyper": ("Charm", "", "Charm Hyper（Crush）"),
    "华为云maas个人版": ("华为云 MaaS", "华为云 Token Plan", "华为云 MaaS 个人版"),
    "traeintl": ("TRAE International", "TRAE Intl", "TRAE International"),
}


def fetch(name: str) -> str:
    req = urllib.request.Request(BASE + name, headers={"User-Agent": UA})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")


def clean(text: str) -> str:
    t = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", str(text or ""))
    t = re.sub(r"<[^>]+>", " ", t)
    t = t.replace("**", "").replace("`", "")
    return re.sub(r"\s+", " ", t).strip()


def abs_url(md_link: str) -> str:
    m = re.search(r"\]\(([^)]+)\)", md_link or "")
    if not m:
        return f"{REPO}/blob/main/docs/coding-plans.md"
    u = m.group(1).strip()
    if u.startswith("http"):
        return u
    u = u.lstrip("./")
    return f"{REPO}/blob/main/{u}"


def norm_key(name: str) -> str:
    return re.sub(r"[^0-9A-Za-z\u4e00-\u9fff]", "", name or "").lower()


def entry_for(name: str, score: str, reason: str, url: str, status: str) -> dict:
    key = norm_key(name)
    if key in ALIASES:
        match, also, label = ALIASES[key]
    else:
        match, also, label = name, "", name
    e = {
        "match": match,
        "label": label,
        "status": status,
        "score": score,
        "reason": clean(reason)[:240],
        "source_url": url,
    }
    if also:
        e["also_match"] = also
        # keep key order readable: match, also_match, label...
        e = {"match": e["match"], "also_match": also, "label": label,
             "status": status, "score": score, "reason": e["reason"],
             "source_url": url}
    return e


def main() -> int:
    scores = json.loads(fetch("data/scores.json"))
    coding = fetch("docs/coding-plans.md")

    entries: list[dict] = []
    seen: set[str] = set()

    def add(name, score, reason, url, status):
        k = norm_key(name)
        if k in seen or not name.strip():
            return
        seen.add(k)
        entries.append(entry_for(name, score, reason, url, status))

    # 1) overseas avoid tier
    for it in scores.get("overseas", {}).get("items", []):
        rd = it.get("readme") or {}
        if "避坑" not in str(rd.get("tier", "")):
            continue
        score = clean(rd.get("score_cell", "")).replace("**", "")
        add(it.get("name", ""), score, rd.get("summary", ""),
            abs_url(rd.get("platform", "")), "避坑")

    # 2) domestic avoid grade / billing-avoid summary
    for it in scores.get("domestic", {}).get("items", []):
        rd = it.get("readme") or {}
        grade = str(rd.get("grade", ""))
        summary = str(rd.get("summary", ""))
        is_avoid = "避坑" in grade
        is_billing = ("避坑" in summary) and not is_avoid
        if not (is_avoid or is_billing):
            continue
        dims = it.get("dims") or []
        total = sum(dims) if dims and all(isinstance(x, (int, float)) for x in dims) else ""
        if is_avoid:
            score = str(total)
            status = "避坑"
        else:
            score = f"{clean(grade)} / {total}".strip(" /")
            status = "计费避坑"
        add(it.get("name", ""), score, summary,
            abs_url(rd.get("platform", "")), status)

    # 3) section 3.3 black-box names (not in scores.json; lines live inside a
    #    blockquote, so strip the leading '>' before matching)
    m = re.search(r"###\s+3\.3.*?(?=\n###\s+3\.4)", coding, re.S)
    if m:
        sec = m.group(0)
        for raw in sec.splitlines():
            line = raw.strip().lstrip(">").strip()
            if not line.startswith("- **"):
                continue
            nm = re.search(r"\*\*([A-Za-z][A-Za-z0-9]*)", line)
            if not nm:
                continue
            star = re.search(r"(\d+(?:\.\d+)?★)", line)
            add(nm.group(1), star.group(1) if star else "", clean(line.lstrip("- ")),
                f"{REPO}/blob/main/docs/coding-plans.md", "避坑")

    if not entries:
        print("[watchlist] no entries parsed, aborting (keeping old file)")
        return 1

    matched_labels: set[str] = set()
    matched_provs: list[str] = []
    mv_path = DATA / "model_value.json"
    if mv_path.exists():
        mv = json.loads(mv_path.read_text(encoding="utf-8"))
        provs = sorted({e.get("provider", "") for es in mv.get("models", {}).values() for e in es})
        for p in provs:
            for e in entries:
                keys = [e.get("match", "")] + ([e["also_match"]] if e.get("also_match") else [])
                if any(k and k in p for k in keys):
                    matched_provs.append(p)
                    matched_labels.add(e["label"])
                    break
    unmatched_labels = [e["label"] for e in entries if e["label"] not in matched_labels]
    note = (
        "第三方社区避坑名单（海外+国内+避坑专区），仅作提示，不并入本站价格口径。"
        "同名不同主体不误伤：TRAE International 不标 TRAE 国内版。"
        f"每日由 scripts/update_watchlist.py 从来源仓库自动刷新，共 {len(entries)} 条；"
        f"命中本站供应商 {len(matched_provs)} 家：{'、'.join(matched_provs) or '无'}；"
        f"其余 {len(unmatched_labels)} 条本站未收录：{'、'.join(unmatched_labels) or '无'}。"
    )
    doc = {
        "source_repo": REPO,
        "source_file": "三来源合集：docs/coding-plans.md §三 避坑专区（3.1–3.6）+ data/scores.json 海外避坑 tier + data/scores.json 国内避坑 grade/计费避坑行；scripts/update_watchlist.py 每日自动刷新",
        "fetched_at": datetime.now(CST).strftime("%Y-%m-%d"),
        "note": note,
        "avoid_pill": "⚠️社区避坑",
        "entries": entries,
    }
    OUT.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"[watchlist] wrote {OUT} entries={len(entries)} matched={matched_provs}")
    for e in entries:
        print(f"  - {e['label']} | {e['status']} | {e['score']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
