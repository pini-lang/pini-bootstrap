# pini-bootstrap

Pini 语言的自举实现：编译器、标准库与全部门禁都由 Pini 源码书写，从宿主种子编译而来。
宿主实现（Swift 版）在 `pini-swift` 仓，本仓不复制它的源码，只按提交钉住它。

## 种子

`seed/pin.toml` 记下宿主仓的地址与提交。`tools/seed.sh` 负责取回并构建，导出三件事：

| 变量 | 含义 |
| --- | --- |
| `PINI_SEED_ROOT` | 种子检出目录，缺省 `~/.cache/pini-bootstrap/seed/pini-swift` |
| `PINI_HOST_BIN` | 种子里的 `pini` 可执行文件 |
| `PINI_RUNTIME_LIB` | 种子里的 `libPiniRuntime`，自举产物链接与 JIT 都用它 |

已有一份 pini-swift 检出时，设 `PINI_SEED_ROOT` 指过去即可跳过克隆与构建。
升种子只改 `seed/pin.toml` 的 `rev`，同一次提交里要重跑生成器与全量门禁。

## 常用命令

```bash
bash tools/seed.sh        # 取回并构建种子（幂等，已就位只核对）
bash tools/build.sh       # 构建自举工作区，产物在 .build/release/
bash tools/test-gate.sh   # 自举测试入口自检：对照夹具、抽样格式、头翻译与各段读数
bash tools/test.sh        # 用自举产物跑测试（小工作区；全量用例走宿主的 test）
bash tools/selfhost.sh    # 自洽协议：首代 → 次代 → 三代，十分钟级，不进合并流水线
```

全量用例由种子宿主执行：`"$PINI_HOST_BIN" test .`；分片清单在 `tools/test-shards.tsv`。

## 目录

| 路径 | 内容 |
| --- | --- |
| `packages/` | 编译器各包，工作区成员表在 `pini.toml` |
| `stdlib/` | 标准库源码，由驱动在工作区级装配 |
| `fixtures/` | 构建与门禁的夹具工作区 |
| `tests/conformance/` | 双语料与跨通道差异基线 |
| `tools/` | 构建、测试、对照与生成器脚本 |
| `seed/` | 宿主种子清单 |

## 门禁

预提交跑身份登记、注释判据、产物口径与格式判据；合并提交在容器里跑整条 Linux 流水线。
远端推送只验证取种、构建与冒烟，PR 与手动触发跑全量用例。约定见 `GIT_WORKFLOW.md`。
