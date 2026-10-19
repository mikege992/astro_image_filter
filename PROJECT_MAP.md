# PROJECT_MAP.md — 项目地图（**接手第一份读这个**）

> 一页纸讲清：这是什么、代码在哪、怎么验证、改码有什么铁律。
> 需要更深细节再按 §7 指针跳转。**本文件是唯一「始终同步」的入口**；
> `AGENTS.md` 的 §2 文件表停留在 v3.0.57，已过期，只作历史参考。

| 项 | 值 |
|---|---|
| 项目 | AstroImageFilter —— 天文摄影「筛选 + 对齐堆栈」工具 |
| 项目根 | `H:\astro_image_filter`（git，分支 `master`） |
| 主程序版本 | **v3.1.55**（`astro_gui/version.py` / `stack_page_qt/version.py` / `project_lib_qt/__init__.py` 三处 `__version__` + `启动_GUI.bat` 标题）；另有打包版 **v3.0.8_beta_0.1**（`_old_version/_v308beta01_fix_src`，引擎 v1.19.5） |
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
│    └─ detail/            　└ 项目详情页子包（page 骨架 + build/scan/tree/loadsave/groupmap/preview 六个 mixin）
├─ project_model/          主程序·数据层（包，无 Qt 依赖）
├─ astro_filter_gui_qt.py  入口薄壳 → 最顶部（且**只在主进程**）`app_splash.start()`，再 `from astro_gui import *`（bat 的启动目标）
├─ app_splash.py           ★ 启动提示卡（纯 ctypes/Win32，**不许引重库**）：**一张卡**，第一帧就带版本/更新/署名；`set_ready()` 只把底栏换成「开始使用」（v3.1.62，尺寸不变）
├─ astro_gui/              主程序·主窗口 + 筛选识别页（包）
│    ├─ whatsnew.py        　└ 更新清单**唯一出处**（发版只改这个文件）
│    └─ filterpage/        　└ 筛选识别页子包（page 骨架 + build/level/run/table/viewer/cfg 六个 mixin）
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
  必须升 `GROUP_ALGO`）—— **已于 v3.1.34 落地**；③ 马赛克场景给门槛自动建议值 ——
  **已于 v3.1.35 落地**（见 §8.2，建议区间 8~11% 正好落在这里的「自然间隙」上）。

### 8.2 门槛「建议」放在哪个入口

> ✅ **已落地（GUI v3.1.35）**：按下面「不新增入口、升级现有那一行」做成 —— 门槛框右边常驻
> 一行小字「建议 8~11%」（可点即填、**落在区间外才变色**并补「当前 N 在区间外」），
> tooltip 写明「共分 N 片 / 片内最松处重合 X% / 片间最密处重合 Y%」。当时缺的三条全补齐：
> ① 增删素材重扫**也重算**；② 给**区间**不给单点；③ 展示形态＝常驻小字。另外原算法
> （C1 找最大断崖）已被**扫门槛找「结果不变」的段**取代，选段还加了**两条重叠判据**
> （防粘住 / 防拆碎，详见 `project_model/grouping.py::_sweep_point` 与 CHANGELOG v3.1.35）。
> 下面留作当时的分析。

- **不新增入口**，升级已有那一行：`天区门槛 [__] % 视场 [重新分组]`
  （`project_lib_qt/detail/build.py`，帧组表格正上方，是门槛**唯一**输入点）。
- **三个时机全覆盖**：建项目首扫 / 增删素材重扫 / 手填门槛时参考。
- **现状已有一半**：首扫会调 `pm.suggest_pointing_tol()`（C1「找最大断崖」，**只给单点值**）填进门槛框。
- **缺两条**：① 增删素材后重扫**不重算**建议（沿用旧值）；② 只给单点、不给**范围**。
- **关键认知**：门槛管的是「落在哪个间隙」→ 界面上**显示范围比显示单点更有用**。
- ⚠️ **顺序**：入口依赖 8.1 的策略先改；策略不改，建议值也是给错判据算的 → **先定策略，再谈入口**。
  展示形态（常驻小字 / 点击弹卡片 / 升级扫完弹窗）**待定**。

### 8.3 详情页「天区门槛漂移图」（原「第 4 块」）

> ✅ **已落地（GUI v3.1.37）**：**并在「成品预览」卡里**（同屏上下两块 —— 上成品预览、
> 中漂移图、下成品切换卡条），进页面**后台自动算** + 落盘缓存
> （`<过程文件目录>/group_map.json`，1499 马赛克 5888 点 **154KB**，二次进页面 **0.1s**）。
> 实现＝`project_lib_qt/detail/groupmap.py`（`GroupMapView` + `_GroupMapMixin`），
> 沿革与实测见 CHANGELOG v3.1.37。
>
> ⚠️ **v3.1.38 位置又改了一次**：预览卡改成「**一张卡、三个头**」（原始帧 / 漂移图 /
> 成品图**同位置切换**），漂移图不再是「卡里的中间一块」，而是切过去的**整页**、吃满
> 整张卡（`GroupMapView` 由 `Fixed` 改 `Expanding`，`GROUPMAP_H` 变成"最小高"）。
> 原始帧预览是这一版**新增**的（`detail/preview.py`），跟着帧组表选中行走。见 CHANGELOG v3.1.38。

- 图上（**v3.1.41 定版**）：每帧指向按 `(dRA·cosδ, dDec)` 投影 → **每组一个带编号的
  小框**（＝该组帧指向的包围范围，**只算跨度、不加视场**；框 <12px 不写号，两个号会
  互相压住时后画的跳过）→ **每个分组的成品画幅框全部画出**（v3.1.41，用户 2026-10-17
  定「全部显示、按画幅设定展现结果」；边长按处理卡「画幅」档折算，`_canvas_extent()`：
  min 交集 / cog 重心 / max 并集）→ 灰白虚线门槛框当尺子。
  ★★ **颜色＝滤镜**（v3.1.41）：`LP`＝荧光紫 `#c77dff`、`IRCUT`＝荧光绿 `#5ef0a8`、
  `HA`/`OIII`/`SII` 各有固定色，未登记的按出现顺序取后备色；组框用同色淡版（填充
  alpha 58）、画幅框用同色浓版（**1.0px** / alpha 205，悬停 1.6px；v3.1.50 前是
  1.8 / 3.0，用户「外面的框太粗了，改细一点」—— 层次改由透明度与亮色承担）—— 不再一律亮蓝。交互＝悬停提亮
  该组 + 其余降到 22%、点击锁定，标签给「第N片 ｜ 滤镜 ｜ 画幅 ｜ 帧数」（v3.1.64 前写「组N」——
  与帧组表备注「第N片」对不上，用户报过「备注和漂移图不一致」）。
  ⚠️ 缓存点结构 **v3** 带滤镜序号，指纹含滤镜；旧缓存自动重读。
  ⚠️ **别再回到「每帧一个框」**（5888 帧＝2.3 万条线，必然成网，v3.1.39 的教训）。
- ★★ **分组一变图必须跟着变（v3.1.44）**：`_groupmap_start()` 的触发点已收敛到
  `tree._fill_sessions()` 末尾（扫描 / 重新分组 / 按坐标拆分都经过它）+ `_delete_selected()`
  里单独一处。**别再只放在 `load_project` 里** —— v3.1.43 之前就是这样，重新分组后
  图停在旧分组（用户 2026-10-17 报「视框应该实时更新」）。
  ⚠️ 缓存 **v4**：每个点多存一个「路径短键」（`_gmap_key` 12 位 md5）→ 分组变了但
  帧集合没变时 `_groupmap_reuse()` 按路径把旧坐标挂到新组号上，**0.2s 出新图**，
  不重读帧头；扫描增删帧后缺失 > 2% 才老实重读。`_MapReader.done` 载荷随之变成
  `(点列表, 路径短键)`，`_groupmap_on_read` 兼容老形状。
- 2026-10-15 原定的「门槛旁小按钮 + 就地展开」已被 2026-10-16 的
  「**合并进预览卡**」取代（用户改口）。
- ✅ **2026-10-15 那条「按分组结果着色」已在 v3.1.39 落地**，v3.1.40 按「眼花」反馈与
  资料库提示词重做（组框只画中心跨度、蓝框悬停才画），v3.1.41 又按用户要求改为
  **画幅框全部显示 + 颜色按滤镜分**（荧光紫主色）。

---

### 8.4 详情页版式：左右两列 **可拖**，默认 **2 : 1**（v3.1.47）

`detail/build.py`：两列各包一层 `QWidget` 塞进 `_ColSplitter`（`QSplitter` 子类，
把手宽 = `CARD_GAP(16)`，所以视觉缝隙和以前一样）。

| 项 | 取值 / 位置 |
|---|---|
| 默认比例 | `SPLIT_DEFAULT = 2/3`（左 2 : 右 1） |
| 限幅 | `SPLIT_MIN = 0.30` / `SPLIT_MAX = 0.80` |
| 记忆 | `settings.json` 的 `ui.detail_split`（`pm.get/set_ui_state`，键 `SPLIT_KEY`） |
| 落盘时机 | 拖动松手后 **400ms**（`_cols_moved` 防抖 → `_cols_save`） |
| 复位 | **双击分隔条** → `_cols_reset()` |
| 缩放窗口 | `_ColSplitter.resizeEvent` → `_cols_follow()` 按记住的比例重铺 |

**为什么右列该比左列窄**：预览画面宽度受**高度**限制（S30 Pro 320 帧是 2160×3840
竖幅，按高度装填），1920 全屏下画面只有约 427 宽 —— 1:1 时右列 916、两侧各白扔
245 黑边，左列却被挤到 920（帧组卡目录行在 1143 窗口下还得折两行）。

**实测**（1920×1040）：默认 `1226/613`；拖到中间 `919/920`（存盘 0.4997）；
缩到 1280 仍 `599/600`；放大 1600 `759/760`；双击复位 `1013/506`。

⚠️ **三个坑，别再踩**：① `createHandle()` 返回 Python 子类 → 段错误，双击改用
事件过滤器；② `resizeEvent` 里 `setSizes()` 会同步递归 → `_busy` 闸；
③ 两列卡片 `geometry()` 是各自容器内坐标，跨列比较要 `mapTo`。

⚠️ `_selftest_3029_grid.py` 里对应断言：「两列默认 2:1（偏差 ≤12）」+「分隔条
handle == CARD_GAP」——**改默认比例要同时改这条断言**。

### 8.5 帧组树：默认**全收拢** + 箭头自绘（v3.1.48）

| 项 | 取值 / 位置 |
|---|---|
| 默认态 | 收拢（`tree._fill_sessions()` 末尾 `self.tree.collapseAll()`） |
| 树高 | 按**可见**行数折算（`_visible_rows`，只数展开着的子行），封顶 6 行 |
| 展开 / 收起 | `tree.itemExpanded` / `itemCollapsed` → `_sync_tree_height()` |
| 箭头 | `build._TreeBranchStyle(QProxyStyle)`，只接管 `PE_IndicatorBranch`；常态 `#d2d2d2`、悬停/选中 `#ffffff` |

**为什么箭头要自绘**：Windows 原生样式（QWindowsVistaStyle）的展开箭头是一张
深色位图，深色底上几乎看不见（用户 2026-10-17 报）；QSS 只能整张换图，改不了颜色。

⚠️ `QProxyStyle` **必须无参构造**（传 `widget.style()` 会接管应用级样式的所有权 →
双重释放）；`setStyle` 不接管所有权 → 页面上要留 `self._tree_style` 引用防回收。

### 8.6 扫描结果弹窗：分组建议表格（v3.1.49）

`detail/scan.py::_SplitReportDialog(MessageBoxBase)`，由
`_check_pointing_split()` 在扫描完成后弹出（判据＝三级分组后不止 1 组）。

| 列 | 内容 | 来源 |
|---|---|---|
| 组 | 组1…组N | 序号 |
| 帧数 | 该组帧数 | `clusters[i]["count"]` |
| 画幅 / 滤镜 | `2160×3840 / LP` | `size_text` |
| 漂移 X / Y | 跨度占视场宽/高的 **%**（悬停补角度） | `drift_x_pct` / `drift_y_pct`；`span_x/span_y`、`fov_x/fov_y` |
| 组内重叠率 | （1−跨度x/视场宽）×（1−跨度y/视场高） | `cover`；< 0.40 标 `_COV_WARN` |

数据全部来自 `pm.detect_pointing_split()`（`project_model/grouping.py::_cluster_drift`），
跨度口径与 `cluster_by_pointing` 一致（首帧为基准、带符号赤经差 ×cosδ）。

⚠️ 弹窗宽度**必须定死**（`self.widget.setFixedWidth(800)`）：概述是自动换行长文本，
`QLabel.sizeHint` 按一行算，不定宽实测撑到 1887px。「组」列 76px 才放得下「组10」。

### 8.7 成品切换卡条：最多 6 张 + 「更多」（v3.1.51）

用户 2026-10-17 截图：「成品预览下面的按钮怎么弄成这样了」—— 按钮互相压住、最右一张跑
出卡片。**根因不是按钮变小**：9 张成品 × 80px + 8×8 间隔 = **784px** 塞进 589px 的卡，
`QHBoxLayout` 空间不足时**既不换行也不滚动**，把位置压到间隔 66（按钮仍 80 宽）→ 重叠 14px。

规则（`build.py`）：

| 项 | 值 / 做法 |
|---|---|
| 一行能摆几个 | `_pv_fit_of(width)`＝`(w + GAP_SM) // (PV_BTN_W + GAP_SM)` |
| 上限 | `PV_MAX_BTNS = 6` 张成品 + 1 个「更多 N」（且总数 ≤ 放得下的个数） |
| 放不下的 | `RoundMenu` 下拉，当前那张标「（当前）」 |
| 选中项被收起 | 「更多」按钮转**主色**（`PBtn(primary=True)` → 另一个类，靠整条重建） |
| 宽度变化 | 容器 `_PvBarHost.resizeEvent` → `_pv_bar_resized()` → 只在小数变了才重建；`_pv_busy` 防递归 |
| 不撑宽卡片 | 容器 `QSizePolicy.Ignored` + `setMinimumWidth(0)`（v3.1.33 的教训） |

实测（NGC 1499，9 张）：容器 589 → 5 张 + 更多 5；895 → 6 张 + 更多 4；330/376 → 2~3 张 +
更多。**最大重叠全部 0**。

---

### 8.8 手动划分的帧组要「跨过」一键执行（v3.1.60）

用户在漂移图上合并 / 拆分帧组后，**一键执行必须照新划分出图**。此前 `stackable_groups()`
无条件调 `pm.split_sessions_by_pointing()`，等于把 `proj["sessions"]` 又按坐标聚了一遍，
手动划分被静默覆盖（用户实测：「一键自动还是按旧分组的处理的」）。

判据＝项目顶层键 **`proj["sessions_manual"]`**（bool）：

| 谁 | 干什么 |
|---|---|
| `detail/groupmap.py::_gsync_apply()` | 合并 / 拆分后置 **True**，并调 `save_quiet()` 立刻写库 |
| `detail/tree.py::_delete_selected()` | 移除分组后置 **True**（移掉的组不许被算回来） |
| `detail/scan.py` 四处（扫描完成 / `_resplit_by_tol` / `_split_in_project` / 按坐标拆到文件夹） | 置 **False**（这几个动作的语义本来就是「按坐标重算」） |
| `pipeline_runner.stackable_groups()` | 见到 True → `_groups_of_sessions(manual=True)`，**不调聚簇** |

手动模式与自动模式的三个不同：顺序照帧组表（不按帧数降序）、只剩 1 组也照样出（不退整目录）、
note 不写不存在的 RA/DEC。护栏在 `_selftest_3058_groupedit.py` D 段（造数据刻意让两组坐标贴
在一起、第 2 组帧数更多 → 误走自动分支时组数与顺序双双对不上）。

---

### 8.10 帧组备注编号 = 帧组表里的位置（v3.1.64）

**唯一出口 `pm.renumber_sessions(sess)`**（`project_model/grouping.py`）：按**当前行序**把每组备注
重写成「第N片 / 共M片，K 帧（画幅 / 滤镜；RA…；来历）」。为什么必须有一个出口：备注以前是
「分组那一刻」写死的一句话（自动写「第7片 / 共11片」、手动合并写「手动合并 2 组，共 709 帧」），
而漂移图的组号是**按行序现算**的 —— 合并 / 拆分之后两边必然对不上（用户 2026-10-18 实测：
备注「共 11 片」，图上「组4」）。

| 规则 | 说明 |
|---|---|
| 编号序 | 与漂移图**同一个序**（`sessions` 下标 + 1），图上的标签也叫「第N片」 |
| 只剩一组 | 仍写「单天区，K 帧（…）」，不硬凑「第1片 / 共1片」（v3.1.14 口径） |
| 杂项行 | note 以「无坐标」开头或含「未参与分组」或带 `stray` → **不参与编号**，保留原说明 |
| 来历 | 合并 / 拆分写进 `s["edit"]`（「手动合并 2 组」/「手动拆分（拆成 3 组）」），附在括号末；老项目用 `_EDIT_RE` 从旧备注里捞回来，升级不丢 |
| 触发点 | `merge_sessions()` / `split_session_into()` 出口；`tree._fill_sessions()`（打开项目即纠正旧编号，幂等、不落盘）；`tree._delete_selected()` |

⚠️ **别再在别处手拼 note**：新增「第几片」文案一律走这个出口，否则必然再出现两套编号。

---

### 8.11 全面体检定下的几条硬规矩（v3.1.65）

用户 2026-10-18：「全部检查一遍所有代码，仔细找找有没有 bug，或者布局上不符合设计的、
人性化设计的、使用习惯的，列出任务清单逐一修复」。这一轮确认的**新不变量**，以后照着办：

| 位置 | 规矩 |
|---|---|
| `MainWindow.closeEvent` | **关窗必须先问后台**：`_busy_tasks()` 列出「一键执行 / 批量识别 / 叠加 / 还有哪个 QThread 在跑」，确认后 `_stop_busy_tasks()` 请各任务收尾再 `wait()`（**4 秒是总数**，不是每个线程 4 秒）。QThread 在父对象析构时还在跑会 qFatal 崩进程，别删这段 |
| `ProjectPipelineQueue.cancel_all()` | 关窗用的「全部停」出口（`cancel(pid)` 认项目 id，这里不认）；清 `_pending` / `_t_enqueue` / `_t_start` 是安全的——消费方全用 `pop(k, None)` |
| `MainWindow._switch_page` | 点 ①②③ 之前**只要在详情页就问保存**（原先 `key != "library"` 把点 ① 漏掉了，等于「点 ① 丢改动」）；`_just_left` 为真时跳过随后那次 `library.refresh()`（连刷两遍会卡） |
| `GlobalSettingsPage.is_dirty()` | 设置卡片的「未保存」标记**只挂用户操作才发的信号**（`textEdited` / `activated` / `toggled`），程序回填不置脏；点过「保存」转干净；`showEvent` 里 reload 之后强制清一次。关卡片（× / 遮罩 / Esc / 点 ①②③）都走 `_close_settings_card()`，问句在那里 |
| `_SettingsOverlay.MIN_W` | **950**。设置页右侧三档参数表最小要 742px（标签列 + 3×`VALUE_COL_MIN_W`），对应卡片 ≥950；窗口最小宽 1143 × 76% ≈ 868 不够，所以兜底值必须按**内容下限**给，不能按「别太小」给 |
| `filterpage/build.py` 参数行 | 左边距 4 + 预留 40（开关 / 等效空格）+ 标签 + 4 + 输入框 96 + 4 ≈ **148 + 标签**，左侧栏目测净可用 **268** → 标签下限取 **116**。带输入框的标签宽度上限就是 116，再长要收短、解释挂 `spec["tip"]` |
| `_row_by_key` | 一个判据占多行时**只让开关行占键**（否则「已微调」的 • 永远落在最后一行） |
| `PreviewWorker` | 被顶掉的线程要 `cancel()` + 断信号 + 挂 `_pv_dead` 等 `finished` 再摘；回调里再校一次 `_pv_expect` 路径。**运行中的 QThread 不能回收** |
| `detail/preview._raw_load` | 原始帧读盘**一次只跑一个**：在跑时只记 `_raw_want`（最新优先），读完在 `_raw_on_read` 里补读；`_raw_reset()` 要连 `_raw_inflight` / `_raw_want` 一起清，否则换项目后第一行永远不读 |
| `library._build_tiles` | 平铺视图**只查缓存**（`cover_pixmap_cached`），未命中先占位 + `cover_request()`，`_tiles_poll()` 每 280ms 补图标。绝不在这里调 `cover_pixmap()`（同步读盘 + 解码，几十个项目一起切会冻界面） |
| `detail/tree._delete_selected` | 移除分组**必须先确认**（不可撤销：手动合并 / 拆分的组重扫也回不来） |
| `detail/tree._sync_tree_height` | 有横向滚动条时把它的高度补进框高，否则最后一行被压掉半行 |

---

### 8.12 数据目录可搬家：指针、复制规则与「素材路径变了」（v3.1.66）

用户 2026-10-19：「把拍摄项目保存信息的位置留下入口……重装电脑也不会丢失项目信息，
换一台电脑，项目信息保存的文件夹直接拷贝出去能直接读取」。

**为什么需要**：项目库固定写 `%APPDATA%\AstroImageFilter`（在 C 盘），重装系统就被
格式化；换电脑后 `projects.json` 里全是绝对路径，盘符一变帧全找不到。

**唯一出口与不变量**：

| 位置 | 规矩 |
|---|---|
| `paths.config_dir()` | 顺序**固定**：`ASTRO_FILTER_CONFIG_DIR` → 指针里的自定义目录（**目录还在**才用）→ 平台默认。指针指向的目录不在时**退回默认**，不让软件因为少一块盘打不开 |
| `paths.datadir_pointer_path()` | 指针 `datadir.json` 必须留在**默认位置**，永远不跟着数据搬——跟着搬就再没人知道新位置 |
| `paths.set_data_dir()` | 只写/删指针，**不搬文件**（搬家在 `datadir.migrate_data_dir()`）。存在 `ASTRO_FILTER_CONFIG_DIR` 时**直接拒绝**，否则自检会写坏真实环境的指针 |
| `datadir.migrate_data_dir()` | 目标不能是源本身 / 互不包含；**项目库走「读→改→原子写」**（拷文件可能拷到半截 JSON）；目录与设置文件逐项复制；**旧位置不删**；成功后才写指针 |
| `datadir.restore_from()` | 覆盖前先把现有数据另存 `<当前>/backup_<时间>/`；恢复完把库里以备份目录开头的路径改到当前目录（换电脑场景） |
| `datadir._rewrite_str()` | 前缀比较**先归一分隔符与大小写**（库里 `K:/x` 与 `K:\x` 混写）；`K:/seestar2` 不能被当成 `K:/seestar`；替换后统一成 `os.sep` |
| `astro_gui.config.config_dir()` / `applog._fallback_config_dir()` | 一律**跟随** `pm.config_dir()`，别再自己算一遍平台路径——否则搬完家 `config.json` / 日志还写 C 盘 |
| `settings_page_qt.DataDirCard` | 卡里的按钮与路径框必须打 `no_dirty` 属性：它们不是「设置项」，点了不该触发关卡片的保存提示 |

**换电脑的正确步骤**（也是界面上三张卡的顺序）：旧电脑「备份到 U 盘」→ 新电脑装好
程序 →「从备份恢复」（或把整个数据目录拷过来后「更改位置…」指过去）→
素材盘符变了就填「旧位置 / 新位置」一次改完。

---

### 8.13 星点发胖的两处根因：去马赛克与对齐重采样（v3.1.67 / 引擎 v1.31.5）

用户 2026-10-19：「为什么 AIF 的星点会胖，堆栈引擎如何优化？」→ 逐层排查后，
要求「去马赛克和重采样两个都做」，并点明「siril 是开源项目……你不能先查一下它的代码吗」。

**结论（已闭合，别再重推）**：输出星点比实际宽，**几乎全部来自两处连续的线性插值**——
①拆拜耳、②对齐时重采样本帧。叠加、kappa、分带合成本身干净（16 帧纯整像素平移只 +0.02px）。

**Siril 1.4.4 的真实做法**（读源码 + 本机配置确认，用于对标）：

| 环节 | Siril | 依据 |
|---|---|---|
| 去马赛克 | **RCD**（`rcd_demosaic()`），走 `librtprocess` | `demosaicing_rtp.cpp` 的 `default` 分支；本机 `config.1.4.ini` `[debayer] interpolation=8` |
| 重采样 | **Lanczos4** | `siril.h` 枚举 `OPENCV_LANCZOS4=4`；本机 `[gui_registration] interpolation=0` |

**本引擎的两个开关**（唯一读取口仍是 `pm.align_settings()`，落在 `settings.json` 的 `stack` 段）：

| 键 | 默认 | 取值 | 引擎内位置 |
|---|---|---|---|
| `demosaic_quality` | `True` | `True`=Malvar-He-Cutler 5×5 核；`False`=OpenCV 双线性 | `astro_stack.py::demosaic_mhc()` / `debayer_frame()` |
| `warp_interp` | `"lanczos4"` | `"lanczos4"` / `"linear"` | `astro_stack.py::warp_band()`，`remap` 与 `warpAffine` 两条分支共用 |

**不变量 / 判据**：

- 常量为 `paths.SETTINGS_DEMOSAIC_QUALITY` / `SETTINGS_WARP_INTERP`；校验集合 `screen.ALIGN_WARP_INTERP`，
  非 `settings_page_qt.AlignCard` 那一处 UI 之外，**别再开第二个入口**。
- 两处喂引擎的地方必须同时给这两个键：`pipeline_runner.py`（一键执行）与
  `stack_page_qt/build.py`（堆栈页）。**只改一处等于只改一半**。
- 去马赛克**不用 cv2 的 `cvtColor` 做高质量**：OpenCV 只有双线性，高质量必须自己上核；
  已排除自写 Hamilton-Adams（弱通道过冲、B 通道虚高 70%），别回头再试。
- MHC 核是**常量**、无参数、无过冲；`_MHC_G/_MHC_H/_MHC_D` 三个 5×5 核已除 8，
  按「绿位 / 红蓝位的水平·垂直·对角」掩码选核，四种拜耳都覆盖（`_MHC_CFA_INDEX`）。
- 成品 FITS 头新增 `DEBAYALG`（MHC/BILINEAR/NONE）、`WARPINT`（LANCZOS4/LINEAR），
  出问题先看这两个头，比翻日志快。
- 代价：去马赛克 13ms → **313ms/帧**（8.3Mpix），重采样 +12ms/帧。10618 帧 8 进程约多 **8~10 分钟**。
  嫌慢可在设置页只关「高质量去马赛克」，留 Lanczos4（几乎不花钱）。

**实测账**（端到端：16 帧解析生成的拜耳帧，真值 FWHM 2.750px，生成过程零插值损失）：

| 配置 | 输出 | 相对真值 |
|---|---|---|
| 双线性 ＋ 双线性（旧默认） | 3.428 | +0.678 |
| 双线性 ＋ Lanczos4 | 3.270 | +0.520 |
| Malvar ＋ 双线性 | 3.047 | +0.297 |
| **Malvar ＋ Lanczos4（新默认）** | **2.892** | **+0.142** |
| Siril 1.4.4（基准） | 2.760 | +0.010 |

⇒ 总改善 −0.536px（−15.6%）；拆开看 **去马赛克 −0.381**、**重采样 −0.158**。
离 Siril 只剩 0.132px（差在 RCD 更高阶，RCD 要多轮迭代、一帧数秒，全量不划算，**暂不做**）。

**已排除**（别重复排查）：降采样找星、`local_warp`、kappa 剔除、帧数、场旋、SIP 畸变
（全幅 <1px）、画幅裁剪、按噪声加权（账已闭合，不需要）。镜头畸变模型（桶形/枕形、TPS）
**仍是待定项，未做**。

---

### 8.14 内存预算只有一个比例，三处都读它（v3.1.69 / 引擎 v1.31.7）

用户 2026-10-19：「物理内存够用的话 那就劲量用起来啊， 全局设置里 不是有限高了嘛」。
查下来的病根是**同一个设置被三处各算各的**：

| 位置 | 改前 | 改后 |
|---|---|---|
| `auto_mem_budget_mb(frac=)` → `_band_height()` | （可用 − 2GB）× 用户比例 | 不变（本来就对） |
| `_shrink_band_h()` 带高保险丝 | 写死 `BAND_SAFE_FRAC=0.40` × **可用内存** | （可用 − 2GB）× 用户比例 − 去马赛克峰值 |
| `compute_bands_in_flight()` 并发带数 | 写死 `usable * 0.5` | `usable × 用户比例` |

**不变量**（改内存账之前先读）：

- 用户比例**唯一出口 `astro_stack.py::_mem_frac(p)`**（读 `mem_auto_frac`，`None`→0.90，
  夹 0.10~0.95）。**别在引擎里再写死 0.4 / 0.5 这类系数**。
- 设置侧唯一出口仍是 `pm.perf_settings()` → `pm.mem_frac_of(pct)`；两个喂参点是
  `pipeline_runner.py`（一键执行）与 `stack_page_qt/build.py`（堆栈页）。
- 进程数 `resolve_parallel_workers()` **故意不看内存**：内存容量不是这条链路的约束。
  ⚠️ **2026-10-20 更正**：早先写的「12 进程比 6 慢 8%（内存带宽饱和）」**不成立**
  （原测含 8 秒启动、只 24 帧、素材冷读）。重测 60 帧稳态：1→12 进程 0.98→5.30 帧/秒，
  **12 仍最快**，但单帧墙钟 1.02→2.26s。真正的两条上限：
  - **冷盘读速**：J: 盘冷读 135 MB/s ÷ 16.6MB/帧 ≈ **8 帧/秒**；进程越多并发读请求越多，
    机械/移动盘掉速 → 冷盘上「多开反而慢」。素材拷到本地 SSD 后这条消失。
  - **算力**：12 个逻辑核装满约 9.8 核（后台还占 1.6）→ 5.3 帧/秒，再开只能让每帧变慢。
  ⇒ **「内存够就多开进程」错，「进程越多越好」也错**；瓶颈随「素材在哪块盘」切换。
- 预算口径：`(可用 − 2GB) × 比例`，这是**天花板**不是目标值；实际占用由带高 × 并发带数
  自然停在下面（小项目被总带数封顶，行为与改前完全一致）。
- 改这层**只影响「带怎么切、并发几份」**，输出像素逐位不变（8 帧实测 40% vs 90% 的
  FITS SHA-1 完全相同）。改完必须这样验一次。

---

### 8.9 「重新分组」为什么以前会卡死，现在怎么保证不卡（v3.1.61）

用户 2026-10-18：「如果原帧数量很多，按下重新分组按钮之后，程序会卡住」。

**实测账**（NGC 1499 马赛克，7898 帧，J: 盘）：

| 环节 | 耗时 |
|---|---|
| 逐帧重读 FITS 头（冷读，单帧 ~10 ms） | **72.5 s** ← 全部在界面线程上 |
| 坐标已经在手时聚簇 7898 帧 | **0.04 s** |

结论：慢的跟分组算法**毫无关系**，纯粹是「把每一帧的头又读了一遍」。三道闸：

| 闸 | 位置 | 做法 |
|---|---|---|
| ① 扫描存档 | `project_model/frames.py::scan_frames()` | 头本来就已读完 → 顺手把 `ra/dec/fov_x/fov_y` + `naxis1/naxis2` 写进帧记录 |
| ② 进程内记忆 | `grouping.py` `_PT_CACHE` / `frames.py` `_SIZE_CACHE` | `frame_pointing()`、`_size_filter_key()` 命中直接返回；坐标与画幅**共用同一次读盘** |
| ③ 后台线程 | `detail/scan.py::_ResplitWorker(QThread)` | 「重新分组」立刻返回，按钮变「重算中…」+ 进度条「已处理 N 帧」，算完回主线程落表 |

**判据 / 接口**（改这块之前先看这几条）：

- 「按坐标分组」的唯一入口是 `pm.pointing_of_frame(f)` —— **帧 dict 里有 `ra/dec` 就不读盘**，
  缺了才 `frame_pointing()`。`split_sessions_by_pointing` / `detect_pointing_split` /
  `_pointing_buckets` / `split_session_into` / 未分组分支全部走它。
- 分组前两极键统一 `pm.group_key_of_frame(f)`（有 `naxis1/naxis2` 就零 IO），
  **别**在循环里直接调 `_size_filter_key(path)`（那必然开文件）。
- 落表必须在主线程：`_resplit_apply()` 会动 Qt 控件，**不许**挪进 worker。
- 记忆只按路径做键、**不查 mtime**（原始帧只读，内容不会变）。换素材 / 重扫时由
  `_on_scan_done()` 调 `pm.clear_pointing_cache()` + `pm.clear_size_cache()` 一把清掉。
- 老项目（没存过坐标）第一次重算仍要读一遍盘，但那是后台 + 有进度；读完进记忆。
- 护栏：`_selftest_3058_groupedit.py` E 段（零读盘 / 扫描存档 / 记忆命中 / 源码判据）。

---

*（本文件由架构整改引入，随代码同步维护；发现与现状不符请直接改这里。）*
