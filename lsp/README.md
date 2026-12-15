# pini-lsp

Pini 语言服务可执行，源码为与 `stdlib/` 平级的顶层包 `lsp/`，随 `pini` 同一发布包、安装前缀与版本分发。

启动：编辑器的 LSP 客户端直接起 `pini-lsp`，标准输入输出承载 JSON-RPC，协议基线 LSP 3.17。

## 已支持方法

| 类别 | 方法 |
| --- | --- |
| 生命周期 | `initialize`、`initialized`、`shutdown`、`exit` |
| 文档同步 | `textDocument/didOpen`、`textDocument/didChange`（增量与全量）、`textDocument/didSave`、`textDocument/didClose` |
| 符号 | `textDocument/documentSymbol` |
| 语义高亮 | `textDocument/semanticTokens/full`、`textDocument/semanticTokens/range` |
| 代码折叠 | `textDocument/foldingRange` |
| 选区范围 | `textDocument/selectionRange` |
| 文档链接 | `textDocument/documentLink` |
| 诊断（推送） | `textDocument/publishDiagnostics`（打开、变更、保存时推；关闭时清空） |

其余语言特性与工作区特性按批上线，能力协商只声明已经实现的方法。

## Neovim 配置样例

```lua
vim.lsp.start({
  name = 'pini-lsp',
  cmd = { 'pini-lsp' },
  root_dir = vim.fs.dirname(vim.fs.find({ 'pini.toml' }, { upward = true })[1]),
})
```

## 版本

`pini-lsp --version` 与 `pini version` 取同一版本来源，不单列第二套版本号。
