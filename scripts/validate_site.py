#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Static integrity checks for FYWATCH; no third-party Python packages required."""
import json
from pathlib import Path
import re
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parents[1]
PAGES = ["index.html", "national.html", "national-logic.html", "margin.html", "margin-logic.html",
         "fund.html", "fund-logic.html", "unlock.html", "unlock-logic.html", "industry.html", "industry-logic.html",
         "insight.html", "fed.html", "manager.html"]
errors = []


def require(condition, message):
    if not condition:
        errors.append(message)


def json_after(text, marker):
    start = text.index(marker) + len(marker)
    return json.JSONDecoder().raw_decode(text[start:].lstrip())[0]


def section_number(text, section):
    match = re.search(
        r'<div class="section" data-sec="%d">.*?<span class="no"[^>]*>(.*?)</span>' % section,
        text,
        re.S,
    )
    return match.group(1).strip() if match else None


def section_title(text, section):
    match = re.search(
        r'<div class="section" data-sec="%d">.*?<div class="sec-title">.*?<h2>(.*?)</h2>' % section,
        text,
        re.S,
    )
    return re.sub(r"<.*?>", "", match.group(1)).strip() if match else None


INSTITUTION_PATTERN = re.compile(
    r"兴证|同花顺|iFinD|\bWind\b|\bWIND\b|万得|橘子|juzi|进门|Comein|腾讯行情|中证数据(?:网站|官网)?"
)


def markup_without_code(text):
    return re.sub(r"<script\b.*?</script>|<style\b.*?</style>", "", text, flags=re.S | re.I)


def source_attribution_hits(text):
    markup = markup_without_code(text)
    context = re.compile(r"数据源|来源|底稿|行情源|口径|持仓序列|数据库|终端|接口|核对|底层|发布|基准|重估")
    hits = []
    for match in INSTITUTION_PATTERN.finditer(markup):
        nearby = markup[max(0, match.start() - 100):match.end() + 100]
        if context.search(nearby):
            hits.append(match.group(0))
    return hits


for name in PAGES:
    path = ROOT / name
    require(path.exists() and path.stat().st_size > 1000, f"missing or empty page: {name}")
    if not path.exists():
        continue
    text = path.read_text(encoding="utf-8")
    require('/page/page_comm/inject.js' not in text, f"host injection remains in {name}")
    require('assets/site.js' in text, f"refresh script missing in {name}")
    require('assets/protect.js' in text, f"content protection script missing in {name}")
    require('name="robots"' in text and 'noindex' in text, f"noindex metadata missing in {name}")
    require("作者：申万菱信基金 陈丰源" in text and "chenfy@swsmu.com" in text,
            f"author and contact line missing in {name}")
    require(text.index("作者：申万菱信基金 陈丰源") < text.index("免责声明"),
            f"author line must sit above the disclaimer in {name}")
    declared = set(re.findall(r'id="([A-Za-z0-9_-]+)"', text))
    used = set(re.findall(r'getElementById\("([A-Za-z0-9_-]+)"\)', text))
    require(not (used - declared), f"script writes to missing elements in {name}: {sorted(used - declared)}")
    for ref in re.findall(r'(?:src|href)="([^"]+)"', text):
        if ref.startswith(("http://", "https://", "#", "mailto:", "javascript:")):
            continue
        clean = ref.split("?", 1)[0].split("#", 1)[0]
        if clean and not clean.startswith("/"):
            require((ROOT / clean).exists(), f"broken local reference in {name}: {clean}")

national = (ROOT / "national.html").read_text(encoding="utf-8")
margin = (ROOT / "margin.html").read_text(encoding="utf-8")
margin_logic = (ROOT / "margin-logic.html").read_text(encoding="utf-8")
logic = (ROOT / "national-logic.html").read_text(encoding="utf-8")
fund = (ROOT / "fund.html").read_text(encoding="utf-8")
fund_logic = (ROOT / "fund-logic.html").read_text(encoding="utf-8")
unlock = (ROOT / "unlock.html").read_text(encoding="utf-8")
unlock_logic = (ROOT / "unlock-logic.html").read_text(encoding="utf-8")
require(all('id="%s"></b>' % item not in page for item in ("m-dec-total", "m-dec-cnt", "m-hk-events")
            for page in (unlock, unlock_logic)),
        "unlock summary placeholders must be filled")
require(all("双创解禁行业分布（区间合计，亿元）" in page and "创业板＋科创板，不含港股" in page
            for page in (unlock, unlock_logic)),
        "unlock industry chart must state the dual-innovation scope")
industry = (ROOT / "industry.html").read_text(encoding="utf-8")
industry_logic = (ROOT / "industry-logic.html").read_text(encoding="utf-8")
home_page = (ROOT / "index.html").read_text(encoding="utf-8")
home_script = (ROOT / "assets/home.js").read_text(encoding="utf-8")
require('id="summaryData"' in home_page, "inline summary data missing")
import datetime
summary_data = json.loads((ROOT / "data/summary.json").read_text(encoding="utf-8"))
unlock_next = summary_data["unlock"]
require(unlock_next.get("next_date") and unlock_next["next_date"] >= datetime.date.today().isoformat(),
        "overview unlock next event must be in the future")
require((unlock_next.get("next_amount") or 0) > 0,
        "overview unlock next event must carry an amount")
require("下一笔解禁" in home_page and "下一笔解禁" in home_script,
        "overview unlock card must label the upcoming event")
require((unlock_next.get("next_name") or "") in unlock,
        "overview unlock next event must come from the source data")
nb_dates = json_after(national, "var NB_DATES = ")
# 净买入日期允许两种来源：上游 KPI 的最新口径（EDB 额度耗尽后由橘子口径顶上），
# 或 NB_* 历史序列末值；两者都必须不早于历史序列末值。
require(summary_data["margin"]["net_buy_date"][5:] >= nb_dates[-1],
        "overview margin net-buy date must not precede the national net-buy series")
require("hero-tags" not in home_page, "overview hero module tags must be removed")
require(all(item in home_page for item in
            ("公募基金", "行业比较", "解禁", "国家队", "两融净买入", "国家队持仓收益率", "两融维保比例推算")),
        "overview data panel must list the core indicators")
require(all(item in home_script for item in ("upd-fund", "upd-industry", "upd-unlock", "upd-national",
                                             "upd-natlive", "upd-marginlive")),
        "overview data panel must be filled from the summary")
require("重点检查" not in home_page and "15 秒" not in home_page,
        "overview data panel must not show refresh intervals")
require("data/national_live.js" in home_page and "national-live-note" in home_page,
        "overview national live-return module missing")
require("function liveNational" in home_script and "setInterval(function(){if(tradingNow())liveNational()},15000)" in home_script,
        "overview national live returns must refresh every 15 seconds")
require("nationalLiveReady" in home_script, "live national returns must not be overwritten by summary refresh")
national_live = json.loads((ROOT / "data/national_live.js").read_text(encoding="utf-8").split("=", 1)[1].rsplit(";", 1)[0])
# 快照日期与分系别净投入改为跟随上游，避免写死某一截面。
national_last_date = json_after(national, "var NC = ")["dates"][-1]
_nc_grp = json_after(national, "var NC = ")["grp"]
national_group_net = round(sum(
    float(re.search(r'<td style="text-align:left">%s</td><td>\d+</td><td>[\d,.]+</td><td>[\d,.]+</td><td>([\d,.]+)</td>' % re.escape(g["label"]),
                     national).group(1).replace(",", ""))
    for g in _nc_grp), 1)
require(len(national_live["funds"]) == 23 and len(national_live["groups"]) == 7,
        "national live-return snapshot must contain 23 funds and 7 groups")
require(national_live.get("asof") == national_last_date,
        "national live-return snapshot must match the national source date")
broad_snapshot = json.loads((ROOT / "data/national_broad.json").read_text(encoding="utf-8"))
require(broad_snapshot.get("asof") == national_last_date,
        "national broad snapshot must match the national source date")
require(abs(sum(group["net"] for group in national_live["groups"].values()) - national_group_net) < 0.5,
        "national live-return net investment mismatch")
require('refreshSummary();' in home_script, "immediate summary refresh missing")
require('id="national-star50"' in home_page and 'id="national-chinext"' in home_page, "independent growth colors missing")
modules_css = (ROOT / "assets/modules.css").read_text(encoding="utf-8")
for name in PAGES:
    hits = source_attribution_hits((ROOT / name).read_text(encoding="utf-8"))
    require(not hits, f"institution name remains in data-source text of {name}: {sorted(set(hits))}")
for name in ["sources/national_template.html", "sources/margin_template.html", "sources/fund_weekly.html",
             "sources/unlock_template.html", "sources/industry_template.html"]:
    source_text = (ROOT / name).read_text(encoding="utf-8")
    hits = source_attribution_hits(source_text)
    require(not hits, f"institution name remains in cached source text of {name}: {sorted(set(hits))}")
    # 成品页来源（如 fund_weekly）自带无 ../ 前缀的保护脚本，放宽为存在性检查。
    require('protect.js' in source_text and 'noindex' in source_text,
            f"cached source is not protected: {name}")
require((ROOT / "robots.txt").exists() and "Disallow: /" in (ROOT / "robots.txt").read_text(encoding="utf-8"),
        "robots.txt disallow rule missing")
protect_text = (ROOT / "assets/protect.js").read_text(encoding="utf-8")
require("fy-protect-watermark" not in protect_text and "refreshWatermark" not in protect_text,
        "visitor watermark must be removed")
# 按用户要求：取消复制、选中、右键、截图与失焦遮罩限制，仅保留打印与导出拦截。
require("fy-protect-mask" in protect_text,
        "print and export guard must remain")
for banned in ("user-select", "contextmenu", "selectstart", "printscreen", "addEventListener('blur'"):
    require(banned not in protect_text,
            "copy and blur restrictions must stay removed: %s" % banned)
margin_source_text = (ROOT / "data/margin.js").read_text(encoding="utf-8")
require(not INSTITUTION_PATTERN.search(margin_source_text), "institution name remains in margin data sources")
require("三大宽基ETF净流入" in national and "汇金系ETF净流入" in national,
        "national ETF summary must use the two-column structure")
require([section_number(national, section) for section in (4, 8)] == ["1", "2"],
        "national display sections must be numbered 1-2")
require('.fy-national-main .section[data-sec="4"],.fy-national-main .section[data-sec="8"]' in modules_css,
        "national display section ownership mismatch")
require('.fy-national-main .section[data-sec="7"]' not in modules_css,
        "national two-round section must be removed from display page")
require(section_title(national, 8) == "历史轮次｜买入结构与阶段总量",
        "national history section title mismatch")
require(national.count("fy-national-remove") >= 4 and '.fy-national-main .fy-national-remove' in modules_css,
        "national history extras must be hidden")
period_pattern = re.compile(r"^\d{4}-\d{2}-\d{2}~\d{4}-\d{2}-\d{2}$")
for array_name in ("STRUCT", "EPI"):
    periods = json_after(national, "var %s = " % array_name)
    require(all(period_pattern.fullmatch(item.get("label", "")) for item in periods),
            f"national {array_name} chart labels must be time ranges")
    require(not any(re.search(r"流动性危机|924|关税|托底|科技失血|静默增持|政策转向", item.get("label", ""))
                    for item in periods), f"national {array_name} chart still labels event names")
for prefix in ("EF", "HJ"):
    dates = json_after(national, "var %s_DATES = " % prefix)
    daily = json_after(national, "var %s_DAILY = " % prefix)
    cumulative = json_after(national, "var %s_CUM = " % prefix)
    require(dates and dates[0] == "07-01" and len(dates) == len(daily) == len(cumulative),
            f"national {prefix} cumulative chart must start on 07-01")
    require(abs(cumulative[-1] - sum(daily)) < 0.02 and abs(cumulative[0] - daily[0]) < 0.02,
            f"national {prefix} cumulative series must be recalculated from 07-01")
require("单日净流入与7月以来累计" in national and "7月以来累计净流入" in national,
        "national cumulative chart titles and note must use the July base")
require(len(re.findall(r"2026-07-01 ~ \d{2}-\d{2}", national)) == 2,
        "national cumulative panels must label the July base range")
require(len(re.findall(r"2026-06-01 ~ \d{2}-\d{2}", national)) == 2,
        "national concentration chart and its note must keep the June range")
require("6月以来累计" not in national and "6月以来累计" not in logic,
        "national pages must not mix the June cumulative base")
require("7月以来累计峰值" in national and "7月以来累计峰值" in logic,
        "national pages must label the July cumulative peak")
national_asof = re.search(r"数据截至\s*(\d{4}-\d{2}-\d{2})", national).group(1)
require("区间 2026-07-01~%s" % national_asof in logic,
        "national holding-cost range must end on the as-of date")
require("2026-10-12~%s" % national_asof in national,
        "national current round must end on the as-of date")
require("国家队操作仍呈逆周期对冲特征，与两融净卖出呈镜像关系。" in logic,
        "national mirror conclusion must keep the neutral wording")
require(all("长线资金心态" not in page and "对手盘撤多少补多少" not in page
            for page in (national, logic, margin, margin_logic)),
        "national pages must not characterize the national team investment horizon or intent")
require(all("长线方向性资金" not in page and "流动性对手盘" not in page and "护住流动性" not in page
            for page in (national, logic, margin, margin_logic)),
        "national pages must not attribute intent to the national team")
require("当日（%s）" % broad_snapshot["asof"] in national and
        "本周（%s~%s）" % (broad_snapshot["week_start"], broad_snapshot["asof"]) in national,
        "national ETF summary must label daily and weekly periods")
require("国家队主信号" not in national and national.count('class="fy-etf-block"') == 10,
        "national ETF summary must remove the signal label and show 3 broad plus 7 Huijin blocks")
require('id="chart6b" class="chart" style="height:460px;"' in national and "top: 72, bottom: 30" in national,
        "national structure chart needs more top space")
require('.fy-national-main .section[data-sec="10"]' not in modules_css,
        "national holding-cost section must not remain in display page")
require([section_number(logic, section) for section in (6, 10)] == ["1", "2"],
        "national logic sections must be numbered 1-2")
require(logic.index('data-sec="6"') < logic.index('data-sec="10"'),
        "national logic section order must be liquidity, holding cost")
require(section_title(logic, 6) == "买入逻辑一｜流动性镜像：汇金净买入与两融净卖出",
        "national liquidity logic title missing")
require(section_title(logic, 10) == "买入逻辑二｜持仓成本与赎回条件",
        "national holding-cost logic title missing")
require(logic.index('id="chart8d"') < logic.index("整体持仓成本与浮动盈亏") < logic.index('id="chart8c"'),
        "national holding-cost flow chart must be first in section 2")
require('<div class="note fy-logic-only"><b>结论</b>' not in logic,
        "national holding-cost conclusion note must be removed")
require('.fy-national-logic .section[data-sec="7"]' not in modules_css and '.fy-national-logic .section[data-sec="8"]' not in modules_css
        and '.fy-national-logic .section[data-sec="9"]' not in modules_css,
        "national descriptive and event sections must not remain in logic page")
require('.fy-national-logic .section[data-sec="10"]>*' not in modules_css,
        "national holding-cost content must be fully visible in logic page")
require(section_number(margin, 3) == "1", "margin supplementary section must be numbered 1")
for element in ["estVal", "offVal", "c_main", "t_recent", "chart2a", "chart2b", "chart2d"]:
    require(f'id="{element}"' in margin, f"margin element missing: {element}")
require('.fy-margin-main #tabs' in modules_css and '.fy-margin-main #p1' in modules_css,
        "margin logic tabs must be hidden from display page")
require('fy-margin-logic-only' in margin_logic and 'fy-margin-display-only' in margin_logic,
        "margin display/logic ownership markers missing")
require(margin_logic.count("fy-margin-remove") >= 4 and '.fy-margin-logic .fy-margin-remove' in modules_css,
        "margin robustness and leverage-environment blocks must be hidden")
require("推算 " in home_script and "ts.slice(0,4)+'-'+ts.slice(4,6)+'-'+ts.slice(6,8)" in home_script,
        "overview margin date must follow the latest model estimate")
require("1. 样本：双创与港股解禁事件" in unlock_logic and "解禁事件底稿" not in unlock_logic,
        "unlock methodology note must be concise")
require("假设 930 后不交易，仅按行业指数涨跌重估" in fund_logic and "用4,895个有效去重产品" not in fund_logic,
        "fund methodology note must be concise")
require("第一部分｜行业仓位周报" in fund and "第二部分｜Q3末重仓科技" in fund, "fund report sections missing")
require('data-fund-sec="4"' in fund_logic and 'data-fund-sec="6"' in fund_logic, "fund logic sections missing")
require(">一、口径与使用限制</h2>" in fund_logic and ">二、事件日检验：科技指数 vs 组合实际（9月起33个事件日）</h2>" in fund_logic,
        "fund logic section numbering must restart at 1")
require(">四、Q3 末科技重仓样本：930 基准 vs 当前</h2>" in fund,
        "fund display sections must be numbered continuously")
require("模型 R² 较低" in fund_logic and "事件日" in fund_logic, "fund methodology and event study missing")
fund_summary = json_after((ROOT / "sources/fund_weekly.html").read_text(encoding="utf-8"), "const D=")["summary"]
# fund 模块日期：快照 latest_date 必须与 fund 页面展示一致（构建取自同一来源）。
require(fund_summary.get("latest_date") and fund_summary["latest_date"] in fund,
        "fund module cached source and page date inconsistent")
active_class = "up" if fund_summary["ec_week_active"] > 0 else "down"
week_class = "up" if fund_summary["ec_week_total"] > 0 else "down"
require('<div class="value %s" id="kActive">' % active_class in fund and
        '<div class="value %s" id="kWeek">' % week_class in fund,
        "fund KPI colors must follow the red-up green-down convention")
for element in ["chart-month", "chart-dec", "chart-ind", "tbl-top"]:
    require(f'id="{element}"' in unlock, f"unlock element missing: {element}")
require("unlock-history" not in unlock and "unlock-event-chart" not in unlock,
        "unlock history study must not remain in display page")
require("70 起" in unlock_logic and "+22.5%" in unlock_logic and "-4.1%" in unlock_logic,
        "unlock history study missing from logic page")
for element in ["overview", "stocks", "crowding", "stockBody", "indBody", "drawer"]:
    require(f'id="{element}"' in industry, f"industry element missing: {element}")
require("function openStock" in industry and "function openIndustry" in industry, "industry click interactions missing")
require('<button data-page="dividends">' not in industry and '<button data-page="top50">' not in industry,
        "hidden industry tabs still present")
require('<button data-page="method">' not in industry, "industry method tab must be moved to logic page")
require('id="method" class="page active"' in industry_logic and "综合分＝盈利动能10%" in industry_logic,
        "industry scoring methodology missing from logic page")

margin_data = json_after((ROOT / "data/margin.js").read_text(encoding="utf-8"), "var DATA = ")
require([item.get("k") for item in margin_data.get("sources", [])] == ["官方值", "实时推算", "前瞻收益", "阈值"],
        "margin methodology sources must be concise")
series = margin_data["series"]
require(len(series["dates"]) == len(series["wb"]) == len(series["csi"]), "margin series length mismatch")
require(series["dates"][-1] == margin_data["kpi"]["official_date"], "margin official date mismatch")
require(series["dates"][-1] == "2026-12-08" or series["dates"][-1] > "2026-12-08", "unexpected stale margin fixture")
summary = json.loads((ROOT / "data/summary.json").read_text(encoding="utf-8"))
for key in ["national", "margin", "fund", "unlock", "industry", "insight"]:
    require(key in summary, f"summary section missing: {key}")
require(summary["national"]["date"] == json_after(national, "var NC = ")["dates"][-1], "national summary date mismatch")
require(summary["unlock"]["date"] == json_after(unlock, "const D =")["cutoff"], "unlock summary date mismatch")
require(f'"asof":"{summary["industry"]["date"]}"' in industry, "industry summary date mismatch")
industry_meta = json.loads((ROOT / "sources/industry_meta.json").read_text(encoding="utf-8"))
require((industry_meta.get("asof") or "").replace("-", "") == summary["industry"]["date"].replace("-", ""),
        "industry source metadata date mismatch")
require(summary["industry"]["date"].replace("-", "") in industry_meta.get("filename", ""),
        "industry source filename lost upstream date")

insight_page = (ROOT / "insight.html").read_text(encoding="utf-8")
insight_source = json.loads((ROOT / "sources/weekly_insight.json").read_text(encoding="utf-8"))
require(insight_page.count('class="insight-card"') == len(insight_source["items"]),
        "insight cards must match the source items")
require(all(item["title"] in insight_page for item in insight_source["items"]),
        "insight titles missing from the page")
require(summary["insight"]["date"] == insight_source["asof"] and summary["insight"]["date"] in insight_page,
        "insight summary date mismatch")
require('class="hero-insight-btn"' in home_page and 'href="insight.html"' in home_page,
        "overview must keep a jump button to the insight page")
require('id="insight-headline"' not in home_page and 'id="insight-count"' not in home_page,
        "overview must not carry an insight card")
require("市场表现" not in home_page and "market.html" not in home_page,
        "market module must stay removed")

fed_page = (ROOT / "fed.html").read_text(encoding="utf-8")
require(all(chart in fed_page for chart in
            ("c_cme", "c_cumpath", "c_spread", "c_curve", "c_bei", "c_dot", "c_sep",
             "c_pce", "c_un", "c_dyn", "c_sens", "c_diff", "c_claims", "c_claims2")),
        "fed port must keep all source charts")
require('class="verdict"' in fed_page and 'id="memtab"' in fed_page and "讲话要点" in fed_page,
        "fed port must keep the verdict block, voter matrix and speech digest")
require('id="live-fedspeak"' not in fed_page and "实时票委表态（金十数据自动抓取）" not in fed_page,
        "fed port must drop the raw fedspeak table")
require('id="daily-focus"' in fed_page and 'id="speak-archive"' in fed_page,
        "fed port must keep the voter focus and archive blocks")
require('class="fed-conclusion"' in fed_page and "核心结论" in fed_page and "最新变化" in fed_page,
        "fed port must keep the conclusion paragraph")
require('id="memtab2"' in fed_page and "现任 12 位投票委员" in fed_page,
        "fed voter matrix must split current voters from non-voters")
require('id="fed-hikes"' in home_page and 'href="fed.html"' in home_page,
        "overview fed card missing")
require('class="fed-module"' not in home_page and 'id="fed-change"' in home_page
        and 'id="fed-dot-note"' in home_page and home_page.count('class="module-card"') == 6,
        "overview must keep the fed card in the grid with change line and box notes")
require(all('id="%s-conclusion"' % key in home_page
            for key in ("national", "margin", "fund", "unlock", "industry")),
        "overview cards must keep conclusion lines")

manager_page = (ROOT / "manager.html").read_text(encoding="utf-8")
manager_source = json.loads((ROOT / "sources/manager_views.json").read_text(encoding="utf-8"))
require(manager_page.count('class="mgr-row"') == len(manager_source["managers"]),
        "manager rows must match the source managers")
row_dates = re.findall(r'<td class="mgr-date">([^<]*)</td>', manager_page)
dated = [d for d in row_dates if d != "—"]
require(dated == sorted(dated, reverse=True),
        "manager rows must be ordered by survey date, newest first")
require(all(item["name"] in manager_page for item in manager_source["managers"]),
        "manager names missing from the page")
require(all(item["views"] for item in manager_source["managers"]),
        "every manager must carry at least one view")
require(all(len(item["body"]) > 5 for item in manager_source["managers"]),
        "every manager must carry the full transcript")
require('id="mgr-drawer"' in manager_page and 'data-mgr-filter="all"' in manager_page,
        "manager page must keep the drawer and filters")
require('data-mgr-key="org"' in manager_page and 'data-mgr-key="strategy"' in manager_page,
        "manager page must keep the org and strategy filters")
require(all(('data-org="%s"' % org) in manager_page for org in ("公募", "私募")),
        "manager page must cover both public and private funds")
summary_source = json.loads((ROOT / "sources/manager_summary.json").read_text(encoding="utf-8"))
require('class="mgr-summary"' in manager_page and "重点关注" in manager_page and "热点话题" in manager_page,
        "manager page must keep the overview blocks")
require(manager_page.count('class="mgr-topic"') == len(summary_source["topics"]),
        "manager topics must match the summary source")
require(summary_source["scope"] in manager_page,
        "manager page must state the long-term buy-side scope")
names = {item["name"] for item in manager_source["managers"]}
jump_targets = set(re.findall(r'data-mgr-name="([^"]+)"', manager_page))
require(jump_targets and jump_targets <= names,
        "manager summary jump labels must point to existing managers")
require('href="manager.html"' in home_page, "overview nav must link to the manager page")

node = shutil.which("node")
if node:
    with tempfile.TemporaryDirectory() as tmp:
        scripts = []
        for name in PAGES:
            text = (ROOT / name).read_text(encoding="utf-8")
            for i, code in enumerate(re.findall(r'<script(?![^>]*\bsrc=)(?![^>]*type="application/json")[^>]*>(.*?)</script>', text, re.S | re.I)):
                if code.strip():
                    scripts.append((f"{name}.{i}.js", code))
        scripts.extend((str(p.relative_to(ROOT)), p.read_text(encoding="utf-8")) for p in
                       [ROOT / "assets/home.js", ROOT / "assets/site.js", ROOT / "assets/protect.js",
                        ROOT / "data/summary.js", ROOT / "data/margin.js", ROOT / "data/national_live.js"])
        for i, (name, code) in enumerate(scripts):
            target = Path(tmp) / f"check_{i}.js"
            target.write_text(code, encoding="utf-8")
            result = subprocess.run([node, "--check", str(target)], capture_output=True, text=True)
            require(result.returncode == 0, f"JavaScript syntax error in {name}: {(result.stderr or result.stdout)[:500]}")
else:
    print("[warn] node not found; JavaScript syntax check skipped")

if errors:
    print("VALIDATION FAILED")
    for error in errors:
        print("-", error)
    raise SystemExit(1)
print(f"VALIDATION OK: {len(PAGES)} pages, {len(series['dates'])} margin days, official {series['dates'][-1]}")
