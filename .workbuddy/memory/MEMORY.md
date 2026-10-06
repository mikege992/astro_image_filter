# astro_image_filter — 项目长期事实（2026-10-06）

## 0. 环境与纪律（先读）
- 根 `H:/astro_image_filter`，**是 git 仓库**。提交只带自己的文件：`git commit -m "..." -- <文件>`，别 `git add -A`。
- **版本号四处同步**：`project_lib_qt.py` / `astro_filter_gui_qt.py` / `stack_page_qt.py` 的 `__version__` + `启动_GUI.bat` 标题；`_selftest_version.py` 验（断言写范围 `>= x.y.z`）。
- 自检用 `C:/Users/Administrator/AppData/Local/Python/bin/python.exe`（含 PySide6）；托管 3.13.12 只做 `py_compile`。
- 🚨 改 CRLF 文件（project_lib_qt / stack_page_qt / astro_filter_gui_qt / CHANGELOG.md / 本文件）**第一句必须归一化换行**：`raw.decode("utf-8").replace("\r\n","\n")` → 改 → `.replace("\n","\r\n").encode("utf-8")`。
- 🚨 `启动_GUI.bat` 是 **GBK**：`open(f,'rb').read().decode('gbk')` → 替换 → `.encode('gbk')`；绝不用文本模式（会截断成 0 字节）。
- 离屏探针 `QT_QPA_PLATFORM=offscreen`；Windows 版 Python 的 `/tmp` = `C:/tmp` → 结果写仓库内相对路径；禁 `os._exit()`。
- **改哪跑哪**（1~2 个直接相关检查），别重复跑、别堆后台（`sys.exit()` 脚本会卡住不退）。

## 1. 🧩 唯一入口病根 —— 样式/尺寸漂移先问「这件的唯一入口在哪」
- 滚动框 `qt_ui_kit.make_scroll_area()`；滚动条 `install_fluent_scrollbars()`；弹窗 `qt_ui_kit.ask/warn/err/info` + `make_message_box()`；滚轮转发 `WheelRelay/install_wheel_relay`；图标按钮外框 `TTBtn()` → `M.ICON_BTN (28)`；数值格式 `fmt_param_text(v, kind)`。
- 尺寸/间距唯一出处 `ui_metrics.py`。图标本身全项目 16×16（qfw 写死，不必改）。
- `TTBtn` 里 `setFixedSize` 必须在 `setIcon` **之后**。静态扫「绕过入口」**只能认 AST**。

## 2. 导航 / 主题
- 顶部导航**两段**：①–③ `nav_seg`（项目库 / 筛选识别 / 对齐堆栈）+ **最右端独立一段** `nav_set`（全局设置，v3.0.82 起）。装配在 `MainWindow._setup_top_navigation()`。
- 两段**互斥高亮**靠模块级 `_seg_clear()`（清 `_currentRouteKey` —— qfw `SegmentedWidget` 没有「取消选中」接口，但 `currentItem()` 为空时不画高亮）。高亮**唯一出处** = `_switch_page()` 收尾的 `_sync_nav_highlight(key)`；`_goto_start_page()` 不再自己 setCurrentItem。
- 深色主题唯一出口 `apply_theme()` → `_apply_app_palette()`（**必须幂等**）；只保留深色。原生 `setToolTip` 底色恒 `#ffffe1`，要跟主题只能用应用级 `QToolTip` QSS。
- 切页动画必须保持关闭（`stackedWidget.setAnimationEnabled(False)`）。**禁止对 qfluentwidgets 控件 `setStyleSheet`**（会整个替换 Fluent QSS）。原生控件配色**直接写死深色值**（底 `#2b2b2b` / 表头 `#343434` / 字 `#e6e6e6`），不按 `isDarkTheme()` 分支。

## 3. 帧组 / 一键执行
- **帧组 = (文件夹, 日期, 类型, 滤镜, 曝光) 的拍摄批次**，不代表目标/天区（IC 4996 有 15 组）；坐标聚簇必须**跨批次全量**。
- 一键执行两条路（`pipeline_runner._ProjectWorker.run()`）：`stackable_groups` 非空 → 逐片出图（`_g<N>`）；否则退回整目录单次堆栈。**0/1 组必须返回空**。`merge_stack_result` 并入 / `save_stack_result` 覆盖。
- 成品名 `<out_prefix>_<N>frames_<stamp>.fits/.png`；「算不算堆栈成品」认 `is_stack_product_file()`（不看扩展名）。

## 4. 过程文件落点 = `<素材目录>\process_files`（v3.0.81）
- **唯一出口 `pm.process_dir_of(proj)`**：设了 `output.process_dir` 就用，否则 `<素材目录>\process_files`（素材目录 = `raw_dir`，缺则首个亮帧目录）。旧名 `default_process_dir()` 是别名，别再用。
- 落这里：星点缓存 `.npz`、`reg_data.csv`、流水 `log_*.txt`、`run_ledger.jsonl`、`筛选报告.csv`、`screen_cache.json`、`stack_result.json`。**成品 FITS/PNG 仍留素材目录**。
- 根因：引擎默认就落 `<源帧文件夹>\process_files`，规矩是「process_dir 填了直接用、不再套子目录」；v3.0.47 填成素材目录本身 → 散回根。
- `run_ledger.process_root(proj)` 同口径。⚠️ `applog.run_dir_of()` **只挑已存在目录、不建**，要进子目录就把路径直接交给 `open_run`。
- 三处流水：一键执行 → 过程目录；栈页 → 引擎 `p["process_dir"]`（`open_in_stack_page` 注入）；识别页 → `<输入目录>\process_files`。
- 旧项目 `pm.migrate_process_dir(proj)`：只改恰好等于素材/输出/首帧目录的旧自动值，手填不碰，幂等。

## 5. 封面
- `cover` = 用户挑的源大图；`cover_file` = 缩略图（`<配置目录>/project_covers/<项目名>.jpg` 480×640 q92）。**显示优先读 `cover_file`** → 只改 `cover` 不重建 `cover_file` 界面不变。
- **自动更新唯一判定出口 `pm.auto_cover_plan(proj)`** → `(action, path, reason)`，action ∈ KEEP/SKIP/UPDATE，界面只照做。自定义封面若「在本项目输出目录内且引擎成品命名」→ 跟随更新，别处挑的 → 保留。
- 重建触发（v3.0.79 起 5 处）：新建 / 详情保存 / 启动尺寸校验失效 / **一键执行成功** / **栈页手动堆栈成功**；后两条失败·中止不触发。未设输出目录则不更新。
- 摘要唯一出口 `project_lib_qt._cover_note(proj, stack_hours, with_filters)`：**v3.0.87 起** `帧数 · 堆栈x.xh/素材x.xh [· 滤镜]`（**堆栈在前**；没堆栈过堆栈位写 `0`，如 `0/10.6h`）。素材 = 亮帧曝光和，堆栈 = `stack_result.json` 的 `stack_seconds` 折小时。绘制里不能读盘 → `_reload_stack_hours` 预取。
- 封面后台异步（`_CoverWorker`）。**后台回写项目字段要考虑对 `is_dirty()` 的影响**（写完若本来干净要重设 `_baseline`）。

## 6. 全局设置页（v3.0.82 / 83 / 84）
- **结构 = 左分类栏（qfw `ListWidget`）+ 右 `QStackedWidget`**，每类各自滚动。整页由 `settings_page_qt.SETTINGS_SECTIONS` 一份清单驱动（`(key, 标题, 说明, 内容工厂 callable(parent)->QWidget)`）—— **加分类只改清单 + 给个部件**。左栏宽 `M.SETTINGS_NAV_W` 160。六类：筛选与判据 / 文件与路径 / 处理默认值 / 无限画布 / 界面与显示 / 高级与诊断（后五类现为 `_Placeholder`）。`preset_card` 属性**必须保留**（3034 直接取）。⚠️ 左栏别用原生 `QListWidget`（会触发 3067 的 L 组），用 qfw `ListWidget`。
- **「筛选与判据」= 一个判据一张卡（`ScreenJudgeCard`）**：行序 = 开关行 → 它控制的参数行，三档并列；档位列头全页只出现一次，且**在滚动区外**（卡片滚它不滚）。
- 数据层唯一出处 `project_model.py`：`SCREEN_JUDGE_CARDS`（6 卡：星点数量 / 星点尺寸(FWHM) / 过曝 / 星点拉线 / 轨迹线 / 背景天光；每项**第一位是稳定键** stars/fwhm/sat/elong/trail/sky）+ `SCREEN_BASE_CARD`（4 项阈值，键 basic）。27 项 = 7 开关 + 16 受控数值 + 4 阈值，**三条 assert 锁死覆盖**。**三区**（v3.0.84）按「看什么」分 星点形态 4 / 画面整体 2 / 检测基础 1，出处 `SCREEN_JUDGE_SECTIONS`，分区**按键引用卡片**，两条 assert 锁「不重不漏」。
- 开关关掉 = `setEnabled(False)` **变灰、不隐藏不清值**；**三档各判各的**（只灰该档那格）。⚠️ 用户**否掉**的是「开关关掉就把参数收起来」（不做，参数永远看得见）。
- **分区可折叠**：点区头收整区，收起只留区头（仍显「N 项」），**默认全展开**，收起态记 `settings.json`；收起用 `body.setVisible(False)` → **卡内控件的 `isHidden()` 不变**（3034 的可见性断言在任何折叠态下都成立）。
- **三级留白**（全走 `ui_metrics`）：页边距 16 < **区之间 `SETTINGS_GROUP_GAP` 32** > 卡之间 8 > 卡内行间 4 —— 32>8>4 的落差才让「块」看得出来。区头高 `SETTINGS_GROUP_HEAD_H` 32。两层限宽：外层 `PAD_PAGE` + 内层 `CARD_MAX_W` 左右 `PAD_CARD`。卡头右侧**状态摘要**（三档都开 / 严格 · 适中 / 三档都关；基础卡「始终可调」）。保存条整页一个且在滚动区外 → `ScreenPresetCard.self_managed_scroll = True`。
- 数据层索引：`SCREEN_PARAM_GROUPS` → `SCREEN_PARAM_SPECS`（27 项 = 20 数值 + 7 开关）；`SCREEN_PARAM_RANGES`；`_SCREEN_TIER_BASE` + `_SCREEN_EXTRA_COMMON` → `SCREEN_PRESETS`。**界面不另抄表**。唯一链 `screen_params_merged` → `engine_filter_params` → `filter_params_for_screen`（`filter_params_for_project` 是薄包装）；优先级 出厂基准 → 该档全局值 → 本次微调（默认不写回）。键名永远引擎名（`elong`/`trail` 是别名）；只有 `fwhm_max`（null = 关上限）、`max_elongated_ratio`（空 = 不判）可留空。存储 `config_dir()/screen_presets.json`。项目详情只剩「选哪一档」下拉；旧齿轮 `ScreenPresetDialog` / `_gear_*` 已删。
- **新增全局配置项**：① 数据层驱动的类（如筛选判据）→ 只改 `project_model` 参数表，页面零改动；② 新类 → 在该类内容部件里按 `ui_metrics` 间距与 `qt_ui_kit` 部件写；③ 取值走**唯一读取口** —— 新项统一进 `config_dir()/settings.json`（**v3.0.84 已建**：`settings_path()` / `load_settings()` / `save_settings()` / `get_ui_state()` / `set_ui_state()`；**取值只走这几个函数**，别处不许自己 open），老的三档留 `screen_presets.json`。

## 7. 日志 / 台账
- ① 流水 `applog.open_run()` / `RunLog`（每次一份）；② 错误崩溃 `applog.error()` / `install_crash_handler()`（`%APPDATA%\AstroImageFilter\error.log`）；③ 结果台账 `run_ledger.py`。
- `applog.py` 是唯一日志出口（只用标准库、不 import Qt / 项目模块、公开函数不抛异常）。
- `run_ledger.jsonl` 追加（写前核实成品真在，不在进 `missing`，**绝不冒充成功**）；`筛选报告.csv` 覆盖。
- 「已堆栈」判据 `pm.live_stack_outputs(proj)` → `(存活路径, 缺失数)`；老记录无 `outputs` 按老口径。`load_stack_result()` 故意不过滤。
- **对齐报告 = 对齐数据 = 同一份 CSV**（引擎 v1.20.2）：`clean_process_files()` 不再删 `out_reg` / `out_report`。⚠️ 栈页不设 `reg_out` → 不留对齐数据、无法复用。

## 8. 堆栈剔除参数（引擎 v1.21.0 / GUI v3.0.86）
- **`robust_sigma` 默认关** —— 唯一出口 `astro_stack.combine_band(..., robust_sigma=False)`。关 = 均值起点 + 普通 σ（**与 v1.20.2 逐位一致**，默认零回归）；开 = 中位数起点 + 1.4826×MAD，压固定图案热像素。⚠️ **为何默认关**：MAD 在星翼（带真实视宁度散布、非高斯）上系统性偏小，会把星翼当离群裁掉（亮星测光暗 2.8~7.5%）。实测（SH2-103 12 帧）：默认 vs 旧版 max|Δ|=0；星点测光 默认 0.00% / 稳健σ −0.34% / 非对称(3.0/2.0) −0.80%。
- **`kappa_low` / `kappa_high` 默认留空 = 对称**（引擎侧 `None`）；给值 → `μ−κl·σ ≤ x ≤ μ+κh·σ`，高侧收紧清热点/卫星轨迹，低侧放宽保暗弱信号。
- 落键：引擎 DEFAULTS + FITS 头 `KAPLO`/`KAPHI`/`ROBUST`/`SKYNMODE` + CLI `--kappa-low/-high/--robust-sigma/--sky-norm-mode`；项目 `process.kappa_low / kappa_high / robust_sigma / sky_norm_mode`（旧库就地补缺、不改旧值）。
- ✅ **「CLI 在 Python 3.14 崩溃」已修**（提交 `adafe48`）：argparse 自 3.14 起在 `add_argument` 阶段就用 `help % params` 校验帮助串，`--mem-mb` 的 help 写了裸 `%`（「取 60%」）→ `badly formed help string`，命令行整条不可用。改法：help 里的**字面百分号一律写 `%%`**（显示仍是 `%`）；顺带把 `process_dir` 文档串里的 `\p` 改成 `\\p`。**今后写 help 串只用 `%%`。**

## 9. 已知「不用再查」
- **Qt 会给「选中项」的图标染色**：`QStyleOptionViewItem` 带 `State_Selected` 时按 `QIcon::Selected` 重绘图标 —— 纯色封面被掺进约六成中灰（`(192,96,48)` → `(148,109,93)`）。去法：覆写 `initStyleOption` 摘掉该标志（`paint` 内部会再调一次 `initStyleOption`，所以在 `paint` 里改 `option` 无效）。摘掉后样式表 `:selected` 不再命中，文字色得改由 `option.palette` 给（QSS 写 `color` 会盖过调色板）。
- **平铺视图选中高亮 = `project_lib_qt.TileItemDelegate`（唯一出口，v3.0.87 定稿）**：选中 = **整格底板提亮**（`TILE_SEL_FILL` 10% 白 + `TILE_SEL_EDGE` 14% 白高光边，圆角 10），**封面与三行文字一个字不动**；底板画在 `super().paint()` **之前**（托着内容，不是盖着）。样式表 `#tileList::item` 底色必须 `transparent`（否则盖掉自绘底板）、**刻意不写 color**；悬停那条一字未动。`TILE_ACCENT` 已删。
  ⚠️ 色值**必须写死**，不许用 `accent_text_color()`（本页样式一次性应用，那个函数按 `isDarkTheme()` 分支，主题生效前会取到浅色版 `#005fb8`）。
  ⚠️ **选中态绝不用颜色表达**：v3.0.85 的「外圈强调蓝描边 + 名称/摘要变蓝」被用户否掉（三处都不好看）—— 用户要 Apple 式语义：**选中靠「表面」，文字颜色只表达层级**。
  ⚠️ 别改回 QSS `border`（进盒模型，撑大格子、挤窄文字行）或 `:selected` 铺色（会盖住封面，正是原始 bug）。⚠️ `_apply_tree_theme`（详情页帧组树）里也有 `rgba(96,205,255,0.22)`，那是**另一处**、按用户口径未动，别误删。
- **qfw 禁用态**：`LineEdit.setEnabled(False)` 真的会变灰（文字 #757575、底线转淡）。「变灰不可改」用它即可，**不许写样式**。`parent.hide()` **不会**让子控件 `isHidden()` 变 True（只变 `isVisible()`），所以「隐藏整卡」不踩 3034 的可见性断言。
- **Qt 布局**：`w.setMaximumWidth(N)` 放进 QVBoxLayout 直接 `addWidget` → 宽容器里宽度停 N 且**左对齐**，窄容器自适应跟着缩。别用 QHBoxLayout + stretch（控件宽度会塌成 0）。
- `_selftest_3031_fixes.py` 第 12 项（开关右缘 13/14）：纯美观，用户 2026-10-04 关闭。
- `_selftest_3035_coverfit.py` 第 33 项（封面流正圆 32/33）：测试过时（异步未贴图），产品无问题。
