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
from datetime import datetime
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"

# If a product has both mainland and international editions, keep only the mainland one.
DROP_PROVIDERS = {
    "Alibaba Cloud Token Plan",
    "Alibaba Cloud Coding Plan",
    "MiniMax M Plan（国际）",
    "TRAE 国际版",
    "WorkBuddy 国际版",
}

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

    # Discounted list price, e.g. "¥27/月（原价 ¥50/月）" -> promo 27 vs regular 50
    regular_fee_cny, regular_fee_text, orig_promo_note = None, None, None
    mo = re.search(r"[（(]\s*原价\s*¥\s*([\d,.]+)\s*/\s*月\s*[）)]", fee_text)
    if mo:
        regular_fee_cny = float(mo.group(1).replace(",", ""))
        regular_fee_text = f"¥{mo.group(1)}/月"
        fee_text = re.sub(r"\s*[（(]\s*原价[^）)]*[）)]", "", fee_text).strip()
        orig_promo_note = "限时价"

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
    # Plan-level promo: "月付首月享 8 折"
    first_factor, first_note = None, None
    fm = re.search(r"月付首月享\s*([\d.]+)\s*折", md)
    if fm:
        first_factor = float(fm.group(1)) / 10.0
        first_note = f"首月{fm.group(1)}折"

    # Model-specific promo: "<model> 当前限时 8 折"
    model_promos = {}
    for pm in re.finditer(r"^\s*-\s*([^\s（(]+)\s*当前限时\s*([\d.]+)\s*折", md, re.M):
        model_promos[pm.group(1).strip()] = (float(pm.group(2)) / 10.0, f"{pm.group(1)} 限时{pm.group(2)}折")

    return {"fee_text": fee_text, "fee_cny": fee_cny, "quotas": quotas, "source": f"https://mozhenzhen.com/plans/{slug}",
            "regular_fee_cny": regular_fee_cny, "regular_fee_text": regular_fee_text, "orig_promo_note": orig_promo_note,
            "first_factor": first_factor, "first_note": first_note, "model_promos": model_promos}


# MoZhenZhen renamed some quota rows with a build date suffix,
# e.g. "DeepSeek V4.1 Flash 1214" / "DeepSeek V4.1 Flash 1017".
# Normalize to the canonical tracked name, preferring the undated row
# and otherwise the newest dated build, so a plan counts once.
DATED_RE = re.compile(r"^(.+?)\s+(\d{4})$")


def canonical_model(raw: str) -> str:
    m = DATED_RE.match(raw.strip())
    return m.group(1).strip() if m else raw.strip()


def fold_quotas(quotas: dict) -> dict:
    """Collapse dated variants of the same model into one entry per canonical name."""
    by_canon: dict[str, list] = {}
    for raw, q in quotas.items():
        by_canon.setdefault(canonical_model(raw), []).append((raw, q))
    out = {}
    for canon, items in by_canon.items():
        exact = [q for raw, q in items if raw.strip() == canon]
        if exact:
            out[canon] = exact[0]
            continue
        dated = []
        for raw, q in items:
            m = DATED_RE.match(raw.strip())
            dated.append((m.group(2) if m else "", q))
        dated.sort(key=lambda x: x[0])
        out[canon] = dated[-1][1] if dated else items[0][1]
    return out

def snapshot_promos() -> dict:
    """Official promo prices captured in the latest daily snapshot, keyed by (provider, plan)."""
    snaps = sorted((DATA / "snapshots").glob("*.json"))
    if not snaps:
        return {}
    facts = json.loads(snaps[-1].read_text(encoding="utf-8")).get("facts", {})
    out = {}
    b = facts.get("bailian", {})
    for tier, key in (("Lite", "lite"), ("Essential", "essential")):
        if b.get(key + "_new_cny") is not None:
            out[("阿里·百炼 Token Plan", tier)] = (float(b[key + "_new_cny"]), "新客首月价")
    q = facts.get("qianfan", {})
    labels = {"mini": "Mini", "lite": "Lite", "standard": "Standard", "pro": "Pro", "max": "Max"}
    for key, label in labels.items():
        if q.get(key + "_first_cny") is not None:
            out[("百度千帆 Token Plan（积分制）", label)] = (float(q[key + "_first_cny"]), "新客首购价")
    return out


def main() -> int:
    models = json.loads((DATA / "models.json").read_text(encoding="utf-8"))
    order = [m["name"] for m in models["models"]]
    # Map AA display names to MoZhenZhen table model names
    alias = {
        "MiniMax-M4 Max": "MiniMax-M4",
        "Kimi K3.1 Pro Max": "Kimi K3.1 Pro",
        "Kimi K3.1 Pro": "Kimi K3.1 Pro",
        "Kimi K3.2 Flash Max": "Kimi K3.2 Flash",
        "Qwen4 Max": "Qwen4 Max",
        "GLM-5.4 Max": "GLM-5.4",
        "DeepSeek V4.1 Flash 1214 Max": "DeepSeek V4.1 Flash",
        "DeepSeek V4 Pro 0813 Max": "DeepSeek V4 Pro",
    }
    out = {"captured_at": None, "assumption": "95% 缓存参考（模真真口径）",
           "attribution": "数据来源：模真真 https://mozhenzhen.com/plans/*.md（CC-BY-4.0）",
           "models": {}}
    for n in order:
        # Explicit aliases first; fall back to dropping AA's " Max" suffix.
        key = alias.get(n) or (n[:-4].strip() if n.endswith(" Max") else n)
        out["models"].setdefault(key, [])

    plans = load_plans()
    snap_promo = snapshot_promos()
    for slug, (provider, label) in plans.items():
        if provider in DROP_PROVIDERS:
            continue
        try:
            p = parse_plan(slug)
        except Exception as e:  # noqa: BLE001
            print(f"[warn] {slug}: {type(e).__name__}: {e}")
            continue
        for mname, q in fold_quotas(p["quotas"]).items():
            if mname not in out["models"]:
                continue
            fee = p["fee_cny"]
            tokens = q["monthly_tokens_yi"]
            if not fee or not tokens:
                continue
            reg_fee = p.get("regular_fee_cny") or fee
            reg_fee_text = p.get("regular_fee_text") or p["fee_text"]
            reg_eff = round(reg_fee / tokens, 4)
            eff = round(fee / tokens, 4)
            fee_used = fee
            tokens_used = tokens
            fee_text_used = p["fee_text"]
            promo_note = p.get("orig_promo_note")
            sp = snap_promo.get((provider, label))
            if sp:
                fee_used = sp[0]
                promo_note = sp[1]
                fee_text_used = f"¥{fee_used:g}/月"
                eff = round(fee_used / tokens_used, 4)
            elif mname in p.get("model_promos", {}):
                factor, promo_note = p["model_promos"][mname]
                tokens_used = round(tokens / factor, 4)
                eff = round(fee / tokens_used, 4)
            elif p.get("first_factor"):
                factor = p["first_factor"]
                fee_used = round(fee * factor, 2)
                promo_note = p["first_note"]
                fee_text_used = f"¥{fee_used:g}/月"
                eff = round(fee_used / tokens_used, 4)
            entry = {
                "provider": provider,
                "plan": label,
                "monthly_fee_cny": fee_used,
                "fee_text": fee_text_used,
                "regular_monthly_fee_cny": reg_fee,
                "regular_fee_text": reg_fee_text,
                "promo_applied": promo_note is not None,
                "promo_note": promo_note,
                "monthly_tokens_yi": tokens_used,
                "effective_cny_per_yi": eff,
                "regular_effective_cny_per_yi": reg_eff,
                "basis": q["basis"],
                "source": p["source"],
            }
            out["models"][mname].append(entry)
        time.sleep(0.1)

    for mname, rows in out["models"].items():
        rows.sort(key=lambda r: (r["effective_cny_per_yi"] is None, r["effective_cny_per_yi"] or 1e9))
        if not rows:
            print(f"[warn] {mname}: 0 套餐（模真真未收录或名称未映射）")
    out["captured_at"] = datetime.now().astimezone().strftime("%Y-%m-%d")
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
