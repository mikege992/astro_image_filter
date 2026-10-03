# AstroImageFilter 项目长期记忆

## 项目位置（2026-09-30 迁移）

**新根目录：`H:\astro_image_filter`**（由 `C:\Users\Administrator\AppData\Roaming\Tencent\Marvis\User\oAN1i2U7WTRXD4uMPlp0u2MtyFNE\workspace\conv_1a004bfb991_4fa5c71a49ea\output\astro_image_filter` 整体迁来，旧位置内容已清空）。
最长路径由 305 降到 169 字符，不再受 MAX_PATH 260 限制，打包/解压不会再静默丢文件。
五份文档的路径与版本口径已于 2026-09-30 上午对齐（见下）。

## 所有权

用户于 2026-09-29 20:21 明确：**已抛弃另一条 Agent 线（marvis）**，本项目此后由本会话独占开发。所有历史改动（含 marvis 线的 v1.18.0 / v1.19.0）一律继承并负责，不再有并行 Agent。

## 版本基线（以源码 `__version__` 为准）

截至 2026-09-30 11:30 实测：

- GUI：**v3.0.13**（`astro_filter_gui_qt.py`、`stack_page_qt.py`、`project_lib_qt.py`、`启动_GUI.bat`）
- 识别引擎 `astro_image_filter.py`：**v2.10.2**（1157 行，冻结，至今未动）
- 堆栈引擎 `astro_stack.py`：**v1.19.1**（3646 行；v1.18.0/v1.19.0 由已被抛弃的 marvis 线改，v1.19.1 由本线在用户授权下改）

## 三页结构（v3.0.11 起）

- **① 项目库**（`project_lib_qt.py` + `project_model.py` + `gear_presets.py`）：Cover Flow 浏览 + 项目详情配置；数据存 `config_dir()/projects.json`。项目 `process` 分组键名与堆栈页 `collect_config()` 一致，**seg / src_mode / canvas 按完整中文文本存取，其余按英文键**——写联动代码时必须逐字核对 `stack_page_qt` 的取值表。
- **器材预设**（v3.0.13）：`gear_presets.py` 存 20 款智能望远镜 / 天文相机规格，默认 **ZWO Seestar S30 Pro**；详情页「相机型号」是可编辑下拉，选中即自动填光学参数。
- **封面优先级**（v3.0.13）：成片导出图 > 堆栈成品 FITS > 手动指定 > 程序化占位；单帧 FITS 走 `astro_stack.read_frame_hwc()` + `stretch_to_8bit()` 渲染（含 Bayer 去马赛克）。
- ② 筛选识别 ③ 对齐堆栈：原有功能不变。
- config.json 新增 `last_page`（只增键）：启动回到上次停留页。

## 产品口径变化（v3.0.8 起）

- **只保留深色配色**：浅色模式与明暗切换入口已移除。`apply_theme()` 忽略入参恒为深色；`config.json` 的 `theme` 键仍写 "dark" 以兼容旧配置，但读取时不再生效。
- ①页单帧预览有「色彩：彩色 / 黑白」按钮；无彩色信息的文件自动置灰。
- **结果表格配色（v3.0.9，用户拍板选的方案 B）**：行底一律中性深灰 `#2b2b2b`/`#2f2f2f`；判定列用 `VerdictDelegate` 画圆角徽章——BAD 实心 `#c42b1c` + 白字加粗，OK 描边 `#6ccb5f`、ERROR 描边 `#8a8a8a`，都不铺底；BAD 行文件名转 `#ff99a4`。
  教训：**不要照抄 Fluent 官方 `CRITICAL_BACKGROUND`（`#442726`），它与中性灰行底对比度仅 1.00**，深色模式下要让 BAD 突出只能靠高饱和实心块。旧色值是照搬 Tk 老版深蓝 `#13233c`，与 Fluent 深灰不同系，别再用。
- **切页无动画（v3.0.10）**：`FluentWindow.stackedWidget` 内部是 `PopUpAniStackedWidget`，默认 `deltaY=76` + 300ms 弹入，切页会「整页下拉一下」。已在 `_setup_top_navigation()` 调 `setAnimationEnabled(False)`，并在 `_switch_page()` 传 `popOut=False` + `page.move(0,0)` 兜底。**今后新增任何切页入口都要保证不重新打开该动画。**
- **🚫 禁止对 qfluentwidgets 控件调 `setStyleSheet`**（v3.0.12 事故）：库把整套 Fluent QSS 挂在控件自身，再 setStyleSheet 会整个替换掉，控件退化成 Qt 原生样式（深色下突兀的灰白块），且恢复时机不可预测。改外观只用几何属性（`setFixedWidth/Height`、`setMinimumWidth`）或自绘 `paintEvent`。左栏导航 `GroupNavWidget` 就是因此自绘的。

## 项目硬约束（来自接手文档，仍然有效）

- R1 版本号必递增并同步：文件头修订记录 / GUI 版本常量 / `启动_GUI.bat` title / 窗口标题 / `CHANGELOG.md` / `README.md`。
- R2 引擎不动（识别引擎严格冻结；堆栈引擎已被授权破例一次，再动需用户明确许可）。
- R3 面向用户的日志、提示、错误原因一律中文。
- R4 `config.json` 键名与取值口径只增不改，缺失/非法项逐项回退默认值，非法值不写盘（`projects.json` 同此规则）。
- R5 耗时工作放 `QThread`，控件只在主线程改。
- R6 只做最小验证（编译 + 离屏构造 + 断言），不做截图与端到端实拍。
- 自检必须用 `ASTRO_FILTER_CONFIG_DIR` 隔离配置，禁止污染 `%APPDATA%\AstroImageFilter\config.json`。
- 删除用户文件一律走回收站，禁止 `os.remove` / `rm`。

## 环境红线

- 项目真实解释器：`C:\Users\Administrator\AppData\Local\Python\bin\python.exe`（Python 3.14.6）。**系统默认 `python` 没有 PySide6**，凡 Qt 相关命令必须显式用该路径。
- 离屏验证固定写法：
  `QT_QPA_PLATFORM=offscreen` + `ASTRO_FILTER_CONFIG_DIR=<temp>` + 构造 `MainWindow()`，期望输出 `selftest ok <版本>`。

## 文档状态（2026-09-30 上午已对齐）

五份文档（`AGENTS.md` / `ARCHITECTURE.md` / `PRD.md` / `DEV_GUIDE.md` / `GOTCHAS.md`）的路径已全部改为 `H:\astro_image_filter`，"当前版本"口径对齐到 v3.0.10（当天下午又升到 v3.0.11，AGENTS.md 的目录速查已含项目库两文件并标到 v3.0.11）。历史条目按原样保留。

## 分发包（2026-09-29 重打）

- 当前交付物：`AstroImageFilter_v3.0.8_win64_exe.zip`（104.9 MB）。旧包 `AstroImageFilter_v3.0.4_win64_exe.zip`（v3.0.4 + 引擎 v1.17.0）作为历史留档保留，**勿删**。
- **落后源码三个版本（v3.0.9 表格配色 / v3.0.10 去动画 / v3.0.11 项目库），下次交付前需重打。**
- PyInstaller 的 `--exclude-module PySide6.QtQml/QtQuick/...` 对体积**无效**（Qt hook 按 Qt6Core 全量收 dll），瘦身只能打包后手动删文件（DEV_GUIDE §5.2 ④ 有实测清单）。

## 已知技术债

1. 引擎 v1.17.0 / v1.18.0 源码在 ROOT 下无备份副本；可回溯的只有 `AstroImageFilter_v3.0.4_win64_exe.zip`（内含 v1.17.0 编译产物）。
2. `astro_stack.py:1946` 存在 `SyntaxWarning: "\p" is an invalid escape sequence`（v1.13 文档串内的 `源帧文件夹\process_files`），未来 Python 版本会报错；修它必须动引擎文件。
3. 分发包落后源码三个版本，交付前需重打（见上节）。

## 深色主题下原生控件的配色约定（v3.0.21 血泪教训）

**本应用自 v3.0.8 起只保留深色，不再提供浅色切换。** 因此给原生控件
（`QTreeWidget` / `QListWidget` / viewport / `QHeaderView::section`）配色时：

- **不要**用 `isDarkTheme()` 取深/浅两套色再分支。控件若构造早于主题生效、
  或换个 Qt 样式组合导致 QSS 被重涂，就会走到浅色分支露出「白底黑字」。
  v3.0.15 写入配色、v3.0.18 换 `#id` 选择器加固都仍依赖该分支 → 反复复现。
- **直接写死深色值**（底 `#2b2b2b`、表头 `#343434`、字 `#e6e6e6`，
  hover `rgba(255,255,255,0.07)`、选中 `rgba(96,205,255,0.22)`）。
- 选择器用 `#objectName`（如 `#frameTree` / `#tileList`），优先级高于
  qfluentwidgets 的类型选择器；再给 `viewport()` 兜底底色。
- 兜底重涂：接 `qconfig.themeChanged` 回调，防换主题时自定义 QSS 被清掉。
- **别用 `setStyleSheet` 标记选中/加粗** —— qfluentwidgets 把整套 Fluent QSS
  挂在自己身上，再 `setStyleSheet` 会整个替换掉、退化成 Qt 原生样式。

## Git 协作约定（2026-10-02 起，用户对所有对话统一要求）

> 上面「所有权」一节写的是「独占开发、不再有并行 Agent」，那是 2026-09-29 的
> 状态；2026-10-02 起用户重新开了并行对话，故本节取代之。细则见 `AGENTS.md` §9。

- **仓库**：项目根 `H:\astro_image_filter` 已 `git init`，首 commit `3f714c2`
  （初始快照 v3.0.37）。`core.autocrlf=false`。
- **改前三件事**：`git status` → `git diff`（看另一对话刚改了什么）→ **先 Read
  出精确片段再局部 Edit**。
- **禁止整篇重写文件**：整篇 Write 会把对方在你读取之后的改动直接抹掉
  （2026-10-02 真实发生过，靠双方都是局部 Edit 才没丢东西）。
- **commit 消息加前缀**：`[UI]` / `[逻辑]` / `[协作]`，正文写影响文件 + 要点；
  一次一主题、**改完即 commit**（C2）。
- **版本同步单方执行**（C3）：`astro_filter_gui_qt.py` / `stack_page_qt.py` /
  `启动_GUI.bat` 7 处 / `CHANGELOG.md` / `README.md` / `AGENTS.md` 同一时刻只由
  一方做；只 bump 自己改的文件的 `__version__` 不算发布，要写明「待同步」。
- **引擎冻结**（C4）对所有对话有效：`astro_image_filter.py` / `astro_stack.py`
  不得改。
- **新文件命名分区**（C6）：`_selftest_<版本>_<主题>.py`、`_shot_<主题>.py`；
  只增不改别人写的自检。
- **改共享模块的公共签名 / 数据结构先报备**（C7）：`project_lib_qt.py` /
  `project_model.py` / `ui_metrics.py` 由用户转述给另一对话。
- **bat 指纹**：`启动_GUI.bat` 仍是 **GBK + 纯 CRLF、0 孤立 LF**，改版本号用
  字节级替换（`open(p,'rb')` / `'wb'`），勿用 `sed -i` 与文本模式读写。
  **字节数已不再是 3996**：v3.0.42 把第 4 段的 `ping -n 11`（干等 10 秒）改成
  短轮询后增至 **4585 B / 135 CRLF**。**3996 B / 124 CRLF 是 v3.0.42 之前的旧指纹**，
  见到旧记录不要当成错误、也不要去「修」回去。

## v3.0.39 工作备忘（2026-10-02）

用户指令：「1、文件夹名称后面跟的后缀比如 _sub 就不要填入项目名称里去了；
2、设备名读取到之后可能有下划线_的后缀，也舍弃掉，只要保留设备名称就行，
后缀信息不要填进去。」

- `project_model.py` 新增 `NAME_SUFFIXES` + `strip_name_suffix(name, strip_short=False)`。
  - 项目名（默认）：只剥已知帧类型 / 处理状态后缀，只剥最后一段，大小写不敏感；
    `M42_sub` → `M42`，`M42_窄带_SHO` / `M42_Ha` 不受影响。
  - 设备名（`strip_short=True`）：额外剥纯数字 / ≤3 个 ASCII 字母短段，但**排除
    Title case**（`Pro`/`Max`/`Mini` 保留），避免 `ASI2600MM_Pro` 被误砍。
- `probe_device_name()` 内部清洗返回值（`strip_short=True`）。
- `project_lib_qt.py` `_apply_dir()` 项目名走 `pm.strip_name_suffix(文件夹名)`。
- 版本 → **v3.0.39**，护栏 `_selftest_3038_newproj.py` 35 → **52/52**。
- 真机截图 `_shot_3039.py` 验证：`M42_sub` → 项目名 `M42`；头里
  `INSTRUME='ZWO Seestar S50_sub'` → 设备名 `ZWO Seestar S50`。


## v3.0.42 工作备忘（2026-10-02）· 启动体验

用户反馈：「双击 启动_GUI.bat 后，程序主界面出来为什么要等 10 秒？且 GUI 主界面
出现的时候一开始是一个全白的」。

### 结论：两个 10 秒撞在一起，且第二个还附带白屏

1. **假 10 秒（bat）**：`start` 是异步起界面的，后面的 `ping -n 11` 只是为了等
   进程注册进 `tasklist` 以判断成败，**根本不是在等界面**。但控制台那句「已启动」
   必然 10 秒后才出现。→ 改短轮询（2 秒先看，查不到再续等两次 5 秒）。
2. **真 9 秒 + 全白（封面同步解码）**：分阶段探针实测
   import 0.7s + `MainWindow()` 2.2s + show→首帧 0.24s + **首帧后 5.9s**。
   逐页面归因：`ProjectLibraryPage` show **5704ms**，另两页各 36ms。
   再拆：25 张封面冷生成 **7842ms**，99.8% 是解码 15~45MB 成片；
   `pm.auto_cover()` 找路径只占 **12ms**——**不是扫描慢，是解码慢**。
   这段全在 `paintEvent` 里同步做，于是窗口框架先出来（Qt 顶层窗口默认系统白底），
   干等 6 秒才有内容。

### 三条修复

- 绘制路径不再触发解码：`paintEvent` 改走 `cover_pixmap_cached()`（只查缓存），
  未命中画 `cover_placeholder()` 占位块 + `cover_request()` 入队，`_CoverWorker`
  **单线程**顺序生成，好了 `update()` 补画。占位块是真实 QPixmap，
  于是 `pix.rect()`/`width()`/`drawPixmap` 下游一行未改。
- **QPixmap 只能在 GUI 线程创建** → 线程内产出 QImage（新增 `_cover_image_uncached`
  / `_fits_image`），回主线程 `QPixmap.fromImage` 落 `_COVER_CACHE`。
  `_fill_crop` 只用到 isNull/scaled/width/height/copy，QImage 与 QPixmap 同名同义，
  可直接喂 QImage，不必另写一份。
- 顶层窗口 `setAutoFillBackground(True)`：Qt 顶层窗口默认**不**按 `QPalette.Window`
  绘制自身，show 后到子控件 polish 完之前露系统白底。走调色板而非 `setStyleSheet`
  ——后者会整个替换 FluentWindow 自身样式表，把 Fluent 控件打回 Qt 原生外观。

### 效果

`showMaximized()` 阻塞 **6138ms → 135ms**；进程→首帧 **9.0s → 4.2s**
（剩余 4.2s 里约 3.9s 是 Python 冷启动 + 页面构造，此阶段还没有窗口）。

### 复用经验

- 定位「启动慢 / 白屏」这类问题，**先写分阶段计时探针再动手改**，别猜。
  三层就够：① 分段计时 ② 给窗口挂 eventFilter 打 Show/Resize/Paint/ShowToParent
  时间戳 ③ 逐页面单独 show 归因。探针留在仓库：`_probe_boot*.py`。
- `_selftest_3035_coverfit.py` 第 3 节依赖「截屏能截到真封面」，异步化后必须
  先 `pl.cover_pixmap(proj)` 预热，否则截到占位块报「整屏都没扫到红圆」。

## v3.0.47（2026-10-02）输出 / 过程目录 = 原始素材目录（用户拍板口径）

- **口径（用户三问定案，别再改）**：新建项目时 `output.dir` 与
  `output.process_dir` 都写成**素材目录本身**（不是它下面的子目录，也不是
  `process_files`），两个是同一个位置。
- **只在新建时写一次**（`new_project()`）：旧项目不动、打开详情页**不回填**、
  用户在界面上清空后保存就是空——「留空＝引擎按帧组首个亮帧目录兜底」的旧
  语义完整保留。护栏见 `_selftest_3047_outdir.py`（18/18，含两条反向断言）。
- 由来：此前两项留空，兜底目录常是素材目录下的 `light` 子目录，跟用户以为的
  「素材目录」不是同一个。
- `out_dir` 一旦非空，详情页跳堆栈页会带成 `out_custom=True + out_dir`（见
  `open_in_stack_page`），成品就真写在这里——改这里等于改实际落盘位置。

## 并行会话同目录协作（2026-10-02 实战）

- 同一时间可能有**另一个对话也在 `H:\astro_image_filter` 改代码**，并按
  AGENTS.md §9-C2「代为落 commit」——你没提交的改动可能突然出现在 `git log`
  里，工作区也可能冒出别人改到一半的内容（如 3.0.47 做到一半时那边已到 3.0.48）。
- 处置顺序：① `git log -3` + `git show --stat` 确认是谁的、收编了什么；
  ② **只用 `git commit -- <指定文件>` 提交属于自己的文件**，绝不用 `git add -A`
  （会把别人半成品一起卷进去）；③ 共用行（AGENTS.md 的「当前版本」、
  模块行数表）让给正在改的那个会话，最后再补纯同步 commit；④ 文档与代码
  版本号以 `project_lib_qt.__version__` 实际值为准（gui/stack 只要求彼此相等）。

## v3.0.49（2026-10-02）封面缩略图落盘（用户六条需求，口径已定）

- **封面不再是纯内存**：`build_cover_file()` 是唯一出口，产出 240×320 JPG（q85）
  写进 `pm.cover_dir()`（`<配置目录>/project_covers`），路径回写项目记录
  `cover_file`，来源写 `cover_origin`，失败原因写 `cover_error`。
- 优先级（**已改，别回退**）：**自定义 > 成片导出 > 堆栈成品 > 默认封面**。
  `pm.auto_cover` 的「手动指定」由末位提到首位（原实现里用户自选封面会被输出
  目录的成片盖住）。成片 vs 堆栈仍按 mtime 判（位图更旧 → 降级为堆栈成品）。
- 性能铁律：**位图一律走 `_read_image_scaled`（`QImageReader.setScaledSize` 边解
  边缩），FITS 只取一张 `_fits_image`，绝不遍历/合成全部帧**。封面只在后台
  `_CoverFileWorker` 生成一次，之后显示直接读十几 KB 缩略图。
- 触发点三处：新建项目 / 详情页保存（`_maybe_rebuild_cover`，有自定义就每次重建）
  / 打开详情页时旧项目补齐。缓存键含 `cover_file`，换封面自然失效。
- 护栏 `_selftest_3049_coverfile.py`（44/44）。
- **坑（联动）**：后台补封面写回 `cover_file` 会把详情页判成「有未保存修改」
  → 返回时弹询问框（`_selftest_3026` 直接卡死在模态框上）。修法：写字段**前**
  先记 `was_dirty`，写完若本来干净就重设 `detail._baseline = _snapshot()`。
  **凡是后台回写项目字段的功能，都必须考虑它对 `is_dirty()` 的影响**。

### CRLF 字节编辑脚本的坑（v3.0.49 踩到）

- 多行替换时 **old 与 new 都要 `replace("\n", "\r\n")`**——只转 new 会让多行锚点
  在纯 CRLF 文件里 count=0（第一批脚本就是这么失败的）。
- 替换失败要 `sys.exit(1)` 且**把 `open(...,"wb")` 放在最后**，否则会写出改了一半
  的文件（脚本中途失败时文件保持原样，可安全重跑）。

### C8（用户 2026-10-02 定）：取版本号前必须双查

- **对方未提交的改动也占号**——v3.0.47 就是两个对话同时取号撞车的。取号前：
  `git log --oneline -5` **和** `git status` 各看一次，取「最近 5 条 commit 最大号」
  与「工作区已出现但未提交的版本号」的较大者再 +1。
- 定完立刻写 `__version__` + 源文件头修订记录并 commit **把号占住**；号定了还没
  提交的那段窗口期就是撞车高发期。
- 其余沿用：改前 `git status` + `git diff`、只做局部 Edit（禁整篇重写）、
  commit 带 `[UI]` / `[逻辑]` / `[协作]` 前缀。完整约定见 AGENTS.md §9。

### 跨对话共享交接板 HANDOFF_LIVE.md（2026-10-02 建立）
- 用途：替代人工转述。开工第一份读，收尾必写（AGENTS.md §9-C9；HANDOFF_PROMPT.md §4 列为第 0 项）。
- 四块：§1 版本号占用 / §2 最近改动 / §3 共享模块报备（C7 的落地处）/ §4 待同步·待办。只追加、不删他人条目。
- **行尾事实（混用）**：`AGENTS.md` 是 **LF**；`HANDOFF_PROMPT.md` / `CHANGELOG.md` 是 **CRLF**；改前先探测。
- **坑**：判行尾必须用 python 计数（`b.count(b'\r\n')`）——Git Bash 下 `grep -c $'\r$'`
  会退化成只匹配行尾锚，**每行都命中、恒为真**（实测把纯 LF 的 AGENTS.md 报成 262/262 CRLF，
  按它写的 CRLF 替换脚本因此 6 条里 FAIL 5 条）。

### v3.0.51 移除「指定段号」策略 + 段号参数（2026-10-02）
- 数据层 `SEG_TEXTS` 由 4 项减为 3 项（删「指定段号」）——**索引含义全变**：
  判定「不分段」一律用 `SEG_TEXTS[-1]`，不要再写死 3；写死 `[2]` 的（原指定段号）整段删除。
- 旧项目选过「指定段号」的，由 `normalize_project()` 里 `seg not in SEG_TEXTS` 自动回退
  为「只堆最大段（推荐）」；已存 `seg_no` 字段**不清理也不再读取**（用户拍板：不动旧数据）。
- 界面两处：堆栈页删 `SEG_ONE` 常量与 `segno_edit` 控件（`SEG_VALUES` 剩三项）；
  详情页处理卡删段号 SpinBox——**FormGrid 单字段行会自动横跨整卡宽度，不用补位**。
- `astro_stack.py` 引擎未动（仍支持段号），只是 GUI 不再让用户指定。
- 护栏 `_selftest_3051_segone.py`（30/30）；回归 3022 44/44、3047 18/18、3049 44/44、3026 30/30。

### 行尾实测清单（订正 v3.0.51）
- **LF**：AGENTS.md / CHANGELOG.md / README.md / project_model.py / pipeline_runner.py
- **CRLF**：HANDOFF_PROMPT.md / PRD.md / project_lib_qt.py / stack_page_qt.py
- 字节级替换脚本：**raw 与 old/new 都归一成 LF 再匹配，输出时按探测到的原行尾还原**——
  否则 CRLF 文件整批 count=0（v3.0.51 第一次跑 9 条 FAIL 7 条）。

### v3.0.52 库页焦点 + 平铺选中（2026-10-03）
- 两条 bug **同根因**：① 平铺选中（QListWidget IconMode）**从不**同步给封面流；
  ② 返回库页按**索引**恢复焦点，而默认排序 `_sort_key="modified"` 降序，
  详情页里一保存项目就排到列表最前，索引必然错位。
- 修法：新增统一出口 `_selected_index()` / `_selected_project()`（平铺取 tiles 当前行、
  封面流取 flow 当前项）；`tiles.currentItemChanged` → `_on_tile_current_changed` 回写 flow，
  `_build_tiles(focus_index)` 重建后 `setCurrentRow` 补回；`_tiles_syncing` 守卫防信号回环；
  `open_detail` 记 `_detail_pid`，`_leave_detail` 调 `refresh(focus_pid=...)` 按 id 定位。
- **新增「对当前项目」的操作时，务必用 `_selected_project()`，别再写 `flow.current_project()`**——
  平铺模式下后者会指向用户没点的项目（删除/复制/打开类 bug 会重现）。
- 护栏 `_selftest_3052_focus.py`（35/35）；回归 3026 30/30、3049 44/44、3047 18/18、3051 30/30、3022 44/44。
- 版本断言教训：写死 `__version__ == "3.0.51"` 的护栏在下一版提交后必红，
  一律改「不低于」式（本次改了 `_selftest_3051_segone.py` 第 29 条）。

### v3.0.53 封面加载顺序（2026-10-03）
- 现象：启动后封面缓慢加载且**从两侧往中间**填，中间焦点项目最后才出。
- 根因：`_COVER_QUEUE` 是 FIFO，而**入队顺序 = 绘制顺序**——`_layout_rects()` 按 |d| 降序
  「远的先画」，两端先入队、先生成。
- 修法：新增 `_cover_pick()` / `_cover_distance()`，worker 每次取任务挑**离当前焦点最近**的；
  距离按**环形**算（封面流循环翻页，`min(d, n-d)`）；**取任务时现算** → 翻页后新焦点自动插队，
  不用重排队列。队列元素 `(key, proj)` → `(seq, key, proj)`，`_COVER_SEQ` 保同距离先到先得。
- **往封面队列塞任务必须走 `cover_request()`；消费必须走 `_cover_pick()`，别再 `pop(0)`。**
- 护栏 `_selftest_3053_coverorder.py`（19/19）。回归 3049 44/44、3052 35/35、3026 30/30、3047 18/18、3051 30/30。
- **已知待办**：平铺视图 `_build_tiles()` 仍是**同步** `cover_pixmap()` 一次性出图（不走队列），
  项目多时切平铺会卡。要改需同时让 `_on_cover_ready` 能刷新平铺项 icon，否则永远停在占位块。

### 记忆写入教训（2026-10-03）
- **绝不能**用 `python -c "...反引号..."` 写含反引号的中文内容：Git Bash 会把反引号当
  命令替换执行，内容被吃掉、只剩一个 `\`。含反引号的写入一律走**脚本文件**（Write 工具
  写 .py 再执行），不要走 shell 内联。

### v3.0.54 封面清晰度（2026-10-03）
- 用户「封面分辨率很低，是不是压缩太多」→ **主因是尺寸不是压缩**。落盘/缓存目标
  一直写死 240×320，而那只是**布局基准**：v3.0.44 起中心卡 `W=COVER_W*sc*k`、
  `k=min(2.0, h/560)`，4K 全屏要 480×640 → 240×320 等于放大 2 倍。
  实测锐度（放大到 480×640 后）：240×320 = 4.6 / 360×480 = 35.6 / **480×640 = 223.3**。
  只提 JPG 质量救不回来（240×320 q95 仍要放大 2 倍）。
- 修法：新增 `COVER_SRC_W/H`(=480×640，**与布局基准 `COVER_W/H`(240×320) 分离**)；
  `pm.COVER_FILE_W/H` 同步提到 480×640；`COVER_FILE_QUALITY` 85→92；
  `_COVER_CACHE_MAX` 64→32（480×640 QPixmap 约 1.2MB/张）。
- **三处必须用同一尺寸**：`cover_pixmap_cached()` 默认参数、`cover_request()` 缓存键、
  worker 的 `_cover_image_uncached()` 调用。不同值 → 缓存永不命中、每帧重复入队。
- **布局基准 `COVER_W/COVER_H` 绝不能跟着改**——卡间距 / 透视焦距 / minHeight 全按它算。
- 旧封面自动重建：新增 `pm.jpeg_size()`（**纯 Python** 读 JPEG SOF 头，数据层不依赖 Qt）；
  `cover_file_valid()` 增加尺寸校验（<480×640 即失效），非 JPEG 解析失败时**保守判有效**
  （避免每进一次详情页都重建）。库页首次 refresh 扫一遍补建。
- 护栏 `_selftest_3054_coverquality.py`（33/33）；回归 3049 44/44、3053 19/19、
  3052 35/35、3026 30/30、3047 18/18、3051 30/30、3022 44/44。

### v3.0.55 淡蓝框只在鼠标悬停时显形（2026-10-03）
- 现象：滚动 / 翻页时中间项目四周冒出淡蓝框；用户的记忆是「鼠标放到中间项目上才出现」。
- 根因就一行（CoverFlowView.paintEvent）：
  `hot = (i == self._hover) or (ad < 0.5 and self._timer.isActive())`
  —— `_timer` 是翻页动画的 16ms 定时器（`_anim_dur=0.34`），滚动期间 `isActive()` 恒真，
  中心卡整段动画无条件画 accent 淡蓝边，与鼠标位置无关。v3.0.46 注释写「悬停**或**
  翻转动画进行中」，后者把前者架空。
- 修法：改为 `hot = (i == self._hover) and not self._timer.isActive()`（动画期一律不画）；
  新增 `_refresh_hover()`（用 `QCursor.pos()` + `mapFromGlobal` 真实坐标 hit_test，
  鼠标出界置 -1），`_tick()` 的 `t>=1.0` 结束分支调一次。
- **为什么必须重算**：`_hover` 存的是**索引不是 id**，鼠标不动只滚滚轮时
  `mouseMoveEvent` 不触发，翻页后老索引会串位到别的卡上（副 bug，一并修掉）。
- 侧卡悬停**保留**显形（「这张可点」的反馈），不限制只中卡——有意为之，别当 bug 改。
- 护栏 `_selftest_3055_hoveredge.py`（22/22）：真值表**直接 eval 源码里的判定式**
  （动画中 + 悬停也必须 False），比抄一份判定式更防漏改；`_refresh_hover` 三分支。
- 回归：3054 33/33、3053 19/19、3052 35/35、3026 30/30、3049 44/44、3047 18/18、
  3051 30/30、3022 44/44。

### v3.0.56 点击侧卡按距离翻到中间 + 单击不再打开详情（2026-10-03）
- 用户口径（AskUserQuestion 两问）：① 动画时长**按距离给**；② 单击只翻页，
  打开详情改为**双击**。
- 「点击侧卡翻到中间」其实**本来就有**（`mousePressEvent` 里命中非中卡即
  `set_current_index(i)`），用户真正不满的是 0.34s 太拖、不跟手。
- 新增常量 `ANIM_DUR_NEAR=0.15` / `ANIM_DUR_FAR=0.34`；`set_current_index()`
  新增 `dur=None`（不传即旧行为，向后兼容，其它 6 处调用点无需改）。
- 距离按**环形**算：`d = min(abs(i-cur), n-abs(i-cur))` —— 封面流循环翻页，
  焦点在 0 时点末项实际距离是 1，应走 NEAR（别用线性 abs）。
- **交互防线**：`mousePressEvent` 命中中卡直接 return（翻页时鼠标常正好落在中卡上，
  单击进详情太容易误触）；打开详情只剩 `mouseDoubleClickEvent` 一条路径，
  它会先 `set_current_index(i, animate=False)` 保证详情页与眼前一致。
  `keyPressEvent` 的 Enter 仍 emit `itemActivated`（键盘打开详情保留）。
- 连带：v3.0.55 的 `_refresh_hover()` 只挂在动画结束分支，本次给 `animate=False`
  分支也补上了（双击瞬时换人，不重算会串位）。
- 护栏 `_selftest_3056_clickfocus.py`（21/21）：环形距离→时长、单击侧卡只翻页、
  单击中卡不误触、双击才进详情。造鼠标事件用 `QMouseEvent(QEvent.MouseButtonPress,
  QPointF, Qt.LeftButton, Qt.LeftButton, Qt.NoModifier)` 直接调 `view.mousePressEvent(ev)`
  （构造签名已 deprecated 但能用，只是告警）。
- 回归：3055 22/22、3052 35/35、3026 30/30、3054 33/33、3053 19/19、3049 44/44、
  3047 18/18、3051 30/30、3022 44/44。

### 目录分区整理 + C10 规矩（2026-10-03，v3.0.56 期）
- 起因：根目录 204 项，其中 **143 项是临时产物**（108 张截图 + 35 个一次性脚本）。
- 结果分区：**根目录只留长期资产**（生产源码 13 / 协作入口与主文档 / 28 个
  `_selftest_*` 护栏 / 启动脚本）；**`_shots/`** 收全部截图（108 张 + `_st3035_src/`），
  且 `git rm --cached -r _shots` **移出 git 跟踪**（`.gitignore` 加 `_shots/`，
  历史 commit 里的副本仍可回溯）；**`_dev/`** 收 35 个一次性脚本。
- **关键坑**：脚本移进子目录后 `import project_lib_qt` 会失败（父目录不在 sys.path）。
  解法：每个文件在 **coding 声明与模块 docstring 之后**插入两行补丁——
  `import os as _os, sys as _sys` + `_sys.path.insert(0, 父目录)`。
  （第一版插到了 docstring 之前，功能无害但不整洁，已写脚本统一搬到 docstring 之后。）
- **为什么不移 `_selftest_*`**：它们靠 `sys.path.insert(0, 脚本所在目录)` 找项目模块，
  移走就断；且并行对话可能正在跑某一个。已写进 C10 明令禁止。
- 规矩落地：新建 **`FILE_LAYOUT.md`**（分区表 + 决策流程 + 遗留说明）；
  `AGENTS.md` §9 新增 **C10「临时产物不许进根目录」**、§8 文档地图加一行、§9.2 速查加
  `cat FILE_LAYOUT.md`。
- 验证：`_dev/` 35 个脚本全部 py_compile 通过；离屏实跑 `_dev/_probe_space.py` 正常
  （证明 sys.path 补丁生效）；`_selftest_3056_clickfocus.py` 仍 21/21（28 个自检未受影响）。
- 归档命令口径：用 `git mv`（可回溯），不用 `rm`；只 stage 自己的文件。
