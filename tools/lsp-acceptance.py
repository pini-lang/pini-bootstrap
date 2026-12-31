#!/usr/bin/env python3
"""LSP 验收读数：真实标准流驱动 pini-lsp，在自举仓上采冷/热/编辑/二次启动读数。

成对记录：墙钟与服务端报告耗时、峰值与常驻 RSS、冷索引与磁盘缓存命中、编辑前与编辑后。
默认先清工作区 .build/lsp-cache 保证冷索引；--check 按硬判据逐项开火，任一项不达标即非零退出。
"""

import argparse
import json
import os
import select
import statistics
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def rss_mb(pid):
    try:
        out = subprocess.run(
            ["ps", "-o", "rss=", "-p", str(pid)], capture_output=True, text=True, check=True
        )
        text = out.stdout.strip()
        if not text:
            return 0.0
        return round(int(text) / 1024.0, 1)
    except Exception:
        return 0.0


def dir_stats(path):
    total = 0
    files = 0
    manifests = 0
    generations = 0
    path = Path(path)
    if not path.exists():
        return {"bytes": 0, "files": 0, "mb": 0.0, "manifests": 0, "generations": 0}
    for base, dirs, names in os.walk(path):
        for name in dirs:
            if name.startswith("gen-"):
                generations += 1
        for name in names:
            files += 1
            if name.startswith("manifest-") and name.endswith(".idx"):
                manifests += 1
            try:
                total += os.path.getsize(os.path.join(base, name))
            except OSError:
                pass
    return {
        "bytes": total,
        "files": files,
        "mb": round(total / 1048576.0, 2),
        "manifests": manifests,
        "generations": generations,
    }


class StdioLsp:
    def __init__(self, cmd, cwd):
        self.proc = subprocess.Popen(
            cmd,
            cwd=cwd,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )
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
        body = self.buf[marker + 4 : marker + 4 + length]
        self.buf = self.buf[marker + 4 + length :]
        return json.loads(body.decode("utf-8"))

    def read(self, timeout=None, sample_rss=False):
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            message = self._try_parse()
            if message is not None:
                if sample_rss:
                    self.rss_peak = max(self.rss_peak, rss_mb(self.proc.pid))
                return message
            wait = 0.05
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

    def stderr_tail(self):
        try:
            self.proc.stderr.flush()
            data = self.proc.stderr.read()
            return data.decode("utf-8", "replace")[:500]
        except Exception:
            return ""

    def shutdown(self):
        try:
            self.send({"jsonrpc": "2.0", "id": 9999, "method": "shutdown"})
            self.wait_id(9999, timeout=10)
            self.send({"jsonrpc": "2.0", "method": "exit"})
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()

    def handle_server_request(self, message):
        if "method" in message and "id" in message:
            self.send({"jsonrpc": "2.0", "id": message["id"], "result": None})
            return True
        return False

    def wait_id(self, msg_id, on_message=None, timeout=None, sample_rss=False):
        deadline = None if timeout is None else time.monotonic() + timeout
        while True:
            remain = None if deadline is None else max(0.0, deadline - time.monotonic())
            if deadline is not None and remain <= 0:
                raise SystemExit(
                    "等待响应 %s 超时，stderr：%s" % (msg_id, self.stderr_tail())
                )
            message = self.read(timeout=remain, sample_rss=sample_rss)
            if message is None:
                raise SystemExit(
                    "pini-lsp 提前结束，stderr：%s" % self.stderr_tail()
                )
            self.handle_server_request(message)
            if on_message is not None:
                on_message(message)
            if "method" not in message and message.get("id") == msg_id:
                return message


def position_of(text, needle, extra=0, occurrence=0):
    start = -1
    for _ in range(occurrence + 1):
        start = text.find(needle, start + 1)
        if start < 0:
            raise SystemExit("找不到位置锚点：%s" % needle)
    idx = start + extra
    before = text[:idx]
    line = before.count("\n")
    col = len(before.rsplit("\n", 1)[-1].encode("utf-8"))
    return {"line": line, "character": col}


def uri_of(path):
    return Path(path).resolve().as_uri()


def summarize_hover(result):
    if result is None:
        return {"has_result": False, "snippet": ""}
    text = json.dumps(result, ensure_ascii=False)
    return {"has_result": True, "snippet": text[:120]}


def summarize_locations(result):
    if result is None:
        return []
    items = result if isinstance(result, list) else [result]
    out = []
    for item in items:
        if isinstance(item, dict):
            uri = item.get("uri", "")
            if uri:
                out.append(uri.rsplit("/", 1)[-1] if "/" in uri else uri)
    return out


def summarize_completion(result):
    if result is None:
        return 0
    if isinstance(result, dict):
        items = result.get("items") or []
        return len(items)
    if isinstance(result, list):
        return len(result)
    return 0


def summarize_symbols(result):
    if not isinstance(result, list):
        return {"count": 0, "names": []}
    names = []
    for item in result:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            names.append(item["name"])
    return {"count": len(result), "names": names[:6]}


def open_document(lsp, uri, text, version=1):
    started = time.monotonic()
    lsp.send(
        {
            "jsonrpc": "2.0",
            "method": "textDocument/didOpen",
            "params": {
                "textDocument": {
                    "uri": uri,
                    "languageId": "pini",
                    "version": version,
                    "text": text,
                }
            },
        }
    )
    while True:
        message = lsp.read()
        if message is None:
            raise SystemExit("未收到打开文档的语法诊断推送，stderr：%s" % lsp.stderr_tail())
        lsp.handle_server_request(message)
        if (
            message.get("method") == "textDocument/publishDiagnostics"
            and message.get("params", {}).get("uri") == uri
        ):
            elapsed = round((time.monotonic() - started) * 1000.0, 1)
            diags = message.get("params", {}).get("diagnostics", [])
            return elapsed, diags


def wait_publish_after(lsp, uri, started, timeout=5.0, progress=None, progress_started=None):
    deadline = time.monotonic() + timeout
    seen_progress = progress if progress is not None else []
    while time.monotonic() < deadline:
        message = lsp.read(timeout=max(0.01, deadline - time.monotonic()))
        if message is None:
            break
        lsp.handle_server_request(message)
        now = time.monotonic()
        if message.get("method") == "$/progress":
            value = message.get("params", {}).get("value", {})
            seen_progress.append(
                {
                    "t_ms": round((now - (progress_started or started)) * 1000.0, 1),
                    "kind": value.get("kind"),
                    "percentage": value.get("percentage"),
                    "message": value.get("message"),
                }
            )
        if (
            message.get("method") == "textDocument/publishDiagnostics"
            and message.get("params", {}).get("uri") == uri
        ):
            elapsed = round((now - started) * 1000.0, 1)
            diags = message.get("params", {}).get("diagnostics", [])
            return elapsed, diags
    return None, None


def apply_cache_config(lsp, cache_dir):
    lsp.send(
        {
            "jsonrpc": "2.0",
            "method": "workspace/didChangeConfiguration",
            "params": {
                "settings": {
                    "pini": {
                        "cache": True,
                        "cacheDir": str(cache_dir),
                    }
                }
            },
        }
    )


def initialize(lsp, workspace, cache_dir):
    started = time.monotonic()
    lsp.send(
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "initialize",
            "params": {
                "capabilities": {
                    "general": {"positionEncodings": ["utf-8"]},
                    "window": {"workDoneProgress": True},
                },
                "rootUri": uri_of(workspace),
            },
        }
    )
    reply = lsp.wait_id(1)
    elapsed = round((time.monotonic() - started) * 1000.0, 1)
    result = reply.get("result") or {}
    encoding = (result.get("capabilities") or {}).get("positionEncoding")
    lsp.send({"jsonrpc": "2.0", "method": "initialized", "params": {}})
    apply_cache_config(lsp, cache_dir)
    return elapsed, encoding


def request(lsp, msg_id, method, params, timeout=10.0):
    started = time.monotonic()
    lsp.send({"jsonrpc": "2.0", "id": msg_id, "method": method, "params": params})
    reply = lsp.wait_id(msg_id, timeout=timeout)
    elapsed = round((time.monotonic() - started) * 1000.0, 1)
    return elapsed, reply.get("result")


def rebuild_with_probes(lsp, workspace, started, probes, timeout=None):
    progress = []
    probe_results = []
    probe_sent = {}
    lsp.rss_peak = 0.0
    lsp.send(
        {
            "jsonrpc": "2.0",
            "id": 20,
            "method": "workspace/executeCommand",
            "params": {"command": "pini.rebuildIndex", "arguments": []},
        }
    )
    for probe in probes:
        probe_sent[probe["id"]] = time.monotonic()
        lsp.send(probe["message"])

    def on_message(message):
        now = time.monotonic()
        if message.get("method") == "$/progress":
            value = message.get("params", {}).get("value", {})
            progress.append(
                {
                    "t_ms": round((now - started) * 1000.0, 1),
                    "kind": value.get("kind"),
                    "percentage": value.get("percentage"),
                    "message": value.get("message"),
                }
            )
        if "method" not in message and message.get("id") in probe_sent:
            elapsed = round((now - probe_sent[message["id"]]) * 1000.0, 2)
            result = message.get("result")
            summary = {"id": message["id"], "ms": elapsed}
            if isinstance(result, list):
                summary["items"] = len(result)
            elif isinstance(result, dict):
                summary["keys"] = sorted(result.keys())[:4]
            else:
                summary["null"] = result is None
            probe_results.append(summary)

    reply = lsp.wait_id(20, on_message=on_message, timeout=timeout, sample_rss=True)
    return reply, progress, probe_results


def cold_session(workspace, bin_path, target, relative_file, text, cache_dir):
    uri = uri_of(target)
    usage = position_of(text, "writeFrames(tick.outputs)", 3)
    hover_pos = position_of(text, "writeFrames::func(_items: Array<String>,)", 3)
    member_pos = position_of(text, "server.indexStartRequested", 7)
    call_pos = position_of(text, "writeFrames(tick.outputs)", len("writeFrames("))

    lsp = StdioLsp([str(bin_path)], workspace)
    report = {"cache_before": dir_stats(cache_dir)}
    try:
        init_ms, encoding = initialize(lsp, workspace, cache_dir)
        report["initialize_ms"] = init_ms
        report["position_encoding"] = encoding
        didopen_ms, diags = open_document(lsp, uri, text)
        report["didopen_syntax_ms"] = didopen_ms
        report["syntax_diagnostics"] = len(diags)

        degraded_ms, degraded = request(
            lsp,
            10,
            "textDocument/hover",
            {"textDocument": {"uri": uri}, "position": hover_pos},
        )
        report["degraded_hover_ms"] = degraded_ms
        report["degraded_hover_null"] = degraded is None

        report["memory_before_mb"] = rss_mb(lsp.proc.pid)
        started = time.monotonic()
        probes = [
            {
                "id": 21,
                "message": {
                    "jsonrpc": "2.0",
                    "id": 21,
                    "method": "textDocument/hover",
                    "params": {"textDocument": {"uri": uri}, "position": hover_pos},
                },
            },
            {
                "id": 22,
                "message": {
                    "jsonrpc": "2.0",
                    "id": 22,
                    "method": "textDocument/semanticTokens/full",
                    "params": {"textDocument": {"uri": uri}},
                },
            },
        ]
        reply, progress, probe_results = rebuild_with_probes(
            lsp, workspace, started, probes, timeout=600
        )
        wall_ms = round((time.monotonic() - started) * 1000.0, 1)
        result = reply.get("result") or {}
        profile = result.get("profile") or {}
        report["cold_rebuild"] = {
            "wall_ms": wall_ms,
            "reported_ms": result.get("elapsedMs"),
            "units": result.get("units"),
            "symbols": result.get("symbols"),
            "stages": {row.get("name"): row.get("ms") for row in profile.get("stages", [])},
            "progress": progress,
            "probes": probe_results,
            "peak_rss_mb": lsp.rss_peak,
            "after_rss_mb": rss_mb(lsp.proc.pid),
        }
        # 重建完成后服务端向打开文档推语义诊断；冷轮先读掉这批推送再测热请求。
        wait_publish_after(lsp, uri, started, timeout=2.0, progress=progress, progress_started=started)

        hot = {}
        repeat_probes = [
            ("hover", "textDocument/hover", {"textDocument": {"uri": uri}, "position": hover_pos}),
            ("definition", "textDocument/definition", {"textDocument": {"uri": uri}, "position": usage}),
            (
                "completion",
                "textDocument/completion",
                {"textDocument": {"uri": uri}, "position": member_pos},
            ),
        ]
        base_id = 100
        for name, method, params in repeat_probes:
            samples = []
            summary = {}
            for i in range(10):
                ms, res = request(lsp, base_id, method, params)
                base_id += 1
                samples.append(ms)
                if i == 0:
                    if name == "hover":
                        summary = summarize_hover(res)
                    elif name == "definition":
                        summary = {"targets": summarize_locations(res)}
                    else:
                        summary = {"items": summarize_completion(res)}
            hot[name] = {
                "median_ms": round(statistics.median(samples), 2),
                "min_ms": min(samples),
                "max_ms": max(samples),
                "summary": summary,
            }
        symbol_samples = []
        symbol_summary = {}
        for i in range(5):
            ms, res = request(
                lsp,
                base_id,
                "workspace/symbol",
                {"query": "writeFrames"},
            )
            base_id += 1
            symbol_samples.append(ms)
            if i == 0:
                symbol_summary = summarize_symbols(res)
        hot["workspace_symbol"] = {
            "median_ms": round(statistics.median(symbol_samples), 2),
            "min_ms": min(symbol_samples),
            "max_ms": max(symbol_samples),
            "summary": symbol_summary,
        }
        doc_samples = []
        doc_summary = {}
        for i in range(10):
            ms, res = request(
                lsp,
                base_id,
                "textDocument/documentSymbol",
                {"textDocument": {"uri": uri}},
            )
            base_id += 1
            doc_samples.append(ms)
            if i == 0:
                doc_summary = summarize_symbols(res)
        hot["document_symbol"] = {
            "median_ms": round(statistics.median(doc_samples), 2),
            "min_ms": min(doc_samples),
            "max_ms": max(doc_samples),
            "summary": doc_summary,
        }
        report["hot"] = hot

        # 非等价函数体编辑：改写服务入口内循环初值，声明面不变。
        old = "    var i: I32 = 0\n    while i < len(_items):"
        new = "    var i: I32 = 1 - 1\n    while i < len(_items):"
        if old not in text:
            raise SystemExit("编辑夹具片段未找到")
        edited = text.replace(old, new, 1)
        edit_started = time.monotonic()
        version = 2
        lsp.send(
            {
                "jsonrpc": "2.0",
                "method": "textDocument/didChange",
                "params": {
                    "textDocument": {"uri": uri, "version": version},
                    "contentChanges": [{"text": edited}],
                },
            }
        )
        while True:
            message = lsp.read()
            if message is None:
                raise SystemExit("未收到编辑后的语法诊断推送")
            lsp.handle_server_request(message)
            if (
                message.get("method") == "textDocument/publishDiagnostics"
                and message.get("params", {}).get("uri") == uri
            ):
                break
        edit_report = {
            "didchange_syntax_ms": round((time.monotonic() - edit_started) * 1000.0, 1),
            "syntax_diagnostics": len(message.get("params", {}).get("diagnostics", [])),
        }
        dirty_hover_ms, dirty_hover = request(
            lsp,
            30,
            "textDocument/hover",
            {"textDocument": {"uri": uri}, "position": hover_pos},
        )
        dirty_comp_ms, dirty_comp = request(
            lsp,
            31,
            "textDocument/completion",
            {"textDocument": {"uri": uri}, "position": member_pos},
        )
        edit_report["dirty_hover_ms"] = dirty_hover_ms
        edit_report["dirty_hover_stale"] = dirty_hover is not None
        edit_report["dirty_completion_ms"] = dirty_comp_ms
        edit_report["dirty_completion_items"] = summarize_completion(dirty_comp)
        edit_report["memory_before_rebuild_mb"] = rss_mb(lsp.proc.pid)

        rebuild_started = time.monotonic()
        reply, progress, probe_results = rebuild_with_probes(
            lsp, workspace, rebuild_started, [], timeout=30
        )
        rebuild_wall = round((time.monotonic() - rebuild_started) * 1000.0, 1)
        result = reply.get("result") or {}
        profile = result.get("profile") or {}
        sem_diag_ms, sem_diags = wait_publish_after(
            lsp, uri, rebuild_started, timeout=2.0, progress=progress, progress_started=rebuild_started
        )
        edit_report["edit_rebuild"] = {
            "wall_ms": rebuild_wall,
            "reported_ms": result.get("elapsedMs"),
            "semantic_diag_ms": sem_diag_ms,
            "semantic_diag_items": None if sem_diags is None else len(sem_diags),
            "stages": {row.get("name"): row.get("ms") for row in profile.get("stages", [])},
            "progress": progress,
            "peak_rss_mb": lsp.rss_peak,
            "after_rss_mb": rss_mb(lsp.proc.pid),
        }
        edit_report["edit_to_semantic_diag_ms"] = round(
            (time.monotonic() - edit_started) * 1000.0, 1
        )
        post_hover_ms, post_hover = request(
            lsp,
            40,
            "textDocument/hover",
            {"textDocument": {"uri": uri}, "position": hover_pos},
        )
        post_comp_ms, post_comp = request(
            lsp,
            41,
            "textDocument/completion",
            {"textDocument": {"uri": uri}, "position": member_pos},
        )
        edit_report["post_edit_hover_ms"] = post_hover_ms
        edit_report["post_edit_hover_result"] = post_hover is not None
        edit_report["post_edit_completion_ms"] = post_comp_ms
        edit_report["post_edit_completion_items"] = summarize_completion(post_comp)
        edit_report["edit_to_semantic_completion_ms"] = round(
            (time.monotonic() - edit_started) * 1000.0, 1
        )
        report["edit"] = edit_report
    finally:
        lsp.shutdown()
    report["cache_after"] = dir_stats(cache_dir)
    return report


def cache_hit_session(workspace, bin_path, target, relative_file, text, cache_dir):
    uri = uri_of(target)
    usage = position_of(text, "writeFrames(tick.outputs)", 3)
    hover_pos = position_of(text, "writeFrames::func(_items: Array<String>,)", 3)
    lsp = StdioLsp([str(bin_path)], workspace)
    report = {"cache_before": dir_stats(cache_dir)}
    try:
        init_ms, encoding = initialize(lsp, workspace, cache_dir)
        report["initialize_ms"] = init_ms
        report["position_encoding"] = encoding
        didopen_ms, diags = open_document(lsp, uri, text)
        report["didopen_syntax_ms"] = didopen_ms
        report["syntax_diagnostics"] = len(diags)

        first_ms, first = request(lsp, 50, "workspace/symbol", {"query": "writeFrames"})
        repeat_ms, repeat = request(lsp, 51, "workspace/symbol", {"query": "writeFrames"})
        def_ms, definition = request(
            lsp,
            52,
            "textDocument/definition",
            {"textDocument": {"uri": uri}, "position": usage},
        )
        ref_ms, references = request(
            lsp,
            53,
            "textDocument/references",
            {
                "textDocument": {"uri": uri},
                "position": usage,
                "context": {"includeDeclaration": True},
            },
        )
        hover_ms, hover = request(
            lsp,
            54,
            "textDocument/hover",
            {"textDocument": {"uri": uri}, "position": hover_pos},
        )
        report.update(
            {
                "first_symbol_ms": first_ms,
                "first_symbol": summarize_symbols(first),
                "repeat_symbol_ms": repeat_ms,
                "repeat_symbol": summarize_symbols(repeat),
                "definition_ms": def_ms,
                "definition_targets": summarize_locations(definition),
                "references_ms": ref_ms,
                "references": summarize_locations(references),
                "hover_ms": hover_ms,
                "hover_null": hover is None,
            }
        )
    finally:
        lsp.shutdown()
    return report


def build_checks(report):
    cold = report["cold"]
    hot = report["hot"]
    edit = report["edit"]
    hit = report["cache_hit"]
    rows = [
        ("握手 ≤50 ms", "initialize_ms", cold["initialize_ms"], 50.0),
        ("打开到语法诊断 ≤100 ms", "didopen_syntax_ms", cold["didopen_syntax_ms"], 100.0),
        ("降级响应 ≤100 ms", "degraded_hover_ms", cold["degraded_hover_ms"], 100.0),
        ("热悬停 ≤50 ms", "hot.hover.median_ms", hot["hover"]["median_ms"], 50.0),
        ("热定义 ≤50 ms", "hot.definition.median_ms", hot["definition"]["median_ms"], 50.0),
        ("热补全 ≤50 ms", "hot.completion.median_ms", hot["completion"]["median_ms"], 50.0),
        (
            "热工作区符号 ≤200 ms",
            "hot.workspace_symbol.median_ms",
            hot["workspace_symbol"]["median_ms"],
            200.0,
        ),
        (
            "编辑后语义诊断 ≤1000 ms",
            "edit.edit_rebuild.semantic_diag_ms",
            edit["edit_rebuild"]["semantic_diag_ms"],
            1000.0,
        ),
        (
            "二次启动首查询 ≤2000 ms",
            "cache_hit.first_symbol_ms",
            hit["first_symbol_ms"],
            2000.0,
        ),
    ]
    checks = []
    for label, key, value, limit in rows:
        value_f = float("inf") if value is None else float(value)
        checks.append(
            {
                "label": label,
                "key": key,
                "value": value,
                "limit": limit,
                "passed": value_f <= limit,
            }
        )
    return checks


def main():
    parser = argparse.ArgumentParser(description="pini-lsp 验收读数与硬判据")
    parser.add_argument("--workspace", default=str(ROOT))
    parser.add_argument("--file", default="lsp/src/api/server.pini")
    parser.add_argument("--bin", default="")
    parser.add_argument("--out", default="")
    parser.add_argument("--check", action="store_true")
    args = parser.parse_args()

    workspace = Path(args.workspace).resolve()
    target = (workspace / args.file).resolve()
    text = target.read_text(encoding="utf-8").replace("\r\n", "\n")
    # 独立空缓存目录保证冷索引；不走批量删除，冷轮保存后再做二次启动命中。
    cache_dir = Path(tempfile.mkdtemp(prefix="lsp-acceptance-cache-", dir=str(workspace / ".build")))
    lsp_bin = (
        Path(args.bin).resolve()
        if args.bin
        else workspace / ".build" / "release" / "bin" / "pini-lsp"
    )
    if not lsp_bin.exists():
        raise SystemExit("缺 pini-lsp 产物：%s；先 bash tools/build.sh" % lsp_bin)
    pini_bin = workspace / ".build" / "release" / "bin" / "pini"
    version = (
        subprocess.run([str(pini_bin), "version"], capture_output=True, text=True).stdout.strip()
        if pini_bin.exists()
        else ""
    )
    digest_path = workspace / ".build" / "release" / "sources.sha256"
    source_digest = digest_path.read_text().strip() if digest_path.exists() else ""
    nvim = subprocess.run(["nvim", "--version"], capture_output=True, text=True)
    nvim_version = nvim.stdout.splitlines()[0] if nvim.returncode == 0 and nvim.stdout else ""

    report = {
        "workspace": str(workspace),
        "file": args.file,
        "pini_version": version,
        "source_digest": source_digest,
        "nvim_version": nvim_version,
        "cache_dir": str(cache_dir),
    }
    cold_report = cold_session(workspace, lsp_bin, target, args.file, text, cache_dir)
    report["hot"] = cold_report.pop("hot")
    report["edit"] = cold_report.pop("edit")
    report["cold"] = cold_report
    report["cache_hit"] = cache_hit_session(workspace, lsp_bin, target, args.file, text, cache_dir)
    report["checks"] = build_checks(report)
    report["check_passed"] = all(row["passed"] for row in report["checks"])

    text_out = json.dumps(report, ensure_ascii=False, indent=2)
    if args.out:
        Path(args.out).write_text(text_out + "\n", encoding="utf-8")
    print(text_out)
    if args.check and not report["check_passed"]:
        for row in report["checks"]:
            if not row["passed"]:
                print(
                    " 行不通  [验收] %s：实得 %s，上限 %s"
                    % (row["label"], row["value"], row["limit"]),
                    file=sys.stderr,
                )
        sys.exit(1)


if __name__ == "__main__":
    main()
