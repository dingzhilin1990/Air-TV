"""网络层拦截：本机 HTTP 代理。

设备侧无 root 时（`iptables` / `ndc` / `net.dns1` 全被拒），这是唯一不改系统、
不需要网关权限的拦截手段：让电视走本机代理，按域名/IP 拒绝广告请求。

实测边界（乐视 F55，2026-11-11）：
  ✅ 系统代理对 Java 层生效：stargazer / dc / ark 均被成功拦截
  ✅ APK 下载也会走代理（会以 IP 直连形式出现，如 42.81.254.79）
  ⚠️ 代理不可用时电视会断网 —— 必须保持进程运行，或用完立刻 revert
  ⚠️ 拦不住本地缓存（/fastplay/ 是 root 权限）

用法（库）：
    from tvops import netblock
    netblock.serve(8889, "block")

用法（CLI）：
    tvops proxy serve  --mode block --port 8889
    tvops proxy apply  --host-ip 192.168.0.101 --port 8889
    tvops proxy revert
"""
from __future__ import annotations

import socket
import threading
import time
from typing import Dict, List, Optional

# —— APK 静默下载 / OTA（upgrade-hdtv 是实测发现的真实通道）——
BLOCK_SUFFIX: List[str] = [
    "g3.letv.com",
    "upgrade-hdtv.cp21.ott.cibntv.net",
    "ota-scloud.cp21.ott.cibntv.net",
    "g3cn.cp21.ott.cibntv.net",
    # VAST 广告
    "ark.cp21.ott.cibntv.net",
    "ark.le.com", "ark.letv.com",
    "ark-letv.yysh.mgtv.com", "ark.vmoters.com", "ark.letv-epg.wasu.tv",
    # 上报
    "dc.cp21.ott.cibntv.net", "dc.letv.com", "dev.dc.letv.com",
    # 桌面推广位
    "stargazer-scloud.cp21.ott.cibntv.net",
    "g3com.cp21.ott.cibntv.net",
]

# 备用直连 IP：绕过一切域名规则，实测 42.81.254.79 会被请求
BLOCK_IPS = {
    "42.81.251.166", "42.81.254.79", "101.236.15.233",
    "103.252.206.228", "123.59.177.208",
    "125.36.181.116", "112.57.65.218",
}

# 绝不能拦（拦了桌面白屏 / 掉登录 / 直播不可用）
ALLOW_SUFFIX: List[str] = [
    "api-oeco-itv.cp21.ott.cibntv.net",
    "accounts-scloud.cp21.ott.cibntv.net",
    "d-live-itv.cp21.ott.cibntv.net",
    "membership-scloud.cp21.ott.cibntv.net",
    "vip.open.cp21.ott.cibntv.net",
    "tvp-api.cp21.ott.cibntv.net",
]

_LOCK = threading.Lock()
SEEN: Dict[str, Dict] = {}


def is_blocked(host: str) -> bool:
    h = host.lower().split(":")[0]
    if h in BLOCK_IPS:
        return True
    if any(h == s or h.endswith("." + s) for s in ALLOW_SUFFIX):
        return False
    return any(h == s or h.endswith("." + s) for s in BLOCK_SUFFIX)


def _record(host: str, method: str, blocked: bool, logger) -> None:
    key = host.split(":")[0].lower()
    with _LOCK:
        c = SEEN.setdefault(key, {"n": 0, "blocked": 0, "methods": set()})
        c["n"] += 1
        c["blocked"] += 1 if blocked else 0
        c["methods"].add(method)
    logger("%s %s %s" % ("🚫" if blocked else "  ", method.ljust(7), host))


def _read_head(client: socket.socket) -> bytes:
    client.settimeout(12)
    data = b""
    while b"\r\n\r\n" not in data and len(data) < 16384:
        chunk = client.recv(4096)
        if not chunk:
            break
        data += chunk
    return data


def _relay(a: socket.socket, b: socket.socket) -> None:
    def pump(src, dst):
        try:
            while True:
                data = src.recv(16384)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        finally:
            for s in (dst, src):
                try:
                    s.shutdown(socket.SHUT_RDWR)
                except OSError:
                    pass
    threading.Thread(target=pump, args=(a, b), daemon=True).start()
    pump(b, a)


def _deny(client: socket.socket, method: str) -> None:
    if method == "CONNECT":
        client.sendall(b"HTTP/1.1 403 Forbidden\r\n\r\n")
    else:
        client.sendall(b"HTTP/1.1 403 Forbidden\r\nContent-Length: 0\r\nConnection: close\r\n\r\n")


def _handle(client: socket.socket, mode: str, logger) -> None:
    try:
        head = _read_head(client)
        if not head:
            return
        text = head.split(b"\r\n\r\n")[0].decode("latin-1", "replace")
        parts = text.split("\r\n")[0].split()
        if len(parts) < 3:
            return
        method, target, ver = parts[0], parts[1], parts[2]

        if method == "CONNECT":
            host, _, port_s = target.partition(":")
            port = int(port_s or 443)
            blocked = mode == "block" and is_blocked(host)
            _record(host, method, blocked, logger)
            if blocked:
                _deny(client, method)
                return
            upstream = socket.create_connection((host, port), timeout=12)
            client.sendall(b"HTTP/1.1 200 Connection Established\r\n\r\n")
            _relay(client, upstream)
            upstream.close()
            return

        host, path = "", target
        if target.startswith("http://"):
            rest = target[len("http://"):]
            host, _, path = rest.partition("/")
            path = "/" + path
        else:
            for line in text.split("\r\n")[1:]:
                if line.lower().startswith("host:"):
                    host = line.split(":", 1)[1].strip()
                    break
        if not host:
            _deny(client, method)
            return

        hostname, _, port_s2 = host.partition(":")
        port = int(port_s2 or 80)
        blocked = mode == "block" and is_blocked(hostname)
        _record(host, method, blocked, logger)
        if blocked:
            _deny(client, method)
            return

        upstream = socket.create_connection((hostname, port), timeout=12)
        new_head = "%s %s %s\r\n" % (method, path, ver)
        for line in text.split("\r\n")[1:]:
            low = line.lower()
            if low.startswith("proxy-connection") or low.startswith("connection"):
                continue
            new_head += line + "\r\n"
        new_head += "Connection: close\r\n\r\n"
        upstream.sendall(new_head.encode("latin-1"))
        _relay(client, upstream)
        upstream.close()
    except OSError:
        pass
    finally:
        try:
            client.close()
        except OSError:
            pass


def serve(port: int = 8889, mode: str = "block", logger=print) -> None:
    """启动代理，阻塞直到 Ctrl+C。"""
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(("0.0.0.0", port))
    srv.listen(50)
    logger("TV 代理已启动 0.0.0.0:%d  模式=%s" % (port, mode))
    logger("电视端: tvops proxy apply --host-ip <本机IP> --port %d" % port)
    logger("停止后务必 revert，否则电视会断网\n")
    try:
        while True:
            client, _ = srv.accept()
            threading.Thread(target=_handle, args=(client, mode, logger), daemon=True).start()
    except KeyboardInterrupt:
        pass
    finally:
        srv.close()
        logger("\n===== 访问统计 =====")
        for host, c in sorted(SEEN.items(), key=lambda kv: -kv[1]["n"]):
            logger("  %5d 次  %s%s" % (c["n"], host, "  [已拦]" if c["blocked"] else ""))


# ---------------- 设备侧设置 ----------------

def apply_to_device(adb, host_ip: str, port: int = 8889) -> str:
    """让电视走本机代理。"""
    target = "%s:%d" % (host_ip, port)
    adb.shell("settings put global http_proxy %s" % target, 20)
    return adb.shell("settings get global http_proxy", 20)


def revert_device(adb) -> str:
    """清除代理（必须先清再停代理，否则电视断网）。"""
    adb.shell("settings put global http_proxy :0", 20)
    return adb.shell("settings get global http_proxy", 20)


def scan_seen() -> Dict[str, Dict]:
    with _LOCK:
        return {k: dict(v) for k, v in SEEN.items()}
