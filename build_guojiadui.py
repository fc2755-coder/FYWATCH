# -*- coding: utf-8 -*-
"""从《A股资金面跟踪看板.html》截取国家队/汇金部分 → guojiadui.html
在页面 load 之后注入过滤脚本：仅保留标题含「国家队/汇金」的 section 与含「汇金」的 KPI 卡。
原页面 echarts 已在 load 前完成渲染，display:none 不影响图形尺寸。
"""
import io, re, sys

# 可传参：python build_guojiadui.py [源HTML] [输出HTML]
SRC = sys.argv[1] if len(sys.argv) > 1 else r"C:/Users/Owner/Desktop/A股资金面跟踪看板.html"
DST = sys.argv[2] if len(sys.argv) > 2 else r"C:/Users/Owner/WorkBuddy/2026-12-08-14-53-16/fywatch/guojiadui.html"

h = io.open(SRC, encoding="utf-8").read()

# 1) 改标题（页面内 h1 与 <title>）
h2 = h.replace("<title>A股资金面跟踪看板", "<title>资金面 · 国家队监测｜FYWATCH", 1)
h2 = h2.replace("<h1>A股资金面跟踪看板", "<h1>资金面 · 国家队监测", 1)
assert h2 != h, "标题替换失败"

# 2) 注入 load 后过滤脚本（放在 </body> 前）
inject = """
<script>
(function(){
  function filterGuojiadui(){
    var KEEP = ['国家队','汇金'];
    var kept = 0;
    document.querySelectorAll('div.section').forEach(function(sec){
      var t = sec.querySelector('.sec-title');
      var txt = t ? t.textContent : '';
      var ok = KEEP.some(function(k){ return txt.indexOf(k) >= 0; });
      sec.style.display = ok ? '' : 'none';
      if (ok) kept++;
    });
    document.querySelectorAll('div.kpi').forEach(function(k){
      if (k.textContent.indexOf('汇金') < 0) k.style.display = 'none';
    });
    console.log('[guojiadui] kept sections =', kept);
  }
  if (document.readyState === 'complete') filterGuojiadui();
  else window.addEventListener('load', filterGuojiadui);
})();
</script>
</body>"""
assert "</body>" in h2
h2 = h2.replace("</body>", inject, 1)

io.open(DST, "w", encoding="utf-8").write(h2)

# 3) 自检：section 标题统计
secs = re.findall(r'<div class="sec-title">(.*?)</div>', h2, re.S)
titles = [re.sub(r"<[^>]+>", "", s).strip()[:30] for s in secs]
keep = [t for t in titles if ("国家队" in t or "汇金" in t)]
print("sections total:", len(titles), "| keep:", len(keep))
for t in keep:
    print("  KEEP:", t)
