# pini-lsp

Pini 语言服务可执行，源码为与 `stdlib/` 平级的顶层包 `lsp/`，随 `pini` 同一发布包、安装前缀与版本分发。

启动：编辑器的 LSP 客户端直接起 `pini-lsp`，标准输入输出承载 JSON-RPC，协议基线 LSP 3.17。工作区根取 `workspaceFolders` 或 `rootUri`，未落在任一清单下的单文件按独立文件通道装配标准库。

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
| 诊断（推送） | `textDocument/publishDiagnostics`（打开、变更、保存时推语法诊断；空闲去抖刷新后推语义诊断；关闭时清空） |
| 悬停提示 | `textDocument/hover`（声明签名、类型与上方连续 `#` 文档注释） |
| 跳转导航 | `textDocument/definition`、`textDocument/declaration`、`textDocument/typeDefinition`、`textDocument/implementation` |
| 引用查找 | `textDocument/references`（含声明位开关，跨包按符号身份归并） |
| 符号 | `workspace/symbol`（工作区符号模糊子串检索） |
| 重命名 | `textDocument/prepareRename`、`textDocument/rename`（跨文件编辑构造，区分同名不同符号） |
| 补全 | `textDocument/completion`（成员、局部、导入、顶层、内建与关键字）、`completionItem/resolve` |
| 签名帮助 | `textDocument/signatureHelp`（形参标签与活动实参） |
| 内联提示 | `textDocument/inlayHint`（未标注局部类型与位置实参形参名） |
| 代码透镜 | `textDocument/codeLens`（顶层声明引用计数） |

其余语言特性与工作区特性按批上线，能力协商只声明已经实现的方法。语义深度结果在编辑后由空闲去抖刷新重算，请求前若快照脏则同步重建。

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
