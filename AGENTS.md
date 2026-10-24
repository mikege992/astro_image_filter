---
AIGC:
    Label: "1"
    ContentProducer: 001191440300708461136T1XGW3
    ProduceID: dfa9f150cff9920e0afa0d8038a92253_b4e49b2cbb2811f1a1bf52540064ee0f
    ReservedCode1: 8WiQnslWK8id6jE94KReUHP0cynbWJLcl7j2sH0jQE8JPHiWSREORe720KR5JX1vYmTavLgCccEMn0430gblnw4KIsR1pKuCWRmAWb1EXM53Wk/r54VVUf40sV4dqiCbCrJV3CWoYl5hUMmxpYq5R1ChOMx5Xxe3bK1IjZFP2fuOpYB/iBVHnX6WT9A=
    ContentPropagator: 001191440300708461136T1XGW3
    PropagateID: dfa9f150cff9920e0afa0d8038a92253_b4e49b2cbb2811f1a1bf52540064ee0f
    ReservedCode2: 8WiQnslWK8id6jE94KReUHP0cynbWJLcl7j2sH0jQE8JPHiWSREORe720KR5JX1vYmTavLgCccEMn0430gblnw4KIsR1pKuCWRmAWb1EXM53Wk/r54VVUf40sV4dqiCbCrJV3CWoYl5hUMmxpYq5R1ChOMx5Xxe3bK1IjZFP2fuOpYB/iBVHnX6WT9A=
---

# AGENTS.md — 改码铁律与禁区（更细的工程约定）

> ⚠️ **入口已迁移**：接手的 Agent 请**先读根目录 `PROJECT_MAP.md`**（一页纸项目地图：
> 代码在哪、怎么验证、改码清单、常见坑）。本文件的 **§2 文件表停留在 v3.0.57，已过期**，
> 只作历史参考；**仍然生效的是 §4 改码铁律与 §5 禁区**。
> ⚠️ **§9 的「多 Agent 并行协作」约定自 2026-10-03 起停用**；其落地文档
> `HANDOFF_LIVE.md` / `HANDOFF_PROMPT.md` 已于 2026-10-11 归档到
> `_archive/refactor-20261011/docs/`（不再需要开工必读 / 收尾必写）。

| 项目 | 内容 |
|---|---|
| 项目 | AstroImageFilter |
| 当前版本（2026-10-17） | GUI **v3.1.41** ／ 识别引擎 v2.11.0 ／ 堆栈引擎 v1.31.3 ／ 无限画布模块 v0.9.28（另有打包版 v3.0.8_beta_0.1） |
| 项目根目录（下称 `<ROOT>`） | `H:\astro_image_filter` |
| 本文件更新 | 2026-10-11（同步版本与入口；§2 文件表未逐行复核，以 `PROJECT_MAP.md` 为准） |

---

## 1. 一句话项目说明

AstroImageFilter 是一个天文摄影工具：**筛选**（算星点数 / FWHM / 过曝 / 拉线 / 卫星线 / 飞机线 / 天光，给出 OK / BAD 与原因）+ **对齐堆栈**（星点对齐 + Kappa-Sigma 等多帧叠加出成品 FITS / PNG）；界面为 PySide6 + qfluentwidgets（WinUI Fluent 风格），两个引擎文件在 GUI 迭代中**一行不改**。

---

## 2. 目录速查

### 2.1 源码与脚本（当前有效，可改 / 必读）

| 文件 | 行数 / 大小 | 版本 | 职责 | 可改 |
|---|---|---|---|---|
| `astro_filter_gui_qt.py` | 3362 行 | GUI v3.0.57 | 主窗口 + 筛选识别页 + 配置读写 + 回收站删除 + 自检入口 + 三页导航 + `run_project_from_library` 一键执行入口 + **v3.0.22 全局执行状态条 PipelineBar（三段步骤指示器，_pipeline_hook 注入接线）** + 窗口标题版本来源（`__version__` 双重身份，须跟随发布版本；v3.0.34 仅同步版本标识，本页无逻辑改动） | ✅ 界面层 |
| `stack_page_qt.py` | 2437 行 | GUI v3.0.57 | 对齐堆栈页（参数区 / 预览 / 帧列表 / 日志 / 左栏宽度策略）；v3.0.19 改 Kappa 默认 "3.0"→整数 "3"；v3.0.20 新增 `_norm_kappa` 清洗（apply_config 时剥 .0 / 截断两档逗号 / 回退 3），修复旧 config 覆盖默认；v3.0.23 _norm_kappa 改为委托 project_model.norm_kappa（数据层唯一定义）；v3.0.29 间距改由 `ui_metrics` 令牌供给；v3.0.34 仅同步版本标识 | ✅ 界面层 |
| `ui_metrics.py` | 158 行 | GUI **v3.0.29 新增** | **8pt 栅格间距令牌（界面间距的唯一出处）**：主格 `UNIT=8` / 半格 `HALF=4`，刻度 `GAP_XS 4 / GAP_SM 8 / GAP_MD 12 / GAP_LG 16 / GAP_XL 24 / GAP_2X 32 / GAP_3X 40`；语义层按格式塔接近性原则分五级（`INLINE_GAP 4` 同一知觉单元 / `LABEL_GAP 12` 标签↔控件 / `ROW_GAP·TITLE_GAP 4` 卡内 / `CARD_GAP 16` 并列卡片 / `SECTION_GAP 12` 卡段 / `FRAME_GAP 8` 页框架 / `PAD_CARD 12,8,12,8` · `PAD_PAGE 16,8,16,8` · `FLOAT_PAD`）；尺寸层 `CTRL_H 28` + `ROW_GAP 4` = **行节距 32 = 8×4**；工具函数 `is_on_grid()`（间距，值须在刻度上）与 `is_aligned()`（尺寸，须是 4 的倍数） | ✅ 界面层 |
| `project_model.py` | 1360 行 | GUI v3.0.57 | 项目库**数据层**：`projects.json` 读写、默认模板、字段补齐、统计、封面优先级 `auto_cover()`、**帧组扫描 `scan_frames()` 与筛选三档 `SCREEN_PRESETS`**；**v3.0.34 三档筛选参数改为「内置默认 + 用户自定义」**——`SCREEN_PRESETS` 降级为出厂基准（另有只读快照 `SCREEN_PRESETS_DEFAULT`），新增 `screen_presets_path()` / `screen_presets()` / `save_screen_presets()`（原子写，**只落与默认不同的项**，全等于默认则删文件）/ `reset_screen_presets()` / `screen_presets_effective()` / `SCREEN_PARAM_SPECS`（参数表，界面与校验共用）/ `SCREEN_PARAM_RANGES` / `clean_screen_overrides()`（未知档位·未知键·越界·类型错一律丢弃；`fwhm_max=None` 是合法值＝关上限）；`screen_params()` 改为「内置默认 ← 覆盖」合并，于是 `filter_params_for_project()` 与流水线**一行未改**即读到自定义值。**无 `__version__` 常量，只维护头部修订记录**。**不含 Qt 依赖**，取值表与堆栈页逐项一致 | ✅ 数据层 |
| `astro_filter_gui_qt.py` 的 `PipelineCard`（左下角进度浮层） | — | GUI **v3.0.28** | 底板改 `paintEvent` 自绘（`BG=#333333` / `BORDER=#5a5a5a` / 圆角 10 / `QGraphicsDropShadowEffect` 投影 / 保留 `WA_StyledBackground` 兜底 / `MARGIN=18`），不再 `setStyleSheet`；**并补上 `QRectF` 的 import——此前 `NodeStrip.paintEvent` 每次重绘都抛 NameError，三个节点从未画出**；`reposition()` 改「activate 布局 + `QTimer.singleShot(0, _settle)` 延迟收口」的收敛式高度计算，消息行定宽 `CARD_W-24`——修掉真机上底板比内容矮、底部两行被切的问题；**v3.0.29 内部间距全部改由 `ui_metrics` 令牌供给**（宽 316→320 = 8×40、`MARGIN` 18→24、内边距 `(12,8,12,8)`、根间距 6→8、body 间距 5→4、节点条高 22→24、排队行距 3→4，`NodeStrip` 自绘的圆点/箭头间距也一并归整） | ✅ 界面层 |
| `pipeline_runner.py` | 284 行 | v3.0.24 新增 | **独立后台执行器**：直接调识别/堆栈引擎（不占页面 worker）+ FIFO 项目队列（串行、深拷贝快照、可取消/停止）；参数映射 stack_params_for_project / is_seg_all | ✅ 执行层 |
| `gear_presets.py` | 535 行 | v3.0.13 新增 | **器材预设库**（纯数据）：12 款智能望远镜 + 8 款天文相机的出厂规格，每条附来源 URL；默认 ZWO Seestar S30 Pro；`python gear_presets.py` 自带自检 | ✅ 数据层 |
| `catalog.py` | 291 行 | v3.0.15 新增 | **天体离线星表**（纯数据 + 查询）：140 个 M/NGC/IC 热门目标，含 类型/星座/RA/Dec/别名；`lookup_object()` 按名称/别名解析；供概览页「识别」按钮自动填天体类型/星座/RA/Dec。`python catalog.py` 自带自检 | ✅ 数据层 |
| `project_lib_qt.py` | 3938 行 | GUI v3.0.57 | 项目库**界面层**：`CoverFlowView`（自绘 iPod 式翻页 + 3D 透视压缩翻转动画 + 固定 340ms 缓动 + 循环翻页只转一步）+ `ProjectLibraryPage`（①页：封面流/平铺切换 + GPU 检测卡片）+ `NewProjectDialog`（新建项目悬浮卡片，v3.0.30；`GroupNavWidget` 已于 v3.0.24 移除）+ `ProjectDetailView`（项目详情配置：封面图标按钮 / 帧组扫描分组树 / 处理卡三段（堆栈参数·器材匹配·校准）/ 输出目录默认帧组目录 / 底部「一键执行本项目」按钮 / v3.0.18 帧组树 `#frameTree` id 选择器 + viewport 兜底 / v3.0.19 Kappa 默认整数 3、详情页标签「Kappa 阈值」→「Kappa 倍数」/ **v3.0.21 帧组树配色彻底深色化（不再依赖 isDarkTheme）+ 帧组默认收拢** / **v3.0.22 面包屑「项目库 /」+ ESC 返回（归属留在库内，不升顶级页）** / **v3.0.23 Kappa 回填与保存均经 pm.norm_kappa 清洗** / **v3.0.24 详情页单页紧凑布局（撤左导航分页，一行多字段，帧组树限高内嵌）** / **v3.0.25 表单对齐修订（_frow 标签定宽 92×32 右对齐垂直居中、输入控件限宽 220×weight、目录类上限 520、SwitchButton 垂直居中，帧组目录行同规格）** / **v3.0.26 详情页版式重排（头部件只留返回+面包屑+只读项目名；项目名入概览卡、状态显示删除、保存按钮移底部在「一键执行」左侧；版面改 概览|器材|校准 三列 → 帧组整行 → 处理|输出；三列卡片 sizePolicy=Ignored 按 3:4:3 分宽；进详情隐藏库页工具条；新增 `_snapshot`/`is_dirty`/`confirm_leave` 三态保存询问，库页 `request_leave_detail` 供切页与关窗调用）** / **v3.0.27 详情页排版栅格化：移除 `_frow`/`_num_row`/`FORM_FIELD_W`/`FORM_WIDE_W`，改模块级 `FormGrid`（QGridLayout 列结构 [标签列 116 右对齐][控件列 stretch 等分]，pairs 声明每行 1~2 组字段）——标签右缘 / 控件左缘 / 控件右缘三类对齐由布局保证；行内按钮 `_btn()` 定宽、图标按钮 `_ibtn()` 定宽 30、目录文件字段 `_BtnRow` 组合；参数行 `param()` 小标签 44 + 控件 >= 96px；统计小字移页头、继承摘要移帧组卡；帧组表格列宽重设（类型 116、目录/文件吃余宽）** / **v3.0.28 进度浮层底板修复（PipelineCard 改 paintEvent 自绘圆角底 + #333333/#5a5a5a 色阶 + 投影，MARGIN 12→18；补 NodeStrip 漏 import 的 QRectF，节点条恢复显示；3022 自检新增「整树 grab 不抛异常」通用护栏 + 底板高度收敛断言，36 项 → 44 项）** / **v3.0.29 间距全部改由 `ui_metrics` 8pt 栅格令牌供给（标签↔控件 18→12、行距 2→4、控件高 30→28 使行节距恒为 32 = 8×4、卡内边距 (12,5,12,7)→(12,8,12,8)、竖排卡间距 5·6→12、横向卡间距 6→16、页根 (8,4,8,6)→(16,8,16,8)、帧组树行高 26→28 且限高 128/140→120/132、参数格/按钮/开关尺寸一并归整），界面文件不再出现间距字面量）** / **v3.0.30 结构重构：① 新建项目改「悬浮卡片」——新增模块级 `NewProjectDialog(MaskDialogBase)`（半透明遮罩 + 居中圆角卡 + 投影 + 淡入，卡片宽 480 落 4pt 半格），卡内只问 项目名称 / 拍摄设备名称 / 素材存放位置 三项且**全部必填**（素材目录须真实存在，校验不过不关闭）；`new_project()` 改走对话框，创建时写 `name` / `gear.telescope` / `raw_dir`，并清掉搜索过滤避免定位到错项目；② `ProjectDetailView.load_project(proj, auto_scan=)` + `auto_scan_once()`：新建后首次进页自动扫帧组（**仅当目录有效且当前无分组**，已有分组不重扫）；③ 详情页收敛为「页头（返回 + 面包屑 + **18px 加粗只读项目名** + 拍摄设备名次级色 + 封面图标按钮 `btnCoverPick` + 统计小字）→ 帧组整行 → 处理 | 输出 并排 → 底栏保存/一键执行」；④ **概览 / 器材 / 校准三卡取消**（删 `_page_overview`/`_page_gear`/`_page_calib`），字段并入处理卡并用 `FormGrid.section()` 分割线分三段——堆栈参数（原 14 项）/ 器材匹配（增益·传感器温度·Binning·已用滤镜）/ 校准（9 项全留），分割线行高 `FORM_SECTION_H=28` + 行距 4 = 32 与普通行同节距；⑤ 界面下线字段（天体名/类型/星座/RA/Dec/备注、标签、相机类型/型号/传感器/像元/偏置/口径/焦距/焦比/赤道仪/导星）**数据层保留且 collect 时不覆盖**；封面改由 `_cover_path` 经页头按钮管理（删 `_file_box`/`_pick_file`）；⑥ 删除 `_on_recognize_target` / `_on_preset_picked` / `_apply_smart_lock` / `_sync_head_name`，「滤镜」改按钮弹 `RoundMenu`；`catalog`（离线星表）与 `gear_presets`（器材预设）两个 import 退出本文件；⑦ 帧组卡卡尾固定长说明删除，只留「已接入 N 个亮帧组目录」状态反馈；⑧ 收益：1600×940 由纵向溢出 54px 变成免滚**） / **v3.0.31~v3.0.33 项目库三轮修复：新建项目按 id 定位（旧版取降序末位＝最旧项目）、刷新卡顿三处拆解（重复 refresh + 封面缓存 + 平铺视图惰性建）+ 封面模块级缓存、删除后停在原位、开关右对齐贴列右缘、开关三套文本属性（text/onText/offText）全清、校准参数行并入主栅格、开关宽度收回 44 修胶囊右端切角** / **v3.0.34 筛选参数三档可自定义（用户要求「修改入口放在下拉框后面，灰色齿轮图标，点开弹悬浮框，三档参数分三列并排，可改可存」）：① 处理卡「筛选参数」下拉框右侧新增灰色齿轮入口（28×28 `TransparentToolButton` + `FluentIcon.SETTING`，图标取**固定次级灰 `#9a9a9a`** 而非按主题自动取色的 `FluentIconBase`，否则 hover / 主题切换会染回主色；行内用 `_BtnRow(下拉框 + 齿轮)`，于是齿轮右缘落在列右缘上，下拉框相应短 32px——与「已用滤镜」行同构）；② 新增模块级 `ScreenPresetDialog(MaskDialogBase)`：卡片宽 780，遮罩 + 居中 + 淡入与 `NewProjectDialog` 同一套皮肤，卡内 **1 列参数名 + 3 列（严格 / 适中 / 粗略）** × 8 行 = **21 个 `LineEdit`（`presetCell`）+ 3 个「轨迹检出」开关**，参数中文名沿用识别页 `PARAM_GROUPS` 措辞；底部 `恢复默认｜取消｜保存`；③ 语义：**只有「FWHM 上限」允许留空**（＝关闭该上限判据 → `None`，与内置「粗略」档一致），其余 7 项留空即校验失败；校验失败在卡内红字**点名「哪一档的哪个参数」**且不关框；「恢复默认」只填回内置值、**不落盘**，仍需点保存；④ 浮点显示保留小数形态（`_fmt`：`6.0` 不显示成 `6`）；⑤ 下拉框 tooltip 改为**动态**——随档位切换显示该档当前生效阈值摘要并标注「已自定义」，齿轮 tooltip 列出被改过的档位；⑥ 新增 `_selftest_3034_presets.py`（65/65）七节护栏（数据层 / 只存差异 / 坏数据收敛 / 交叉校验 / **端到端：`filter_params_for_project` 真读到自定义值、`fwhm_max=None` → `enable_fwhm_max is False`** / 弹框结构 / 入口与像素——含齿轮图标主色断言 `(154,154,154)`）；⑦ 收尾补修：参数名列宽 `LABEL_W` 148 → **176**（实测最长名「FWHM 上限 (px)」占 168px，148 装不下时右对齐定宽 `QLabel` 会从**左侧**裁字，真机特写下显示成「M 上限 (px)」），并把「（可留空）」后缀从标签挪到该格输入框 `placeholder`（「留空＝不判」）；**v3.0.36 封面流侧卡真 3D 透视（梯形 quad + 透视倒影 + 宽度自适应铺开）+ 命中测试改四点多边形**；**v3.0.37 三档筛选参数补上拉线判据（`elong` 拉线检出总开关 + 拉线形状比 / 小星点拉线形状比 / 拉线占比上限；关掉某档拉线检出 → `_sync_elong` 隐藏该档三格，`_switches` 改按 `(键, 档位)` 索引，隐藏格不参与必填校验）；**v3.0.38 新建项目卡片：素材存放位置提到首行，选好 / 手敲目录后自动带出项目名（文件夹名）与拍摄设备名称（探素材 FITS 头 INSTRUME→TELESCOP→CAMERA，走 `pm.probe_device_name`），拍摄设备名称取消必填，自动带出一律「不覆盖手填」**；**v3.0.39 自动带出的名字剥掉下划线后缀（`pm.strip_name_suffix` + `NAME_SUFFIXES` 已知帧类型白名单，只剥最后一段、大小写不敏感；设备名额外剥纯数字/≤3 ASCII 字母短段但排除 Title case 型号词）**；**v3.0.42 封面改后台生成——绘制路径只查缓存（`cover_pixmap_cached`），未命中画占位块（`cover_placeholder`）并 `cover_request()` 入队，`_CoverWorker` 单线程顺序生成（线程内产出 QImage，回主线程 `QPixmap.fromImage` 落 `_COVER_CACHE`）；新增 `_cover_image_uncached` / `_fits_image`；使 `showMaximized()` 阻塞由 6138 ms 降到 291 ms** | ✅ 界面层 |
| `qt_ui_kit.py` | 111 行 | v3.0.1 特性级 | 控件与主题小工具：`PBtn / TTBtn / Edit / Lbl / HSlider`、`accent_text_color`、`make_scroll_theme_aware`、`apply_splitter_style` | ✅ 界面层 |
| `astro_image_filter.py` | 1355 行 | 引擎 **v2.11.0** | 识别引擎（读图 / 星点 / 判据 / 批量多进程 / CLI）。**v2.11.0 首次破例**：新增背景光害三判据（水位 / 坡度 / 方向性，未拉伸原始 ADU 上算）+ `apply_relative_verdicts()` 按本批中位数回判；不传新参数时行为与 v2.10.2 逐位一致 | ❌ **冻结（已破例 1 次）** |
| `astro_stack.py` | 5535 行 | 引擎 **v1.31.5** | 堆栈引擎（对齐 / 分段 / 叠加 / 预览 / 过程文件 / CLI）。原冻结，v1.18.0 / v1.19.0 由已废弃的并行 Agent 线改动，v1.19.1 在用户授权下改（参考帧星点数不再恒显示 150），**v1.19.2 再次在用户授权下改（默认 Kappa 3.0→整数 3，属默认参数一致性修正）**；**v1.29.0 新增帧内背景压平（`sky_flat` / `sky_flat_order`，曲面零均值、先帧内后组、幅度异常帧自动跳过），`sky_flat=False` 时输出与 v1.28.0 逐位一致**；**v1.30.0~v1.31.5 另有七次授权改动（内存账三档 / 对齐增强 / 去马赛克与重采样换高质量算法），条目见 `CHANGELOG.md`，星点发胖那条见 `PROJECT_MAP.md §8.13`**；**再动需用户明确许可** | ❌ 冻结（已破例十五次） |
| `astro_filter_gui.py` | 87KB | Tk 版 v2.10.1 | 旧 Tkinter 筛选界面（保留并存，不受 Qt 版影响） | ⚠️ 仅必要时 |
| `stack_page.py` | 89KB | Tk 版 v2.12.0 | 旧 Tkinter 堆栈页 | ⚠️ 仅必要时 |
| `启动_GUI.bat` | 4585 B | 声明 v3.0.57 | Windows 一键启动：依赖自检 + 安装 + 启动 Qt 界面（**GBK + 纯 CRLF**：改版本号必须字节级替换并核对 4585 B，勿用 `sed -i`——它会吃掉 CRLF）**；v3.0.42 起第 4 段由写死的 `ping -n 11`（干等 10 秒）改为短轮询，字节数由 3996 增至 4585** | ✅ 版本号同步 |
| `启动_命令行识别.bat` | 494 B | — | 命令行批量识别入口 | ✅ 必要时 |
| `启动_GUI.command` | 3115 B | v2.1.1 | macOS 启动脚本（仍指向 Tk 版） | ⚠️ 见 §5.2 |
| `build_mac.sh` | 2839 B | v2.1.1 | macOS 打包脚本（仍指向 Tk 版） | ⚠️ 见 §5.2 |
| `requirements.txt` | 310 B | — | 依赖清单（含 PySide6 系列） | ✅ 增依赖时更新 |
| `README.md` | 48KB | 产品 v2.10.0 | 面向用户的完整说明 + 版本记录 + 开发文档索引 | ✅ 可追加 |

### 2.2 留档与产物（**只读，不要改**）

| 名称 | 内容 |
|---|---|
| `AstroImageFilter_v3.0.4_win64_exe/` | Windows onedir 分发包（内含 `使用说明.txt`） |
| `AstroImageFilter_v3.0.4_win64_exe.zip` | 上述包压缩（114,588,936 字节 ≈ 109MB） |
| `AstroImageFilter_v2.1_win64_exe.zip`、`AstroImageFilter_v2.1_源码版.zip`、`AstroImageFilter_v2.1.1_源码版.zip`、`AstroImageFilter_v2.1.1_macOS_源码版.zip` | 历史发布包 |
| `_srcpkg/`、`_srcpkg_v2.1/` | 历史源码包目录 |
| `dist_v1.8/`、`dist_v2.1/` | 历史打包产物 |
| `verify_160/`、`verify_600f/`、`verify_v300/` | 历史验证留档 |
| `*.bak_*`、`astro_stack.py.a1 ~ .a4` | 历史备份 / 归档（**不要当成源码改**） |
| `gui_v29*.png`、`diag_*.png` | 历史界面 / 诊断截图 |
| `gui_error.log` | 运行期错误日志留档 |
| `__pycache__/` | 字节码缓存，可忽略 |
| `macOS 使用说明.md` | macOS 源码版说明（Tk 时代） |

### 2.3 运行期目录（**不在项目根**）

| 用途 | 位置 |
|---|---|
| 配置文件 | `%APPDATA%\AstroImageFilter\config.json`（macOS：`~/Library/Application Support/AstroImageFilter/config.json`） |
| 错误日志 | 同目录下 `error.log` |
| 自检隔离配置 | 由环境变量 `ASTRO_FILTER_CONFIG_DIR` 指定（**自检必须用它**，避免污染真实配置） |

---

## 3. 常用命令（可直接复制）

> ⚠️ **解释器红线**：本机系统默认 `python` **没有 PySide6**（`ModuleNotFoundError: No module named 'PySide6'`）。凡涉及 Qt 界面，必须用真实解释器：
> `C:\Users\Administrator\AppData\Local\Python\bin\python.exe`

### 3.1 启动

```powershell
# ① 一键启动（推荐，自动装依赖）
cd <ROOT>
.\启动_GUI.bat

# ② 直接启动 Qt 界面
& "C:\Users\Administrator\AppData\Local\Python\bin\python.exe" astro_filter_gui_qt.py

# ③ 旧 Tkinter 版（保留并存，不受影响）
& "C:\Users\Administrator\AppData\Local\Python\bin\python.exe" astro_filter_gui.py
```

### 3.2 改完代码的最低校验（每次都做）

> **首选**：项目已统一开发入口，一条命令搞定（详见 `PROJECT_MAP.md` §3）：

```powershell
cd <ROOT>
& "C:\Users\Administrator\AppData\Local\Python\bin\python.exe" dev.py check   # 编译 + 静态检查 + 快速验证集
# 或分开跑：
& $py dev.py compile      # 生产源码一次 py_compile
& $py dev.py lint         # 静态检查（未定义名 / 未用导入等真实问题）
& $py dev.py verify       # 快速验证集（约 25 秒）；--all 跑全量
```

> 下面这条是**等价的手工最小校验**，保留备查：

```powershell
cd <ROOT>
$py = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
& $py -m py_compile astro_filter_gui_qt.py qt_ui_kit.py
& $py -m compileall -q project_model project_lib_qt astro_gui stack_page_qt
if ($LASTEXITCODE -eq 0) { "py_compile OK" }
```

#### 3.2.1 改界面布局后的必查项（2026-10-17 用户点名「以后你自己要检查一遍」）

凡是动了卡片里**横向排列**的控件（加按钮 / 改文案变长 / 加标签 / 改间距），必须
在**三档窗口宽度**下量一遍，只测 1920 不算过：

| 档 | 窗口 | 说明 |
|---|---|---|
| 宽 | 1920×1040 | 用户日常全屏（默认 2:1 时左列约 1226 / 右列约 613） |
| 中 | 1280×900 | 默认比例下左列约 613 |
| 窄 | 1143×900 | **本程序允许的最小宽**（再小窗口拖不动），左列约 550 |

⚠️ 两列比例**用户可拖**（v3.1.47，默认 2:1、存 `settings.json` 的 `ui.detail_split`）。
改默认值或限幅要同步 `build.SPLIT_*` 与 `_selftest_3029_grid.py` 里那条
「两列默认 2:1（偏差 ≤12）」，否则直接红。

量法（真窗口，**不要 offscreen** —— 布局在离屏下不生效）：

```python
win.resize(1143, 900); app.processEvents()
for w in 一行里的控件:          # width() < sizeHint().width() 就是被压
    print(w.objectName(), w.width(), w.sizeHint().width())
# 再量「最后一个可见控件的 x + width」是否 <= 容器宽（超出＝出界/被裁）
```

反例（v3.1.42 → v3.1.43）：帧组卡目录行 11 个控件、单行最小宽 753px，1143 窗口
下左列只有 507px，整行被压扁（路径框 160→54、标签被裁）。修法是**窄了就换行**，
不是把控件继续改小。

### 3.3 界面自检（离屏 + 隔离配置，不弹窗、不污染配置）

```powershell
cd <ROOT>
$py  = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
$tmp = Join-Path $env:TEMP ("aif_selftest_" + (Get-Date -Format yyyyMMdd_HHmmss))
$env:QT_QPA_PLATFORM = "offscreen"
$env:ASTRO_FILTER_CONFIG_DIR = $tmp
& $py astro_filter_gui_qt.py --selftest shots --out-dir $tmp\shots
```

可选参数：`--selftest shots|filter|stack`、`--shot <截图路径>`、`--png-only`（只写 1 张 PNG 控体积）、`--input <目录>`、`--limit <N>`、`--json <输出>`、`--out-dir <目录>`。正常使用无需传入任何参数。

### 3.4 引擎 CLI（排查用，引擎冻结仅表示不改代码）

```powershell
cd <ROOT>
$py = "C:\Users\Administrator\AppData\Local\Python\bin\python.exe"
& $py astro_image_filter.py "D:\你的拍摄目录"          # 批量识别（只读，不写文件）
& $py astro_image_filter.py -h                          # 查看全部参数
& $py astro_stack.py -h                                 # 堆栈引擎参数
```

### 3.5 打包 Windows exe（onedir）

见 `DEV_GUIDE.md` §6 的完整步骤；关键点：PyInstaller **onedir + `--windowed`**、入口文件**先 `multiprocessing.freeze_support()` 再转调 `main()`**、剔除 astropy tests / opencv ffmpeg dll / 多余翻译 qm。

### 3.6 依赖安装（GBK 控制台下报错时用镜像）

```powershell
& "C:\Users\Administrator\AppData\Local\Python\bin\python.exe" -m pip install -r requirements.txt -i https://pypi.tuna.tsinghua.edu.cn/simple
```

---

## 4. 改码铁律（违反视为破坏性改动）

| 编号 | 铁律 | 具体做法 |
|---|---|---|
| R1 | **版本号必须递增** | 任何对 GUI 的改动都要把 GUI 版本号 +0.0.1（如 v3.1.4 → v3.1.5），并**同步**改：改动文件的文件头、三处版本声明（`astro_gui/version.py`、`stack_page_qt/version.py`、`project_lib_qt/__init__.py`）、`启动_GUI.bat` 内声明、窗口标题、`CHANGELOG.md`、必要时 `README.md` |
| R2 | **补文件头修订记录** | 在改动文件头部按既有格式追加一条：版本号 + 日期（`YYYY-MM-DD`）+ 逐点说明"改了什么、为什么" |
| R3 | **引擎一行不动** | `astro_image_filter.py`（v2.11.0）与 `astro_stack.py`（v1.29.0）**禁止修改**。⚠️ **两个引擎各算各的破例次数**：**识别引擎首次破例 = v2.11.0**（背景光害三判据：水位 `sky_adu` / 坡度 `sky_grad` / 方向性 `sky_lin`，在未拉伸原始 ADU 上算 + `apply_relative_verdicts()` 按本批中位数回判，由用户 2026-10-14 选定「筛选引擎里把最脏的帧筛出来给用户看 + 三档预设放入『脏』的标准」触发，不传新参数时行为逐位一致）；**堆栈引擎在用户授权下破例改过十七次**（下文列举至 v1.29.0；**v1.30.0~v1.31.7 另有九次，条目见 `CHANGELOG.md`，最新一版＝内存预算三处系数统一读用户设置（v1.31.7，见 `PROJECT_MAP.md §8.14`）**；**v1.31.9 合成阶段提速（`combine_band` 默认档改显式求和少开整带级临时数组 + `_finish_band` 分块合成走线程池 `combine_thread_count()`；成品与 v1.31.8 逐位一致；由用户 2026-10-23 答「可以试试，你改好之后我可以跑个帧数多的任务」触发，见 `PROJECT_MAP.md §8.24`）**；**v1.31.10 重心画幅口径重写（`canvas=="cog"` 整段重写：从「公共交集内部最大的无洞矩形」改为「并集区域内、以全体帧有效区重心为**严格中心**、无黑边的最大内接矩形」；属**画幅口径变更**，不是提速类改动，老重心项目会重算一次。由用户 2026-10-23 三次追问后明确「三帧的中心组成一个三角形，以这个三角形的中心点为中心截出没有黑边的最大画幅」触发，见 `PROJECT_MAP.md §8.27`）**；**v1.31.11 最小化画幅改成四角干净（`canvas=="min"` 从「交集区域的外接矩形」改为「交集**之内**、四边四角都盖满的最大矩形」；属**画幅口径变更**，老最小化项目会重算一次。由用户 2026-10-23「最小化的话，四角应该是没有洞的」触发，见 `PROJECT_MAP.md §8.28`）**；**v1.31.12 cog 补上合成阶段的逐帧有效区屏蔽（`_vm_xx` 的启用条件 `canvas == "max"` → `canvas in ("max", "cog")`；属**成品数值修正** —— v1.31.10 把 cog 改成「并集内接、只要 1 帧覆盖」后，边缘只有少数帧真采到，其余帧的 0 被算进逐像素平均的分母，整条边被乘上覆盖率而变暗；cog 档旧成品必须重做。由用户 2026-10-23「我刚才跑了 ngc7000 第五天区 画幅重心出来的成果有黑边」触发，见 `PROJECT_MAP.md §8.29`）**；**v1.31.13 预览黑点加相对上限（新增 `PNG_BLACK_CAP = 0.10` 与 `_auto_black_drop()`：下探量＝`min(lo_sigma×σ, 0.10×(白点−中位))`；`_channel_black()` 因需估信号跨度而增加 `hi_pct` 参数；`png_asinh` 默认 10 → 6；`pipeline_runner.plan_groups()` 的堆栈指纹同步剔除 `png_*` 显示参数。属**显示层**改动，FITS 像素逐位不变 —— 根因是背景在拉伸窗口里的位置＝`2.8σ/((白点−中位)+2.8σ)`，信噪比越低位置越高，5~14 帧的成品被拉到 70% 白。由用户 2026-10-24「先看一下昨天晚上跑的 ngc7000 的堆栈预览图，怎么全是发白的」触发，见 `PROJECT_MAP.md §8.30`）**；**v1.31.14 `png_asinh` 默认 6 → 13（属**显示层**改动，算法一行未改、FITS 像素逐位不变 —— v1.31.13 为防发白把唯一一条「抬暗部」的曲线收小，结果天空压黑了、星云暗部（尘埃带、云气过渡）整块塌成纯黑；同一份 FITS 四档实测第 5 片 41/54/59/62/64、第 15 片 80/93/98/100/102。由用户 2026-10-24「暗部太暗了」并在四档对比里自选「13」触发，见 `PROJECT_MAP.md §8.31`）**；⚠️ 星点检测口径若再变，必须 +1 `astro_stack.py::STAR_CACHE_ALGO`（v1.31.9 起星点缓存签名不再跟 `__version__` 走））（v1.19.1 参考帧星点数；v1.19.2 默认 Kappa 3.0→整数 3，属默认参数一致性修正，由用户明确要求「kappa 默认应为整数 3」触发；**v1.24.0 堆栈进度改真帧数，由用户 2026-10-12 选定「改成真实帧进度」触发，纯显示层、像素逐位一致**；**v1.25.0 运行日志分节 + 逐帧对齐明细，由用户 2026-10-12 选定「要时间戳/分节/耗时 + 全部帧明细」触发，纯日志输出、数值逐位一致**；**v1.26.0 `split_segments()` 新增可选进度口 `on_step`，由用户 2026-10-12 选定「分段一起补」触发，纯进度回调、段划分与数值逐位一致**；**v1.27.0 内存预算比例可调（`auto_mem_budget_mb(frac=)` + 参数 `mem_auto_frac`）且硬上限 8192→32768MB（`MEM_MAX_MB`），并行档位合法值加 `custom`，由用户 2026-10-12 选定「内存预算做成百分比档位 + 一起放开上限 + 加自定义档」触发，默认值不变、新参数可选**；**v1.28.0 画幅计算阶段补进度日志（`cover` 累加与 cog 独有的重心统计各每 10% 一行、首尾各一行），由用户 2026-10-12 反馈「引擎在做什么？为什么日志里没有显示，看不到进度」后答「补上」触发，纯日志输出、画幅与像素逐位一致**；**v1.29.0 新增「帧内背景压平」（`_estimate_sky_planes()` + `_plane_band()`，参数 `sky_flat` / `sky_flat_order`，CLI `--sky-flat` / `--sky-flat-order`，FITS 头 `SKYFLAT` / `SKYFORD`），曲面零均值、执行顺序「先帧内、后组」、曲面幅度超本批中位数 ×3 的帧自动跳过；由用户 2026-10-14 逐条对齐「不平均的光害路 2：归一化分档」后答「开工」触发，`sky_flat=False`（默认）时输出与 v1.28.0 逐位一致**）；之后再动仍需用户明确许可。需要引擎侧新能力时，报告为需求，不要顺手改 |
| R4 | **只改 GUI 层** | 允许改：`astro_gui/`、`stack_page_qt/`、`project_lib_qt/`、`project_model/`、`qt_ui_kit.py`、`启动_GUI.bat`、文档（拆分后原 `*_qt.py` 单文件已变为**同名包**） |
| R5 | **中文日志** | 面向用户的一切日志 / 提示 / 错误原因用中文；代码注释中文，专业术语可保留英文 |
| R6 | **配置兼容** | `config.json` 键名与取值口径**只增不改**，新增键必须对旧配置无害、缺失时回退默认值；非法值不写盘（保留上次有效值） |
| R7 | **不阻塞界面** | 耗时工作放 `QThread` 工作线程，通过信号回主线程；界面线程不得做重活 |
| R8 | **删除可逆** | 文件删除一律走回收站 / 废纸篓接口，禁止 `os.remove` / `shutil.rmtree` 直删用户数据 |
| R9 | **Windows 路径规范** | 代码与文档中的路径用反斜杠风格；日期格式化**禁止在 `strftime()` 格式串写中文**（会 `UnicodeEncodeError`），用 f-string 拼接 |
| R10 | **参数兼容 Tk 版** | 界面取值与内部取值口径与 Tk 版逐项一致（见 `PRD.md` §6.4），不要自创取值 |

---

## 5. 禁区

### 5.1 绝对不能做

| 禁区 | 原因 |
|---|---|
| 修改 / 删除系统关键目录（`C:\Windows`、`C:\Program Files`、`C:\Program Files (x86)`、`C:\ProgramData`、`C:\Users\Default`） | 系统安全 |
| 修改 `astro_image_filter.py` / `astro_stack.py` | 引擎冻结（R3） |
| 修改 `*.bak_*`、`*.a1~a4`、`_srcpkg*`、`dist_*`、`verify_*`、历史 zip / exe 包 | 均为留档，改了会丢失回溯依据 |
| 改动 `config.json` 的键名或删除旧键 | 破坏向后兼容（R6） |
| 用系统默认 `python` 跑 Qt 相关代码 | 无 PySide6，必然失败 |
| 自检时使用真实配置目录 | 会污染用户配置，必须用 `ASTRO_FILTER_CONFIG_DIR` 隔离 |
| 用 `os.remove` / `rm` / `Remove-Item` 删除用户照片 | 必须走回收站（R8） |

### 5.2 需要注意的"半成品"

| 项 | 现状 |
|---|---|
| `启动_GUI.command` / `build_mac.sh` / `macOS 使用说明.md` | 均停留在 v2.1.1 的 **Tk 版**口径（启动 `astro_filter_gui.py`）；Qt 版暂无 macOS 配套脚本。如需在 macOS 上跑 Qt 版，应先确认 PySide6 在该平台可用，再按同结构新增脚本，**不要直接改这两个文件而不改说明** |
| `astro_filter_gui.py` / `stack_page.py` | Tk 旧版，仅保留并存；新功能一律加在 Qt 版 |

---

## 6. 改完之后的交付清单

1. `py_compile` 通过（§3.2）。
2. 离屏自检通过（§3.3），无 Traceback。
3. 版本号已按 R1 同步（可用 §7 的校验命令自查）。
4. 文件头已补修订记录（R2）。
5. 引擎文件无改动（`astro_image_filter.py`、`astro_stack.py` 内容不变）。
6. 文档已同步：`CHANGELOG.md` 追加本次版本条目；影响功能的补 `PRD.md` / `README.md`。

---

## 7. 一致性自查命令

```powershell
cd <ROOT>
Write-Host "== 版本声明 =="
Select-String -Path astro_gui/version.py,stack_page_qt/version.py,project_lib_qt/__init__.py,启动_GUI.bat -Pattern '3\.\d+\.\d+' | Select-Object -First 12
Write-Host "== 引擎版本 =="
Select-String -Path astro_image_filter.py -Pattern 'v2\.\d+|VERSION|__version__' | Select-Object -First 6
Select-String -Path astro_stack.py -Pattern 'v1\.\d+|__version__' | Select-Object -First 6
Write-Host "== 文档落盘 =="
Get-ChildItem PRD.md,AGENTS.md,ARCHITECTURE.md,DEV_GUIDE.md,CHANGELOG.md,GOTCHAS.md | Select-Object Name,Length
```

---

## 8. 文档地图（按需跳转）

| 我想知道… | 读这份 |
|---|---|
| 代码在哪、怎么验证、改码清单（**首读**） | **`PROJECT_MAP.md`** |
| 本轮架构整改改了什么、为什么、怎么回退 | **`REFACTOR_LOG.md`** |
| 产品是什么、有哪些功能、参数默认值、验收标准 | `PRD.md` |
| 我能改什么、版本号规则、禁区、常用命令 | **`AGENTS.md`（本文件）** |
| 模块怎么分层、调用链、线程与多进程模型、config.json 结构 | `ARCHITECTURE.md` |
| 怎么装环境、怎么启动、怎么打包 exe / macOS、日志在哪 | `DEV_GUIDE.md` |
| v2.x → v3.0.49 每个版本改了什么 | `CHANGELOG.md` |
| 别的对话刚改了什么、版本号被谁占了、有哪些待同步项 | **`HANDOFF_LIVE.md`（开工第一份读，收尾必写，见 §9-C9）** |
| 踩过的坑（现象 / 原因 / 解法） | `GOTCHAS.md` |
| 新建文件该放哪、目录分区规则 | **`FILE_LAYOUT.md`**（v3.0.56 起，见 §9-C10） |
| 面向用户的功能说明与 CLI 用法 | `README.md` |

---

## 9. 多 Agent 对话并行协作约定（**2026-10-03 起停用**）

> ⚠️ **停用说明（2026-10-03，用户）**：当前**没有跨对话的需求**，本节整体停用——
> 开工不再读 `HANDOFF_LIVE.md`，收尾不再回写，取版本号前不再双查（**C8 / C9 暂停执行**，
> 相关背景文字保留备查）。仍在生效的只有：C1（先读再改、只做局部 Edit）、
> C2（commit 带 `[UI]`/`[逻辑]`/`[协作]` 前缀）、C4（引擎冻结）、C10（文件分区）。
> 精简后的开发流程：问清需求 → 直接改 → 统一验证一遍 → CHANGELOG + 提交。
>
> （以下为原背景，仅备查）

> 背景：用户可能**同时开多个对话**改同一目录（例如一个只管界面美观，一个管功能逻辑）。
> 两个对话之间**没有直接通信通道**，各自 `.workbuddy/memory` 也**相互隔离**——
> 唯一共享面 = 磁盘上的项目文件夹 + 用户转述。项目已 `git init`（§9.2）提供版本兜底。
>
> **交接板 `HANDOFF_LIVE.md`（项目根目录）** 是本约定的落地载体：开工先读、收尾必写（C9），
> 需要对方知道的共享模块变动写进它的 §3 报备区。**用它取代人工转述**。

### 9.1 冲突规避铁律（C1~C10）

| 编号 | 规矩 | 具体做法 |
|---|---|---|
| **C1** | **先读再改、局部 Edit** | 动手前 `git status` + `git diff` 看别人刚改了什么；然后 **先 Read 出精确片段再小范围替换**，**禁止整篇重写文件**——整篇重写会把对方在你读取之后的改动直接抹掉（2026-10-02 真实发生过：`project_lib_qt.py` 被两个对话同时改，靠双方都是局部 Edit 才没丢东西） |
| **C2** | **一次一主题、改完即 commit** | commit 消息带 `[UI]` / `[逻辑]` 前缀 + 影响文件，让对方 `git log` 一眼看全 |
| **C3** | **发布同步单方执行** | 版本同步（`astro_filter_gui_qt.py` / `stack_page_qt.py` / `启动_GUI.bat` 7 处 / `CHANGELOG.md` / `README.md` / 本文件）**同一时刻只由一方做**；只 bump 自己改的文件的 `__version__` 不算发布，交付时必须写明"待同步" |
| **C4** | **引擎仍冻结** | R3 对**所有对话**有效：`astro_image_filter.py` / `astro_stack.py` 不得改 |
| **C5** | **运行与验证互斥** | 自检/探针一律用 `ASTRO_FILTER_CONFIG_DIR` 隔离配置；不要同时启动两个 GUI 实例抢同一份配置与输出目录。**跑批自检出现的偶发失败先单独复跑再判定**（2026-10-02 出现过 61/65，复跑 80/80，系跑批顺序/配置态造成的假阳性） |
| **C6** | **新文件命名分区、不删别人的护栏** | 自检 `_selftest_<版本>_<主题>.py`、探针 `_probe_<主题>.py`、截图 `_shot_<主题>.png`；只增不改别人写的自检 |
| **C7** | **共享模块改动先报备** | 改 `project_lib_qt.py` / `project_model.py` / `ui_metrics.py` 的**公共签名或数据结构**时，先告诉用户，由用户转述给另一对话 |
| **C8** | **取版本号前双查**（2026-10-02 补） | 定版本号前必须 **`git log --oneline -5` 和 `git status` 各看一次**：对方**未提交的改动也占号**——v3.0.47 就是这么撞过来的（两个对话同时取 3.0.47）。取号下限 = 「最近 5 条 commit 里的最大号」与「工作区已出现但未提交的版本号」取大者，再 +1；定完立刻把 `__version__` 与修订记录写进去并 commit，把号占住 |
| **C10** | **文件分区：临时产物不许进根目录**（2026-10-03 补） | ① **根目录只放**生产源码 `*.py`、协作入口与主文档 `*.md`、护栏自检 `_selftest_<版本>_<主题>.py`、启动脚本与 `requirements.txt`；② **截图一律进 `_shots/`**（一次性取证图，**不入仓**，`.gitignore` 已忽略，历史副本仍在旧 commit 里可回溯）；③ **一次性探针 / 截图脚本一律进 `_dev/`**（`_probe_*.py` / `_shot_*.py` / `_bench_*.py`）——目录内脚本已统一加「父目录入 `sys.path`」两行补丁，**在里面新建脚本必须照抄**，否则 `import project_lib_qt` 会失败；④ **禁止**在根目录新建 `_probe_*` / `_shot_*` / 裸 `*.png`；⑤ 别人写的 `_selftest_*` 护栏**不许删、不许移**（移动会断 `sys.path`，且并行对话可能正在跑它）；⑥ 完整分区表与决策流程见 **`FILE_LAYOUT.md`** |
| **C9** | **交接板必读必写**（2026-10-02 补） | 开工**第一件事**读根目录 `HANDOFF_LIVE.md`（§1 版本号占用 / §2 最近改动 / §3 报备区 / §4 待办），**每轮收尾必回写**：补改动行、更新版本占用；改了 `project_lib_qt.py` / `project_model.py` / `ui_metrics.py` 的公共签名或数据结构就写 §3（C7 的落地方式）。**只追加、不删他人条目**，失效条目移到 §5 归档 |

### 9.2 git 速查（首个 commit：`3f714c2` 初始快照 v3.0.39）

```powershell
cd <ROOT>
git status                      # 谁改了什么（含另一对话的未提交改动）
git diff                        # 看具体差异
git log --oneline -10           # 看双方改动历史（消息带 [UI]/[逻辑] 前缀）
git log --oneline -5; git status  # 取版本号前双查（C8）：对方未提交的改动也占号
cat HANDOFF_LIVE.md          # 开工第一份读（C9）：版本占用 + 最近改动 + 报备 + 待办
cat FILE_LAYOUT.md           # 新建文件放哪（C10）：根目录 / _shots / _dev 分区规则
git add -A; git commit -m "[UI] v3.0.xx 简述"
git restore <file>              # 丢弃该文件未提交改动（谨慎，会连对方的改动一起丢）
```

> ⚠️ 本仓库设了 `core.autocrlf=false`：`启动_GUI.bat` 必须保持 **4585 字节 / 135 处纯 CRLF**
> （v3.0.42 之前是 3996 字节 / 124 处；第 4 段改短轮询后变长，指纹随之更新），
> 严禁被换行符规范化。改版本号用**字节级等长替换**（见 §2.1 表格备注），勿用 `sed -i`。

*（内容由AI生成，仅供参考）*
