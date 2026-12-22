#!/usr/bin/env python3
"""AI plan price tracker v1.

Fetch official pages, extract a small set of price/quota facts, write a daily
snapshot, diff against the previous snapshot.

- No LLM, no ranking, no recommendation.
- If a source fails to parse, the provider is marked unverified; prior values
  are NOT reused as current.
"""
from __future__ import annotations

import argparse
import gzip
import html
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SNAPSHOTS = DATA / "snapshots"
CST = timezone(timedelta(hours=8))
UA = "Mozilla/5.0 (ai-plan-price-tracker; local monitor)"


def _openurl(req, timeout=30):
    try:
        scripts = str(Path.home() / "AppData/Local/hermes/scripts")
        if scripts not in sys.path:
            sys.path.insert(0, scripts)
        from netutil import safe_urlopen  # local helper with retry
        return safe_urlopen(req, timeout=timeout)
    except Exception:
        return urllib.request.urlopen(req, timeout=timeout)


def fetch(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Encoding": "identity"})
    r = _openurl(req)
    b = r.read()
    if b[:2] == b"\x1f\x8b":
        b = gzip.decompress(b)
    return b.decode("utf-8", "ignore")


def plain_html(s: str) -> str:
    s = re.sub(r"<script[\s\S]*?</script>|<style[\s\S]*?</style>", "", s)
    s = re.sub(r"<[^>]+>", " ", s)
    return re.sub(r"\s+", " ", html.unescape(s))


def _int(s: str) -> int:
    return int(s.replace(",", ""))


def _num(s: str):
    v = float(s.replace(",", ""))
    return int(v) if v.is_integer() else v


def parse_opencode() -> dict:
    md = fetch("https://opencode.ai/docs/console/go.md")
    m = re.search(r"\|\s*\*\*Go\*\*\s*\|\s*\*\*\$(\d+)/month\*\*", md)
    mp = re.search(r"\|\s*\*\*Go Plus\*\*\s*\|\s*\*\*\$(\d+)/month\*\*", md)
    data = json.loads(fetch("https://opencode.ai/inference/go/v1/models"))
    model = next(x for x in data["data"] if x.get("id") == "deepseek-v4.1-flash")
    go = model["go"]["monthly_usage"]
    cost = model["cost"]["text"]
    mults = model["cost"].get("multipliers") or []
    peak = max((m.get("factor", 1) for m in mults), default=1)
    return {
        "go_price_usd": _int(m.group(1)) if m else None,
        "go_plus_price_usd": _int(mp.group(1)) if mp else None,
        "flash_monthly_go_usd": go.get("go"),
        "flash_monthly_go_plus_usd": go.get("go-plus"),
        "flash_input_usd_m": cost["input"]["price"],
        "flash_cache_read_usd_m": cost["input"]["cache"]["read"],
        "flash_output_usd_m": cost["output"]["price"],
        "peak_factor": peak,
    }


def parse_commandcode() -> dict:
    md = fetch("https://commandcode.ai/docs/markdown/resources/pricing-limits/index.md")
    txt = plain_html(fetch("https://commandcode.ai/zh/pricing"))
    mm = re.search(
        r"\| GOAT \| \$(\d+) \| Up to \$(\d+) of usage \| Up to \$(\d+) \| Up to \$(\d+) \|",
        md,
    )
    # Only the GOAT per-model allowance is relevant; the page also lists Max ($150)
    # and Pro ($110), so taking max() would incorrectly turn GOAT into $150.
    fm = re.search(
        r"按模型限额\s*\$?\s*(\d+)\s*可用于\s*DeepSeek V4\.1 Flash",
        txt,
    )
    price = re.search(r"GOAT\s*\$\s*(\d+)\s*/月", txt)
    return {
        "goat_price_usd": _int(mm.group(1)) if mm else (_int(price.group(1)) if price else None),
        "goat_monthly_cap_usd": _int(mm.group(2)) if mm else None,
        "goat_5h_usd": _int(mm.group(3)) if mm else None,
        "goat_weekly_usd": _int(mm.group(4)) if mm else None,
        "goat_monthly_usd": _int(mm.group(2)) if mm else None,
        "flash_allowance_usd": _int(fm.group(1)) if fm else None,
    }


def parse_bailian() -> dict:
    t = plain_html(fetch("https://help.aliyun.com/zh/model-studio/token-plan-personal-overview"))
    pm = re.search(
        r"定价\s*(\d+)\s*元/月\s*新用户限时价\s*([\d.]+)\s*元/月\s*"
        r"(\d+)\s*元/月\s*新用户限时价\s*([\d.]+)\s*元/月\s*"
        r"(\d+)\s*元/月\s*(\d+)\s*元/月",
        t,
    )
    cm = re.search(
        r"每月限额\s*([\d,]+)\s*Credits\s*([\d,]+)\s*Credits\s*"
        r"([\d,]+)\s*Credits\s*([\d,]+)\s*Credits",
        t,
    )
    out = {}
    if pm:
        out.update({
            "lite_price_cny": _int(pm.group(1)),
            "lite_new_cny": _num(pm.group(2)),
            "essential_price_cny": _int(pm.group(3)),
            "essential_new_cny": _num(pm.group(4)),
            "standard_price_cny": _int(pm.group(5)),
            "pro_price_cny": _int(pm.group(6)),
        })
    if cm:
        out.update({
            "lite_credits": _int(cm.group(1)),
            "essential_credits": _int(cm.group(2)),
            "standard_credits": _int(cm.group(3)),
            "pro_credits": _int(cm.group(4)),
        })
    out["night_discount_deepseek_5x"] = ("22:00" in t and "deepseek-v4.1-flash" in t)
    return out


def parse_tencent() -> dict:
    t = plain_html(fetch("https://cloud.tencent.com/document/product/1823/130060"))
    out = {}
    for key, label in (("lite", "Lite"), ("standard", "Standard"), ("pro", "Pro"), ("max", "Max")):
        m = re.search(
            rf"（{label}）\s*每订阅月\s*([\d,]+)\s*积分\s*([\d.]+)\s*元/月", t
        )
        if m:
            out[f"{key}_credits"] = _int(m.group(1))
            out[f"{key}_price_cny"] = _num(m.group(2))
    last = re.search(r"（Max）\s*每订阅月\s*([\d,]+)\s*积分\s*([\d.]+)\s*元/月", t)
    if last:
        out["max_credits"] = _int(last.group(1))
        out["max_price_cny"] = _num(last.group(2))
    out["lists_deepseek_v4_1_flash"] = "deepseek-v4.1-flash" in t
    return out


def parse_volcengine() -> dict:
    md = fetch("https://docs.volcengine.com/docs/zh/ark/agent-plan-personal-plan-overview.md")
    t = re.sub(r"\s+", " ", md)
    pm = re.search(
        r"\|价格 \|(\d+) 元/月 \|(\d+) 元/月 \|(\d+) 元/月 \|(\d+) 元/月 \|", t
    )
    mm = re.search(
        r"\|月额度（AFP） \|([\d,]+) \|([\d,]+) \|([\d,]+) \|([\d,]+) \|", t
    )
    wm = re.search(
        r"\|周额度（AFP） \|([\d,]+) \|([\d,]+) \|([\d,]+) \|([\d,]+) \|", t
    )
    hm = re.search(
        r"\|5小时额度（AFP） \|([\d,]+) \|([\d,]+) \|([\d,]+) \|([\d,]+) \|", t
    )
    out = {}
    for idx, key in enumerate(("small", "medium", "large", "max")):
        if pm:
            out[f"{key}_price_cny"] = _int(pm.group(idx + 1))
        if mm:
            out[f"{key}_afp_month"] = _int(mm.group(idx + 1))
        if wm:
            out[f"{key}_afp_week"] = _int(wm.group(idx + 1))
        if hm:
            out[f"{key}_afp_5h"] = _int(hm.group(idx + 1))
    out["lists_hermes_agent"] = "Hermes Agent" in t
    return out


def parse_qianfan() -> dict:
    t = plain_html(fetch("https://cloud.baidu.com/doc/qianfan/s/Dmrabu8b6?v=20261208b"))
    seg = re.search(
        r"套餐类型 月度Token额度（单位：Tokens） 月度积分额度（单位：个） 价格（元/月）(.*?)套餐使用说明",
        t,
    )
    out = {}
    if seg:
        s = seg.group(1)
        pats = {
            "mini": r"Mini\s+([\d.]+万)\s+(\d+)\s+([\d.]+)",
            "lite": r"Lite\s+([\d.]+万)\s+(\d+)\s+([\d.]+)",
            "standard": r"Standard\s+—+\s+(\d+)\s+([\d.]+)",
            "pro": r"Pro\s+([\d.]+亿)\s+(\d+)\s+([\d.]+)",
            "max": r"Max\s+([\d.]+亿)\s+(\d+)\s+([\d.]+)",
        }
        for k, pat in pats.items():
            m = re.search(pat, s)
            if not m:
                continue
            if k == "standard":
                out["standard_credits"] = _int(m.group(1))
                out["standard_price_cny"] = _num(m.group(2))
            else:
                out[f"{k}_tokens"] = m.group(1)
                out[f"{k}_credits"] = _int(m.group(2))
                out[f"{k}_price_cny"] = _num(m.group(3))
    for label, key in (("Mini", "mini"), ("Lite", "lite"), ("Standard", "standard"), ("Pro", "pro"), ("Max", "max")):
        m = re.search(
            rf"(?:^| ){label}(?:（新增）)?\s+([\d.]+)元\s+[\d,]+(?:\s*\+\s*[\d,]+)?\s+",
            t,
        )
        if m and "首购" in t[max(0, m.start() - 120):m.start()]:
            out[f"{key}_first_cny"] = _num(m.group(1))
    out["deepseek_v4_1_flash_night_2x"] = (
        "DeepSeek-V4.1-Flash" in t and "22:00-次日8:00享2折" in t
    )
    return out


PARSERS = {
    "opencode": parse_opencode,
    "commandcode": parse_commandcode,
    "bailian": parse_bailian,
    "tencent": parse_tencent,
    "volcengine": parse_volcengine,
    "qianfan": parse_qianfan,
}

SOURCES = {
    "opencode": "https://opencode.ai/docs/console/go/ + /inference/go/v1/models",
    "commandcode": "https://commandcode.ai/zh/pricing",
    "bailian": "https://help.aliyun.com/zh/model-studio/token-plan-personal-overview",
    "tencent": "https://cloud.tencent.com/document/product/1823/130060",
    "volcengine": "https://docs.volcengine.com/docs/zh/ark/agent-plan-personal-plan-overview.md",
    "qianfan": "https://cloud.baidu.com/doc/qianfan/s/Dmrabu8b6",
}


def latest_snapshot(before_date: str):
    if not SNAPSHOTS.exists():
        return None
    files = sorted(p for p in SNAPSHOTS.glob("*.json") if p.stem < before_date)
    return files[-1] if files else None


def diff_facts(old: dict, new: dict) -> list[str]:
    changes = []
    for prov, facts in new.items():
        if prov not in old:
            # previous snapshot lacked this source (fetch failure); do not log fake None -> value diffs
            continue
        of = old.get(prov, {})
        for k, v in facts.items():
            if k in ("unverified",):
                continue
            if isinstance(v, dict):
                continue
            if of.get(k) != v:
                changes.append(f"{prov}.{k}: {of.get(k)!r} -> {v!r}")
    return changes


def run_check() -> int:
    now = datetime.now(CST)
    date = now.strftime("%Y-%m-%d")
    snap = {"date": date, "fetched_at": now.isoformat(timespec="seconds"), "facts": {}, "errors": {}}
    for prov, fn in PARSERS.items():
        try:
            facts = fn()
            if not facts or all(v is None for v in facts.values()):
                raise ValueError("empty parse")
            snap["facts"][prov] = facts
        except Exception as e:  # noqa: BLE001
            snap["errors"][prov] = f"{type(e).__name__}: {e}"
    SNAPSHOTS.mkdir(parents=True, exist_ok=True)
    out_path = SNAPSHOTS / f"{date}.json"
    out_path.write_text(json.dumps(snap, ensure_ascii=False, indent=2), encoding="utf-8")
    prev_path = latest_snapshot(date)
    if prev_path:
        old = json.loads(prev_path.read_text(encoding="utf-8"))
        missing = sorted(p for p in snap["facts"] if p not in old.get("facts", {}))
        if missing:
            print("上一期缺源，跳过 diff：", ", ".join(missing))
        changes = diff_facts(old.get("facts", {}), snap["facts"])
        if changes:
            print(f"[{date}] {len(changes)} 项变动（对比 {prev_path.stem}）")
            for c in changes:
                print("  -", c)
            # append a change log record (one JSON line per changed field)
            logp = DATA / "changes.jsonl"
            with logp.open("a", encoding="utf-8") as fh:
                for c in changes:
                    prov, rest = c.split(".", 1)
                    field, vals = rest.split(": ", 1)
                    oldv, _, newv = vals.partition(" -> ")
                    fh.write(json.dumps({
                        "date": date, "provider": prov, "field": field,
                        "old": oldv, "new": newv, "source": SOURCES.get(prov, ""),
                    }, ensure_ascii=False) + "\n")
        else:
            print(f"[{date}] 无变动")
    else:
        print(f"[{date}] 首份快照已写入 {out_path}")
    if snap["errors"]:
        print("抓取失败：", json.dumps(snap["errors"], ensure_ascii=False))
    print("ok")
    return 0


def run_report() -> int:
    files = sorted(SNAPSHOTS.glob("*.json")) if SNAPSHOTS.exists() else []
    if not files:
        print("尚无快照，请先运行 --check")
        return 1
    snap = json.loads(files[-1].read_text(encoding="utf-8"))
    f = snap.get("facts", {})
    print(f"AI 套餐价格快照 · {snap.get('date')}")
    if "opencode" in f:
        o = f["opencode"]
        print(f"- OpenCode：Go ${o.get('go_price_usd')}/月，Flash 月额度 ${o.get('flash_monthly_go_usd')}；"
              f"输入 ${o.get('flash_input_usd_m')}/M、缓存读 ${o.get('flash_cache_read_usd_m')}/M、输出 ${o.get('flash_output_usd_m')}/M；峰时×{o.get('peak_factor')}")
    if "commandcode" in f:
        c = f["commandcode"]
        print(f"- Command Code：GOAT ${c.get('goat_price_usd')}/月，Flash 额度 ${c.get('flash_allowance_usd')}；"
              f"5h ${c.get('goat_5h_usd')} / 周 ${c.get('goat_weekly_usd')} / 月 ${c.get('goat_monthly_usd')}")
    if "bailian" in f:
        b = f["bailian"]
        print(f"- 百炼 Token Plan：Lite ¥{b.get('lite_price_cny')}（新客 {b.get('lite_new_cny')}）/ {b.get('lite_credits')} Credits；"
              f"Essential ¥{b.get('essential_price_cny')}（新客 {b.get('essential_new_cny')}）/ {b.get('essential_credits')}；"
              f"Standard ¥{b.get('standard_price_cny')} / {b.get('standard_credits')}；Pro ¥{b.get('pro_price_cny')} / {b.get('pro_credits')}")
    if "tencent" in f:
        tx = f["tencent"]
        print(f"- 腾讯 Token Plan：Lite ¥{tx.get('lite_price_cny')} / {tx.get('lite_credits')} 积分；"
              f"Standard ¥{tx.get('standard_price_cny')} / {tx.get('standard_credits')}；"
              f"Pro ¥{tx.get('pro_price_cny')} / {tx.get('pro_credits')}；Max ¥{tx.get('max_price_cny')} / {tx.get('max_credits')}")
    if "volcengine" in f:
        v = f["volcengine"]
        print(f"- 火山方舟 Agent Plan：Small ¥{v.get('small_price_cny')} / {v.get('small_afp_month')} AFP；"
              f"Medium ¥{v.get('medium_price_cny')} / {v.get('medium_afp_month')}；"
              f"Large ¥{v.get('large_price_cny')} / {v.get('large_afp_month')}；"
              f"Max ¥{v.get('max_price_cny')} / {v.get('max_afp_month')}；"
              f"Hermes 在支持列表={v.get('lists_hermes_agent')}")
    if "qianfan" in f:
        q = f["qianfan"]
        print(f"- 百度千帆 Token Plan：Mini ¥{q.get('mini_price_cny')} / {q.get('mini_credits')} 积分；"
              f"Lite ¥{q.get('lite_price_cny')} / {q.get('lite_credits')}；"
              f"Standard ¥{q.get('standard_price_cny')} / {q.get('standard_credits')}；"
              f"Pro ¥{q.get('pro_price_cny')} / {q.get('pro_credits')}；"
              f"Max ¥{q.get('max_price_cny')} / {q.get('max_credits')}；"
              f"首购价 Mini/Lite={q.get('mini_first_cny')}/{q.get('lite_first_cny')}")
    if snap.get("errors"):
        print("未核实：", ", ".join(snap["errors"]))
    return 0


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true", help="抓取并写快照、比对上一期")
    ap.add_argument("--report", action="store_true", help="打印最新快照")
    a = ap.parse_args()
    if a.check:
        raise SystemExit(run_check())
    if a.report:
        raise SystemExit(run_report())
    ap.print_help()
