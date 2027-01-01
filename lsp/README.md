# pini-lsp

Pini 语言服务可执行，源码为与 `stdlib/` 平级的顶层包 `lsp/`，随 `pini` 同一发布包、安装前缀与版本分发。

启动：编辑器的 LSP 客户端直接起 `pini-lsp`，标准输入输出承载 JSON-RPC，协议基线 LSP 3.17。工作区根取 `workspaceFolders` 或 `rootUri`，未落在任一清单下的单文件按独立文件通道装配标准库。

## 已支持方法

| 类别 | 方法 |
| --- | --- |
| 生命周期 | `initialize`、`initialized`、`shutdown`、`exit`、`$/cancelRequest`（命中在途索引命令时在检查点取消） |
| 文档同步 | `textDocument/didOpen`、`textDocument/didChange`（增量与全量）、`textDocument/didSave`、`textDocument/didClose` |
| 符号 | `textDocument/documentSymbol` |
| 语义高亮 | `textDocument/semanticTokens/full`、`textDocument/semanticTokens/range`（注释记 comment，文档注释带 `documentation` 修饰位） |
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
| 签名帮助 | `textDocument/signatureHelp`（形参标签、活动实参与声明文档） |
| 内联提示 | `textDocument/inlayHint`（未标注局部类型与位置实参形参名） |
| 代码透镜 | `textDocument/codeLens`（顶层声明引用计数） |
| 代码操作 | `textDocument/codeAction`（补类型标注快速修复与重建索引源码动作） |
| 格式化 | `textDocument/formatting`、`textDocument/rangeFormatting`（只重排区间内完整顶层声明）、`textDocument/onTypeFormatting` |
| 拉取诊断 | `textDocument/diagnostic`、`workspace/diagnostic`（带结果编号，编号相同回未变报告） |
| 进度 | `window/workDoneProgress/create`、`$/progress`（`pini.rebuildIndex` 后台索引期间发 begin/report/end；`workspace/diagnostic` 带 `partialResultToken` 时流式回报告） |
| 工作区文件夹 | `workspace/didChangeWorkspaceFolders`（多根快照合并与增删） |
| 配置变更 | `workspace/didChangeConfiguration`、`workspace/configuration`（服务器按客户端能力拉取，键：`autoIndex`、`profile`、`cache`、`cacheDir`、`inlayHints`、`snippetSupport`、`diagnosticMode`） |
| 文件监视 | `workspace/didChangeWatchedFiles`、`client/registerCapability`（动态登记 `**/*.pini` 与 `**/pini.toml`） |
| 文件操作 | `workspace/willCreateFiles`、`didCreateFiles`、`willRenameFiles`、`didRenameFiles`、`willDeleteFiles`、`didDeleteFiles`（目录改名重写导入路径） |
| 应用编辑 | `workspace/applyEdit`（服务器发起，命令补标注等编辑经它落地） |
| 执行命令 | `workspace/executeCommand`：`pini.rebuildIndex`、`pini.fillTypes`、`pini.runTest` |

其余语言特性与工作区特性按批上线，能力协商只声明已经实现的方法。配置拉取、动态登记与应用编辑请求只在客户端声明对应能力时发出。

语义快照不随打开、编辑或空闲自动重建：打开、变更、保存、关闭、文件监视与文件操作事件只标脏并推单文件语法诊断；全量索引是显式任务，由 `workspace/executeCommand` 的 `pini.rebuildIndex` 触发，完成后回执带阶段耗时画像并向打开文档推语义诊断。索引在进程内后台任务执行：主循环持续读输入并处理其它请求，命令响应延迟到任务完成后发出；客户端声明 `window.workDoneProgress` 时发创建请求与 `$/progress` 的 begin/report/end；`$/cancelRequest` 命中在途命令编号时在检查点取消并保留旧快照；在途编辑导致输入代次变化时舍弃过期结果、保留脏标记（`autoIndex` 为真时自动再排一轮）。置真 `autoIndex` 时另在空闲去抖到期自动登记索引任务。

配置节 `pini` 的键：

| 键 | 缺省 | 说明 |
| --- | --- | --- |
| `autoIndex` | `false` | 置真时空闲去抖到期自动运行索引任务；缺省只显式触发 |
| `profile` | `true` | 记录刷新十二个阶段耗时并在重建命令回执返回 |
| `cache` | `true` | 索引完成时写磁盘索引缓存，二次启动在重建前服务索引类查询 |
| `cacheDir` | `""` | 空则落工作区 `.build/lsp-cache/`；相对路径按工作区根拼接，绝对路径直用 |
| `inlayHints`、`snippetSupport`、`diagnosticMode` | 各自缺省 | 内联提示、补全片段与拉取诊断模式开关 |

快照未就绪或脏期间，语义请求（悬停、跳转、引用、重命名、补全、签名、内联提示、代码透镜、代码操作修复、工作区符号、命令补标注与测试扫描）快速降级为空结果，不阻塞消息循环；补全在未就绪时回退文档记号与关键字；脏期间只读语义读上一份已发布快照；拉取式诊断在此时只回语法快照结果并更新结果编号，`workspace/diagnostic` 带 `partialResultToken` 时按批经 `$/progress` 流式回报部分结果；语法层能力（文档符号、折叠、选区、文档链接、语义记号、格式化）与打开文档的语法诊断不依赖快照。

### 文档注释

行首（允许缩进）独占一行的 `#` 注释是文档注释：紧邻声明（含导入块条目）上方连续若干行归属该声明，空行、`;` 行注释或其他内容行断开。每行去掉行首空白、`#` 与紧随的一个可选空格后为正文，行尾空白不计，多行按原序以换行拼接；正文按 Markdown 解释。悬停（顶层、字段、方法、类型与导入别名）、成员与顶层补全、签名帮助都带该正文，局部与内建不带；语义记号对文档注释加 `documentation` 修饰位；`;` 行注释与行中 `#` 不算文档注释。

### 磁盘索引缓存

- 目录布局：`<cacheRoot>/v<格式号>-<身份16>/manifest-<根键>.idx` 与代数目录 `gen-<根键>-<代>/`（`t-` 单元文本、`u-` 单元出现、`b-` 目标桶出现文件）。身份为格式号、编译器版本与源码摘要的摘要；源码摘要由构建/安装产物落 `sources.sha256` 并在运行时从可执行目录邻位读取，读不到退回版本号身份。
- 原子切换：代数文件写新版目录后，清单先写同目录 `.tmp` 再经 `renameFile` 改名替换；改名后清理同根旧代、过期版本目录与残留临时文件。
- 校验与自愈：读取核对格式、身份、根键、单元/符号/桶计数与尾标记，逐单元比对磁盘文本与缓存文本，未改单元有效、改动单元剔除；任一不符即整份弃用，下次索引重建覆盖。
- 查询：二次启动在整工作区重建前用清单符号表与按需读取的单元/目标桶出现文件服务 `workspace/symbol`、`textDocument/definition`、`textDocument/references`，与整工作区快照响应逐字一致；悬停、补全与类型语义仍需整工作区快照。
- 保存时机：冷构建、大比例重算或清单尚不存在时重写缓存；小改增量沿用旧代，改包由下次启动校验剔除、索引补齐。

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
| `bash tools/lsp-smoke.sh` | 标准流握手、能力协商、文档同步与关停；`tools/test-gate.sh` 用安装前缀产物回归 |
| `bash tools/lsp-nvim-smoke.sh` | Neovim 内置 LSP 客户端夹具全链路：降级悬停、显式重建索引、诊断、悬停、补全、签名、跳转、格式化、重命名；`tools/test-gate.sh` 在有 nvim 时回归 |
| `bash tools/lsp-nvim-self-smoke.sh` | Neovim 在自举仓代表文件（`server.pini`、`assembly.pini`、`bodies.pini`、`text.pini`）上全链路：语法诊断、降级、后台进度与主循环响应、语义能力、格式、重命名与错误推送，再以新进程验磁盘缓存命中符号/定义/引用 |
| `python3 tools/lsp-profile.py --rebuilds 2` | 自举仓显式索引画像：阶段耗时表、降级响应耗时与索引峰谷 RSS；`--rebuilds 2` 追加编辑后重建 |
| `python3 tools/lsp-acceptance.py --check` | 验收读数与硬判据：冷索引、热请求中位、非等价体编辑语义诊断、二次启动磁盘缓存命中，成对记录墙钟/服务端报告与峰值/常驻 RSS、写盘目录大小 |
| `bash tools/lsp-acceptance-gate.sh` | 验收门禁：依次运行读数硬判据、Neovim 夹具全链路与自举仓代表文件冒烟 |
| `bash tools/selfhost.sh` | 自洽协议；`pini` 走 driver 闭包、`pini-lsp` 走 lsp 闭包，两代分别链接并同跑门禁与不动点 |
