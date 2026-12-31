# Pini Git 工作流元信息

> **单一事实源（Single Source of Truth）。** 本文件是项目级 Git 协作约定。任何会话——无论是人还是 AI 助手——在修改本仓库前都应先读取本文件，并遵守其中的**分支策略**与**身份注册规则**。

---

## 1. 目的

1. 多会话 / 多人**并发修改**时和谐协作（多分支、互不踩踏）。
2. 通过「**人类可读唯一标识注册**」防止**提交者名称弹跳（committer-name bouncing）**——即同一贡献者在跨会话时 `user.name` / `user.email` 频繁变化，导致 `git blame` / `git log` 难以追溯。

---

## 2. 贡献者注册表（唯一标识 → 规范身份）

每个贡献者必须在此注册一个**稳定且人类可读的唯一 ID**，并固定其规范 `user.name` / `user.email`。
**提交前必须把本地 git 身份设为该 ID 对应的规范值。** 不在下表中的身份会被 pre-commit 钩子拒绝（见 §5）。

| 唯一 ID | 类型 | 规范 `user.name` | 规范 `user.email` | 说明 |
|---|---|---|---|---|
| `human:winterarch` | 人 | WinterArch | winterarch@foxmail.com | 项目所有者 / 主力开发者（可选采用，便于区分归属） |
| `agent:pini` | 自动化代理 | Pini Dev | dev@pini.local | 通用 AI 助手会话（默认）；与历史提交保持一致，避免弹跳 |
| `agent:<session-id>` | 自动化代理 | Pini Dev | dev@pini.local | 其他 AI 会话：在 `agent:` 后追加唯一片段以区分 |

**注册新贡献者：** 复制上表任意一行，填入唯一 ID、类型与规范身份，然后提交本文件。
ID 命名规则：`human:<handle>` 或 `agent:<handle>`，需**全局唯一**且**人类可读**（禁止临时捏造的名字）。

### 身份纪律（防弹跳核心）

- 提交前务必执行（以默认 AI 会话为例）：
  ```bash
  git config user.name  "Pini Dev"
  git config user.email "dev@pini.local"
  ```
- 不得直接使用全局身份（如 `WinterArch`）或临时名字提交，**除非该名字已作为你的 ID 登记在上表中**。
- 若当前 `user.name` / `user.email` 不在注册表，pre-commit 钩子会**拒绝提交**，并列出已登记身份。

---

## 3. 并发多分支策略

- **主干保护：** `main` 为受保护分支，**任何会话都不得直接提交到 `main`**。所有改动走特性分支。
- **分支命名：**
  - 特性：`feature-<id>-<slug>`
  - 修复：`fix-<id>-<slug>`
  - AI 会话临时工作：`dev-agent-<id>-<slug>`
  - 其中 `<id>` 取 §2 注册的唯一 ID，`<slug>` 为短横线小写描述。
  - 注意 **引用名禁用字符：** git 不允许 `:` 出现在分支名中。因此在分支名里把注册 ID 的 `:` 替换为 `-`。例如注册 ID `human:winterarch` 对应分支前缀 `human/winterarch`；AI 默认会话 `agent:pini` 对应 `dev-agent-pini`。
- **基线：** 从最新的 `main` 切出；开工前先 `git fetch`（若存在远程）确认基线最新。
- **集成回 `main`：**
  - 推荐 `git merge --no-ff <branch>`（保留分支拓扑，便于回溯）。
  - 或个人分支上 `git rebase main` 保持线性；
  - **禁止对已经推送 / 被他人依赖的共享分支做 rebase 或任何历史改写。**
- **冲突解决：** 本地解决。用 `git status` 与 `git diff --name-only --diff-filter=U` 定位冲突文件；解决后 `git add` 再继续。

---

## 4. 提交信息约定（延续历史风格）

沿用本仓库既有的 **Conventional Commits** 风格（英文、现在时、祈使）：

- 类型：`feat` / `fix` / `test` / `refactor` / `chore` / `docs` / `style` / `perf`
- 格式：`<type>(<scope>): <subject>`，`scope` 可选；多行正文用空行分隔。
- 示例：
  - `feat(stdlib): add string member methods and math free functions`
  - `test(parser): cover generic construct with args and multiple type params`
  - `chore(git): add workflow meta-info and contributor registry`
- 不要用无意义的消息（如 `workbuddy`、`wip`）——若确需草稿提交，用 `chore: ...` 并随后改写。

### 4.1 提交时机与跨仓配对

- **完成即提交**：一个可验收的改动（门禁跑完、读数在手）完成即提交，不攒批、不等提醒。
  未提交的改动不算交付——换分支、升种子或切工作树都会把它带走。
- **跨仓配对**：判据（`pini-swift` 的规范与计划）与实现（本仓）同轮提交，两笔各自引用
  对方仓名与主题；不让规范单独挂着等实现，也不让实现先于判据进主干。
- **按改动面选门禁**：只跑与改动面相关的门禁，全量与自举闭环留给合并前。

| 改动面 | 至少跑 |
|---|---|
| 语义检查 | `tools/test.sh . --target semantics`、`tools/conformance.py` |
| 降载 / IR | `tools/test.sh . --target ir`、`tools/conformance.py` |
| 驱动 / 发射 | `tools/test.sh . --target driver`、`tools/selfhost.sh`、`tools/async-gate.py` |
| 仅语料 | `tools/conformance.py --filter <主题>` |

严格标注不在上表里，也不进合并流水线：缺口随语料增减波动，逐次红绿会挤掉别的门禁的注意力。
它是**手动**判据，要跑的时候执行 `tools/strict-gaps.sh`，读数行 `strict-gaps 0` 即通过。

注意 `--target` 取包名（`semantics`），不是清单里的 target 名（`semantics-tests`）；写后者会
得到「未收集到任何 ::test 测试函数」。

### 4.2 提交之后：合并、验证与升种子

- **合并前**：分支上跑完 §4.1 的门禁，`git fetch` 确认 `main` 最新。
- **合并**：`git merge --no-ff <branch>`。合并提交由 `pre-merge-commit` 转交 `pre-commit`，
  在容器里跑 `ci/run.sh` 的 full 档（构建 + 工作区全量用例）；Docker 不在就拒绝，不降级放行。
- **推送**：合并通过后推 `origin main`。推送不另设本地门禁 —— 同一棵树已在合并那一步过了容器全量；
  远端在 push 上只跑构建冒烟，用例在合并与 PR 档。
- **回退**：合并在钩子上失败就回分支修；已推送的 `main` 出错用新提交前滚，不在 `main` 上
  rebase 或 force push。
- **合并批次**：提交按 §4.1 即时，合并按主题成批——一个工作段落合一次，不按提交笔数。
  纯文档、纯清单与产物重登这类后续改动随下一批走，不单独触发一轮容器 CI；一批里
  跨了主题就拆开合。分支上按 §4.1 跑改动面门禁，容器档只在合并时跑一次。工作流条款
  自身的变更不在此列：它要让后续会话读到，须当批合入。
- **合并后**：分支内容已全在 `main`，本地与远程都可删；留着的话下次不得续用——从最新
  `main` 重切，否则基线落后，改动会带着旧树走。

**换宿主**（改了 `pini-swift` 的 `Sources/` 或 `Package.swift`）：

1. 先让 `pini-swift` 的改动合回它的 `main` 并推送，取 `main` 的提交哈希。
2. 改 `seed/pin.toml` 的 `rev`；同一笔改 `seed/bin.toml` 对应三元组的 `rev`、`sources`
   （取自 `.build/release/sources.sha256`）、产物 `sha256` 与字节数。
3. `bash tools/build.sh` 后跑 `python3 tools/seed-bin-check.py`，清单与产物须一致。
4. 同一次提交里重跑生成器与全量门禁：`tools/gen-diagnostics-table.py --check`、
   `tools/gen-ir-contract-table.py --check`、`tools/gen-unicode-tables.py --check`，
   再跑 `bash tools/test.sh .`、`python3 tools/conformance.py`、`bash tools/selfhost.sh`。
5. 单独一笔 `chore(seed): pin the host at <短哈希>`；混进别的改动就分不清哪一步读的。
6. 这笔同样走合并与容器 CI，不直接落 `main`。

**重登产物**（只改本仓源码，宿主未动）：只改 `seed/bin.toml` 对应三元组的 `sources`、
`sha256` 与字节数，`rev` 不动；跑 `tools/seed-bin-check.py` 核一致，单独一笔
`chore(seed): re-register the first-generation binary`；不碰 `seed/pin.toml`。

两边都没改就不登记；漏了重登不会红——核对脚本见源码已变就跳过，清单会一直停在上一版。

注意 种子只能钉已推送的提交：钉分支 tip 或未推送的合并提交，换机器或清缓存后取不回。

---

## 5. 防弹跳强制（可选启用，推荐）

仓库提供两个钩子：

- `hooks/pre-merge-commit`：`git merge` 不跑 `pre-commit`，合并提交由它置 `PINI_MERGE_GATE` 后转交，判据只有一份。
- `hooks/pre-commit`：① 校验 author / committer 身份是否已在 §2 注册；② 注释门禁；③ 工具链版本（`ci/llvm-version.txt` 声明的支线与实机 LLVM 须一致）；④ 格式门禁（含「产物不旧于源码」；落后时本地删产物重链，CI 里仍只读拒绝）；⑤ 合并提交经 `ci/run.sh` 起容器跑 `ci/entrypoint.sh` 的 full 档（取种、构建、冒烟、工作区全量用例）。

第 ⑤ 项必须走容器，不在宿主上直接跑 `ci/entrypoint.sh`：两者系统与编译器分支都不同（LLVM 版本由 `ci/llvm-version.txt` 对齐），
`#if canImport(Darwin)` 覆盖的 Linux 代码在宿主上根本不参与编译。合并提交是交给远程前的最后一道本地判据，
宿主读数替代不了容器读数。Docker daemon 未运行时钩子**拒绝提交**并给出启动命令，不降级放行。

判据看 `MERGE_HEAD` 而不是分支名——并回主干就是待推送状态，等推送再验已经晚了；合并被拦下后补 `git commit` 时它仍在，CI 会再跑一遍。

启用（一次性，仅本地）：

```bash
git config core.hooksPath "$(git rev-parse --show-toplevel)/hooks"
```

钩子逻辑：若 `user.name` 或 `user.email` 不在注册表，打印已登记列表并**拒绝提交**。
> 说明：必须用**绝对路径**（上例用 `git rev-parse --show-toplevel` 自动解析，兼容任一工作树），不要用相对路径 `hooks`——相对路径在链接工作树下会按当前工作树解析，易出错。设置后该目录取代默认 `.git/hooks`；若还需其他钩子，请一并放入 `hooks/` 目录。

### 5.1 注释门禁的后端选择（`PINI_RG`）

`hooks/comment-lint.sh` 优先用 ripgrep，缺失时回退 `grep -E`。**两个后端的判据等价**
（已在真仓与变异树上比对为逐行一致），差异只在速度，以及「哪一端实际跑了哪条路径」：

| 端 | 实际后端 | 说明 |
|---|---|---|
| GitHub Actions（Ubuntu 容器） | `grep` | 容器不装 ripgrep；GNU grep 快，无感知 |
| macOS + Homebrew | `ripgrep` | 经绝对路径候选命中（brew bin 可能不在 `PATH`） |
| 其他环境 | 视 `PATH` | 探测顺序见下 |

探测顺序：`PINI_RG` → `PATH` 中的 `rg` → 绝对路径候选
（`/opt/homebrew/bin/rg`、`/usr/local/bin/rg`、`/usr/bin/rg`）。
候选的**作用域只有一种情形**：macOS 装了 ripgrep 但 brew bin 未进 `PATH`。
Linux 上经 apt/snap 安装的 rg 必在 `PATH`（`command -v` 先命中），候选不会生效 ——
它是 macOS 例外通道，不是跨平台兜底。

> 注意 **为什么不能只查 `PATH`**：本仓对「工具装着但 `PATH` 里看不见」有明确规定 ——
> 判某个外部命令是否可用，不得只看自动化 / 代理环境的默认 `PATH`，须在完整登录 shell 里实测；
> `command -v lli` 曾两次造出假「门关」结论。可执行的部分落在 `LLVMToolchain` 的四级回退与
> `LLVMToolchainTests` 上（装着就得找到，没装才算没有），人工复核仍在完整登录 shell 里做。
> 只在 `PATH` 里找 rg，会让脚本**静默回退**到最慢后端；若该后端的 `grep` 又被代理存根接管，
> 7 趟全树扫描会从 1 秒膨胀到约 9 分钟。未找到 ripgrep 时脚本会打印一行 `[后端]` 提示，
> 便于从 CI 日志判断实际走了哪条。

指定后端（CI 或非常规安装位置）：

```bash
PINI_RG=/path/to/rg git commit -m "..."
```

---

## 6. 新会话快速上手

1. 读取本文件。
2. 在 §2 确认或登记你的唯一 ID。
3. 执行 `git config user.name / user.email` 设为规范值。
4. 从 `main` 切出特性分支，按 §3 / §4 工作。
5. 完成后合回 `main` 并（若有远程）推送。
6. 宿主来自种子：`seed/pin.toml` 钉住 pini-swift 的提交，`tools/seed.sh` 取回并构建。
   门禁、钩子与 CI 只认种子导出的 `PINI_HOST_BIN` 与 `PINI_RUNTIME_LIB`，不另建第二份宿主。
7. 产物随根清单走：`pini.toml` 的 `profile` 是目录名，脚本里的 `.build/<profile>/` 必须与它
   一致，改清单就得同批改路径——`tools/host-profile-check.py` 会报出脱节的引用。

> 注意 种子是只读输入：要改宿主行为，改的是 pini-swift 的提交，然后升 `seed/pin.toml` 的 rev。
> 升种子必须在同一次提交里重跑生成器与全量门禁；旧种子会把新契约读成红。

> 注意 **开工前先 `git status -sb` 确认所在分支**：本仓库主干为 `main`，改动一律走特性分支（§3）。

---

## 7. 仓库拓扑：单工作树 + 嵌套独立仓

### 本仓

单一 `.git`、单一工作树（`Projects/Pini语言语法与Swift-Package实现_20260827/pini-swift`），分支 `main`，远程 `origin = github.com/pini-lang/pini-swift`。如需并行工作，按 §3 用 `worktree/<purpose>` 前缀新增工作树：

```bash
git worktree add <path> -b worktree/<purpose> main
git worktree remove <path>    # 摘除务必用命令，勿直接 rm
```
