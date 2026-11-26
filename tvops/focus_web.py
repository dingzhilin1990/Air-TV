"""Focus 的手机答题页（局域网 HTTP，零第三方依赖）。

为什么要有它：电视端不做 App（没有构建链、也无法验证），所以"答题"这一步
放在手机上——家长/孩子扫一眼网址就能答，不用抢遥控器，也不用在电视上装东西。

安全边界（照 Free My TV 的思路，不是抄代码）：
  · 每个进程随机 token，所有请求必须带；不带一律 403
  · 校验 Host 头，防 DNS rebinding（只接受本机绑定地址 + localhost）
  · 只绑定指定网卡，默认不是 0.0.0.0；要全网卡必须显式 --bind 0.0.0.0
  · POST body 限长，路由白名单，无文件读取
  · 只做两件事：出题、放行；不提供任何"关守护"的口子（那要走密码 + CLI）
"""
from __future__ import annotations

import html
import json
import secrets
import socket
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Dict, List, Optional

from . import focus

MAX_BODY = 8 * 1024
SESSION_TTL_SECONDS = 30 * 60

_STYLE = """
body{font-family:-apple-system,"PingFang SC","Microsoft YaHei",sans-serif;
background:#f6f7f9;color:#1c1f23;margin:0;padding:18px;line-height:1.6}
.card{background:#fff;border-radius:14px;padding:18px 16px;margin:0 auto 14px;
max-width:520px;box-shadow:0 1px 3px rgba(0,0,0,.08)}
h1{font-size:20px;margin:0 0 6px}h2{font-size:17px;margin:14px 0 8px}
.muted{color:#6b7280;font-size:13px}
.opt{display:block;border:1px solid #d7dbe0;border-radius:10px;padding:12px 14px;
margin:8px 0;font-size:16px}
.opt input{margin-right:8px;transform:scale(1.15)}
.btn{display:block;width:100%;box-sizing:border-box;background:#1f6feb;color:#fff;
border:0;border-radius:10px;padding:14px;font-size:16px;margin-top:12px}
.btn.ghost{background:#eef1f5;color:#1c1f23}
.btn.danger{background:#c2410c}
.ok{color:#16794a;font-weight:600}.bad{color:#b42318;font-weight:600}
input[type=password],input[type=text]{width:100%;box-sizing:border-box;padding:12px;
border:1px solid #d7dbe0;border-radius:10px;font-size:16px}
ul{padding-left:20px}
"""


def _page(title: str, body: str) -> str:
    return ("<!doctype html><html lang=zh-CN><head><meta charset=utf-8>"
            "<meta name=viewport content='width=device-width,initial-scale=1'>"
            "<title>%s</title><style>%s</style></head><body>%s</body></html>"
            % (html.escape(title), _STYLE, body))


def lan_ip() -> str:
    """取本机在局域网里的地址（连一下外部地址但不发数据）。"""
    s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        s.connect(("8.8.8.8", 80))
        return s.getsockname()[0]
    except OSError:
        return "127.0.0.1"
    finally:
        s.close()


class _Sessions:
    def __init__(self):
        self._d: Dict[str, Dict] = {}
        self._lock = threading.Lock()

    def create(self, questions: List[Dict]) -> str:
        sid = secrets.token_urlsafe(8)
        with self._lock:
            self._d[sid] = {"q": questions, "i": 0, "answers": [], "ts": time.time()}
        return sid

    def get(self, sid: str) -> Optional[Dict]:
        with self._lock:
            s = self._d.get(sid)
            if not s:
                return None
            if time.time() - s["ts"] > SESSION_TTL_SECONDS:
                self._d.pop(sid, None)
                return None
            return s

    def drop(self, sid: str) -> None:
        with self._lock:
            self._d.pop(sid, None)


def build_server(adb, policy: Dict, state_path: str, port: int = 8890,
                 bind: str = "", token: str = ""):
    """构造 HTTP 服务，返回 (httpd, token, url)。测试用 port=0 拿随机端口。"""
    token = token or secrets.token_urlsafe(6)
    host_ip = bind or lan_ip()
    allowed_hosts = {
        "%s:%d" % (host_ip, port), "localhost:%d" % port, "127.0.0.1:%d" % port,
    }
    sessions = _Sessions()
    quiz_cfg = policy.get("quiz") or {}
    grade = int((policy.get("child") or {}).get("grade", 3))
    bank_path = quiz_cfg.get("bank", "profiles/focus-bank.sample.jsonl")
    n_q = int(quiz_cfg.get("questions", 3))
    ratio = float(quiz_cfg.get("pass_ratio", 0.6))
    unlock_min = int(policy.get("unlock_minutes", 20))
    bank = focus.load_bank(bank_path)

    class Handler(BaseHTTPRequestHandler):
        server_version = "tvops-focus"

        def log_message(self, fmt, *args):   # 静音默认访问日志
            return

        # ---- 工具 ----
        def _send(self, code: int, body: str) -> None:
            data = body.encode("utf-8")
            self.send_response(code)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(data)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            self.end_headers()
            self.wfile.write(data)

        def _redirect(self, location: str) -> None:
            self.send_response(303)
            self.send_header("Location", location)
            self.send_header("Content-Length", "0")
            self.end_headers()

        def _host_ok(self) -> bool:
            host = (self.headers.get("Host") or "").strip().lower()
            return host in allowed_hosts

        def _token_ok(self, qs: Dict) -> bool:
            got = (qs.get("t") or [""])[0]
            return bool(got) and secrets.compare_digest(got, token)

        def _read_form(self) -> Dict:
            try:
                length = int(self.headers.get("Content-Length") or 0)
            except ValueError:
                return {}
            if length <= 0 or length > MAX_BODY:
                return {}
            raw = self.rfile.read(length)
            return urllib.parse.parse_qs(raw.decode("utf-8", "replace"))

        # ---- 页面 ----
        def _home(self, msg: str = "") -> str:
            st = focus.load_state(state_path)
            d = focus.decide(policy, st)
            state_txt = "当前可看" if d.allowed else "已限制"
            extra = ("<p class=muted>%s · %s</p>" % (state_txt, html.escape(d.detail)))
            body = ("<div class=card><h1>看电视之前，先答几道题</h1>%s"
                    "<p class=muted>答对 %d 题里的 %d 题就能继续看 %d 分钟。</p>"
                    "<form method=post action='/start?t=%s'>"
                    "<button class=btn>开始答题</button></form></div>"
                    "<div class=card><h2>家长</h2>"
                    "<p class=muted>立即上锁需要密码；恢复全部请用电脑运行 "
                    "<code>tvops focus reset</code>。</p>"
                    "<form method=post action='/parent?t=%s'>"
                    "<input type=password name=pw placeholder='家长密码' autocomplete=off>"
                    "<button class='btn danger'>立即上锁</button></form>%s</div>"
                    % (extra, n_q, max(1, int(round(n_q * ratio))), unlock_min,
                       token, token, msg))
            return _page("答题解锁", body)

        def _quiz_page(self, sid: str, msg: str = "") -> str:
            s = sessions.get(sid)
            if not s:
                return self._home("<p class=bad>这次答题已过期，请重新开始。</p>")
            q = s["q"][s["i"]]
            opts = "".join(
                "<label class=opt><input type=radio name=a value=%d required>%s</label>"
                % (i, html.escape(str(o)))
                for i, o in enumerate(q.get("options") or []))
            body = ("<div class=card><h1>第 %d / %d 题</h1>"
                    "<p style='font-size:18px'>%s</p>%s"
                    "<form method=post action='/answer?t=%s&sid=%s'>"
                    "<button class=btn>提交</button></form>%s</div>"
                    % (s["i"] + 1, len(s["q"]), html.escape(str(q.get("q"))),
                       opts, token, sid, msg))
            return _page("第 %d 题" % (s["i"] + 1), body)

        # ---- 路由 ----
        def do_GET(self):
            if not self._host_ok():
                return self._send(403, _page("403", "<div class=card>Host 不被允许</div>"))
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if not self._token_ok(qs):
                return self._send(403, _page("403", "<div class=card>链接无效或已过期</div>"))

            if parsed.path in ("/", "/index.html"):
                return self._send(200, self._home())
            if parsed.path == "/quiz":
                sid = (qs.get("sid") or [""])[0]
                return self._send(200, self._quiz_page(sid))
            if parsed.path == "/status":
                st = focus.load_state(state_path)
                d = focus.decide(policy, st)
                payload = json.dumps({
                    "allowed": d.allowed, "reason": d.reason,
                    "remaining_seconds": d.remaining_seconds,
                    "unlock_until": d.unlock_until,
                }, ensure_ascii=False)
                data = payload.encode()
                self.send_response(200)
                self.send_header("Content-Type", "application/json; charset=utf-8")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)
                return
            return self._send(404, _page("404", "<div class=card>没有这个页面</div>"))

        def do_POST(self):
            if not self._host_ok():
                return self._send(403, _page("403", "<div class=card>Host 不被允许</div>"))
            parsed = urllib.parse.urlparse(self.path)
            qs = urllib.parse.parse_qs(parsed.query)
            if not self._token_ok(qs):
                return self._send(403, _page("403", "<div class=card>链接无效或已过期</div>"))
            form = self._read_form()

            if parsed.path == "/start":
                questions = focus.pick_questions(bank, grade, n_q)
                sid = sessions.create(questions)
                return self._redirect("/quiz?t=%s&sid=%s" % (token, sid))

            if parsed.path == "/answer":
                sid = (qs.get("sid") or [""])[0]
                s = sessions.get(sid)
                if not s:
                    return self._send(200, self._home("<p class=bad>答题已过期，请重新开始。</p>"))
                raw = (form.get("a") or ["-1"])[0]
                try:
                    ans = int(raw)
                except ValueError:
                    ans = -1
                s["answers"].append(ans)
                s["i"] += 1
                if s["i"] < len(s["q"]):
                    return self._send(200, self._quiz_page(sid))

                passed, correct, details = focus.grade_answers(s["q"], s["answers"], ratio)
                sessions.drop(sid)
                return self._send(200, self._result(passed, correct, len(s["q"]), details))

            if parsed.path == "/parent":
                pw = (form.get("pw") or [""])[0]
                if not focus.verify_password(pw, policy.get("password_hash", "")):
                    return self._send(200, self._home("<p class=bad>密码不对。</p>"))
                res = focus.lock(adb, policy, logger=lambda *_: None, state_path=state_path)
                st = focus.load_state(state_path)
                focus.mark_locked(st, state_path, "parent")
                return self._send(200, self._home(
                    "<p class=ok>已上锁 %d 个应用。</p>" % len(res["locked"])))

            return self._send(404, _page("404", "<div class=card>没有这个页面</div>"))

        def _result(self, passed: bool, correct: int, total: int,
                    details: List[Dict]) -> str:
            rows = []
            for d in details:
                mark = "<span class=ok>对</span>" if d["ok"] else "<span class=bad>错</span>"
                rows.append("<li>%s %s%s</li>" % (
                    mark, html.escape(str(d["q"])),
                    ("　<span class=muted>答案：%s</span>"
                     % html.escape(str(d["answer"]))) if not d["ok"] else ""))
            if passed:
                res = focus.unlock(adb, policy, unlock_min,
                                   focus.load_state(state_path), state_path,
                                   logger=lambda *_: None)
                tip = ("<p class=ok>答对 %d/%d，已放行 %d 分钟。</p>"
                       "<p class=muted>到期时间 %s</p>"
                       % (correct, total, unlock_min, html.escape(res["unlock_until"][11:16])))
            else:
                need = max(1, int(round(total * ratio)))
                tip = ("<p class=bad>答对 %d/%d，需要 %d 题。再来一组吧。</p>"
                       % (correct, total, need))
            body = ("<div class=card><h1>结果</h1>%s<ul>%s</ul>"
                    "<form method=post action='/start?t=%s'>"
                    "<button class=btn>%s</button></form></div>"
                    % (tip, "".join(rows), token, "再来一组" if not passed else "关闭"))
            return _page("结果", body)

    httpd = ThreadingHTTPServer((host_ip, port), Handler)
    real_host, real_port = httpd.server_address[0], httpd.server_address[1]
    allowed_hosts.update({"%s:%d" % (real_host, real_port), "127.0.0.1:%d" % real_port,
                          "localhost:%d" % real_port})
    url = "http://%s:%d/?t=%s" % (real_host, real_port, token)
    return httpd, token, url


def serve(adb, policy: Dict, state_path: str, port: int = 8890,
          bind: str = "", logger=print) -> None:
    httpd, token, url = build_server(adb, policy, state_path, port, bind)
    logger("=" * 64)
    logger("手机打开这个地址答题（同一 Wi-Fi）：")
    logger("  " + url)
    logger("家长密码可在这里立即上锁；恢复全部请用 tvops focus reset")
    logger("Ctrl+C 结束。token 每次启动都会变，别把链接发到群里。")
    logger("=" * 64)
    try:
        httpd.serve_forever()
    except KeyboardInterrupt:
        logger("\n已停止答题页。")
    finally:
        httpd.server_close()
