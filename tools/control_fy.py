# -*- coding: utf-8 -*-
"""方舆经纬 · 控制 CLI —— Lauren Tan 验证技能的「Agent 之手」（实施指南 §3.3）

用法：python tools/control_fy.py <子命令> [参数]

  serve {start|stop|status} [--dry-run]      拉起/收掉本地服务（默认 9200）
  doctor                                     健康自检——每次使用前先跑
  drive <page> [--wait EXPR] [--timeout S]   驱动页面；--wait 等待 JS 表达式为真
  screenshot <page> <out.png> [--wait EXPR]  证据截图（默认等 Leaflet 就绪）
  perf <page>                                冷加载瀑布（时序 + 资源榜）
  cleanup [--dry-run]                        收尾：清无头浏览器残留（不动证据文件）

设计红线（六条全守）：子命令少而可组合 · 破坏性必带 --dry-run ·
报错给下一步 · --help 详尽 · 输出一律 JSON（stderr 走诊断）。
证据形态约定：截图 PNG / drive 断言标题 / perf JSON——存 docs/evidence/，
cleanup 不触碰该目录（证据必须在清理后仍然存在，SKILL.md 验收门槛）。
"""
import base64
import json
import os
import subprocess
import sys
import tempfile
import time
import urllib.request as ur

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PID_FILE = os.path.join(ROOT, ".fyserve.pid")
BASE = os.environ.get("FY_BASE", "http://127.0.0.1:9200/")
try:
    PORT = int(BASE.rstrip("/").rsplit(":", 1)[1].split("/")[0])   # 本地形态 http://host:9200/
except ValueError:                                                  # 远程形态 https://…/ → 端口与本 BASE 无关
    PORT = int(os.environ.get("FY_CDP_PORT", "9333"))
CDP_PORT = int(os.environ.get("FY_CDP_PORT", "9333"))
EVIDENCE_DIR = os.path.join(ROOT, "docs", "evidence")

CANDS = [
    os.environ.get("FY_BROWSER", ""),
    r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Microsoft\Edge\Application\msedge.exe",
    r"C:\Program Files\Google\Chrome\Application\chrome.exe",
    "/usr/bin/google-chrome", "/usr/bin/chromium", "/usr/bin/chromium-browser",
]
EDGE = next((c for c in CANDS if c and os.path.exists(c)), None)


def out(obj):
    print(json.dumps(obj, ensure_ascii=False, indent=1))
    sys.exit(obj.get("_code", 0) if isinstance(obj, dict) else 0)


def fail(msg, next_step):
    out({"ok": False, "error": msg, "next": next_step, "_code": 1})


# ── serve ─────────────────────────────────────────────
def http_up():
    try:
        ur.urlopen(BASE + "index.html", timeout=2).read(64)
        return True
    except Exception:
        return False


def cmd_serve(action, dry=False):
    if action == "status":
        out({"ok": True, "serving": http_up(), "base": BASE})
    if action not in ("start", "stop"):
        fail(f"未知动作 {action}", "用 serve start|stop|status")
    if action == "start":
        if http_up():
            out({"ok": True, "already": True, "base": BASE})
        if dry:
            out({"ok": True, "dry_run": True, "would": f"http.server {PORT}"})
        p = subprocess.Popen(
            [sys.executable, "-m", "http.server", str(PORT), "--bind", "127.0.0.1"],
            cwd=ROOT, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NEW_PROCESS_GROUP", 0) | getattr(subprocess, "CREATE_NO_WINDOW", 0))
        open(PID_FILE, "w").write(str(p.pid))
        for _ in range(30):
            if http_up():
                out({"ok": True, "pid": p.pid, "base": BASE})
            time.sleep(.3)
        fail("服务 9s 未就绪", f"查端口占用：netstat -ano | findstr {PORT}（Windows 保留段会吞 8115-9140，换 FY_BASE）")
    if action == "stop":
        pid = open(PID_FILE).read().strip() if os.path.exists(PID_FILE) else ""
        if not pid:
            out({"ok": True, "note": "无 PID 记录（非本 CLI 所起则手动关闭）"})
        if dry:
            out({"ok": True, "dry_run": True, "would_kill_pid": int(pid)})
        try:
            subprocess.run(["taskkill", "/PID", pid, "/T", "/F"], capture_output=True)
        except FileNotFoundError:
            subprocess.run(["kill", pid], capture_output=True)
        os.remove(PID_FILE)
        out({"ok": True, "stopped": int(pid)})


# ── doctor ────────────────────────────────────────────
def cmd_doctor():
    checks = []

    def add(name, ok, detail, nxt):
        checks.append({"name": name, "ok": ok, "detail": detail, **({"next": nxt} if not ok else {})})

    add("server", http_up(), BASE, "python tools/control_fy.py serve start")
    add("browser", bool(EDGE), EDGE or "未找到 Edge/Chrome", "装 Edge 或设 FY_BROWSER 指向可执行文件")
    try:
        import websocket  # noqa: F401
        add("websocket-client", True, "CDP 通道可用", "")
    except ImportError:
        add("websocket-client", False, "缺包", "pip install websocket-client")
    sd = os.path.join(ROOT, "data", "site_data.js")
    add("site_data", os.path.exists(sd),
        f"{os.path.getsize(sd)//1024}KB" if os.path.exists(sd) else "缺 data/site_data.js",
        "python build_data.py 重建")
    sw = open(os.path.join(ROOT, "sw.js"), encoding="utf-8").read()
    idx = open(os.path.join(ROOT, "index.html"), encoding="utf-8").read()
    import re
    v_sw = re.search(r'VERSION = "v(\d+)"', sw)
    v_idx = set(re.findall(r"\?v=(\d+)", idx))
    add("version", bool(v_sw) and v_idx == {v_sw.group(1)},
        f"sw=v{v_sw and v_sw.group(1)} index=v{sorted(v_idx)}",
        "按 AGENTS.md「版本 bump」sed 全站")
    n_tests = len([f for f in os.listdir(os.path.join(ROOT, "tests")) if f.startswith("test_")])
    add("tests", n_tests >= 14, f"{n_tests} 个断言页", "git 恢复 tests/ 目录")
    out({"ok": all(c["ok"] for c in checks), "checks": checks,
         "_code": 0 if all(c["ok"] for c in checks) else 1})


# ── CDP 通道 ──────────────────────────────────────────
class CDP:
    """单标签页的持久 CDP 会话。
    连接在上下文存续期间保持——Emulation 视口模拟是**会话级**的：连接一断即失效
    （2026-11-23 移动端审查踩过：逐次建连时模拟静默丢失，截到的仍是桌面布局）。

    视口一律显式固定（默认 VIEWPORT，即 1440×900 窗口的内容区），不取窗口内容区的实时高度。
    无头 Edge 在全新配置下约 50 秒后会往内容区塞进它自己的界面（内容区矮 34px），此后截图全部变矮，
    「从合成面抓模拟视口」还会在左上角带出 5×44px 的残迹（重载不消失）——2026-11-24 实录。
    两道措施：启动开关关掉首跑类后台任务后，该界面不再出现（对照 3 次皆无、基线 5 次皆有）；
    视口固定则即使出现也不波及截图尺寸。两样都只是工具侧措施，不改站点行为。

    注意：进入上下文只完成导航，**不等于页面就绪**——须自行调用 wait_ready()（或轮询条件表达式）。"""
    VIEWPORT = (1416, 808, False, 1)   # (宽, 高, 手机, 像素比)

    def __init__(self, page, wait_expr=None, timeout=45, viewport=None):
        self.page, self.wait_expr, self.timeout = page, wait_expr, timeout
        self.port = CDP_PORT
        self.proc = None
        self.tab = None
        self.ws = None
        self._sid = 0
        self.viewport = viewport or self.VIEWPORT   # 进入时即施加视口模拟

    def __enter__(self):
        if not EDGE:
            fail("未找到浏览器", "装 Edge 或设 FY_BROWSER")
        prof = tempfile.mkdtemp(prefix="fyctl_")
        self.proc = subprocess.Popen(
            [EDGE, "--headless=new", "--disable-gpu", "--window-size=1440,900", "--no-first-run",
             "--no-default-browser-check", "--disable-background-networking", "--disable-component-update",
             "--disable-sync", "--disable-default-apps", "--metrics-recording-only",
             f"--remote-debugging-port={self.port}", f"--user-data-dir={prof}", "about:blank"],
            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL,
            creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
        base = f"http://127.0.0.1:{self.port}"
        for _ in range(75):
            try:
                ur.urlopen(base + "/json/version", timeout=1).read()
                break
            except Exception:
                time.sleep(.2)
        else:
            self.__exit__(None, None, None)
            fail("CDP 15s 未就绪", f"重跑一次；仍失败查是否有残留无头进程占用 {self.port}（control_fy.py cleanup，或换 FY_CDP_PORT）")
        import urllib.parse
        req = ur.Request(base + "/json/new?about:blank", method="PUT")   # 先开空白页：视口模拟须先于站点脚本生效，页面从首帧起就按目标尺寸排版
        self.tab = json.loads(ur.urlopen(req, timeout=5).read())
        import websocket
        self.ws = websocket.create_connection(self.tab["webSocketDebuggerUrl"], timeout=30)
        self.ws.settimeout(30)
        self.cmd("Page.enable")
        # 窗口内容区比目标视口高出一截：模拟视口始终完整落在可见区内，不与窗口内容区等高较劲
        win = self.cmd("Browser.getWindowForTarget")
        self.cmd("Browser.setWindowBounds", {"windowId": win["windowId"],
                                             "bounds": {"width": self.viewport[0] + 24, "height": self.viewport[1] + 160}})
        self.emulate(*self.viewport)
        self.cmd("Page.navigate", {"url": BASE + self.page})
        return self

    def cmd(self, method, params=None):
        """发一条 CDP 指令并等到同 id 的响应（其间的事件消息跳过）。"""
        self._sid += 1
        self.ws.send(json.dumps({"id": self._sid, "method": method, "params": params or {}}))
        while True:
            r = json.loads(self.ws.recv())
            if r.get("id") == self._sid:
                return r.get("result", r)

    def eval(self, expr):
        return self.cmd("Runtime.evaluate",
                        {"expression": expr, "returnByValue": True}).get("result", {}).get("value")

    def emulate(self, w, h, mobile=True, scale=2):
        """视口模拟（须在持久会话内调用；断连即失效）。"""
        self.cmd("Emulation.setDeviceMetricsOverride",
                 {"width": w, "height": h, "deviceScaleFactor": scale, "mobile": mobile})
        time.sleep(0.8)            # 等 resize 事件与地图 invalidateSize 落定

    def screenshot(self, path):
        import websocket
        for attempt in (1, 2):
            try:
                b64 = self.cmd("Page.captureScreenshot", {"format": "png"})["data"]
                open(path, "wb").write(base64.b64decode(b64))
                return
            except websocket.WebSocketTimeoutException:
                if attempt == 2:
                    fail("截图两次超时", "机器负载高时偶发；重跑一次（tools/control_fy.py cleanup 清残留进程）")

    def wait_ready(self):
        t0 = time.time()
        while time.time() - t0 < self.timeout:
            if self.wait_expr:
                if self.eval(f"!!({self.wait_expr})"):
                    return round((time.time() - t0) * 1000)
            else:
                if self.eval("document.readyState === 'complete'"):
                    return round((time.time() - t0) * 1000)
            time.sleep(.5)
        return None

    def __exit__(self, *a):
        if self.ws:
            try:
                self.ws.close()
            except Exception:
                pass
            self.ws = None
        if self.proc:
            self.proc.terminate()


# ── drive / screenshot / perf / cleanup ───────────────
def cmd_drive(page, wait_expr, timeout):
    with CDP(page, wait_expr, timeout) as c:
        ms = c.wait_ready()
        if ms is None:
            fail(f"{timeout}s 内 {'表达式未达成：' + wait_expr if wait_expr else '页面未完成'}",
                 "加 --timeout 或换 --wait 表达式；看 console：control_fy.py drive 后人查 DevTools")
        title = c.eval("document.title")
        log = c.eval("(document.getElementById('testlog')||{}).textContent || ''")
        out({"ok": True, "page": page, "wait_ms": ms, "title": title,
             "testlog": log.strip()[:2000]})


def cmd_screenshot(page, path, wait_expr, click_sel=None, viewport=None):
    if not os.path.isabs(path):
        os.makedirs(EVIDENCE_DIR, exist_ok=True)
        path = os.path.join(EVIDENCE_DIR, path)
    expr = wait_expr or "document.readyState === 'complete'"
    with CDP(page, expr, 45, viewport=viewport) as c:
        ms = c.wait_ready()
        if ms is None:
            fail("等待超时，未截图", f"换 --wait 表达式（当前：{expr}）")
        if click_sel:
            hit = c.eval(f"!!document.querySelector('{click_sel}')")
            if not hit:
                fail(f"--click 选择器未命中：{click_sel}", "查 DOM（drive 后人看 DevTools）或换选择器")
            c.eval(f"document.querySelector('{click_sel}').click()")
            time.sleep(1.6)   # 过场动画落定
        time.sleep(1.2)   # 让瓦片/图层落定
        c.screenshot(path)
        out({"ok": True, "page": page, "png": path, "wait_ms": ms,
             "size_kb": os.path.getsize(path) // 1024})


def cmd_perf(page):
    r = subprocess.run([sys.executable, "-I", os.path.join(ROOT, "tools", "perf_probe.py"), page],
                       capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=120)
    out({"ok": r.returncode == 0, "probe": r.stdout.strip().splitlines()[-8:],
         "next": "" if r.returncode == 0 else "先 control_fy.py serve start"})


def cmd_cleanup(dry):
    """收尾：只清无头浏览器残留进程；证据目录 docs/evidence/ 永不触碰。"""
    marker = "remote-debugging-port"
    if sys.platform == "win32":
        query = (f"Get-CimInstance Win32_Process -Filter \"Name='msedge.exe'\" | "
                 f"Where-Object {{$_.CommandLine -like '*{marker}*'}}")
        if dry:
            r = subprocess.run(["powershell", "-NoProfile", "-Command",
                                query + " | Select-Object -ExpandProperty ProcessId"],
                               capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=30)
            out({"ok": True, "dry_run": True, "would_kill": r.stdout.split()})
        subprocess.run(["powershell", "-NoProfile", "-Command",
                        query + " | ForEach-Object { Stop-Process -Id $_.ProcessId -Force }"],
                       capture_output=True, timeout=30)
        out({"ok": True, "killed": "headless msedge (marker: " + marker + ")",
             "evidence_kept": EVIDENCE_DIR})
    if dry:
        out({"ok": True, "dry_run": True, "would_kill": f"pkill -f {marker}"})
    subprocess.run(["pkill", "-f", marker], capture_output=True, timeout=15)
    out({"ok": True, "killed": f"pkill -f {marker}", "evidence_kept": EVIDENCE_DIR})


HELP = __doc__


def main():
    a = sys.argv[1:]
    if not a or a[0] in ("-h", "--help"):
        print(HELP)
        return
    cmd, rest = a[0], a[1:]
    dry = "--dry-run" in rest
    rest = [x for x in rest if x != "--dry-run"]
    if cmd == "serve":
        cmd_serve(rest[0] if rest else "status", dry)
    elif cmd == "doctor":
        cmd_doctor()
    elif cmd == "drive":
        page = rest[0] if rest else "index.html"
        w = rest[rest.index("--wait") + 1] if "--wait" in rest else None
        t = int(rest[rest.index("--timeout") + 1]) if "--timeout" in rest else 45
        cmd_drive(page, w, t)
    elif cmd == "screenshot":
        if len(rest) < 2:
            fail("参数不足", "screenshot <page> <out.png> [--wait EXPR] [--click CSS选择器] [--viewport WxH[@scale]]")
        w = rest[rest.index("--wait") + 1] if "--wait" in rest else None
        k = rest[rest.index("--click") + 1] if "--click" in rest else None
        vp = None
        if "--viewport" in rest:
            spec = rest[rest.index("--viewport") + 1]
            try:
                dim, _, sc = spec.partition("@")
                vw, vh = (int(x) for x in dim.lower().split("x"))
                vp = (vw, vh, vw < 700, int(sc or 2))   # 手机宽度默认按触屏模拟、2x 截图
            except Exception:
                fail("--viewport 格式应为 390x844 或 390x844@2", "例：--viewport 390x844@2（默认即 @2）")
        cmd_screenshot(rest[0], rest[1], w, k, vp)
    elif cmd == "perf":
        cmd_perf(rest[0] if rest else "index.html")
    elif cmd == "cleanup":
        cmd_cleanup(dry)
    else:
        fail(f"未知子命令 {cmd}", "看 --help；六个子命令：serve doctor drive screenshot perf cleanup")


if __name__ == "__main__":
    try:
        main()
    except SystemExit:
        raise
    except Exception as e:
        fail(f"{type(e).__name__}: {e}", "看 --help 或 SKILL.md（.zcode/skills/verify-fy/）")
