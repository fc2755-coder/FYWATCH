#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Build FYWATCH static pages from the three upstream report formats.

Local initial build:
  python scripts/build_site.py --national-source <index.html> --margin-repo <dir> --fund-source <weekly.html>
Scheduled build:
  python scripts/build_site.py --fetch
Only Python standard library is required.
"""
import argparse
import html
import io
import json
import os
from pathlib import Path
import re
import shutil
from datetime import datetime, timedelta, timezone
from urllib.request import Request, urlopen
from urllib.parse import quote, urlsplit, urlunsplit

ROOT = Path(__file__).resolve().parents[1]
NATIONAL_URL = "https://raw.githubusercontent.com/fc2755-coder/SWSMULiquidityWatch/main/index.html"
MARGIN_URL = "https://raw.githubusercontent.com/fc2755-coder/liangrongweibao/main/index.html"
ECHARTS_URL = "https://raw.githubusercontent.com/fc2755-coder/liangrongweibao/main/echarts.min.js"
UNLOCK_URL = "https://unlock-pressure-dashboard-12633.app.workbuddy.host/?sharecode=N5BASRTFUO"
INDUSTRY_API = "https://api.github.com/repos/fc2755-coder/SWSMUindustryComparison/contents/docs"
BJT = timezone(timedelta(hours=8))
AUTHOR_BLOCK = '<div class="fy-author">作者：申万菱信基金 陈丰源　|　联系方式：chenfy@swsmu.com</div>'
DISCLAIMER = AUTHOR_BLOCK + '<footer class="fy-disclaimer"><strong>免责声明</strong>：以上内容基于公开数据和量化分析，仅供参考，不构成投资建议。市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力、资金状况和投资目标独立判断，必要时咨询持牌专业机构。过往表现不预示未来收益。</footer>'

SOURCE_REPLACEMENTS = [
    ("兴证数据库《A股持仓明细》", "第三方持仓数据库《A股持仓明细》"),
    ("兴证数据库", "第三方持仓数据库"),
    ("同花顺 iFinD EDB", "第三方金融数据终端"),
    ("同花顺iFinD", "第三方金融数据终端"),
    ("同花顺 iFinD", "第三方金融数据终端"),
    ("iFinD EDB", "第三方宏观数据库"),
    ("iFinD", "第三方金融数据终端"),
    ("Wind底层数据", "第三方底层数据"),
    ("Wind底层", "第三方底层"),
    ("Wind 导出版", "第三方导出版"),
    ("Wind 限售股解禁底稿", "第三方限售股解禁底稿"),
    ("Wind 行业口径", "第三方行业口径"),
    ("Wind《", "第三方《"),
    ("WIND", "第三方数据"),
    ("Wind", "第三方数据"),
    ("万得全A", "市场全A指数"),
    ("万得", "第三方数据"),
    ("橘子(juzi)", "第三方行情与资金流数据"),
    ("橘子 juzi", "第三方行情与资金流数据"),
    ("橘子（Wind底层）", "第三方行情与资金流数据"),
    ("橘子两融面板", "第三方两融面板"),
    ("橘子全A收益面板", "第三方全A收益面板"),
    ("橘子个股行情", "第三方个股行情"),
    ("橘子 ETF日频资金流", "第三方ETF日频资金流"),
    ("橘子 ETF 资金流", "第三方ETF资金流"),
    ("橘子面板", "第三方面板"),
    ("橘子", "第三方资金流数据"),
    ("juzi fund_get_etf_flow_daily", "第三方ETF资金流接口"),
    ("juzi", "第三方数据接口"),
    ("进门(Comein)", "第三方行业资金流数据"),
    ("进门 Comein", "第三方行业资金流数据"),
    ("进门T+1", "第三方数据T+1"),
    ("进门 pricePerformance", "第三方行情接口"),
    ("进门", "第三方行业资金流数据"),
    ("Comein", "第三方行业资金流数据"),
    ("腾讯行情接口", "公开行情接口"),
    ("腾讯行情 qt.gtimg.cn", "公开行情接口"),
    ("腾讯行情", "公开行情接口"),
    ("中证数据网站", "公开数据网站"),
    ("中证数据官网", "公开数据官网"),
    ("中证数据", "公开担保物数据"),
    ("同花顺", "第三方金融数据终端"),
]


def replace_json_value(text, marker, value):
    start = text.index(marker) + len(marker)
    offset = len(text[start:]) - len(text[start:].lstrip())
    _, end = json.JSONDecoder().raw_decode(text[start + offset:])
    replacement = json.dumps(value, ensure_ascii=False, separators=(",", ":"))
    return text[:start + offset] + replacement + text[start + offset + end:]


def sanitize_source_text(text):
    for old, new in SOURCE_REPLACEMENTS:
        text = text.replace(old, new)
    return text


def sanitize_sources(text, sanitize_scripts=True):
    parts = re.split(r"(<script\b.*?</script>|<style\b.*?</style>)", text, flags=re.S | re.I)
    for index, part in enumerate(parts):
        lower = part[:120].lower()
        if lower.startswith("<style"):
            continue
        if lower.startswith("<script"):
            if sanitize_scripts and 'id="modeldata"' not in lower:
                parts[index] = sanitize_source_text(part)
            continue
        parts[index] = sanitize_source_text(part)
    return "".join(parts)


def protect_cached_source(text):
    if 'assets/protect.js' in text:
        return text
    return text.replace(
        '</head>',
        '<meta name="robots" content="noindex,nofollow,noarchive,nosnippet">'
        '<script src="../assets/protect.js"></script></head>', 1)


def read(path):
    return Path(path).read_text(encoding="utf-8")


def write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def fetch(url):
    parts = urlsplit(url)
    url = urlunsplit((parts.scheme, parts.netloc, quote(parts.path, safe="/%"), parts.query, parts.fragment))
    last_error = None
    for _ in range(3):
        try:
            req = Request(url + ("&" if "?" in url else "?") + "t=" + str(int(datetime.now().timestamp())),
                          headers={"User-Agent": "FYWATCH-Build/2.0"})
            with urlopen(req, timeout=45) as response:
                return response.read()
        except Exception as exc:
            last_error = exc
    raise last_error


def json_after(text, marker):
    start = text.index(marker) + len(marker)
    return json.JSONDecoder().raw_decode(text[start:].lstrip())[0]


def header(active, title, description, chips, actions=""):
    items = [("home", "index.html", "总览"), ("insight", "insight.html", "本周解读"),
             ("national", "national.html", "国家队"), ("margin", "margin.html", "两融"),
             ("fund", "fund.html", "公募基金"), ("industry", "industry.html", "行业比较"),
             ("unlock", "unlock.html", "解禁"), ("fed", "fed.html", "美联储"),
             ("manager", "manager.html", "基金经理观点")]
    nav = "".join('<a%s href="%s">%s</a>' % (' class="active"' if key == active else "", url, label)
                  for key, url, label in items)
    chip_html = "".join('<span class="fy-chip%s">%s</span>' % (" live" if i == 0 else "", html.escape(x))
                        for i, x in enumerate(chips))
    return f'''<header class="fy-header"><div class="fy-header-inner">
<a class="fy-brand" href="index.html"><span class="fy-logo">FY</span><span class="fy-brand-text">FYWATCH<small>市场仪表盘</small></span></a>
<nav class="fy-nav" aria-label="主导航">{nav}</nav>
<div class="fy-header-status"><i class="fy-status-dot"></i><span>盘中自动跟踪</span><span class="fy-clock" data-fy-clock>--:--:--</span></div>
</div></header>
<section class="fy-module-intro"><div class="fy-module-heading"><div class="fy-eyebrow">FYWATCH / MARKET DASHBOARD</div><h1>{title}</h1><p>{description}</p><div class="fy-chip-row">{chip_html}</div></div><div class="fy-module-actions">{actions}</div></section>'''


def assets_and_refresh(title):
    return ('<meta name="robots" content="noindex,nofollow,noarchive,nosnippet">'
            '<link rel="icon" href="assets/favicon.svg" type="image/svg+xml">'
            '<link rel="preload" href="assets/site.css" as="style">'
            '<link rel="stylesheet" href="assets/site.css"><link rel="stylesheet" href="assets/modules.css">'
            '<script defer src="assets/protect.js"></script>'
            '<title>' + html.escape(title) + '</title>')


def ensure_script_ids(body):
    """上游脚本会向被我们替换掉的区块里的元素写值；缺失时补隐藏占位，避免脚本中断。"""
    ids = set(re.findall(r'id="([A-Za-z0-9_-]+)"', body))
    used = set(re.findall(r'getElementById\("([A-Za-z0-9_-]+)"\)', body))
    missing = sorted(used - ids)
    if not missing:
        return body
    stubs = "".join('<span id="%s" hidden></span>' % item for item in missing)
    return re.sub(r"(<body[^>]*>)", lambda m: m.group(1) + stubs, body, count=1)


def finish_page(body, title):
    body = body.replace('<script src="../assets/protect.js"></script>', '', 1)
    body = re.sub(r"<title>.*?</title>", "", body, count=1, flags=re.S)
    # 缓存源已带 robots 元信息，重建时先去重，避免重复标签累积。
    body = re.sub(r'<meta name="robots"[^>]*>\s*', "", body)
    body = body.replace("</head>", assets_and_refresh(title) + "\n</head>", 1)
    body = body.replace("</body>", DISCLAIMER + '<script defer src="assets/site.js"></script>\n</body>', 1)
    # 数据脚本加版本号，避免浏览器沿用旧缓存导致页面显示上一交易日快照。
    stamp = datetime.now(BJT).strftime("%Y%m%d%H%M%S")
    for name in ("margin", "national_live"):
        body = re.sub(r'<script src="data/%s\.js(?:\?v=[^"]*)?"></script>' % name,
                      '<script src="data/%s.js?v=%s"></script>' % (name, stamp), body)
    body = sanitize_sources(ensure_script_ids(stamp_assets(body, stamp)))
    # 最后一步：protect.js 与 site.js 延迟执行，不阻塞首屏渲染。
    # （echarts 必须保持同步——页面内联图表脚本在解析时立即读取它。）
    for name in ("protect.js", "site.js"):
        body = re.sub(r'<script src="(assets/%s)"' % re.escape(name),
                      r'<script defer src="\1"', body)
    return body


# 不随构建变化的静态库：使用固定版本号，让浏览器长期缓存、跨页面复用。
STABLE_ASSETS = {"assets/echarts.min.js": "5.5"}


def stamp_assets(text, stamp):
    """给 assets 下的样式与脚本加版本号，避免浏览器沿用旧缓存。"""
    def repl(match):
        path = match.group(1)
        version = STABLE_ASSETS.get(path, stamp)
        return "%s?v=%s" % (path, version)
    return re.sub(r'(assets/[A-Za-z0-9_.-]+\.(?:css|js))(?:\?v=[^"\']*)?', repl, text)


def tag_sections(text):
    count = 0
    def repl(match):
        nonlocal count
        count += 1
        return '<div class="section" data-sec="%d">' % count
    return re.sub(r'<div class="section">', repl, text)


def set_section_number(text, old, new):
    pattern = re.compile(
        r'(<div class="section" data-sec="%d">.*?<span class="no")([^>]*)>(%d)</span>' % (old, old),
        re.S,
    )
    return pattern.sub(lambda match: match.group(1) + ">" + str(new) + "</span>", text, count=1)


def set_section_title(text, old, title):
    pattern = re.compile(
        r'(<div class="section" data-sec="%d">.*?<div class="sec-title">.*?<h2>).*?(</h2>)' % old,
        re.S,
    )
    return pattern.sub(lambda match: match.group(1) + html.escape(title) + match.group(2), text, count=1)


def section_span(text, section):
    start = text.index('<div class="section" data-sec="%d">' % section)
    depth = 0
    for match in re.finditer(r"<div\b|</div>", text[start:]):
        depth += 1 if match.group(0).startswith("<div") else -1
        if depth == 0:
            return start, start + match.end()
    raise ValueError("unclosed section: %d" % section)


def div_span(text, marker):
    start = text.index(marker)
    depth = 0
    for match in re.finditer(r"<div\b|</div>", text[start:]):
        depth += 1 if match.group(0).startswith("<div") else -1
        if depth == 0:
            return start, start + match.end()
    raise ValueError("unclosed div: %s" % marker)


def move_div_after(text, moving_marker, target_marker):
    start, end = div_span(text, moving_marker)
    block = text[start:end]
    remaining = text[:start].rstrip() + "\n\n" + text[end:].lstrip()
    _, target_end = div_span(remaining, target_marker)
    return remaining[:target_end].rstrip() + "\n\n" + block + remaining[target_end:]


def move_section_before(text, moving, target):
    start, end = section_span(text, moving)
    block = text[start:end]
    remaining = text[:start].rstrip() + "\n\n  " + text[end:].lstrip()
    target_start, _ = section_span(remaining, target)
    return remaining[:target_start].rstrip() + "\n\n  " + block + "\n\n  " + remaining[target_start:].lstrip()


def tag_fund_sections(text):
    count = 0
    def repl(match):
        nonlocal count
        count += 1
        return '<section class="section" data-fund-sec="%d">' % count
    return re.sub(r'<section class="section">', repl, text)


def tag_national_logic(text):
    text = text.replace('<div class="panel-title" style="margin-top:16px;">行为分组：',
                        '<div class="panel-title fy-logic-only" style="margin-top:16px;">行为分组：', 1)
    text = text.replace('<div class="panel-title" style="margin-top:16px;">交叉验证：',
                        '<div class="panel-title fy-logic-only" style="margin-top:16px;">交叉验证：', 1)
    text = re.sub(r'(<div class="panel-title fy-logic-only"[^>]*>(?:行为分组|交叉验证)：.*?</div>\s*)<table>',
                  r'\1<table class="fy-logic-only">', text, flags=re.S)
    text = text.replace('<div class="note"><b>结论</b>', '<div class="note fy-logic-only"><b>结论</b>', 1)
    return text


# 总览解禁卡片指定展示的个股（按名称匹配，日期与金额取自上游数据；置空则回退到"未来最近 ≥100 亿"规则）。
UNLOCK_NEXT_PIN = "沐曦股份"


NATIONAL_PERIODS = {
    "crisis2024": "2024-01-01~2024-03-31",
    "silent2024": "2024-07-01~2024-08-31",
    "924": "2024-09-18~2024-10-11",
    "out24q4": "2024-10-01~2024-12-31",
    "out25q1": "2025-01-01~2025-03-31",
    "tariff2025": "2025-04-07~2025-04-18",
    "out25q3": "2025-07-01~2025-09-30",
    "out26q1": "2026-01-01~2026-03-31",
    "out26q2": "2026-04-01~2026-06-30",
    "jul2026": "2026-07-13~2026-08-03",
    "kc2026": "2026-07-13~2026-08-03",
    "cur": "2026-10-12~2026-12-09",
}


def replace_js_period_array(text, name, date=None):
    marker = "var %s = " % name
    start = text.index(marker) + len(marker)
    data, end = json.JSONDecoder().raw_decode(text[start:].lstrip())
    offset = len(text[start:]) - len(text[start:].lstrip())
    for item in data:
        period = NATIONAL_PERIODS.get(item.get("key"))
        if item.get("key") == "cur" and date:
            period = "2026-10-12~" + date
        if period:
            item["label"] = period
            item["range"] = period
    replacement = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    return text[:start + offset] + replacement + text[start + offset + end:]


def simplify_national_history(text, date=None):
    text = replace_js_period_array(text, "STRUCT", date)
    text = replace_js_period_array(text, "EPI", date)
    text = text.replace("data: STRUCT.map(function (r) { return r.label; })",
                        "data: STRUCT.map(function (r) { return r.range.replace('~', '\\n~'); })", 1)
    text = text.replace("var h = '<b>' + r.label + '</b>（' + r.range + '）<br>';",
                        "var h = '<b>' + r.range + '</b><br>';", 1)
    text = text.replace("data: EPI.map(function (e) { return e.label + '  ' + e.range.slice(0, 7); })",
                        "data: EPI.map(function (e) { return e.range.replace('~', '\\n~'); })", 1)
    text = text.replace("var h = '<b>' + e.label + '</b>（' + e.range + '，' + e.weeks + '周）<br>阶段总量：'",
                        "var h = '<b>' + e.range + '</b>（' + e.weeks + '周）<br>阶段总量：'", 1)
    text = text.replace('<div id="chart6b" class="chart" style="height:390px;"></div>',
                        '<div id="chart6b" class="chart" style="height:460px;"></div>', 1)
    text = text.replace('grid: { left: 56, right: 24, top: 34, bottom: 30 }',
                        'grid: { left: 56, right: 24, top: 72, bottom: 30 }', 1)
    text = re.sub(r'<div class="row2">(\s*<div>\s*<div class="panel-title">24年以来救市事件)',
                  r'<div class="row2 fy-national-remove">\1', text, count=1)
    text = text.replace('<div class="scrollbox" style="margin-top:14px; max-height:300px;">',
                        '<div class="scrollbox fy-national-remove" style="margin-top:14px; max-height:300px;">', 1)
    text = text.replace('<div class="scrollbox" style="margin-top:14px; max-height:220px;">',
                        '<div class="scrollbox fy-national-remove" style="margin-top:14px; max-height:220px;">', 1)
    text = text.replace('<div class="note">本周合计 ', '<div class="note fy-national-remove">本周合计 ', 1)
    text = text.replace('买入结构对比（亿元，整轮合计按系别堆叠，与§9事件口径一致）',
                        '买入结构对比（亿元，整轮合计按系别堆叠）', 1)
    text = text.replace('<span class="src">24.2 300为主 · 924 全面铺开 · 25.4 300压舱石 · 26.7 均衡托底 · 26.10 哑铃</span>',
                        '<span class="src">横轴为统计区间</span>', 1)
    text = text.replace('<span class="src">橙=本轮进行中 · 绿=净流出季（仅26Q1/26Q2巨量撤出） · tooltip 含分段构成</span>',
                        '<span class="src">橙=最新区间 · 绿=净流出区间 · tooltip 含分段构成</span>', 1)
    return text


def signed_value(value, digits=1):
    return ("+" if value > 0 else "") + format(value, ".%df" % digits)


def value_class(value):
    return "up" if value > 0 else ("down" if value < 0 else "")


def build_national_summary_card(text):
    broad = json.loads(read(ROOT / "data/national_broad.json"))
    funds = json_after(text, "var HJ_FUNDS = ")
    group_order = ["沪深300系", "上证50/180系", "中证500系", "中证1000系", "创业板系", "科创50系", "其他宽基"]
    group_daily = {name: 0.0 for name in group_order}
    group_weekly = {name: 0.0 for name in group_order}
    for fund in funds:
        group = fund.get("group")
        if group in group_daily:
            group_daily[group] += fund.get("last1", 0.0)
            group_weekly[group] += fund.get("week", 0.0)

    broad_order = ["沪深300", "中证500", "中证1000"]
    broad_daily_total = sum(broad["daily"].values())
    broad_weekly_total = sum(broad["weekly"].values())
    huijin_daily_total = sum(group_daily.values())
    huijin_weekly_total = sum(group_weekly.values())

    # 日期从上游序列派生，避免 national_broad.json 的 asof/week_start 停留在旧截面。
    nc_dates = json_after(text, "var NC = ")["dates"]
    asof = nc_dates[-1]
    week_start = broad.get("week_start") or asof

    def block(name, daily, weekly):
        return ('<div class="fy-etf-block"><b>%s</b>'
                '<span>当日 <em class="%s">%s</em></span>'
                '<span>本周 <em class="%s">%s</em></span></div>') % (
                    html.escape(name), value_class(daily), signed_value(daily), value_class(weekly), signed_value(weekly))

    broad_blocks = "".join(block(name, broad["daily"][name], broad["weekly"][name]) for name in broad_order)
    huijin_blocks = "".join(block(name, group_daily[name], group_weekly[name]) for name in group_order)
    card = (
        '<div class="kpi fy-kpi-etf fy-etf-summary">'
        '<div class="fy-etf-side">'
        '<div class="fy-etf-title"><b>三大宽基ETF净流入</b><span>单位：亿元</span></div>'
        '<div class="fy-etf-headline">'
        '<div><small>当日（%s）</small><strong class="%s">%s</strong></div>'
        '<div><small>本周（%s~%s）</small><strong class="%s">%s</strong></div>'
        '</div><div class="fy-etf-blocks">%s</div></div>'
        '<div class="fy-etf-side">'
        '<div class="fy-etf-title"><b>汇金系ETF净流入</b><span>23只 · 单位：亿元</span></div>'
        '<div class="fy-etf-headline">'
        '<div><small>当日（%s）</small><strong class="%s">%s</strong></div>'
        '<div><small>本周（%s~%s）</small><strong class="%s">%s</strong></div>'
        '</div><div class="fy-etf-blocks fy-etf-groups">%s</div></div>'
        '</div>'
    ) % (
        asof, value_class(broad_daily_total), signed_value(broad_daily_total),
        week_start, asof, value_class(broad_weekly_total), signed_value(broad_weekly_total),
        broad_blocks,
        asof, value_class(huijin_daily_total), signed_value(huijin_daily_total),
        week_start, asof, value_class(huijin_weekly_total), signed_value(huijin_weekly_total),
        huijin_blocks,
    )
    start, end = div_span(text, '<div class="kpi fy-kpi-etf">')
    return text[:start] + card + text[end:]


def apply_national_compliance(text):
    pattern = re.compile(r'国家队仍是逆周期对冲姿态——对手盘撤多少补多少(?:，而非以长线资金心态入市)?。')
    text, count = pattern.subn('国家队操作仍呈逆周期对冲特征，与两融净卖出呈镜像关系。', text)
    if count < 1 and '国家队操作仍呈逆周期对冲特征，与两融净卖出呈镜像关系。' not in text:
        raise ValueError("national mirror conclusion not found")
    return text


def national_july_totals(text):
    totals = {}
    for prefix in ("EF", "HJ"):
        dates = json_after(text, "var %s_DATES = " % prefix)
        daily = json_after(text, "var %s_DAILY = " % prefix)
        start = dates.index("07-01")
        totals[prefix] = round(sum(daily[start:]), 2)
    return totals


def unify_national_july_base(text):
    totals = national_july_totals(text)
    ef = format(round(totals["EF"]), ",")
    hj = format(round(totals["HJ"]), ",")
    text, count = re.subn(r'ETF配置盘仍处6月以来累计峰值（\+[\d,]+亿）',
                          'ETF配置盘仍处7月以来累计峰值（+%s亿）' % ef, text)
    if count < 1:
        raise ValueError("national ETF configuration note not found")
    text = re.sub(r'6月以来累计净流入 \+[\d,]+亿', '7月以来累计净流入 +%s亿' % ef, text)
    text = re.sub(r'7月以来累计净流入 \+[\d,]+亿(仍是本轮最重要边际买盘)',
                  r'7月以来累计净流入规模\1', text)
    text, count = re.subn(r'（6月以来累计约 [\d,]+ 亿）', '（7月以来累计约 %s 亿）' % hj, text)
    if count < 1:
        raise ValueError("national Huijin flow cross-reference not found")
    text = text.replace("但本节为 7/1 起的筹码成本口径，两者不可直接互比",
                        "但本节为筹码成本口径（净额法），两者不可直接互比", 1)
    text = text.replace("标的范围与统计起点不同，不可直接互比或加总",
                        "口径不同（净额法成本 vs 申赎净流入），不可直接互比或加总", 1)
    return text


def rebase_national_cumulative(text):
    totals = {}
    for prefix in ("EF", "HJ"):
        dates = json_after(text, "var %s_DATES = " % prefix)
        daily = json_after(text, "var %s_DAILY = " % prefix)
        start = dates.index("07-01")
        dates = dates[start:]
        daily = daily[start:]
        cumulative = []
        total = 0.0
        for value in daily:
            total += value
            cumulative.append(round(total, 2))
        text = replace_json_value(text, "var %s_DATES = " % prefix, dates)
        text = replace_json_value(text, "var %s_DAILY = " % prefix, daily)
        text = replace_json_value(text, "var %s_CUM = " % prefix, cumulative)
        totals[prefix] = cumulative[-1]
    text = text.replace("全市场股票型ETF · 单日净流入与累计（亿元）",
                        "全市场股票型ETF · 单日净流入与7月以来累计（亿元）", 1)
    text = text.replace("汇金系合计 · 单日净流入与累计（亿元）",
                        "汇金系合计 · 单日净流入与7月以来累计（亿元）", 1)
    text = re.sub(r'(单日净流入与7月以来累计（亿元）<span class="src">)2026-06-01 ~ (\d{2}-\d{2})',
                  r'\g<1>2026-07-01 ~ \2', text)
    text = re.sub(r'(日度净流入 = Δ流通份额 × VWAP · )2026-06-01 ~ (\d{2}-\d{2})',
                  r'\g<1>2026-07-01 ~ \2', text)
    text = text.replace("legend: { data: ['单日净流入', '累计净流入'] }",
                        "legend: { data: ['单日净流入', '7月以来累计'] }")
    text = text.replace("{ name: '累计净流入', type: 'line', yAxisIndex: 1, data: EF_CUM",
                        "{ name: '7月以来累计', type: 'line', yAxisIndex: 1, data: EF_CUM", 1)
    text = text.replace("{ name: '累计净流入', type: 'line', yAxisIndex: 1, data: HJ_CUM",
                        "{ name: '7月以来累计', type: 'line', yAxisIndex: 1, data: HJ_CUM", 1)
    text = re.sub(r'6月以来累计净流入 \+[\d,]+亿',
                  "7月以来累计净流入 +%s亿" % format(round(totals["EF"]), ","), text, count=1)
    return text


def move_national_cost_flow_chart(text):
    start, end = section_span(text, 10)
    section = text[start:end]
    pattern = re.compile(
        r'\s*<div class="panel-title" style="margin-top:16px;">当日净流入（柱）× 浮盈率 r（线，右轴 %）.*?</div>\s*'
        r'<div id="chart8d" class="chart" style="height:360px;"></div>',
        re.S,
    )
    match = pattern.search(section)
    if not match:
        raise ValueError("national holding-cost flow chart not found")
    block = match.group(0).strip().replace('style="margin-top:16px;"', 'style="margin-top:0;"', 1)
    section = section[:match.start()] + section[match.end():]
    anchor = re.search(r'<div class="sec-sub">.*?</div>', section, re.S)
    if not anchor:
        raise ValueError("national holding-cost section subtitle not found")
    section = section[:anchor.end()] + "\n\n    " + block + section[anchor.end():]
    return text[:start] + section + text[end:]


def remove_national_cost_note(text):
    start, end = section_span(text, 10)
    section = text[start:end]
    section, count = re.subn(r'\s*<div class="note fy-logic-only"><b>结论</b>.*?</div>', '', section, count=1, flags=re.S)
    if count != 1:
        raise ValueError("national holding-cost conclusion note not found")
    return text[:start] + section + text[end:]


def national_date(text):
    match = re.search(r"数据截至\s*(\d{4}-\d{2}-\d{2})", text)
    if match:
        return match.group(1)
    nc = json_after(text, "var NC = ")
    return nc["dates"][-1]


def build_national(source, mode, date):
    text = tag_national_logic(tag_sections(source))
    text = text.replace('<div class="header">', '<div class="header fy-original-header">', 1)
    text = re.sub(r'<div class="kpi">(\s*)<div class="label">④ 宽基ETF',
                  r'<div class="kpi fy-kpi-etf">\1<div class="label">① 宽基ETF', text, count=1)
    text = re.sub(r'<script src="https://cdn\.jsdelivr\.net/npm/echarts@5/dist/echarts\.min\.js"></script>',
                  '<script src="assets/echarts.min.js"></script>', text)
    text = unify_national_july_base(text)
    if mode == "main":
        body_class = "fy-source-page fy-national-main"
        title = "国家队｜ETF 动向与历史结构"
        desc = "展示宽基 ETF、汇金系 23 只品种，以及按时间区间整理的买入结构与阶段总量；买入行为、持仓成本与事件效应放入核心逻辑。"
        actions = '<a class="fy-btn primary" href="national-logic.html">进入核心逻辑 →</a>'
        chips = [date + " 收盘", "ETF 日频", "23 只汇金系品种"]
        primer = ""
        text = rebase_national_cumulative(text)
        text = build_national_summary_card(text)
        text = simplify_national_history(text, date)
        text = set_section_number(text, 4, 1)
        text = set_section_number(text, 8, 2)
        text = set_section_title(text, 8, "历史轮次｜买入结构与阶段总量")
        text = re.sub(r'(<div class="section" data-sec="8">.*?<div class="sec-sub">).*?(</div>)',
                      r'\1按统计区间展示买入结构与整轮阶段总量；横轴仅标注时间区间，不标注事件名称。\2',
                      text, count=1, flags=re.S)
    else:
        body_class = "fy-source-page fy-national-logic"
        title = "国家队｜核心逻辑与赎回条件"
        desc = "解释两类观察视角：流动性镜像，以及持仓成本与赎回条件；数据展示页保留当前动向与历史结构。"
        actions = '<a class="fy-btn primary" href="national.html">返回数据展示 →</a>'
        chips = ["买入逻辑", "持仓成本", "赎回条件"]
        primer = '''<div class="fy-logic-primer"><div class="primer-card"><b>买入逻辑一｜流动性镜像</b><span>两融净卖出时汇金系逆势净买入，日度高度镜像；两者日度资金流呈负相关。</span></div><div class="primer-card"><b>买入逻辑二｜持仓成本</b><span>浮亏越深越买，回本后净赎回倾向上升；连续浮盈水平比 r=0 的单日阈值更有解释力。</span></div></div>'''
        text = move_section_before(text, 10, 9)
        text = move_national_cost_flow_chart(text)
        text = remove_national_cost_note(text)
        text = set_section_number(text, 6, 1)
        text = set_section_title(text, 6, "买入逻辑一｜流动性镜像：汇金净买入与两融净卖出")
        text = set_section_number(text, 10, 2)
        text = set_section_title(text, 10, "买入逻辑二｜持仓成本与赎回条件")
        text = re.sub(r'(<div class="section" data-sec="10">.*?<div class="sec-sub">).*?(</div>)',
                      r'\1净额法：浮盈＝期末市值－累计净投入，资金加权收益率＝期末市值/累计净投入－1；区间 2026-07-01~' + date + r'，23 只汇金系 ETF。净流入为全市场申赎代理变量，真实账户成本不可得。\2',
                      text, count=1, flags=re.S)
        text = text.replace("与 §8 的 MCP 双向轧差口径差约 5-8%", "与数据展示页历史轮次的 MCP 双向轧差口径差约 5-8%", 1)
        text = text.replace("与 §4/§7/§8 资金流口径同源", "与数据展示页的宽基 ETF、轮次结构资金流口径同源", 1)
        text = text.replace("①②须结合 §1/§3/§4 与外围市场判断", "①②须结合市场宽度、两融、宽基 ETF 与外围市场判断", 1)
        text = text.replace("两融维保（§3，当前 252.8）与成交量（§2 集中度同源面板）",
                            "两融维保（当前 252.8）与成交量（集中度同源面板）", 1)
    intro = header("national", title, desc, chips, actions)
    auto = '<div class="fy-auto-note"><span><i></i>每 60 秒检查页面版本；上游日频数据发布后自动刷新，时点以图表标注为准。</span></div>'
    text = re.sub(r'<body>', '<body class="' + body_class + '">' + intro + auto + primer, text, count=1)
    return finish_page(text, title + "｜FYWATCH")


def margin_primer():
    return '''<div class="fy-logic-primer"><div class="primer-card"><b>极值信号｜230 / 290</b><span>230% 附近用于观察系统性风险出清，290% 附近用于观察情绪过热；必须结合首次触及事件与后续收益检验。</span></div><div class="primer-card"><b>前瞻检验｜分组与稳健性</b><span>不仅看极值，还按五分位检验未来 20/60 日收益、胜率、相关性和分阶段单调性。</span></div><div class="primer-card"><b>资金行为｜与国家队反向</b><span>两融更接近跌深被动去杠杆、企稳后主动回补；国家队则偏逆周期买入，两者可互为对手盘验证。</span></div></div>'''


def transform_margin_common(source, mode, date):
    text = source.replace('<div class="header">', '<div class="header fy-original-header">', 1)
    text = text.replace('<script src="echarts.min.js"></script>', '<script src="assets/echarts.min.js"></script>', 1)
    text = text.replace('<script src="data.js"></script>', '<script src="data/margin.js"></script>', 1)
    # The live card must measure threshold distances from the live estimate, not the official prior close.
    text = text.replace("' + K.to_290.toFixed(2) + '", "' + (290-wb).toFixed(2) + '")
    text = text.replace("' + K.to_230.toFixed(2) + '", "' + (wb-230).toFixed(2) + '")
    text = text.replace('<div class="card">\n    <h3>全市场两融维保比例与中证全指走势对比</h3>',
                        '<div class="card fy-margin-display-only">\n    <h3>全市场两融维保比例与中证全指走势对比</h3>', 1)
    text = text.replace('<div class="card"><h3>最近 60 个交易日明细</h3>',
                        '<div class="card fy-margin-display-only"><h3>最近 60 个交易日明细</h3>', 1)
    text = text.replace('<div class="card"><h3>口径与来源</h3>',
                        '<div class="card fy-margin-logic-only"><h3>口径与边界</h3>', 1)
    text = text.replace('<div class="card"><h3>数据状态与缺口披露</h3>',
                        '<div class="card fy-margin-logic-only fy-margin-remove"><h3>数据状态与缺口披露</h3>', 1)
    text = text.replace('<div class="card"><h3>每日更新</h3>',
                        '<div class="card fy-margin-logic-only fy-margin-remove"><h3>每日更新</h3>', 1)
    text = text.replace('<div class="card"><h3>稳健性：分阶段 Q1→Q5</h3>',
                        '<div class="card fy-margin-remove"><h3>稳健性：分阶段 Q1→Q5</h3>', 1)
    text = text.replace('<div class="card"><h3>当前杠杆环境</h3>',
                        '<div class="card fy-margin-remove"><h3>当前杠杆环境</h3>', 1)
    if mode == "logic":
        text = move_div_after(text, '<div class="panel on" id="p0">', '<div class="panel" id="p3">')
        title = "两融｜阈值信号与前瞻检验"
        desc = "集中呈现阈值事件、五分位前瞻收益、显著性、资金面联动，以及数据口径与缺口披露。"
        actions = '<a class="fy-btn primary" href="margin.html">返回数据展示 →</a>'
        chips = ["230% 底部观察", "290% 过热观察", "20 / 60 日前瞻检验"]
        intro = header("margin", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>统计快照与日频增量分开披露；研究结论请同时查看样本区间和显著性。</span></div>'
        text = re.sub(r'<body>', '<body class="fy-source-page fy-margin-logic">' + intro + auto + margin_primer(), text, count=1)
    else:
        title = "两融｜杠杆风险与资金行为"
        desc = "展示模型推算、官方 T+1、维保走势、60 日明细，以及余额、融资净买入和行业维度。"
        actions = '<a class="fy-btn primary" href="margin-logic.html">进入核心逻辑 →</a>'
        chips = [datetime.now(timezone(timedelta(hours=8))).strftime("%m-%d") + " 实时推算更新", "盘中 15 秒推算", "红涨绿跌"]
        intro = header("margin", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>实时值由行情驱动模型推算；官方值 T+1 发布，二者不可混为同一口径。</span></div>'
        text = re.sub(r'<body>', '<body class="fy-source-page fy-margin-main">' + intro + auto, text, count=1)
    return text, title


def national_margin_fragment(national):
    start = national.index('<div class="wrap">')
    script_start = re.search(r'<script>\s*var CONC_DATES', national).start()
    fragment = national[start:script_start]
    script = national[script_start:national.index('</script>', script_start) + 9]
    fragment = tag_sections(fragment)
    fragment = set_section_number(fragment, 3, 1)
    fragment = fragment.replace('<div class="wrap">', '<div class="wrap fy-national-fragment">', 1)
    fragment = fragment.replace('<div class="header">', '<div class="header fy-original-header">', 1)
    fragment = fragment.replace('<div class="panel-title">两融维保比例 × 中证全指',
                                '<div class="panel-title fy-duplicate-ratio">两融维保比例 × 中证全指', 1)
    fragment = fragment.replace('<div id="chart2c" class="chart"', '<div id="chart2c" class="chart fy-duplicate-ratio"', 1)
    note = '<div class="fy-auto-note" style="margin-top:24px"><span><i></i>以下为杠杆资金补充图：余额、融资净买入、个股与行业维度；维保走势统一采用上方两融页面。</span></div>'
    return note + fragment + script


def build_margin(source, national, mode, date):
    text, title = transform_margin_common(source, mode, date)
    if mode == "main":
        text = text.replace('</body></html>', national_margin_fragment(national) + '\n</body></html>', 1)
    return finish_page(text, title + "｜FYWATCH")


def build_fund(source, date, mode="main"):
    text = re.sub(r'<script[^>]*src="/page/page_comm/inject\.js"></script>', '', source, count=1)
    text = re.sub(r'<script[^>]*>\s*/\*\s*\n\s*\*\s*Licensed to the Apache Software Foundation.*?</script>',
                  '<script src="assets/echarts.min.js"></script>', text, count=1, flags=re.S)
    text = re.sub(r'\s*data-page-node-id="[^"]*"', '', text)
    text = re.sub(r'\s*data-pnid-children="[^"]*"', '', text)
    text = re.sub(r'<!--pnid:[^>]*-->', '', text)
    text = text.replace("color:v<0?'#c0392b':'#1e8449'", "color:v<0?'#1e8449':'#c0392b'", 1)
    summary = json_after(source, "const D=")["summary"]
    week_class = "up" if summary["ec_week_total"] > 0 else "down"
    active_class = "up" if summary["ec_week_active"] > 0 else "down"
    text = re.sub(r'<div class="value [^"]*" id="kWeek">',
                  '<div class="value %s" id="kWeek">' % week_class, text, count=1)
    text = re.sub(r'<div class="value [^"]*" id="kActive">',
                  '<div class="value %s" id="kActive">' % active_class, text, count=1)
    text = tag_fund_sections(text)
    if mode == "logic":
        text = re.sub(r'(<section class="section" data-fund-sec="4">.*?<h2>).*?(</h2>)',
                      r'\1一、口径与使用限制\2', text, count=1, flags=re.S)
        text = re.sub(r'(<section class="section" data-fund-sec="6">.*?<h2>).*?(</h2>)',
                      r'\1二、事件日检验：科技指数 vs 组合实际（9月起33个事件日）\2', text, count=1, flags=re.S)
        text = re.sub(r'(<section class="section" data-fund-sec="4">.*?<div class="grid g4">).*?(</section>)',
                      lambda match: match.group(1) +
                      '<div class="card"><h3>被动仓位</h3><div class="small muted">假设 930 后不交易，仅按行业指数涨跌重估。</div></div>'
                      '<div class="card"><h3>主动变化</h3><div class="small muted">拟合产品实际与估算收益差；周变化包含模型重估影响。</div></div>'
                      '<div class="card"><h3>整体与超配</h3><div class="small muted">整体仓位＝被动仓位＋主动变化；超配＝整体仓位－基准权重。</div></div>'
                      '<div class="card"><h3>使用边界</h3><div class="small muted">基于 Q3 前十大重仓，不含非重仓、港股与申赎；模型 R² 较低，小幅变化不宜过度解读。</div></div></div>' +
                      match.group(2), text, count=1, flags=re.S)
        title = "公募基金｜模型口径与事件检验"
        desc = "集中说明仓位拆分、模型拟合、样本边界与事件日检验；展示页只保留当前仓位、主动变化和行业明细。"
        actions = '<a class="fy-btn primary" href="fund.html">返回数据展示 →</a>'
        chips = ["模型口径", "使用边界", "事件日检验"]
        intro = header("fund", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>模型估算用于判断方向，不等于基金披露持仓；小幅变化不宜直接解释为交易。</span></div>'
        primer = '''<div class="fy-logic-primer"><div class="primer-card"><b>仓位拆分｜被动＋主动</b><span>整体仓位同时包含价格重估与主动变化，必须分列观察，不能把占比变化全部解释为基金买卖。</span></div><div class="primer-card"><b>模型边界｜方向而非金额</b><span>模型 R² 较低，结果代表有有效偏离记录的产品，并非规模加权的全市场无偏估计。</span></div><div class="primer-card"><b>事件检验｜β 与实际收益</b><span>大跌日少跌、大涨日少涨的不对称持续存在，说明科技暴露下降主要来自价格重估，而非集中卖出。</span></div></div>'''
        body_class = "fy-source-page fy-fund-page fy-fund-logic"
    else:
        text = re.sub(r'(<section class="section" data-fund-sec="5">.*?<h2>).*?(</h2>)',
                      r'\1四、Q3 末科技重仓样本：930 基准 vs 当前\2', text, count=1, flags=re.S)
        title = "公募基金｜行业仓位与科技重仓"
        desc = "展示电子＋通信当前仓位、本周主动变化、31 个行业明细，以及 Q3 末科技重仓样本的当前暴露。"
        actions = '<a class="fy-btn primary" href="fund-logic.html">进入核心逻辑 →</a>'
        chips = [date + " 周报", "31 个申万一级行业", "Q3 科技重仓样本"]
        intro = header("fund", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>本模块按周报更新；模型口径、限制与事件检验已移至核心逻辑页。</span></div>'
        primer = ""
        body_class = "fy-source-page fy-fund-page fy-fund-main"
    text = re.sub(r'<body[^>]*>', '<body class="' + body_class + '">' + intro + auto + primer, text, count=1)
    return finish_page(text, title + "｜FYWATCH")


HISTORY_BLOCK = '''
<div class="card unlock-history">
  <div class="unlock-history-head"><h2>历史检验</h2><span>2021 年以来 · 解禁比例 &gt;50% · 70 起 · 日历日</span></div>
  <div class="unlock-history-kpis"><div><b class="down">-2.0%</b><span>前 28 日 · 胜率 36%</span></div><div><b class="up">+2.9%</b><span>后 28 日 · 胜率 58%</span></div><div><b class="down">-4.1%</b><span>弱市 × 前涨 · 后 28 日</span></div></div>
  <div class="unlock-history-grid"><div id="unlock-event-chart" class="unlock-event-chart"></div><div class="unlock-group-wrap"><table class="unlock-group-table"><thead><tr><th>分组</th><th>样本</th><th>后 28 日均值</th><th>胜率</th></tr></thead><tbody>
  <tr><td>强市（25—26）× 前涨</td><td>10</td><td class="up">+22.5%</td><td>70%</td></tr>
  <tr><td>强市 × 前跌</td><td>26</td><td class="up">+3.2%</td><td>62%</td></tr>
  <tr><td>弱市（21—24）× 前涨</td><td>16</td><td class="down">-4.1%</td><td>50%</td></tr>
  <tr><td>弱市 × 前跌</td><td>18</td><td class="down">-2.3%</td><td>33%</td></tr>
  </tbody></table><div class="unlock-weak-years">弱市后 28 日：2022 <b>-7.8%</b> · 2023 <b>-2.1%</b> · 2024 <b>-6.3%</b></div></div></div>
  <div class="unlock-history-note">事前抢跑，事后落地；弱市放大冲击。历史研究快照与未来解禁日历分开呈现。</div>
</div>
'''

HISTORY_SCRIPT = '''
<script>
(function(){
  var labels=['前28日','前1周','T+7日','T+14日','T+28日','T+56日','T+90日'];
  var returns=[-2.0,-1.0,0.9,1.0,2.9,6.7,4.3],wins=[36,34,51,49,58,56,48];
  echarts.init(document.getElementById('unlock-event-chart')).setOption({
    animation:false,title:{text:'解禁前抢跑抛压，解禁后利空落地',left:0,top:0,textStyle:{fontSize:14,color:'#173b65'}},
    tooltip:{trigger:'axis'},legend:{top:2,right:0,data:['平均涨跌幅','胜率']},
    grid:{left:48,right:48,top:58,bottom:32},xAxis:{type:'category',data:labels,axisLabel:{fontSize:11}},
    yAxis:[{type:'value',name:'均值 %',splitLine:{lineStyle:{color:'#edf1f6'}}},{type:'value',name:'胜率 %',min:0,max:100,splitLine:{show:false}}],
    series:[{name:'平均涨跌幅',type:'bar',barWidth:'48%',data:returns.map(function(v){return {value:v,itemStyle:{color:v>=0?'#c93434':'#07834f'}}}),label:{show:true,position:'top',formatter:function(p){return (p.value>0?'+':'')+p.value.toFixed(1)+'%'},fontSize:10}},
      {name:'胜率',type:'line',yAxisIndex:1,data:wins,symbolSize:6,lineStyle:{color:'#c5962d'},itemStyle:{color:'#c5962d'},label:{show:true,formatter:'{c}%',fontSize:10}}]
  });
})();
</script>
'''


def build_unlock(source, date, mode="main"):
    d = json_after(source, "const D =")
    hk = json_after(source, "const HK =")
    text = re.sub(r'<script>\s*/\*\s*\n\s*\*\s*Licensed to the Apache Software Foundation.*?</script>',
                  '<script src="assets/echarts.min.js"></script>', source, count=1, flags=re.S)
    text = text.replace('<h1>', '<h1 class="fy-original-header">', 1)
    text = text.replace('<div class="meta">', '<div class="meta fy-original-header">', 1)
    text = text.replace('⚠ ', '')
    # 行业分布图只统计双创（创业板＋科创板），标题与副标题写明范围，避免与港股结构混淆。
    text = re.sub(r'<h2>解禁行业分布（区间合计，亿元）</h2>\s*<div class="sub">第三方行业口径</div>',
                  '<h2>双创解禁行业分布（区间合计，亿元）</h2>\n    '
                  '<div class="sub">创业板＋科创板，不含港股｜第三方行业口径</div>', text, count=1)
    # 上游脚本从未写入这三处占位，构建期用同源数据静态填充。
    text = text.replace('<b id="m-dec-total"></b>',
                        '<b id="m-dec-total">%s</b>' % format(round(d["dec_total"]), ","), 1)
    text = text.replace('<b id="m-dec-cnt"></b>', '<b id="m-dec-cnt">%d</b>' % d["dec_cnt"], 1)
    text = text.replace('<b id="m-hk-events"></b>', '<b id="m-hk-events">%d</b>' % hk["events"], 1)
    july = next(x[1] for x in d["cb"] if x[0] == "2027-07") + next(x[1] for x in d["kc"] if x[0] == "2027-07")
    december27 = next(x[1] for x in d["cb"] if x[0] == "2027-12") + next(x[1] for x in d["kc"] if x[0] == "2027-12")
    cx = d["top"][0]
    dp = next(x for x in d["top"] if x[5] == "大普微-UW")
    text = re.sub(r'4\. 2027-07 解禁 .*?<br>',
                  f'4. 2027-07 解禁 {july:,.0f} 亿元，其中长鑫科技一笔 {cx[7]:,.0f} 亿元（占全区间 {cx[8]:.1f}%），单月数据对单一事件高度敏感；2027-12 合计约 {december27:,.0f} 亿元，大普微-UW 为 {dp[7]:,.0f} 亿元。<br>', text, count=1, flags=re.S)
    verify = ('<br>    7. <b>同花顺交叉核对（2026-12-09）</b>：摩尔线程-U（688795.SH）、百奥赛图（688796.SH）、国际复材（301526.SZ）的解禁日期、数量、股份类型及收盘价均一致；长鑫科技（688825.SH）2027-07 事件暂未获同花顺事件库返回，沿用 Wind 底稿。')
    text = text.replace('混合排序按 1 港元 ≈ 0.92 人民币近似折算。', '混合排序按 1 港元 ≈ 0.92 人民币近似折算。' + verify, 1)
    concise_foot = ('<div class="foot"><b>口径与数据说明</b><br>'
                    '1. 样本：双创与港股解禁事件，统计区间 2026-11-30~2027-12-31；历史检验为独立 70 起案例。<br>'
                    f'2. 金额：解禁数量 × {date} 收盘价；港股按港元，混合排序按 1 港元 ≈ 0.92 人民币。<br>'
                    '3. 更新：事件日历与收盘价重估日频；历史案例不与未来日历混算。<br>'
                    '4. 边界：剔除改期重复项；个别远期事件未获第三方事件库返回，沿用原底稿。</div>')
    text = re.sub(r'<div class="foot">.*?</div>', concise_foot, text, count=1, flags=re.S)
    if mode == "logic":
        title = "解禁｜历史检验与口径"
        desc = "用 70 起历史案例检验解禁前后收益与强弱市差异，并集中说明样本口径、重估方法、数据来源和识别边界。"
        actions = '<a class="fy-btn primary" href="unlock.html">返回数据展示 →</a>'
        chips = ["70 起案例", "强弱市分组", "口径边界"]
        intro = header("unlock", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>历史研究快照与未来解禁日历分开呈现，不混算样本与金额。</span></div>'
        primer = '''<div class="fy-logic-primer"><div class="primer-card"><b>样本口径｜解禁比例＞50%</b><span>2021 年以来 70 起案例，按日历日观察解禁前后收益，不与未来日历金额混算。</span></div><div class="primer-card"><b>核心结论｜事前抢跑</b><span>解禁前 28 日平均收益为负、胜率偏低；解禁后利空落地，收益与胜率改善。</span></div><div class="primer-card"><b>条件边界｜弱市放大</b><span>弱市且解禁前上涨的样本，解禁后表现最弱；强市与事前下跌环境的冲击明显更小。</span></div></div>'''
        body_class = "fy-source-page fy-unlock-page fy-unlock-logic"
        text = text.replace('<div class="summary" id="summary"></div>',
                            '<div class="summary" id="summary"></div>' + HISTORY_BLOCK, 1)
    else:
        title = "解禁｜压力窗口与事件日历"
        desc = "展示双创与港股解禁规模、月度压力窗口、行业分布和大额事件；历史案例检验与口径说明放入核心逻辑。"
        actions = '<a class="fy-btn primary" href="unlock-logic.html">进入核心逻辑 →</a>'
        chips = [date + " 收盘重估", "A 股＋港股", "未来 14 个月"]
        intro = header("unlock", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>解禁市值按最新收盘价重估；历史检验与口径说明已移至核心逻辑页。</span></div>'
        primer = ""
        body_class = "fy-source-page fy-unlock-page fy-unlock-main"
    text = re.sub(r'<body>', '<body class="' + body_class + '">' + intro + auto + primer, text, count=1)
    if mode == "logic":
        text = text.replace('</body>', HISTORY_SCRIPT + '\n</body>', 1)
    return finish_page(text, title + "｜FYWATCH")


def industry_data(source):
    match = re.search(r'<script id="modelData" type="application/json">(.*?)</script>', source, re.S)
    if not match:
        raise ValueError("行业比较 modelData 未找到")
    return json.loads(match.group(1))


def fetch_industry_latest():
    items = json.loads(fetch(INDUSTRY_API).decode("utf-8"))
    candidates = []
    for item in items:
        match = re.fullmatch(r"行业比较与个股筛选模型_(\d{8})\.html", item.get("name", ""))
        if match:
            candidates.append((match.group(1), item))
    if not candidates:
        raise ValueError("上游未找到行业比较日期文件")
    date, item = max(candidates, key=lambda x: x[0])
    # 页面 modelData 的 asof 为带横线格式（2026-12-18），元数据与其保持一致，避免校验失败。
    date_iso = "%s-%s-%s" % (date[:4], date[4:6], date[6:])
    meta_path = ROOT / "sources/industry_meta.json"
    meta = json.loads(read(meta_path)) if meta_path.exists() else {}
    cache = ROOT / "sources/industry_template.html"
    if meta.get("sha") == item.get("sha") and meta.get("asof") == date_iso and cache.exists():
        return read(cache)
    source = fetch(item["download_url"]).decode("utf-8").replace("\r\n", "\n")
    write(cache, source)
    write(meta_path, json.dumps({"asof": date_iso, "sha": item.get("sha"), "filename": item["name"]}, ensure_ascii=False, indent=2) + "\n")
    return source


def build_industry(source, date, mode="main"):
    data = industry_data(source)
    nav_match = re.search(r'<nav class="nav">.*?</nav>', source, re.S)
    if not nav_match:
        raise ValueError("行业比较页签未找到")
    nav = nav_match.group(0)
    nav = nav.replace('<button data-page="dividends">红利资产</button>', '')
    nav = nav.replace('<button data-page="top50">TOP50组合</button>', '')
    text = re.sub(r'<header class="hero">.*?</header>', '', source, count=1, flags=re.S)
    text = text.replace('按估值状态与利润消化分类；默认显示低估值A股，红利质量仅在独立页签判断',
                        '点击股票查看盈利、ROE、估值与拥挤度明细')
    text = text.replace('<div class="rule"><b>红利资产筛选</b>', '<div class="rule fy-hidden"><b>红利资产筛选</b>')
    default_stocks = sum(not x.get("recentIPO") for x in data["stocks"])
    if mode == "logic":
        title = "行业比较｜评分口径与样本规则"
        desc = "集中说明五维权重、子分计算、样本剔除、估值与拥挤度口径，以及评分的适用边界。"
        actions = '<a class="fy-btn primary" href="industry.html">返回数据展示 →</a>'
        chips = ["五维评分", "样本规则", "使用边界"]
        intro = header("industry", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>评分为相对比较工具；缺失子项计中性，季报持仓存在披露滞后。</span></div>'
        primer = '''<div class="fy-logic-primer"><div class="primer-card"><b>综合分｜五维加权</b><span>盈利动能 10%＋盈利质量 20%＋估值性价比 20%＋长期底部 20%＋拥挤度安全分 30%。</span></div><div class="primer-card"><b>样本规则｜剔除失真</b><span>默认剔除小市值、上市未满一年及盈利数据完全缺失样本；次新股可切换查看但不参与默认高分统计。</span></div><div class="primer-card"><b>使用边界｜相对排序</b><span>所有子分转换为横截面分位，适合做相对比较，不应直接解释为绝对收益预测。</span></div></div>'''
        body_class = "fy-source-page fy-industry-page fy-industry-logic"
        text = text.replace('<section id="overview" class="page active">', '<section id="overview" class="page">', 1)
        text = text.replace('<section id="method" class="page">', '<section id="method" class="page active">', 1)
        subnav = ""
    else:
        title = "行业比较｜行业与个股评分"
        desc = "展示行业评分、个股评分、拥挤度与解禁预警；评分公式、样本规则和数据源放入核心逻辑。"
        actions = '<a class="fy-btn primary" href="industry-logic.html">进入核心逻辑 →</a>'
        chips = [date + " 截面", f"{default_stocks:,} 只个股", "点击名称查看明细"]
        intro = header("industry", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>周频更新；行业与个股点击交互已保留，TOP50 与红利筛选不展示。</span></div>'
        primer = ""
        body_class = "fy-source-page fy-industry-page fy-industry-main"
        nav = nav.replace('<button data-page="method">评分口径</button>', '')
        subnav = '<div class="industry-subnav"><div class="wrap">' + nav + '</div></div>'
    text = re.sub(r'<body>', '<body class="' + body_class + '">' + intro + auto + primer + subnav, text, count=1)
    return finish_page(text, title + "｜FYWATCH")


def pinned_unlock(unlock, pin, today):
    """按名称在解禁事件表中定位指定个股；仅当解禁日不早于当日时返回。"""
    if not pin:
        return None
    layouts = (
        ("top", 0, 5, 7),
        ("dec_top", 0, 3, 5),
        ("jan_top", 0, 3, 5),
        # 个股跌出月度 Top10 时，退而取按日分布（金额为当日合计）。
        ("dec_daily", 0, 2, 1),
        ("jan_daily", 0, 2, 1),
    )
    year = unlock["cutoff"][:4]
    for key, date_index, name_index, amount_index in layouts:
        for row in unlock.get(key, []):
            if pin not in str(row[name_index]):
                continue
            date = str(row[date_index])
            if len(date) == 5:
                date = "%s-%s" % (year, date)
            if date < today:
                return None
            return {"name": row[name_index], "date": date, "amount": row[amount_index]}
    return None


FED_BASE = "https://fc2755-coder.github.io/FYFEDWATCH/"


def fed_sources():
    """抓取 FYFEDWATCH 的页面、样式、脚本与数据文件，失败时回退到 sources/ 缓存。"""
    items = (("index", "index.html", "fed_index.html"),
             ("css", "style.css", "fed_style.css"),
             ("app", "app.js", "fed_app.js"),
             ("cme", "cme_data.js", "fed_cme_data.js"),
             ("fed", "fed_data.js", "fed_fed_data.js"),
             ("jin10", "jin10_data.js", "fed_jin10_data.js"))
    out = {}
    for key, path, name in items:
        target = ROOT / "sources" / name
        try:
            text = fetch(FED_BASE + path).decode("utf-8").replace("\r\n", "\n")
            write(target, text)
        except Exception as exc:
            print(f"[warn] 美联储源 {path} 读取失败，使用缓存：{exc}")
            text = read(target)
        out[key] = text
    return out


def fed_json(js_text):
    return json.loads(js_text[js_text.index("{"):js_text.rindex("}") + 1])


def fed_text(value):
    return html.unescape(re.sub(r"<[^>]+>", "", value)).strip()


def fed_verdict(index_html):
    start = index_html.index('<div class="verdict">')
    block = index_html[start:start + 4000]
    pattern = re.compile(r'<div class="vc [^"]*"><div class="k">(.*?)</div>\s*'
                         r'<div class="v [^"]*">(.*?)<small>(.*?)</small></div>\s*'
                         r'<div class="n">(.*?)</div>', re.S)
    cards = []
    for match in pattern.finditer(block):
        note = re.sub(r"<br\s*/?>", "｜", match.group(4))
        cards.append({"label": fed_text(match.group(1)), "value": fed_text(match.group(2)),
                      "unit": fed_text(match.group(3)), "note": fed_text(note)})
    if len(cards) < 5:
        raise ValueError("美联储核心分歧卡片解析失败")
    return cards[:5]


def scope_css(css, scope):
    """把来源样式限定在容器内，避免污染站点页头页脚。"""
    css = re.sub(r"/\*.*?\*/", "", css, flags=re.S)

    def scoped(selector_text):
        out = []
        for item in selector_text.split(","):
            item = item.strip()
            if not item:
                continue
            if item in (":root", "body", "html"):
                out.append(scope)
            elif item == "*":
                out.append(scope + " *")
            else:
                out.append(scope + " " + item)
        return ",".join(out)

    def block_end(text, start):
        depth = 0
        index = start
        while index < len(text):
            if text[index] == "{":
                depth += 1
            elif text[index] == "}":
                depth -= 1
                if depth == 0:
                    return index
            index += 1
        return len(text) - 1

    result = []
    index = 0
    while index < len(css):
        brace = css.find("{", index)
        if brace == -1:
            break
        selector = css[index:brace].strip()
        end = block_end(css, brace)
        if selector.startswith("@media"):
            result.append(selector + "{" + scope_css(css[brace + 1:end], scope) + "}")
        elif selector.startswith("@"):
            result.append(css[index:end + 1])
        else:
            result.append(scoped(selector) + "{" + css[brace + 1:end] + "}")
        index = end + 1
    return "".join(result)


def fed_summary(sources):
    cme = fed_json(sources["cme"])
    fed = fed_json(sources["fed"])
    cards = fed_verdict(sources["index"])
    cum = cme["cum"]
    peak_bp, end_bp = max(cum), cum[-1]
    dot_card, taylor_card, diff_card, claims_card = cards[1], cards[2], cards[3], cards[4]
    dot_bp = [float(x) for x in re.findall(r"[\d.]+", dot_card["value"])]
    taylor_bp = float(re.sub(r"[^0-9.]", "", taylor_card["value"]) or 0)
    claims_pairs = [(d, m / 10000.0) for d, m in zip(fed["claims"]["date"], fed["claims"]["ma"]) if m is not None]
    return {
        "date": cme.get("updated", ""),
        "hikes": round(peak_bp / 25.0, 1),
        "sub": "峰值 +%.1fbp（%s 会议），年末回落至 +%.1fbp（约 %.1f 次）"
               % (peak_bp, cme["meetings"][cum.index(peak_bp)], end_bp, end_bp / 25.0),
        "conclusion": fed_conclusion(sources),
        "change": "<b>最新变化：</b>" + fed_change_text(sources),
        "peak_bp": peak_bp, "end_bp": end_bp, "end_hikes": round(end_bp / 25.0, 1),
        "boxes": [
            {"label": "美联储点阵图指引", "value": dot_card["value"], "unit": dot_card["unit"],
             "hikes": " / ".join("%.1f" % (x / 25.0) for x in dot_bp), "note": dot_card["note"]},
            {"label": "泰勒规则基准指引", "value": taylor_card["value"], "unit": taylor_card["unit"],
             "hikes": "%.1f" % (taylor_bp / 25.0), "note": taylor_card["note"]},
            {"label": "通胀：PCE通胀扩散指数", "value": diff_card["value"], "unit": diff_card["unit"],
             "hikes": "", "note": diff_card["note"]},
            {"label": "就业：初请四周均值", "value": "%.1f" % claims_pairs[-1][1], "unit": claims_card["unit"],
             "hikes": "", "note": claims_card["note"]},
        ],
    }


def balance_divs(markup):
    """丢弃没有对应开标签的 </div>，与浏览器解析行为一致，避免提前闭合外层容器。"""
    result = []
    depth = 0
    index = 0
    for match in re.finditer(r"<div\b[^>]*>|</div>", markup):
        token = match.group(0)
        if token.startswith("</") and depth == 0:
            result.append(markup[index:match.start()])
            index = match.end()
            continue
        depth += -1 if token.startswith("</") else 1
        result.append(markup[index:match.end()])
        index = match.end()
    result.append(markup[index:])
    return "".join(result)


def fed_css(css):
    """作用域化来源样式，并整体放大字号、换用更清晰的字体栈。"""
    css = scope_css(css, ".fy-fed-src")
    css = css.replace('font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","PingFang SC","Microsoft YaHei",sans-serif',
                      'font-family:"HarmonyOS Sans SC","Source Han Sans SC","Noto Sans SC","PingFang SC",'
                      '"Microsoft YaHei UI","Microsoft YaHei",system-ui,sans-serif')
    css = re.sub(r"font-size:([\d.]+)px",
                 lambda m: "font-size:%gpx" % (float(m.group(1)) + 1.5 if float(m.group(1)) < 12
                                               else float(m.group(1)) + 1), css)
    return css.replace(".fy-fed-src{", ".fy-fed-src{-webkit-font-smoothing:antialiased;text-rendering:optimizeLegibility;", 1)


def fed_quote_text(raw):
    """清洗金十表态原文：去掉新闻导语、机构抬头与引语引导，只留观点本身。"""
    text = (raw or "").strip()
    # 【标题】正文形式：方括号内本身就是提炼后的要点，直接采用。
    bracket = re.match(r"^【([^】]{6,80})】", text)
    if bracket:
        text = bracket.group(1).strip()
    text = re.sub(r"^金十数据\d{1,2}月\d{1,2}日讯[，,]\s*", "", text)
    text = re.sub(r"^美联储[^：:]{0,12}[：:]\s*", "", text)
    text = re.sub(r"^[^。；]{0,10}(?:表示|指出|称|认为)[：:]\s*", "", text)
    text = re.sub(r"^[“\"「]|[”\"」]$", "", text.strip())
    # 只保留第一句完整表述，避免长文与截断。
    parts = re.split(r"(?<=[。！？；])", text)
    text = "".join(parts[:2]).strip() if parts else text
    text = re.sub(r"[，、]\s*$", "", text)
    return text.rstrip("。；，、 ")


def fed_change_text(sources):
    """最新变化：票委表态整体倾向 + 最近两位发言人的最新表态（节选）。"""
    jin10 = fed_json(sources["jin10"])
    keywords = ("通胀", "就业", "利率", "加息", "降息", "经济", "政策", "金融条件", "缩表", "资产负债表")
    latest = []
    for item in sorted(jin10.get("fedspeak", []), key=lambda x: x.get("time", ""), reverse=True):
        if item.get("who") in [x["who"] for x in latest]:
            continue
        text = fed_quote_text(item.get("text", ""))
        if len(text) < 8 or not any(word in text for word in keywords):
            continue
        latest.append({"who": item["who"], "text": text})
        if len(latest) == 2:
            break
    if not latest:
        return "票委表态继续偏鹰。"
    quotes = "；".join("%s「%s」" % (x["who"], x["text"]) for x in latest)
    return "票委表态继续偏鹰；最新表态——%s。" % quotes


def fed_conclusion(sources):
    """核心结论与最新变化：数字全部取自当前数据，不写死。"""
    cme = fed_json(sources["cme"])
    fed = fed_json(sources["fed"])
    jin10 = fed_json(sources["jin10"])
    cards = fed_verdict(sources["index"])
    cum = cme["cum"]
    peak_bp, end_bp = max(cum), cum[-1]
    dot_card, taylor_card, diff_card, claims_card = cards[1], cards[2], cards[3], cards[4]
    fair = re.search(r"合理利率\s*([\d.]+)%", taylor_card["note"])
    fair = fair.group(1) if fair else "—"
    upper = fed.get("snapshot", {}).get("DFEDTARU", {}).get("value", "—")
    claims_pairs = [(d, m / 10000.0) for d, m in zip(fed["claims"]["date"], fed["claims"]["ma"]) if m is not None]
    claims_ma = claims_pairs[-1][1]
    return ('<div class="fed-conclusion">'
            '<b>核心结论：</b>市场与联储对“终点在哪”给出不同答案——CME 定价 2027 年峰值 +%.1fbp 后回落至 +%.1fbp'
            '（已在定价下半年降息），点阵图 2027 年 %s%s 且 2028 年才降息，泰勒规则基准 %s%s（合理利率 %s%% vs 当前上沿 %s%%）；'
            '通胀扩散指数 %s%% 与初请四周均值 %.1f 万说明就业不构成制约，通胀才是主要矛盾。'
            '<br><b>最新变化：</b>' + fed_change_text(sources) + '</div>'
            ) % (peak_bp, end_bp, dot_card["value"], dot_card["unit"], taylor_card["value"], taylor_card["unit"],
                 fair, upper, diff_card["value"], claims_ma)


def fed_memtab_patch(app_js):
    """把票委矩阵拆成现任票委与非票委两张表（源站脚本里这段代码重复出现两次，需全部处理）。"""
    head_marker = "var mh='<thead>"
    tail_marker = "document.getElementById('memtab').innerHTML=mh;"
    block = """var VOTERS=(window.JIN10&&window.JIN10.voters2026)||[];
function memRows(list){var h='';list.forEach(function(m){
  var isOut=['哈马克','卡什卡里','洛根','保尔森'].indexOf(m.n)>=0;
  h+='<tr'+(isOut?' class="out"':'')+'><td class="nm"><b>'+m.n+'</b><span class="mini">'+m.r+'</span></td>';
  m.s.forEach(function(v){h+='<td><span class="cell '+cls(v)+'">'+(v===null?'·':v)+'</span></td>';});
  h+='<td class="say">'+m.say+'</td></tr>';});return h;}
function memHead(first){var h='<thead><tr><th class="nm">'+first+'</th>';
  PERIODS.forEach(function(p){h+='<th>'+p+'</th>';});
  return h+'<th style="text-align:left;padding-left:9px;min-width:210px">最新观点</th></tr></thead><tbody>';}
var mh=memHead('票委')+memRows(MEM.filter(function(m){return VOTERS.indexOf(m.n)>=0;}))+'</tbody>';
document.getElementById('memtab').innerHTML=mh;
var el2=document.getElementById('memtab2');
if(el2){el2.innerHTML=memHead('非票委 / 2027 轮值')+memRows(MEM.filter(function(m){return VOTERS.indexOf(m.n)<0;}))+'</tbody>';}"""
    count = 0
    while head_marker in app_js and tail_marker in app_js:
        start = app_js.index(head_marker)
        end = app_js.index(tail_marker, start) + len(tail_marker)
        app_js = app_js[:start] + (block if count == 0 else "") + app_js[end:]
        count += 1
    return app_js


def build_fed(sources):
    index_html = sources["index"]
    body = index_html[index_html.index("<body"):index_html.index("</body>")]
    start = body.index('<nav class="toc">')
    end = body.index('<script src="echarts.min.js">')
    content = balance_divs(body[start:end].rstrip())
    # 去掉原始抓取表（票委逐条表态 + 实时报价），只保留「今日聚焦 / 精编要点 / 归档」等摘要式内容。
    content = re.sub(r'<div class="pn mt">\s*<div class="pt">实时票委表态（金十数据自动抓取）</div>.*?'
                     r'<div id="live-fedspeak"></div>\s*</div>', "", content, flags=re.S)
    # 「今日」标签必须与数据日期一致：数据不是今天时，去掉「今日」字样。
    now = datetime.now(BJT)
    today_md = "%d/%d" % (now.month, now.day)
    jin = fed_json(sources["jin10"])
    days = [x["time"][5:10].replace("-", "/") for x in jin.get("fedspeak", []) if x.get("time")]
    latest_day = max(days) if days else None
    if latest_day and latest_day != today_md:
        content = content.replace("今日票委聚焦（自动更新）",
                                  "最新票委聚焦（数据至 %s）" % latest_day, 1)
    content = re.sub(r"今日\((\d{1,2}/\d{1,2})\)",
                     lambda m: ("今日(%s)" % m.group(1)) if m.group(1) == today_md else m.group(1),
                     content)
    # 票委矩阵拆成「现任 12 位投票委员」与「非票委 / 2027 轮值」两张表。
    content = content.replace('<div class="tw"><table class="memtab" id="memtab"></table></div>',
                              '<div class="tw"><table class="memtab" id="memtab"></table></div>'
                              '<div class="pt" style="margin-top:16px">非票委与 2027 年轮值委员（不参与本次投票）</div>'
                              '<div class="tw"><table class="memtab" id="memtab2"></table></div>', 1)
    content = content.replace("<span class=\"sub\">现任投票委员 + 2027年换届委员</span>",
                              "<span class=\"sub\">现任 12 位投票委员</span>", 1)
    # 核心结论与最新变化（由数据生成）。
    content = content.replace("<!-- ================= 一、市场预期",
                              fed_conclusion(sources) + "\n<!-- ================= 一、市场预期", 1)
    app_js = sources["app"]
    marker = "/* ===== 2.4 实时票委表态"
    if marker in app_js:
        head = app_js.index(marker)
        start = app_js.index("(function(){", head)
        guard = app_js.index("getElementById('live-fedspeak')", start)
        tail = app_js.index("})();", guard) + len("})();")
        # 只移除填充原始表的 IIFE，保留其上方的 JIN_HEAD / JIN_BODY / JIN_DUP 等清洗函数（供聚焦与归档块使用）。
        app_js = app_js[:start] + app_js[tail:]
        app_js = re.sub(r"/\* =+ 2\.4 实时票委表态[^=]*=+ \*/", "", app_js)
    # 图表字号整体放大，提升可读性。
    app_js = re.sub(r"fontSize:([\d.]+)",
                    lambda m: "fontSize:%g" % (float(m.group(1)) + 1.5 if float(m.group(1)) < 12
                                               else float(m.group(1)) + 1), app_js)
    app_js = fed_memtab_patch(app_js)
    # CME 概率热力图纵轴改为自上而下按时间排列（1 月在最上），与下方逐次会议读数表一致。
    heat = "mk('c_cme'"
    if heat in app_js:
        head = app_js.index(heat)
        tail = app_js.index("mk('c_cumpath'", head)
        block = app_js[head:tail].replace("yAxis:{type:'category',data:C.meetings,",
                                          "yAxis:{type:'category',inverse:true,data:C.meetings,", 1)
        app_js = app_js[:head] + block + app_js[tail:]
    # 泰勒缺口图：ECharts 的 label.position 不支持函数，源站写法会退化为 inside，
    # 导致数值标签与同色柱体重叠看不清；改为逐数据项指定 position。
    dyn = "mk('c_dyn'"
    if dyn in app_js:
        head = app_js.index(dyn)
        tail = app_js.index("mk('c_spread'", head)
        block = app_js[head:tail]
        block = block.replace("borderRadius:d.gap>0?[0,3,3,0]:[3,0,0,3]}};}),",
                              "borderRadius:d.gap>0?[0,3,3,0]:[3,0,0,3]},"
                              "label:{position:d.gap>0?'right':'left'}};}),", 1)
        block = block.replace("label:{show:true,position:function(p){return p.value>=0?'right':'left';},fontSize:11",
                              "label:{show:true,position:'right',fontSize:11", 1)
        app_js = app_js[:head] + block + app_js[tail:]
    stamp = re.search(r'政策利率\s*<b>([^<]+)</b>\s*·\s*([^<]+)<br>\s*([^<]+)', body)
    chips = []
    if stamp:
        chips.append("政策利率 " + stamp.group(1).strip())
        chips.append(stamp.group(3).strip().split("·")[0].strip())
    chips.append("CME · 点阵图 · 泰勒规则 · 初请")
    title = "美联储跟踪｜政策利率与加息指引"
    desc = "CME 利率期货与机构定价、美债定价，以及点阵图、泰勒规则、初请与扩散指数、票委态度。"
    auto = ('<div class="fy-auto-note"><span><i></i>数据来源 FYFEDWATCH；CME 期货为人工录入，'
            '点阵图与泰勒规则为最近一次 SEP 与模型口径。</span></div>')
    text = ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>' + title + "</title>"
            + "<style>" + fed_css(sources["css"]) + "</style></head><body>"
            + '<div class="fy-fed-src">' + content + "</div>"
            + '<script src="assets/echarts.min.js"></script>'
            + "<script>" + sources["cme"] + "</script>"
            + "<script>" + sources["fed"] + "</script>"
            + "<script>" + sources["jin10"] + "</script>"
            + "<script>" + app_js + "</script>"
            + "</body></html>")
    intro = header("fed", title, desc, chips, "")
    text = re.sub(r"<body>", '<body class="fy-fed-page">' + intro + auto, text, count=1)
    return finish_page(text, title + "｜FYWATCH")


def manager_data(source):
    data = json.loads(source)
    if not data.get("managers"):
        raise ValueError("基金经理观点为空")
    return data


MANAGER_SCRIPT = """
(function(){
  var rows=document.querySelectorAll('.mgr-row');
  var drawer=document.getElementById('mgr-drawer');
  var mask=document.getElementById('mgr-mask');
  var body=document.getElementById('mgr-drawer-body');
  var title=document.getElementById('mgr-drawer-title');
  var meta=document.getElementById('mgr-drawer-meta');
  var count=document.getElementById('mgr-count');
  function open(row){
    rows.forEach(function(r){r.classList.remove('active');});
    row.classList.add('active');
    title.textContent=row.getAttribute('data-name')+'｜'+row.getAttribute('data-company');
    meta.innerHTML='';
    [['机构',row.getAttribute('data-org')],['策略',row.getAttribute('data-strategy')],['赛道',row.getAttribute('data-sector')],
     ['产品',row.getAttribute('data-products')],['调研日期',row.getAttribute('data-date')||'—']]
      .forEach(function(p){var s=document.createElement('span');s.className='mgr-drawer-chip';
        s.textContent=p[0]+'：'+p[1];meta.appendChild(s);});
    body.innerHTML=row.getAttribute('data-body');
    body.scrollTop=0;
    drawer.classList.add('open');mask.classList.add('open');
    document.body.style.overflow='hidden';
  }
  function close(){
    drawer.classList.remove('open');mask.classList.remove('open');
    document.body.style.overflow='';
    rows.forEach(function(r){r.classList.remove('active');});
  }
  rows.forEach(function(r){r.addEventListener('click',function(){open(r);});});
  mask.addEventListener('click',close);
  var btn=document.getElementById('mgr-drawer-close');
  if(btn)btn.addEventListener('click',close);
  document.addEventListener('keydown',function(e){if(e.key==='Escape')close();});
  document.querySelectorAll('.mgr-jump').forEach(function(btn){
    btn.addEventListener('click',function(ev){
      ev.stopPropagation();
      var name=btn.getAttribute('data-mgr-name');
      var row=Array.prototype.find.call(rows,function(r){return r.getAttribute('data-name')===name;});
      if(!row)return;
      if(row.hidden){
        document.querySelectorAll('[data-mgr-key]').forEach(function(x){x.classList.remove('on');});
        document.querySelectorAll('[data-mgr-filter="all"]').forEach(function(x){x.classList.add('on');});
        rows.forEach(function(r){r.hidden=false;});
        if(count)count.textContent=rows.length;
      }
      open(row);
    });
  });
  var groups=document.querySelectorAll('[data-mgr-filter]');
  groups.forEach(function(btn){
    btn.addEventListener('click',function(){
      var key=btn.getAttribute('data-mgr-key');
      var val=btn.getAttribute('data-mgr-filter');
      document.querySelectorAll('[data-mgr-key="'+key+'"]').forEach(function(x){x.classList.remove('on');});
      btn.classList.add('on');
      var shown=0;
      rows.forEach(function(r){
        var hit=(val==='all')||r.getAttribute('data-'+key)===val;
        r.hidden=!hit;if(hit)shown++;
      });
      if(count)count.textContent=shown;
    });
  });
})();
"""


def manager_summary_html(summary):
    """页面顶部「重点关注 + 热点话题」总览，管理人标签可点击直达对应纪要。"""
    def chips(items):
        out = []
        for item in items:
            out.append('<li><span class="mgr-sum-text">%s</span>'
                       '<button class="mgr-jump" data-mgr-name="%s">%s</button></li>'
                       % (html.escape(item["text"]), html.escape(item["manager"]), html.escape(item["label"])))
        return "".join(out)

    focus = "".join(
        '<article class="mgr-focus-card"><h3>%s</h3><ul class="mgr-sum-list">%s</ul></article>'
        % (html.escape(block["title"]), chips(block["items"]))
        for block in summary.get("focus", []))
    topics = "".join(
        '<article class="mgr-topic"><div class="mgr-topic-head"><span class="mgr-topic-no">%02d</span>'
        '<h3>%s</h3>%s</div>'
        '<p class="mgr-topic-lead">%s%s</p><ul class="mgr-sum-list">%s</ul></article>'
        % (index, html.escape(topic["title"]),
           '<span class="mgr-topic-tag">%s</span>' % html.escape(topic["tag"]) if topic.get("tag") else "",
           html.escape(topic.get("short", "")), html.escape(topic.get("long", "")),
           chips(topic["items"]))
        for index, topic in enumerate(summary.get("topics", []), 1))
    return ('<section class="mgr-summary">'
            '<div class="mgr-summary-note"><b>阅读说明：</b>%s</div>'
            '<div class="mgr-summary-block"><div class="mgr-summary-title">'
            '<span class="mgr-summary-kicker">OVERVIEW</span><h2>重点关注</h2>'
            '<p>按投资主线归纳，括号内为观点来源；点击标签可直达该管理人完整纪要。</p></div>'
            '<div class="mgr-focus-grid">%s</div></div>'
            '<div class="mgr-summary-block"><div class="mgr-summary-title">'
            '<span class="mgr-summary-kicker">HOT TOPICS</span><h2>热点话题</h2>'
            '<p>按议题归集买方观点，便于快速定位分歧与共识。</p></div>'
            '<div class="mgr-topic-list">%s</div></div>'
            '</section>' % (html.escape(summary.get("scope", "")), focus, topics))


def build_manager(data, summary=None):
    # 按调研日期由近到远排序；未标注日期的排在最后。
    data = dict(data)
    data["managers"] = sorted(data["managers"],
                              key=lambda item: (item["date"] or "", item["name"]), reverse=True)
    rows = []
    for item in data["managers"]:
        views = "".join("<li>%s</li>" % html.escape(v) for v in item["views"])
        parts = []
        for para in item["body"]:
            if para.startswith("## "):
                head = para[3:]
                major = re.match(r"^[一二三四五六七八九十]+、", head)
                parts.append('<h3 class="%s">%s</h3>'
                             % ("major" if major else "minor", html.escape(head)))
            else:
                parts.append("<p>%s</p>" % html.escape(para))
        body_html = "".join(parts)
        org = item.get("org", "公募")
        rows.append(
            '<tr class="mgr-row" data-name="%s" data-company="%s" data-org="%s" data-strategy="%s" data-sector="%s"'
            ' data-products="%s" data-date="%s" data-body="%s">'
            '<td class="mgr-name"><b>%s</b><span>%s</span></td>'
            '<td class="mgr-company">%s<span class="mgr-org %s">%s</span></td>'
            '<td class="mgr-strategy"><span class="mgr-tag">%s</span></td>'
            '<td class="mgr-sector"><span class="mgr-tag soft">%s</span></td>'
            '<td class="mgr-views"><ul>%s</ul></td>'
            '<td class="mgr-date">%s</td>'
            '<td class="mgr-go"><span>查看纪要</span></td></tr>'
            % (html.escape(item["name"]), html.escape(item["company"]), html.escape(org),
               html.escape(item["strategy"]), html.escape(item["sector"]),
               html.escape(item["products"]), html.escape(item["date"] or "—"),
               html.escape(body_html, quote=True),
               html.escape(item["name"]), html.escape(item["title"]),
               html.escape(item["company"]), "private" if org == "私募" else "public", html.escape(org),
               html.escape(item["strategy"]), html.escape(item["sector"]),
               views, html.escape(item["date"] or "—")))

    def filters(key, values, label):
        buttons = ['<button class="mgr-filter on" data-mgr-key="%s" data-mgr-filter="all">全部</button>' % key]
        for value in values:
            buttons.append('<button class="mgr-filter" data-mgr-key="%s" data-mgr-filter="%s">%s</button>'
                           % (key, html.escape(value), html.escape(value)))
        return '<div class="mgr-filter-group"><span class="mgr-filter-label">%s</span>%s</div>' % (label, "".join(buttons))

    strategies, orgs = [], []
    counts = {}
    for item in data["managers"]:
        if item["strategy"] not in strategies:
            strategies.append(item["strategy"])
        counts[item["sector"]] = counts.get(item["sector"], 0) + 1
        org = item.get("org", "公募")
        if org not in orgs:
            orgs.append(org)
    # 赛道按样本数从多到少排列，样本数相同按名称，保证筛选条稳定且高频赛道在前。
    sectors = sorted(counts, key=lambda x: (-counts[x], x))

    total = len(data["managers"])
    title = "基金经理观点｜调研纪要汇总"
    desc = "按机构类型、策略类型与赛道归类基金经理观点，点击任一行查看完整调研纪要。"
    latest_date = max((x["date"] for x in data["managers"] if x.get("date")), default="")
    chips = ["%d 份纪要" % total, "公募 %d · 私募 %d" % (
        sum(1 for x in data["managers"] if x.get("org", "公募") == "公募"),
        sum(1 for x in data["managers"] if x.get("org") == "私募")),
        "%d 类策略" % len(strategies), "最新调研 " + (latest_date or data["asof"])]
    auto = ('<div class="fy-auto-note"><span><i></i>纪要由人工整理录入，观点为摘录，'
            '点击行可查看完整纪要原文；仅供研究参考，不构成投资建议。</span></div>')
    body = ('<div class="mgr-wrap">' + (manager_summary_html(summary) if summary else "") +
            '<div class="mgr-toolbar">%s%s%s<div class="mgr-count">当前显示 <b id="mgr-count">%d</b> 份</div></div>'
            '<div class="mgr-table-wrap"><table class="mgr-table"><thead><tr>'
            '<th>基金经理</th><th>公司</th><th>策略类型</th><th>赛道</th><th>核心观点</th><th>调研日期</th><th></th>'
            '</tr></thead><tbody>%s</tbody></table></div>'
            '<div class="mgr-source">%s</div></div>'
            '<div class="mgr-mask" id="mgr-mask"></div>'
            '<aside class="mgr-drawer" id="mgr-drawer" aria-label="完整纪要">'
            '<div class="mgr-drawer-head"><div><h2 id="mgr-drawer-title">—</h2>'
            '<div class="mgr-drawer-meta" id="mgr-drawer-meta"></div></div>'
            '<button class="mgr-drawer-close" id="mgr-drawer-close" aria-label="关闭">×</button></div>'
            '<div class="mgr-drawer-body" id="mgr-drawer-body"></div></aside>'
            % (filters("org", orgs, "机构类型"), filters("strategy", strategies, "策略类型"),
               filters("sector", sectors, "赛道"),
               total, "".join(rows), html.escape(data.get("note", ""))))
    text = ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>' + title
            + "</title></head><body>" + body + "<script>" + MANAGER_SCRIPT + "</script></body></html>")
    intro = header("manager", title, desc, chips, "")
    text = re.sub(r"<body>", '<body class="fy-source-page fy-manager-page">' + intro + auto, text, count=1)
    return finish_page(text, title + "｜FYWATCH")


def insight_data(source):
    data = json.loads(source)
    if not data.get("items"):
        raise ValueError("本周解读观点为空")
    return data


def build_insight(data):
    cards = []
    for index, item in enumerate(data["items"], 1):
        kpis = "".join('<div class="insight-kpi"><div class="v">%s</div><div class="l">%s</div></div>'
                       % (html.escape(k["v"]), html.escape(k["l"])) for k in item.get("kpis", []))
        if item.get("groups"):
            points = "".join('<p class="insight-para">%s</p>' % html.escape("".join(group))
                             for group in item["groups"])
        else:
            points = '<ul class="insight-points">%s</ul>' % "".join(
                "<li>%s</li>" % html.escape(x) for x in item.get("points", []))
        cards.append('<article class="insight-card"><div class="insight-head"><span class="no">%02d</span>'
                     '<h2>%s</h2><span class="tag">%s</span></div>'
                     '<div class="insight-kpi-row">%s</div>%s</article>'
                     % (index, html.escape(item["title"]), html.escape(item.get("tag", "")),
                        kpis, points))
    appendix = "".join('<div class="insight-appendix-item"><h3>%s</h3><ul class="insight-points">%s</ul></div>'
                       % (html.escape(block["title"]),
                          "".join("<li>%s</li>" % html.escape(x) for x in block.get("points", [])))
                       for block in data.get("appendix", []))
    tags = []
    for item in data["items"]:
        if item.get("tag") and item["tag"] not in tags:
            tags.append(item["tag"])
    title = "本周解读｜资金面观点"
    desc = "从仓位分位、主动变化与拥挤度出发，拆解科技抱团、政策底、增量资金、外部利率约束与内需外需的结构性机会。"
    chips = [data["asof"] + " 数据截止", "%d 条观点" % len(data["items"]), " · ".join(tags)]
    actions = ""
    auto = ('<div class="fy-auto-note"><span><i></i>周频更新；观点来自当周资金点评，数据截止 '
            + html.escape(data["asof"]) + "。</span></div>")
    body = ('<div class="insight-wrap"><div class="insight-list">' + "".join(cards) + "</div>"
            + ('<section class="insight-appendix"><h2>附录</h2>' + appendix + "</section>" if appendix else "")
            + '<div class="insight-source">' + html.escape(data.get("source", "")) + "</div></div>")
    text = ('<!DOCTYPE html><html lang="zh-CN"><head><meta charset="utf-8"><title>' + title
            + "</title></head><body>" + body + "</body></html>")
    intro = header("insight", title, desc, chips, actions)
    text = re.sub(r"<body>", '<body class="fy-source-page fy-insight-page">' + intro + auto, text, count=1)
    return finish_page(text, title + "｜FYWATCH")


def build_summary(national, margin_data, fund, unlock_source, industry_source, insight, fed):
    nc = json_after(national, "var NC = ")
    group_returns = {g["label"]: g["pnl_pct"] for g in nc["grp"]}
    groups = json_after(national, "var HJ_GROUPS = ")
    # 融资净买入：NB_* 历史序列为 iFinD EDB 口径；上游 EDB 额度耗尽后 KPI 改用橘子口径，
    # 因此优先取上游 KPI 里的最新净买入，取不到时回退到 NB_VAL 末值。
    margin_net_buy = json_after(national, "var NB_VAL = ")[-1]
    nb_last = json_after(national, "var NB_DATES = ")[-1]
    net_buy_date = nb_last if len(nb_last) == 10 else "%s-%s" % (nc["dates"][-1][:4], nb_last)
    kpi_net = re.search(r"(\d{2}-\d{2})\s*橘\s*融资净买入\s*<span class=\"\w+\">([+-]?[\d.]+)亿</span>", national)
    if kpi_net:
        net_buy_date = "%s-%s" % (nc["dates"][-1][:4], kpi_net.group(1))
        margin_net_buy = float(kpi_net.group(2))
    margin = json_after(margin_data, "var DATA = ")
    # 两融模块自带净买入口径（mnb_last/mnb_date）；当其日期不早于 NB/橘 KPI 推导日期时，
    # 以两融模块自身数值为准，保证总览结论与两融页面的同一指标同值。
    m_kpi = margin["kpi"]
    if m_kpi.get("mnb_date") and m_kpi["mnb_date"] >= net_buy_date:
        net_buy_date = m_kpi["mnb_date"]
        margin_net_buy = m_kpi.get("mnb_last") if m_kpi.get("mnb_last") is not None else margin_net_buy
    cohort = fund["cohort"]
    active_desc = sorted((x for x in fund["weekly"] if x.get("week_active") is not None and x["week_active"] > 0),
                         key=lambda x: x["week_active"], reverse=True)
    active_asc = sorted((x for x in fund["weekly"] if x.get("week_active") is not None and x["week_active"] < 0),
                        key=lambda x: x["week_active"])
    unlock = json_after(unlock_source, "const D =")
    unlock_hk = json_after(unlock_source, "const HK =")
    # 总览"下一笔"：优先按名称固定展示（日期与金额取自数据），其次回退到未来最近的 ≥100 亿元解禁。
    today = datetime.now(timezone(timedelta(hours=8))).date().isoformat()
    next_unlock = pinned_unlock(unlock, UNLOCK_NEXT_PIN, today)
    if next_unlock is None:
        cutoff_year, cutoff_month = int(unlock["cutoff"][:4]), int(unlock["cutoff"][5:7])
        candidates = []
        for key in ("dec_daily", "jan_daily"):
            base_year = cutoff_year if (key == "dec_daily" or cutoff_month == 1) else cutoff_year + 1
            for row in unlock.get(key, []):
                date = "%s-%s" % (base_year, row[0])
                if date >= today and row[1] >= 100:
                    candidates.append({"name": row[2], "date": date, "amount": row[1]})
        if candidates:
            next_unlock = min(candidates, key=lambda r: (r["date"], -r["amount"]))
        else:
            upcoming = [x for x in unlock["top"] if x[0] >= today and x[7] >= 100]
            row = min(upcoming, key=lambda r: (r[0], -r[7])) if upcoming else None
            next_unlock = ({"name": row[5], "date": row[0], "amount": row[7]} if row else None)
    industry = industry_data(industry_source)
    l1_ranked = sorted((x for x in industry["industries"] if x["level"] == "L1"),
                       key=lambda x: x["totalScore"], reverse=True)
    insight_tags = []
    for item in insight["items"]:
        if item.get("tag") and item["tag"] not in insight_tags:
            insight_tags.append(item["tag"])
    estimate = margin.get("estimate") or {}
    week_net = round(sum(g["week"] for g in groups), 2)
    top_group = max(groups, key=lambda g: g["week"])
    national_conclusion = ("最新变化：%s 汇金系净买入 %.1f 亿（本周累计 %.1f 亿），%s单周 %+.1f 亿领跑；持仓浮亏 %.1f 亿（%.2f%%）"
                           % (nc["dates"][-1][5:], nc["daily_net"][-1], week_net, top_group["name"],
                              top_group["week"], nc["cum_pnl"][-1], nc["r"][-1]))
    margin_conclusion = ("最新变化：%s 官方维保 %.2f%%、两融余额 %.2f 亿；%s 融资净买入 %+.1f 亿"
                         % (margin["kpi"]["official_date"][5:], margin["kpi"]["wb"],
                            margin["kpi"].get("bal_yi") or 0, net_buy_date[5:], margin_net_buy))
    buy_names = "、".join(x["name"] for x in active_desc[:2]) or "—"
    sell_names = "、".join(x["name"] for x in active_asc[:2]) or "—"
    fund_conclusion = ("最新变化：电子+通信仓位 %.2f%%（周环比 %+.2fpct，主动 %+.2fpct）；加仓 %s，减仓 %s"
                       % (fund["summary"]["ec_current"], fund["summary"]["ec_week_total"],
                          fund["summary"]["ec_week_active"], buy_names, sell_names))
    if next_unlock:
        unlock_conclusion = ("最新变化：%s 双创合计 %.2f 亿、12 月 %.2f 亿 / %d 笔；下一笔 %s %s（%.1f 亿）"
                             % (unlock["cutoff"][5:], unlock["total"], unlock["dec_total"], unlock["dec_cnt"],
                                next_unlock["name"], next_unlock["date"][5:], next_unlock["amount"]))
    else:
        unlock_conclusion = "最新变化：%s 双创合计 %.2f 亿、12 月 %.2f 亿 / %d 笔" % (
            unlock["cutoff"][5:], unlock["total"], unlock["dec_total"], unlock["dec_cnt"])
    industry_conclusion = ("最新变化：推荐 %s；规避 %s"
                           % ("、".join(x["name"] for x in l1_ranked[:3]),
                              "、".join(x["name"] for x in reversed(l1_ranked[-2:]))))
    summary = {
        "generated_at": datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S"),
        "national": {"date": nc["dates"][-1], "pnl_yi": nc["cum_pnl"][-1], "return_pct": nc["r"][-1],
                     "daily_net": nc["daily_net"][-1], "week_net": round(sum(g["week"] for g in groups), 2),
                     "hs300_return_pct": group_returns.get("沪深300系"),
                     "star50_return_pct": group_returns.get("科创50系"),
                     "chinext_return_pct": group_returns.get("创业板系"),
                     "conclusion": national_conclusion},
        "margin": {"official_date": margin["kpi"]["official_date"], "official_wb": margin["kpi"]["wb"],
                   "balance_yi": margin["kpi"].get("bal_yi"), "estimate_wb": estimate.get("wb_main"),
                   "estimate_delta": estimate.get("dwb_main"), "estimate_at": estimate.get("fetched_at"),
                   "net_buy_date": net_buy_date, "net_buy_yi": margin_net_buy,
                   "conclusion": margin_conclusion},
        "fund": {"date": fund["summary"]["latest_date"], "ec_current": fund["summary"]["ec_current"],
                 "ec_week_total": fund["summary"]["ec_week_total"], "ec_week_active": fund["summary"]["ec_week_active"],
                 "cohort_ec_current": round(sum(cohort["indCur"][:2]), 2),
                 "active_buy_top3": [{"name": x["name"], "value": x["week_active"]} for x in active_desc[:3]],
                 "active_sell_top3": [{"name": x["name"], "value": x["week_active"]} for x in active_asc[:3]],
                 "conclusion": fund_conclusion},
        "unlock": {"date": unlock["cutoff"], "dec_total": unlock["dec_total"], "dec_cnt": unlock["dec_cnt"],
                   "total": unlock["total"], "hk_dec_total": unlock_hk["dec_total"], "hk_total": unlock_hk["total"],
                   "events": unlock["events"], "history_n": 70,
                   "next_name": next_unlock["name"] if next_unlock else None,
                   "next_amount": next_unlock["amount"] if next_unlock else None,
                   "next_date": next_unlock["date"] if next_unlock else None,
                   "conclusion": unlock_conclusion},
        "industry": {"date": industry["asof"], "stocks": sum(not x.get("recentIPO") for x in industry["stocks"]),
                     "stocks_total": len(industry["stocks"]),
                     "l1": sum(x["level"] == "L1" for x in industry["industries"]),
                     "l2": sum(x["level"] == "L2" for x in industry["industries"]), "dimensions": 5,
                     "leader_name": l1_ranked[0]["name"], "leader_score": l1_ranked[0]["totalScore"],
                     "recommend_top5": [{"name": x["name"], "value": x["totalScore"]} for x in l1_ranked[:5]],
                     "avoid_top5": [{"name": x["name"], "value": x["totalScore"]} for x in reversed(l1_ranked[-5:])],
                     "conclusion": industry_conclusion},
        "insight": {"date": insight["asof"], "count": len(insight["items"]),
                    "headline": insight.get("headline", ""), "tags": insight_tags},
        "fed": fed
    }
    write(ROOT / "data/summary.json", json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    summary_js = "window.FY_SUMMARY = " + json.dumps(summary, ensure_ascii=False, separators=(",", ":")) + ";"
    write(ROOT / "data/summary.js", summary_js + "\n")
    index_path = ROOT / "index.html"
    index_text = read(index_path)
    index_text = re.sub(r'<script id="summaryData">.*?</script>',
                        '<script id="summaryData">' + summary_js + '</script>', index_text, count=1, flags=re.S)
    # 数据脚本加版本号，避免浏览器沿用旧缓存（例如份额快照停留在上一个交易日）。
    stamp = summary["generated_at"].replace("-", "").replace(":", "").replace(" ", "")
    for name in ("margin", "national_live"):
        index_text = re.sub(r'<script src="data/%s\.js(?:\?v=[^"]*)?"></script>' % name,
                            '<script src="data/%s.js?v=%s"></script>' % (name, stamp),
                            index_text, count=1)
    index_text = stamp_assets(index_text, stamp)
    if 'assets/protect.js' not in index_text:
        index_text = index_text.replace(
            '</head>',
            '<meta name="robots" content="noindex,nofollow,noarchive,nosnippet">'
            '<script src="assets/protect.js"></script></head>', 1)
    # 全部注入完成后再统一加 defer（此时标签可能已带 ?v= 版本号）。
    for name in ("protect.js", "site.js"):
        index_text = re.sub(r'<script src="(assets/%s(?:\?v=[^"]*)?)"' % re.escape(name),
                            r'<script defer src="\1"', index_text)
    write(index_path, index_text)
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--national-source")
    parser.add_argument("--margin-repo")
    parser.add_argument("--fund-source")
    parser.add_argument("--unlock-source")
    parser.add_argument("--industry-source")
    parser.add_argument("--insight-source")
    parser.add_argument("--manager-source")
    parser.add_argument("--fetch", action="store_true")
    args = parser.parse_args()

    if args.fetch or not args.national_source:
        try:
            national = fetch(NATIONAL_URL).decode("utf-8").replace("\r\n", "\n")
        except Exception as exc:
            print(f"[warn] 国家队上游读取失败，使用最近缓存：{exc}")
            national = read(ROOT / "sources/national_template.html")
    else:
        national = read(args.national_source)
    national = sanitize_sources(national)
    national = apply_national_compliance(national)
    write(ROOT / "sources/national_template.html", protect_cached_source(national))

    margin_repo = Path(args.margin_repo) if args.margin_repo else None
    if margin_repo:
        margin_template = read(margin_repo / "index.html")
        shutil.copyfile(margin_repo / "data.js", ROOT / "data/margin.js")
        shutil.copyfile(margin_repo / "echarts.min.js", ROOT / "assets/echarts.min.js")
    else:
        if args.fetch:
            try:
                margin_template = fetch(MARGIN_URL).decode("utf-8").replace("\r\n", "\n")
            except Exception as exc:
                print(f"[warn] 两融模板读取失败，使用最近缓存：{exc}")
                margin_template = read(ROOT / "sources/margin_template.html")
        else:
            margin_template = read(ROOT / "sources/margin_template.html")
    margin_template = sanitize_sources(margin_template)
    if not (ROOT / "assets/echarts.min.js").exists():
        write(ROOT / "assets/echarts.min.js", fetch(ECHARTS_URL).decode("utf-8"))

    fund_path = Path(args.fund_source) if args.fund_source else ROOT / "sources/fund_weekly.html"
    if fund_path.resolve() != (ROOT / "sources/fund_weekly.html").resolve():
        shutil.copyfile(fund_path, ROOT / "sources/fund_weekly.html")
        fund_path = ROOT / "sources/fund_weekly.html"
    fund_source = sanitize_sources(read(fund_path))
    write(ROOT / "sources/fund_weekly.html", protect_cached_source(fund_source))

    if args.unlock_source:
        unlock_source = read(args.unlock_source)
    elif args.fetch:
        try:
            unlock_source = fetch(UNLOCK_URL).decode("utf-8").replace("\r\n", "\n")
        except Exception as exc:
            print(f"[warn] 解禁上游读取失败，使用最近缓存：{exc}")
            unlock_source = read(ROOT / "sources/unlock_template.html")
    else:
        unlock_source = read(ROOT / "sources/unlock_template.html")
    unlock_source = sanitize_sources(unlock_source)
    write(ROOT / "sources/unlock_template.html", protect_cached_source(unlock_source))

    if args.industry_source:
        industry_source = read(args.industry_source)
        source_name = Path(args.industry_source).name
        meta_path = ROOT / "sources/industry_meta.json"
        if source_name == "industry_template.html" and meta_path.exists():
            try:
                source_name = json.loads(read(meta_path)).get("filename") or source_name
            except (ValueError, TypeError):
                pass
        write(ROOT / "sources/industry_template.html", protect_cached_source(industry_source))
        write(meta_path, json.dumps({"asof": industry_data(industry_source)["asof"], "filename": source_name}, ensure_ascii=False, indent=2) + "\n")
    elif args.fetch:
        try:
            industry_source = fetch_industry_latest()
        except Exception as exc:
            print(f"[warn] 行业比较上游读取失败，使用最近缓存：{exc}")
            industry_source = read(ROOT / "sources/industry_template.html")
    else:
        industry_source = read(ROOT / "sources/industry_template.html")
    industry_source = sanitize_sources(industry_source)
    write(ROOT / "sources/industry_template.html", protect_cached_source(industry_source))

    # Keep a local template fallback for manual weekly-only rebuilds.
    write(ROOT / "sources/margin_template.html", protect_cached_source(margin_template))
    margin_data = sanitize_source_text(read(ROOT / "data/margin.js"))
    margin_data = replace_json_value(margin_data, '"sources":', [
        {"k": "官方值", "v": "T+1 发布，日频。"},
        {"k": "实时推算", "v": "盘中模型值，非官方发布值。"},
        {"k": "前瞻收益", "v": "信号触发后 20 / 60 个交易日中证全指收盘收益，未计分红与交易成本。"},
        {"k": "阈值", "v": "230 / 290 为经验阈值，需结合事件检验。"},
    ])
    write(ROOT / "data/margin.js", margin_data)
    fund_data = json_after(fund_source, "const D=")
    n_date = national_date(national)
    m_data = json_after(margin_data, "var DATA = ")
    m_date = m_data["kpi"]["official_date"]
    f_date = fund_data["summary"]["latest_date"]
    u_date = json_after(unlock_source, "const D =")["cutoff"]
    i_date = industry_data(industry_source)["asof"]

    write(ROOT / "national.html", build_national(national, "main", n_date))
    write(ROOT / "national-logic.html", build_national(national, "logic", n_date))
    write(ROOT / "margin.html", build_margin(margin_template, national, "main", m_date))
    write(ROOT / "margin-logic.html", build_margin(margin_template, national, "logic", m_date))
    write(ROOT / "fund.html", build_fund(fund_source, f_date, "main"))
    write(ROOT / "fund-logic.html", build_fund(fund_source, f_date, "logic"))
    write(ROOT / "unlock.html", build_unlock(unlock_source, u_date, "main"))
    write(ROOT / "unlock-logic.html", build_unlock(unlock_source, u_date, "logic"))
    write(ROOT / "industry.html", build_industry(industry_source, i_date, "main"))
    write(ROOT / "industry-logic.html", build_industry(industry_source, i_date, "logic"))

    fed_src = fed_sources()
    write(ROOT / "fed.html", build_fed(fed_src))
    fed = fed_summary(fed_src)

    manager_path = Path(args.manager_source) if args.manager_source else ROOT / "sources/manager_views.json"
    manager = manager_data(sanitize_sources(read(manager_path)))
    write(ROOT / "sources/manager_views.json", json.dumps(manager, ensure_ascii=False, indent=2) + "\n")
    summary_path = ROOT / "sources/manager_summary.json"
    manager_summary = json.loads(read(summary_path)) if summary_path.exists() else None
    if manager_summary:
        write(summary_path, json.dumps(manager_summary, ensure_ascii=False, indent=2) + "\n")
    write(ROOT / "manager.html", build_manager(manager, manager_summary))

    insight_path = Path(args.insight_source) if args.insight_source else ROOT / "sources/weekly_insight.json"
    insight = insight_data(sanitize_sources(read(insight_path)))
    write(ROOT / "sources/weekly_insight.json", json.dumps(insight, ensure_ascii=False, indent=2) + "\n")
    write(ROOT / "insight.html", build_insight(insight))

    summary = build_summary(national, margin_data, fund_data, unlock_source, industry_source, insight, fed)
    print(json.dumps({"status": "ok", "national": summary["national"]["date"],
                      "margin": summary["margin"]["official_date"], "fund": summary["fund"]["date"],
                      "unlock": summary["unlock"]["date"], "industry": summary["industry"]["date"],
                      "insight": summary["insight"]["date"],
                      "fed": summary["fed"]["date"],
                      "manager": len(manager["managers"])}, ensure_ascii=False))


if __name__ == "__main__":
    main()
