# PROJECT_MAP.md — 项目地图（**接手第一份读这个**）

> 一页纸讲清：这是什么、代码在哪、怎么验证、改码有什么铁律。
> 需要更深细节再按 §7 指针跳转。**本文件是唯一「始终同步」的入口**；
> `AGENTS.md` 的 §2 文件表停留在 v3.0.57，已过期，只作历史参考。

| 项 | 值 |
|---|---|
| 项目 | AstroImageFilter —— 天文摄影「筛选 + 对齐堆栈」工具 |
| 项目根 | `H:\astro_image_filter`（git，分支 `master`） |
| 主程序版本 | **v3.1.34**（`astro_gui/version.py` / `stack_page_qt/version.py` / `project_lib_qt/__init__.py` 三处 `__version__` + `启动_GUI.bat` 标题）；另有打包版 **v3.0.8_beta_0.1**（`_old_version/_v308beta01_fix_src`，引擎 v1.19.5） |
| 画布模块版本 | **v0.9.28**（独立版本线，唯一出处 `canvas_module/main.py` 的 `__version__`） |
| 引擎版本 | 识别引擎 **v2.11.0**、堆栈引擎 **v1.31.3**（⚠️ **两者冻结**，见 §5；识别引擎 v2.11.0 为**首次破例**，新增背景光害三判据；堆栈引擎 v1.31.3 为**第 13 次破例**（亮度图改两次 `np.maximum`，185.9→19.1ms/帧、逐位一致），v1.31.2 为第 12 次破例（对齐小图改「内存 / 落盘 / 现算」三档，内存与帧数脱钩），v1.31.1 为第 11 次破例（带高保命线纳入整带回传结果、并行时按 2 份复核），v1.31.0 为第 10 次破例（内存上限不再写死、按本机物理内存动态推导 + 默认比例 60%→90%），v1.30.0 为第 9 次破例（分带合成内存账重算），v1.29.0 为第 8 次破例（帧内背景压平），见 §5） |
| 更新日期 | 2026-10-16 |
| 最近整改 | 见根目录 **`REFACTOR_LOG.md`** |

---

## 1. 这是什么

一个天文摄影工具，两套代码**同仓并存、互不依赖**：

| 代码 | 位置 | 状态 | 说明 |
|---|---|---|---|
| **主程序** | 根目录 `*.py` | 稳定，**不常动** | PySide6 + qfluentwidgets 的四页 GUI：项目库 / 筛选识别 / 对齐堆栈 / 全局设置。调用两个引擎做筛选与堆栈 |
| **无限画布** | `canvas_module/` | **当前主线，常动** | ComfyUI 风格节点式后期处理，独立版本线。⚠️ **尚未接入主程序**（零引用），用 `python canvas_module/main.py` 单独启动 |

> 判断「该改哪边」：画布相关的功能改 `canvas_module/`；主程序界面/项目库/设置改根目录那几个 `*_qt.py`。

---

## 2. 目录地图

```
astro_image_filter/
├─ dev.py                  ★ 唯一开发入口（验证/编译/冒烟/检查，见 §3）
├─ canvas_module/          ★ 当前主线（节点式后期）
├─ project_lib_qt/         主程序·项目库界面层（包）
│    └─ detail/            　└ 项目详情页子包（page 骨架 + build/scan/tree/loadsave 四个 mixin）
├─ project_model/          主程序·数据层（包，无 Qt 依赖）
├─ astro_gui/              主程序·主窗口 + 筛选识别页（包）
│    └─ filterpage/        　└ 筛选识别页子包（page 骨架 + build/level/run/table/viewer/cfg 六个 mixin）
├─ astro_filter_gui_qt.py  入口薄壳 → `from astro_gui import *`（bat 的启动目标）
├─ stack_page_qt/          主程序·对齐堆栈页（包）
├─ settings_page_qt.py     主程序·全局设置页
├─ pipeline_runner.py      主程序·后台执行器（FIFO 队列）
├─ qt_ui_kit.py            主程序·控件/主题小工具（唯一入口）
├─ ui_metrics.py           主程序·8pt 间距令牌（唯一出处）
├─ applog.py               主程序·日志唯一出口
├─ catalog.py / gear_presets.py / run_ledger.py   主程序·纯数据
├─ astro_image_filter.py   ⚠️ 引擎·筛选（冻结）
├─ astro_stack.py          ⚠️ 引擎·堆栈（冻结）
│
├─ _selftest_*.py          版本护栏自检（沿版本累积；由 dev.py 统一调度）
├─ _dev/_check_canvas_*.py 画布模块回归自检
├─ _archive/               历史归档（⚠️ 已 .gitignore，不进版本库）
│    └─ refactor-20261011/  2026-10-11 架构整改归档（一次性脚本/过期护栏/停用文档）
├─ _shots/                 截图取证图（已 .gitignore）
├─ .devcache/              dev.py 的本机缓存（耗时统计 / lint venv，已 .gitignore）
│
├─ PROJECT_MAP.md          ★ 本文件（首读）
├─ REFACTOR_LOG.md         ★ 架构整改日志（决策/验证/提交）
├─ CHANGELOG.md            版本变更记录（体量大，按需检索）
├─ AGENTS.md               改码铁律与禁区（§2 文件表已过期）
├─ ARCHITECTURE.md         分层/调用链/线程模型
├─ GOTCHAS.md              踩坑记录（现象/原因/解法）
├─ DEV_GUIDE.md            环境、启动、打包、验证
├─ PRD.md / README.md      产品需求 / 面向用户说明
└─ FILE_LAYOUT.md          目录分区规则
```

---

## 3. 怎么验证（★ 最重要）

**唯一入口：`python dev.py`**（不要再去人工挑一堆脚本跑）

```bash
python dev.py verify          # 默认：快速集（约 25 秒，6 个核心用例）
python dev.py verify --all    # 全量（27 个用例，约 60 秒）
python dev.py verify --only canvas     # 只跑名字含 canvas 的
python dev.py verify --list   # 列出全部用例、分级与最近耗时
python dev.py compile         # 生产源码一次 py_compile
python dev.py lint            # 静态检查（未定义名/未用导入等真实问题）
python dev.py smoke           # 离屏启动冒烟（主程序 + 画布）
python dev.py check           # compile + lint + verify(fast) 一把梭
python dev.py setup           # 一次性：装 lint 工具（隔离 venv，不污染全局）
```

要点：

- 自动用**真机解释器**（`C:\Users\Administrator\AppData\Local\Python\bin\python.exe`，
  带 PySide6/numpy/cv2/astropy）。系统默认 `python` **没有 PySide6**，别用。
- 每个用例都在**离屏 + 隔离配置目录**下跑，不弹窗、不污染真实配置。
- 每个用例有**硬超时**，超时会杀掉整棵进程树——不会像以前那样把 `pythonw.exe` 堆住。
- 并行 4 路，所以「改一行代码」的常规验证是**几十秒**，不是半小时。

---

## 4. 改完代码的交付清单

1. `python dev.py compile` 通过。
2. `python dev.py lint` 全绿。
3. `python dev.py verify` 通过（改动波及大时用 `--all`）。
4. 版本号按 §5-R1 递增（**仅当确实改了行为**；纯内部清理不升）。
5. 改动文件头部按既有格式补一条修订记录。
6. 文档同步：`CHANGELOG.md` 追加条目；影响接口的补 `PRD.md` / `README.md`。

---

## 5. 改码铁律（违反视为破坏性改动，节选自 `AGENTS.md` §4）

| 编号 | 铁律 |
|---|---|
| R1 | **版本号递增**：改了 GUI 行为 → GUI 版本 +0.0.1，并同步各 `__version__` 声明、`启动_GUI.bat` 标题、窗口标题、`CHANGELOG.md`。**纯内部清理（等价重构）不升版** |
| R2 | **补文件头修订记录**：版本号 + 日期 + 逐点「改了什么、为什么」 |
| R3 | **引擎一行不动**：`astro_image_filter.py` / `astro_stack.py` **禁止修改**（要新能力就报需求）。它们也**不纳入静态检查**（`ruff.toml` 已排除） |
| R4 | 只改该改的层，别顺手重构无关模块 |
| R5 | **中文日志**：面向用户的日志/提示/错误一律中文 |
| R6 | **配置兼容**：`config.json` 键名与取值**只增不改**，缺失回退默认值 |
| R7 | **不阻塞界面**：耗时活放 `QThread`，信号回主线程 |
| R8 | **删除可逆**：用户文件删除走回收站，禁止 `os.remove` 直删 |
| R9 | **路径与日期**：文档/代码里路径用反斜杠风格；`strftime()` 格式串**禁止写中文** |
| R10 | **取值与 Tk 版逐项一致**（见 `PRD.md` §6.4），不要自创口径 |

### 禁区速记

- 改/删系统目录；改引擎；改历史留档（`*.bak_*`、`_archive/` 里的东西）。
- 用系统默认 `python` 跑 Qt 代码。
- 自检时用真实配置目录（必须隔离）。
- 在根目录新建一次性脚本/截图（放 `_dev/` 或 `_shots/`，见 `FILE_LAYOUT.md`）。

---

## 6. 常见坑（详细见 `GOTCHAS.md`）

- **换行符**：`启动_GUI.bat` 是 **CRLF + GBK 编码**（绝不能用文本模式读写，会截成 0 字节）；
  `canvas_module/` 全 **LF**；四个拆分包（`project_model/` / `project_lib_qt/` /
  `astro_gui/` / `stack_page_qt/`）与各自入口薄壳、以及两个子包
  `project_lib_qt/detail/`、`astro_gui/filterpage/` 也全 **LF**。
  改完用 `git ls-files --eol <file>` 核对。
- **拆分包怎么用**：包是**全名再导出**的，`import X as x` / `x.名字` / `from X import 名字`
  全部照旧。**但**：子模块里的名字在**各子模块内部**绑定 —— 用「替换类/函数」打桩时，
  必须打到**使用它所在的子模块**（如 `pl.library.NewProjectDialog = 假类`），
  写在包上的 `pl.NewProjectDialog = …` 不会回灌。
- **子包内文件名不得与父包兄弟模块重名**：父包 `__init__` 的再导出循环会把子包内每个
  名字（含子模块名）冒到父包命名空间。`astro_gui/filterpage/` 里若取名 `preview.py` 就会
  顶替掉 `astro_gui.preview` —— 故预览混入取名 `viewer.py`、配置取名 `cfg.py`。
- **按路径读源码必须走 `_srcio`**：`source_files()` 是**递归**的（含子包、跳过 `__pycache__`）。
  自己写 `os.listdir()` 会漏掉子包 —— 护栏会「全绿」但覆盖面悄悄缩水，比报错更危险。
- **离屏渲染没有字体**：测带文字的布局必须用真机解释器且**不要**设 `QT_QPA_PLATFORM`。
- **`canvas_module/main.py` 的 docstring 是普通 `"""`**：里面路径一律写正斜杠。
- 画布自检的 `ck()` 是**静默累积**（结尾打总数），不要以为没输出就是没跑。

---

## 7. 我该读哪份

| 我想知道… | 读 |
|---|---|
| 项目怎么跑、怎么验证、有什么铁律 | **本文件** |
| 这次架构整改改了什么、为什么、怎么回退 | **`REFACTOR_LOG.md`** |
| 某个版本改了什么 | `CHANGELOG.md` |
| 模块怎么分层、线程/多进程模型 | `ARCHITECTURE.md` |
| 踩过的坑 | `GOTCHAS.md` |
| 环境安装 / 打包 exe | `DEV_GUIDE.md` |
| 产品功能与默认参数 | `PRD.md` / `README.md` |
| 新建文件放哪 | `FILE_LAYOUT.md` |
| 改码细节铁律与禁区（更细） | `AGENTS.md` §4 / §5 |
| **已诊断、但用户还没拍板的事** | **§8 待决问题** |

---

## 8. 待决问题（已诊断，未落地）

> 下面这些是**查清根因、但用户尚未拍板或已明确暂缓**的事。想了解「现在的代码怎么跑」可以跳过本节。

### 8.1 天区分组判据有天生缺陷（马赛克相邻面板被并进同一片）

> ✅ **已修（GUI v3.1.34 / `GROUP_ALGO` 2026-10-16.v1）**：判据已按下面的「路②」改成完整链接
> （组内坐标跨度 < 半视场）。实测 NGC 1499：旧 9 组（2 组超门槛、峰值 3.88×）→ **新 13 组、
> 0 违约**（LP 恰好 10 片 ＝ 真值，IRCUT 3 片）；单一指向项目（IC 1396 / hudie2-1）结果一字不变，
> 老项目下次「扫描」或「重新分组」会自动补算一次。下面留作当时的诊断背景。

- **现象**：NGC 1499 马赛克项目的 g1 / g2 两片，PNG 白茫茫，FITS 里有**边界笔直**的大块背景不均
  （g1 沿宽 71%、g2 沿高 72%；同项目干净的片只有 1~9%）。
- **根因（已复现）**：`project_model/grouping.py::cluster_by_pointing` 是**连接式（单链）聚簇**——
  「与簇内**任一**成员够近即并入」。顺着一串帧，能把头尾指向差 1° 的两片串成一簇。
  ⚠️ **不是门槛太松**：该项目 `pointing_tol_pct=14`（比默认 50 紧 3.5 倍）照样串。
- **正确判据**：改成「组内**任意两帧**都够近」⟺ 组内坐标跨度 < `hx, hy`（O(n·组数)，与完整链接等价）。
- **门槛实测（LP 桶 4747 帧）**：自然间隙 **4.2%~6.8%**；间隙内任取一值结果相同 →
  门槛语义 =「落在哪个间隙」而非精确值。细扫 6%~10% 前 7 大组**完全不变**（最稳）；
  现状 14% **被 12% 全面压制**。真值 = LP **10 片**（现状只出 5 片）。
- **三条候选路**：① 只调该项目门槛 + 重新分组；② 判据换「组内任意两帧」（**治本**，动分组 +
  必须升 `GROUP_ALGO`）—— **已于 v3.1.34 落地**；③ 马赛克场景给门槛自动建议值（未做）。

### 8.2 门槛「建议」放在哪个入口

- **不新增入口**，升级已有那一行：`天区门槛 [__] % 视场 [重新分组]`
  （`project_lib_qt/detail/build.py`，帧组表格正上方，是门槛**唯一**输入点）。
- **三个时机全覆盖**：建项目首扫 / 增删素材重扫 / 手填门槛时参考。
- **现状已有一半**：首扫会调 `pm.suggest_pointing_tol()`（C1「找最大断崖」，**只给单点值**）填进门槛框。
- **缺两条**：① 增删素材后重扫**不重算**建议（沿用旧值）；② 只给单点、不给**范围**。
- **关键认知**：门槛管的是「落在哪个间隙」→ 界面上**显示范围比显示单点更有用**。
- ⚠️ **顺序**：入口依赖 8.1 的策略先改；策略不改，建议值也是给错判据算的 → **先定策略，再谈入口**。
  展示形态（常驻小字 / 点击弹卡片 / 升级扫完弹窗）**待定**。

---

*（本文件由架构整改引入，随代码同步维护；发现与现状不符请直接改这里。）*
