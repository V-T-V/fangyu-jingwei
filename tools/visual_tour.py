# -*- coding: utf-8 -*-
"""视觉巡游：按预设驱动全站界面态并逐张截图取证（2026-11-29 自 D:/Temp 巡游脚本固化）。

用法：python tools/visual_tour.py [fast|desktop|mobile|wide|3d|3dm] [--out DIR]

预设：fast 8 态快速抽检 · desktop 28 态全量 · mobile 390×844 19 态 ·
      wide 1920×9 态 · 3d 5 态 · 3dm 手机三维 3 态。
证据：docs/evidence/tour/<preset>/*.png（cleanup 不碰 docs/evidence/）。

两道硬断言（任一不过即非零退出——2026-11-24 实录的两类截图事故）：
1. 视口稳定：本轮所有 PNG 尺寸必须等于预设视口——曾有无头浏览器在页面打开约
   一分钟后往内容区塞自己的界面，此后截图全部变矮（808→774）；
2. 左缘蓝竖条：5×44px 的 #1A73E8 合成残迹（与页面内容无关、重载不消失），
   需 Pillow 逐像素扫描——未装 Pillow 则此检查跳过并在汇总注明。

配套纪律（来自同批实测）：进入 CDP 上下文只完成导航，**必须先 c.wait_ready()**
再做任何交互；截图尺寸异常时先用 fromSurface:false / innerHeight 分辨浏览器侧
与页面侧。
"""
import os
import struct
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from control_fy import CDP

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
OUT_BASE = os.path.join(ROOT, "docs", "evidence", "tour")

P_SHAN = "(()=>{const p=FY.provinces.find(x=>x.id==='shandong');const u=p.fu.find(x=>x.n==='济南府');window.__P=p;window.__U=u;return 1})()"
BOOT_OK = "typeof dismissBoot === 'function'"
ENTER = "document.querySelector('#boot').click()"

SHOTS = {
  "desktop": [
    ("d01-boot", None, BOOT_OK, 4),
    ("d02-intro", ENTER, "document.getElementById('skipIntro')", 2.2),
    ("d03-overview", "document.getElementById('skipIntro').click()", None, 7),
    ("d04-prov", "selectProv('shandong')", None, 7),
    ("d05-fu", P_SHAN + ";openFu(__P,__U)", "document.getElementById('panel').classList.contains('open')", 2.5),
    ("d06-zoom8", "hidePanel();selectProv(null);map.setView([36.45,117.75],8)", None, 9),
    ("d07-zoom10", "map.setView([36.67,117.15],10)", None, 9),
    ("d08-back5", "map.setView([31.4,114.0],5)", None, 7),
    ("d09-search", "(function(){const si=document.getElementById('search');si.value='武昌';si.dispatchEvent(new Event('input'));return 1})()", "document.querySelectorAll('#sresults .sr').length>0", 1.5),
    ("d10-xingshi", "(function(){document.getElementById('sresults').classList.remove('open');document.activeElement.blur();return setMode('形势')})()", "document.body.classList.contains('m-形势')", 3),
    ("d11-era8", "buildEra(8);openEra(8);highlightRail('形势',8)", None, 2.5),
    ("d12-era-card", "document.getElementById('eralab') ? document.getElementById('eralab').click() : (function(){const r=document.querySelector('#raillist .ri.on'); if(r) r.click(); return 1})()", "document.getElementById('panel').classList.contains('open')", 2.5),
    ("d13-chuandu", "hidePanel();setMode('川渎')", "document.body.classList.contains('m-川渎')", 3.5),
    ("d14-river", "(()=>{const r=buildRivers('大江');openRiver(r);return 1})()", "document.getElementById('panel').classList.contains('open')", 2.5),
    ("d15-wenxin", "hidePanel();setMode('舆图');document.getElementById('wenxinlink').click()", "document.getElementById('panel').classList.contains('open') && document.getElementById('pbody').textContent.length>400", 7),
    ("d16-analytics", "hidePanel();document.getElementById('analyticslink').click()", "document.getElementById('pbody').textContent.length>300", 3.5),
    ("d17-bian", "hidePanel();document.getElementById('bianlink').click()", "document.getElementById('pbody').textContent.length>300", 3),
    ("d18-xrev", "hidePanel();document.getElementById('xrevlink').click()", "document.getElementById('pbody').textContent.length>300", 4),
    ("d19-reader", "hidePanel();openFuText(__P,__U)", "document.querySelectorAll('#pbody .tp').length>3", 2.5),
    ("d20-reader-scrolled", "(function(){const t=document.querySelectorAll('#pbody .tp');if(t[6])t[6].scrollIntoView({block:'start'});return 1})()", None, 1.5),
    ("d21-night", "document.getElementById('tnight').click()", None, 1.8),
    ("d22-night-map", "document.getElementById('tnight').click();hidePanel()", None, 2.5),
    ("d23-about", "openAbout()", "document.getElementById('panel').classList.contains('open')", 2),
    ("d24-table", "openTable('xian')", "document.getElementById('tfilter')", 2.5),
    ("d25-measure", "(function(){hidePanel();const mc=document.getElementById('map');const b=mc.getBoundingClientRect();const f=(x,y)=>mc.dispatchEvent(new MouseEvent('click',{clientX:b.left+b.width*x,clientY:b.top+b.height*y,shiftKey:true,bubbles:true}));f(0.3,0.4);f(0.62,0.62);return 1})()", None, 2),
    ("d26-imagery", "setBasemap('imagery')", None, 9),
    ("d27-imagery-zoom", "map.setView([34.5,110.2],7)", None, 9),
    ("d28-physical-back", "setBasemap('physical')", None, 7),
  ],
  "3d": [
    ("t01-3d-open", None, None, 9),
    ("t02-3d-scene", "(function(){const s=document.getElementById('scenes');s.selectedIndex=1;s.dispatchEvent(new Event('change'));return 1})()", None, 7),
    ("t03-3d-era", "(function(){const e=document.getElementById('erarange');e.value='8';e.dispatchEvent(new Event('input',{bubbles:true}));return 1})()", None, 5),
    ("t04-3d-era-card", "document.getElementById('eralab').click()", "document.getElementById('card3d').classList.contains('open')", 2.5),
    ("t05-3d-header", "(function(){document.getElementById('narrbtn').click();document.getElementById('mentbtn').click();return 1})()", None, 1),
  ],
  "mobile": [
    ("m01-boot", None, BOOT_OK, 3),
    ("m02-intro", ENTER, "document.getElementById('skipIntro')", 2.2),
    ("m03-overview", "document.getElementById('skipIntro').click()", None, 7),
    ("m04-prov", "selectProv('henan')", None, 7),
    ("m05-fu", "(()=>{const p=FY.provinces.find(x=>x.id==='henan');window.__P=p;window.__U=p.fu.find(x=>x.n==='开封府');openFu(__P,__U);return 1})()", "document.getElementById('panel').classList.contains('open')", 2.5),
    ("m06-fu-scrolled", "(function(){const b=document.getElementById('pbody');b.scrollTop=b.scrollHeight*0.45;return 1})()", None, 1.2),
    ("m07-reader", "openFuText(__P,__U)", "document.querySelectorAll('#pbody .tp').length>3", 2.5),
    ("m08-search", "hidePanel();(function(){const si=document.getElementById('search');si.value='襄阳';si.dispatchEvent(new Event('input'));return 1})()", "document.querySelectorAll('#sresults .sr').length>0", 1.5),
    ("m09-xingshi", "(function(){document.getElementById('sresults').classList.remove('open');document.activeElement.blur();return setMode('形势')})()", "document.body.classList.contains('m-形势')", 3.5),
    ("m10-chuandu", "setMode('川渎')", "document.body.classList.contains('m-川渎')", 3.5),
    ("m11-wenxin", "setMode('舆图');document.getElementById('wenxinlink').click()", "document.getElementById('panel').classList.contains('open') && document.getElementById('pbody').textContent.length>400", 7),
    ("m12-about", "hidePanel();openAbout()", "document.getElementById('panel').classList.contains('open')", 2),
    ("m13-rail", "hidePanel();document.getElementById('railtoggle').click()", "document.body.classList.contains('rail-open')", 1.2),
    ("m14-era-card", "(function(){document.body.classList.remove('rail-open');setMode('形势');buildEra(8);openEra(8);highlightRail('形势',8);const r=document.querySelector('#raillist .ri.on'); if(r) r.click(); return 1})()", "document.getElementById('panel').classList.contains('open')", 3),
    ("m15-analytics", "(function(){hidePanel();setMode('舆图');document.getElementById('analyticslink').click();return 1})()", "document.getElementById('pbody').textContent.length>300", 3.5),
    ("m16-reader-scrolled", "(function(){hidePanel();openFuText(__P,__U);const t=document.querySelectorAll('#pbody .tp');if(t[6])t[6].scrollIntoView({block:'start'});return 1})()", "document.querySelectorAll('#pbody .tp').length>3", 2.5),
    ("m17-reader-night", "(function(){hidePanel();setMode('舆图');openFuText(__P,__U);document.getElementById('tnight').click();return 1})()", "document.querySelectorAll('#pbody .tp').length>3", 2.5),
    ("m18-table", "(function(){document.getElementById('tnight').click();openTable('xian');return 1})()", "document.getElementById('tfilter')", 2.5),
    ("m19-era8", "(function(){hidePanel();setMode('形势');buildEra(8);openEra(8);highlightRail('形势',8);return 1})()", "document.getElementById('panel').classList.contains('open')", 4),
  ],
  "wide": [
    ("w01-boot", None, BOOT_OK, 3),
    ("w02-intro", ENTER, "document.getElementById('skipIntro')", 2.2),
    ("w03-overview", "document.getElementById('skipIntro').click()", None, 7),
    ("w04-prov", "selectProv('shandong')", None, 7),
    ("w05-fu", P_SHAN + ";openFu(__P,__U)", "document.getElementById('panel').classList.contains('open')", 2.5),
    ("w06-wenxin", "hidePanel();selectProv(null);document.getElementById('wenxinlink').click()", "document.getElementById('pbody').textContent.length>400", 7),
    ("w07-reader", "hidePanel();openFuText(__P,__U)", "document.querySelectorAll('#pbody .tp').length>3", 2.5),
    ("w08-xingshi", "hidePanel();setMode('形势')", "document.body.classList.contains('m-形势')", 3.5),
    ("w09-footer-mid", "setMode('舆图');map.setView([31.4,114.0],5)", None, 7),
  ],
  "3dm": [
    ("u01-3d-open", None, None, 8),
    ("u02-3d-era-card", "(function(){const e=document.getElementById('erarange');e.value='8';e.dispatchEvent(new Event('input',{bubbles:true}));return 1})()", None, 5),
    ("u03-3d-era-card", "document.getElementById('eralab').click()", "document.getElementById('card3d').classList.contains('open')", 2.5),
  ],
}
SHOTS["fast"] = [s for s in SHOTS["desktop"] if s[0] in
                 ("d01-boot", "d03-overview", "d04-prov", "d05-fu", "d11-era8", "d14-river", "d24-table", "d26-imagery")]

PRESETS = {
  "desktop": ("index.html", "window.map && window.map._loaded", 90, None),
  "fast":    ("index.html", "window.map && window.map._loaded", 90, None),
  "mobile":  ("index.html", "window.map && window.map._loaded", 90, (390, 844, True, 2)),
  "wide":    ("index.html", "window.map && window.map._loaded", 90, (1920, 1080, False, 1)),
  "3d":      ("3d.html", "window.__m3ready === true || window.__m3fail", 120, None),
  "3dm":     ("3d.html", "window.__m3ready === true || window.__m3fail", 120, (390, 844, True, 2)),
}


def png_size(path):
    """PNG 尺寸（stdlib：IHDR 固定在文件头，宽度/高度各 4 字节大端）。"""
    with open(path, "rb") as fh:
        head = fh.read(26)
    if len(head) < 24 or head[12:16] != b"IHDR":
        raise ValueError("not a PNG: " + path)
    return struct.unpack(">II", head[16:24])


def blue_strip(path):
    """左上角偏蓝竖条扫描（需 Pillow；缺库返回 None=未检）。"""
    try:
        from PIL import Image
    except ImportError:
        return None
    im = Image.open(path).convert("RGB")
    px = im.load()
    n = 0
    for y in range(min(120, im.size[1])):
        for x in range(min(40, im.size[0])):
            r, g, b = px[x, y]
            if b > 150 and b - r > 70 and b - g > 50:
                n += 1
    return n


def main():
    args = [a for a in sys.argv[1:]]
    out_dir_arg = None
    if "--out" in args:
        out_dir_arg = args[args.index("--out") + 1]
        args = [a for i, a in enumerate(args) if i not in (args.index("--out"), args.index("--out") + 1)]
    preset = args[0] if args else "fast"
    if preset not in PRESETS:
        print("未知预设 %s——可用：%s" % (preset, " ".join(sorted(PRESETS))))
        return 2
    page, wait, timeout, vp = PRESETS[preset]
    exp = (vp[0] * vp[3], vp[1] * vp[3]) if vp else (1416, 808)

    out_dir = out_dir_arg or os.path.join(OUT_BASE, preset)
    os.makedirs(out_dir, exist_ok=True)
    fails = []
    with CDP(page, wait, timeout, viewport=vp) as c:
        c.wait_ready()                      # 上下文只完成导航，交互前必须等就绪
        for name, js, cond, settle in SHOTS[preset]:
            if js:
                try:
                    c.eval(js)
                except Exception as e:
                    print("  ! action error %s: %s" % (name, str(e)[:100]))
                    fails.append(name + ":action")
            ok = True
            if cond:
                t0 = time.time()
                while time.time() - t0 < 30:
                    try:
                        if c.eval("!!(" + cond + ")"):
                            break
                    except Exception:
                        pass
                    time.sleep(0.4)
                else:
                    ok = False
            time.sleep(settle)
            path = os.path.join(out_dir, name + ".png")
            c.screenshot(path)
            size = png_size(path)
            note = "" if ok else "  TIMEOUT"
            if size != exp:
                note += "  SIZE!=%dx%d" % exp
                fails.append(name + ":size")
            n = blue_strip(path)
            if n:
                note += "  BLUE=%d" % n
                fails.append(name + ":blue")
            print("  %-22s %sx%s%s%s" % (name, size[0], size[1], note, "" if n is not None else "  (strip 未检：无 Pillow)"))
    print("done %s · %d 态 · %s" % (preset, len(SHOTS[preset]),
          "PASS" if not fails else "FAIL " + ",".join(fails)))
    print("证据：%s" % out_dir)
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
