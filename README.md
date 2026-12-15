# pini-bootstrap

Pini 语言的自举实现：编译器、标准库与全部门禁都由 Pini 源码书写，从宿主种子编译而来。
这里的产物就是默认的 `pini`；Swift 宿主在 `pini-swift` 仓，只作构建首代的种子，按提交钉住。

## 拿到 pini

| 方式 | 要什么 | 得到 |
| --- | --- | --- |
| 发布包 `pini-<三元组>.tar.gz` | 无 | 解压即用：`bin/pini`、`bin/pini-lsp`、`lib/libPiniRuntime` 与 `stdlib` |
| 源码构建 | Swift 6.4，只用来编种子 | `bash tools/seed.sh` → `bash tools/build.sh` → `bash tools/install.sh` |

装好后的落位是 `<前缀>/bin/pini`、`<前缀>/bin/pini-lsp`、`<前缀>/lib/libPiniRuntime` 与 `<前缀>/stdlib`，前缀缺省 `$HOME/.local`，
换用 `--prefix` 或 `PINI_PREFIX`。产物按自身位置找库与标准库，不认构建目录；装完当场冒烟，
冒烟在清空三个种子变量、离开仓库目录的条件下跑，靠构建树活着的话那里就会露。

注意  源码构建那一步的 Swift 只用来编种子。自产产物不再回头依赖宿主，
换机器只需把 `bin/`、`lib/` 与 `stdlib/` 一起搬走。

## 种子

`seed/pin.toml` 记下宿主仓的地址与提交。`tools/seed.sh` 负责取回并构建，导出三件事：

| 变量 | 含义 |
| --- | --- |
| `PINI_SEED_ROOT` | 种子检出目录，缺省 `~/.cache/pini-bootstrap/seed/pini-swift` |
| `PINI_HOST_BIN` | 种子里的 `pini` 可执行文件 |
| `PINI_RUNTIME_LIB` | 种子里的 `libPiniRuntime`，自举产物链接与 JIT 都用它 |

已有一份 pini-swift 检出时，设 `PINI_SEED_ROOT` 指过去即可跳过克隆与构建。
升种子只改 `seed/pin.toml` 的 `rev`，同一次提交里要重跑生成器与全量门禁。

`seed/bin.toml` 是另一件事：它记**首代产物**的摘要，三元组一行；源码摘要相符时才核产物，
源码已变说明那行描述的是上一版，待重登而不判红。`tools/package-release.sh` 打完包会吐出
可直接粘进去的片段。

## 常用命令

```bash
bash tools/seed.sh             # 取回并构建种子（幂等，已就位只核对）
bash tools/build.sh            # 构建自举工作区，产物在 .build/release/
bash tools/install.sh          # 装到前缀：bin/pini、bin/pini-lsp、lib/libPiniRuntime 与 stdlib
bash tools/package-release.sh  # 打发布包，并吐出 seed/bin.toml 片段
bash tools/test-gate.sh        # 自举测试入口自检：对照夹具、抽样格式、头翻译与各段读数
bash tools/test.sh             # 用自举产物跑测试（小工作区；全量用例走宿主的 test）
bash tools/selfhost.sh         # 自洽协议：首代 → 次代 → 三代，十分钟级，不进合并流水线
```

全量用例由种子宿主执行：`"$PINI_HOST_BIN" test .`；分片清单在 `tools/test-shards.tsv`。

## 目录

| 路径 | 内容 |
| --- | --- |
| `packages/` | 编译器各包，工作区成员表在 `pini.toml` |
| `stdlib/` | 标准库源码，由驱动在工作区级装配 |
| `lsp/` | 语言服务平级包，产出 `pini-lsp`，随发布包与安装前缀分发 |
| `fixtures/` | 构建与门禁的夹具工作区 |
| `tests/conformance/` | 双语料与跨通道差异基线 |
| `tools/` | 构建、安装、打包、测试、对照与生成器脚本 |
| `seed/` | 宿主种子与首代产物清单 |
| `dist/` | 发布包输出，构建产物，不入库 |

## 门禁

预提交跑身份登记、注释判据、产物口径与格式判据；合并提交在容器里跑构建与测试。
远端推送只验证取种、构建与冒烟；PR 与手动触发跑全量用例。约定见 `GIT_WORKFLOW.md`。

打 `v*` 标签触发 `release.yml`：容器里取种、构建、打包，清单片段写进运行汇总；手动触发只打包不发布。
