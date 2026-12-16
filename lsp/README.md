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
| 诊断（推送） | `textDocument/publishDiagnostics`（打开、变更、保存时推语法诊断；显式索引任务完成后推语义诊断；关闭时清空） |
| 悬停提示 | `textDocument/hover`（声明签名、类型与上方连续 `#` 文档注释） |
| 跳转导航 | `textDocument/definition`、`textDocument/declaration`、`textDocument/typeDefinition`、`textDocument/implementation` |
| 引用查找 | `textDocument/references`（含声明位开关，跨包按符号身份归并） |
| 符号 | `workspace/symbol`（工作区符号模糊子串检索） |
| 重命名 | `textDocument/prepareRename`、`textDocument/rename`（跨文件编辑构造，区分同名不同符号） |
| 补全 | `textDocument/completion`（成员、局部、导入、顶层、内建与关键字）、`completionItem/resolve` |
| 签名帮助 | `textDocument/signatureHelp`（形参标签与活动实参） |
| 内联提示 | `textDocument/inlayHint`（未标注局部类型与位置实参形参名） |
| 代码透镜 | `textDocument/codeLens`（顶层声明引用计数） |
| 代码操作 | `textDocument/codeAction`（补类型标注快速修复与重建索引源码动作） |
| 格式化 | `textDocument/formatting`、`textDocument/rangeFormatting`（只重排区间内完整顶层声明）、`textDocument/onTypeFormatting` |
| 拉取诊断 | `textDocument/diagnostic`、`workspace/diagnostic`（带结果编号，编号相同回未变报告） |
| 工作区文件夹 | `workspace/didChangeWorkspaceFolders`（多根快照合并与增删） |
| 配置变更 | `workspace/didChangeConfiguration`、`workspace/configuration`（服务器按客户端能力拉取，键：`inlayHints`、`snippetSupport`、`diagnosticMode`） |
| 文件监视 | `workspace/didChangeWatchedFiles`、`client/registerCapability`（动态登记 `**/*.pini` 与 `**/pini.toml`） |
| 文件操作 | `workspace/willCreateFiles`、`didCreateFiles`、`willRenameFiles`、`didRenameFiles`、`willDeleteFiles`、`didDeleteFiles`（目录改名重写导入路径） |
| 应用编辑 | `workspace/applyEdit`（服务器发起，命令补标注等编辑经它落地） |
| 执行命令 | `workspace/executeCommand`：`pini.rebuildIndex`、`pini.fillTypes`、`pini.runTest` |

其余语言特性与工作区特性按批上线，能力协商只声明已经实现的方法。配置拉取、动态登记与应用编辑请求只在客户端声明对应能力时发出。

语义快照不随打开、编辑或空闲自动重建：打开、变更、保存、关闭、文件监视与文件操作事件只标脏并推单文件语法诊断；全量索引是显式任务，由 `workspace/executeCommand` 的 `pini.rebuildIndex` 触发，完成后回执带阶段耗时画像并向打开文档推语义诊断。配置节 `pini` 支持 `autoIndex`（缺省 `false`：置真时空闲去抖到期自动运行索引任务）与 `profile`（缺省 `true`：记录刷新十二个阶段的耗时）。快照未就绪或脏期间，语义请求（悬停、跳转、引用、重命名、补全、签名、内联提示、代码透镜、代码操作修复、工作区符号、命令补标注与测试扫描）快速降级为空结果，不阻塞消息循环；拉取式诊断在此时只回语法快照结果并更新结果编号；语法层能力（文档符号、折叠、选区、文档链接、语义记号、格式化）与打开文档的语法诊断不依赖快照。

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

## 冒烟与验证

| 脚本 | 判据 |
| --- | --- |
| `bash tools/lsp-smoke.sh` | 标准流握手、能力协商、文档同步与关停 |
| `bash tools/lsp-nvim-smoke.sh` | Neovim 内置 LSP 客户端全链路：降级悬停、显式重建索引、诊断、悬停、补全、签名、跳转、格式化、重命名 |
| `python3 tools/lsp-profile.py --rebuilds 2` | 自举仓显式索引画像：阶段耗时表、降级响应耗时与索引峰谷 RSS；`--rebuilds 2` 追加编辑后重建 |
| `bash tools/selfhost.sh` | 自洽协议；`pini` 走 driver 闭包、`pini-lsp` 走 lsp 闭包，两代分别链接并同跑门禁与不动点 |
