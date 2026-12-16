#!/usr/bin/env python3
"""Build a static docs/index.html from data/model_value.json + data/models.json."""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / "data"


def main() -> int:
    models = json.loads((DATA / "models.json").read_text(encoding="utf-8"))
    mv = json.loads((DATA / "model_value.json").read_text(encoding="utf-8"))
    names = list(mv["models"].keys())
    model_meta = {m["name"]: m for m in models["models"]}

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
    page = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>AI 套餐价格追踪 · 按模型</title>
<style>
body{{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"PingFang SC","Microsoft YaHei",sans-serif;margin:24px;color:#111;background:#fafafa}}
h1{{font-size:22px}} h2 small{{font-size:14px;color:#666;font-weight:400}}
.tabs{{display:flex;flex-wrap:wrap;gap:8px;margin:16px 0}}
.tabs button{{padding:6px 10px;border:1px solid #ccc;background:#fff;border-radius:6px;cursor:pointer}}
.tabs button.active{{background:#111;color:#fff;border-color:#111}}
.model{{display:none;background:#fff;padding:16px;border:1px solid #e5e5e5;border-radius:8px}}
.model.active{{display:block}}
table{{border-collapse:collapse;width:100%;font-size:13px}}
th,td{{padding:6px 8px;border-bottom:1px solid #eee;text-align:left;vertical-align:top}}
th{{background:#f5f5f5}}
.note{{color:#666;font-size:12px}}
footer{{color:#666;font-size:12px;margin-top:20px}}
</style></head><body>
<h1>AI 套餐价格追踪 · 按模型</h1>
<p>价格与额度数据来自模真真公开套餐页（CC-BY-4.0，{html.escape(str(mv.get('captured_at','')))}）；模型清单取自 Artificial Analysis 榜单（{html.escape(str(models.get('captured_at','')))}）。口径：{html.escape(str(mv.get('assumption','')))}。折算元/亿 = 月费 ÷ 该模型月可用量；不构成购买建议。</p>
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
