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
UNLOCK_URL = "https://unlock-pressure-dashboard.app.workbuddy.host/?sharecode=3SL7PWTC75&shareId=d2372b025cd8410d86ce050225840cec"
INDUSTRY_API = "https://api.github.com/repos/fc2755-coder/SWSMUindustryComparison/contents/docs"
BJT = timezone(timedelta(hours=8))
DISCLAIMER = '<footer class="fy-disclaimer"><strong>免责声明</strong>：以上内容基于公开数据和量化分析，仅供参考，不构成投资建议。市场有风险，投资需谨慎。任何投资决策应结合个人风险承受能力、资金状况和投资目标独立判断，必要时咨询持牌专业机构。过往表现不预示未来收益。</footer>'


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
    items = [("home", "index.html", "总览"), ("national", "national.html", "国家队"),
             ("margin", "margin.html", "两融"), ("fund", "fund.html", "公募基金"),
             ("industry", "industry.html", "行业比较"), ("unlock", "unlock.html", "解禁")]
    nav = "".join('<a%s href="%s">%s</a>' % (' class="active"' if key == active else "", url, label)
                  for key, url, label in items)
    chip_html = "".join('<span class="fy-chip%s">%s</span>' % (" live" if i == 0 else "", html.escape(x))
                        for i, x in enumerate(chips))
    return f'''<header class="fy-header"><div class="fy-header-inner">
<a class="fy-brand" href="index.html"><span class="fy-logo">FY</span><span class="fy-brand-text">FYWATCH<small>市场监控</small></span></a>
<nav class="fy-nav" aria-label="主导航">{nav}</nav>
<div class="fy-header-status"><i class="fy-status-dot"></i><span>盘中自动跟踪</span><span class="fy-clock" data-fy-clock>--:--:--</span></div>
</div></header>
<section class="fy-module-intro"><div class="fy-module-heading"><div class="fy-eyebrow">FYWATCH / MARKET MONITOR</div><h1>{title}</h1><p>{description}</p><div class="fy-chip-row">{chip_html}</div></div><div class="fy-module-actions">{actions}</div></section>'''


def assets_and_refresh(title):
    return ('<link rel="icon" href="assets/favicon.svg" type="image/svg+xml">'
            '<link rel="stylesheet" href="assets/site.css"><link rel="stylesheet" href="assets/modules.css">'
            '<title>' + html.escape(title) + '</title>')


def finish_page(body, title):
    body = re.sub(r"<title>.*?</title>", "", body, count=1, flags=re.S)
    body = body.replace("</head>", assets_and_refresh(title) + "\n</head>", 1)
    body = body.replace("</body>", DISCLAIMER + '<script src="assets/site.js"></script>\n</body>', 1)
    return body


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


def move_section_before(text, moving, target):
    start, end = section_span(text, moving)
    block = text[start:end]
    remaining = text[:start].rstrip() + "\n\n  " + text[end:].lstrip()
    target_start, _ = section_span(remaining, target)
    return remaining[:target_start].rstrip() + "\n\n  " + block + "\n\n  " + remaining[target_start:].lstrip()


def tag_national_logic(text):
    text = text.replace('<div class="panel-title" style="margin-top:16px;">行为分组：',
                        '<div class="panel-title fy-logic-only" style="margin-top:16px;">行为分组：', 1)
    text = text.replace('<div class="panel-title" style="margin-top:16px;">交叉验证：',
                        '<div class="panel-title fy-logic-only" style="margin-top:16px;">交叉验证：', 1)
    text = re.sub(r'(<div class="panel-title fy-logic-only"[^>]*>(?:行为分组|交叉验证)：.*?</div>\s*)<table>',
                  r'\1<table class="fy-logic-only">', text, flags=re.S)
    text = text.replace('<div class="note"><b>结论</b>', '<div class="note fy-logic-only"><b>结论</b>', 1)
    return text


def national_date(text):
    match = re.search(r"数据截至\s*(\d{4}-\d{2}-\d{2})", text)
    if match:
        return match.group(1)
    nc = json_after(text, "var NC = ")
    return nc["dates"][-1]


def build_national(source, mode, date):
    text = tag_national_logic(tag_sections(source))
    text = text.replace('<div class="header">', '<div class="header fy-original-header">', 1)
    text = text.replace('<div class="kpi">\n      <div class="label">④ 宽基ETF',
                        '<div class="kpi fy-kpi-etf">\n      <div class="label">① 宽基ETF', 1)
    text = re.sub(r'<script src="https://cdn\.jsdelivr\.net/npm/echarts@5/dist/echarts\.min\.js"></script>',
                  '<script src="assets/echarts.min.js"></script>', text)
    if mode == "main":
        body_class = "fy-source-page fy-national-main"
        title = "国家队｜ETF 动向与轮次结构"
        desc = "展示宽基 ETF、汇金系 23 只品种及本轮与参照轮的结构差异；持仓成本、赎回条件与历史检验放入核心逻辑。"
        actions = '<a class="fy-btn primary" href="national-logic.html">进入核心逻辑 →</a>'
        chips = [date + " 收盘", "ETF 日频", "23 只汇金系品种"]
        primer = ""
        text = set_section_number(text, 4, 1)
        text = set_section_number(text, 7, 2)
    else:
        body_class = "fy-source-page fy-national-logic"
        title = "国家队｜核心逻辑与历史检验"
        desc = "先解释护住流动性的逆周期买入，再看持仓成本与赎回条件；历史轮次和事件研究用于检验，不把回本线机械理解为单日开关。"
        actions = '<a class="fy-btn primary" href="national.html">返回数据展示 →</a>'
        chips = ["买入逻辑", "赎回条件", "历史检验"]
        primer = '''<div class="fy-logic-primer"><div class="primer-card"><b>买入逻辑一｜护住流动性</b><span>两融净卖出时汇金系逆势净买入，日度高度镜像；国家队更像流动性对手盘，而非长线方向性资金。</span></div><div class="primer-card"><b>买入逻辑二｜持仓成本</b><span>浮亏越深越买，回本后净赎回倾向上升；连续浮盈水平比 r=0 的单日阈值更有解释力。</span></div><div class="primer-card"><b>历史检验｜轮次与事件</b><span>比较历史轮次量级与买入后表现；汇金主要收敛尾部风险，不负责给板块定价。</span></div></div>'''
        text = move_section_before(text, 10, 8)
        text = set_section_number(text, 6, 1)
        text = set_section_title(text, 6, "买入逻辑一｜护住流动性：国家队与两融高度镜像")
        text = set_section_number(text, 10, 2)
        text = set_section_title(text, 10, "买入逻辑二｜持仓成本与赎回条件")
        text = set_section_number(text, 8, 3)
        text = set_section_title(text, 8, "历史检验｜汇金系轮次量级对比")
        text = set_section_number(text, 9, 4)
        text = set_section_title(text, 9, "历史检验｜汇金救市的事件效应")
        text = text.replace("与§9事件口径一致", "与本页事件效应口径一致", 1)
        text = text.replace("与 §8 的 MCP 双向轧差口径差约 5-8%", "与本页历史轮次的 MCP 双向轧差口径差约 5-8%", 1)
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
    if mode == "logic":
        title = "两融｜阈值信号与前瞻检验"
        desc = "集中呈现阈值事件、五分位前瞻收益、显著性与资金面联动，主展示只保留高频读数和明细。"
        actions = '<a class="fy-btn primary" href="margin.html">返回数据展示 →</a>'
        chips = ["230% 底部观察", "290% 过热观察", "20 / 60 日前瞻检验"]
        intro = header("margin", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>统计快照与日频增量分开披露；研究结论请同时查看样本区间和显著性。</span></div>'
        text = re.sub(r'<body>', '<body class="fy-source-page fy-margin-logic">' + intro + auto + margin_primer(), text, count=1)
    else:
        title = "两融｜杠杆风险与资金行为"
        desc = "主展示保留模型推算、官方 T+1、维保走势和 60 日明细，并并入余额、融资净买入与行业维度。"
        actions = '<a class="fy-btn primary" href="margin-logic.html">进入核心逻辑 →</a>'
        chips = [date + " 官方值", "盘中 15 秒推算", "红涨绿跌"]
        intro = header("margin", title, desc, chips, actions)
        auto = '<div class="fy-auto-note"><span><i></i>实时值由行情驱动模型推算；官方值 T+1 发布，二者不可混为同一口径。</span></div>'
        text = re.sub(r'<body>', '<body class="fy-source-page fy-margin-main">' + intro + auto, text, count=1)
    return text, title


def national_margin_fragment(national):
    start = national.index('<div class="wrap">')
    script_start = national.index('<script>\nvar CONC_DATES')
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


def build_fund(source, date):
    text = re.sub(r'<script[^>]*src="/page/page_comm/inject\.js"></script>', '', source, count=1)
    text = re.sub(r'<script[^>]*>\s*/\*\s*\n\s*\*\s*Licensed to the Apache Software Foundation.*?</script>',
                  '<script src="assets/echarts.min.js"></script>', text, count=1, flags=re.S)
    text = re.sub(r'\s*data-page-node-id="[^"]*"', '', text)
    text = re.sub(r'\s*data-pnid-children="[^"]*"', '', text)
    text = re.sub(r'<!--pnid:[^>]*-->', '', text)
    text = text.replace("color:v<0?'#c0392b':'#1e8449'", "color:v<0?'#1e8449':'#c0392b'", 1)
    title = "公募基金｜行业仓位与科技重仓基金"
    desc = "每周更新两部分：整体行业仓位变化，以及 Q3 末仍重仓科技的基金样本。被动重估与主动调仓分列展示。"
    intro = header("fund", title, desc, [date + " 周报", "31 个申万一级行业", "Q3 科技重仓样本"],
                   '<a class="fy-btn" href="index.html">返回总览 →</a>')
    auto = '<div class="fy-auto-note"><span><i></i>本模块按周报更新；模型估算不等于披露持仓，也不把小幅仓位变化直接解释为主动交易。</span></div>'
    text = re.sub(r'<body[^>]*>', '<body class="fy-source-page fy-fund-page">' + intro + auto, text, count=1)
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


def build_unlock(source, date):
    d = json_after(source, "const D =")
    hk = json_after(source, "const HK =")
    text = re.sub(r'<script>\s*/\*\s*\n\s*\*\s*Licensed to the Apache Software Foundation.*?</script>',
                  '<script src="assets/echarts.min.js"></script>', source, count=1, flags=re.S)
    text = text.replace('<h1>', '<h1 class="fy-original-header">', 1)
    text = text.replace('<div class="meta">', '<div class="meta fy-original-header">', 1)
    text = text.replace('<div class="summary" id="summary"></div>',
                        '<div class="summary" id="summary"></div>' + HISTORY_BLOCK, 1)
    text = text.replace('⚠ ', '')
    july = next(x[1] for x in d["cb"] if x[0] == "2027-07") + next(x[1] for x in d["kc"] if x[0] == "2027-07")
    december27 = next(x[1] for x in d["cb"] if x[0] == "2027-12") + next(x[1] for x in d["kc"] if x[0] == "2027-12")
    cx = d["top"][0]
    dp = next(x for x in d["top"] if x[5] == "大普微-UW")
    text = re.sub(r'4\. 2027-07 解禁 .*?<br>',
                  f'4. 2027-07 解禁 {july:,.0f} 亿元，其中长鑫科技一笔 {cx[7]:,.0f} 亿元（占全区间 {cx[8]:.1f}%），单月数据对单一事件高度敏感；2027-12 合计约 {december27:,.0f} 亿元，大普微-UW 为 {dp[7]:,.0f} 亿元。<br>', text, count=1, flags=re.S)
    verify = ('<br>    7. <b>同花顺交叉核对（2026-12-09）</b>：摩尔线程-U（688795.SH）、百奥赛图（688796.SH）、国际复材（301526.SZ）的解禁日期、数量、股份类型及收盘价均一致；长鑫科技（688825.SH）2027-07 事件暂未获同花顺事件库返回，沿用 Wind 底稿。')
    text = text.replace('混合排序按 1 港元 ≈ 0.92 人民币近似折算。', '混合排序按 1 港元 ≈ 0.92 人民币近似折算。' + verify, 1)
    title = "解禁｜压力窗口与历史检验"
    intro = header("unlock", title, "解禁日历 · 压力窗口 · 事件研究",
                   [date + " 收盘重估", "A 股＋港股", "70 起历史案例"], '<a class="fy-btn" href="index.html">返回总览 →</a>')
    auto = '<div class="fy-auto-note"><span><i></i>解禁市值按最新收盘价重估；历史检验为研究快照，不与未来日历混算。</span></div>'
    text = re.sub(r'<body>', '<body class="fy-source-page fy-unlock-page">' + intro + auto, text, count=1)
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
    meta_path = ROOT / "sources/industry_meta.json"
    meta = json.loads(read(meta_path)) if meta_path.exists() else {}
    cache = ROOT / "sources/industry_template.html"
    if meta.get("sha") == item.get("sha") and meta.get("asof") == date and cache.exists():
        return read(cache)
    source = fetch(item["download_url"]).decode("utf-8").replace("\r\n", "\n")
    write(cache, source)
    write(meta_path, json.dumps({"asof": date, "sha": item.get("sha"), "filename": item["name"]}, ensure_ascii=False, indent=2) + "\n")
    return source


def build_industry(source, date):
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
    title = "行业比较｜行业与个股评分"
    default_stocks = sum(not x.get("recentIPO") for x in data["stocks"])
    intro = header("industry", title, "盈利 · ROE · 估值 · 拥挤度",
                   [date + " 截面", f"{default_stocks:,} 只个股", "点击名称查看明细"], '<a class="fy-btn" href="index.html">返回总览 →</a>')
    auto = '<div class="fy-auto-note"><span><i></i>周频更新；行业与个股点击交互已保留，TOP50 与红利筛选不展示。</span></div>'
    subnav = '<div class="industry-subnav"><div class="wrap">' + nav + '</div></div>'
    text = re.sub(r'<body>', '<body class="fy-source-page fy-industry-page">' + intro + auto + subnav, text, count=1)
    return finish_page(text, title + "｜FYWATCH")


def build_summary(national, margin_data, fund, unlock_source, industry_source):
    nc = json_after(national, "var NC = ")
    group_returns = {g["label"]: g["pnl_pct"] for g in nc["grp"]}
    groups = json_after(national, "var HJ_GROUPS = ")
    margin_net_buy = json_after(national, "var NB_VAL = ")[-1]
    margin = json_after(margin_data, "var DATA = ")
    cohort = fund["cohort"]
    active_desc = sorted((x for x in fund["weekly"] if x.get("week_active") is not None and x["week_active"] > 0),
                         key=lambda x: x["week_active"], reverse=True)
    active_asc = sorted((x for x in fund["weekly"] if x.get("week_active") is not None and x["week_active"] < 0),
                        key=lambda x: x["week_active"])
    unlock = json_after(unlock_source, "const D =")
    unlock_hk = json_after(unlock_source, "const HK =")
    next_unlock = next((x for x in sorted(unlock["top"], key=lambda r: r[0])
                        if x[0] >= unlock["cutoff"] and x[7] >= 100), None)
    industry = industry_data(industry_source)
    l1_ranked = sorted((x for x in industry["industries"] if x["level"] == "L1"),
                       key=lambda x: x["totalScore"], reverse=True)
    estimate = margin.get("estimate") or {}
    summary = {
        "generated_at": datetime.now(BJT).strftime("%Y-%m-%d %H:%M:%S"),
        "national": {"date": nc["dates"][-1], "pnl_yi": nc["cum_pnl"][-1], "return_pct": nc["r"][-1],
                     "daily_net": nc["daily_net"][-1], "week_net": round(sum(g["week"] for g in groups), 2),
                     "hs300_return_pct": group_returns.get("沪深300系"),
                     "star50_return_pct": group_returns.get("科创50系"),
                     "chinext_return_pct": group_returns.get("创业板系")},
        "margin": {"official_date": margin["kpi"]["official_date"], "official_wb": margin["kpi"]["wb"],
                   "balance_yi": margin["kpi"].get("bal_yi"), "estimate_wb": estimate.get("wb_main"),
                   "estimate_delta": estimate.get("dwb_main"), "estimate_at": estimate.get("fetched_at"),
                   "net_buy_date": nc["dates"][-1], "net_buy_yi": margin_net_buy},
        "fund": {"date": fund["summary"]["latest_date"], "ec_current": fund["summary"]["ec_current"],
                 "ec_week_total": fund["summary"]["ec_week_total"], "ec_week_active": fund["summary"]["ec_week_active"],
                 "cohort_ec_current": round(sum(cohort["indCur"][:2]), 2),
                 "active_buy_top3": [{"name": x["name"], "value": x["week_active"]} for x in active_desc[:3]],
                 "active_sell_top3": [{"name": x["name"], "value": x["week_active"]} for x in active_asc[:3]]},
        "unlock": {"date": unlock["cutoff"], "dec_total": unlock["dec_total"], "dec_cnt": unlock["dec_cnt"],
                   "total": unlock["total"], "hk_dec_total": unlock_hk["dec_total"], "hk_total": unlock_hk["total"],
                   "events": unlock["events"], "history_n": 70,
                   "next_name": next_unlock[5] if next_unlock else None,
                   "next_amount": next_unlock[7] if next_unlock else None,
                   "next_date": next_unlock[0] if next_unlock else None},
        "industry": {"date": industry["asof"], "stocks": sum(not x.get("recentIPO") for x in industry["stocks"]),
                     "stocks_total": len(industry["stocks"]),
                     "l1": sum(x["level"] == "L1" for x in industry["industries"]),
                     "l2": sum(x["level"] == "L2" for x in industry["industries"]), "dimensions": 5,
                     "leader_name": l1_ranked[0]["name"], "leader_score": l1_ranked[0]["totalScore"],
                     "recommend_top5": [{"name": x["name"], "value": x["totalScore"]} for x in l1_ranked[:5]],
                     "avoid_top5": [{"name": x["name"], "value": x["totalScore"]} for x in reversed(l1_ranked[-5:])]}
    }
    write(ROOT / "data/summary.json", json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    summary_js = "window.FY_SUMMARY = " + json.dumps(summary, ensure_ascii=False, separators=(",", ":")) + ";"
    write(ROOT / "data/summary.js", summary_js + "\n")
    index_path = ROOT / "index.html"
    index_text = read(index_path)
    index_text = re.sub(r'<script id="summaryData">.*?</script>',
                        '<script id="summaryData">' + summary_js + '</script>', index_text, count=1, flags=re.S)
    write(index_path, index_text)
    return summary


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--national-source")
    parser.add_argument("--margin-repo")
    parser.add_argument("--fund-source")
    parser.add_argument("--unlock-source")
    parser.add_argument("--industry-source")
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
    write(ROOT / "sources/national_template.html", national)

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
    if not (ROOT / "assets/echarts.min.js").exists():
        write(ROOT / "assets/echarts.min.js", fetch(ECHARTS_URL).decode("utf-8"))

    fund_path = Path(args.fund_source) if args.fund_source else ROOT / "sources/fund_weekly.html"
    if fund_path.resolve() != (ROOT / "sources/fund_weekly.html").resolve():
        shutil.copyfile(fund_path, ROOT / "sources/fund_weekly.html")
        fund_path = ROOT / "sources/fund_weekly.html"
    fund_source = read(fund_path)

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
    write(ROOT / "sources/unlock_template.html", unlock_source)

    if args.industry_source:
        industry_source = read(args.industry_source)
        write(ROOT / "sources/industry_template.html", industry_source)
        write(ROOT / "sources/industry_meta.json", json.dumps({"asof": industry_data(industry_source)["asof"], "filename": Path(args.industry_source).name}, ensure_ascii=False, indent=2) + "\n")
    elif args.fetch:
        try:
            industry_source = fetch_industry_latest()
        except Exception as exc:
            print(f"[warn] 行业比较上游读取失败，使用最近缓存：{exc}")
            industry_source = read(ROOT / "sources/industry_template.html")
    else:
        industry_source = read(ROOT / "sources/industry_template.html")

    # Keep a local template fallback for manual weekly-only rebuilds.
    write(ROOT / "sources/margin_template.html", margin_template)
    margin_data = read(ROOT / "data/margin.js")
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
    write(ROOT / "fund.html", build_fund(fund_source, f_date))
    write(ROOT / "unlock.html", build_unlock(unlock_source, u_date))
    write(ROOT / "industry.html", build_industry(industry_source, i_date))
    summary = build_summary(national, margin_data, fund_data, unlock_source, industry_source)
    print(json.dumps({"status": "ok", "national": summary["national"]["date"],
                      "margin": summary["margin"]["official_date"], "fund": summary["fund"]["date"],
                      "unlock": summary["unlock"]["date"], "industry": summary["industry"]["date"]}, ensure_ascii=False))


if __name__ == "__main__":
    main()
