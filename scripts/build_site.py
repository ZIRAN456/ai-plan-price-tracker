#!/usr/bin/env python3
"""Build docs/index.html from the template + data files."""
from __future__ import annotations

import html
import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SNAP_DIR = DATA / "snapshots"
TEMPLATE = ROOT / "scripts" / "site_template.html"

SOURCE_BY_PROVIDER = {
    "opencode": "https://opencode.ai/docs/console/go/",
    "commandcode": "https://commandcode.ai/docs/plans/goat",
    "bailian": "https://help.aliyun.com/zh/model-studio/token-plan-personal-overview",
    "tencent": "https://cloud.tencent.com/document/product/1823/130060",
    "volcengine": "https://docs.volcengine.com/docs/ark/agent-plan-personal-plan-overview",
    "qianfan": "https://cloud.baidu.com/doc/qianfan/s/Dmrabu8b6",
}

# ---------- 社区避坑标注（第三方名单，仅提示，不进价格口径） ----------
def _load_watchlist() -> list[dict]:
    """读取 data/watchlist.json；缺失/损坏时返回空名单（标注不阻断构建）。"""
    p = DATA / "watchlist.json"
    if not p.exists():
        return []
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return []
    entries = d.get("entries", []) if isinstance(d, dict) else []
    return [e for e in entries if isinstance(e, dict) and e.get("match")]


def _watch_hit(provider: str, watchlist: list[dict]) -> dict | None:
    """返回命中的第一条避坑记录。同名不同主体靠 match 串精确控制（如 TRAE 国际版不误伤 TRAE 国内版）。"""
    if not provider:
        return None
    for e in watchlist:
        keys = [e.get("match", "")]
        if e.get("also_match"):
            keys.append(e["also_match"])
        for k in keys:
            if k and k in provider:
                return e
    return None


def _watch_pill(provider: str, watchlist: list[dict]) -> str:
    """供应商名后追加避坑徽章（带来源链接与理由 tooltip）。"""
    hit = _watch_hit(provider, watchlist)
    if not hit:
        return ""
    reason = str(hit.get("reason", "")).replace("&", "&amp;").replace('"', "&quot;")
    score = str(hit.get("score", ""))
    text = f'⚠️社区避坑{(" " + score) if score else ""}'
    url = str(hit.get("source_url", ""))
    if url:
        return f' <a class="watch-pill" href="{html.escape(url, quote=True)}" title="{html.escape(reason, quote=True)}" target="_blank" rel="noopener">{html.escape(text)}</a>'
    return f' <span class="watch-pill" title="{html.escape(reason, quote=True)}">{html.escape(text)}</span>'


def _watch_site_hit(entry: dict, providers: list[str]) -> bool:
    """该名单条目是否命中本站已收录的供应商（官方套餐或按模型折算里出现过）。"""
    keys = [k for k in (entry.get("match", ""), entry.get("also_match", "")) if k]
    return any(k in p for p in providers for k in keys)


def _load_watch_briefs() -> dict:
    """读取 data/watchlist_briefs.json（match -> 一句话问题概括）；缺失/损坏返回空（自动兜底）。"""
    p = DATA / "watchlist_briefs.json"
    if not p.exists():
        return {}
    try:
        d = json.loads(p.read_text(encoding="utf-8"))
    except Exception:
        return {}
    b = d.get("briefs", {}) if isinstance(d, dict) else {}
    return b if isinstance(b, dict) else {}


_BRIEF_MAX = 46


def _watch_brief(entry: dict, briefs: dict) -> str:
    """一句话问题概括：优先取人工概括表，缺失时从第三方原文自动截取兜底。"""
    b = str(briefs.get(str(entry.get("match") or ""), "") or "").strip()
    if b:
        return b
    reason = str(entry.get("reason") or "").strip()
    if not reason:
        return "—"
    if "⚠️" in reason:
        reason = reason.split("⚠️")[-1].strip()
    reason = re.sub(r"（[^（）]*(?:复评|v\d+\.\d+)[^（）]*）", "", reason).strip("；;。 ")
    if len(reason) > _BRIEF_MAX:
        reason = reason[:_BRIEF_MAX].rstrip("、，；; ") + "…"
    return reason or "—"


def watch_table(watchlist: list[dict], briefs: dict | None = None) -> str:
    """页内展示今日避坑名单：名称 / 一句话问题概括 / 原文链接（详情交给第三方原文）。"""
    if not watchlist:
        return ('<table><tbody><tr><td class="muted">今日暂未取到避坑名单'
                '（data/watchlist.json 缺失或为空，日刷会自动重试）。</td></tr></tbody></table>')
    briefs = briefs or {}
    trs = []
    for e in watchlist:
        name = e.get("label") or e.get("match") or ""
        brief = _watch_brief(e, briefs)
        url = str(e.get("source_url") or "")
        src = f'<a href="{html.escape(url, quote=True)}" target="_blank" rel="noopener">原文</a>' if url else '<span class="muted">—</span>'
        trs.append(
            f"<tr><td class='w-name'>{_e(name)}</td><td>{_e(brief)}</td>"
            f"<td class='w-nowrap'>{src}</td></tr>"
        )
    return (
        "<table class='watch-table'><thead><tr><th>平台 / 供应商</th>"
        "<th>问题概括</th><th>详情</th></tr></thead>"
        f"<tbody>{''.join(trs)}</tbody></table>"
    )


def official_providers(snap: dict) -> list[str]:
    """官方套餐的供应商家数（按供应商去重，不按套餐档位计）。"""
    seen: dict[str, None] = {}
    for r in official_rows(snap):
        seen.setdefault(r[0], None)
    return list(seen)


def _e(v) -> str:
    return html.escape(str(v if v is not None else "—"))


def official_rows(snap: dict) -> list[tuple]:
    f = snap.get("facts", {})
    rows = []
    o = f.get("opencode", {})
    if o:
        rows.append(("OpenCode", "Go", f"${o.get('go_price_usd')}", "—",
                     f"Flash 月额度 ${o.get('flash_monthly_go_usd')}",
                     "5h 20% / 周 50% / 月 100%", SOURCE_BY_PROVIDER["opencode"]))
        rows.append(("OpenCode", "Go Plus", f"${o.get('go_plus_price_usd')}", "—",
                     f"Flash 月额度 ${o.get('flash_monthly_go_plus_usd')}",
                     "同上", SOURCE_BY_PROVIDER["opencode"]))
    c = f.get("commandcode", {})
    if c:
        rows.append(("Command Code", "GOAT", f"${c.get('goat_price_usd')}", "—",
                     f"Flash 额度 ${c.get('flash_allowance_usd')}；月池 ${c.get('goat_monthly_usd')}",
                     f"5h ${c.get('goat_5h_usd')} / 周 ${c.get('goat_weekly_usd')}；充值额度可结转",
                     SOURCE_BY_PROVIDER["commandcode"]))
    b = f.get("bailian", {})
    if b:
        for tier, key in (("Lite", "lite"), ("Essential", "essential"), ("Standard", "standard"), ("Pro", "pro")):
            promo = f"新客 ¥{b.get(key + '_new_cny')}" if tier in ("Lite", "Essential") else "—"
            credits = f"{b.get(key + '_credits'):,} Credits/月" if b.get(key + "_credits") else "—"
            rows.append(("阿里云百炼", f"Token Plan {tier}", f"¥{b.get(key + '_price_cny')}", promo, credits,
                         "华北2（北京）；仅限交互式编程/智能体工具；夜间 22-08 折扣", SOURCE_BY_PROVIDER["bailian"]))
    tx = f.get("tencent", {})
    if tx:
        for tier, key in (("Lite", "lite"), ("Standard", "standard"), ("Pro", "pro"), ("Max", "max")):
            rows.append(("腾讯云", f"Token Plan {tier}", f"¥{tx.get(key + '_price_cny')}", "—",
                         f"{tx.get(key + '_credits'):,} 积分/月", "仅限交互式使用；积分不结转", SOURCE_BY_PROVIDER["tencent"]))
    v = f.get("volcengine", {})
    if v:
        for tier, key in (("Small", "small"), ("Medium", "medium"), ("Large", "large"), ("Max", "max")):
            rows.append(("火山方舟", f"Agent Plan {tier}", f"¥{v.get(key + '_price_cny')}", "—",
                         f"{v.get(key + '_afp_month'):,} AFP/月（5h {v.get(key + '_afp_5h'):,} / 周 {v.get(key + '_afp_week'):,}）",
                         "支持 Hermes Agent；文本/向量模型禁止 API 调用", SOURCE_BY_PROVIDER["volcengine"]))
    q = f.get("qianfan", {})
    if q:
        for tier, key in (("Mini", "mini"), ("Lite", "lite"), ("Standard", "standard"), ("Pro", "pro"), ("Max", "max")):
            promo = f"首购 ¥{q.get(key + '_first_cny')}" if q.get(key + "_first_cny") is not None else "—"
            rows.append(("百度千帆", f"Token Plan 积分制 {tier}", f"¥{q.get(key + '_price_cny')}", promo,
                         f"{q.get(key + '_credits'):,} 积分/月", "仅限交互式编程/智能体工具；夜间 22-08 2折",
                         SOURCE_BY_PROVIDER["qianfan"]))
    return rows


def official_table(snap: dict, watchlist: list[dict] | None = None) -> str:
    rows = official_rows(snap)
    wl = watchlist or []
    if not rows:
        return '<table><tbody><tr><td class="muted">暂无快照</td></tr></tbody></table>'
    trs = []
    for p, plan, regular, promo, quota, note, url in rows:
        promo_html = f'<span class="promo-pill">{_e(promo)}</span>' if promo not in ("—", "") else '<span class="muted">—</span>'
        trs.append(
            f"<tr><td>{_e(p)}{_watch_pill(p, wl)}</td><td>{_e(plan)}</td><td class='num'>{_e(regular)}</td>"
            f"<td>{promo_html}</td><td>{_e(quota)}</td><td>{_e(note)}</td>"
            f"<td><a href=\"{_e(url)}\">来源</a></td></tr>"
        )
    return (
        "<table class=\"official-table\"><thead><tr><th>供应商</th><th>套餐</th><th>常规价</th><th>活动/折扣价</th>"
        "<th>额度</th><th>关键规则</th><th>来源</th></tr></thead>"
        f"<tbody>{''.join(trs)}</tbody></table>"
    )


def change_table(chgs: list[dict], watchlist: list[dict] | None = None) -> str:
    wl = watchlist or []
    if not chgs:
        return (
            "<table><thead><tr><th>日期</th><th>供应商</th><th>字段</th><th>旧值</th><th>新值</th><th>来源</th></tr></thead>"
            '<tbody><tr><td colspan="6" class="muted">首日建档，暂无已捕获的变动记录；此后每日比对，价变自动写入 data/changes.jsonl。</td></tr></tbody></table>'
        )
    trs = []
    for x in chgs[-100:]:
        prov = str(x.get('provider') or '')
        trs.append(
            f"<tr><td class='num'>{_e(x.get('date'))}</td><td>{_e(prov)}{_watch_pill(prov, wl)}</td>"
            f"<td>{_e(x.get('field'))}</td><td>{_e(x.get('old'))}</td><td>{_e(x.get('new'))}</td>"
            f"<td><a href=\"{_e(x.get('source',''))}\">来源</a></td></tr>"
        )
    return (
        "<table><thead><tr><th>日期</th><th>供应商</th><th>字段</th><th>旧值</th><th>新值</th><th>来源</th></tr></thead>"
        f"<tbody>{''.join(trs)}</tbody></table>"
    )


def main() -> int:
    watchlist = _load_watchlist()
    models = json.loads((DATA / "models.json").read_text(encoding="utf-8"))
    mv = json.loads((DATA / "model_value.json").read_text(encoding="utf-8"))
    names = list(mv["models"].keys())
    model_meta = {m["name"]: m for m in models["models"]}
    # 模真真 uses short model names; AA uses full snapshot names.
    aa_aliases = {
        "MiniMax-M4": "MiniMax-M4 Max",
        "DeepSeek V4.1 Flash": "DeepSeek V4.1 Flash 1214 Max",
        "Kimi K3.1 Pro": "Kimi K3.1 Pro Max",
        "Kimi K3.2 Flash": "Kimi K3.2 Flash Max",
    }

    snaps = sorted(SNAP_DIR.glob("*.json")) if SNAP_DIR.exists() else []
    snap = json.loads(snaps[-1].read_text(encoding="utf-8")) if snaps else {}

    chgs = []
    chg_path = DATA / "changes.jsonl"
    if chg_path.exists():
        for line in chg_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    chgs.append(json.loads(line))
                except Exception:
                    pass

    tabs, sections = [], []
    for i, name in enumerate(names):
        rows = mv["models"][name]
        shown = rows[:30]
        pages = max(1, (len(shown) + 14) // 15)
        trs = []
        for idx, r in enumerate(shown, 1):
            fee_cell = _e(r.get("fee_text") or r.get("monthly_fee_cny") or "")
            if r.get("promo_applied"):
                fee_cell += f' <span class="promo-pill">{_e(r.get("promo_note"))}</span>'
                if r.get("regular_monthly_fee_cny") != r.get("monthly_fee_cny"):
                    fee_cell += f'<br><span class="old-fee">原价 {_e(r.get("regular_fee_text"))}</span>'
            prov = str(r.get('provider') or '')
            trs.append(
                f"<tr data-page='{(idx - 1) // 15 + 1}'><td class='num'>{idx}</td><td>{_e(prov)}{_watch_pill(prov, watchlist)}</td><td>{_e(r.get('plan'))}</td>"
                f"<td class='fee-cell'>{fee_cell}</td><td class='num'>{_e(r.get('monthly_tokens_yi'))}</td>"
                f"<td class='num'>{_e(r.get('effective_cny_per_yi'))}</td><td>{_e(r.get('basis'))}</td>"
                f"<td><a href=\"{_e(r.get('source'))}\">来源</a></td></tr>"
            )
        meta = model_meta.get(aa_aliases.get(name, name)) or model_meta.get(name + " Max") or {}
        tabs.append(
            f'<button data-target="m{i}" class="{"active" if i == 0 else ""}">{_e(name)}</button>'
        )
        pager = ""
        if pages > 1:
            pager = (
                '<div class="pager">'
                '<button class="pg-prev" disabled>上一页</button>'
                f'<span class="pg-info">第 1 / {pages} 页</span>'
                '<button class="pg-next">下一页</button>'
                '</div>'
            )
        hidden_promo = sum(1 for r in rows[30:] if r.get("promo_applied"))
        promo_hint = f" · 前 30 名之外另有 {hidden_promo} 个活动价套餐" if hidden_promo else ""
        sections.append(
            f'<section class="model{" active" if i == 0 else ""}" id="m{i}">'
            f'<div class="model-head"><h2>{_e(name)}</h2>'
            f'<span class="badge">AA {_e(meta.get("score", "-"))} · {_e(meta.get("vendor", ""))}</span>'
            f'<span class="muted">共 {len(rows)} 个含该模型的套餐 · 显示前 30 个（每页 15 个）{_e(promo_hint)}</span></div>'
            "<table><thead><tr><th>#</th><th>供应商</th><th>套餐</th><th>月费</th>"
            "<th>该模型月可用（亿 token）</th><th>折算（元/亿）</th><th>口径</th><th>来源</th></tr></thead>"
            f"<tbody>{''.join(trs)}</tbody></table>{pager}</section>"
        )

    snap_time = str(snap.get("fetched_at", "—")).replace("T", " ")[:16]
    # 官方供应商（按供应商去重）与避坑名单命中统计
    off_provs = official_providers(snap)
    off_rows = official_rows(snap)
    mv_provs = [str(r.get("provider") or "") for rows in mv["models"].values() for r in rows]
    site_providers = [p for p in dict.fromkeys(off_provs + mv_provs) if p]
    watch_hits = [e for e in watchlist if _watch_site_hit(e, site_providers)]
    watch_misses = [e for e in watchlist if not _watch_site_hit(e, site_providers)]
    watch_miss_names = "、".join(str(e.get("label") or e.get("match") or "") for e in watch_misses)
    # watchlist meta (每日刷新后同步到页眉数字与页脚日期）
    watch_meta: dict = {}
    try:
        wd = json.loads((DATA / "watchlist.json").read_text(encoding="utf-8"))
        if isinstance(wd, dict):
            watch_meta = wd
    except Exception:
        watch_meta = {}
    watch_date = str(watch_meta.get("fetched_at", "—"))
    watch_count = len(watchlist)
    replacements = {
        "SNAP_TIME": _e(snap_time),
        "CHANGE_COUNT": str(len(chgs)),
        "MODEL_COUNT": str(len(names)),
        "OFFICIAL_COUNT": str(len(off_rows)),
        "OFFICIAL_PROVIDER_COUNT": str(len(off_provs)),
        "WATCH_COUNT": str(watch_count),
        "WATCH_HIT_COUNT": str(len(watch_hits)),
        "WATCH_MISS_COUNT": str(len(watch_misses)),
        "WATCH_MISS_NAMES": _e(watch_miss_names),
        "WATCH_TABLE": watch_table(watchlist, _load_watch_briefs()),
        "WATCH_DATE": _e(watch_date),
        "OFFICIAL_TABLE": official_table(snap, watchlist),
        "SNAP_FILE": _e(snaps[-1].name if snaps else "—"),
        "CHANGE_TABLE": change_table(chgs, watchlist),
        "ASSUMPTION": _e(mv.get("assumption", "")),
        "AA_DATE": _e(models.get("captured_at", "")),
        "TABS": "".join(tabs),
        "SECTIONS": "".join(sections),
    }
    page = TEMPLATE.read_text(encoding="utf-8")
    for k, v in replacements.items():
        page = page.replace("{{" + k + "}}", v)

    leftovers = sorted(set(re.findall(r"\{\{[A-Z0-9_]+\}\}", page)))
    if leftovers:
        raise SystemExit(f"unfilled template placeholders: {leftovers}")

    out = ROOT / "docs" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print("wrote", out, len(page))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
