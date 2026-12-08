# FYWATCH · 公募与资金面监测中枢

一页集成的内部研究监测站，整合四大模块：

| 模块 | 页面 | 频率 | 数据截至 |
|---|---|---|---|
| 行业比较与个股筛选模型 | `hangye_latest.html` | 周频 | 2026-12-04（底稿截面） |
| 公募基金仓位周报 | `posweek_latest.html` | 周频 | 2026-12-04 |
| 两融维保比例看板 | `liangrong/index.html` | 交易日 09:45 自动 | 官方值 2026-12-07 + 盘中实时推算 |
| 资金面 · 国家队 | `guojiadui.html` | 交易日 10:00 自动 | 2026-12-07 |

## 结构

- `index.html` — 集成壳页面：总览卡片 + 页签内嵌各模块（iframe 懒加载，支持 `#hangye / #posweek / #liangrong / #guojiadui` 直达）；日期徽标由 sync 脚本自动刷新
- `guojiadui.html` — 由《A股资金面跟踪看板》生成，仅保留国家队/汇金相关 6 个 section（生成脚本 `build_guojiadui.py`）
- `posweek_latest.html` / `hangye_latest.html` — 固定文件名，每次同步自动替换为桌面最新版
- `liangrong/` — 两融维保看板（index.html + data.js + echarts.min.js），每次同步自动对齐 liangrongweibao 仓库最新版
- `sync_fywatch.py` — **一键同步脚本（唯一更新入口）**

## 更新方式（唯一入口）

**一个任务全量更新**：自动化任务「周报-FYWATCH同步」每交易日 10:30 运行 `sync_fywatch.py`（也可随时手动运行）：

```
C:/Users/Owner/.workbuddy/binaries/python/envs/default/Scripts/python.exe sync_fywatch.py
```

脚本自动完成：
1. 国家队：读桌面《A股资金面跟踪看板.html》（资金面自动化 10:00 产出）→ `build_guojiadui.py` 截取国家队部分
2. 仓位周报：桌面自动匹配最新《公募基金仓位周报_YYYYMMDD.html》→ `posweek_latest.html`
3. 行业比较：桌面\周报\ 匹配最新《行业比较与个股筛选模型_YYYYMMDD.html》→ `hangye_latest.html`
4. 两融维保：拉取 liangrongweibao 仓库最新 `data.js/index.html/echarts.min.js`（回退本地工作区）
5. 刷新 index.html 日期徽标 → 有变更才 commit + push（无变更静默退出，退出码 0）

退出码：0 正常（含无更新）｜2 国家队构建失败｜3 commit 失败｜4 push 失败。

仅供内部研究使用，不构成投资建议。
