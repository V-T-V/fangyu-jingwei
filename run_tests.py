# -*- coding: utf-8 -*-
"""
一键无头回归套件：python run_tests.py
依次以无头 Edge 打开 test_*.html 断言页，解析 TESTLOG，
FAIL 行逐条列出；退出码 0=全过 / 1=有失败。
采集通道全走 CDP 真实时间（Edge 159 起 --dump-dom 失效，2026-12-30）。
"""
import subprocess, sys, tempfile, os
sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "tools"))
from fy_reap import reap_browser   # 收尸共享版（教训 9，tools/fy_reap.py）

CANDS = [
    os.environ.get("FY_BROWSER", ""),                      # 显式指定优先
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium",
    "/usr/bin/chromium-browser",                            # CI (ubuntu)
]
EDGE = next((c for c in CANDS if c and os.path.exists(c)), None)
if not EDGE:
    print("✗ 未找到浏览器（可用环境变量 FY_BROWSER 指定）"); sys.exit(1)
print("浏览器:", EDGE)

PAGES = ["tests/" + p for p in (
         "test_auto.html", "test_filter.html", "test_events.html",
         "test_night.html", "test_tts.html", "test_counties.html",
         "test_journey.html", "test_gating.html", "test_sw.html",
         "test_wenxin.html", "test_bian.html", "test_basemap.html",
         "test_edge.html", "test_visual_verify.html")]
# 本地端口可被环境变量覆盖（Windows 保留端口段会吞掉 8613；CI 用默认）
BASE = os.environ.get("FY_BASE", "http://127.0.0.1:9200/")

fails = []

# Lint：教训→确定性（在测试之前——Lauren Tan 信任金字塔：地基先查）
import subprocess as _spl
rl = _spl.run([sys.executable, "tools/lint.py"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
lint_ok = "全过" in rl.stdout
print(rl.stdout.strip().split(chr(10))[-1] if rl.stdout.strip() else "✗ lint 无输出")
if not lint_ok:
    bad_l = [l for l in rl.stdout.splitlines() if l.startswith("✗")]
    fails.append(("lint", bad_l[:5]))
    print("  Lint 违规——先修再测：")
    for b in bad_l[:5]: print("    " + b)

# 本地服务健康检查：连不上直接报错（避免整套"无日志产出"假失败）
import urllib.request as _u0
try:
    _u0.urlopen(BASE + "index.html", timeout=3).read()
except Exception as _e:
    print("✗ 本地服务不可达：%s —— 请先起服务（如 python -m http.server 9200，或设 FY_BASE）" % BASE); sys.exit(1)

# ── 14 页 TESTLOG 采集：CDP 传输 ──
# 2026-12-30 教训：Edge 159.0.4402.78 起 --dump-dom 在三种 headless 形态下均
# rc0 零输出（14 页集体"无日志产出"假红）；CDP 通道不受影响（test_3d 照常绿）。
# 断言、页面、解析口径一概未动——只把采集传输从 --dump-dom 换成
# Runtime.evaluate 轮询 #testlog，以页面原有的 ENDLOG 为完成信号。
import json as _json, urllib.request as _ur, time as _time
try:
    import websocket as _wsmod   # control_fy 同款依赖（ci.yml / audit.yml 已装）
except ImportError:
    print("✗ 缺 websocket-client：pip install websocket-client"); sys.exit(1)

def run_testlog_page(page):
    port = int(os.environ.get("FY_CDP_PORT", "9333"))
    prof = tempfile.mkdtemp(prefix="fyprof_")          # 每页全新 profile，杜绝 HTTP 缓存旧页
    proc = subprocess.Popen([EDGE, "--headless=new", "--disable-gpu",
        "--no-first-run", "--remote-debugging-port=%d" % port,
        "--user-data-dir=" + prof, "about:blank"],
        stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
        creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    try:
        base = "http://127.0.0.1:%d" % port
        for _ in range(75):                            # 等调试端口就绪（15s）
            try:
                _ur.urlopen(base + "/json/version", timeout=1).read(); break
            except Exception:
                _time.sleep(.2)
        else:
            raise RuntimeError("CDP 端口 15s 未就绪")
        req = _ur.Request(base + "/json/new?" + BASE + page, method="PUT")
        tabinfo = _json.loads(_ur.urlopen(req, timeout=5).read())
        ws = None
        for _ in range(50):                            # 等 tab 的 ws 端点出现（10s）
            tabs = _json.loads(_ur.urlopen(base + "/json/list", timeout=5).read())
            ep = next((t.get("webSocketDebuggerUrl") for t in tabs
                       if t.get("id") == tabinfo["id"]), None)
            if ep:
                ws = _wsmod.create_connection(ep, timeout=10); break
            _time.sleep(.2)
        if ws is None:
            raise RuntimeError("tab ws 端点 10s 未出现")
        _id = [0]
        def _ev(expr):
            _id[0] += 1
            ws.send(_json.dumps({"id": _id[0], "method": "Runtime.evaluate",
                                 "params": {"expression": expr, "returnByValue": True}}))
            while True:
                r = _json.loads(ws.recv())
                if r.get("id") == _id[0]:
                    return ((r.get("result", {}).get("result", {}) or {}).get("value") or "")
        text = ""
        deadline = _time.time() + 90                   # 真实时间窗；到点则收割当时进度（同旧口径）
        while _time.time() < deadline:
            text = _ev("(document.getElementById('testlog')||{}).textContent || ''")
            if "ENDLOG" in text:
                break
            _time.sleep(1)
        ws.close()
        if "TESTLOG" not in text:
            fails.append((page, ["脚本未产出 TESTLOG"]))
            print("✗ %-20s 无日志产出" % page)
            return
        lines = [l.strip() for l in text.splitlines()
                 if l.strip() and l.strip() not in ("TESTLOG", "ENDLOG")]
        bad = [l for l in lines if "FAIL" in l]
        status = "✓" if not bad else "✗"
        print("%s %-20s %d 项断言%s" % (status, page, len(lines), "" if not bad else "："))
        for l in bad:
            fails.append((page, [l]))
            print("    FAIL  " + l)
    except Exception as e:
        fails.append((page, ["CDP 采集失败 " + str(e)]))
        print("✗ %-20s CDP 采集失败（%s）" % (page, e))
    finally:
        reap_browser(proc, port)                        # 收尸共享版（教训 9）

for page in PAGES:
    run_testlog_page(page)


# ── 3D 页（MapLibre 与虚拟时间不合）：CDP 真实时间 + 标题协议 ──
import json as _json, urllib.request as _ur, time as _time
def run_cdp_test(page, _attempts=3):
    # CI 冷机偶发浏览器 >10s 起不来（2026-11-16 教训：就绪循环静默落穿→裸 traceback）
    import subprocess as _sp, tempfile as _tf
    out = None
    for _att in range(_attempts):
        port, proc = int(os.environ.get("FY_CDP_PORT", "9333")), None
        prof = _tf.mkdtemp(prefix="fy3d_")
        proc = _sp.Popen([EDGE, "--headless=new", "--disable-gpu", "--use-angle=swiftshader",
            "--no-first-run", "--remote-debugging-port=%d" % port,
            "--user-data-dir=" + prof, "about:blank"],
            stdout=_sp.DEVNULL, stderr=_sp.DEVNULL,
            creationflags=getattr(_sp, "CREATE_NO_WINDOW", 0))
        try:
            base = "http://127.0.0.1:%d" % port
            _ready = False
            for _ in range(75):                     # 等调试端口就绪（15s）
                try:
                    _ur.urlopen(base + "/json/version", timeout=1).read(); _ready = True; break
                except Exception:
                    _time.sleep(.2)
            if not _ready:
                raise RuntimeError("CDP 端口 15s 未就绪（浏览器未启动）")
            req = _ur.Request(base + "/json/new?" + BASE + page, method="PUT")
            tabinfo = _json.loads(_ur.urlopen(req, timeout=5).read())
            deadline = _time.time() + 95
            while _time.time() < deadline:
                _time.sleep(1.5)
                tabs = _json.loads(_ur.urlopen(base + "/json/list", timeout=5).read())
                tab = next((t for t in tabs if t.get("id") == tabinfo["id"]), None)
                title = (tab or {}).get("title", "")
                if title.startswith("R3D:") or title.startswith("R3D-ERR"):
                    out = title.split(":",1)[1] if title.startswith("R3D-ERR") else title[4:]; break
            if out is None:
                # 超时也带出部分进度（R3DP 前缀），不再伪装成纯超时
                tabs2 = _json.loads(_ur.urlopen(base + "/json/list", timeout=5).read())
                tab2 = next((t for t in tabs2 if t.get("id") == tabinfo["id"]), None)
                part = (tab2 or {}).get("title", "")
                out = "CDP-TIMEOUT FAIL" + (" / PART:" + part[5:180] if part.startswith("R3DP:") else "")
            break                                    # 成功（含 CDP-TIMEOUT 诊断），不再重试
        except Exception as e:
            if _att < _attempts - 1:
                print("    ↻ %s 第 %d 次启动失败，重试：%s" % (page, _att + 1, e))
                continue
            fails.append((page, ["CDP-LAUNCH FAIL " + str(e)]))
            print("✗ %-20s CDP-LAUNCH FAIL（%s）" % (page, e))
            return
        finally:
            # 收尸共享版（教训 9）：terminate 只杀主进程，尸体吃 CPU 会让下一轮 CDP 假超时
            reap_browser(proc, port)
    lines = [l.strip() for l in out.split(";") if l.strip()]
    bad = [l for l in lines if "FAIL" in l and "SKIP" not in l]
    print(("✓" if not bad else "✗") + " %-20s %d 项断言%s" % (page, len(lines), "" if not bad else "："))
    for l in bad: print("    FAIL  " + l)
    if bad: fails.append((page, bad))

CDP_PAGES = ("tests/test_3d.html", "tests/test_ft_worker.html")   # 真实时间通道（MapLibre/Worker 与虚拟时钟不合）
for _pg in CDP_PAGES:
    run_cdp_test(_pg)

# 数字哨兵：论文数字 CI 守护
import subprocess as _sp2
r2 = _sp2.run([sys.executable, "tools/check_stats.py"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=180)
ok2 = "全部一致" in r2.stdout
print(("✓" if ok2 else "✗") + " tools/check_stats.py  数字哨兵" + ("" if ok2 else "（数字漂移）"))
if not ok2:
    bad2 = [l for l in r2.stdout.splitlines() if l.startswith("✗")][:3]
    fails.append(("check_stats", bad2))

# 文档同步哨兵
r3 = _sp2.run([sys.executable, "tools/check_docs_sync.py"], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
ok3 = "同步" in r3.stdout and "✓" in r3.stdout
print(r3.stdout.strip() or "✗ tools/check_docs_sync.py 无输出")
if not ok3:
    fails.append(("check_docs_sync", [r3.stdout.strip()[-80:]]))

# CLI 测试
import importlib.util
cli_test = os.path.join(os.path.dirname(__file__), "tests", "test_cli.py")
if os.path.exists(cli_test):
    r = subprocess.run([sys.executable, cli_test], capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=60)
    cli_ok = "全过" in r.stdout
    print(("✓" if cli_ok else "✗") + " test_cli.py       " + ("7 用例" if cli_ok else r.stdout.strip()[-60:]))
    if not cli_ok:
        fails.append(("test_cli.py", ["CLI 测试失败"]))

print()
if fails:
    print("回归未过：%d 个失败项" % sum(len(f[1]) for f in fails))
    sys.exit(1)
print("回归通过：%d 页 × 全部断言（CDP 真实时间：%d TESTLOG 轮询 + %d 标题协议）" % (len(PAGES)+len(CDP_PAGES), len(PAGES), len(CDP_PAGES)))
