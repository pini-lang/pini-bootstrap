#!/usr/bin/env python3
"""LSP 显式索引画像读数：标准流驱动 pini-lsp，采阶段耗时与进程 RSS。

默认以自举仓为工作区：打开指定源文件测语法诊断与降级悬停，再发重建索引命令。
--rebuilds 2 时在首次索引后追加一次编辑，再测一次重建以观察编辑重建的峰值与常驻。
"""

import argparse
import json
import os
import select
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def rss_mb(pid):
    try:
        out = subprocess.run(["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, check=True)
        text = out.stdout.strip()
        if not text:
            return 0.0
        return round(int(text) / 1024.0, 1)
    except Exception:
        return 0.0


class StdioLsp:
    def __init__(self, cmd):
        self.proc = subprocess.Popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)
        self.fd = self.proc.stdout.fileno()
        self.buf = b""
        self.rss_peak = 0.0

    def send(self, message):
        body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
        self.proc.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
        self.proc.stdin.flush()

    def _try_parse(self):
        marker = self.buf.find(b"\r\n\r\n")
        if marker < 0:
            return None
        head = self.buf[:marker].decode("ascii", "replace")
        length = None
        for line in head.split("\r\n"):
            if line.lower().startswith("content-length:"):
                length = int(line.split(":", 1)[1].strip())
        if length is None or len(self.buf) < marker + 4 + length:
            return None
        body = self.buf[marker + 4:marker + 4 + length]
        self.buf = self.buf[marker + 4 + length:]
        return json.loads(body.decode("utf-8"))

    def read(self, timeout=None, sample_rss=False):
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            message = self._try_parse()
            if message is not None:
                if sample_rss:
                    self.rss_peak = max(self.rss_peak, rss_mb(self.proc.pid))
                return message
            wait = 0.2
            if deadline is not None:
                remain = deadline - time.monotonic()
                if remain <= 0:
                    return None
                wait = min(wait, remain)
            ready, _, _ = select.select([self.fd], [], [], wait)
            if not ready:
                if sample_rss:
                    self.rss_peak = max(self.rss_peak, rss_mb(self.proc.pid))
                continue
            chunk = os.read(self.fd, 65536)
            if not chunk:
                return None
            self.buf += chunk

    def wait_id(self, msg_id, sample_rss=False):
        while True:
            message = self.read(sample_rss=sample_rss)
            if message is None:
                raise SystemExit("pini-lsp 提前结束，stderr：" + self.proc.stderr.read().decode("utf-8", "replace")[:400])
            if message.get("id") == msg_id:
                return message


def run_once(args):
    ws = Path(args.workspace).resolve()
    target = (ws / args.file).resolve()
    uri = target.as_uri()
    text = target.read_text(encoding="utf-8").replace("\r\n", "\n")
    lsp = StdioLsp([args.bin])
    report = {"workspace": str(ws), "file": args.file, "rebuilds": []}

    started = time.monotonic()
    lsp.send({
        "jsonrpc": "2.0", "id": 1, "method": "initialize",
        "params": {"capabilities": {"general": {"positionEncodings": ["utf-8"]}}, "rootUri": ws.as_uri()},
    })
    lsp.wait_id(1)
    report["initialize_ms"] = round((time.monotonic() - started) * 1000.0, 1)
    lsp.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})

    started = time.monotonic()
    lsp.send({
        "jsonrpc": "2.0", "method": "textDocument/didOpen",
        "params": {"textDocument": {"uri": uri, "languageId": "pini", "version": 1, "text": text}},
    })
    while True:
        message = lsp.read()
        if message is None:
            raise SystemExit("未收到打开文档的语法诊断推送")
        if message.get("method") == "textDocument/publishDiagnostics":
            report["didopen_syntax_ms"] = round((time.monotonic() - started) * 1000.0, 1)
            report["syntax_diagnostics"] = len(message.get("params", {}).get("diagnostics", []))
            break

    started = time.monotonic()
    lsp.send({
        "jsonrpc": "2.0", "id": 10, "method": "textDocument/hover",
        "params": {"textDocument": {"uri": uri}, "position": {"line": 0, "character": 0}},
    })
    hover = lsp.wait_id(10)
    report["degraded_hover_ms"] = round((time.monotonic() - started) * 1000.0, 1)
    report["degraded_hover_result"] = hover.get("result")

    report["rss_before_mb"] = rss_mb(lsp.proc.pid)
    version = 1
    for round_index in range(args.rebuilds):
        if round_index > 0:
            version += 1
            text = text + "\n; lsp-profile 编辑\n"
            started = time.monotonic()
            lsp.send({
                "jsonrpc": "2.0", "method": "textDocument/didChange",
                "params": {"textDocument": {"uri": uri, "version": version},
                           "contentChanges": [{"text": text}]},
            })
            while True:
                message = lsp.read()
                if message is None:
                    raise SystemExit("未收到编辑后的语法诊断推送")
                if message.get("method") == "textDocument/publishDiagnostics":
                    report["didchange_syntax_ms"] = round((time.monotonic() - started) * 1000.0, 1)
                    break
            started = time.monotonic()
            lsp.send({
                "jsonrpc": "2.0", "id": 11, "method": "textDocument/hover",
                "params": {"textDocument": {"uri": uri}, "position": {"line": 0, "character": 0}},
            })
            hover = lsp.wait_id(11)
            report["degraded_hover_after_edit_ms"] = round((time.monotonic() - started) * 1000.0, 1)
            report["degraded_hover_after_edit_result"] = hover.get("result")
            report["rss_before_edit_rebuild_mb"] = rss_mb(lsp.proc.pid)
        lsp.rss_peak = 0.0
        started = time.monotonic()
        msg_id = 20 + round_index
        lsp.send({
            "jsonrpc": "2.0", "id": msg_id, "method": "workspace/executeCommand",
            "params": {"command": "pini.rebuildIndex", "arguments": []},
        })
        reply = lsp.wait_id(msg_id, sample_rss=True)
        wall_ms = round((time.monotonic() - started) * 1000.0, 1)
        peak = lsp.rss_peak
        after = rss_mb(lsp.proc.pid)
        result = reply.get("result") or {}
        profile = result.get("profile") or {}
        stages = {row.get("name"): row.get("ms") for row in profile.get("stages", [])}
        entry = {
            "round": round_index + 1,
            "wall_ms": wall_ms,
            "reported_ms": result.get("elapsedMs"),
            "peak_rss_mb": peak,
            "after_rss_mb": after,
            "units": result.get("units"),
            "symbols": result.get("symbols"),
            "cached_units": profile.get("cachedUnits"),
            "restored_packages": profile.get("restoredPackages", 0),
            "total_resident_bytes": profile.get("totalResidentBytes"),
            "stages": stages,
            "packages": profile.get("packages", []),
        }
        report["rebuilds"].append(entry)
        while True:
            message = lsp.read(timeout=0.05)
            if message is None:
                break

    lsp.send({"jsonrpc": "2.0", "id": 99, "method": "shutdown"})
    lsp.wait_id(99)
    lsp.send({"jsonrpc": "2.0", "method": "exit"})
    try:
        lsp.proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        lsp.proc.kill()
    report["exit_code"] = lsp.proc.returncode
    return report


def main():
    parser = argparse.ArgumentParser(description="pini-lsp 画像与内存读数")
    parser.add_argument("--workspace", default=str(ROOT))
    parser.add_argument("--file", default="lsp/src/api/server.pini")
    parser.add_argument("--bin", default=str(ROOT / ".build" / "release" / "bin" / "pini-lsp"))
    parser.add_argument("--rebuilds", type=int, default=1)
    parser.add_argument("--out", default="")
    args = parser.parse_args()
    report = run_once(args)
    text = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text + "\n", encoding="utf-8")
    print(text)


if __name__ == "__main__":
    main()
