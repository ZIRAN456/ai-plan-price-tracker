#!/usr/bin/env python3
"""Build per-model value view from MoZhenZhen public plan pages (CC-BY-4.0).

Reads the 6 models in data/models.json, fetches the tracked plans' .md pages,
parses the "主力模型月可用额度估算（95% 缓存参考）" table, and writes
data/model_value.json.

Attribution: data from MoZhenZhen (https://mozhenzhen.com/plans), CC-BY-4.0.
"""
from __future__ import annotations

import json
import re
import sys
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

def load_plans() -> dict:
    """Read all plan rows from the weekly-synced coding-plans.md."""
    md = fetch("https://raw.githubusercontent.com/mozhenzhen/ai-pricing-and-free-quota/main/data/coding-plans.md")
    plans = {}
    for line in md.splitlines():
        m = re.search(r"\[\.md\]\(https://mozhenzhen\.com/plans/([a-z0-9\-]+)\.md\)", line)
        if not m:
            continue
        slug = m.group(1)
        first = line.strip().strip("|").split("|")[0].strip()
        first = first.replace("**", "")
        if " · " in first:
            provider, plan = first.split(" · ", 1)
        else:
            provider, plan = first, ""
        plans[slug] = (provider.strip(), plan.strip())
    return plans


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


def parse_plan(slug: str) -> dict:
    md = fetch(f"https://mozhenzhen.com/plans/{slug}.md")
    m = re.search(r"月费价格：\s*([^\n]+)", md)
    fee_text = m.group(1).strip() if m else ""
    mf = re.search(r"¥\s*([\d,.]+)", fee_text)
    fee_cny = float(mf.group(1).replace(",", "")) if mf else None

    quotas = {}
    sec = md.split("主力模型月可用额度估算", 1)[1] if "主力模型月可用额度估算" in md else ""
    for line in sec.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if cells and cells[0] == "":
            cells = cells[1:]
        if len(cells) < 3:
            continue
        model, tok, unit = cells[0], cells[1], cells[2]
        src = cells[3] if len(cells) > 3 else ""
        if not re.fullmatch(r"[\d.]+", tok):
            continue
        try:
            quotas[model] = {
                "monthly_tokens_yi": float(tok),
                "official_unit_cny_per_m": float(unit.replace("¥", "").strip()) if unit.startswith("¥") else None,
                "basis": src,
            }
        except ValueError:
            continue
    return {"fee_text": fee_text, "fee_cny": fee_cny, "quotas": quotas, "source": f"https://mozhenzhen.com/plans/{slug}"}


def main() -> int:
    models = json.loads((DATA / "models.json").read_text(encoding="utf-8"))
    order = [m["name"] for m in models["models"]]
    # Map AA display names to MoZhenZhen table model names
    alias = {
        "MiniMax-M4 Max": "MiniMax-M4",
        "Kimi K3.1 Pro": "Kimi K3.1 Pro",
        "Qwen4 Max": "Qwen4 Max",
        "GLM-5.4 Max": "GLM-5.4",
        "DeepSeek V4.1 Flash 1214 Max": "DeepSeek V4.1 Flash",
        "DeepSeek V4 Pro 0813 Max": "DeepSeek V4 Pro",
    }
    out = {"captured_at": None, "assumption": "95% 缓存参考（模真真口径）",
           "attribution": "数据来源：模真真 https://mozhenzhen.com/plans/*.md（CC-BY-4.0）",
           "models": {alias.get(n, n): [] for n in order}}

    plans = load_plans()
    for slug, (provider, label) in plans.items():
        try:
            p = parse_plan(slug)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] {slug}: {type(e).__name__}: {e}")
            continue
        for mname, q in p["quotas"].items():
            if mname not in out["models"]:
                continue
            entry = {
                "provider": provider,
                "plan": label,
                "monthly_fee_cny": p["fee_cny"],
                "fee_text": p["fee_text"],
                "monthly_tokens_yi": q["monthly_tokens_yi"],
                "effective_cny_per_yi": round(p["fee_cny"] / q["monthly_tokens_yi"], 4) if p["fee_cny"] else None,
                "basis": q["basis"],
                "source": p["source"],
            }
            out["models"][mname].append(entry)
        time.sleep(0.1)

    for mname, rows in out["models"].items():
        rows.sort(key=lambda r: (r["effective_cny_per_yi"] is None, r["effective_cny_per_yi"] or 1e9))
    out["captured_at"] = "2026-12-16"
    path = DATA / "model_value.json"
    path.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"wrote {path}")
    for mname, rows in out["models"].items():
        print(f"\n{mname} ({len(rows)} plans)")
        for r in rows[:5]:
            print(f"  {r['provider']} {r['plan']}: ¥{r['monthly_fee_cny']} / {r['monthly_tokens_yi']}亿 = "
                  f"{r['effective_cny_per_yi']} 元/亿")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
