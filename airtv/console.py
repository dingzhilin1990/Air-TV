"""手机端控制台：一台手机浏览器连到 PC，看体检、拍快照、回滚。

为什么是网页不是 APK：手机要直接跟电视说 ADB，得自己实现 ADB 协议栈
（RSA 握手 + 配对 + 传输），按周算；而这个控制台复用 PC 上已经调好的 adb，
今天就能用，iOS / 安卓通吃，还不用签名分发。
"""
from __future__ import annotations

import html
import json
import os
import secrets
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, Optional, Tuple

from . import qr, recon, restore, risk, verify

MAX_BODY = 4 * 1024
DEFAULT_PORT = 8899


def _lan_ip() -> str:
    """本机在局域网里的地址（连一下外部地址但不发数据）。"""
    import socket
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


def _style() -> str:
    # 深空蓝 · 玻璃冷光（docs/DESIGN-SYSTEM.md 的 DARK 皮肤）
    return (
        ":root{--bg0:#050D19;--bg1:#08182B;--glass:rgba(24,54,86,.55);"
        "--hair:rgba(126,182,246,.16);--ink:#EAF3FF;--ink2:#B7CCE2;--ink3:#7E97B2;"
        "--seal:#4FA8F5}"
        "*{box-sizing:border-box;-webkit-tap-highlight-color:transparent}"
        "body{margin:0;padding:16px 14px 28px;font-family:-apple-system,'PingFang SC',"
        "'Microsoft YaHei',sans-serif;color:var(--ink);line-height:1.55;"
        "background:radial-gradient(900px 520px at 50% -18%,rgba(58,132,214,.34),"
        "transparent 62%),linear-gradient(180deg,var(--bg1),var(--bg0) 60%,#040A13)}"
        ".wrap{max-width:520px;margin:0 auto}"
        ".head{display:flex;align-items:baseline;justify-content:space-between;margin:6px 2px 16px}"
        ".brand{font-size:11px;letter-spacing:.26em;color:var(--ink3)}"
        ".clock{font-family:'Songti SC',serif;font-size:34px;line-height:1}"
        ".card{background:var(--glass);border:1px solid var(--hair);border-radius:16px;"
        "padding:16px;margin-bottom:12px;backdrop-filter:blur(10px);"
        "box-shadow:inset 0 1px 0 rgba(255,255,255,.06)}"
        ".row{display:flex;align-items:center;gap:12px}"
        ".ring{width:76px;height:76px;border-radius:50%;flex:0 0 76px;display:grid;"
        "place-items:center;font-size:22px;font-weight:600;"
        "background:conic-gradient(var(--seal) var(--deg,0deg),rgba(126,182,246,.14) 0)}"
        ".ring i{width:60px;height:60px;border-radius:50%;background:#0B2138;"
        "display:grid;place-items:center;font-style:normal}"
        ".t1{font-size:15px;font-weight:600}.t2{font-size:12px;color:var(--ink3);margin-top:3px}"
        ".stats{display:flex;gap:8px;margin-top:14px}"
        ".stat{flex:1;text-align:center;border-radius:12px;padding:10px 4px;"
        "background:rgba(12,32,54,.55);border:1px solid var(--hair)}"
        ".stat b{display:block;font-size:18px}.stat span{font-size:11px;color:var(--ink3)}"
        ".acts{display:grid;grid-template-columns:1fr 1fr;gap:10px}"
        "button{font:inherit;color:var(--ink);background:rgba(12,32,54,.75);"
        "border:1px solid var(--hair);border-radius:14px;padding:16px 10px;font-size:15px;"
        "min-height:56px;transition:transform .12s,border-color .12s}"
        "button:active{transform:scale(.97);border-color:var(--seal)}"
        "button.primary{border-color:var(--seal);color:#fff;background:rgba(79,168,245,.18)}"
        "button.wide{grid-column:1/-1}"
        "button[disabled]{opacity:.5}"
        "ul{list-style:none;padding:0;margin:0}"
        "li{padding:9px 0;border-bottom:1px solid rgba(126,182,246,.09);font-size:13px;"
        "display:flex;justify-content:space-between;gap:10px}"
        "li:last-child{border:0}"
        ".ok{color:#48C9A9}.bad{color:#E8558F}.dim{color:var(--ink3)}"
        ".toast{position:fixed;left:50%;bottom:22px;transform:translateX(-50%);"
        "background:rgba(12,32,54,.95);border:1px solid var(--hair);border-radius:12px;"
        "padding:10px 16px;font-size:13px;opacity:0;transition:opacity .2s;pointer-events:none}"
        ".toast.on{opacity:1}"
    )


def _page(token: str, mock: Optional[Dict] = None) -> str:
    """单页应用。所有数据走 /api/*，不内联任何设备状态。"""
    js = """
const T = new URLSearchParams(location.search).get('t');
const MOCK = %s;
const $ = (id) => document.getElementById(id);
function toast(m){const t=$('toast');t.textContent=m;t.classList.add('on');
  setTimeout(()=>t.classList.remove('on'),1800);}
function paint(st){
  $('model').textContent = st.device.model || '未连接';
  $('meta').textContent = st.device.model
    ? `${st.device.brand||''} · Android ${st.device.android||'?'} · ${st.device.serial}`
    : '先 airtv connect <电视IP>';
  const deg = (st.health.score/100)*360;
  $('ring').style.setProperty('--deg', deg+'deg');
  $('score').textContent = st.health.score;
  $('g').textContent = st.packages.green; $('y').textContent = st.packages.yellow;
  $('r').textContent = st.packages.red;  $('f').textContent = st.packages.forbidden;
  $('checks').innerHTML = st.health.checks.map(c =>
    `<li><span>${c.name}</span><span class="${c.passed?'ok':'bad'}">${c.passed?'通过':'未过'}</span></li>`
  ).join('');
  $('snap').textContent = st.snapshot.last || '还没有快照';
}
async function call(path, body){
  const r = await fetch(path + (path.includes('?')?'&':'?') + 't=' + T,
    {method: body ? 'POST' : 'GET', headers:{'Content-Type':'application/json'},
     body: body ? JSON.stringify(body) : undefined});
  if (!r.ok) throw new Error((await r.text()) || r.status);
  return r.json();
}
async function refresh(){
  if (MOCK) { paint(MOCK); return; }
  try { paint(await call('/api/status')); } catch(e){ toast('读取失败：'+e.message); }
}
function busy(b, on){ b.disabled = on; }
document.querySelectorAll('[data-act]').forEach(b => {
  b.onclick = async () => {
    const act = b.dataset.act; busy(b, true);
    if (MOCK) { toast('演示模式：需要 airtv serve 才能执行'); busy(b, false); return; }
    try {
      if (act === 'verify') { const r = await call('/api/verify', {});
        toast(`体检完成 ${r.score}/100`); }
      if (act === 'snapshot') { const r = await call('/api/snapshot', {});
        toast('快照：' + r.file); }
      if (act === 'restore') { if (!confirm('恢复最近一次快照？会启用被禁的包。')) return;
        const r = await call('/api/restore', {confirm: true});
        toast('已恢复 ' + r.count + ' 个包'); }
      await refresh();
    } catch(e){ toast('失败：' + e.message); } finally { busy(b, false); }
  };
});
refresh();
setInterval(() => { const d=new Date();
  document.querySelector('.clock').textContent =
    String(d.getHours()).padStart(2,'0')+':'+String(d.getMinutes()).padStart(2,'0');
}, 1000);
"""
    body = (
        "<div class=wrap>"
        "<div class=head><div><div class=clock>--:--</div>"
        "<div class=t2>Air-TV 控制台</div></div><div class=brand>AIR · TV</div></div>"
        "<div class=card><div class=row>"
        "<div class=ring id=ring><i><span id=score>--</span></i></div>"
        "<div><div class=t1 id=model>读取中…</div><div class=t2 id=meta></div></div></div>"
        "<div class=stats>"
        "<div class=stat><b id=g>–</b><span>可清</span></div>"
        "<div class=stat><b id=y>–</b><span>待定</span></div>"
        "<div class=stat><b id=r>–</b><span>谨慎</span></div>"
        "<div class=stat><b id=f>–</b><span>禁卸</span></div>"
        "</div></div>"
        "<div class=card><div class=acts>"
        "<button class=primary data-act=verify>体检</button>"
        "<button data-act=snapshot>拍快照</button>"
        "<button class=wide data-act=restore>恢复最近快照</button>"
        "</div><div class=t2 style='margin-top:12px'>最近快照：<span id=snap>–</span></div></div>"
        "<div class=card><div class=t2 style='margin-bottom:6px'>检查项</div>"
        "<ul id=checks><li><span class=dim>读取中…</span></li></ul></div>"
        "<div class=t2 style='text-align:center;margin-top:6px'>"
        "手机与电脑需在同一 Wi-Fi · 关闭页面即失效</div>"
        "</div><div class=toast id=toast></div>"
        "<script>%s</script>" % (js % json.dumps(mock, ensure_ascii=False) if mock else js % "null")
    )
    return ("<!doctype html><html lang=zh-CN><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1,"
            "viewport-fit=cover'><meta name=theme-color content='#08182B'>"
            "<title>Air-TV</title><style>%s</style></head><body>%s</body></html>"
            % (_style(), body))


def status(adb, state_dir: str = ".airtv") -> Dict:
    """一次性聚合手机首屏需要的数据。"""
    prof = recon.probe(adb)
    entries = recon.build_entries(adb, None, risk.Classifier())
    counts = {"green": 0, "yellow": 0, "red": 0, "forbidden": 0}
    for e in entries:
        counts[e.risk] = counts.get(e.risk, 0) + 1
    rep = verify.run(adb, screenshot=False)
    snaps = sorted(f for f in os.listdir(state_dir) if f.startswith("snapshot-")) \
        if os.path.isdir(state_dir) else []
    return {
        "device": {"model": prof.model, "brand": prof.brand,
                   "android": prof.android, "serial": prof.serial},
        "health": {"score": rep.score, "checks": [c.to_dict() for c in rep.checks]},
        "packages": counts,
        "snapshot": {"last": snaps[-1] if snaps else ""},
        "server": {"time": int(time.time())},
    }


def take_snapshot(adb, state_dir: str = ".airtv") -> str:
    prof = recon.probe(adb)
    entries = recon.build_entries(adb, None, risk.Classifier())
    return os.path.basename(restore.create(adb, prof, entries, state_dir))


def restore_last(adb, state_dir: str = ".airtv") -> int:
    snaps = sorted(f for f in os.listdir(state_dir) if f.startswith("snapshot-")) \
        if os.path.isdir(state_dir) else []
    if not snaps:
        raise RuntimeError("没有可用快照")
    with open(os.path.join(state_dir, snaps[-1]), encoding="utf-8") as f:
        data = json.load(f)
    results = restore.restore(adb, data, logger=lambda *_: None)
    return sum(1 for v in results.values() if not str(v).startswith(("失败", "跳过")))


def build_server(adb, state_dir: str = ".airtv", port: int = DEFAULT_PORT,
                 bind: str = "", token: str = ""):
    """返回 (httpd, token, url)。测试用 port=0 拿随机端口。"""
    token = token or secrets.token_urlsafe(6)
    store = {"state": state_dir}

    class Handler(BaseHTTPRequestHandler):
        server_version = "airtv-console"

        def _authed(self) -> bool:
            q = urllib.parse.urlparse(self.path).query
            return urllib.parse.parse_qs(q).get("t", [""])[0] == token

        def _send(self, code: int, body: bytes, ctype: str) -> None:
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def _json(self, obj, code: int = 200) -> None:
            self._send(code, json.dumps(obj, ensure_ascii=False).encode(), "application/json")

        def log_message(self, *args):     # 别把 token 打进日志
            return

        def do_GET(self):
            path = urllib.parse.urlparse(self.path).path
            if path == "/":
                if not self._authed():
                    self._send(403, b"token invalid", "text/plain; charset=utf-8")
                    return
                self._send(200, _page(token).encode(), "text/html; charset=utf-8")
                return
            if path == "/qr.svg":
                if not self._authed():
                    self._send(403, b"token invalid", "text/plain; charset=utf-8")
                    return
                host = self.headers.get("Host") or "127.0.0.1"
                svg = qr.svg("http://%s/?t=%s" % (host, token))
                self._send(200, svg.encode(), "image/svg+xml; charset=utf-8")
                return
            if path == "/api/status":
                if not self._authed():
                    self._json({"error": "token invalid"}, 403)
                    return
                try:
                    self._json(status(adb, store["state"]))
                except Exception as e:                      # noqa: BLE001 - 回给手机看
                    self._json({"error": str(e)}, 500)
                return
            self._send(404, b"not found", "text/plain; charset=utf-8")

        def do_POST(self):
            path = urllib.parse.urlparse(self.path).path
            if not self._authed():
                self._json({"error": "token invalid"}, 403)
                return
            length = int(self.headers.get("Content-Length") or 0)
            raw = self.rfile.read(min(length, MAX_BODY)) if length else b"{}"
            try:
                body = json.loads(raw or b"{}")
            except json.JSONDecodeError:
                self._json({"error": "bad json"}, 400)
                return

            if path == "/api/verify":
                rep = verify.run(adb, screenshot=True)
                self._json({"score": rep.score,
                            "checks": [c.to_dict() for c in rep.checks]})
            elif path == "/api/snapshot":
                self._json({"file": take_snapshot(adb, store["state"])})
            elif path == "/api/restore":
                if not body.get("confirm"):
                    self._json({"error": "需要 confirm"}, 400)
                    return
                self._json({"count": restore_last(adb, store["state"])})
            else:
                self._send(404, b"not found", "text/plain; charset=utf-8")

    httpd = ThreadingHTTPServer((bind or "0.0.0.0", port), Handler)
    host = bind or _lan_ip()
    url = "http://%s:%d/?t=%s" % (host, httpd.server_address[1], token)
    return httpd, token, url


def serve(adb, state_dir: str = ".airtv", port: int = DEFAULT_PORT,
          bind: str = "", token: str = "", logger=print) -> int:
    httpd, _, url = build_server(adb, state_dir, port, bind, token)
    logger("手机控制台已启动（同一 Wi-Fi 下用手机打开）：")
    logger("  " + url)
    try:
        logger("\n手机相机扫这个（或电脑浏览器打开 " + url.rsplit("/?", 1)[0] + "/qr.svg?t=… 看大图）：\n")
        logger(qr.ascii(url))
    except Exception:                      # 二维码失败不影响服务
        pass
    logger("按 Ctrl+C 停止")
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger("\n已停止")
    finally:
        httpd.server_close()
    return 0
