# -*- coding: utf-8 -*-
"""风险偏好数据更新：ERP = 100/PE(TTM) − 10Y国债
- risk_seed.json：引导序列（2026-10-08 起，一次性引导）
- risk_daily.json：每日增量（自动化任务写入 {date, pe_hs300, pe_csi_all, y10} 后运行本脚本）
- 10Y 兜底：中国债券信息网收益率曲线（单日查询，缺失日期自动回补，单次最多回补 10 天）
- 蛋卷快照：主要指数 PE / PE 十年分位（每日刷新，长期参照）
- CUTOFF：剔除当日（未收盘）数据
输出：risk_data.js（var RISK = {...}）。仅标准库。
"""
import io, json, os, urllib.parse, urllib.request
from datetime import date, datetime, timedelta

ROOT = os.path.dirname(os.path.abspath(__file__))
TODAY = date.today().strftime("%Y-%m-%d")
CUTOFF = TODAY  # 丢弃 >= 当日的值（未收盘）

def load(name):
    p = os.path.join(ROOT, name)
    if os.path.exists(p):
        return json.load(io.open(p, encoding="utf-8"))
    return {}

seed = load("risk_seed.json")
incr = load("risk_daily.json")
pe300 = dict(seed.get("pe_hs300", {})); pecsi = dict(seed.get("pe_csi_all", {})); y10 = dict(seed.get("y10", {}))
for blk in incr if isinstance(incr, list) else [incr]:
    if not blk:
        continue
    d = blk.get("date")
    if d and d < CUTOFF:
        if blk.get("pe_hs300"): pe300[d] = blk["pe_hs300"]
        if blk.get("pe_csi_all"): pecsi[d] = blk["pe_csi_all"]
        if blk.get("y10"): y10[d] = blk["y10"]

UA = {"User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64)"}

# ---------- 10Y 兜底：中国债券信息网（交易日日频） ----------
def fetch_y10(day):
    data = urllib.parse.urlencode({
        "xyzSelect": "txy", "workTimes": day, "dxbj": "0", "qxll": "1,0,",
        "yqqxN": "N", "yqqxK": "K",
        "ycDefIds": "2c9081e50a2f9606010a3068cae70001", "wrjxCBFlag": "0",
        "locale": "zh_CN"}).encode()
    req = urllib.request.Request(
        "https://yield.chinabond.com.cn/cbweb-mn/yc/searchYc?locale=zh_CN", data=data,
        headers={"User-Agent": UA["User-Agent"], "X-Requested-With": "XMLHttpRequest"})
    j = json.loads(urllib.request.urlopen(req, timeout=20).read().decode())
    for row in j if isinstance(j, list) else []:
        if row.get("worktime") == day:
            for t, v in row.get("seriesData", []):
                if abs(t - 10) < 0.01:
                    return round(v, 4)
    return None

# 找最近的已得 10Y 日期，向前回补缺失（最多 10 天）
miss = []
if y10:
    last = max(y10)
    d0 = datetime.strptime(last, "%Y-%m-%d").date()
    cur = d0 + timedelta(days=1)
    while cur.strftime("%Y-%m-%d") < CUTOFF and len(miss) < 10:
        miss.append(cur.strftime("%Y-%m-%d"))
        cur += timedelta(days=1)
got = 0
for d in miss:
    try:
        v = fetch_y10(d)
    except Exception:
        break
    if v:
        y10[d] = v; got += 1
print("[y10] 回补 %d/%d 天" % (got, len(miss)))

# ---------- 蛋卷估值快照 ----------
danjuan = []
try:
    j = json.loads(urllib.request.urlopen(urllib.request.Request(
        "https://danjuanfunds.com/djapi/index_eva/dj", headers=UA), timeout=20).read().decode())
    for it in j.get("data", {}).get("items", []):
        danjuan.append({"code": it.get("index_code"), "name": it.get("name"),
                        "pe": it.get("pe"), "pe_pct": it.get("pe_percentile"),
                        "pb": it.get("pb"), "pb_pct": it.get("pb_percentile"),
                        "dy": it.get("yeild"), "eva": it.get("eva_type")})
    print("[danjuan] 指数 %d 只" % len(danjuan))
except Exception as e:
    print("[danjuan] 失败（保留上次快照）:", e)
    old = load("risk_data_src.json")
    danjuan = old.get("danjuan", [])

# ---------- 计算 ERP（仅在同时有 PE 与 10Y 的交易日） ----------
dates = sorted(set(pe300) & set(pecsi) & set(y10))
ser = [{"d": d, "pe300": pe300[d], "pecsi": pecsi[d], "y10": y10[d],
        "erp300": round(100.0 / pe300[d] - y10[d], 3),
        "erpcsi": round(100.0 / pecsi[d] - y10[d], 3)} for d in dates]

def pct_rank(vals, x):
    return round(100.0 * sum(1 for v in vals if v <= x) / len(vals), 1) if vals else None

erp300_last = ser[-1]["erp300"] if ser else None
stats = {}
if ser:
    e3 = [s["erp300"] for s in ser]
    stats = {"erp300_last": erp300_last, "erp300_min": min(e3), "erp300_max": max(e3),
             "erp300_mean": round(sum(e3) / len(e3), 3), "erp300_pct": pct_rank(e3, erp300_last)}
    hs = [d for d in danjuan if d["code"] == "SH000300"]
    stats["pe300_pct_10y"] = round(hs[0]["pe_pct"] * 100, 1) if hs and hs[0]["pe_pct"] is not None else None

out = {"asof": ser[-1]["d"] if ser else None, "n": len(ser), "series": ser,
       "stats": stats, "danjuan": danjuan, "updated_at": datetime.now().strftime("%Y-%m-%d %H:%M")}
io.open(os.path.join(ROOT, "risk_data_src.json"), "w", encoding="utf-8").write(
    json.dumps(out, ensure_ascii=False, indent=1))
io.open(os.path.join(ROOT, "risk_data.js"), "w", encoding="utf-8").write(
    "var RISK = " + json.dumps(out, ensure_ascii=False) + ";")
print("[risk] asof=%s n=%d erp300=%s 分位(窗口)=%s PE300十年分位=%s" %
      (out["asof"], out["n"], erp300_last, stats.get("erp300_pct"), stats.get("pe300_pct_10y")))
