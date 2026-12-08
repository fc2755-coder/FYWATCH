# -*- coding: utf-8 -*-
"""FYWATCH 一键同步脚本（唯一更新入口）
每交易日运行一次，完成四个模块的整合与发布：
  1. 资金面·国家队：桌面《A股资金面跟踪看板.html》→ build_guojiadui.py 截取国家队部分
  2. 仓位周报：桌面最新《公募基金仓位周报_YYYYMMDD.html》→ posweek_latest.html
  3. 行业比较：桌面\\周报\\最新《行业比较与个股筛选模型_YYYYMMDD.html》→ hangye_latest.html
  4. 两融维保：优先 raw.githubusercontent.com/fc2755-coder/liangrongweibao/main，回退本地工作区
  5. 更新 index.html 中各模块日期徽标 → git commit + push（无变化则静默退出）

用法：python sync_fywatch.py [--dry-run]
退出码：0 = 正常（含无更新）；非 0 = 同步失败（如 push 失败）。
仅用标准库。
"""
import glob, hashlib, io, os, re, subprocess, sys, urllib.request
from datetime import datetime

DRY = "--dry-run" in sys.argv
ROOT = os.path.dirname(os.path.abspath(__file__))
DESK = os.path.join(os.path.expanduser("~"), "Desktop")
LIANGRONG_LOCAL = r"C:/Users/Owner/WorkBuddy/2026-12-03-16-21-11/liangrongweibao"
RAW_BASE = "https://raw.githubusercontent.com/fc2755-coder/liangrongweibao/main/"

log = []
def say(msg):
    print(msg)
    log.append(msg)

def sha(b):
    return hashlib.sha1(b).hexdigest()[:10]

def newest(pattern):
    files = glob.glob(pattern)
    return max(files, key=os.path.getmtime) if files else None

def fetch_url(url):
    req = urllib.request.Request(url, headers={"User-Agent": "fywatch-sync"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read()

# ---------- 1) 国家队 ----------
src_zj = os.path.join(DESK, "A股资金面跟踪看板.html")
if not os.path.exists(src_zj):
    say("[国家队] 源文件缺失，跳过（保留现有 guojiadui.html）")
    d_gj = None
else:
    r = subprocess.run([sys.executable, os.path.join(ROOT, "build_guojiadui.py"), src_zj,
                        os.path.join(ROOT, "guojiadui.html")], capture_output=True, text=True, encoding="utf-8")
    if r.returncode != 0:
        say("[国家队] build 失败：\n" + (r.stderr or r.stdout))
        sys.exit(2)
    say("[国家队] 已从 " + datetime.fromtimestamp(os.path.getmtime(src_zj)).strftime("%m-%d %H:%M") + " 版看板重建")
    d_gj = os.path.getmtime(os.path.join(ROOT, "guojiadui.html"))

# 国家队数据日期：从生成的 guojiadui.html 提取「数据截至 YYYY-MM-DD」
def gj_date():
    try:
        t = io.open(os.path.join(ROOT, "guojiadui.html"), encoding="utf-8").read()
        m = re.search(r"数据截至\s*(\d{4}-\d{2}-\d{2})", t)
        return m.group(1) if m else None
    except OSError:
        return None

# ---------- 2) 仓位周报 ----------
src_pw = newest(os.path.join(DESK, "公募基金仓位周报_*.html"))
d_pw = None
if src_pw:
    m = re.search(r"_(\d{8})\.html$", src_pw)
    d_pw = m.group(1) if m else None
    dst = os.path.join(ROOT, "posweek_latest.html")
    if not DRY and (not os.path.exists(dst) or sha(open(src_pw, "rb").read()) != sha(open(dst, "rb").read())):
        io.open(dst, "wb").write(open(src_pw, "rb").read())
        say("[仓位周报] 更新 ← " + os.path.basename(src_pw))
    else:
        say("[仓位周报] 无变化（" + os.path.basename(src_pw) + "）")
else:
    say("[仓位周报] 桌面未找到《公募基金仓位周报_*.html》，跳过")

# ---------- 3) 行业比较 ----------
src_hy = newest(os.path.join(DESK, "周报", "行业比较与个股筛选模型_*.html"))
d_hy = None
if src_hy:
    m = re.search(r"_(\d{8})\.html$", src_hy)
    d_hy = m.group(1) if m else None
    dst = os.path.join(ROOT, "hangye_latest.html")
    if not DRY and (not os.path.exists(dst) or sha(open(src_hy, "rb").read()) != sha(open(dst, "rb").read())):
        io.open(dst, "wb").write(open(src_hy, "rb").read())
        say("[行业比较] 更新 ← " + os.path.basename(src_hy))
    else:
        say("[行业比较] 无变化（" + os.path.basename(src_hy) + "）")
else:
    say("[行业比较] 桌面\\周报\\ 未找到《行业比较与个股筛选模型_*.html》，跳过")

# ---------- 4) 两融维保 ----------
d_lr = None
for name in ["data.js", "index.html", "echarts.min.js"]:
    dst = os.path.join(ROOT, "liangrong", name)
    src_content = None; tag = ""
    try:
        src_content = fetch_url(RAW_BASE + name); tag = "raw.githubusercontent"
    except Exception:
        p = os.path.join(LIANGRONG_LOCAL, name)
        if os.path.exists(p):
            src_content = open(p, "rb").read(); tag = "local"
    if src_content is None:
        say("[两融] " + name + " 两个来源均不可用，跳过")
        continue
    if not DRY and (not os.path.exists(dst) or sha(open(dst, "rb").read()) != sha(src_content)):
        io.open(dst, "wb").write(src_content)
        say("[两融] " + name + " 更新 ← " + tag)
    else:
        say("[两融] " + name + " 无变化（" + tag + "）")
try:
    m = re.search(r'"official_date":"(\d{4}-\d{2}-\d{2})"',
                  io.open(os.path.join(ROOT, "liangrong", "data.js"), encoding="utf-8").read())
    d_lr = m.group(1) if m else None
except OSError:
    pass

# ---------- 5) index.html 日期徽标 ----------
idx_path = os.path.join(ROOT, "index.html")
idx = io.open(idx_path, encoding="utf-8").read()
def fmt8(d8):
    return f"{d8[:4]}-{d8[4:6]}-{d8[6:]}" if d8 and len(d8) == 8 else d8
patches = {
    "asof":        gj_date() or d_lr or "2026-12-07",
    "gen":         datetime.now().strftime("%Y-%m-%d"),
    "c-hangye":    "行业截面 " + fmt8(d_hy),
    "c-posweek":   "仓位周报 " + fmt8(d_pw),
    "c-liangrong": "两融官方值 " + (d_lr or "?") + " · 盘中实时",
    "c-guojiadui": "国家队 " + (gj_date() or "?"),
    "t-hangye":    "周频 · 截面 " + fmt8(d_hy),
    "t-posweek":   "周频 · " + fmt8(d_pw),
    "t-liangrong": "日频 · 官方值 " + (d_lr or "?"),
    "t-guojiadui": "日频 · " + (gj_date() or "?"),
}
n = 0
for k, v in patches.items():
    if v is None:
        continue
    new_idx, cnt = re.subn(r'(id="%s">)[^<]*(</b>|</span>)' % k, r"\g<1>" + v + r"\g<2>", idx, count=1)
    if cnt:
        idx = new_idx; n += 1
if not DRY:
    io.open(idx_path, "w", encoding="utf-8").write(idx)
say("[index] 日期徽标更新 %d 处" % n)

# ---------- 6) git commit + push ----------
if DRY:
    say("[dry-run] 不提交")
    sys.exit(0)
def sh(*args):
    return subprocess.run(args, cwd=ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
st = sh("git", "status", "--porcelain")
if not st.stdout.strip():
    say("[git] 无变更，不提交")
    sys.exit(0)
sh("git", "add", "-A")
cm = sh("git", "commit", "-m", "sync: 数据同步 %s（国家队/两融/周报/行业比较）" % datetime.now().strftime("%Y-%m-%d %H:%M"))
if cm.returncode != 0:
    say("[git] commit 失败：" + (cm.stderr or cm.stdout)); sys.exit(3)
p1 = sh("git", "push", "origin", "main")
if p1.returncode != 0:
    say("[git] push 重试一次：" + (p1.stderr or p1.stdout))
    p1 = sh("git", "push", "origin", "main")
    if p1.returncode != 0:
        say("[git] push 失败：" + (p1.stderr or p1.stdout)); sys.exit(4)
say("[git] 已推送 FYWATCH main")
sys.exit(0)
