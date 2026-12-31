#!/usr/bin/env bash
# tools/lsp-smoke.sh — 语言服务标准流冒烟：起 pini-lsp 走初始化、文档同步与关停。
# 判据：响应帧可解码、能力与版本口径正确、退出码为零；输入输出只走标准流。
set -uo pipefail

root="$(git rev-parse --show-toplevel 2>/dev/null || echo "$PWD")"
bin="${PINI_LSP_BIN:-$root/.build/release/bin/pini-lsp}"
pini="${PINI_BOOTSTRAP_BIN:-$root/.build/release/bin/pini}"

if [ ! -x "$bin" ]; then
    echo " 行不通  [语言服务冒烟] 缺产物 $bin；先跑 bash tools/build.sh" >&2
    exit 1
fi
if [ ! -x "$pini" ]; then
    echo " 行不通  [语言服务冒烟] 缺产物 $pini；先跑 bash tools/build.sh" >&2
    exit 1
fi

python3 - "$bin" "$pini" <<'PY'
import json
import subprocess
import sys

lsp_bin, pini_bin = sys.argv[1], sys.argv[2]
process = subprocess.Popen([lsp_bin], stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.PIPE)


def send(message):
    body = json.dumps(message, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    process.stdin.write(b"Content-Length: %d\r\n\r\n" % len(body) + body)
    process.stdin.flush()


def read_message():
    headers = {}
    while True:
        line = process.stdout.readline()
        if not line:
            raise SystemExit("语言服务提前关闭了标准输出")
        text = line.decode("ascii")
        if text in ("\r\n", "\n"):
            break
        key, value = text.split(":", 1)
        headers[key.strip().lower()] = value.strip()
    size = int(headers["content-length"])
    return json.loads(process.stdout.read(size).decode("utf-8"))


expected_version = subprocess.run([pini_bin, "version"], capture_output=True, text=True).stdout.strip()
send({"jsonrpc": "2.0", "id": 1, "method": "initialize",
      "params": {"capabilities": {"general": {"positionEncodings": ["utf-8", "utf-16"]}}}})
init = read_message()
result = init.get("result", {})
caps = result.get("capabilities", {})
if caps.get("positionEncoding") != "utf-8":
    raise SystemExit("位置编码应为 utf-8，实得：%r" % caps)
if caps.get("textDocumentSync", {}).get("change") != 2:
    raise SystemExit("应声明增量同步：%r" % caps)
info = result.get("serverInfo", {})
if info.get("name") != "pini-lsp" or ("Pini " + info.get("version", "")) != expected_version:
    raise SystemExit("服务器名或版本不符：%r ≠ %r" % (info, expected_version))

send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
send({"jsonrpc": "2.0", "method": "textDocument/didOpen", "params": {
    "textDocument": {"uri": "file:///tmp/a.pini", "languageId": "pini", "version": 1,
                     "text": "甲::func() -> ():\n    return\n"}}})
send({"jsonrpc": "2.0", "method": "textDocument/didChange", "params": {
    "textDocument": {"uri": "file:///tmp/a.pini", "version": 2},
    "contentChanges": [{"range": {"start": {"line": 0, "character": 0},
                                    "end": {"line": 0, "character": 3}}, "text": "乙"}]}})
send({"jsonrpc": "2.0", "method": "textDocument/didSave", "params": {
    "textDocument": {"uri": "file:///tmp/a.pini"}}})
send({"jsonrpc": "2.0", "method": "textDocument/didClose", "params": {
    "textDocument": {"uri": "file:///tmp/a.pini"}}})
send({"jsonrpc": "2.0", "id": 2, "method": "shutdown"})
shutdown = read_message()
while shutdown.get("method") == "textDocument/publishDiagnostics":
    shutdown = read_message()
if shutdown.get("id") != 2 or "result" not in shutdown or shutdown["result"] is not None:
    raise SystemExit("关停响应不符：%r" % shutdown)
send({"jsonrpc": "2.0", "method": "exit"})
out, err = process.communicate(timeout=10)
if process.returncode != 0:
    raise SystemExit("语言服务退出码应为零，实得 %d：%s" % (process.returncode, err.decode("utf-8", "replace")))
if out:
    raise SystemExit("关停后不应再有输出：%r" % out)
PY
rc=$?
if [ "$rc" -ne 0 ]; then
    echo " 行不通  [语言服务冒烟] 标准流交互未通过" >&2
    exit 1
fi
echo " 完成  [语言服务冒烟] 初始化、文档同步与关停通过"
