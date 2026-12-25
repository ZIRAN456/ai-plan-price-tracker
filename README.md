# AI 订阅价格监控（价格史 / 变动提醒）

**在线页面：[https://ziran456.github.io/ai-plan-price-tracker/](https://ziran456.github.io/ai-plan-price-tracker/)**（官方套餐价格 · 价格变动记录 · 按模型折算 · 今日避坑名单四块，每天 12:00 自动更新）

[![在线页面预览](docs/assets/site-preview.png)](https://ziran456.github.io/ai-plan-price-tracker/)

定位：只做「AI 模型订阅套餐」的价格记录与变动提醒，**不做评测、不做推荐排名**。  
像慢慢买之于商品价格：看现在多少钱、和它自己的历史比是不是真的低、这次变的是什么。

## 监控范围（v1）

| 供应商 | 套餐 | 监测来源 |
|---|---|---|
| OpenCode | Go / Go Plus | 官方模型列表 API + Go 文档 |
| Command Code | GOAT | 官方 GOAT 文档 + 定价页 |
| 阿里云百炼 | Token Plan 个人版 | 官方帮助中心《Token Plan 个人版订阅与权益》 |
| 腾讯云 | TokenHub 通用 Token Plan | 官方文档《Token Plan 个人版套餐》 |
| 火山方舟 | Agent Plan 个人版 | 官方文档《Agent Plan 套餐概览》 |
| 百度千帆 | Token Plan 个人版（积分制） | 官方文档《Token Plan 个人版》 |

目标模型：**DeepSeek V4.1 Flash** 及 AA 榜单筛出的国内模型（当前 4 个，见 `data/models.json`）。

## 原则

- 只抓官网 / 官方文档，日志里保留来源 URL 与抓取时间。
- 抓不到就标 `unverified`，**不拿旧数冒充新数**。
- 价格分四层存：目录原价（划线价） / 常规价 / 新客价 / 限时活动价。  
  「是不是降价」只跟它自己的**常规价**历史比。
- 不收录 API 中转站，不挂推广链接。

## 在线页面

静态页由 `scripts/build_site.py` 生成到 `docs/index.html`，经 GitHub Pages 发布：**https://ziran456.github.io/ai-plan-price-tracker/**（仓库主页链接与本 README 顶部入口指向同一地址）。页面含四块：官方套餐价格、价格变动记录、按模型折算、今日避坑名单（名单全文直接嵌入页面，无需跳转）；社区避坑徽章按 `data/watchlist.json` 名单标注，只提示不改价格口径。

## 数据

- `data/plans.json`：套餐目录与展示字段（静态）。
- `data/snapshots/YYYY-MM-DD.json`：抓取快照（事实字段；当前每天 12:00 更新）。
- `scripts/track.py --check`：抓取 → 存快照 → 与上一期 diff。
- `scripts/track.py --report`：打印当前快照摘要。

## 运行

```bash
python scripts/track.py --check
python scripts/track.py --report
```

更新：每天 12:00（北京时间）由本机 Hermes cron 调 GitHub Actions `workflow_dispatch` 触发 `daily-refresh`，依次抓官方价、刷 AA 榜单、重建按模型折算与静态页并提交；GitHub Pages 自动发布。GitHub 端不再挂 schedule（实测会晚 6–7.5 小时）。
