#!/usr/bin/env python3
"""Build a static docs/index.html from data/model_value.json + data/models.json."""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"
SNAP_DIR = DATA / "snapshots"

SOURCE_BY_PROVIDER = {
    "opencode": "https://opencode.ai/docs/console/go/",
    "commandcode": "https://commandcode.ai/docs/plans/goat",
    "bailian": "https://help.aliyun.com/zh/model-studio/token-plan-personal-overview",
    "tencent": "https://cloud.tencent.com/document/product/1823/130060",
    "volcengine": "https://docs.volcengine.com/docs/ark/agent-plan-personal-plan-overview",
    "qianfan": "https://cloud.baidu.com/doc/qianfan/s/Dmrabu8b6",
}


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


def main() -> int:
    models = json.loads((DATA / "models.json").read_text(encoding="utf-8"))
    mv = json.loads((DATA / "model_value.json").read_text(encoding="utf-8"))
    names = list(mv["models"].keys())
    model_meta = {m["name"]: m for m in models["models"]}

    snaps = sorted(SNAP_DIR.glob("*.json")) if SNAP_DIR.exists() else []
    snap = json.loads(snaps[-1].read_text(encoding="utf-8")) if snaps else {}
    off_rows = official_rows(snap)
    off_tr = "".join(
        f"<tr><td>{_e(p)}</td><td>{_e(plan)}</td><td>{_e(regular)}</td><td>{_e(promo)}</td><td>{_e(quota)}</td>"
        f"<td>{_e(note)}</td><td><a href=\"{_e(url)}\">来源</a></td></tr>"
        for p, plan, regular, promo, quota, note, url in off_rows
    )

    chg_path = DATA / "changes.jsonl"
    chgs = []
    if chg_path.exists():
        for line in chg_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                try:
                    chgs.append(json.loads(line))
                except Exception:
                    pass
    chg_rows = "".join(
        f"<tr><td>{_e(x.get('date'))}</td><td>{_e(x.get('provider'))}</td><td>{_e(x.get('field'))}</td>"
        f"<td>{_e(x.get('old'))}</td><td>{_e(x.get('new'))}</td>"
        f"<td><a href=\"{_e(x.get('source',''))}\">来源</a></td></tr>"
        for x in chgs[-100:]
    )

    blocks = []
    for i, name in enumerate(names):
        rows = mv["models"][name]
        trs = []
        for idx, r in enumerate(rows[:30], 1):
            fee = html.escape(str(r.get("fee_text") or r.get("monthly_fee_cny") or ""))
            trs.append(
                "<tr>"
                f"<td>{idx}</td>"
                f"<td>{html.escape(str(r.get('provider','')))}</td>"
                f"<td>{html.escape(str(r.get('plan','')))}</td>"
                f"<td>{fee}</td>"
                f"<td>{r.get('monthly_tokens_yi')}</td>"
                f"<td>{r.get('effective_cny_per_yi')}</td>"
                f"<td>{html.escape(str(r.get('basis','')))}</td>"
                f"<td><a href=\"{html.escape(r.get('source',''))}\">来源</a></td>"
                "</tr>"
            )
        meta = model_meta.get(name, {})
        blocks.append(
            f'<section class="model" id="m{i}" data-name="{html.escape(name)}">'
            f"<h2>{html.escape(name)} <small>AA {meta.get('score','-')} · {html.escape(str(meta.get('vendor','')))}</small></h2>"
            f"<table><thead><tr><th>#</th><th>供应商</th><th>套餐</th><th>月费</th>"
            f"<th>该模型月可用（亿 token）</th><th>折算（元/亿）</th><th>口径</th><th>来源</th></tr></thead>"
            f"<tbody>{''.join(trs)}</tbody></table>"
            f"<p class=\"note\">共 {len(rows)} 个含该模型的套餐，此处显示前 30 个。</p></section>"
        )

    buttons = "".join(
        f'<button data-target="m{i}" class="{"active" if i == 0 else ""}">{html.escape(n)}</button>'
        for i, n in enumerate(names)
    )
    snap_name = snaps[-1].name if snaps else ""
    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI 套餐价格追踪</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"PingFang SC","Microsoft YaHei",sans-serif;margin:24px;color:#111;background:#fafafa}}
h1{{font-size:22px}} h2 small{{font-size:14px;color:#666;font-weight:400}} h3{{font-size:16px;margin-top:24px}}
.tabs{{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}}
.tabs button{{padding:6px 10px;border:1px solid #ccc;background:#fff;border-radius:6px;cursor:pointer}}
.tabs button.active{{background:#111;color:#fff;border-color:#111}}
.model{{display:none;background:#fff;padding:16px;border:1px solid #e5e5e5;border-radius:8px}}
.model.active{{display:block}}
.card{{background:#fff;padding:16px;border:1px solid #e5e5e5;border-radius:8px;margin-top:12px;overflow-x:auto}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{padding:6px 8px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}
th{{background:#f5f5f5}}
.note{{color:#666;font-size:12px}}
footer{{color:#666;font-size:12px;margin-top:20px}}
</style></head><body>
<h1>AI 套餐价格追踪</h1>
<p>官方套餐价格（每日快照）+ 按模型折算视图。按模型额度视图来自模真真公开套餐页（CC-BY-4.0，{html.escape(str(mv.get('captured_at','')))}）；模型清单取自 Artificial Analysis 榜单（{html.escape(str(models.get('captured_at','')))}）。不构成购买建议。</p>

<h3>官方套餐价格（最新快照 · {html.escape(str(snap.get('fetched_at','')))}）</h3>
<div class="card"><table><thead><tr><th>供应商</th><th>套餐</th><th>常规价</th><th>活动/折扣价</th><th>额度</th><th>关键规则</th><th>来源</th></tr></thead>
<tbody>{off_tr or '<tr><td colspan="7">暂无快照</td></tr>'}</tbody></table>
<p class="note">常规价 = 当前目录/续费价；活动/折扣价 = 首购、新客或限时价（未列则无已捕获活动）。夜间减免等按量折扣写在“关键规则”。原始数据：<a href="https://github.com/ZIRAN456/ai-plan-price-tracker/blob/main/data/snapshots/{html.escape(snap_name)}">data/snapshots/{html.escape(snap_name)}</a></p></div>

<h3>价格变动记录</h3>
<div class="card"><table><thead><tr><th>日期</th><th>供应商</th><th>字段</th><th>旧值</th><th>新值</th><th>来源</th></tr></thead>
<tbody>{chg_rows or '<tr><td colspan="6">2026-12-16 首日建档，暂无已捕获的变动记录；此后每日比对，价变自动写入 data/changes.jsonl。</td></tr>'}</tbody></table></div>

<h3>按模型折算（口径：{html.escape(str(mv.get('assumption','')))}）</h3>
<p class="note">折算元/亿 = 月费 ÷ 该模型月可用量。</p>
<div class="tabs">{buttons}</div>
{''.join(blocks)}
<footer>数据来源：https://mozhenzhen.com/plans （CC-BY-4.0） · https://artificialanalysis.ai/leaderboards/models · 页面生成于脚本 build_site.py</footer>
<script>
const buttons=[...document.querySelectorAll('.tabs button')];
const sections=[...document.querySelectorAll('.model')];
buttons.forEach(b=>b.addEventListener('click',()=>{{
  buttons.forEach(x=>x.classList.remove('active')); sections.forEach(x=>x.classList.remove('active'));
  b.classList.add('active'); document.getElementById(b.dataset.target).classList.add('active');
}}));
</script>
</body></html>"""
    out = ROOT / "docs" / "index.html"
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(page, encoding="utf-8")
    print("wrote", out, len(page))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
