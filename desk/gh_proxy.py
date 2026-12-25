# coding=utf-8
r"""本地极小 CONNECT 代理：把 github.com 的流量钉到能连通的 IP 上。

背景：2026-12-14 收盘后本机 DNS 把 github.com 解到 20.6.7.17（不通），
git push 直接 "Connection was reset"。hosts 需要管理员权限改不了，
所以在 127.0.0.1:8899 起一个只做隧道的小代理，git 走 --proxy 即可。

用法（隐藏窗口）：
  pythonw desk\gh_proxy.py
  git -c http.proxy=http://127.0.0.1:8899 push origin main
"""
from __future__ import print_function

import select
import socket
import threading

LISTEN = ('127.0.0.1', 8899)
# 按顺序试，第一个连上的就用
PINS = {
    'github.com': ['140.82.114.3', '20.27.177.113', '20.205.243.168',
                   '140.82.113.3', '20.247.166.64'],
    'api.github.com': ['140.82.114.3', '20.27.177.113', '20.205.243.168'],
}


def pick(host):
    for ip in PINS.get(host, []):
        try:
            s = socket.create_connection((ip, 443), timeout=4)
            return s
        except Exception:
            continue
    return None


def pipe(a, b):
    try:
        while True:
            r, _, _ = select.select([a, b], [], [], 60)
            if not r:
                break
            for s in r:
                d = s.recv(65536)
                if not d:
                    return
                (b if s is a else a).sendall(d)
    except Exception:
        pass


def handle(cli):
    try:
        head = b''
        while b'\r\n\r\n' not in head:
            d = cli.recv(4096)
            if not d:
                return
            head += d
        line = head.split(b'\r\n')[0].decode('latin-1')
        parts = line.split()
        if len(parts) < 3 or parts[0].upper() != 'CONNECT':
            cli.sendall(b'HTTP/1.1 405 Method Not Allowed\r\n\r\n')
            return
        host = parts[1].split(':')[0]
        up = pick(host)
        if up is None:
            # 没有钉住的域名（比如 codeload）就直连
            try:
                up = socket.create_connection((host, 443), timeout=6)
            except Exception:
                cli.sendall(b'HTTP/1.1 502 Bad Gateway\r\n\r\n')
                return
        cli.sendall(b'HTTP/1.1 200 Connection established\r\n\r\n')
        t = threading.Thread(target=pipe, args=(cli, up))
        t.daemon = True
        t.start()
    except Exception:
        try:
            cli.close()
        except Exception:
            pass


def main():
    srv = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    srv.bind(LISTEN)
    srv.listen(64)
    while True:
        try:
            c, _ = srv.accept()
            t = threading.Thread(target=handle, args=(c,))
            t.daemon = True
            t.start()
        except Exception:
            continue


if __name__ == '__main__':
    main()
