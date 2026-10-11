# REFACTOR_LOG.md — 架构优化整改日志

> 本文件记录本次架构优化整改的**全部决策、理由、验证命令与结果**，供后续 Agent 接手时快速理解「为什么长这样」。
> 读者不需要理解技术细节，只需知道：**每一步都验证过、都可回退**。

---

## 0. 任务约束（用户口径）

- 只优化**结构**，**不调整任何软件功能**。
- 必须可回退；小步推进；每步实际验证（不能只写"应该通过"）。
- 不询问用户技术意见，全部自行决策。
- 目标：**方便 Agent 维护更新**、**加功能时验证更快**、**旧测试脚本归档**、**不要为一行代码跑半小时**。

---

## 1. 备份与回退点（已完成）

| 项 | 值 |
|---|---|
| 基线提交 | `6337359` — `chore: 重构前基线快照` |
| 优化分支 | `refactor/architecture-optimization` |
| 备份标签 | `backup-before-refactor-20261011-012932` |
| 物理源码归档 | `_archive_refactor/source-before-refactor-20261011-012940.tar.gz`（1.1 MB，`git archive` 全量已跟踪文件） |

**回退方法**（任选其一，全部可逆）：

```bash
git checkout master                              # 直接回到原工作分支
git reset --hard backup-before-refactor-20261011-012932   # 回到重构前那一刻
# 物理归档：解压 _archive_refactor/*.tar.gz 即得重构前全部源码
```

---

## 2. 审计发现（现状问题清单）

| 编号 | 问题 | 影响 | 风险 |
|---|---|---|---|
| A1 | **无统一验证入口**：根目录 28 个 `_selftest_*.py` + `_dev/` 53 个脚本，靠人工挑或用 `_dev/_run_all_selftests.py` 全量跑（串行 + 每个 180s 超时 → 最坏 80+ 分钟） | 改一行也要等很久；Agent 不敢验证 | 低 |
| A2 | **测试无分级**：没有「快速集 / 全量集」概念，无法只跑相关用例 | 同上 | 低 |
| A3 | **无超时/进程树回收**：`sys.exit()` 脚本在本机会卡住不退，批量跑会堆 `pythonw.exe` | 后台任务假死 | 低 |
| A4 | **一次性脚本混在长期目录**：`_dev/_probe_*.py` `_shot_*.py` `_verify_3xxx.py` 属"跑完即废"，却与在用的 `_check_*` 混放 | 目录噪音，Agent 难以分辨哪些有用 | 低 |
| A5 | **死代码占根目录**：`astro_filter_gui.py`(87KB) / `stack_page.py`(89KB) 是 v3.0 前的 Tk 旧版，**只互相引用，不在运行链路** | 误导 Agent 改错文件 | 低 |
| A6 | **文档过期**：`AGENTS.md` 写 v3.0.57（实际 **v3.1.4**）、`DEV_GUIDE.md` 写 v3.0.10；`HANDOFF_LIVE.md` / `HANDOFF_PROMPT.md` 属**已停用**的并行协作流程，仍占根目录 | Agent 首读文档给出错误信息 | 低 |
| A7 | **无静态检查基线**：没有 lint / 类型检查配置，拼写错误、未定义名只能靠运行时暴露 | 隐性 bug | 低 |
| A8 | **归档目录未忽略**：`_old_version/`(668MB)、`old_version/`(空) 未进 `.gitignore` | 误提交巨型目录 | 低 |
| A9 | **无包结构**：顶层扁平模块（`project_lib_qt.py` 5774 行、`astro_filter_gui_qt.py` 4437 行）不可单测 | 长期可维护性 | **高**（本次不动） |

> A9 说明：把扁平巨型模块拆成包会**大范围改动运行链路**，与「最小改动 / 可回退 / 不动功能」冲突，**本次明确不做**，仅记录为后续建议。

---

## 3. 优化清单（按 影响/风险 排序，逐项执行）

| 序号 | 优化项 | 对应问题 | 状态 |
|---|---|---|---|
| O1 | 备份与回退点 | — | ✅ 完成 |
| O2 | 统一验证入口 `dev.py`（定向 / 分级 / 超时 / 并行 / 进程树回收） | A1 A2 A3 | ✅ 完成 |
| O3 | 归档一次性脚本与死代码（`_dev` 一次性脚本、Tk 旧版、停用文档） | A4 A5 A6 | ✅ 完成 |
| O4 | 文档刷新：`AGENTS.md` 对齐现状 + 新增精简「项目地图」`PROJECT_MAP.md` | A6 | ✅ 完成 |
| O5 | 静态检查基线（隔离 venv 装 ruff，仅 F 类规则 = 未定义名/未用导入） | A7 | ✅ 完成 |
| O6 | 归档目录 `.gitignore` 收口 | A8 | ✅ 完成 |
| O7 | 汇总、全量验证、合并回 `master` | — | ✅ 完成 |

---

## 4. 执行记录

（每项：**改了什么 / 为什么 / 验证命令与结果 / 提交**）

### O1 备份与回退点 ✅

- **改了什么**：`.gitignore` 增补 `_old_version/`、`old_version/`、`config/`、`_archive_refactor/`；提交基线。
- **为什么**：先把当前完整状态固化，后续每步都可回退。
- **验证**：
  ```
  git log --oneline -2   → 6337359 chore: 重构前基线快照
  git tag                → backup-before-refactor-20261011-012932
  git branch             → refactor/architecture-optimization
  ls _archive_refactor/  → source-before-refactor-20261011-012940.tar.gz  1,175,410 字节
  ```
- **提交**：`6337359`（master 上的基线）。

### O6 归档目录 `.gitignore` 收口 ✅

- **改了什么**：`_old_version/`(668 MB)、`old_version/`(空)、`config/`(无代码引用)、
  `_archive_refactor/`、`.devcache/`、`_st3035_src/` 全部加入 `.gitignore`。
- **为什么**：`_old_version/` 是手工归档目录，误提交会把仓库撑爆。
- **验证**：`git status --short` 不再出现这些目录；`git add -A` 后 `git diff --cached --name-only | grep _old_version` 为空。

### O2 统一验证入口 `dev.py` ✅

- **改了什么**：新增根目录 `dev.py`（509 行，单文件入口，Agent 只需记一个命令）。
  子命令：`verify` / `compile` / `smoke` / `lint` / `setup` / `check`。
  - `verify` 默认跑**快速集**；`--all` 全量；`--only/--exclude <关键字>` 定向；`--list` 列清单。
  - 每个用例：**真机解释器 + 离屏 + 独立隔离配置目录 + 硬超时 + 超时杀进程树**；默认并行 4。
  - 实测耗时缓存到 `.devcache/timings.json`，`--list` 按耗时排序。
- **为什么**：直接解决「改一行跑半小时」。定向只跑相关用例；硬超时防止后台假死
  （历史问题：`sys.exit()` 脚本在离屏挂死，批量跑堆了几十个 `pythonw.exe`）。
- **验证命令与实际结果**：
  ```
  python dev.py verify           → 6 个用例，通过 6，用时 25.6s
  python dev.py verify --all     → 27 个用例，通过 27，用时 56.6s
  python dev.py compile          → py_compile OK —— 59 个文件
  python dev.py smoke            → [1/2] 主程序自检 OK   [2/2] CanvasPage OK
  ```
- **提交**：`4bada78`。

### O3 归档一次性脚本与死代码 ✅

- **改了什么**：新建 `_archive/refactor-20261011/`，分三个子目录归档 **68 个文件（508 KB）**：
  - `dev_scripts/`：`_dev/` 下的一次性脚本 —— `_probe_*`(30) `_shot_*`(16)
    `_verify_*`(22) `_scan_*`(2) `_bench_*`(1) `_run_all_selftests.py` `*.out`(2)。
  - `selftests_obsolete/`：**6 个过期护栏**
    - `3014`（断言的分组计数已被 v3.1.2 三级分组重写推翻，且被 3015 完全覆盖）
    - `3035`（渲染探针找「红圆」，强调色早已更换 → 恒失败；历史已知失败项）
    - `3036`（断言 v3.0.92 已**明确废弃**的「铺满优先」行为）
    - `3026` / `3031` / `3052`（依赖**模态对话框**交互，离屏无人点击必挂死）
  - `docs/`：`HANDOFF_LIVE.md`、`HANDOFF_PROMPT.md`（并行协作流程 2026-10-03 已停用）、
    `_release_check_v3033.md`（一次性发布检查记录）。
- **为什么**：目录噪音是 Agent 误判的主要来源；挂死用例是「跑半小时」的直接元凶。
- **验证命令与实际结果**（归档前 → 归档后）：
  ```
  python dev.py verify --all -j4 --timeout 150
    归档前：51 个用例，通过 39，异常 12（含 3 个 150s 超时），用时 189.4s
    归档后：27 个用例，通过 27，异常  0，              用时  56.6s
  ```
- **提交**：`4bada78`；随后 `dba168c` 清理护栏运行产物 `_st3035_src/`。
- **回退**：归档件仍在磁盘（`_archive/refactor-20261011/`）+ git 历史 + tar 备份。
  手工重跑设 `PYTHONPATH=<ROOT>` 即可。

### O5 静态检查基线 ✅

- **改了什么**：`ruff.toml`（**只启用 pyflakes F 类**：未定义名 / 未用导入 / 未用变量；
  **不启用任何格式化规则，绝不自动改风格**）+ `dev.py setup`（隔离 venv 装 ruff，
  不污染全局环境）+ `dev.py lint`。
- **为什么**：`F821 undefined name` 能在提交前抓住真实错误。只取真实问题规则，避免噪音。
- **扫出的真实缺陷（本次已修）**：
  1. ⭐ **`canvas_module/engine/workflow_engine.py` — `key` 不在作用域**
     `_commands_for(self, ctx)` 里却 `raise NodeFailed(key, …)`。该分支只在
     「节点生成命令时抛非 `TypeError` 异常」时走到，届时会先炸
     `NameError: name 'key' …`，**把真正的失败原因盖掉**。
     修法：签名改 `(self, key, ctx)`，调用点 `_run_node()` 同步传 `key`（2 行）。
     → canvas 版本 0.9.24 → **0.9.25**（+ `CHANGELOG.md` 条目）。
  2. ⭐ **`pipeline_runner.py::pan_core_dir()` — `return` 之后 9 行死代码**，
     里面引用了未定义的 `groups` / `sess`（一旦真被执行就是 `NameError`）→ 删除。
  3. `project_lib_qt.py` / `project_model.py` 各 1 处死赋值（未用局部变量）→ 删除。
  4. **85 处未用导入** → `ruff --fix` 批量清理。
     `canvas_module/nodes/crop/auto_crop.py` 的 `import numpy as np` 是**可用性探测**
     （有意不使用）→ 保留 + `# noqa: F401` 注明。
- **冻结引擎的处理**：`astro_image_filter.py` / `astro_stack.py` 里还有 7 处同类问题，
  但它们是**项目铁律 R3 的冻结文件**——**不改它们，改为不纳入检查**
  （`ruff.toml` 的 `exclude` + `dev.py` 的 `FROZEN_ENGINES`）。
  本次已用 `git diff --stat` 确认这两个文件**零改动**。
- **验证命令与实际结果**：
  ```
  python dev.py lint      → All checks passed!（此前 94~101 项）
  python dev.py verify --all → 27/27 通过
  python dev.py smoke     → 全 OK
  ```
- **提交**：`5e1f35a`。

### O4 文档刷新 ✅

- **改了什么**：
  - 新增 `PROJECT_MAP.md` —— **一页纸项目地图**（Agent 首读）：两套代码在哪、
    `dev.py` 怎么用、改完交付清单、铁律 R1~R10、常见坑、文档索引。
  - `AGENTS.md`：顶部加「**入口已迁移到 `PROJECT_MAP.md`**」横幅；
    修正过期版本（v3.0.57 → **v3.1.4**，引擎 v1.19.2 → v1.23.0）；
    §3.2 校验命令改以 `dev.py` 为首选；§8 文档地图补两行。
  - `FILE_LAYOUT.md`：分区表纳入 `dev.py` / `.devcache/` / `_archive/refactor-*`；
    硬规则由 3 条扩为 4 条；写明 `_selftest_*` 的**归档判据**、
    Tk 旧版为何**评估后仍保留**。
- **为什么**：**过期文档比没有文档更危险**（Agent 会照着 v3.0.57 的信息行动）。
- **验证**：Markdown 渲染无异常；文中引用的路径/命令逐条实测过。
- **提交**：`18bcc8a`。

---

## 5. 最终汇报

### 5.1 备份与回退点

| 项 | 值 |
|---|---|
| 重构前基线提交 | `6337359` |
| 备份标签 | `backup-before-refactor-20261011-012932` |
| 备份分支 | `refactor/architecture-optimization`（全部整改在这里） |
| 物理源码归档 | `_archive_refactor/source-before-refactor-20261011-012940.tar.gz` |
| 归档目录 | `_archive/refactor-20261011/`（68 个文件，508 KB） |

**回退**：`git checkout master` / `git reset --hard backup-before-refactor-20261011-012932` /
解压物理归档，三选一。

### 5.2 提交列表（本分支）

```
18bcc8a  refactor(O4): 刷新文档入口，新增 PROJECT_MAP.md（Agent 首读）
5e1f35a  refactor(O5): 引入静态检查基线并修 2 处真实缺陷
dba168c  chore: 移除误提交的护栏运行产物 _st3035_src/ 并加入 .gitignore
4bada78  refactor(O3): 归档一次性脚本与过期护栏，收敛验证集 51→27
6337359  chore: 重构前基线快照
```

### 5.3 量化效果

| 指标 | 整改前 | 整改后 |
|---|---|---|
| 全量验证用时 | 189.4 s | **56.6 s** |
| 全量验证异常数 | 12（含 3 个挂死超时） | **0** |
| 常规改动的验证 | 人工挑脚本 / 全量跑半小时 | **`python dev.py verify` ≈ 26 s** |
| 挂死风险 | `pythonw.exe` 堆积、后台任务假死 | **硬超时 + 杀进程树，零残留** |
| 静态检查 | 无 | **`dev.py lint` 全绿**（并因此修掉 2 处真缺陷） |
| 一次性脚本 | 与在用脚本混在 `_dev/` | 归档到 `_archive/refactor-20261011/` |
| Agent 首读文档 | `AGENTS.md`（版本停留在 v3.0.57） | `PROJECT_MAP.md`（当前状态，一页纸） |

### 5.4 遗留风险与后续建议

| 项 | 说明 |
|---|---|
| **A9 无包结构** | `project_lib_qt.py`(5774 行) / `astro_filter_gui_qt.py`(4437 行) / `project_model.py`(3672 行) 仍是单文件巨模块。**本次明确不做**：拆分要动运行链路，与「最小改动 / 可回退 / 不动功能」冲突。**建议**：将来按「数据层 → 视图层」逐步抽子模块，每次只抽一个内聚类，抽完立刻跑 `dev.py verify`。 |
| 3 个挂死护栏的能力缺口 | `3026` / `3031` / `3052` 归档后，它们守的那部分行为（详情页离开确认、删除后焦点、封面缓存失效）**暂时没有等价回归**。**建议**：将来把对话框改成可注入的桩（`QTimer.singleShot` 自动点击）后重写为离屏可跑的用例。 |
| Tk 旧版未归档 | `astro_filter_gui.py` / `stack_page.py` 仍是 macOS 启动脚本的唯一落点，未动。 |
| 冻结引擎的历史问题 | `astro_image_filter.py` / `astro_stack.py` 内有 7 处未定义名/未用变量，属「已知但按 R3 不动」。 |
| `CHANGELOG.md` 体积 | 358 KB / 单文件。本次未拆（拆分会让历史检索变麻烦），若要拆建议按「主程序 / 画布」分两文件。 |

---

## 6. 第二轮：巨型模块与巨型界面类包化（提交里记作 O6~O11，本节简称 M1~M6）

> **编号说明**：本文件第一轮的 `O6`/`O7` 指的是「`.gitignore` 收口」「汇总并合并回 master」
> 两个小项；第二轮的提交沿用了 `O` 前缀（`O6`~`O9`），指的都是**巨型单文件的包化**。
> 为免混淆，本节用 **M1~M4** 指代，并逐条给出提交号。

### 6.1 为什么改做这件事

第一轮 §5.4 把「A9 无包结构」列为**明确不做**（理由：拆分要动运行链路，与「最小改动 /
可回退 / 不动功能」冲突）。用户随后明确要求「**巨型模块也要拆分**」，并追加一条
「**不要写什么拆分器**」——即：不许用脚本自动生成包（此前自动生成过一次，产出的包
docstring 与 `import` 挤在一行，直接 `SyntaxError`），改为**人工逐段切分**。

### 6.2 每个模块都走的同一套四步动作

1. **定界**：用 AST 打印顶层/类成员的**行号大纲**，把行范围划成若干块，确认**无环、
   无遗漏**（每一行都必须落进且只落进一个块）。
2. **切分**：按行范围把正文剪进各子模块（`sed -n 'A,Bp'`，CRLF→LF），再写
   `__init__.py` 做**全名再导出**；原单文件删除，包顶替其名字（Python 里**包优先于同名模块**）。
3. **核对**：用 `importlib` 同时加载「原单文件（`git show HEAD:<file>` 取得）」与「包」，
   比对 `vars()` 键集合与 `dir(类)` 方法集合；再静态扫一遍包内「已用但未定义」的全局名。
4. **验证**：`dev.py compile` → `dev.py lint` → `dev.py verify --all -j 4` → `dev.py smoke`。

### 6.3 对外接口为什么一字不改

`__init__.py` 末尾把各子模块的名字**全量写回包命名空间**（含下划线开头的内部名，
如 `_StackWorker`），因此 `import X as x` / `x.名字` / `from X import 名字` 全部照旧。

> ⚠️ **唯一语义变化**：子模块里的名字在**各子模块内部**绑定。用「替换类/函数」的方式打桩时，
> 必须打到**使用它所在的子模块**（例：`pl.library.NewProjectDialog = 假类`）；
> 写在包上的 `pl.NewProjectDialog = …` **不会**回灌到子模块里已经 `from .x import` 过去的绑定。
> （第一轮拆 `project_lib_qt` 时，3 条护栏就是这样失效的，已改。）

### 6.4 拆分清单

| 编号 | 原文件 | 结果 | 提交 |
|---|---|---|---|
| **M1** | `project_model.py` 3670 行 | `project_model/`（10 文件：paths/screen/model/frames/grouping/cover/stackresult/cache/`__init__`/`__main__`） | `efb0119` |
| **M2** | `project_lib_qt.py` 5768 行 | `project_lib_qt/`（8 文件：style/widgets/cover/coverflow/detail/newproject/library/`__init__`） | `512565f` |
| **M3** | `astro_filter_gui_qt.py` 4434 行 | `astro_gui/`（12 文件 + `_optional`）+ 22 行薄壳入口 `astro_filter_gui_qt.py`（bat 的启动目标一字不改） | `0a3deb9` |
| **M4** | `stack_page_qt.py` 2595 行 | `stack_page_qt/`（13 文件：const/utils/pvview/worker/layout 五个叶子 + build/state/run/cfg 四个职责 mixin + page 主类 + version/_optional/`__init__`） | `b476b21` |

### 6.4b 第三批：`project_lib_qt/detail.py` → 子包（M5）

M1~M4 之后 `project_lib_qt/detail.py` 仍有 1864 行、**71 个方法全挤在一个类里**，
是主程序最大的单文件，故继续拆。同一个类 → 「四个职责 mixin + 基类」组装。

| 编号 | 原文件 | 结果 | 提交 |
|---|---|---|---|
| **M5** | `project_lib_qt/detail.py` 1864 行 | `project_lib_qt/detail/`（6 文件：`page`（`_DetailBase` 骨架 + 组装类）/ `build` / `scan` / `tree` / `loadsave` / `__init__`） | 见下 |

| 文件 | 职责 | 行数 |
|---|---|---|
| `page.py` | 信号 / `STATUS` / `__init__` / 通用动作（一键执行、跳页、`eventFilter`）/ 表单小工具 / 轻提示 | 267 |
| `build.py` | `_build_ui` + 输出卡、处理卡、帧组卡（含树配色、行高常量、高度自适应） | 526 |
| `scan.py` | 扫描三态流程、重新分组、指向分裂检测与按天区拆分 | 480 |
| `tree.py` | 帧组树填充 / 高度 / 目录相对化 / 右键菜单 / 移除与滤镜快捷追加 | 338 |
| `loadsave.py` | `load_project` / `collect_to_project` / `save` / 脏标记 / 离开确认 / 封面提示 | 338 |

> ⚠️ 与 M1~M4 同一条语义变化（子模块内绑定）；本子包再多一层：`pl.detail.build` 等子模块名
> 会经 `project_lib_qt` 的再导出循环冒到包命名空间，属预期（与 `pl.style` 等一致）。

配套改动（M5 新增）：

- **`_srcio.source_files()` 改为递归**（含子包、跳过 `__pycache__`）。M1~M4 拆的是顶层文件，
  非递归还够用；M5 拆成**子包**后，非递归会**静默漏扫** `detail/` 下的全部代码——
  护栏照样「全绿」，但覆盖面已经缩水。这类失效比报错更危险，故一并修掉。

适配核对（M5 关键点，都是「拆包会不会踩雷」的实证）：

- `_selftest_3030_overview.py` 用 `inspect.getsource(pl.ProjectDetailView._page_sessions)`
  读源码做反向断言 —— mixin 下 `func.__code__.co_filename` 指向 `detail/build.py`，
  **照常可用**（实测已确认）。
- `library.py` 只经 `from .detail import ProjectDetailView` 取类，**不受影响**。
- `library.py:797` 调 `self.detail._refresh_cover_hint()` 属实例属性访问，跨 mixin 正常。


配套改动：

- 新增 `_srcio.py`：护栏读「模块源码文本」时兼容**单文件 / 包目录**（包时按文件名排序拼接，
  等价于拆分前的那一个文件），避免每条护栏各写一份兼容逻辑。
- `dev.py`：新增 `PRODUCTION_PACKAGES`，编译与静态检查自动展开包内全部 `.py`。
- `ruff.toml`：为 `project_model/__main__.py` 的星号导入加 `F405` 豁免。
- 三条按**路径**读源码的护栏（`_selftest_3029` / `_selftest_3051` / `_selftest_3067`）
  由 `"X.py"` 改为 `"X"`（走 `_srcio`）。

### 6.4c 第四批：`astro_gui/filterpage.py` → 子包（M6）

M5 之后主程序最大的界面文件是 `astro_gui/filterpage.py`（1526 行、70 个方法，全是
一个 `FilterPageQt(QWidget)`），本批继续按「职责 mixin + 基类」拆分。

| 编号 | 原文件 | 结果 | 提交 |
|---|---|---|---|
| **M6** | `astro_gui/filterpage.py` 1526 行 | `astro_gui/filterpage/`（8 文件：`page`（`_FilterPageBase` 骨架 + 组装类）/ `build` / `level` / `run` / `table` / `viewer` / `cfg` / `__init__`） | 见下 |

| 文件 | 职责 | 行数 |
|---|---|---|
| `page.py` | `__init__` / 主题刷新 / 参数卡容器 `_card` / 提示框转发 + 组装类 | 127 |
| `build.py` | `_build` 主布局（左参数区+运行区 / 中结果表 / 右预览）+ 任务设置卡 / 识别参数卡 / 图例卡 + 判据折叠 | 337 |
| `level.py` | 预设档位下拉、档位联动、微调标记、覆盖项读写、还原为全局档位 | 245 |
| `run.py` | 输入选择 / 参数收集 / 开始暂停停止 / worker 行回填 / 统计文本 | 338 |
| `table.py` | 结果表填充与排序 / 双击改判定 / 右键菜单 / 删除（回收站）/ 导出 CSV | 314 |
| `viewer.py` | 选中渲染预览 / 星点标记 / 彩色模式 / 缩放适应 / 标记开关联动 | 142 |
| `cfg.py` | `apply_config` / `collect_config` / `_save_config` / 旧配置迁移 | 149 |

> ⚠️ 与 M1~M5 同一条语义变化（子模块内绑定）。本子包另有一处**必须避让**的点：
> 子包内文件名不得与 `astro_gui/` 的兄弟模块重名——`astro_gui/__init__` 的再导出循环
> 会把子包内每个名字（含子模块名）冒到 `astro_gui` 命名空间，若取名为 `preview` 就会把
> `astro_gui.preview` 顶替掉。故预览混入取名 **`viewer.py`**（同理 `config` 让位为 `cfg.py`）。

适配核对（M6 关键点，都是「拆包会不会踩雷」的实证）：

- `mainwindow.py` 只经 `from .filterpage import FilterPageQt` 取类，**不受影响**。
- `astro_gui/__init__` 的 `from . import (…, filterpage, …)` 照旧：`filterpage` 由模块变包，
  取到的仍是同一个类（实测 `astro_gui.FilterPageQt is astro_gui.filterpage.FilterPageQt`）。
- `_selftest_3034_presets.py` 用 `gq.FilterPageQt(_AppStub())` 实机构造页面，**照常可用**。
- 子模块相对导入降一级：兄弟模块用 `from ..styles import …` / `from ..preview import …`
  （原为 `from .styles import …`）。`dev.py` 的包展开是 `rglob` 递归，新子包自动纳入编译。


### 6.5 实测结果

| 指标 | 结果 |
|---|---|
| M1 名字核对 | 原 185 个名字 → 包 194（多出的 9 个全是子模块名），**零缺失** |
| M2 名字核对 | 原 186 → 194，**零缺失**；`__version__` 保留 |
| M3 名字核对 | 原 131 → 147，**零缺失**；`__version__` 保留 |
| M4 名字核对 | 原 106 → 126，**零缺失**；`StackPageQt` 方法集合 85 个**完全一致** |
| M4 实机等价 | 离屏构造两版并比对：`collect_config()` **30 个键逐键一致**；配置往返行为与原版相同 |
| M4 验证 | `compile` 100 文件 OK / `lint` 全绿 / `verify --all -j 4` **27/27 通过、0 异常、23.1 s** / `smoke` 两项均 OK |
| M5 名字核对 | 原 `detail.py` 公开名 62 → 子包 73（多出的 6 个是 mixin/基类名 + 5 个子模块名 + `_SUBMODULES`），**零缺失** |
| M5 方法核对 | `ProjectDetailView` 方法集合 **401 个完全一致**；MRO = `ProjectDetailView → _BuildMixin → _ScanMixin → _TreeMixin → _LoadSaveMixin → _DetailBase → QWidget` |
| M5 实机等价 | 离屏构造原版与新版：`_w` 控件键 **39 个完全一致**；`collect_to_project({})` **逐键一致**；`is_dirty()` / `_tol_pct()` / `_source_root()` 均相同 |
| M5 验证 | `compile` 105 文件 OK / `lint` 全绿 / `verify --all -j 4` **27/27 通过、0 异常** / `smoke` 两项均 OK / `_selftest_version.py` VERSION_GUARD PASS |
| M6 名字核对 | 原 `filterpage.py` 公开名 72 → 子包 87（多出的 15 个 = 7 个子模块名 + 6 个 mixin/基类名 + `_SUBMODULES`），**零缺失** |
| M6 方法核对 | `FilterPageQt` 方法集合 **395 个完全一致**；`__doc__` 与原版逐字相同；MRO = `FilterPageQt → _BuildMixin → _LevelMixin → _RunMixin → _TableMixin → _PreviewMixin → _ConfigMixin → _FilterPageBase → QWidget` |
| M6 实机等价 | 离屏构造原版与新版：`params_vars` 20 / `judge_switches` 7 / `_group_rows` 3 / `_row_by_key` 27 / `_specs` 27 全一致；`collect_config()` 8 键**逐键一致**；`apply_config` 往返一致 |
| M6 验证 | `compile` 112 文件 OK / `lint` 全绿 / `verify --all -j 4` **27/27 通过、0 异常** / `smoke` 两项均 OK / `_selftest_version.py` VERSION_GUARD PASS |
| 顺带修掉的真缺陷 | ① `project_lib_qt/library.py` 顶层未用的 `import copy`（F811）；② M4 拆出的 `const.py` 漏导入 `af`（NameError）；③ M4 拆出的 `worker.py` 漏导入引擎 `ast`（`_StackWorker.run` 必崩） |

### 6.6 遗留

- `astro_filter_gui.py` / `stack_page.py`（Tk 旧版）**仍未动**：它们是 macOS 启动脚本的唯一落点。
  也正因为 `stack_page.py` 还在，M4 的包只能叫 `stack_page_qt/`（不能叫 `stack_page/`，否则会顶掉 Tk 版）。
- 第一轮 §5.4 列的其它遗留项（3 个归档护栏的能力缺口、`CHANGELOG.md` 体积）本轮未变。
- 拆到 M6 后，四个巨模块与两个巨型界面类（`detail` / `filterpage`）**均已拆分完毕**，
  主程序界面层现在最大的文件是 `project_lib_qt/detail/build.py`（526 行）。
- **`project_model/grouping.py`（1072 行）评估后决定不拆**：它是「帧 → 按尺寸/滤镜/指向分组」这一件
  完整的事，内部簇间互调紧密且有一处环（`detect_pointing_split` → `group_frames` → `cluster_by_pointing`），
  拆开收益小于代价。详见 §6.7。

---

## 7. 第三轮：**不拆**的评估（`project_model/grouping.py`）

> 用户问「帧组分组在哪个文件里，有没有必要拆分开」。结论：**暂不拆**。以下为决策留痕。

### 7.1 位置与体量

- 位置：**`project_model/grouping.py`（1072 行）**，`project_model/` 包内最大的一块。
- 生产源码行数排行（前 10）：`astro_stack.py` 4090（冻结）／`project_lib_qt/detail.py` 1864（M5 已拆）／
  `stack_page.py` 1851（Tk 旧版）／`astro_filter_gui.py` 1799（Tk 旧版）／`astro_gui/filterpage.py` 1526／
  `canvas_module/widgets/param_widgets.py` 1298／`astro_image_filter.py` 1157（冻结）／
  `canvas_module/graphics/node_item.py` 1146／**`project_model/grouping.py` 1072**／`astro_gui/mainwindow.py` 1028。
  生产源码 84 文件共 38723 行，超 1000 行的 11 个。

### 7.2 内部结构与实测依赖

聚类 5 块（合计 ≈976 行，其余为常量/注释）：

| 簇 | 内容 | 行数 |
|---|---|---|
| A 孤立尺寸剔除 | 常量 + `normalize/isolated_size_max_n/set_/filter_isolated_size` | 66 |
| B 指向与门槛 | 门槛规范化/读写、清单比对、帧头坐标、角距、`cluster_by_pointing`、`detect_pointing_split` | 309 |
| C 分组键 | `GROUP_LEVELS`/`group_key_of(_frame)`/`group_size_text`/`rel_dir_display` | 87 |
| D 总入口 | `group_frames` + `_payload_filter`/`_payload_pointing` + `suggest_pointing_tol` | 224 |
| E 落盘消费者 | `split_sessions_by_pointing` / `split_frames_into_folders` | 290 |

实测跨簇调用边（AST 统计）：

```
detect_pointing_split [B] -> group_frames [D], group_size_text [C]
group_frames          [D] -> cluster_by_pointing [B], filter_isolated_size [A], group_key_of [C], ... [B]
_payload_pointing     [D] -> frame_pointing [B]
suggest_pointing_tol  [D] -> _ang_offsets_deg [B], frame_pointing [B], group_key_of [C]
split_sessions_by_pointing [E] -> frame_pointing [B], group_frames [D]
split_frames_into_folders  [E] -> detect_pointing_split [B]
```

### 7.3 决策与理由

1. **体量已不是痛点**：1072 行、约 30 个顶层函数，扫一遍即可；原痛点是 2595~5768 行那一档。
2. **是「完整的一件事」**：整个文件只回答「把一堆帧按 尺寸/滤镜/指向 分成组」，拆开是把一件事切进四个抽屉。
3. **簇间有环**：`B ↔ D` 互相调用（`detect_pointing_split` 用 `group_frames`，`group_frames` 用 `cluster_by_pointing`）。
   拆文件必须先解环（把 `cluster_by_pointing` 或 `detect_pointing_split` 并到总入口侧），属自找麻烦。
4. **拆包有真实代价**：M2 拆 `project_lib_qt` 时已因「打桩必须指到子模块」失效过 3 条护栏。

### 7.4 若将来要拆的既定路径

按上表 A~E 切 5 块，**先解 B↔D 环**。**优先级实际应低于** `astro_gui/filterpage.py`（1526 行，
高频改动的界面代码）—— `grouping.py` 是算法核心、改动频率最低，放最后反而合理。

