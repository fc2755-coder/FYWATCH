# FYWATCH · 公募与资金面监测中枢

一页集成的内部研究监测站，整合四大模块：

| 模块 | 页面 | 频率 | 数据截至 |
|---|---|---|---|
| 行业比较与个股筛选模型 | `hangye_20261204.html` | 周频 | 2026-12-04（底稿截面） |
| 公募基金仓位周报 | `posweek_20261204.html` | 周频 | 2026-12-04 |
| 两融维保比例看板 | `liangrong/index.html` | 交易日 09:45 自动 | 官方值 2026-12-07 + 盘中实时推算 |
| 资金面 · 国家队 | `guojiadui.html` | 交易日 10:00 自动 | 2026-12-07 |

## 结构

- `index.html` — 集成壳页面：总览卡片 + 页签内嵌各模块（iframe 懒加载，支持 `#hangye / #posweek / #liangrong / #guojiadui` 直达）
- `guojiadui.html` — 由《A股资金面跟踪看板》生成，仅保留国家队/汇金相关 6 个 section（生成脚本 `build_guojiadui.py`，源表更新后重跑即可）
- `liangrong/` — 两融维保看板（index.html + data.js + echarts.min.js，数据与页面分离）

## 更新方式

1. 两融：`liangrong/data.js` 由自动化任务每交易日 09:45 拉取 iFinD EDB 后覆盖提交
2. 国家队：资金面看板 HTML 更新后，重跑 `build_guojiadui.py` 替换 `guojiadui.html`
3. 周报 / 行业比较：新 HTML 落地后替换对应文件、更新 `index.html` 卡片日期

仅供内部研究使用，不构成投资建议。
