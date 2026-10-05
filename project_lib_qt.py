#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AstroImageFilter · 项目库界面（v3.0.11 新增）

① 项目库页：iPod **Cover Flow** 风格的横向翻页浏览（中间大封面 + 两侧透视缩小 +
   倒影 + 翻页动画），下方信息条与工具条；「新建项目」弹悬浮卡片问三件核心信息；
② 项目详情（v3.0.30 单页三段）：头部（返回 / 大号只读项目名 / 拍摄设备名 /
   封面按钮 / 统计）→ 帧组整行 → 处理 | 输出 并排，处理卡内用分割线分
   「堆栈参数 / 器材匹配 / 校准」三段，底部保存 + 一键执行；筛选参数下拉框
   右侧有齿轮入口，点开可自定义三档阈值（v3.0.34）。

数据全部走 `project_model.py`，本文件不含任何算法，只做界面与存储桥接。

修订记录
--------
v3.0.68 2026-10-05  续修滚动条：上一版只统一了「滚动框」，但**自带滚动条的视图**
  漏了——项目库平铺视图（QListWidget）与帧组树（QTreeWidget）用的是 Qt 原生视图，
  它们不归滚动框管，滚动条仍是系统粗条（用户实测报「平铺视图右侧滚动条还是没改
  过来」）。同一个「两种做法」问题，故同样收成一个入口：
  1. 新增 `qt_ui_kit.install_fluent_scrollbars()` 作为**唯一的视图滚动条入口**：
     把原生视图的竖直滚动条换成 Fluent 细条（原生条策略改 AlwaysOff + 浮一根
     SmoothScrollBar 同步 range/value）。**只换竖直**——树有 9 列，窄窗口真需要
     横向滚动，不能被藏掉。本页 `self.tiles`、`self.tree` 建完即调它。
  2. `_selftest_3067_consistency.py` 扩 L 组：建了原生 QListWidget / QTreeWidget /
     QTableWidget 就必须调该入口，否则报红（21 项）。
v3.0.67 2026-10-05  统一滚动条样式：项目页此前用 Qt 原生 QScrollArea（系统粗条 +
  上下箭头按钮），与筛选页 / 堆栈页的 Fluent 细条不一致（用户实测报「项目页滚动
  条样式和另外两页不一样」）。根因是「同一个东西有两个做法」。改法：
  1. 新增 `qt_ui_kit.make_scroll_area()` 作为**全项目唯一的滚动框入口**；本页
     `_scroll()` 改走它（Fluent ScrollArea 自带主题适配，不再调
     make_scroll_theme_aware）。
  2. 新增 `qt_ui_kit.make_message_box()` 作为**唯一的弹窗构造入口**（给需自定义
     按钮 / 加第三按钮的场景用）；本页 5 处裸 `MessageBox(...)` 全部改走
     `self._msgbox(...)`（ProjectLibraryPage 与 ProjectDetailView 各一个转发方法）。
  3. 新增 `_selftest_3067_consistency.py` 静态把关：以后谁再裸写 QScrollArea /
     MessageBox / 自带滚轮实现，一律报红。
v3.0.66 2026-10-05  结构整理（**本文件界面行为零变化**）：把原先在
  astro_filter_gui_qt.py 与 stack_page_qt.py 各写一份的「滚轮转发」与
  「消息弹窗」统一收进 qt_ui_kit.py。本文件本来就没有这两样，本版仅随发布
  同步版本标识（三处 __version__ 必须一致，见 _selftest_version.py）。
v3.0.65 2026-10-05  天区分组门槛做成「每项目可调」（默认 50%）：
  1. 用户问「天区划分是不是固定 50%，能不能每个项目单独改」——查证：不是固定
     数值，「50%」只是「取视场的一半」这一步，半视场由帧头现算；用户口径是
     **默认保持 50%、但每项目可调**，实际拍摄移动范围可能只有 30%。
  2. 帧组卡「原始素材目录」行的**中段留白**新增入口：
     `天区门槛 [50] % 视场 [重新分组]`（用户指定：放帧组附近合理位置）。
     控件 `tol_edit`（objectName `pointingTolEdit`）、按钮 `btnResplitPointing`。
  3. 新增 `_tol_pct()`（读控件，控件未建则回退读项目）与 `_resplit_pointing()`
     （按新门槛只重算坐标聚簇、**不重新读盘**，完成后 InfoBar 报
     「N 个帧组 → M 片天区（门槛：视场 X%）」）。
  4. 扫描完的弹窗 `_check_pointing_split`、`_split_report`、`_split_in_project`、
     `_split_on_disk`、树右键菜单**全部**改用项目门槛（不再固定半视场）。
  5. 进详情页回填 `tol_edit`（没存过显示默认 50）；`collect_to_project` 写回
     `pointing_tol_pct`（保存 / 一键执行时落盘），所以每个项目各记一份。

v3.0.64 2026-10-05  一键执行改按坐标分天区（界面侧文案同步）：
  1. 用户用 C27 实测：「一键自动处理还是按分组堆栈」——属实。分组逻辑改在
     `pipeline_runner.py`（见该文件 v3.0.64 修订记录：按坐标聚簇，不再按帧组）。
  2. 本页只改文案：`_split_in_project` 的 InfoBar 由「现在一键执行会为每片天区
     各出一张成品」改为「一键执行会为每片天区各出一张成品」——一键执行已不依赖
     先点这个按钮（它自己会按坐标算），措辞去掉「现在」以免让人以为必须依赖它。

v3.0.63 2026-10-04  修「按天区重组」按钮点了没反应：
  1. 用户实测 IC 4996：扫完弹窗提示有 2 片天区，点「按天区重组」毫无反应。
     根因是 `_check_pointing_split` 里多写了一句 `box.yesButton.clicked.disconnect()`
     —— qfluentwidgets 的 MessageBox 靠 yesButton 的 clicked 连到 accept()，断开后
     点按钮**不关窗、exec() 不返回**（看着像没反应）；而点「暂不处理」/× 关闭时
     exec() 返回 0，`if ok` 为假，于是两条路都不触发重组。
     改为与「删除项目」一致的 `if box.exec(): self._split_in_project()`（不再断信号）。
  2. 顺手修 `_split_on_disk` 里重复的 `if not box.exec(): return`（连写两遍，
     多弹一次窗）。

v3.0.62 2026-10-04  按天区重组成 N 大组 + 一键执行按帧组分别处理（拆分后两片各出
  一张成品）：
  1. 用户追问「拆分后一键自动怎么走」+「为什么是 29 组不是 2 大组」—— 两处都补：
     a) `pipeline_runner.stackable_groups` + `run()` 多组分支：一键执行改为**逐组
        筛/对齐/堆栈各出一张成品**，成品名带 `_g<N>`；单组 / 未扫描仍走整目录；
     b) `pm.split_sessions_by_pointing` 由「逐组内部分裂」改为**跨组全量重组** ——
        同一片天区的帧合成一个大组（IC 4996：15 组 849 帧 → 2 组 464+385）；
  2. 弹窗按钮「在项目里拆分」→「**按天区重组**」，提示语改「N 组 → M 片天区」；
     `_split_in_project` 的 InfoBar 同步改文案，并去掉已失效的「拆出 N 个新分组」算法；
  3. 跨文件夹的组：`dir` 显示「xx 等 N 个文件夹」（不做相对化），右键「打开文件夹」
     改用新字段 `open_dir`（第一个真实文件夹）。
  4. 本页其余无逻辑改动（主要落在 pipeline_runner.py / project_model.py）。

v3.0.61 2026-10-04  帧组混了多个拍摄指向：扫描时显进度 + 扫完提醒 + 按坐标拆分：
  1. 用户报「同一帧组里其实是两片天区（同名字、同 OBJECT、只坐标差 2°），分不开」。
     数据层加指向检测（见 project_model v3.0.61 注释），界面本轮接上：
  2. **扫描不再静默**：`scan_frames` 加 `on_progress(n,name)` 回调、`_ScanWorker`
     加 `progress` 信号；「扫描」按钮右边加进度条 `scan_bar` + `scan_hint`
     （「扫描中…」→「已读 N 帧」），`_scan_begin` / `_scan_end` 控制显隐；
  3. **扫完提醒**：`_on_scan_done` 尾部 `QTimer.singleShot(300, _check_pointing_split)`
     —— 遍历帧组，凡 `detect_pointing_split` 报多片天区就弹 MessageBox，
     逐组列「帧数 → 几片 / 每片帧数 / 最大位移占视场百分比 / 视场按帧头还是默认」；
  4. **两个拆分方案**：弹窗「在项目里拆分」→ `_split_in_project()`（不动硬盘）；
     帧组树右键「按坐标拆分到文件夹（N 片天区）」→ `_split_on_disk()`
     （**仅**多指向组才出现该菜单，移动前二次确认）。拆分后重刷统计与继承摘要；
  5. 进度条按 v3.0.30 铁律写死深色（槽 #3a3a3a / 进度 #60cdff），不走
     isDarkTheme 分支，也不覆盖 qfluentwidgets 的其它控件样式。

v3.0.57 2026-10-03  新建项目默认「不分段」+ 暗平自动判断 + 校准段折叠：
  1. **默认分段策略改「不分段：全部帧一起叠加」**：详情页下拉默认值与回填兜底
     都由 SEG_TEXTS[0] 改 SEG_TEXTS[-1]（数据层默认值同步改，见 project_model）；
  2. **「使用暗平」按帧组自动判断**：新增 `_apply_auto_flat_dark()`（调数据层
     pm.auto_use_flat_dark），只在**新建项目首次扫描后**跑一次——`load_project(
     auto_scan=True)` 置位 `self._auto_calib`，`_on_scan_done()` 里消费并立即清位；
     已建项目不置位，用户手工设过的值不会被改；同时写控件与 proj，保证「不保存
     就返回」与「立刻保存」两条路一致；
  3. **校准段默认折叠**：新增 `_FoldBox` / `_FoldHeader`（点标题行展开 / 收起，
     默认收起）。内容区是**与外层同构**的 QGridLayout（同列数 / 列宽 / 列距、
     零内边距），展开后标签右缘 / 控件左缘仍与外层各行同一条竖线——另起一个带
     内边距的子容器会把整块右移，正是 v3.0.32 修掉的老毛病。标题行 objectName
     沿用 formSection（既有排版护栏按它数「处理卡三段」），收起时右侧给
     「暗平 开 / 关」摘要，自动判断的结果**折叠状态下也看得见**。

v3.0.56 2026-10-03  点击侧卡按距离翻到中间 + 单击不再打开详情：
  1. 动画时长**按距离给**：新增 `ANIM_DUR_NEAR`(0.15) / `ANIM_DUR_FAR`(0.34)。
     点击紧邻卡（环形距离 |d|<=1）用 0.15s——0.34s 太拖、不跟手；远处卡
     （|d|>=2）仍用 0.34s，翻快了等于瞬移、看不清过程。滚轮 / 方向键 /
     点空白区翻的是相邻一页，同样走 NEAR；
  2. `set_current_index()` 新增可选参数 `dur`（None = 用 ANIM_DUR_FAR），
     向后兼容，旧调用点无需改；
  3. 单击**只负责翻页**：命中中卡时不再 `itemActivated`（已在中间，什么都不做），
     打开详情改为**双击**（`mouseDoubleClickEvent` 成为唯一入口）——翻页时鼠标
     常正好落在中卡上，单击进详情太容易误触；
  4. 无动画切换分支（`animate=False`）补上 `_refresh_hover()`：双击会瞬时换人，
     不重算 hover 会让淡蓝框串位（v3.0.55 引入的连带点）。

v3.0.55 2026-10-03  淡蓝框只在鼠标悬停时显形（用户「滚动时中间项目四周会冒出淡蓝框」）：
  1. 根因就是 paintEvent 里的一行：`hot = (i == self._hover) or (ad < 0.5 and
     self._timer.isActive())` —— 第二项的 `_timer` 是翻页动画的 16ms 定时器，
     滚动 / 翻页的 0.34s 里恒为真，中心卡于是整段动画无条件画 accent 淡蓝边，
     与鼠标在哪儿无关（v3.0.46 注释写「悬停或动画中」，后者架空前者）；
  2. 去掉该条件 → `hot = (i == self._hover) and not self._timer.isActive()`：
     动画期间一律不画，停下才按鼠标位置画；
  3. 附带修「串位」：`_hover` 存索引不存 id，鼠标不动只滚滚轮时 mouseMoveEvent
     不触发，老索引翻页后落到别的卡上。新增 `_refresh_hover()`（用 QCursor 真实
     坐标重新 hit_test），`_tick` 的动画结束分支调一次；
  4. 侧卡悬停仍显形（保留「这张可点」的反馈），不限制只中卡。

v3.0.54 2026-10-03  封面清晰度（用户「分辨率很低」）：
  1. **主因是尺寸不是压缩**：落盘与缓存的目标尺寸一直写死 240×320，而那只是
     **布局基准**——v3.0.44 起中心卡按 `k=min(2.0, h/560)` 放大，4K 全屏实际要
     480×640，240×320 等于放大 2 倍。实测锐度：240×320 放大后 4.6 / 360×480 35.6 /
     480×640 223.3。只提 JPG 质量救不回来；
  2. 新增 `COVER_SRC_W/H`(=480×640)：图源 / 缓存目标尺寸，与布局基准 `COVER_W/H`
     **分离**（后者是卡间距 / 透视焦距 / minHeight 的基准，绝不能动）；
     `cover_pixmap_cached` / `cover_request` / worker 三处统一改用它——
     **三者必须用同一尺寸**，否则缓存永不命中、每帧重复入队；
  3. `COVER_FILE_QUALITY` 85 → 92（星空图暗部噪点 + 细星点的块效应）；
  4. `_COVER_CACHE_MAX` 64 → 32（480×640 的 QPixmap 约 1.2MB/张，32 张约 39MB）；
  5. 旧封面自动重建：`pm.cover_file_valid()` 增加尺寸校验（纯 Python 读 JPEG SOF 头，
     数据层不依赖 Qt），不足 480×640 即判失效；库页首次 refresh 时扫一遍补建。

v3.0.53 2026-10-03  封面加载顺序改为「从中间焦点往两边」：
  1. 现象：启动后封面缓慢加载，且是**从两侧往中间**填，焦点项目最后才出来；
  2. 根因：`_COVER_QUEUE` 是 FIFO，而入队顺序 = 绘制顺序 = 「远的先画」
     （`_layout_rects()` 按 |d| 降序），于是两端的先入队、先生成；
  3. 改法：新增 `_cover_pick()`——worker 每次取任务时按「与当前焦点的**环形**
     距离」挑最近的（距离在取任务时现算，翻页后新焦点附近自动插队，
     不必回头重排队列）；同距离按入队顺序（新增 `_COVER_SEQ`）；
  4. 队列元素由 (key, proj) 改为 (seq, key, proj)；无可用视图时退回先到先得。

v3.0.52 2026-10-03  库页焦点与选中修正（用户报两条）：
  1. 进入项目详情再返回，焦点跑掉——根因是返回时 `refresh()` 按**索引**恢复，
     而默认排序是 modified 降序，详情页里一保存项目就排到列表最前，索引指向的
     已经不是刚进去那个。改为 `open_detail` 记项目 id、`_leave_detail` 按 id 定位；
  2. 平铺模式下点「删除」删错项目——根因是平铺选中从不同步给封面流，
     而 `delete_project` 读的是 `flow.current_project()`。改为新增统一出口
     `_selected_index()` / `_selected_project()`，平铺选中即同步（双向），
     删除 / 复制 / 在筛选页打开 / 在堆栈页打开 / 信息条全部改走该出口；
  3. 附带：`_build_tiles()` 重建后恢复选中行（旧版 clear() 后焦点掉回第一个）。

v3.0.51 2026-10-02  移除「指定段号」策略与「段号」参数（用户点名删除）：
  1. 处理卡「堆栈参数」段：删掉「段号」SpinBox，该行只留「分段策略」——
     FormGrid 的末字段会自动横跨整卡宽度，无需补位；
  2. 载入项目时不再回填 `seg_no`，保存时不再写 `pr["seg_no"]`；
  3. 下拉选项随 `pm.SEG_TEXTS` 自动变为三项；旧项目选过「指定段号」的，
     由数据层 `normalize_project()` 自动回退为「只堆最大段（推荐）」。

v3.0.49 2026-10-02  封面缩略图**落盘 + 绑定项目**（用户六条需求，AskUserQuestion 定案：
  配置目录 project_covers / 文件名=项目名(清洗非法字符,重名加序号) / JPG 240×320 q85 /
  新建+换封面+旧项目补齐）：
  1. 触发与收敛：三种来源（手动选择封面 / 自定义封面 / 系统自动匹配）统一走
     `build_cover_file()`——按优先级取源（**自定义 > 成片导出 > 堆栈成品 > 默认**，
     数据层 auto_cover 的「手动指定」由末位提到首位），产出一份 240×320 的 JPG
     写进 `<配置目录>/project_covers/`，路径写回项目记录 `cover_file`（配套
     `cover_origin` / `cover_error`）。
  2. 性能：位图源走 `_read_image_scaled()`——`QImageReader.setScaledSize` 让解码器
     在解码阶段就降采样，**不再先整解 45MB 再缩**；FITS 源只取**一张**（`_fits_image`），
     绝不遍历 / 合成全部帧。生成只在后台 `_CoverFileWorker`（单线程 + 按项目 id
     去重）里做一次，之后显示直接读十几 KB 的缩略图。
  3. 落库保证：源缺失 / 源读不出来 → 画程序化星空占位**也落盘**（origin=默认封面），
     项目名非法字符清洗、重名加 `_2` 序号，目录不可写才把 `cover_file` 留空并把
     原因写进 `cover_error`——**绝不抛异常打断新建流程**。

v3.0.50 2026-10-02  库首页信息行四项改造 + 底部 GPU 条整条隐藏（用户逐条点名）：
  1. 开头改「**项目名称**（天体分类）」，分类**自动判断**：新增 `_sky_type()`，
     按 项目名 → 目标名 走 `cat.lookup_object()` 星表反查（M/NGC/IC 与常见中文
     别名都带类型），查不到退回手填 target.type，再无才显示「未分类」。
     旧版是「目标：××（手填类型）」，而手填项常年为空，于是永远挂着「—」。
  2. 状态改「**已堆栈 / 未堆栈**」，依据是**堆栈结果信息文件**
     `{输出目录}/stack_result.json`（v3.0.50 新增，见 project_model 同名小节）——
     一键自动处理成功时由 pipeline_runner 落盘。旧版显示手填的「进行中」，
     跟实际有没有跑过处理毫无关系。
  3. 「总积分」改名「**素材累计时间**」，并并列「**堆栈累计时间**」：后者是参与
     堆栈的帧曝光总和（结果文件 stack_seconds），未堆栈时 0.00 h。
  4. 帧组里出现上次堆栈之后的新亮帧 → 末尾追加「**有新素材 N 帧**」
     （pm.new_material_frames：只比对路径集合、不碰磁盘；没堆栈过、或帧组没
     扫过没有逐帧清单时，无从对比就不提示，避免新项目一进来就挂个莫名的红点）。
  5. 底部「系统 GPU 状态」卡片整条 `hide()`（用户要求）。卡片对象与
     `_detect_gpu()` 入口都保留，需要时删掉 hide() 即可恢复；隐藏期间不再探测，
     省一次 OpenCV CUDA/OpenCL 枚举。

v3.0.48 2026-10-02  帧组表头列间浅灰竖线（用户截图标注「表头列与列之间用浅灰色
  线隔开」）：`QHeaderView::section` 增加 `border-right:1px solid #4e4e4e`
  ——比表头底色 #343434 亮一档、比文字 #cfcfcf 暗，只碰表头行不动数据行
  （数据行的列分隔仍靠默认留白，避免整表加线后过碎）。

v3.0.47 2026-10-02  新建项目：输出 / 过程目录默认取**原始素材目录**（用户：“项目详情页
  输出卡里的输出目录、过程目录都使用原始素材目录的位置”）：
  1. NewProjectDialog 收下素材目录后，new_project() 顺手把 output.dir 与
     output.process_dir 一并写成这个目录——新建完进详情页，两个框直接有值。
     此前二者留空，由引擎按「帧组首个亮帧所在文件夹」兜底，那个目录常常是素材
     目录下的 light 子目录，跟用户以为的素材目录并不是同一个。
  2. 只在**新建时**写一次：界面上仍然随便改、随便清空，打开详情页不回填，
     旧项目不受影响（留空的旧语义也照旧保留）。
v3.0.46 2026-10-02  中卡高亮边改「悬停才显形 + 淡细边」（用户：「正中间最大的
  封面外面一圈蓝色的外框太突兀了」）：
  1. 中卡常驻的 3px #60cdff 硬描边去掉——平时不描边（焦点靠尺寸 + 无暗化表达），
     仅在**悬停该卡**或**翻转动画进行中**才显形，且降为 1.5px、accent alpha 90
     （约 35% 不透明度）的淡细边；侧卡仍是中性 1px 细边不变。
  2. 修 hover 死字段：`_hover` 此前只在 __init__ 与 leaveEvent 里被写过，
     没有 mouseMoveEvent 更新 —— 补上移动跟踪（含手型光标），否则「悬停显形」
     永远触发不了。

v3.0.44 2026-10-02  封面流整块随视图高度等比缩放（用户最大化截图：「flow 封面有点
  小了，改成同界面比例里放大」）：
  1. 新增 `_k()`：`clamp(视图高/560, 1.0, 2.0)`——560 为默认/探针高度，k=1.0 时
     与 v3.0.40~42 逐像素一致（自检断言不受影响）；本机最大化视图高约 693 →
     k≈1.24，中卡 320→397px。
  2. 应用点：卡带尺寸 W/H、`_block_top`/`_floor_y`/`_title_y`（地面线/标题带
     跟随）、透视焦距、`_gap` 的边界与预算边距、倒影上限 `REFLECT_DRAW×k`、
     标题/统计字号（封顶 1.35 倍，字不比卡涨得快）。
  3. 版本号勘误：上一对话的「封面后台生成」修订记录原标 v3.0.42 与本对话已
     提交的 3.0.42 撞号——其代码已随 7d87ec4 入仓，记录改标 **v3.0.43**。

v3.0.43 2026-10-02  封面改为**后台生成**，冷启动首屏不再干等（用户：「双击 bat 后
                    主界面为什么要等 10 秒，且出现时一开始是全白的」）：
  1. 实测归因（探针 `_probe_boot.py` / `_probe_boot2.py` / `_probe_boot3.py`）：
     进程→内容可见约 **9.0 s**，其中 import 0.7 s + `MainWindow()` 构造 2.2 s +
     show 之后 **5.9 s**；而 5.9 s 里 **5.7 s 属于 ProjectLibraryPage 的 show**
     （另两页各 36 ms）。根因：25 张封面冷生成实测 **7842 ms**，其中 99.8% 是
     「解码大图 + 缩放」（源 15~45 MB 级），`pm.auto_cover()` 找路径只占 12 ms；
     而这段活全在 `paintEvent` 里同步做，于是窗口框架先出来、干等 6 秒才有内容。
  2. 绘制路径**不再触发同步解码**：`paintEvent` 改走 `cover_pixmap_cached()`
     （只查缓存），未命中就画 `cover_placeholder()` 占位块并 `cover_request()`
     入队，后台线程生成完 `update()` 回来重画。占位块是真实 QPixmap，
     所以 `pix.rect()` / `width()` / `drawPixmap` 等下游代码一行未改。
  3. **两条硬约束**：① QPixmap 是屏幕相关资源、只能在 GUI 线程创建 → 线程里
     产出 QImage（新增 `_cover_image_uncached` / `_fits_image`），回主线程再
     `QPixmap.fromImage` 写 `_COVER_CACHE`；② **一个线程顺序跑完**而非 N 张并发
     ——磁盘 / CPU 密集，并发只互相抢 IO，总量不变却更卡。
  4. `_fill_crop` 只用到 isNull / scaled / width / height / copy，QImage 与
     QPixmap 同名同义，可直接喂 QImage，不必另写一份。
  5. 效果：`showMaximized()` 阻塞 **6138 ms → 291 ms**，进程→首帧 **9.0 s → 4.2 s**。
     平铺视图 `_build_tiles` 未改（共享同一份缓存，且只在切到平铺时才建）。
v3.0.40 2026-10-02  封面流按**经典 Cover Flow** 重做侧卡（用户：「按经典的 flow 做，
                    侧卡的透视方向你原来也是反的」）：
  1. **透视方向翻转**（v3.0.36 是反的）：旧版朝中缝那条边离观察者更近 → 被透视
     放大成 330px，**比中卡 320px 还高** → 上下轮廓呈锯齿、中卡被两侧顶穿。
     经典 Cover Flow 是**外侧边离观察者更近、朝中缝的边转向纵深变矮**，
     侧卡永远顶不穿中卡。改 `_persp_quad` 的 `dirn` 符号即可。
  2. **透视钳制 k = min(1, F/(F+z))**：只缩不放，从数学上保证任何一边都不高过中卡。
  3. **倾角 60°→68°**（`max_tilt` 1.05→1.19）：侧卡更侧立、投影更窄，接近实机薄片感。
  4. **底缘共地线**：新增 `_block_top/_floor_y/_title_y`——所有卡的最低下角落在
     同一条地面线上（旧版按 cy 垂直居中，各卡底缘各走各的，倒影像悬空的脏块）。
  5. **统一标题带**：标题脱离卡片自身梯形，全排共用 `_title_y()` 一条基线；
     中卡全亮 + 统计，侧卡淡显（≥35%）。
  6. **倒影收敛**：高度 90→60px（`REFLECT_DRAW`）、占比 40%→35%、6 段→3 段且
     衰减更快（0.22-0.035k → 0.20-0.06k）、只画中卡与紧邻（ad<1.5，原 2.2）
     ——旧版宽窗下侧卡倒影连成一片暗 smear。
  7. **侧卡暗化加强**：alpha_max 65/40 → 115/90（深/浅色底），侧卡退成「暗斜板」，
     注意力锁在中卡；间距收紧 0.62→0.55、步进 0.6→0.5（侧卡变窄后排得更密）。
  注：本版只 bump 本文件 `__version__`，发布同步（gui / stack / bat / CHANGELOG /
     README / AGENTS）按 §9-C3 交由另一对话统一执行。

v3.0.39 2026-10-02  自动带出的名字剥掉**下划线后缀**（用户：「文件夹名称后面跟的后缀
                    比如 _sub 就不要填入项目名称里去了；设备名读取到之后可能有下划线
                    后缀，也舍弃掉，只要保留设备名称」）：
  1. 项目名 ← `pm.strip_name_suffix(文件夹名)`：只剥**已知后缀**（`NAME_SUFFIXES`，
     帧类型 / 处理状态那一类：sub/light/dark/flat/bias/stack/master/aligned …），
     大小写不敏感，**只剥最后一段**。所以 `M42_sub` → `M42`，而多段名
     `M42_窄带_SHO`、滤镜名 `M42_Ha` 都不会被误砍。
  2. 设备名由 `pm.probe_device_name` 内部清洗（strip_short=True）：白名单之外
     再剥**纯数字**与**≤3 个 ASCII 字母**的短段（`S50_001` → `S50`），但**排除
     Title case**（Pro / Max / Mini 是型号词不是后缀，`ASI2600MM_Pro` 完整保留），
     且限定 ASCII——中文尾段不被误剥。
  3. 护栏 `_selftest_3038_newproj.py` 由 35 项增到 **52 项**：新增 1b 节 15 条
     后缀清洗断言 +「文件夹名 M42_sub → 项目名 M42」端到端一条。
v3.0.38 2026-10-02  新建项目卡片：素材位置提到首行 + 自动带出项目名与设备名
                    （用户：「素材存放位置那一行改到最上面；选好之后自动用文件夹
                    名设项目名；自动查素材 FITS 头里的设备型号填设备名，设备型号
                    取消必填」）：
  1. NewProjectDialog 三行顺序改为 **素材存放位置 → 项目名称 → 拍摄设备名称**；
     光标初始落在素材位置（第一行），不再落在项目名。
  2. 新增 `_apply_dir(d)`：项目名取 `os.path.basename`（文件夹名）；设备名走
     `pm.probe_device_name(d)`。两条路径都会触发——点「选目录」按钮，以及
     手敲 / 粘贴路径后的 `editingFinished`（非有效目录不探，避免误触发）。
  3. **不覆盖手填**：用 `_auto_name` / `_auto_dev` 记住上次自动填的值，只有格子
     为空或内容仍等于上次自动值时才改写；用户手动改过，换目录也不再动它。
     这是用户明确选定的策略（另一选项是每次都覆盖，会冲掉已有输入）。
  4. **拍摄设备名称取消必填**：标签去掉 `*`，placeholder 改「…（可留空）」，
     `_accept()` 删掉该字段的必填校验；探不到型号就留空，页头显示空串。
  5. 数据层 project_model 新增 `find_first_fits(root)`（递归找第一个 FITS，
     遍历顺序稳定便于复现，带 50000 条上限防指到磁盘根目录时卡死）与
     `probe_device_name(root)`（INSTRUME→TELESCOP→CAMERA 取第一个非空，
     只读头块不读像素），复用已有的 `read_fits_cards` / `_hdr_str`。
  6. 新增 `_selftest_3038_newproj.py`（35/35）：数据层（递归命中 / 无型号不硬凑
     / 坏头不炸）、结构（栅格第 0 行确是素材位置、设备标签无星号）、自动带出
     （手填不被覆盖、手敲路径也触发）、端到端（设备留空仍可创建、页头空串）。
v3.0.37 2026-10-02  三档筛选参数补上**拉线判据**（用户：「拉线形状比、小星点拉线
                    形状比、拉线占比上限，这三个参数都要」）：
  1. 数据层 project_model：三档字典与 SCREEN_PARAM_SPECS 各加
     elong（拉线检出总开关）/ elongated_ratio / small_elongated_ratio /
     max_elongated_ratio 四项；内置默认 严格 1.8/1.4/0.02、
     适中 2.2/1.6/0.05（＝引擎基准值，老用户行为不变）、粗略 2.8/2.0/0.12，
     elong 开关严格/适中开、粗略关（与既有 trail 的档位语义一致）。
  2. **filter_params_for_project 的覆盖循环同步加了这三项并映射
     enable_elong** —— v3.0.34 的教训：只填进预设、不进覆盖清单 = 白改
     （引擎一直吃 base_filter_params() 里的 2.2/1.6/0.05）。
  3. max_elongated_ratio 留空 = 不判占比：引擎该判据没有独立开关，而占比
     n_elongated/n_stars 数学上不可能 > 1.0，用 1.0 当哨兵值即可永不触发。
  4. 弹框新增联动：某档「拉线检出」关掉 → **该档**三个拉线参数格隐藏
     （_sync_elong）。隐藏的是**格子**不是整行，行在栅格里的位置保留，
     三列不会错位；格内旧值不清空，再打开还在。
  5. _switches 由 {档位: 开关} 改为 {(键, 档位): 开关}——现在有两行开关
     （拉线检出 + 轨迹检出），只按档位索引会互相覆盖。
  6. 隐藏格不参与必填校验：_collect() 对隐藏格只收「本来就合法」的值，
     空值 / 非法值忽略，不会因为看不见而误报「不能留空」。
  7. 护栏 _selftest_3034 由 65 项增到 **80 项**：新增内置默认拉线值、
     端到端透传（3.3 / 2.7 / 留空→1.0）、开关显隐联动、旧值不丢四组。
  8. 坑：判断「格子被隐藏」要用 **isHidden()** 而不是 isVisible()——
     前者只认「被显式隐藏」，后者在弹框还没 show 时恒为 False，
     离屏自检会把全部格子误判成隐藏（_collect 直接 KeyError）。

v3.0.42 2026-10-02  封面流铺满优先（用户最大化截图第三次反馈「两边留白太多」）：
  1. v3.0.41 的 `_gap()` 用旧基准封顶，项目 ≤9 个时行宽只有 64~69%——防过散
     的封顶压过了铺满宽度的需求。本版反转优先级：gap 直接取宽度预算反解值
     （最远可见卡中心贴到 R=窗宽/2-0.35·COVER_W），仅保留防夸张上限
     1.2×COVER_W 与防挤下限 0.30×COVER_W；`_spread()` 随之成为死代码，删除。
  2. 实测（n=9）：1080px 行宽 69%→95%、1900px 64%→84%；n=15 维持 89%/94%。
     自检 `_selftest_3036` 扩到 22 项（新增 n=9 铺满护栏）。
  3. 另：用户截图中的长倒影再次确认为**旧进程**（v3.0.40 修复需重启 GUI）。

v3.0.41 2026-10-02  封面流标题重设计 + 间距随项目数收紧（用户截图反馈三项）：
  1. **倒影**：用户截图中的 ~250px 长影实为**旧进程**——v3.0.40 的幽灵影修复
     需重启 GUI 才生效（Python 启动时加载代码），本版不改倒影代码，经真机渲染
     复核当前即为 60px 短影 + 3 段快渐隐 + 只画中卡与紧邻。
  2. **标题**：「现代极简细字」（用户从三案中选定）——去粗体；中卡 12pt +
     2px 字距（`QFont.setLetterSpacing`）；统计行改全大写 + 1.5px 字距的
     「标注」风格，不透明度 0.75→0.48（主次拉开）；侧卡标题细字、不透明度
     上限 0.6→0.55 且下限 0.35→0.30 随距离衰减更快。
  3. **间距随项目数收紧 + 多露卡**（回答用户「项目多了间距会不会缩小」——
     旧版不会，间距只随窗口宽度，且可见范围固定 4.2 环、一排最多 9 张）：
     新增 `_density()`（≥9 张起按 9/n 收紧间距，下限 0.6）与 `_max_ad()`
     （可见环数 4.2 → 至多 6.0，随 n 线性放宽）——项目越多排得越密、露出
     越多，呈经典 Cover Flow 的「密排走廊」；≤9 张观感不变。

v3.0.36 2026-10-02  封面流侧卡真 3D 透视 + 宽度自适应铺开（用户选定 B 款并要求
  「宽度改成和整个 GUI 界面差不多宽」）：
  1. 侧卡画法从「宽 × cos 倾角的平面横向压缩（仍是矩形，四角 90°，高度恒定）」
     升级为 iPod Cover Flow 同款**真 3D 透视**：新增 `_persp_quad` —— 绕竖轴
     旋转 + 透视除法（焦距 = COVER_W×2.4，`_probe_flow3d.py` 探针实测最接近
     实机观感），侧卡变为**梯形**：朝中缝那条边更高、外侧边更矮、上下边倾斜。
     绘制改走 `QTransform.quadToQuad` 整图投影（中心卡 quad 即矩形，同一通路）；
     受光暗化渐变改在**变换空间**内贴卡片面画，随梯形一起透视；边框沿梯形
     四边描（中心卡仍为圆角矩形）。
  2. 命中测试 `_hit_test` 从矩形包含改为四点多边形 `containsPoint`——梯形
     区域（含旧矩形外的高内边）点得准，旧矩形外角不再误触。
  3. 倒影 `_draw_reflection` 改为透视倒影：倒影上缘 = 卡片下缘（随梯形倾斜），
     每侧向下延伸该侧边高的 40%（封顶 REFLECT_H），仍 6 段渐隐。
  4. 宽度自适应 `_spread()`：`_x_for_delta` 的间距乘
     `min(1.9, max(1.0, width/1100))`——窗口越宽铺得越开，最大化后一排封面
     铺满整窗宽，不再两边大片留白；≤1100px 维持原观感。

v3.0.35 2026-10-02  封面按原图比例填满（用户反馈「封面填充的图片比例被拉伸了」）：
  1. 根因：`_cover_pixmap_uncached` / `_fits_pixmap` 只做了
     `QPixmap.scaled(w, h, Qt.KeepAspectRatioByExpanding)` —— 这步得到的其实是
     **一张比封面框更大**的图（3:2 横图会缩成 480×320），而 paintEvent 里是
     `drawPixmap(rect, pix, QRectF(pix.rect()))`，把**整张图**塞进 240×320 的框。
     于是「保持比例」白做了，任何与封面框 3:4(0.75) 不同的原图都被按框的比例
     **再拉伸一次**。实测（真机渲染，源图内画正圆）：900×600(1.50) 的圆被画成
     107×215，宽高比 0.498 —— 正好是 0.75 / 1.50 = 0.5 倍横向压缩。
     真实项目库里 6 个封面：5 个是 2160×3840(0.5625)、M31 是 3490×1807(1.93)，
     没有一个等于 0.75，即**每一张封面都是变形的**（M31 横向被压掉 61%）。
  2. 修法：新增 `_fill_crop(pix, w, h)` —— 先按短边放大到刚好盖住目标框，再
     从中**居中裁切**出 w×h（等价 CSS `object-fit: cover`）。产出恒为 w×h，
     绘制端一行未改。封面流侧封的横向压缩（`wscale = cos 倾角`）是透视本体，
     不受影响 —— 侧封框的 0.374 正是 3:4 卡片绕竖轴转 60° 的投影。
  3. 平铺视图（`_build_tiles` 用同一张图做 QIcon）同步受益，两面封面比例一致。
  4. 新增探针 _probe_cover_fit.py（造已知比例的测试图 → 量正圆是否还圆）、
     _probe_cover_ba.py（用真实项目库渲染封面流的改前/改后对比）。
  5. 新增 _selftest_3035_coverfit.py（12/12）：断言 `cover_pixmap` 产出恒等于
     请求尺寸、且与请求比例一致；真渲染量正圆宽高比。
v3.0.34 2026-10-02  三档筛选参数可自定义（用户要求：下拉框后加灰色齿轮入口）：
  1. 处理卡「筛选参数」下拉框右侧加一个**灰色齿轮**图标按钮（28×28，取固定的
     次级灰 #9a9a9a，而非按主题自动取色的 FluentIconBase —— 否则 hover / 切换
     主题会把图标重新染回主色）。点击弹出 ScreenPresetDialog。
  2. 新增 `ScreenPresetDialog(MaskDialogBase)`：卡片宽 780，遮罩 + 居中 + 淡入
     与「新建项目」同一套皮肤；卡内把**严格 / 适中 / 粗略三档并排成三列**
     （左一列参数名，沿用识别页 PARAM_GROUPS 的措辞），8 行参数 + 底部
     `恢复默认｜取消｜保存`。行内布局用 _BtnRow(下拉框 + 齿轮)，于是齿轮右缘
     落在列右缘上（下拉框相应短 32px，与「已用滤镜」行同构）。
  3. 语义：**只有「FWHM 上限」允许留空**（＝关闭上限判据 → None，与内置「粗略」
     档一致）；其余 7 项留空＝校验失败。校验失败在卡内红字**点名档位 + 参数**
     且不关框；「恢复默认」只填回内置值、不落盘，仍需点保存。
  4. 24 个格子统一 LineEdit + 校验器（整数用 QIntValidator，其余 QDoubleValidator），
     数字右对齐；布尔项「轨迹检出」用开关（沿用 v3.0.32 的三处文本清空规则）。
  5. 数据层见 project_model.py：SCREEN_PRESETS 降级为**内置默认**，用户改动只落
     「与默认不同的项」到 config_dir()/screen_presets.json；screen_params() 合并生效，
     于是 filter_params_for_project 与流水线**一行未改**即自动读到自定义值。
  6. 下拉框 tooltip 改为**动态**：随档位切换显示该档当前生效的阈值摘要，并标注
     「已自定义」；齿轮 tooltip 列出被改过的档位。
  7. 新增 _selftest_3034_presets.py（收尾后 65/65）：数据层 / 只存差异 / 坏数据收敛 /
     交叉校验 / 端到端 / 弹框结构 / 入口与像素七节；同时给 _selftest_3022_pipeline.py
     补上配置目录隔离（它断言的是内置默认值，用户一改就假失败）。
  8. 注意 `ui_metrics.SW_W` 与 3027 的断言数：v3.0.32 的 FormGrid.param() 重写使
     「一行两字段等宽」多识别出一组，3027 由 33 项增至 34 项（非本次改动引入）。
  9. 收尾补修（真机截图发现）：参数名列宽 LABEL_W 148 → **176**。148 是按「最长名
     ＝『轨迹显著占比下限』」估的，实测最长的是「FWHM 上限 (px)」/「FWHM 下限 (px)」
     （半角括号 + 空格），真机字体下各占 **168px**；而右对齐的定宽 QLabel 装不下时
     从**左侧**裁字 —— 真机 8× 特写下「FWHM 上限 (px)（可留空）」显示成
     「M 上限 (px)（可留空）」。176 = 22×8 落在 8pt 主格上，留 8px 呼吸位；
     列宽合计 176+12+3×150 = 638，卡片可用宽 740，余量充足。同时把「（可留空）」
     后缀从标签挪到该格输入框的 placeholder（「留空＝不判」），更靠近操作点。
     护栏补 3 条：标签宽度不超 LABEL_W（逐项按 fontMetrics 核对，62 → 65 项）。
v3.0.33 2026-10-02  开关宽度收回 44px（用户反馈「胶囊右边被切掉」）：
  1. qfluentwidgets 的 SwitchButton 内部 Indicator 是**硬编码 setFixedSize(42, 22)**，
     另有 hBox 左边距 2px —— 控件至少需要 44px 宽才装得下。v3.0.29 为凑 8pt 整格
     改成 40×24，右侧被裁 4px：胶囊右端**圆角被切平**、开启态圆点右边距从设计值
     4px 压到 1px（贴边）。FormGrid._fit 改用 ui_metrics.SW_W(44)。
     实测（深色·8× 特写）：胶囊 38 → 41（含 1px 描边 = 完整 42），圆点右边距 1 → 4。
  2. ui_metrics 新增尺寸令牌 SW_W(44) / SW_H，并写明为何不是 40：尺寸层只需落在
     4pt 网格（is_aligned），不必凑 8pt 主格；44 = 4×11 合规，且是控件的**最小
     完整宽度**这个硬约束，强行凑整格的代价是切掉控件本体。
  3. 新增 _selftest_3033_fixes.py（10/10）：令牌层 / 布局层（宽度 >= indicator
     宽 + 左边距，本质条件）/ 像素层（真渲染量胶囊宽与圆点右边距）三层护栏。
     像素层断言必须设**上界**（3~8px）——滑块是 120ms 动画，不推进时间会截到
     中途、圆点停在左端（右边距 ~26），只写下界会放过这种假阳性。
  4. 新增探针 _probe_knob_cmp.py：不依赖硬编码坐标，自动定位胶囊与圆点，
     可对任意两张截图做改前 / 改后对比。
v3.0.32 2026-10-02  开关文本 / 校准段对齐（用户反馈）：
  1. 开关内的「On」「Off」文字：qfluentwidgets SwitchButton 的 text / onText /
     offText 是**三套独立属性**，v3.0.27 起只清了 text，胶囊内仍在绘制默认值
     「On」「Off」。40×24 的宽度装不下，右缘被切掉半个字（8× 特写可见）。
     两个创建点（FormGrid._fit / ProjectDetailView._switch）各补 setOnText("")
     + setOffText("")，开关状态只由药丸表达。
  2. 校准段数值参数行「温度±℃ / 增益 / 曝光±s」未与上方各行列线对齐：
     FormGrid.param 旧实现把参数行整体包进一个子 QWidget 再塞到控件列，子栅格
     的标签列宽为 FORM_CELL_LABEL_W(44)，于是标签右缘落在 200、控件左缘 212，
     比常规行的 144 / 156 整体右移 56px（= 44 + 列距 12）。
     改为**直接铺进主栅格**（小标签占标签列、定宽 FORM_LABEL_W），实测标签右缘
     144 / 507、控件左缘 156 / 519，与上面每一行完全重合。
  3. 新增探针：_probe_calib.py（量校准段绝对坐标）、_probe_switch_geom.py
     （量控件页面绝对坐标并据此自动裁图）、_probe_shot_switch.py（定区裁图）。
v3.0.31 2026-10-01  项目库四项缺陷修复（用户反馈）：
  1. 新建项目「打开错项目」：创建后按 p["id"] 在**排序 + 过滤后**的可见列表里
     定位新项目。旧版取 len(items)-1 当末位，而默认 _sort_key="modified" 走降序，
     末位恰恰是最旧的项目 → 点「创建」后打开的是别人的项目，看上去像三要素
     「没传下去」（其实已正确写入）。修正为直接进刚建项目的详情页。
  2. 「返回项目库 / 删除项目」卡顿：三处叠加所致，逐一拆掉——
     a) _on_detail_back 与 _leave_detail 各调一次 refresh，同一次返回连刷两遍，
        去掉 _on_detail_back 里的重复调用；_on_detail_saved 的 refresh 也延后到
        离开详情页时统一做，避免「保存刷一遍 + 返回又刷一遍」；
     b) CoverFlowView.set_projects 每次清空 _covers，refresh 后所有封面重做，
        改为按 (id, modified) 作键、不再整体清空；cover_pixmap 增模块级缓存
        _COVER_CACHE（键 = id / modified / cover / out_dir / 尺寸），项目没改
        就完全不碰磁盘（旧版每次刷新都重扫每个项目的输出目录 + 逐个 getmtime）；
     c) _build_tiles 在封面流视图下也全量重建，改为仅在平铺视图可见时建
        （切到平铺时 _set_view 会补建）。
     实测（30 个项目 × 输出目录 8 张成品图）：热路径 2 ms，冷启 12.6 ms。
  3. 删除项目后光标跳回第一个：delete_project 的 refresh 改 keep_index=True，
     删完停在原位置的相邻项。
  4. 开关「参差不齐」：FormGrid._fit 里 SwitchButton 由 Qt.AlignLeft 改 AlignRight，
     开关右缘与同列输入框 / 下拉框右缘落在同一条竖线上。旧版左对齐时开关右侧固定
     空出 179px（列宽 219 的 82%），一列内控件右缘在 359 / 180 之间来回跳。
     校准末行「温度±℃ / 增益 / 曝光±s」由一行 3 格改为两行 2 格（fg.param
     ncols=2），与上面两列栅格同构，竖着看列线一致。
  5. 新增：_selftest_3031_fixes.py（14/14，覆盖上述 1~4 与封面缓存失效）；
     _shot_detail.py（整页截图探针，出画面）；_bench_refresh.py（刷新耗时基准）。
     全量 13 套自检全绿。
v3.0.30 2026-10-01  新建项目流程重构 + 详情页结构重构（用户要求）：
  1. 新建项目改「悬浮卡片」：点「新建项目」→ 屏幕正中弹出 MaskDialogBase
     卡片（半透明遮罩 + 居中圆角卡 + 投影 + 淡入），只问三件核心信息——
     项目名称 / 拍摄设备名称 / 素材存放位置，三项全部必填、素材目录须真实存在；
     点「创建」才写库。旧版是直接造一个「新建项目 N」就跳详情页，全靠用户事后补。
  2. 素材位置带进详情页帧组卡，创建后**自动扫描一次**（`auto_scan_once`：
     仅当目录有效且当前无分组时触发，已有分组不重扫，免得每次进页白等）。
  3. 详情页结构收敛成三段（用户骨架：返回 / 大号项目名 / 设备名 → 帧组 →
     处理|输出）：头部新增「拍摄设备名称」（读取 gear.telescope，只读）与封面
     图标按钮（点一下直接开文件框）；项目名改 18px 加粗只读（用原生 QLabel +
     QFont——Fluent Label 的字号被全局 QSS 的 font 简写锁定，setFont 无效）。
  4. **概览 / 器材 / 校准三张卡取消**，字段按用途并入处理卡，用区块分割线分成
     「堆栈参数 / 器材匹配 / 校准」三段：增益·传感器温度·Binning·已用滤镜 →
     器材匹配段（暗场匹配与滤镜分组的判据）；校准 9 项全留。分割线行高
     FORM_SECTION_H(28) + 行距 4 = 32，与普通行同一节距，纵向节奏不间断。
  5. 界面下线的字段（数据层一律保留、collect 时不覆盖，旧项目打开不丢值）：
     天体名/类型/星座/RA/Dec/备注、标签、相机类型/型号/传感器/像元/偏置/
     口径/焦距/焦比/赤道仪/导星。连带删除 _on_recognize_target（离线星表识别）、
     _on_preset_picked / _apply_smart_lock（器材预设联动）与 catalog / gear_presets
     两个 import；「滤镜」由下拉+按钮改为按钮弹 RoundMenu 选常用滤镜。
  6. 帧组卡卡尾那条固定长说明删除（用户要求），只留「已接入 N 个亮帧组目录」
     这类状态反馈；「添加」按钮的候选菜单改由 RoundMenu 提供。
  7. 收益：1600×940 由纵向溢出 54px 变成**免滚**（内容 778 / 视口 850），
     无横向滚动；1838×858 溢出由 100px+ 降到 10px。
  8. 自检：新增 _selftest_3030_overview.py（49/49）；同步更新 3015（58/58）/
     3022（44/44）/ 3026（30/30）/ 3027（33/33）/ 3029（46/46）；全量 12 套全绿。
v3.0.29 2026-10-01  用 8pt 栅格系统重新规范间距 + 格式塔 proximity 校核（用户要求）：
  1. 新增 ui_metrics.py（界面间距的唯一出处）：主格 8px / 半格 4px，刻度 7 档
     （4/8/12/16/24/32/40）；语义层按「关系远近」分五级——INLINE_GAP 4（图标↔文字、
     输入框↔后置按钮）、LABEL_GAP 12（标签右缘↔控件左缘）、ROW_GAP·TITLE_GAP 4
     （卡内行距）、CARD_GAP 16（并列卡片）、SECTION_GAP 12（正文内卡片段）、
     FRAME_GAP 8（页头/正文/底栏）、PAD_CARD(12,8,12,8)·PAD_PAGE(16,8,16,8)。
  2. 审计（_probe_space.py）：此前本文件 82 处间距里 19 处不在栅格上（6/10/14/2/5/7
     混用），三个界面文件合计 244 处中 68 处（28%）不合规；现全部收敛，本文件不再
     出现间距字面量。
  3. 尺寸层：FORM_CTRL_H 30→28、FORM_ROW_GAP 2→4 —— 行节距恒为 32 = 8×4，
     与旧版完全一致，整页高度零增长（_probe_budget.py 实测 5 组候选后选定）。
     FORM_COL_GAP 18→12（标签↔控件）、FORM_ICON_W 30→28、FORM_BTN_W_REC 74→72；
     SwitchButton 固定尺寸 44×22 → 40×24（都在刻度上且贴近原生比例）。
     ※ v3.0.33 已把宽度收回 44：40 会裁掉胶囊右端 4px（原因见上）。
  4. 版式落位：页根 (8,4,8,6)→(16,8,16,8)、页框架间距 6→8、三列横间距 6→16、
     处理|输出 6→16、卡内边距 (12,5,12,7)→(12,8,12,8)、正文竖排 5→12、
     帧组卡内 6→8、目录行 6→12、库页根 (14,10,14,12)→(16,8,16,8)、平铺网格 14→16、
     GPU 卡 (12,10,12,10)→(12,8,12,8)；帧组树行高 26→28、限高 128/140→120/132
     （把 8pt 化新增的留白从帧组卡换回来）。
  5. 校验（_selftest_3029_grid.py 51/51，三层：令牌 / 源码扫描 / 运行时几何）：
     全页标签右缘收敛 x=128、控件左缘 x=140 各成一条竖线；六张卡内边距与间距
     实测全部等于令牌值；行节距全部是 32 的整数倍。
  6. 代价：1600×940 内容 904 / 视口 850，纵向溢出 20px→54px（无横向滚动）。
  7. 坑：改 启动_GUI.bat 版本号**不要用 sed -i** —— 替换虽等长，却会把全文件
     CRLF 吃成 LF（3996→3872 字节）。须 Python 字节级读写并核对字节数。
v3.0.28 2026-10-01  同步版本标识（本页无逻辑改动）：左下角进度浮层卡片
                    底板修复在 astro_filter_gui_qt.py。
v3.0.27 2026-10-01  详情页排版栅格化（用户反馈：文字不对齐 / 输入框太长 / 按钮变形）：
  1. 新增 `FormGrid`（模块级）：卡片内容改由 QGridLayout 承载，列结构
     [标签列][控件列] × pairs——标签列定宽 116 右对齐，控件列 stretch=1
     等分卡片剩余宽度。三类对齐（标签右缘 / 控件左缘 / 控件右缘）全部由布局
     保证，不再依赖人工宽度常量；控件宽度随窗口自适应，既不溢出也不会被拉伸。
  2. 删除 `_frow` / `_num_row` 两套并存的行构建器（旧版混用导致同一卡片里
     标签一会在 0 一会在 96、控件一会长一会短）与 FORM_FIELD_W / FORM_WIDE_W
     「最大宽 + stretch」方案（输入框被拉成一长条的病根）。
  3. 行内按钮（识别 / 添加 / 扫描 / 删除选中）改 `_btn()` 定宽创建，图标按钮
     改 `_ibtn()` 定宽 30；目录 / 文件字段改 `_BtnRow`（输入框自适应 + 按钮定宽）
     ——旧版被布局抻成 660px「巨型条」的按钮不再出现。
  4. 数值参数行改 `param()`：小标签定宽 44 右对齐、控件等分且 >= 96px（旧版被挤到
     36px、数字显示成「10(」）；校准卡窄，容差三格改两列排布。
  5. 版式按用户示意图落位：概览 9 行（项目名称 / 天体名+识别 / 天体类型 / 星座 /
     赤经 / 赤纬 / 标签 / 目标备注 / 封面图），器材 10 行（含两组参数行），
     校准 7 行；`_frow` 时代的「天体类型+星座同一行」拆回单列，全卡一行一字段。
  6. 统计小字（亮帧 / 积分 / 滤镜 / 创建 / 修改）从概览卡移到页头右侧（原本空着），
     概览卡省一行；「继承帧组」摘要从处理卡移到帧组卡（语义就近）。
  7. 帧组卡目录行重排：标签同规格、路径框定宽 460、扫描紧跟其后、删除选中靠右；
     表格列宽按内容重设（类型 116 不再截断成「亮帧 (Lig…」），「目录 / 文件」吃掉余宽。
  8. 行距 2px、控件统一高 30px：1600x940 下纵向溢出降到 20px（≈ 一次轻滚），
     无横向滚动条。
v3.0.26 2026-10-01  详情页版式重排 + 离开保存询问（用户逐条指定）：
  1. 项目库页删除「配置详情」按钮（进详情改由封面流/平铺项双击，原有入口不变）。
  2. 详情页头部只留「返回 + 面包屑 + 项目名（只读标题）」：项目名输入框移入概览卡
     首行，状态显示整体删除（数据字段保留，不再由界面覆盖）；保存按钮移到底部
     操作栏、位于「一键执行本项目」左侧。
  3. 版面按用户指定改为：概览 | 器材 | 校准 三列并排 → 帧组整行 → 处理 | 输出 并排；
     三列卡片水平 sizePolicy=Ignored 按 3:4:3 分宽（不按 sizeHint，杜绝横向滚动条）。
  4. 新增 `_num_row` 紧凑参数行（小标签 + 控件顶格铺满整列），用于「像元/增益/偏置/
     温度/Binning」「口径/焦距/焦比」「天体类型+星座」「赤经+赤纬」「容差三格」。
  5. 进详情页时隐藏库页工具条（搜索/排序/视图切换/增删那一行），返回时恢复。
  6. 离开详情页（返回 / ESC / 面包屑 / 切页 / 关窗）时若配置有改动，
     弹「保存 / 不保存 / 取消」三态询问；取消则中止离开。
     - `_snapshot()` 用副本 collect 出规范化快照（忽略 modified），与 `_baseline` 比脏；
     - `ProjectLibraryPage.request_leave_detail()` 是切页与关窗的统一出口，
       主窗口 `_switch_page` / `closeEvent` 已接线。
v3.0.25 2026-10-01  详情页表单对齐修订（用户反馈「文字不对齐、输入框太长」）：
  1. `_frow` 标签统一定宽 92px、定高 32px（与输入框同高），右对齐 + 垂直居中，
     同卡各行输入框左缘对齐到同一条竖线（离屏实测 x 偏差 0px）。
  2. 普通输入控件按 weight 限宽（220×weight），目录/文件类宽字段上限 520，
     行尾加弹性占位——输入框不再随窗口拉成一长条。
  3. SwitchButton 在表单行内垂直居中（原生高度小于输入框，直接平铺会顶上去）。
  4. 帧组卡「原始素材目录」行并入同一套标签规格与限宽。
v3.0.24 2026-10-01  详情页改单页紧凑布局（撤左导航分页）：全部配置平铺一页——
                    概览/器材全宽卡（一行 3~5 字段）、校准+输出半宽并排、
                    处理(40%)+帧组(60%)底部并排；帧组树限高 200px 内嵌自滚动、
                    「删除选中」并入目录行；GroupNavWidget/_build_page/GROUPS 删除，
                    _row 网格改 _frow 行流；常规最大化窗口不用滚轮看全。
                    一键执行按钮改交后台队列（run_project_from_library 入队）。
v3.0.23 2026-09-30  Kappa 旧值在详情页复现的根治：_fill_from_project / 
                    collect_to_project 的 kappa、kappa_iters 改经 pm.norm_kappa
                    清洗（数据层 project_model.norm_kappa 统一定义，normalize_project
                    挂钩后 load/save 库即自动修正 projects.json 遗留旧值）。
v3.0.22 2026-09-30  详情页补面包屑「项目库 /」+ ESC 返回（归属定为留在库内）：
  1. 详情页归属设计决策：详情是项目对象的低频「配置视图」，属于库的上下文，
     不升为顶级导航页；返回语义永远指向库。
  2. 头部返回按钮旁新增可点击面包屑「项目库 /」（eventFilter 处理点击）。
  3. ESC = 返回项目库（QShortcut + WidgetWithChildrenShortcut，
     仅详情页可见且焦点在本页时触发，不影响筛选/堆栈页同键行为）。
v3.0.21 2026-09-30  帧组表格配色彻底深色化 + 分组默认收拢（用户连续反馈白底）：
  1. 配色不再依赖 isDarkTheme()：`_apply_tree_theme` / `_apply_tiles_theme` 原按
     isDarkTheme() 取深/浅两套色，实际运行中若控件构造早于主题生效（或个别 Qt 样式
     组合下 QSS 被重涂），会走到浅色分支而露出"白底黑字"——这正是用户反复反馈却
     改不动的根因。本应用自 v3.0.8 起只保留深色，故两套 id 选择器（#frameTree /
     #tileList）直接写死深色调（底 #2b2b2b、表头 #343434、字 #e6e6e6），
     任何时序下都不会出现白底。
  2. 补 qconfig.themeChanged 回调重涂，防止 qfluentwidgets 换主题时清掉自定义 QSS。
  3. 分组默认收拢：`_fill_sessions` 原 expandAll()（展开全部逐帧），改为 collapseAll()，
     默认只显示分组行，看逐帧需手动点开。
v3.0.19 2026-09-30  Kappa 默认参数修正为整数 3（一致性 + 修复潜在崩溃）：
  1. 项目库详情页「Kappa 阈值」默认值原是 "3.0,2.5"（标注「高/低两档西格玛，逗号分隔」），
     但引擎只接受单个浮点 kappa，一键执行时该值会经 apply_config 写入堆栈页，collect 时
     float("3.0,2.5") 直接抛 ValueError、报「参数错误」导致无法出图。改为整数默认 "3"，
     标签统一为「Kappa 倍数」，tooltip 改为「Kappa-Sigma 剔野倍数，通常 3（≈3σ）」。
  2. project_model.default_project 的 process.kappa 同步由 "3.0,2.5" → "3"。
  3. 堆栈页 kappa_edit 默认由 Edit("3.0") → Edit("3")。
  （引擎 astro_stack.py 默认 kappa 3.0→3、版本升至 1.19.2，见该文件头）
v3.0.18 2026-09-30  帧组表格（QTreeWidget）配色加固：
  根因：v3.0.15 已把帧组树背景/表头/行/选中色改为主题环境色（离屏渲染验证表头
  #343434、行 #2b2b2b，确为非白底），但选择器用 QTreeWidget 类型选择器，在个别
  Qt 样式组合下 viewport 空白区仍可能露出白底，且优先级不足以 100% 压过 Fluent 全局样式。
  加固：tree 设 objectName="frameTree"，QSS 改用 #frameTree id 选择器（优先级最高），
  并单独给 viewport 兜底底色，确保任何环境下帧组表格都与 GUI 深色主题一致、无白底。
v3.0.17 2026-09-30  封面流翻转动画重做（CoverFlowView）：
  1. 侧封加入「绕竖轴的透视压缩」（wscale=cos 倾角）+ 由内到外的暗化渐变，模拟
     真实 3D 翻面效果，不再只是均匀缩小。
  2. 动画改为固定时长 + easeOutCubic 缓动（340ms），翻转过程清晰可见。
  3. offset 连续化并支持按 n 环绕：循环翻页只转一步（不再长距离扫过全部封面），
     点击左右空白区/滚轮/方向键全部走动画。
  4. 同步自检：更新 _selftest_3015_project.py 的循环断言；新增
     _selftest_3017_coverflow.py。
v3.0.16 2026-09-30  ① 详情页底部新增「一键执行本项目」主按钮（primary，objectName=btnRunProject）：
  保存当前配置并把本项目提交主窗口 MainWindow.run_project_from_library，自动串联
  筛选识别 → 对齐 → 堆栈（筛选完成后经 _worker_done_hook 自动转入堆栈页）。
  ② 详情页「原始素材目录 raw_dir」补回收集逻辑（v3.0.14 仅占位），作为一键执行的筛选
  输入源；_fill_from_project 回填、collect_to_project 写回，双向持久化。
v3.0.15 2026-09-30  ① 概览页天体识别：新增 `catalog.py`（离线星表，140 个 M/NGC/IC 目标，
  含类型/星座/RA/Dec/别名），天体名旁加「识别」按钮（失焦也可识别），自动填 天体类型/
  星座/RA/Dec。
  ② 智能望远镜参数锁定：选智能望远镜时 增益/偏置/制冷温度 灰显禁用（标注"机内固定"），
  Binning 锁为 1 不可改；选独立相机时恢复可编辑。
  ③ 项目库主页：Cover Flow 点左/右区域循环翻页（到头绕回）；新增平铺式预览
  （网格缩略图，封面+名称+目标+帧数），工具条可切换 封面流/平铺。
  ④ 配色统一：帧组 QTreeWidget 的 viewport 与表头、平铺网格底色全部改为按主题环境色
  （去掉原生白底黑字，深色下不再是刺眼白），hover/选中用半透明高亮。
  ⑤ 封面固定比例 3:4（240×320）统一：平铺与封面流用同一份源图，仅同比例缩放显示。
  ⑥ 输出/过程目录留空时默认取帧组首个亮帧目录（保留手填覆盖）；画幅默认最大化；
  最小覆盖帧数默认 1（修正原字符串 "0.90" 与引擎整数语义不符的隐患）；命名模板加
  "未接入引擎"说明。
  ⑦ 项目库首页底部新增「系统 GPU 检测」卡片（CUDA 设备数 + OpenCL 状态 + 重新检测），
  并标注"识别引擎 CPU-only；堆栈引擎有 GPU 旁路（需 CUDA 版 OpenCV）"。
  ⑧ Cover Flow 循环翻页改为瞬时生效（animate=False），修复离屏/即时下翻页不落位。
v3.0.14 2026-09-30  ① 帧组页重构：去掉「添加帧组 / 扫描目录填帧数 / 批量填目录」三按钮，
  只留「删除选中」；新增「原始素材目录」选择 + 「扫描」——递归读 FITS 头识别
  类型/滤镜/曝光/拍摄时间/增益/温度、忽略已堆栈成品、按「日期→类型→滤镜→曝光」
  分组，列表改 QTreeWidget（顶层分组可展开看逐帧清单）。
  ② 处理页：移除「帧来源 / 指定目录」（帧组已统一设置），新增「筛选参数」三档下拉
  （严格 / 适中 / 粗略，按识别引擎口径填值），天光背景归一化默认开启，新增
  「继承帧组」只读摘要（目录级继承帧组的亮帧目录）。
  ③ 数据层 project_model.py：新增 scan_frames() 及一众 detect_* 助手、SCREEN_LEVELS /
  SCREEN_PRESETS 筛选三档预设；default_project 的 process 加 screen=balanced、
  sky_norm 默认 True。
  ④ 注：马赛克位移分组（先按目标再按时间）本期未做，待后续单独讨论。
v3.0.13 2026-09-30  ① 新增 `gear_presets.py`（联网采集的器材规格库）：20 款预设
  （12 款智能望远镜 + 8 款常用天文相机），新建项目默认 **ZWO Seestar S30 Pro**，
  详情页「相机型号」改为可编辑下拉，选中即自动填像元尺寸 / 口径 / 焦距 / 焦比 /
  传感器 / 滤镜 / 赤道仪；gear 新增 `sensor` 键（R4 只增不改）。
  ② 保存按钮改小（72×28，只用几何属性，不碰 QSS）。
  ③ 封面：优先级改为「成片导出图 > 堆栈成品 FITS > 手动指定 > 程序化占位」，
  自动封面扫描项目输出目录取最新成品（pm.auto_cover）；**支持指定单帧 FITS**
  ——走 astro_stack 读帧 + 拉伸（含 Bayer 去马赛克），选文件过滤器已加 FITS；
  详情页新增「封面来源」提示。
v3.0.12 2026-09-30  修详情页「配置分组」左栏配色（用户反馈：配色有问题）：
  根因：v3.0.11 用 PBtn 摆按钮墙、选中项 setStyleSheet("font-weight:600;") 标记——
  qfluentwidgets 的按钮把整套 Fluent QSS 通过 setStyleSheet 挂在自己身上，再
  setStyleSheet 会把它整个替换掉，选中按钮退化成 Qt 原生样式（深色界面里突兀的
  原生灰白按钮），且行为不可预测。
  修法：新增自绘 GroupNavWidget（未选中透明、hover 6% 白、选中 10% 白圆角底 +
  左侧 3px #60cdff accent 竖条 + 文字纯白加粗），不再调用 setStyleSheet，配色与
  Fluent 深色导航面板一致；右侧表单翻页逻辑不变。
v3.0.11 2026-09-30  首次加入：项目库 Cover Flow 浏览 + 项目详情配置。
"""

import copy
import hashlib
import json
import math
import os
import subprocess
import sys
import time
import traceback
import weakref

from PySide6.QtCore import (Qt, QTimer, QRect, QRectF, QPoint, QPointF, QSize,
                            Signal, QPropertyAnimation, QEasingCurve, Property,
                            QThread, QEvent)
from PySide6.QtGui import (QPainter, QPixmap, QColor, QLinearGradient, QFont,
                           QPen, QBrush, QRadialGradient, QImage, QTransform,
                           QPolygonF, QIcon, QIntValidator, QDoubleValidator,
                           QImageReader, QFontMetricsF, QCursor)
from PySide6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QGridLayout,
                               QFrame, QSizePolicy, QFileDialog, QScrollArea,
                               QLabel, QStackedWidget, QAbstractItemView,
                               QHeaderView, QTableWidgetItem, QSplitter,
                               QTreeWidget, QTreeWidgetItem, QListWidget,
                               QListWidgetItem, QDialog, QProgressBar)
from qfluentwidgets import (CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel,
                            ComboBox, LineEdit, SpinBox, DoubleSpinBox,
                            SwitchButton, PushButton, PrimaryPushButton,
                            TransparentToolButton, TableWidget, FluentIcon,
                            MessageBox, InfoBar, InfoBarPosition, isDarkTheme,
                            ToolTipFilter, ToolTipPosition,
                            MaskDialogBase, RoundMenu, Action)
from qt_ui_kit import (PBtn, TTBtn, Edit, Lbl, accent_text_color,
                       make_scroll_area, install_fluent_scrollbars,
                       make_message_box)

import project_model as pm
import ui_metrics as M      # v3.0.29：8pt 栅格间距令牌（界面间距的唯一出处）
import catalog as cat       # v3.0.50：天体分类自动判断（星表反查，纯数据层无 Qt 依赖）
# v3.0.30：gear_presets（器材预设联动）随「器材卡」下线，本文件不再需要它。
# 注：catalog 也曾随「概览卡」一起下线（v3.0.30），v3.0.50 因信息行要自动判断
# 天体分类重新引入——只用于 lookup_object 反查类型，不重建任何界面。

__version__ = "3.0.72"

# 扫描帧数用的扩展名（与识别引擎 SUPPORTED_EXTS 同族，界面不做算法判断）
FRAME_EXTS = (".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf", ".dng",
              ".orf", ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")


class _ScanWorker(QThread):
    """帧组扫描后台线程：包一层 pm.scan_frames，避免大目录卡界面（v3.0.14）。

    v3.0.61：加进度信号——扫描时界面显示进度条，不再「静默扫描」。
    `progress(已看帧数, 当前文件)` 由 pm.scan_frames 的 on_progress 回调转发。
    """

    finished = Signal(list)
    progress = Signal(int, str)      # (已扫描文件数, 当前文件名) —— v3.0.61

    def __init__(self, root):
        super().__init__()
        self.root = root

    def run(self):
        def _on_prog(n, name):
            try:
                self.progress.emit(int(n), str(name))
            except Exception:
                pass
        try:
            res = pm.scan_frames(self.root, on_progress=_on_prog)
        except Exception:
            res = []
        self.finished.emit(res)

# v3.0.27 详情页表单排版常量（FormGrid 统一使用）；v3.0.29 起所有**间距**一律取自
# ui_metrics.py 的 8pt 栅格令牌，本文件不再出现间距字面量（见 _selftest_3029_grid）。
#
# 设计约定（全页一套栅格，杜绝「文字不对齐 / 输入框太长 / 按钮变形」）：
#   · 标签列定宽 FORM_LABEL_W、右对齐——同卡所有标签右缘落在同一条竖线上；
#   · 控件列等分填满卡片剩余宽度——控件的左缘、右缘都跟着标签列走，
#     既不会随窗口被拉成一长条，也不会出现「同一卡内输入框长短不一」；
#   · 所有输入控件 / 按钮统一高 FORM_CTRL_H，行距 FORM_ROW_GAP，
#     行节距 = 28 + 4 = 32 = 8×4，纵向节奏落在 8pt 主格上；
#   · 行内按钮用固定宽度（FORM_BTN_W_*），绝不参与拉伸——避免被抻成条状。
#
# 关于控件高 30 → 28（v3.0.29）：旧版 30 + 2 的节距同样是 32，但控件高与行距
# 都不在栅格上。换成 28 + 4 后两者都合规（28 = 4×7、4 = 4×1），而节距不变，
# 所以整页高度一像素不涨——这是空间已经贴顶时唯一可行的 8pt 化路径。
FORM_LABEL_W = 116       # 标签列宽（右对齐，4pt 半格；按最长标签「素材存放位置 *」留足）
FORM_CTRL_H = M.CTRL_H   # 28  输入控件 / 按钮统一高度（= 4×7）
FORM_ROW_GAP = M.ROW_GAP     # 4   表单行距（行节距 = 28+4 = 32 = 8×4）
FORM_COL_GAP = M.LABEL_GAP   # 12  标签右缘 ↔ 控件左缘（同字段组，紧）
FORM_ICON_W = M.CTRL_H   # 28  行内图标按钮（选目录 / 选文件）边长 = 控件高
FORM_PATH_W = 460        # 帧组卡「原始素材目录」路径框最大宽（不跟着整行拉长）
FORM_FIELD_MIN_W = 140   # 控件最小宽度（窄窗口下兜住可用性）
FORM_CELL_MIN_W = 96     # 数值参数格最小宽（保证 200.0 / 21.375 不被截断）
FORM_CELL_LABEL_W = 44   # 数值参数行小标签宽（v3.0.32 起 param 改用 FORM_LABEL_W，仅存档）
FORM_BTN_W_ADD = 76      # 「添加」（滤镜）
FORM_BTN_W_SCAN = 84     # 「扫描」
FORM_BTN_W_DEL = 104     # 「移除分组」（v3.0.58 前叫「删除选中」）
FORM_SECTION_H = M.CTRL_H    # 28  处理卡内「区块分割线」行高；+ 行距 4 = 32，
                             #     与普通行同一节距，纵向节奏不被分割线打断

# v3.0.30 深色主题固定色（本应用只保留深色主题，一律写死，不走 isDarkTheme 分支）
PANEL_BG = "#2b2b2b"     # 卡片 / 浮层底板
PANEL_BORDER = "#4a4a4a"  # 浮层描边
DIVIDER_COLOR = "#4a4a4a"  # 区块分割线
ERR_COLOR = "#ff7b72"    # 表单校验错误提示
HINT_COLOR = "#9a9a9a"   # 次级文字（页头设备名 / 弹框说明 / 齿轮图标）

COVER_W = 240          # 中间封面宽（**布局基准**：卡间距 / 透视焦距 / minHeight 全按它算）
COVER_H = 320          # 中间封面高
# v3.0.49：封面缩略图落盘参数（尺寸 / 格式与数据层同一口径，避免两处打架）
# v3.0.54：封面**图源 / 缓存**的目标尺寸——与布局基准**分开**。中心卡实际显示是
#   `COVER_W × sc × k`，k=min(2.0, h/560) 最大 2.0 → 4K 全屏要 480×640；
#   图源若只有 240×320 就得放大 2 倍（实测锐度 4.6，糊），480×640 则 1:1（锐度 223）。
#   必须与 `pm.COVER_FILE_W/H` 同值，否则落盘图与缓存图尺寸不一致。
COVER_SRC_W = pm.COVER_FILE_W     # 480
COVER_SRC_H = pm.COVER_FILE_H     # 640
COVER_FILE_QUALITY = 92   # v3.0.54：85 → 92（星空图暗部噪点 + 细星点，q85 块效应明显）
# v3.0.56：翻页动画时长——**按距离给**。点击紧邻卡要「跟手」，0.34s 太拖；
#   远处卡（|d|>=2）距离大，翻快了会瞬移、看不清过程，仍用原时长。
#   滚轮 / 方向键 / 点空白区翻的是相邻一页，也走 ANIM_DUR_NEAR。
ANIM_DUR_NEAR = 0.15
ANIM_DUR_FAR = 0.34
REFLECT_H = 90         # 倒影高度（v3.0.40 起只用于既有 minHeight 约定）
# v3.0.40 经典 Cover Flow 版式：倒影更克制（60px），标题统一在一条基线上
REFLECT_DRAW = 60      # 实际绘制的倒影高度（旧版 90 太张扬且连成暗片）
TITLE_BAND_H = 36      # 统一标题带高度（所有卡标题共用一条基线）
STATS_BAND_H = 22      # 中卡统计小字带高度
SIDE_STEP = 132        # 相邻封面水平间距（透视后递减）


# ===================================================================== #
# 封面
# ===================================================================== #
def _placeholder_image(seed_text, w=COVER_W, h=COVER_H):
    """程序化生成星空占位封面（**QImage 版**，v3.0.49：可在后台线程里直接落盘）。

    没有缩略图时用；按项目名取种子，稳定不闪烁。QPixmap 版见下面
    `_placeholder_cover`（绘制路径用，QPixmap 只能主线程建）。
    """
    seed = int(hashlib.md5((seed_text or "astro").encode("utf-8")).hexdigest()[:8], 16)
    rnd_state = seed

    def rnd():
        nonlocal rnd_state
        rnd_state = (1103515245 * rnd_state + 12345) & 0x7FFFFFFF
        return rnd_state / 0x7FFFFFFF

    img = QImage(w, h, QImage.Format_RGB32)
    p = QPainter(img)
    g = QLinearGradient(0, 0, w * 0.6, h)
    hue = seed % 360
    c1 = QColor.fromHsl(hue, 90, 12)
    c2 = QColor.fromHsl((hue + 48) % 360, 80, 6)
    g.setColorAt(0.0, c1)
    g.setColorAt(1.0, c2)
    p.fillRect(0, 0, w, h, g)

    # 星云感：两团柔和辉光
    for _ in range(2):
        cx, cy = rnd() * w, rnd() * h
        r = (0.25 + rnd() * 0.35) * max(w, h)
        rg = QRadialGradient(cx, cy, r)
        cc = QColor.fromHsl((hue + int(rnd() * 120)) % 360, 140, 60)
        rg.setColorAt(0.0, QColor(cc.red(), cc.green(), cc.blue(), 90))
        rg.setColorAt(1.0, QColor(0, 0, 0, 0))
        p.fillRect(0, 0, w, h, rg)

    # 星点
    p.setPen(Qt.NoPen)
    for _ in range(160):
        x, y = rnd() * w, rnd() * h
        r = 0.5 + rnd() * 1.7
        a = 120 + int(rnd() * 135)
        p.setBrush(QColor(255, 255, 255, a))
        p.drawEllipse(QRectF(x, y, r, r))
    p.end()
    return img


def _placeholder_cover(seed_text, w=COVER_W, h=COVER_H):
    """`_placeholder_image` 的 QPixmap 包装（主线程绘制路径用）。"""
    return QPixmap.fromImage(_placeholder_image(seed_text, w, h))


def _read_image_scaled(path, w=COVER_W, h=COVER_H):
    """按**目标尺寸**读位图（v3.0.49）：大图不全解码，让解码器边解边缩。

    45MB 的成片如果先整解再缩，等于把整张图读进内存再丢掉 95%——这正是
    v3.0.42 实测「25 张封面冷生成 7842 ms」的根因。`QImageReader.setScaledSize`
    让 JPEG / PNG 解码器在解码阶段就降采样（Qt 的 JPEG 插件走 IDCT 缩放），
    内存与时间都按目标尺寸算，而不是按原图尺寸算。
    """
    try:
        r = QImageReader(path)
        r.setAutoTransform(True)                 # 尊重 EXIF 方向
        sz = r.size()
        if sz.isValid() and (sz.width() > w * 2 or sz.height() > h * 2):
            r.setScaledSize(sz.scaled(w * 2, h * 2, Qt.KeepAspectRatioByExpanding))
        img = r.read()
        if img.isNull():
            return QImage()
        return _fill_crop(img, w, h)
    except Exception:
        return QImage()


def _fill_crop(pix, w, h):
    """按「保持原比例 + 居中裁切」把图填满 w×h（等价 CSS object-fit: cover）。

    v3.0.34 修：旧实现只做 `KeepAspectRatioByExpanding`，得到的是**一张比目标框
    更大**的图（例如 3:2 横图缩成 480×320），可 `paintEvent` 里又执行
    `drawPixmap(rect, pix, pix.rect())` —— 把整张图塞进 240×320 的框，等于按框的
    比例**再拉伸一次**，任何与封面框 3:4 不同的原图都会被压扁/拉长：

        | 原图比例 | 封面框 3:4 = 0.75 | 形变 |
        |---|---|---|
        | 3:2  = 1.50   | 0.75 | 横向压 50% |
        | 9:16 = 0.5625 | 0.75 | 纵向压 25% |
        | 2:1  = 1.93   | 0.75 | 横向压 61% |

    这里把「缩放」和「裁切」凑齐：先按短边放大到刚好盖住目标框，再从中裁出
    w×h 的正中一块。产出的 pixmap 恒为 w×h，`drawPixmap(rect, pix, ...)` 才不会
    改比例；封面流侧封的横向压缩（`wscale=cos 倾角`）本就该有，不受影响。
    """
    if pix is None or pix.isNull() or w <= 0 or h <= 0:
        return pix
    out = pix.scaled(int(w), int(h), Qt.KeepAspectRatioByExpanding,
                     Qt.SmoothTransformation)
    if out.width() <= w and out.height() <= h:
        return out
    x = max(0, (out.width() - int(w)) // 2)
    y = max(0, (out.height() - int(h)) // 2)
    return out.copy(x, y, int(min(w, out.width())), int(min(h, out.height())))


def _fits_image(path, w=COVER_W, h=COVER_H):
    """`_fits_pixmap` 的 QImage 版（v3.0.43，封面后台生成配套）：可在**后台线程**里调用。

    QPixmap 是屏幕相关资源、只能在 GUI 线程创建，封面要挪到后台就必然先产出
    QImage。`qimg.copy()` 已脱离 numpy 缓冲区，跨线程持有是安全的。
    """
    try:
        import numpy as np
        import astro_stack as astack
        p = {"debayer": True, "bayer_pattern": "auto"}
        hwc, _layout = astack.read_frame_hwc(path, p)
        img8 = astack.stretch_to_8bit(hwc, 0.5, 99.6, 2.5)
        if img8.ndim == 2:                       # 灰度转 RGB
            img8 = np.repeat(img8[:, :, None], 3, axis=2)
        hh, ww = img8.shape[:2]
        qimg = QImage(bytes(np.ascontiguousarray(img8).data),
                      ww, hh, 3 * ww, QImage.Format_RGB888)
        qimg = qimg.copy()                       # 脱离 numpy 缓冲区
        # v3.0.34：缩放到刚好盖住目标框后**居中裁切**（见 _fill_crop）
        return _fill_crop(qimg, w, h)
    except Exception:
        return QImage()


def _fits_pixmap(path, w=COVER_W, h=COVER_H):
    """把单帧 FITS（含 Bayer 原始帧）渲染成封面 QPixmap。

    走堆栈引擎的读帧链路（去马赛克 + 百分位/asinh 拉伸），与筛选页单帧预览同源，
    因此 SeeStar / DWARF 这类输出 Bayer FITS 的智能望远镜文件也能正常显示，
    不会是全黑。引擎只调用不修改（R2）。
    """
    return QPixmap.fromImage(_fits_image(path, w, h))


_COVER_CACHE = {}          # (id, modified, cover, out_dir, w, h) -> QPixmap
# v3.0.54：64 → 32。图源提到 480×640 后每张 QPixmap 约 1.2MB（原 240×320 约 0.3MB），
# 64 张会到 78MB；32 张约 39MB，仍够覆盖可见范围（封面流可见约 7~9 张）。
_COVER_CACHE_MAX = 32


def _cover_cache_key(proj, w, h):
    """封面缓存键：项目 id + 修改时间 + 手动封面 + 输出目录 + 尺寸。

    带上 modified 是关键——项目一改（保存 / 扫描 / 换封面）键就变、缓存自然失效；
    没改的项目则完全不碰磁盘。旧版每次刷新都对每个项目重扫输出目录 + 逐个
    getmtime，项目一多就卡，这是「返回项目库会卡」的根因之一（v3.0.31）。
    """
    return (proj.get("id") or proj.get("name") or "",
            proj.get("modified") or "",
            (proj.get("cover") or "").strip(),
            (proj.get("cover_file") or "").strip(),      # v3.0.49：缩略图换了也要失效
            ((proj.get("output") or {}).get("dir") or "").strip(),
            int(w), int(h))


def cover_pixmap(proj, w=COVER_W, h=COVER_H):
    """项目封面（v3.0.13 优先级；v3.0.31 加缓存）：

    1. 自动封面：输出目录里最新的**成片导出图**，其次是**堆栈成品 FITS**；
    2. 手动指定：proj["cover"]（支持 png/jpg/tif 等，**也支持单帧 FITS**）；
    3. 都没有 → 程序化星空占位。
    """
    key = _cover_cache_key(proj, w, h)
    hit = _COVER_CACHE.get(key)
    if hit is not None:
        return hit
    pix = _cover_pixmap_uncached(proj, w, h)
    if len(_COVER_CACHE) >= _COVER_CACHE_MAX:
        _COVER_CACHE.clear()          # 容量兜底：超限整清（项目数远小于此）
    _COVER_CACHE[key] = pix
    return pix


def _cover_pixmap_uncached(proj, w, h):
    # v3.0.49：已落盘的封面缩略图优先——它是 240×320 的 JPG，读它等于读一张
    # 十几 KB 的小图，不必再去解码几十 MB 的成片 / FITS（冷启动首屏的主要开销）
    _cf = (proj.get("cover_file") or "").strip()
    if _cf and os.path.isfile(_cf):
        try:
            _pix = QPixmap(_cf)
            if not _pix.isNull():
                return _fill_crop(_pix, w, h)
        except Exception:
            pass
    auto, _origin = pm.auto_cover(proj)
    for path in (auto, (proj.get("cover") or "").strip()):
        if not path or not os.path.isfile(path):
            continue
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext in (".fits", ".fit", ".fts"):
                pix = _fits_pixmap(path, w, h)
            else:
                pix = QPixmap(path)
            if not pix.isNull():
                # v3.0.34：保持原比例填满 + 居中裁切，不再把整张图塞进 3:4 的框
                return _fill_crop(pix, w, h)
        except Exception:
            continue
    return _placeholder_cover(proj.get("name") or "astro", w, h)


# --------------------------------------------------------------------- #
# v3.0.42：封面后台生成（冷启动首屏不再干等）
# --------------------------------------------------------------------- #
# 实测归因：25 个项目的封面冷生成要 **7842 ms**，其中 99.8% 是「解码大图 +
# 缩放」（源文件 15~45 MB 级），而 `pm.auto_cover()` 找路径只占 12 ms。
# 原先这段全在 `paintEvent` 里同步做——表现就是主界面先空白好几秒才出内容。
#
# 改为：未命中先画占位块，真封面交给**一个**后台线程顺序生成，好了再重画。
#
# 两条硬约束：
#   1. **QPixmap 只能在 GUI 线程创建**（屏幕相关资源）。所以线程里产出
#      QImage，回主线程再 `QPixmap.fromImage` 写入 `_COVER_CACHE`。
#   2. **一个线程串行走完**，不开 N 个线程——封面生成是磁盘 / CPU 密集，
#      并发只会互相抢 IO，总量不变却把界面线程拖得更卡。
#
# `_fill_crop` 只用 isNull / scaled / width / height / copy，QImage 与 QPixmap
# 同名同义，因此可以直接喂 QImage，不必另写一份。

_COVER_PLACEHOLDER = None
# v3.0.53：队列元素为 (seq, cache_key, proj)。**不再按入队顺序消费**——
# 入队顺序 = 绘制顺序 = 「先画远的」，FIFO 的结果就是封面从两侧往中间慢慢填，
# 中间的焦点项目反而最后才出。改为 `_cover_pick()` 每次挑「离当前焦点最近」的。
_COVER_QUEUE = []                  # [(seq, cache_key, proj)] 待生成
_COVER_QUEUED = set()              # 已入队 / 已生成过的 key，防重复排队
_COVER_WORKER = None
_COVER_VIEWS = weakref.WeakSet()   # 需要重画的封面流（弱引用，视图销毁自摘）
_COVER_SEQ = 0                     # 入队序号：同优先级时先到先得


def cover_placeholder(w=COVER_W, h=COVER_H):
    """占位封面（模块级只建一次）：真封面还没生成完之前顶上去。

    返回真实 QPixmap 而非 None，这样 paintEvent 里 `pix.rect()` / `width()` /
    `drawPixmap` 等下游代码一行都不用改。
    """
    global _COVER_PLACEHOLDER
    if _COVER_PLACEHOLDER is None:
        pix = QPixmap(w, h)
        pix.fill(QColor(38, 38, 38))
        _COVER_PLACEHOLDER = pix
    return _COVER_PLACEHOLDER


def cover_pixmap_cached(proj, w=COVER_SRC_W, h=COVER_SRC_H):
    """只查缓存、**绝不生成**：命中返回 QPixmap，未命中返回 None。

    给绘制路径用——绘制里绝不能触发同步解码（那正是卡住首屏的原因）。

    v3.0.54：默认尺寸改为图源尺寸 480×640（`COVER_SRC_W/H`）。绘制时由
    `quadToQuad` 投到卡片 quad 上，卡片只有 240×320×k，多出来的采样密度就是
    清晰度。**必须与 `cover_request()` 用同一个尺寸**，否则缓存永不命中、
    每帧都重复入队。
    """
    return _COVER_CACHE.get(_cover_cache_key(proj, w, h))


def _cover_image_uncached(proj, w, h):
    """`_cover_pixmap_uncached` 的 QImage 版：可在后台线程调用。

    失败（没素材 / 读不了）返回**空 QImage**，由调用方补程序化占位；v3.0.49 起
    占位可以直接用 `_placeholder_image` 在后台画（QImage 版），不必回主线程。

    v3.0.49：与 `_cover_pixmap_uncached` 一样，优先读已落盘的封面缩略图。
    """
    _cf = (proj.get("cover_file") or "").strip()
    if _cf and os.path.isfile(_cf):
        try:
            _img = QImage(_cf)
            if not _img.isNull():
                return _fill_crop(_img, w, h)
        except Exception:
            pass
    auto, _origin = pm.auto_cover(proj)
    for path in (auto, (proj.get("cover") or "").strip()):
        if not path or not os.path.isfile(path):
            continue
        ext = os.path.splitext(path)[1].lower()
        try:
            if ext in (".fits", ".fit", ".fts"):
                img = _fits_image(path, w, h)
            else:
                img = QImage(path)
            if not img.isNull():
                return _fill_crop(img, w, h)
        except Exception:
            continue
    return QImage()


def _cover_distance(proj, view):
    """proj 距该视图当前焦点有多远（**环形**距离），算不出返回 None。

    封面流是循环翻页的（`_offset` 可越界，`current_index()` 取模），所以距离
    要按环算：正向 d 与绕回去的 n-d 取小的那个。
    """
    try:
        items = view._items
        n = len(items)
        if not n:
            return None
        cur = view.current_index()
        kp = proj.get("id") or proj.get("name")
        idx = None
        for i, q in enumerate(items):
            if q is proj or (q.get("id") or q.get("name")) == kp:
                idx = i
                break
        if idx is None:
            return None
        d = abs(idx - cur) % n
        return min(d, n - d)
    except Exception:
        return None


def _cover_pick():
    """取下一个要生成的封面：**离当前焦点最近的先做**（v3.0.53）。

    返回 (cache_key, proj)；队列空返回 None。

    旧版 `_COVER_QUEUE.pop(0)` 是 FIFO，而入队顺序 = 绘制顺序（远的先画），
    于是封面从两侧往中间填——用户看到的「焦点项目反而最后才出来」就是这个。
    这里改成每次取任务时按环形距离挑最近的：
      · 启动时焦点不动 → 中间那张先出，再一圈圈往两边扩散；
      · 翻页后焦点变了 → 因为距离是**取任务时现算**的，新焦点附近会自动插队，
        不需要回头重排队列。
    没有可用视图（或项目已不在列表里）时退回先到先得。
    """
    if not _COVER_QUEUE:
        return None
    if len(_COVER_QUEUE) == 1:
        return _COVER_QUEUE.pop(0)[1:]
    views = list(_COVER_VIEWS)
    fallback = len(_COVER_QUEUE)          # 算不出距离时的兜底优先级（等同队尾）
    best_j, best_key = 0, None
    for j, item in enumerate(_COVER_QUEUE):
        rank = fallback
        for v in views:
            d = _cover_distance(item[2], v)
            if d is not None:
                rank = d
                break
        key = (rank, item[0])
        if best_key is None or key < best_key:
            best_j, best_key = j, key
    return _COVER_QUEUE.pop(best_j)[1:]


class _CoverWorker(QThread):
    """按优先级消费封面队列（近焦点优先），跑空即退。"""

    done_one = Signal(object, object)      # (cache_key, QImage 或 None)

    def run(self):
        while True:
            picked = _cover_pick()
            if not picked:
                return
            key, proj = picked
            img = _cover_image_uncached(proj, COVER_SRC_W, COVER_SRC_H)
            self.done_one.emit(key, img)


def _start_cover_worker():
    global _COVER_WORKER
    if _COVER_WORKER is not None and _COVER_WORKER.isRunning():
        return                              # 已有线程在跑，它会自动取走新任务
    w = _CoverWorker()
    w.done_one.connect(_on_cover_ready)
    w.finished.connect(_on_cover_worker_done)
    _COVER_WORKER = w
    w.start()


def _on_cover_ready(key, img):
    """后台生成完一张：转 QPixmap 落缓存，并让所有在场的封面流重画。"""
    try:
        if img is not None and not img.isNull():
            if len(_COVER_CACHE) >= _COVER_CACHE_MAX:
                _COVER_CACHE.clear()
                # 缓存整清后必须同步清「已入队」标记，否则这些 key 被认为
                # 「已在队列」而永不重排，封面会一直停在占位块
                _COVER_QUEUED.clear()
            _COVER_CACHE[key] = QPixmap.fromImage(img)
        for v in list(_COVER_VIEWS):
            try:
                v.update()
            except Exception:
                pass
    except Exception:
        traceback.print_exc()


def _on_cover_worker_done():
    global _COVER_WORKER
    _COVER_WORKER = None
    if _COVER_QUEUE:                        # 跑的过程中又排了新任务
        _start_cover_worker()


def cover_request(proj):
    """封面未就绪时调用：入队后台生成并**立即返回**，不阻塞绘制。

    返回 True 表示「已入队，调用方请先画占位」。

    v3.0.53：入队顺序不再决定生成顺序——worker 每次取任务时按「离当前焦点的
    环形距离」挑最近的（见 `_cover_pick`），所以绘制顺序（远的先画）不会再把
    焦点项目排到最后。
    """
    global _COVER_SEQ
    key = _cover_cache_key(proj, COVER_SRC_W, COVER_SRC_H)
    if key in _COVER_CACHE or key in _COVER_QUEUED:
        return False
    _COVER_QUEUED.add(key)
    _COVER_SEQ += 1
    _COVER_QUEUE.append((_COVER_SEQ, key, proj))
    _start_cover_worker()
    return True


# --------------------------------------------------------------------- #
# v3.0.49：封面缩略图**落盘**（用户：「新建项目流程中实现封面生成与持久化」）
# --------------------------------------------------------------------- #
# 三种来源（手动选择封面 / 自定义封面 / 系统自动匹配）在这里收敛成**一处**：
#   按优先级取源 → 缩到 240×320 → 存 JPG → 路径写回项目记录 `cover_file`。
#
# 两条硬约束：
#   1. **不解大图**：位图走 `_read_image_scaled`（解码器边解边缩），FITS 只取
#      **一张**（`_fits_image`）——绝不遍历 / 解码 / 合成全部帧；
#   2. **不阻塞**：只在后台 `_CoverFileWorker` 里做，一个线程顺序跑 + 按项目 id
#      去重，请求方立即返回——新建项目 / 详情页保存 / 打开详情页都不等它。
#
# 失败一律降级：源缺失 → 画星空占位**也落盘**（保证「始终有封面落库」）；只有
# 目录不可写 / 写失败才把 `cover_file` 留空，原因写进 `cover_error`，**不抛异常**。

_COVER_FILE_QUEUE = []        # [proj] 待生成
_COVER_FILE_QUEUED = set()    # 已入队的项目 id（防重复、防并发）
_COVER_FILE_WORKER = None
_COVER_FILE_SINKS = []        # 生成完的回写出口（项目库页注册）


def build_cover_file(proj, w=pm.COVER_FILE_W, h=pm.COVER_FILE_H):
    """生成封面缩略图文件并落盘，返回 (path, origin, error)。

    同步版（后台线程与自检都用它）。三来源按 `pm.auto_cover` 的优先级取
    （自定义 > 成片导出 > 堆栈成品），都没有就画程序化星空占位——**占位也落盘**，
    于是任何情况下项目都有一张封面文件可显示。
    """
    try:
        if not pm.ensure_cover_dir():
            return "", "", "封面目录不可用：%s" % pm.cover_dir()
        target = pm.cover_file_path_for(proj)
        src, origin = pm.auto_cover(proj)
        img = QImage()
        if src and os.path.isfile(src):
            ext = os.path.splitext(src)[1].lower()
            if ext in (".fits", ".fit", ".fts"):
                img = _fits_image(src, w, h)          # 只解码这一帧
            else:
                img = _read_image_scaled(src, w, h)   # 解码器直出缩略尺寸
        if not img.isNull():
            if img.save(target, "JPG", COVER_FILE_QUALITY):
                return target, (origin or "自动封面"), ""
            return "", "", "封面写入失败：%s" % target
        # 没源 / 源读不出来：默认星空封面照落盘（新建项目最常见的情况）
        img = _placeholder_image((proj or {}).get("name") or "astro", w, h)
        if img.isNull() or not img.save(target, "JPG", COVER_FILE_QUALITY):
            return "", "", "默认封面生成失败：%s" % target
        err = "" if not src else "封面源读取失败：%s" % src
        return target, "默认封面", err
    except Exception as exc:
        return "", "", "封面生成异常：%r" % (exc,)


class _CoverFileWorker(QThread):
    """顺序消费封面落盘队列，跑空即退（与 _CoverWorker 同构）。"""

    done_one = Signal(object, object, object, object)  # (proj_id, path, origin, error)

    def run(self):
        while True:
            try:
                proj = _COVER_FILE_QUEUE.pop(0)
            except IndexError:
                return
            pid = (proj or {}).get("id") or ""
            try:
                path, origin, err = build_cover_file(proj)
            except Exception as exc:        # 兜底：绝不让线程死在半路
                path, origin, err = "", "", "封面生成异常：%r" % (exc,)
            self.done_one.emit(pid, path, origin, err)


def _start_cover_file_worker():
    global _COVER_FILE_WORKER
    if _COVER_FILE_WORKER is not None and _COVER_FILE_WORKER.isRunning():
        return                              # 已有线程在跑，它会自动取走新任务
    w = _CoverFileWorker()
    w.done_one.connect(_on_cover_file_done)
    w.finished.connect(_on_cover_file_worker_done)
    _COVER_FILE_WORKER = w
    w.start()


def _on_cover_file_done(pid, path, origin, err):
    """后台生成完一张：把结果交给所有注册方（项目库页写回记录并落盘）。"""
    for fn in list(_COVER_FILE_SINKS):
        try:
            fn(pid, path, origin, err)
        except Exception:
            traceback.print_exc()


def _on_cover_file_worker_done():
    global _COVER_FILE_WORKER
    _COVER_FILE_WORKER = None
    if _COVER_FILE_QUEUE:                   # 跑的过程中又排了新任务
        _start_cover_file_worker()


def cover_file_request(proj):
    """请求生成封面文件：**入队后立即返回**，不阻塞新建 / 保存 / 打开详情页。

    按项目 id 去重：同一项目在生成完之前重复请求只会排队一次。
    """
    pid = (proj or {}).get("id") or ""
    if not pid or pid in _COVER_FILE_QUEUED:
        return False
    _COVER_FILE_QUEUED.add(pid)
    _COVER_FILE_QUEUE.append(proj)
    _start_cover_file_worker()
    return True


def cover_file_forget(proj):
    """允许该项目下次再生成一次（换封面 / 源变了时用）。"""
    _COVER_FILE_QUEUED.discard((proj or {}).get("id") or "")


# ===================================================================== #
# Cover Flow 浏览控件
# ===================================================================== #
class CoverFlowView(QWidget):
    """iPod Cover Flow：中间封面正面放大，两侧按距离缩小 + 暗化 + 倒影。

    交互：点击封面选中（再点中间项 = 打开详情）、滚轮翻页、左右方向键翻页、
    鼠标左右拖动。翻页用定时器插值 `_offset`（浮点索引）做缓动动画。
    """

    itemActivated = Signal(int)      # 双击 / 点中间项 → 打开详情
    currentChanged = Signal(int)     # 当前项变化

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setMinimumHeight(COVER_H + REFLECT_H + 90)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setFocusPolicy(Qt.StrongFocus)
        self._items = []             # list[dict] 项目
        self._offset = 0.0           # 当前中心项（浮点，动画插值）
        self._target = 0.0
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._tick)
        self._hover = -1
        self._covers = {}            # id -> QPixmap 缓存
        # v3.0.42：登记到封面后台生成的通知名单（弱引用，视图销毁自动摘除）
        try:
            _COVER_VIEWS.add(self)
        except Exception:
            pass
        # 动画状态（v3.0.17：固定时长 + 缓动曲线，翻转动画明显）
        self._anim_from = 0.0
        self._anim_t0 = 0.0
        self._anim_dur = 0.34
        self.setMouseTracking(True)

    # ---------------- 数据 ---------------- #
    def set_projects(self, projects):
        self._items = list(projects or [])
        # v3.0.31：不再整体清空封面缓存。旧版每次 set_projects 都清空 → refresh
        # 后所有封面重新生成（每个项目扫一遍输出目录），项目一多「返回项目库」
        # 就卡住。现在按 (id, modified) 自然失效，没改过的项目直接命中缓存。
        if self._items:
            # v3.0.17：offset 连续（可超出 [0,n)），仅把当前位置映射回有效索引
            self._offset = float(int(round(self._offset)) % len(self._items))
        self._target = self._offset
        self.update()

    def projects(self):
        return self._items

    def current_index(self):
        n = len(self._items)
        if n == 0:
            return 0
        return int(round(self._offset)) % n

    def current_project(self):
        i = self.current_index()
        return self._items[i] if 0 <= i < len(self._items) else None

    def _nearest(self, i):
        """把目标索引 i 映射成与当前 _offset 最近的等价值（支持环绕，走最短路径）。"""
        n = len(self._items)
        if n <= 1:
            return float(i)
        k = round((self._offset - i) / n)
        return float(i + k * n)

    def set_current_index(self, i, animate=True, dur=None):
        """v3.0.56：`dur` 可指定本次动画时长（秒），None 即用默认 `ANIM_DUR_FAR`。

        点击侧卡时按距离传 `ANIM_DUR_NEAR`(0.15) / `ANIM_DUR_FAR`(0.34)，
        紧邻跟手、远处仍看得清过程。
        """
        n = len(self._items)
        if n == 0:
            return
        i = float(i)
        if animate:
            self._target = self._nearest(i)
            self._anim_from = self._offset
            self._anim_t0 = time.perf_counter()
            self._anim_dur = float(dur) if dur else ANIM_DUR_FAR
            if not self._timer.isActive():
                self._timer.start()
        else:
            self._offset = i % n
            self._target = self._offset
            # v3.0.56：无动画切换同样要按鼠标真实位置重算 hover（索引已换人）
            self._refresh_hover()
            self.update()
            self.currentChanged.emit(self.current_index())

    # ---------------- 几何 ---------------- #
    # v3.0.36：真 3D 透视焦距 = COVER_W × 该倍数（探针 _probe_flow3d.py 实测
    # 2.4 的梯形张角最接近 iPod 实机观感；越小透视越猛）
    _FOCAL_MUL = 2.4

    def _max_ad(self):
        """v3.0.41：可见环数——项目多时放宽（4.2 → 至多 7.0），多露卡。

        ≤9 张维持 4.2（旧观感）；更多时允许到 (n-1)//2 环（封顶 7.0），
        多出来的项目以「更密的走廊」呈现而不是被裁掉。
        """
        n = len(self._items)
        if n <= 9:
            return 4.2
        return min(7.0, float(max(1, (n - 1) // 2)))

    def _gap(self):
        """v3.0.42：基础间距——由「宽度预算」反解，铺满优先。

        用户三次强调「最大化后两边留白太多」（v3.0.36 铺开、v3.0.41 自适应、
        本次截图再提）。v3.0.41 用旧基准（COVER_W×0.55×_spread()）封顶，导致
        项目 ≤9 个时行宽只有 64~69%——防过散的封顶压过了铺满的需求。本版反转
        优先级：gap 直接取宽度预算反解值（最远可见卡的中心贴到 R=窗宽/2-
        0.35·COVER_W），只保留防夸张上限 1.2×COVER_W 与防挤成一团下限
        0.30×COVER_W。项目越多 → 参与定宽的环数 dmax 越多 → gap 自动收紧。
        """
        n = len(self._items)
        if n <= 0:
            return COVER_W * 0.55
        k = self._k()                      # v3.0.44：边界随卡片一起缩放
        R = self.width() / 2.0 - COVER_W * 0.35 * k
        dmax = max(1, min(7, (n - 1) // 2))
        gap_fill = (R - 6.0 * (dmax - 1)) / (0.5 + 0.5 * dmax)
        return max(COVER_W * 0.30 * k, min(COVER_W * 1.2 * k, gap_fill))

    def _x_for_delta(self, d):
        """相邻封面中心相对中线的水平偏移（带透视：近处密、远处疏）。"""
        ad = abs(d)
        sign = 1.0 if d >= 0 else -1.0
        # v3.0.40：间距 0.62→0.55、步进 0.6→0.5——侧卡倾角加大后投影变窄，
        # 收紧才排得出经典 Cover Flow 那种「密排、互相掖着」的一排
        # v3.0.41：基础间距改由 `_gap()` 按项目数+窗宽反解
        gap = self._gap()
        if ad <= 1.0:
            return sign * gap * ad
        return sign * (gap + (ad - 1.0) * (gap * 0.5 + 6.0))

    def _k(self):
        """v3.0.44：整块等比缩放系数——封面随视图高度放大，不再写死 240×320。

        用户最大化后反馈「flow 封面有点小」。基准取 560（默认/探针高度，k=1.0
        时与 v3.0.40~42 逐像素一致，自检断言不受影响），h=693（本机最大化）时
        k≈1.24，4K 全屏封顶 2.0。
        """
        return min(2.0, max(1.0, self.height() / 560.0))

    def _block_top(self):
        """v3.0.40：整块（卡带 + 地面线 + 倒影带 + 标题带）垂直居中的顶边。"""
        k = self._k()
        total = (COVER_H + REFLECT_DRAW) * k + TITLE_BAND_H + STATS_BAND_H
        return max(8.0, (self.height() - total) / 2.0)

    def _floor_y(self):
        """v3.0.40：地面线——所有卡的最低点（朝外侧的下角）都落在这条线上。

        旧版卡片按 cy 垂直居中，各卡底缘随梯形/缩放各走各的，倒影像悬空的脏块。
        经典 Cover Flow 是「卡立在地上、倒影长在地上、标题坐在地上」。
        """
        return self._block_top() + COVER_H * self._k()

    def _title_y(self):
        """v3.0.40：统一标题带基线——与卡片自身的梯形下缘无关，全排同一条线。"""
        return self._floor_y() + REFLECT_DRAW * self._k() + 6

    def _persp_quad(self, x, cy, W, H, ang, d):
        """v3.0.40：卡片绕竖轴旋转 ang 后经透视投影的四角屏幕坐标（TL,TR,BR,BL）。

        经典 Cover Flow 的方向：侧卡**外侧**那条边离观察者更近（更高），朝中缝
        那条边转向纵深、更矮——于是侧卡永远顶不穿中卡的天际线，中卡是唯一主角。
        v3.0.36 把方向做反了（内边被透视放大成 330px > 中卡 320px，上下轮廓呈
        锯齿，用户已指出）；v3.0.40 翻转方向，并钳制 k≤1：**透视只缩不放**，
        任何一边都不会高过中卡。ang=0（中心卡）退化为矩形。
        """
        if ang <= 1e-6:
            return QPolygonF(QRectF(x - W / 2.0, cy - H / 2.0, W, H))
        focal = COVER_W * self._k() * self._FOCAL_MUL
        c, s = math.cos(ang), math.sin(ang)
        dirn = -1.0 if d >= 0 else 1.0       # 外侧边朝观察者（负 z = 更近）
        pts = []
        for sx, sy in ((-1, -1), (1, -1), (1, 1), (-1, 1)):
            lx = sx * W / 2.0
            z = dirn * s * lx                 # 绕竖轴旋转后的深度
            k = min(1.0, focal / (focal + z))  # 钳制：透视只缩不放
            pts.append(QPointF(x + lx * c * k, cy + sy * H / 2.0 * k))
        return QPolygonF(pts)

    def _layout_rects(self):
        """返回 [(i, x, cy, quad, W, H, ad, d)]，按 |d| 从大到小（先画远的）。

        v3.0.36：侧封从「宽 × cos 倾角的平面横向压缩（矩形）」升级为真 3D 透视
        （`_persp_quad`：绕竖轴旋转 + 透视除法 → 梯形），与 iPod Cover Flow 一致。
        间距由 `_gap()` 按窗宽+项目数反解（v3.0.42：铺满优先）。
        """
        n = len(self._items)
        if n == 0:
            return []
        cx = self.width() / 2.0
        cy = self._block_top() + COVER_H * self._k() / 2.0   # v3.0.40：卡带垂直居中
        max_tilt = 1.19                      # v3.0.40：60°→68°，侧卡更侧立（经典观感）
        floor = self._floor_y()
        out = []
        for i in range(n):
            d = i - self._offset
            # 环绕到最近（-n/2, n/2]
            while d > n / 2.0:
                d -= n
            while d < -n / 2.0:
                d += n
            ad = abs(d)
            if ad > self._max_ad():       # v3.0.41：可见环数随项目数放宽
                continue
            ang = min(ad, 1.0) * max_tilt
            sc = max(0.45, 1.0 - 0.13 * min(ad, 3.5))
            k = self._k()                # v3.0.44：整块随视图高度等比缩放
            W = COVER_W * sc * k
            H = COVER_H * sc * k
            x = cx + self._x_for_delta(d)
            quad = self._persp_quad(x, cy, W, H, ang, d)
            # v3.0.40：底缘共地线——整卡下移，使最低的下角落在地面线上
            dy = floor - max(quad[2].y(), quad[3].y())
            if abs(dy) > 1e-9:
                quad = QPolygonF([QPointF(pt.x(), pt.y() + dy) for pt in quad])
            out.append((i, x, cy, quad, W, H, ad, d))
        out.sort(key=lambda t: -abs(t[6]))        # 远的先画
        return out

    def _hit_test(self, pos):
        best, bd = -1, 1e9
        for i, x, cy, quad, W, H, ad, d in self._layout_rects():
            # v3.0.36：侧卡是梯形，命中测试从矩形改为四点多边形包含判断
            if quad.containsPoint(pos, Qt.OddEvenFill):
                if abs(d) < bd:
                    bd, best = abs(d), i
        return best

    # ---------------- 绘制 ---------------- #
    def paintEvent(self, ev):
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing, True)
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        dark = isDarkTheme()
        bg_top = QColor(24, 24, 24) if dark else QColor(246, 247, 249)
        bg_bot = QColor(16, 16, 16) if dark else QColor(232, 235, 240)
        g = QLinearGradient(0, 0, 0, self.height())
        g.setColorAt(0.0, bg_top)
        g.setColorAt(1.0, bg_bot)
        p.fillRect(self.rect(), g)

        if not self._items:
            p.setPen(QColor(150, 150, 150) if dark else QColor(110, 110, 110))
            f = QFont()
            f.setPointSize(11)
            p.setFont(f)
            p.drawText(self.rect(), Qt.AlignCenter, "还没有项目\n点「新建项目」开始")
            p.end()
            return

        accent = QColor(accent_text_color())
        for i, x, cy, quad, W, H, ad, d in self._layout_rects():
            proj = self._items[i]
            # 封面图
            # v3.0.31：缓存键带上 modified——项目改过（保存/扫描/换封面）就自然失效，
            # 否则会一直显示旧封面
            pid = (proj.get("id") or proj.get("name"), proj.get("modified") or "")
            pix = self._covers.get(pid)
            if pix is None:
                # v3.0.42：绘制路径里**绝不**触发同步解码。25 张封面冷生成实测
                # 7.8 s，全卡在 paintEvent 里就是「主界面先空白好几秒才出内容」。
                # 命中缓存直接用；未命中先顶上占位块并交给后台线程，它生成完会
                # update() 回来重画。占位块**不**写进 self._covers，否则这一格
                # 就再也不会去取真封面了。
                pix = cover_pixmap_cached(proj)
                if pix is None:
                    cover_request(proj)
                    pix = cover_placeholder()
                else:
                    self._covers[pid] = pix
            # v3.0.36：真 3D 透视——把封面图整张投到四边形 quad 上（中心卡 quad
            # 就是矩形，走同一条路）。暗化渐变在**变换空间**里画：贴着卡片面，
            # 近边（亮）到远边（暗），随梯形一起被透视。
            p.save()
            p.setOpacity(max(0.3, 1.0 - 0.20 * min(ad, 3.0)))
            t = QTransform()
            if QTransform.quadToQuad(QRectF(pix.rect()), quad, t):
                p.setTransform(t, False)
                p.drawPixmap(0, 0, pix)
                if ad >= 0.5:
                    pw, ph = pix.width(), pix.height()
                    # v3.0.40：透视方向翻转后，近边 = **外侧**边——d>0 卡在右侧，
                    # 近边是源右缘；d<0 卡在左侧，近边是源左缘（渐变从近边起亮）
                    if d >= 0:
                        grad = QLinearGradient(float(pw), 0.0, 0.0, 0.0)
                    else:
                        grad = QLinearGradient(0.0, 0.0, pw, 0.0)
                    grad.setColorAt(0.0, QColor(0, 0, 0, 0))
                    # v3.0.40：暗化加强（65→115 / 40→90）——经典 Cover Flow 的侧卡
                    # 是几乎看不清内容的「暗斜板」，注意力全锁在中卡上
                    alpha_max = 115 if dark else 90
                    grad.setColorAt(1.0, QColor(0, 0, 0, int(alpha_max * min(ad, 1.6))))
                    p.setBrush(grad)
                    p.setPen(Qt.NoPen)
                    p.drawRect(0, 0, pw, ph)
            p.restore()
            # 边框（中心卡保持圆角矩形；侧卡沿梯形四边描）
            # v3.0.46：中卡不再常驻 3px 亮蓝（#60cdff）硬描边——用户「太突兀」。
            #   改为**悬停**才显形，且降为 1.5px、accent 透明度 35%（alpha 90）的
            #   淡细边；平时中卡不描边（靠尺寸 + 无暗化当焦点），侧卡仍是中性 1px
            #   细边（保持暗斜板的轮廓）。
            # v3.0.55：删掉「翻转动画进行中中卡也显形」——`_timer` 是翻页动画的
            #   16ms 定时器，滚动 / 翻页的 0.34s 里 `isActive()` 恒为真，等于一滚
            #   中心卡就无条件亮框，与鼠标位置无关（v3.0.46 注释写「悬停或动画
            #   中」，后者把前者架空）。现规则：**动画期间一律不画**，停下才按
            #   鼠标真实位置画（位置由 `_tick` 结束时 `_refresh_hover()` 重算）。
            hot = (i == self._hover) and not self._timer.isActive()
            if hot:
                edge = QColor(accent)
                edge.setAlpha(90)
                p.setPen(QPen(edge, 1.5))
            elif ad < 0.5:
                p.setPen(Qt.NoPen)
            else:
                p.setPen(QPen(QColor(90, 90, 90) if dark else QColor(200, 200, 200), 1))
            p.setBrush(Qt.NoBrush)
            if hot or ad >= 0.5:
                if ad < 0.5:
                    p.drawRoundedRect(quad.boundingRect(), 6, 6)
                else:
                    p.drawPolygon(quad)

            # 倒影（v3.0.40：只画中卡与紧邻，远处的倒影会连成一片暗 smear）
            if ad < 1.5:
                self._draw_reflection(p, pix, quad)

            # 标题（v3.0.40：统一标题带，全排共用一条基线）
            # v3.0.41：「现代极简细字」重设计（用户：「标题一点设计感也没有」）——
            #   去粗体；中卡 12pt + 2px 字距（呼吸感）；统计改全大写小字宽字距的
            #   「标注」风格且更淡；侧卡 9pt 细字、不透明度降到 0.30 随距离衰减。
            # v3.0.42：标题只画中卡与紧邻（ad<1.5，与倒影同界）——密排后 d=±2
            # 的淡标题会与 d=±1 互相叠字，且远端淡字本就是噪音。
            if ad < 1.5:
                p.save()
                p.setOpacity(1.0 if ad < 0.5 else max(0.30, 0.55 - 0.18 * ad))
                f = QFont()
                # v3.0.44：字号随 k 温和放大（封顶 1.35，避免字比卡涨得还快）
                fk = min(self._k(), 1.35)
                f.setPointSize(int(round((12 if ad < 0.5 else 9) * fk)))
                f.setBold(False)                     # 极简风：一律不用粗体
                f.setLetterSpacing(QFont.AbsoluteSpacing, 2.0 if ad < 0.5 else 1.0)
                p.setFont(f)
                p.setPen(QColor(242, 242, 242) if dark else QColor(28, 28, 30))
                name = proj.get("name") or "未命名"
                tgt = (proj.get("target", {}) or {}).get("name") or ""
                txt = name if not tgt else "%s · %s" % (name, tgt)
                brct = quad.boundingRect()
                # v3.0.42：标题槽位——侧卡钳到相邻间距内（密排后卡距 ~105px，
                # 旧的 brct+40=280px 会让相邻标题互相叠字）
                slot = brct.width() + 40 if ad < 0.5 else min(
                    brct.width() + 40, self._gap() * 0.92)
                tr = QRectF(brct.center().x() - slot / 2.0, self._title_y(),
                            slot, TITLE_BAND_H)
                # v3.0.42：超长目标名（如 GAIA J7948…）单行省略号截断，
                # 不再折行压到相邻标题（TextWordWrap 会折成两行）
                fm = QFontMetricsF(f)
                txt = fm.elidedText(txt, Qt.ElideRight, tr.width() * 0.96)
                p.drawText(tr, Qt.AlignHCenter | Qt.AlignTop | Qt.TextSingleLine, txt)
                st = proj.get("stats", {}) or {}
                if ad < 0.5 and st:
                    # 统计：全大写 + 1.5px 字距的「标注」小字，比标题淡一档
                    p.setOpacity(0.48)
                    f2 = QFont()
                    f2.setPointSize(max(8, int(round(8 * min(self._k(), 1.35)))))
                    f2.setBold(False)
                    f2.setLetterSpacing(QFont.AbsoluteSpacing, 1.5)
                    p.setFont(f2)
                    p.setPen(QColor(160, 160, 165) if dark else QColor(110, 110, 115))
                    sub = "%d 帧 · %.1f h · %s" % (
                        st.get("light_frames", 0), st.get("light_hours", 0.0),
                        "/".join(st.get("filters", [])[:4]) or "无滤镜")
                    p.drawText(QRectF(brct.left() - 20, tr.bottom() + 2,
                                      brct.width() + 40, STATS_BAND_H),
                               Qt.AlignHCenter | Qt.AlignTop, sub.upper())
                p.restore()
        p.end()

    def _draw_reflection(self, p, pix, quad):
        """v3.0.36：封面下方倒影（透视版）；v3.0.40 收敛。

        倒影四角由卡片梯形直接镜像而来：上缘 = 卡片下缘（随梯形倾斜），每侧向下
        延伸该侧边高的 35%（v3.0.40：40%→35%，封顶 90→60px）。渐隐由 6 段改
        **3 段且衰减更快**（0.22-0.035k → 0.20-0.06k）——经典 Cover Flow 的倒影
        是克制的短影，不是铺满下半屏的暗块。
        """
        tl, trc, brc, bl = quad[0], quad[1], quad[2], quad[3]
        e_l = bl.y() - tl.y()          # 左侧边高（屏幕像素）
        e_r = brc.y() - trc.y()        # 右侧边高
        if e_l <= 1 or e_r <= 1:
            return
        rk = self._k()                 # v3.0.44：倒影上限随缩放走
        h_l = min(REFLECT_DRAW * rk, e_l * 0.35)
        h_r = min(REFLECT_DRAW * rk, e_r * 0.35)
        top_l = QPointF(bl.x(), bl.y() + 2)
        top_r = QPointF(brc.x(), brc.y() + 2)
        bot_l = QPointF(bl.x(), bl.y() + 2 + h_l)
        bot_r = QPointF(brc.x(), brc.y() + 2 + h_r)
        flip = pix.transformed(QTransform().scale(1, -1))
        fw, fh = flip.width(), flip.height()
        fr = h_l / e_l                 # 倒影覆盖翻转图顶部比例（左右差异可忽略）
        segs = 3
        for k in range(segs):
            f0, f1 = k / segs, (k + 1) / segs
            # 子四边形：左右两条边各自线性插值
            la = QPointF(top_l.x() + (bot_l.x() - top_l.x()) * f0,
                         top_l.y() + (bot_l.y() - top_l.y()) * f0)
            ra = QPointF(top_r.x() + (bot_r.x() - top_r.x()) * f0,
                         top_r.y() + (bot_r.y() - top_r.y()) * f0)
            rb = QPointF(top_r.x() + (bot_r.x() - top_r.x()) * f1,
                         top_r.y() + (bot_r.y() - top_r.y()) * f1)
            lb = QPointF(top_l.x() + (bot_l.x() - top_l.x()) * f1,
                         top_l.y() + (bot_l.y() - top_l.y()) * f1)
            t = QTransform()
            src = QRectF(0.0, f0 * fr * fh, float(fw), (f1 - f0) * fr * fh)
            if not QTransform.quadToQuad(src, QPolygonF([la, ra, rb, lb]), t):
                continue
            p.save()
            p.setOpacity(max(0.0, 0.20 - 0.06 * k))
            p.setTransform(t, False)
            # v3.0.40 修幽灵长影：只画该段的源条带（旧版 drawPixmap(0,0,flip)
            # 把**整张翻转图**经变换投出去——变换只保证 src 条带落在段四边形里，
            # 其余部分被投到段外，3 段叠成 ~140px 的暗色长影，正是用户红圈圈的
            # 「倒影糊成一片」的根因）
            p.drawPixmap(QPointF(0.0, f0 * fr * fh), flip, src)
            p.restore()

    # ---------------- 交互 ---------------- #
    def _tick(self):
        """v3.0.17：固定时长（_anim_dur）的 easeOutCubic 缓动，翻转动画清晰可见。"""
        t = (time.perf_counter() - self._anim_t0) / self._anim_dur
        if t >= 1.0:
            self._offset = self._target
            self._timer.stop()
            # v3.0.55：翻页后索引已换人，按鼠标**真实位置**重算 hover，避免淡蓝框串位
            self._refresh_hover()
            self.update()
            self.currentChanged.emit(self.current_index())
            return
        e = 1.0 - (1.0 - t) ** 3            # easeOutCubic
        self._offset = self._anim_from + (self._target - self._anim_from) * e
        self.update()

    def wheelEvent(self, ev):
        dy = ev.angleDelta().y()
        if dy == 0:
            return
        step = 1 if dy < 0 else -1
        # v3.0.56：一次只翻相邻一页 → 用短时长（跟手）
        self.set_current_index(int(round(self._target)) + step,
                               dur=ANIM_DUR_NEAR)

    def keyPressEvent(self, ev):
        if ev.key() == Qt.Key_Left:
            self.set_current_index(int(round(self._target)) - 1,
                                   dur=ANIM_DUR_NEAR)
        elif ev.key() == Qt.Key_Right:
            self.set_current_index(int(round(self._target)) + 1,
                                   dur=ANIM_DUR_NEAR)
        elif ev.key() in (Qt.Key_Return, Qt.Key_Enter):
            self.itemActivated.emit(self.current_index())
        else:
            super().keyPressEvent(ev)

    def mousePressEvent(self, ev):
        i = self._hit_test(ev.pos())
        if i >= 0:
            # v3.0.56：单击**只负责翻页**（含中卡：已在中间就什么都不做），
            #   打开详情改为**双击**（`mouseDoubleClickEvent`）——单击中卡直接进
            #   详情页太容易误触（翻页时手指/鼠标常常正好落在中卡上）。
            cur = self.current_index()
            if i == cur:
                return
            # v3.0.56：动画时长按**环形距离**给——紧邻 0.15s（跟手），
            #   远处 0.34s（距离大，翻快了等于瞬移、看不清过程）。
            n = len(self._items)
            d = abs(i - cur) if n else 0
            d = min(d, n - d) if n else 0
            self.set_current_index(
                i, dur=(ANIM_DUR_NEAR if d <= 1 else ANIM_DUR_FAR))
            return
        # v3.0.15：点击封面流左 / 右空白区域 → 循环翻页（v3.0.17 起带动画）
        n = len(self._items)
        if n <= 1:
            return
        cx = self.width() / 2.0
        if ev.pos().x() < cx - self.width() * 0.18:
            self._step_cyclic(-1)
        elif ev.pos().x() > cx + self.width() * 0.18:
            self._step_cyclic(1)

    def _step_cyclic(self, d):
        """循环翻页：到头绕回，带动画（v3.0.17）。d=-1 上一页，+1 下一页。

        直接在当前 offset 基础上 ±1（offset 连续、按 n 环绕），因此循环翻页只转一步、
        不再长距离扫过全部封面；动画交给 set_current_index 的 easeOutCubic。
        """
        n = len(self._items)
        if n <= 1:
            return
        self.set_current_index(self._offset + d, animate=True)

    def mouseDoubleClickEvent(self, ev):
        # v3.0.56：双击是**唯一**的「打开详情」入口（单击已改为只翻页）。
        #   先无动画把该卡切到中间（避免详情页打开的项目和眼前看到的不一致），
        #   再发 itemActivated。
        i = self._hit_test(ev.pos())
        if i >= 0:
            self.set_current_index(i, animate=False)
            self.itemActivated.emit(i)

    def leaveEvent(self, ev):
        self._hover = -1
        self.update()

    def mouseMoveEvent(self, ev):
        """v3.0.46：补上 hover 跟踪——`_hover` 之前只有初始化和 leaveEvent 会写，
        从未在移动时更新过，所以「悬停才显形」的中卡边框其实永远不显形。"""
        i = self._hit_test(ev.pos())
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)
            self.update()

    def _refresh_hover(self):
        """v3.0.55：按**鼠标当前真实位置**重算 `_hover`。

        `_hover` 存的是**索引**而不是项目 id——鼠标不动、只滚滚轮翻页时
        `mouseMoveEvent` 根本不会触发，翻页后这个老索引会落到另一张卡上，
        淡蓝框就「串位」到鼠标底下的别的卡上。翻页动画结束时调一次本方法，
        用 `QCursor` 的真实坐标重新命中测试，框就能精确落在鼠标底下那张卡；
        鼠标已移出控件则置 -1（不画）。
        """
        pos = self.mapFromGlobal(QCursor.pos())
        if not self.rect().contains(pos):
            i = -1
        else:
            i = self._hit_test(pos)
        if i != self._hover:
            self._hover = i
            self.setCursor(Qt.PointingHandCursor if i >= 0 else Qt.ArrowCursor)


# ===================================================================== #
# 项目库页（工具条 + Cover Flow + 信息条 + 详情视图切换）
# ===================================================================== #
class ProjectLibraryPage(QWidget):
    """① 项目库页。外部通过 app 访问主窗口（筛选页 / 堆栈页）。"""

    def __init__(self, app=None):
        super().__init__()
        self.app = app
        self.projects = pm.load_library()
        self._sort_key = "modified"
        self._filter_text = ""
        self._detail_index = -1
        self._detail_pid = ""          # v3.0.52：进详情页时记项目 id，返回按 id 恢复焦点
        self._tiles_syncing = False    # v3.0.52：平铺 ↔ 封面流互相同步时的回环守卫
        self._build_ui()
        self.refresh()

    def _msgbox(self, title, text, yes=None, cancel=None, hide_cancel=False):
        """本页统一的 MessageBox 构造入口（v3.0.67：不再裸写 MessageBox）。"""
        return make_message_box(title, text, self, yes=yes, cancel=cancel,
                                hide_cancel=hide_cancel)

    # ---------------- 界面 ---------------- #
    def _build_ui(self):
        root = QVBoxLayout(self)
        # v3.0.29 8pt 栅格：页面留白 = PAD_PAGE(16,8,16,8)——左右 2 格、上下 1 格
        root.setContentsMargins(*M.PAD_PAGE)
        root.setSpacing(M.FRAME_GAP)   # 8：页面框架级（页头 / 正文 / 底栏）

        # 工具条
        bar = QWidget(self)
        bl = QHBoxLayout(bar)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(M.TOOL_GAP)
        self.search_edit = Edit(parent=self, placeholder="搜索项目名 / 天体 / 标签")
        self.search_edit.setFixedWidth(220)
        self.search_edit.textChanged.connect(self._on_search)
        bl.addWidget(self.search_edit)

        self.sort_box = ComboBox(self)
        self.sort_box.addItems(["最近修改", "最近创建", "名称", "总积分"])
        self.sort_box.setFixedWidth(120)
        self.sort_box.currentIndexChanged.connect(self._on_sort)
        bl.addWidget(self.sort_box)

        bl.addStretch(1)
        # v3.0.15：封面流 / 平铺 视图切换
        self.btn_view_flow = PBtn("封面流", FluentIcon.PHOTO, parent=self)
        self.btn_view_tile = PBtn("平铺", FluentIcon.VIEW, parent=self)
        self.btn_view_flow.setFixedHeight(M.CTRL_H)
        self.btn_view_tile.setFixedHeight(M.CTRL_H)
        self.btn_view_flow.clicked.connect(lambda: self._set_view("flow"))
        self.btn_view_tile.clicked.connect(lambda: self._set_view("tiles"))
        bl.addWidget(self.btn_view_flow)
        bl.addWidget(self.btn_view_tile)
        self.btn_new = PBtn("新建项目", FluentIcon.ADD, primary=True, parent=self)
        self.btn_new.clicked.connect(self.new_project)
        self.btn_dup = PBtn("复制", FluentIcon.COPY, parent=self)
        self.btn_dup.clicked.connect(self.duplicate_project)
        self.btn_del = PBtn("删除", FluentIcon.DELETE, parent=self)
        self.btn_del.clicked.connect(self.delete_project)
        # v3.0.26：删除「配置详情」按钮（用户要求）——打开详情仍可双击封面 / 平铺项
        for b in (self.btn_new, self.btn_dup, self.btn_del):
            bl.addWidget(b)
        self.bar = bar          # v3.0.26：进详情页时整条工具条隐藏
        root.addWidget(bar)

        # 浏览 / 详情 两层
        self.stack = QStackedWidget(self)
        try:
            self.stack.setAnimationEnabled(False)   # v3.0.10：全窗口统一无切页动画
        except Exception:
            pass

        browse = QWidget(self)
        bl2 = QVBoxLayout(browse)
        bl2.setContentsMargins(0, 0, 0, 0)
        bl2.setSpacing(M.SECTION_GAP)
        # v3.0.15：封面流 与 平铺 两种预览，用 view_stack 切换
        self.view_stack = QStackedWidget(self)
        try:
            self.view_stack.setAnimationEnabled(False)
        except Exception:
            pass
        self.flow = CoverFlowView(self)
        self.flow.currentChanged.connect(self._on_current_changed)
        self.flow.itemActivated.connect(self.open_detail)
        self.view_stack.addWidget(self.flow)
        # 平铺视图：网格缩略图
        self.tiles = QListWidget(self)
        self.tiles.setObjectName("tileList")   # v3.0.15：用 #id 选择器提高 QSS 优先级
        self.tiles.setViewMode(QListWidget.IconMode)
        self.tiles.setResizeMode(QListWidget.Adjust)
        self.tiles.setSpacing(M.CARD_GAP)   # 16：平铺项之间 = 卡片间距，同级
        self.tiles.setMovement(QListWidget.Static)
        self.tiles.setIconSize(QSize(150, 200))
        self.tiles.itemActivated.connect(self._on_tile_activated)
        # v3.0.52：平铺选中 → 同步给封面流。旧版只有双击（itemActivated）才带索引，
        # 单击选中根本没同步，于是「删除」删的是封面流当前项，不是点中的那个。
        self.tiles.currentItemChanged.connect(self._on_tile_current_changed)
        self.view_stack.addWidget(self.tiles)
        self._apply_tiles_theme()   # v3.0.15：平铺底色与 GUI 主题统一（去掉白底）
        # v3.0.68：平铺是 Qt 原生 QListWidget，自带系统粗滚动条（与另两页的
        # Fluent 细条不一样，用户实测指出）。换成 Fluent 滚动条——统一入口。
        self.tiles_sb = install_fluent_scrollbars(self.tiles)
        bl2.addWidget(self.view_stack, 1)

        self.info_lb = Lbl(BodyLabel, "", self)
        self.info_lb.setWordWrap(True)
        bl2.addWidget(self.info_lb)

        acts = QWidget(self)
        al = QHBoxLayout(acts)
        al.setContentsMargins(0, 0, 0, 0)
        al.setSpacing(M.TOOL_GAP)
        self.btn_to_filter = PBtn("在筛选页打开", FluentIcon.SEARCH, parent=self)
        self.btn_to_filter.clicked.connect(self.open_in_filter_page)
        self.btn_to_stack = PBtn("在堆栈页打开", FluentIcon.PHOTO, parent=self)
        self.btn_to_stack.clicked.connect(self.open_in_stack_page)
        al.addWidget(self.btn_to_filter)
        al.addWidget(self.btn_to_stack)
        al.addStretch(1)
        hint = Lbl(CaptionLabel, "滚轮 / ← → 翻页；点左侧空白向左、点右侧空白向右（循环）；"
                   "点封面选中，再点一次或双击打开详情", self)
        al.addWidget(hint)
        bl2.addWidget(acts)

        # v3.0.15：库首页底部「系统 GPU 检测」入口
        gpu_card = CardWidget(self)
        gl = QHBoxLayout(gpu_card)
        gl.setContentsMargins(*M.PAD_PANEL)
        gl.setSpacing(M.GAP_SM)
        self.gpu_lb = Lbl(CaptionLabel, "系统 GPU 状态：点击「检测」查看", self)
        gl.addWidget(self.gpu_lb, 1)
        self.btn_gpu_detect = PBtn("检测", FluentIcon.SEARCH, parent=self)
        self.btn_gpu_detect.setFixedWidth(72)
        self.btn_gpu_detect.setFixedHeight(M.CTRL_H)
        self.btn_gpu_detect.clicked.connect(self._detect_gpu)
        gl.addWidget(self.btn_gpu_detect)
        bl2.addWidget(gpu_card)
        # v3.0.50：整条隐藏（用户要求）——卡片本身与探测入口都保留，
        # 恢复时只需删掉下面这行、把 _detect_gpu(silent=True) 放回。
        # 隐藏期间不探测：省一次 OpenCV CUDA/OpenCL 枚举，库首页启动更快。
        self.gpu_card = gpu_card
        gpu_card.hide()
        self.stack.addWidget(browse)

        self.detail = ProjectDetailView(self)
        self.detail.onSaved.connect(self._on_detail_saved)
        self.detail.onBack.connect(self._on_detail_back)
        self.stack.addWidget(self.detail)
        # v3.0.49：封面缩略图生成完的回写出口（后台线程 → 项目记录 → 落盘）
        _COVER_FILE_SINKS.append(self._on_cover_file_ready)

        root.addWidget(self.stack, 1)

    # ---------------- 数据 ---------------- #
    def _cur_index(self):
        return self.flow.current_index()

    def _selected_index(self):
        """当前视图里用户**真正选中**的项目索引（v3.0.52 统一出口）。

        平铺视图以 tiles 当前行为准，封面流以 flow 当前项为准——两边由
        `_on_tile_current_changed` / `_build_tiles` 双向同步，所以任意时刻都一致。
        旧版所有入口一律读 `flow.current_project()`，平铺模式下点选项目不会同步
        过去，于是「删除 / 复制 / 在筛选页打开 / 在堆栈页打开」全都作用在封面流
        当前项上（多半是第一个项目），跟用户点中的那个不是同一个。
        """
        if self.view_stack.currentIndex() == 1:      # 1 = 平铺视图
            row = self.tiles.currentRow()
            if row >= 0:
                return row
        return self.flow.current_index()

    def _selected_project(self):
        """当前选中的项目；库页所有「对当前项目」的操作都走这里。"""
        items = self.flow.projects()
        i = self._selected_index()
        return items[i] if 0 <= i < len(items) else None

    def _visible_projects(self):
        q = (self._filter_text or "").strip().lower()
        items = self.projects
        if q:
            def hit(p):
                tg = p.get("target", {}) or {}
                blob = " ".join([str(p.get("name") or ""), str(tg.get("name") or ""),
                                 str(tg.get("constellation") or ""),
                                 " ".join(p.get("tags") or [])]).lower()
                return q in blob
            items = [p for p in items if hit(p)]
        return pm.sort_projects(items, self._sort_key)

    def refresh(self, keep_index=True, focus_pid=None):
        # v3.0.12：重新读盘。原实现只重排内存 self.projects，磁盘上有变化
        #（手工编辑 projects.json / 多入口写入）时界面永远不刷新。
        # 库页所有操作都即时 _save()，内存无未落盘状态，重读安全。
        #
        # v3.0.52：focus_pid 指定「焦点必须落在这个 id 的项目上」。默认排序是
        # modified 降序，详情页里一保存项目就排到列表最前，只按索引恢复必然错位。
        self.projects = pm.load_library()
        items = self._visible_projects()
        idx = self._cur_index() if keep_index else 0
        if focus_pid:
            for _i, _p in enumerate(items):
                if _p.get("id") == focus_pid:
                    idx = _i
                    break
        for p in self.projects:
            pm.project_stats(p)
        self.flow.set_projects(items)
        n = len(self.flow.projects())
        if n:
            idx = min(idx, n - 1)
            self.flow.set_current_index(idx, animate=False)
        self._update_info()
        # v3.0.31：平铺视图不可见时不重建（切到平铺时 _set_view 会补建）。
        # 旧版无论当前在看哪种视图都建一遍全量瓷砖，等于白做一份封面。
        if self.view_stack.currentIndex() == 1:
            self._build_tiles(focus_index=idx)
        self._set_view("flow" if self.view_stack.currentIndex() == 0 else "tiles",
                       silent=True)
        self.btn_to_filter.setEnabled(n > 0)
        self.btn_to_stack.setEnabled(n > 0)
        # v3.0.54：旧封面（v3.0.53 及更早落盘的 240×320）尺寸不足 → 后台重建一次。
        # 只在库页**首次** refresh 时扫一遍（打开详情页 / 保存后另有触发点），
        # 否则每次返回库页都要把所有项目重查一遍尺寸。
        if not getattr(self, "_cover_size_checked", False):
            self._cover_size_checked = True
            for _p in items:
                try:
                    if not pm.cover_file_valid(_p):
                        cover_file_request(_p)
                except Exception:
                    pass

    def _save(self):
        return pm.save_library(self.projects)

    @staticmethod
    def _sky_type(p):
        """天体分类自动判断（v3.0.50）：项目名称 → 目标名 → 星表反查，都落空才用手填值。

        旧版显示的是新建时手填的 target.type，用户基本不会填，于是常年挂个「—」。
        星表（catalog）里 M/NGC/IC 及常见别名都带类型，按名字反查即可；查不到再退回
        手填类型，最后兜底「未分类」。
        """
        tg = p.get("target", {}) or {}
        for q in ((p.get("name") or ""), (tg.get("name") or "")):
            q = (q or "").strip()
            if not q:
                continue
            try:
                info = cat.lookup_object(q)
            except Exception:
                info = None
            if info and info.get("type"):
                return info["type"]
        return (tg.get("type") or "").strip() or "未分类"

    def _update_info(self):
        p = self._selected_project()
        if p is None:
            self.info_lb.setText("共 %d 个项目" % len(self.projects))
            return
        st = pm.project_stats(p)
        gear = p.get("gear", {}) or {}
        # v3.0.50：堆栈结果（有无 / 累计时间 / 新素材）出自输出目录的 stack_result.json，
        # 带 mtime 缓存，滚轮翻页不会反复读盘。
        res = pm.load_stack_result(p)
        # v3.0.71：「已堆栈」不再只看记录在不在 —— stack_result.json 是**累计快照**，
        # 可能记着一堆早已不存在的成品（IC 4996：界面显示已堆栈、文件夹里一个都没有）。
        # 这里按「记录里的成品是否还有真在的」判；东西没了就如实说，不再替它圆场。
        alive, _miss = pm.live_stack_outputs(p, res)
        if not res:
            st_state = "未堆栈"
        elif alive or not (res.get("outputs") or []):
            st_state = "已堆栈"        # 老记录没有 outputs 字段 → 按老口径，不误报
        else:
            st_state = "成品已不在"
        bits = [
            # v3.0.50：开头用项目名称 + 自动识别的天体分类（旧版是「目标：M42（发射星云）」）
            "%s（%s）" % ((p.get("name") or "").strip() or "—", self._sky_type(p)),
            # v3.0.50：状态 = 是否已堆栈（旧版是手填的「进行中」，跟处理进度无关）
            st_state,
            # v3.0.50：「总积分」改名为「素材累计时间」，并并列「堆栈累计时间」
            "素材累计时间 %.2f h" % (st.get("light_hours", 0.0)),
            "堆栈累计时间 %.2f h" % ((res.get("stack_seconds") or 0.0) / 3600.0),
            "滤镜：%s" % (" / ".join(st.get("filters", [])) or "—"),
            # v3.0.30：器材参数界面下线后，信息条改显示「拍摄设备名称」（新建时填写）
            "器材：%s" % (gear.get("telescope") or gear.get("camera_model") or "—"),
            "修改：%s" % (p.get("modified") or "—"),
        ]
        # v3.0.50：帧组里出现了上次堆栈之后的新素材 → 末尾追加提示
        newf = pm.new_material_frames(p, res)
        if newf:
            bits.append("有新素材 %d 帧" % len(newf))
        self.info_lb.setText("　｜　".join(bits))

    # ---------------- 视图：封面流 / 平铺（v3.0.15） ---------------- #
    def _set_view(self, mode, silent=False):
        """切换封面流 / 平铺预览。"""
        if mode == "tiles":
            self.view_stack.setCurrentIndex(1)
            self.btn_view_tile.setEnabled(False)
            self.btn_view_flow.setEnabled(True)
        else:
            self.view_stack.setCurrentIndex(0)
            self.btn_view_flow.setEnabled(False)
            self.btn_view_tile.setEnabled(True)
        if not silent:
            self._build_tiles()

    def _build_tiles(self, focus_index=None):
        """用可见项目列表重建平铺网格（封面缩略 + 名称 + 目标 + 帧数）。

        v3.0.52：重建后**恢复选中行**（缺省取当前选中索引）。旧版 clear() 之后
        不恢复，返回详情页 / 删除项目后平铺视图的焦点一律掉回第一个。
        """
        if focus_index is None:
            focus_index = self.flow.current_index()
        _was_sync = getattr(self, "_tiles_syncing", False)
        self.tiles.clear()
        items = self._visible_projects()
        for idx, p in enumerate(items):
            # 与封面流用同一份固定比例（COVER_W×COVER_H = 3:4）源图，
            # 平铺仅按同比例缩放显示，保证两面封面比例/清晰度一致
            pix = cover_pixmap(p, COVER_W, COVER_H)
            if pix.isNull():
                pix = QPixmap(COVER_W, COVER_H)
                pix.fill(QColor(40, 40, 40))
            tg = p.get("target", {}) or {}
            st = p.get("stats", {}) or {}
            name = p.get("name") or "未命名"
            sub = tg.get("name") or ""
            meta = "%d 帧 · %.1f h" % (st.get("light_frames", 0), st.get("light_hours", 0.0))
            it = QListWidgetItem(QIcon(pix), "%s\n%s\n%s" % (name, sub, meta))
            it.setData(Qt.UserRole, idx)
            self.tiles.addItem(it)
        # v3.0.52：clear() 会把选中清空，这里按 focus_index 补回去
        if self.tiles.count():
            self._tiles_syncing = True
            try:
                self.tiles.setCurrentRow(min(max(0, focus_index), self.tiles.count() - 1))
            finally:
                self._tiles_syncing = _was_sync

    def _on_tile_current_changed(self, cur, _prev):
        """平铺选中变化 → 同步给封面流（v3.0.52）。

        同步后两个视图共享同一个「当前项目」，`_selected_project()` 在任意视图
        下都返回用户点中的那个；封面流当前项变化又会带动信息条刷新。
        """
        if getattr(self, "_tiles_syncing", False) or cur is None:
            return
        idx = cur.data(Qt.UserRole)
        if not isinstance(idx, int):
            return
        self._tiles_syncing = True
        try:
            self.flow.set_current_index(idx, animate=False)
        finally:
            self._tiles_syncing = False

    def _on_tile_activated(self, item):
        idx = item.data(Qt.UserRole)
        if isinstance(idx, int) and 0 <= idx < len(self.flow.projects()):
            self.open_detail(idx)

    # ---------------- 系统 GPU 检测（v3.0.15） ---------------- #
    def _detect_gpu(self, silent=False):
        """探测本机 GPU 加速能力（CUDA / OpenCL），说明两引擎的 GPU 使用范围。

        识别引擎（astro_image_filter）全程 CPU、无 GPU 路径；堆栈引擎（astro_stack）
        有 GPU 旁路，但走 cv2.cuda，需要「带 CUDA 的 OpenCV」——pip 装的 opencv-python
        是 CPU 版，即使有 N 卡也会报 0 个设备。
        """
        try:
            import astro_stack as astack
            info = astack.probe_gpu()
            cuda_n = info.get("cuda_devices", 0)
            cuda_name = info.get("cuda_name") or ""
            ocl = "支持" if info.get("opencl") else "不支持"
            if cuda_n > 0:
                msg = ("CUDA 设备 %d 个（%s）→ 堆栈引擎可走 GPU 旁路；OpenCL %s。"
                       % (cuda_n, cuda_name, ocl))
            else:
                msg = ("CUDA 设备 0 个 → 堆栈引擎将回退 CPU（多半是 pip 的 opencv-python "
                       "为 CPU 版，非显卡驱动问题）。OpenCL %s。" % ocl)
            self.gpu_lb.setText("系统 GPU 状态：%s ｜ 识别引擎 CPU-only；堆栈引擎有 GPU 旁路"
                                % msg)
        except Exception as exc:
            if not silent:
                try:
                    InfoBar.warning("检测失败", "GPU 探测异常：%s" % exc, duration=2400,
                                    position=InfoBarPosition.TOP, parent=self)
                except Exception:
                    pass
            self.gpu_lb.setText("系统 GPU 状态：探测失败（%s）。识别引擎 CPU-only；"
                                "堆栈引擎有 GPU 旁路（需 CUDA 版 OpenCV）" % type(exc).__name__)

    # ---------------- 动作 ---------------- #
    def _on_search(self, _t=None):
        self._filter_text = self.search_edit.text()
        self.refresh(keep_index=False)

    def _on_sort(self, i):
        self._sort_key = ["modified", "created", "name", "integration"][max(0, min(3, i))]
        self.refresh(keep_index=False)

    def _on_current_changed(self, _i):
        self._update_info()

    def _find_index(self, proj):
        for i, p in enumerate(self.projects):
            if p is proj or p.get("id") == proj.get("id"):
                return i
        return -1

    def new_project(self):
        """新建项目（v3.0.30）：先弹悬浮卡片问三件核心信息，再入库并进详情页。

        旧版直接造一个「新建项目 N」的空项目就跳进详情页，用户还得自己找地方
        改名、填素材目录；现在名称 / 拍摄设备名称 / 素材存放位置在卡片里一次问清，
        创建后进详情页并**自动扫描一次**素材目录（不必再点「扫描」）。
        """
        dlg = NewProjectDialog(self.window())
        if dlg.exec() != QDialog.Accepted or not dlg.data:
            return
        d = dlg.data
        # 有搜索过滤时新项目可能不在可见列表里，先清掉过滤再定位（否则会打开错的项目）
        try:
            if self.search_edit.text():
                self.search_edit.blockSignals(True)
                self.search_edit.setText("")
                self.search_edit.blockSignals(False)
                self._filter_text = ""
        except Exception:
            pass
        p = pm.default_project(d["name"])
        p["gear"]["telescope"] = d["telescope"]    # 拍摄设备名称（本页只读显示）
        p["raw_dir"] = d["raw_dir"]                # 素材存放位置 → 帧组卡自动扫描
        # v3.0.47：输出 / 过程目录默认取**原始素材目录**——用户要的是“成品就放
        # 在素材目录里”，不是留空让引擎按帧组首个亮帧目录兜底。只在新建时写
        # 一次；之后界面上改了或清空了都以界面为准，不再自动回填。
        _raw = (d.get("raw_dir") or "").strip()
        if _raw:
            o = p.setdefault("output", {})
            o["dir"] = _raw
            o["process_dir"] = _raw
        self.projects.append(p)
        self._save()
        self.refresh(keep_index=False)
        # v3.0.49：封面缩略图后台生成——新建完立刻进详情页，不等封面
        cover_file_request(p)
        # v3.0.31：按 id 在「排序 + 过滤后」的可见列表里定位刚建的项目。
        # 旧版取列表末位（len-1），而默认按修改时间**降序**排列 → 末位恰恰是
        # 最旧的项目，于是点「创建」后打开的是别人的项目，三要素自然「看不见」。
        k, new_id = 0, p.get("id")
        for i, q in enumerate(self.flow.projects()):
            if q.get("id") == new_id:
                k = i
                break
        self.flow.set_current_index(k, animate=False)
        self.open_detail(k, auto_scan=True)

    def duplicate_project(self):
        src = self._selected_project()
        if src is None:
            return
        import copy
        dst = copy.deepcopy(src)
        dst["id"] = pm.new_id()
        dst["name"] = (src.get("name") or "项目") + " 副本"
        dst["created"] = dst["modified"] = time.strftime("%Y-%m-%d %H:%M")
        for s in dst.get("sessions", []):
            s["id"] = "s" + pm.new_id()[1:]
        self.projects.append(dst)
        self._save()
        self.refresh(keep_index=False)

    def delete_project(self):
        # v3.0.52：改取「当前视图里选中的项目」。旧版读 flow.current_project()，
        # 平铺模式下点选项目不会同步给封面流，删掉的永远是封面流当前项。
        p = self._selected_project()
        if p is None:
            return
        box = self._msgbox("删除项目", "确定删除「%s」？\n（只删除库内记录，磁盘上的照片不受影响）"
                          % (p.get("name") or "未命名"),
                          yes="删除", cancel="取消")
        if not box.exec():
            return
        i = self._find_index(p)
        if i >= 0:
            self.projects.pop(i)
            self._save()
            # v3.0.31：keep_index=True → 光标停在被删位置原来的序号上（即后一个
            # 项目）；旧版 False 会把选中重置到 0，删完直接跳回第一个项目。
            self.refresh(keep_index=True)

    def open_detail(self, index, auto_scan=False):
        """打开项目详情。

        Args:
            auto_scan: True 时详情页载入后自动扫一次帧组（新建项目首次进页用）。
        """
        items = self.flow.projects()
        if not (0 <= index < len(items)):
            return
        proj = items[index]
        self._detail_index = self._find_index(proj)
        # v3.0.52：记住进的是哪个项目（按 id），返回时用它把焦点定位回去
        self._detail_pid = proj.get("id") or ""
        self.detail.load_project(proj, auto_scan=auto_scan)
        # v3.0.49：旧项目（还没有或丢了封面文件）进详情页时后台补一张
        if not pm.cover_file_valid(proj):
            cover_file_request(proj)
        self._enter_detail()

    # ---------------- 详情 / 浏览 切换（v3.0.26） ---------------- #
    def _enter_detail(self):
        """进详情页：切栈 + 隐藏库页工具条（搜索/排序/视图切换/增删那一行）。"""
        self.stack.setCurrentIndex(1)
        try:
            self.bar.hide()
        except Exception:
            pass

    def _leave_detail(self):
        """回浏览页：恢复工具条并刷新列表。

        v3.0.52：把焦点恢复到**进详情页时那个项目**（按 id 定位）。旧版按索引
        恢复，而默认排序是 modified 降序——详情页里只要保存过，项目就排到列表
        最前，索引指向的已经不是刚进去的那个项目了。
        """
        self.stack.setCurrentIndex(0)
        try:
            self.bar.show()
        except Exception:
            pass
        try:
            self.refresh(focus_pid=getattr(self, "_detail_pid", "") or None)
        except Exception:
            pass

    def in_detail(self):
        """当前是否停在项目详情页。"""
        try:
            return self.stack.currentIndex() == 1
        except Exception:
            return False

    def request_leave_detail(self):
        """离开详情页前的统一出口（返回按钮 / 切页 / 关窗都走这里）。

        Returns:
            bool: True 表示可以离开（无改动、已保存或用户选择不保存）；
                  False 表示用户取消，调用方应中止切换。
        """
        if not self.in_detail():
            return True
        try:
            if not self.detail.confirm_leave():
                return False
        except Exception:
            traceback.print_exc()
            return True
        self._leave_detail()
        return True

    def _on_detail_back(self):
        """详情页返回信号（含未保存询问）。

        v3.0.31：request_leave_detail() 内部已经调用 _leave_detail()，这里再调一次
        会让 refresh() 连跑两遍——这是「返回项目库会卡」的直接原因，故去掉重复调用。
        """
        self.request_leave_detail()

    def _on_detail_saved(self, _proj=None):
        self._maybe_rebuild_cover(_proj)
        for p in self.projects:
            pm.project_stats(p)
        self._save()
        # v3.0.31：保存发生在详情页内，此刻库页被详情页盖住、不可见，刷新延后到
        # _leave_detail() 统一做一次，避免「保存刷一遍 + 返回又刷一遍」。
        # 异常分支：若保存不在详情页内发生（理论上不会），则立即刷新。
        if not self.in_detail():
            self.refresh()
        try:
            InfoBar.success("已保存", "项目配置已写入项目库", duration=1800,
                            position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def _maybe_rebuild_cover(self, proj):
        """详情页保存后按需重建封面（v3.0.49）。

        两条：① 有自定义封面 → **每次都重新生成**（用户明确要求）；
        ② 没有 cover_file 或文件已不在 → 补一张。都走后台，保存动作不等它。
        """
        if not isinstance(proj, dict):
            return
        if not ((proj.get("cover") or "").strip() or not pm.cover_file_valid(proj)):
            return
        try:
            cover_file_forget(proj)        # 换了图 / 重新补，允许再排队一次
            cover_file_request(proj)
        except Exception:
            traceback.print_exc()

    def _on_cover_file_ready(self, pid, path, origin, err):
        """封面文件生成完（后台线程）：写回项目记录 → 落盘 → 让封面流重画。"""
        hit = None
        for p in self.projects:
            if (p.get("id") or "") == pid:
                hit = p
                break
        if hit is None:
            return
        # v3.0.49：先记下详情页此刻**本来**是不是脏的。后台补封面写回的三个字段
        # 不是用户改的——不记住就会把「刚打开、什么都没动」的详情页判成有未保存
        # 修改，用户一按返回就被白问一句「是否保存」（自检 _selftest_3026 里更是
        # 直接卡在模态框上）。
        try:
            _d = self.detail
            _dp = (_d.proj or {}) if _d is not None else {}
            _same = bool(self.in_detail()) and _d is not None \
                and (_dp.get("id") or "") == pid
            _was_dirty = bool(_same and _d.is_dirty())
        except Exception:
            _same, _was_dirty = False, False
        hit["cover_file"] = path or ""
        hit["cover_origin"] = origin or ""
        hit["cover_error"] = err or ""
        try:
            self._save()
        except Exception:
            traceback.print_exc()
        # 缓存键含 cover_file，键变了旧缓存自然不命中；这里主动清掉同项目的
        # 旧键，让界面立刻换成新缩略图（不清也不会错，只是多占一点缓存）
        for _k in [k for k in _COVER_CACHE if k and k[0] == pid]:
            _COVER_CACHE.pop(_k, None)
        for v in list(_COVER_VIEWS):
            try:
                v.update()
            except Exception:
                pass
        try:
            self.flow.update()
        except Exception:
            pass
        try:
            if self.in_detail() and self.detail is not None:
                dp = self.detail.proj or {}
                if (dp.get("id") or "") == pid:
                    self.detail._refresh_cover_hint()
        except Exception:
            pass
        if _same and not _was_dirty:
            # 本来干净 → 把「补了封面」这件事排除在未保存修改之外
            try:
                _d._baseline = _d._snapshot()
            except Exception:
                pass

    # ---------------- 与其它页联动 ---------------- #
    def _light_dir(self, proj):
        """亮帧目录：优先处理页 src_dir，其次第一个亮帧组的目录。"""
        d = (proj.get("process", {}) or {}).get("src_dir") or ""
        if d.strip():
            return d.strip()
        for s in proj.get("sessions", []):
            if s.get("kind") == "light" and (s.get("dir") or "").strip():
                return s["dir"].strip()
        return ""

    def open_in_filter_page(self):
        proj = self._selected_project()
        app = self.app
        if proj is None or app is None:
            return
        d = self._light_dir(proj)
        try:
            page = getattr(app, "filter_page", None)
            if page is not None:
                if d:
                    page.input_edit.setText(d)
                app._switch_page("filter")
        except Exception:
            traceback.print_exc()

    def open_in_stack_page(self):
        proj = self._selected_project()
        app = self.app
        if proj is None or app is None:
            return
        cfg = dict(proj.get("process") or {})
        d = self._light_dir(proj)
        if d:
            cfg["src_mode"] = "指定目录"
            cfg["src_dir"] = d
        out = (proj.get("output", {}) or {}).get("dir") or ""
        if out:
            cfg["out_custom"] = True
            cfg["out_dir"] = out
        try:
            page = getattr(app, "stack_page", None)
            if page is not None:
                fn = getattr(page, "apply_config", None)
                if callable(fn):
                    fn(cfg)
                else:
                    page.src_dir_edit.setText(d)
                app._switch_page("stack")
        except Exception:
            traceback.print_exc()

    def refresh_theme_colors(self):
        """供主窗口主题刷新回调（本项目只保留深色，保留接口以兼容调用）。"""
        try:
            self.flow.update()
            self._apply_tiles_theme()  # v3.0.15：主题切换时同步平铺底色
            self._apply_tree_theme()   # v3.0.15：主题切换时同步帧组列表配色
        except Exception:
            pass

    def _apply_tiles_theme(self):
        """平铺网格底色 / 文字强制深色（v3.0.21）。

        原生 QListWidget 在 IconMode 下默认白底黑字，与 Fluent 深色主题冲突；
        用 #tileList id 选择器（优先级高于 qfluentwidgets 类型选择器）明确底色与
        文字色，hover / 选中用半透明高亮，不破坏 Fluent 的渲染。应用只保留深色，
        故写死深色调（不再依赖 isDarkTheme 的构造时序分支）。
        """
        bg = "#2b2b2b"
        item_txt = "#e6e6e6"
        hover = "rgba(255,255,255,0.07)"
        sel = "rgba(96,205,255,0.22)"
        self.tiles.setStyleSheet(
            "#tileList{background-color:%s;border:none;border-radius:6px;}"
            "#tileList::item{color:%s;background-color:%s;border-radius:6px;padding:4px;}"
            "#tileList::item:hover{background-color:%s;}"
            "#tileList::item:selected{background-color:%s;}"
            "#tileList::item:selected{color:%s;}"
            % (bg, item_txt, bg, hover, sel, item_txt))


# ===================================================================== #
# 项目详情：单页栅格表单（v3.0.27）
# ===================================================================== #
def _icon(name):
    """取 FluentIcon 成员，取不到返回 None（不同版本图标名可能不同，不硬崩）。"""
    return getattr(FluentIcon, name, None)


class FormGrid:
    """表单栅格（v3.0.27）：把「标签 + 控件」成列对齐地铺进 QGridLayout。

    列结构 = [标签列][控件列] × pairs：
      · 标签列：定宽 FORM_LABEL_W、右对齐——同行/同卡所有标签右缘齐平；
      · 控件列：stretch=1 等分卡片剩余宽度——控件按列对齐，宽度自适应窗口，
        既不会被拉成长条（旧版按最大宽 + stretch 拉伸的病根），也不会溢出卡片；
      · 行内按钮（识别 / 添加 / 扫描…）一律固定宽度、垂直居中，不参与拉伸。

    同一张卡里所有行共用这个栅格实例，因此三类对齐（标签右缘、控件左缘、
    控件右缘）都是布局系统保证的，不依赖任何人工宽度常量。
    """

    def __init__(self, grid, parent, pairs=1):
        self.g = grid
        self.parent = parent
        self.pairs = max(1, int(pairs))
        self.r = 0
        for c in range(self.pairs * 2):
            if c % 2 == 0:
                self.g.setColumnMinimumWidth(c, FORM_LABEL_W)
            else:
                self.g.setColumnStretch(c, 1)

    # ---- 内部 ---- #
    def _label(self, text, col):
        lb = Lbl(BodyLabel, text, self.parent)
        lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        # 定宽：所有卡片、所有行的标签列都落在同一宽度上（不随文字长短漂移）
        lb.setFixedSize(FORM_LABEL_W, FORM_CTRL_H)
        self.g.addWidget(lb, self.r, col)
        return lb

    def _fit(self, w, col, span):
        """把控件放进控件列：统一行高；开关单独固定尺寸 + 左对齐。"""
        if isinstance(w, SwitchButton):
            # v3.0.32：text / onText / offText 是**三套独立属性**——只清 text 时，
            # 胶囊内仍在绘制 qfluentwidgets 的默认值「On」「Off」，40×24 的宽度
            # 装不下，右缘被切掉半个字（单开关特写里肉眼可见）。三处一并清空。
            w.setText("")
            w.setOnText("")
            w.setOffText("")
            # v3.0.33：宽度由 40 改回 44。v3.0.29 为凑 8pt 整格设 40，但
            # SwitchButton 内部 Indicator 是**硬编码 42×22**、另有 hBox 左边距 2，
            # 至少需要 44px——设 40 会从右侧裁掉 4px，胶囊右端圆角被切平、开启态
            # 圆点右边距从设计值 4px 压到 1px（贴边）。高度 24 保持（内部轨道仍为
            # 20，外层 2px 是留白，不影响比例）。
            w.setFixedSize(M.SW_W, M.GAP_XL)
            # v3.0.31：右对齐——开关右缘与同列输入框 / 下拉框的右缘落在同一条
            # 竖线上。旧版左对齐时开关右侧固定空出 179px（列宽 219 的 82%），
            # 一列里控件右缘在 359 / 180 之间来回跳，肉眼就是「参差不齐」。
            self.g.addWidget(w, self.r, col, 1, span,
                             Qt.AlignRight | Qt.AlignVCenter)
            return w
        try:
            w.setFixedHeight(FORM_CTRL_H)
        except Exception:
            pass
        # 忽略控件自身的 sizeHint（否则长文案的下拉会把所在列撑宽，同卡两列就不等宽了），
        # 列宽完全由栅格的 stretch 均分；最小宽度兜住可用性。
        try:
            w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
            w.setMinimumWidth(FORM_FIELD_MIN_W)
        except Exception:
            pass
        self.g.addWidget(w, self.r, col, 1, span)
        return w

    # ---- 对外 ---- #
    def row(self, fields):
        """铺一行：fields = [(label, widget, weight)]，1 ~ pairs 个字段。

        末字段自动占满该行剩余列宽（所以单字段行会横跨整卡宽度）。
        """
        total = self.pairs * 2
        col = 0
        last = len(fields) - 1
        for i, (text, w, weight) in enumerate(fields):
            if text:
                self._label(text, col)
            col += 1
            span = (total - col) if i == last else 1
            self._fit(w, col, span)
            col += span
        self.r += 1
        return self

    def caption(self, widget, height=18):
        """卡片尾注（无标签，控件列内）——封面来源 / 继承帧组等只读小字。"""
        try:
            widget.setFixedHeight(int(height))
        except Exception:
            pass
        self.g.addWidget(widget, self.r, 1, 1, self.pairs * 2 - 1)
        self.r += 1
        return self

    def full(self, widget):
        """整行铺满（含标签列）——给帧组树这类非表单内容用。"""
        self.g.addWidget(widget, self.r, 0, 1, self.pairs * 2)
        self.r += 1
        return self

    def param(self, items, ncols=3):
        """数值参数行：items = [(小标签, widget), ...] 按 ncols 列等分。

        v3.0.32：**直接铺进主栅格**，不再套独立的子栅格。小标签占主栅格的标签列
        （定宽 FORM_LABEL_W、右对齐），控件占控件列——于是标签右缘 / 控件左缘与
        同卡所有常规行落在同一条竖线上，竖着看是一条列。

        旧实现把参数行整体包进一个 QWidget 再塞到控件列里，子栅格的标签列只有
        FORM_CELL_LABEL_W(44)，于是「温度±℃」标签右缘落在 200、控件左缘落在
        212，比上一行的 144 / 156 整体右移 56px（= 44 + 列距 12），肉眼就是
        「没和上面对齐」。控件仍保底 FORM_CELL_MIN_W，数值不会被截断。
        """
        ncols = max(1, int(ncols))
        for i, (text, w) in enumerate(items):
            c = (i % ncols) * 2
            lb = Lbl(CaptionLabel, text, self.parent)
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lb.setFixedSize(FORM_LABEL_W, FORM_CTRL_H)
            self.g.addWidget(lb, self.r, c)
            try:
                w.setFixedHeight(FORM_CTRL_H)
                w.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Fixed)
                w.setMinimumWidth(FORM_CELL_MIN_W)
            except Exception:
                pass
            self.g.addWidget(w, self.r, c + 1)
            if i % ncols == ncols - 1:
                self.r += 1
        if len(items) % ncols:      # 尾行没放满也要占掉一行
            self.r += 1
        return self

    def section(self, text=""):
        """区块分割线（v3.0.30）：处理卡「堆栈参数 / 器材匹配 / 校准」三段的分界。

        一行 = 小标题 + 一条横线，整行跨满卡片（含标签列）。行高取
        FORM_SECTION_H(28)，与行距 4 相加恰好是行节距 32 —— 分割线占的也是
        「一行」，所以整卡的纵向节奏不被它打断（3029 的行节距断言仍成立）。
        1px 的横线是线条不是留白，不走 4pt 尺寸规则。
        """
        box = QWidget(self.parent)
        box.setObjectName("formSection")
        h = QHBoxLayout(box)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(M.GAP_SM)
        if text:
            h.addWidget(Lbl(CaptionLabel, text, box))
        ln = QFrame(box)
        ln.setObjectName("formDivider")
        ln.setFixedHeight(1)
        ln.setStyleSheet("QFrame#formDivider{background:%s;border:none;}"
                         % DIVIDER_COLOR)
        h.addWidget(ln, 1)
        box.setFixedHeight(FORM_SECTION_H)
        self.full(box)
        return self


class _FoldHeader(QWidget):
    """折叠区块标题行（v3.0.57）：整行可点，右侧给「展开 / 收起」。

    沿用 `FormGrid.section()` 的观感（小标题 + 一条横线，占一整行节距），
    objectName 也仍是 `formSection`——既有排版护栏按它数「处理卡三段分割线」。
    标题 / 横线 / 提示文字都是普通子控件，点它们时鼠标事件会冒泡到本行，
    所以点行内任何位置都能展开 / 收起。
    """

    def __init__(self, parent, text=""):
        super().__init__(parent)
        self._fold = parent
        self.setObjectName("formSection")
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(M.GAP_SM)
        if text:
            h.addWidget(Lbl(CaptionLabel, text, self))
        ln = QFrame(self)
        ln.setObjectName("formDivider")
        ln.setFixedHeight(1)
        ln.setStyleSheet("QFrame#formDivider{background:%s;border:none;}"
                         % DIVIDER_COLOR)
        h.addWidget(ln, 1)
        self.summary = Lbl(CaptionLabel, "", self)
        h.addWidget(self.summary)
        self.hint = Lbl(CaptionLabel, "展开", self)
        self.hint.setStyleSheet("color:%s;" % accent_text_color())
        h.addWidget(self.hint)
        self.setFixedHeight(FORM_SECTION_H)
        self.setCursor(Qt.PointingHandCursor)

    def mousePressEvent(self, e):
        self._fold.toggle()
        super().mousePressEvent(e)


class _FoldBox(QWidget):
    """可折叠表单区块（v3.0.57）：点标题行展开 / 收起，**默认收起**（校准段用）。

    内容区是一份**与外层同构**的 QGridLayout（pairs*2 列、偶数列定宽
    FORM_LABEL_W、奇数列 stretch=1、外边距 0、列距行距与外层一致），因此展开后
    标签右缘 / 控件左缘与外层常规行严格落在同一条竖线上——若另起一个带内边距的
    子容器，整块会右移，肉眼就是「没和上面对齐」（v3.0.32 修的正是这个）。

    收起用 `setVisible(False)`：布局不给隐藏件分配几何，所以折叠时内容区的
    坐标 / 宽高**不可测**——既有排版护栏要量校准段控件，须先 `set_collapsed(False)`。
    """

    def __init__(self, parent, text="", pairs=1, collapsed=True):
        super().__init__(parent)
        self.setObjectName("formFold")
        v = QVBoxLayout(self)
        v.setContentsMargins(0, 0, 0, 0)
        v.setSpacing(0)
        self.head = _FoldHeader(self, text)
        v.addWidget(self.head)
        self.body = QWidget(self)
        g = QGridLayout(self.body)
        g.setContentsMargins(0, 0, 0, 0)
        g.setHorizontalSpacing(FORM_COL_GAP)
        g.setVerticalSpacing(FORM_ROW_GAP)
        v.addWidget(self.body)
        self.form = FormGrid(g, parent, pairs=pairs)
        self._collapsed = None
        self.set_collapsed(bool(collapsed))

    def set_collapsed(self, on):
        """收起 / 展开：收起时内容区隐藏（不留白、不占位）。"""
        on = bool(on)
        self._collapsed = on
        self.body.setVisible(not on)
        try:
            self.head.hint.setText("展开" if on else "收起")
        except Exception:
            pass

    def is_collapsed(self):
        return bool(self._collapsed)

    def toggle(self):
        self.set_collapsed(not self._collapsed)

    def set_summary(self, text):
        """标题行右侧的只读摘要（如「暗平 关」）——折叠时也看得见关键状态。"""
        try:
            self.head.summary.setText(text or "")
        except Exception:
            pass


class _BtnRow(QWidget):
    """行内「控件 + 固定宽按钮」组合（天体名 + 识别 / 目录 + 浏览）。

    组合体整体占满控件列，内部输入框自适应、按钮固定宽度——按钮再也不会
    被布局抻成长条（旧版「扫描 / 删除选中」被拉成巨型条的根因）。
    """

    def __init__(self, parent, field, buttons, gap=M.INLINE_GAP):
        super().__init__(parent)
        h = QHBoxLayout(self)
        h.setContentsMargins(0, 0, 0, 0)
        h.setSpacing(gap)
        h.addWidget(field, 1)
        for b in buttons:
            h.addWidget(b, 0)
        self.field = field


class NewProjectDialog(MaskDialogBase):
    """新建项目悬浮卡片（v3.0.30）。

    屏幕正中弹出：半透明遮罩 + 居中圆角卡片 + 投影 + 淡入（MaskDialogBase 自带），
    卡内只问三件核心信息——**素材存放位置 / 项目名称 / 拍摄设备名称**（v3.0.38
    起素材位置排第一），其中名称与素材位置必填，素材目录必须真实存在。
    点「创建」后由调用方写库、进入详情页并自动扫描。

    v3.0.38 自动带出
    ----------------
    选好（或手敲）素材目录后立即做两件事，且都遵守「**不覆盖手填**」——
    当前为空、或内容仍是上次自动填的值时才改写，用户手动改过就不再动：
      · 项目名称 ← 文件夹名（`os.path.basename`）；
      · 拍摄设备名称 ← 目录里**第一个 FITS** 的头，按 INSTRUME → TELESCOP →
        CAMERA 取第一个非空值（见 pm.probe_device_name，只读头块不读像素）。
    探不到设备型号就留空——**该字段已取消必填**，留空照样能创建。

    用法：
        dlg = NewProjectDialog(self)
        if dlg.exec() == QDialog.Accepted:
            d = dlg.data      # {"name": str, "telescope": str, "raw_dir": str}
    """

    CARD_W = 480        # 卡片宽（4pt 半格）

    def __init__(self, parent=None):
        super().__init__(parent)
        self.data = None
        # v3.0.38：记录「上一次自动填进去的值」，用于实现「不覆盖手填」——
        # 只有格子为空、或内容仍等于上次自动值时才改写，用户手动改过就不再动
        self._auto_name = ""
        self._auto_dev = ""
        self._build()

    # ---------------- 界面 ---------------- #
    def _build(self):
        # 卡片底板：id 选择器只命中卡片本体（centerWidget），不波及卡内的 Fluent
        # 控件——避免 v3.0.12 那个「父级 setStyleSheet 污染整棵子树」的老坑。
        self.widget.setObjectName("centerWidget")
        self.widget.setFixedWidth(self.CARD_W)
        self.widget.setStyleSheet(
            "QFrame#centerWidget{background-color:%s;border:1px solid %s;"
            "border-radius:10px;}" % (PANEL_BG, PANEL_BORDER))
        try:
            # MaskDialogBase 只 addWidget 未给对齐，定宽卡片会贴左，这里强制居中
            self._hBoxLayout.setAlignment(self.widget, Qt.AlignCenter)
        except Exception:
            pass

        v = QVBoxLayout(self.widget)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, "新建项目", self.widget))

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(FORM_COL_GAP)
        grid.setVerticalSpacing(FORM_ROW_GAP)
        v.addLayout(grid)
        fg = FormGrid(grid, self.widget, pairs=1)

        # v3.0.38：**素材存放位置提到第一行**——选完目录会自动带出项目名与
        # 设备名，所以它必须是第一个填的东西，否则「自动填」根本没机会触发。
        self.e_dir = Edit("", self.widget,
                          placeholder="放原始帧的文件夹（创建后自动扫描）")
        # 素材位置在 _BtnRow 里（不在栅格直接子件上），高度要自己统一
        self.e_dir.setFixedHeight(FORM_CTRL_H)
        b_pick = TTBtn(_icon("FOLDER"), parent=self.widget)
        b_pick.setObjectName("formIconBtn")
        b_pick.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        b_pick.setToolTip("选择素材存放位置（自动带出项目名与设备名）")
        b_pick.clicked.connect(self._pick_dir)
        # 手敲 / 粘贴路径也要自动带出，不能只认「点按钮」那一条路
        self.e_dir.editingFinished.connect(self._apply_dir_from_text)
        fg.row([("素材存放位置 *", _BtnRow(self.widget, self.e_dir, [b_pick]), 1)])

        self.e_name = Edit("", self.widget, placeholder="如 M42 窄带 SHO")
        fg.row([("项目名称 *", self.e_name, 1)])

        # v3.0.38：**拍摄设备名称取消必填**（标签去掉星号）。选目录时会自动从
        # 素材里第一个 FITS 的头探 INSTRUME/TELESCOP/CAMERA；探不到就留空，
        # 用户可手填，也可以就空着创建。
        self.e_dev = Edit("", self.widget,
                          placeholder="如 ZWO Seestar S30 Pro（可留空）")
        fg.row([("拍摄设备名称", self.e_dev, 1)])

        # 校验提示：用原生 QLabel + QSS（Fluent 的 Label 会被全局样式表夺走颜色）
        self.lb_err = QLabel("", self.widget)
        self.lb_err.setFixedHeight(M.GAP_XL)      # 24：常驻占位，出错时卡片高度不跳
        self.lb_err.setStyleSheet("color:%s;background:transparent;" % ERR_COLOR)
        v.addWidget(self.lb_err)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        row.addStretch(1)
        b_cancel = PBtn("取消", parent=self.widget)
        b_cancel.setFixedHeight(M.CTRL_H)
        b_cancel.clicked.connect(self.reject)
        b_ok = PBtn("创建", _icon("ACCEPT"), primary=True, parent=self.widget)
        b_ok.setObjectName("btnNewProjectOk")     # 供自检定位
        b_ok.setFixedHeight(M.CTRL_H)
        b_ok.setToolTip("创建项目并进入配置详情（自动扫描素材目录）")
        b_ok.clicked.connect(self._accept)
        row.addWidget(b_cancel)
        row.addWidget(b_ok)
        v.addLayout(row)
        self.b_ok = b_ok
        self.setClosableOnMaskClicked(True)
        try:
            self.e_dir.setFocus()      # v3.0.38：第一行是素材位置，光标落这里
        except Exception:
            pass

    # ---------------- 自动带出（v3.0.38） ---------------- #
    def _apply_dir_from_text(self):
        """手敲 / 粘贴路径时也自动带出（只有确实是有效目录才探，避免误触发）。"""
        d = self.e_dir.text().strip()
        if d and os.path.isdir(d):
            self._apply_dir(d)

    def _apply_dir(self, d):
        """选好素材目录后：项目名取文件夹名，设备名从第一个 FITS 的头里探。

        两个名字都会先剥掉 `_sub` 这类尾巴（v3.0.39，`pm.strip_name_suffix`），
        但只剥**已知后缀**且只剥最后一段——`M42_窄带_SHO`、`ASI2600MM_Pro`
        这类不会被误砍。

        两个格子都遵守「**不覆盖手填**」：当前为空、或内容仍是上次自动填的值时
        才改写；用户一旦手动改过，换目录也不再动它——否则会冲掉已有的输入。
        设备名探不到就什么都不做（留空），不报错。
        """
        # v3.0.39：剥掉 _sub 这类帧类型尾巴（只认已知后缀，M42_窄带_SHO 不受影响）
        base = pm.strip_name_suffix(os.path.basename(os.path.normpath(d)))
        if base:
            cur = self.e_name.text().strip()
            if not cur or cur == self._auto_name:
                self.e_name.setText(base)
                self._auto_name = base
        dev = pm.probe_device_name(d)
        if dev:
            cur = self.e_dev.text().strip()
            if not cur or cur == self._auto_dev:
                self.e_dev.setText(dev)
                self._auto_dev = dev

    # ---------------- 动作 ---------------- #
    def _pick_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择素材存放位置",
                                             self.e_dir.text().strip())
        if d:
            self.e_dir.setText(d)
            self.lb_err.setText("")
            self._apply_dir(d)

    def _warn(self, msg):
        self.lb_err.setText(msg)
        return None

    def _accept(self):
        """校验通过后收下数据并关闭卡片（校验不过不关闭）。

        v3.0.38：**拍摄设备名称不再是必填项**——探不到型号时留空也能创建，
        详情页页头那行就显示空。仍然必填的只剩项目名称与素材存放位置。
        """
        name = self.e_name.text().strip()
        dev = self.e_dev.text().strip()
        raw = self.e_dir.text().strip()
        if not name:
            return self._warn("请填写项目名称")
        if not raw:
            return self._warn("请填写素材存放位置")
        if not os.path.isdir(raw):
            return self._warn("素材存放位置不是有效目录：%s" % raw)
        self.data = {"name": name, "telescope": dev, "raw_dir": raw}
        self.accept()


class ScreenPresetDialog(MaskDialogBase):
    """筛选参数三档自定义悬浮卡片（v3.0.34）。

    从处理卡「筛选参数」下拉框右侧的灰色齿轮进入：遮罩 + 居中卡片 + 淡入
    （均由 MaskDialogBase 提供），卡内把严格 / 适中 / 粗略**三档并排成三列**，
    左边一列是参数名（沿用识别页 PARAM_GROUPS 的措辞，不自创），每格一个输入框，
    改完点「保存」落盘。

    语义约定
    --------
    · 允许留空的两项：「FWHM 上限」（留空 = 关闭上限判据，值取 None，与内置
      「粗略」档一致）与「拉线占比上限」（留空 = 不判拉线占比）；
      其余留空一律视为非法，保存时点名报错。
    · 「拉线检出」是拉线判据的**总开关**（v3.0.36）：某档关掉后，该档的三个
      拉线参数格隐藏。隐藏的是**格子**不是整行——行位置保留，三列不会错位，
      另外两档的值照常可见可比；格内旧值不清空，再打开开关还在。
      保存时对隐藏格只收「本来就合法」的值，空值 / 非法值直接忽略
      （回退内置默认），不会因为「看不见」而误报必填错误。
    · 「恢复默认」只把格子填回**内置默认值**，不落盘，仍需点「保存」。
    · 保存只写「与内置默认不同的项」（见 pm.save_screen_presets），所以内置默认
      以后继续演进时，用户没动过的参数会自动跟上，不会被一份全量快照锁死。
    · 落盘位置：`config_dir()/screen_presets.json`（全局共享，所有项目共用一套）。

    用法：
        dlg = ScreenPresetDialog(self.window())
        if dlg.exec() == QDialog.Accepted:
            ...        # 值已落盘，调用方刷新 tooltip 即可
    """

    CARD_W = 780        # 卡片宽（4pt 半格）：1 参数名列 + 3 档值列
    # 参数名列宽。**按实测字宽定**：最长名是「FWHM 上限 (px)」/「FWHM 下限 (px)」
    # （半角括号 + 空格），真机字体下各占 168px；148 装不下，而右对齐的定宽
    # QLabel 溢出时从**左侧**裁字（真机 8× 特写下「FWHM 上限 (px)（可留空）」
    # 显示成「M 上限 (px)（可留空）」）。176 = 22×8 落在 8pt 主格上，留 8px 呼吸位。
    # 列宽合计 176 + 12 + 3×150 = 638 ≤ 卡片可用宽（780 − 2×20 = 740），余量充足。
    LABEL_W = 176
    VALUE_COL_MIN_W = 150   # 单档值列最小宽（放得下 0.0005 / 21.375）

    _SPEC_BY_KEY = dict((s[0], s) for s in pm.SCREEN_PARAM_SPECS)

    def __init__(self, parent=None):
        super().__init__(parent)
        self._levels = list(pm.SCREEN_LEVELS.keys())   # strict / balanced / coarse
        self._cells = {}        # (key, level) -> LineEdit
        # (key, level) -> SwitchButton（v3.0.36 起有两行开关：elong / trail，
        # 所以必须按 (键, 档) 索引，不能只按档位）
        self._switches = {}
        self._build()

    # ---------------- 数值格式化 ---------------- #
    @staticmethod
    def _fmt(value, kind):
        """把值转成输入框里的文本：整数不带小数点；小数保留有效位、至少一位。

        6.0 → "6.0"（不是 "6"，看得出是浮点项）/ 0.9 → "0.9" / 0.0005 → "0.0005"。
        """
        if kind == "int":
            return str(int(value))
        s = ("%.6f" % float(value)).rstrip("0").rstrip(".")
        return s if "." in s else s + ".0"

    # ---------------- 界面 ---------------- #
    def _build(self):
        # 卡片底板：id 选择器只命中卡片本体，不波及卡内 Fluent 控件
        # （v3.0.12「父级 setStyleSheet 污染整棵子树」的老坑）
        self.widget.setObjectName("centerWidget")
        self.widget.setFixedWidth(self.CARD_W)
        self.widget.setStyleSheet(
            "QFrame#centerWidget{background-color:%s;border:1px solid %s;"
            "border-radius:10px;}" % (PANEL_BG, PANEL_BORDER))
        try:
            # MaskDialogBase 只 addWidget 未给对齐，定宽卡片会贴左，这里强制居中
            self._hBoxLayout.setAlignment(self.widget, Qt.AlignCenter)
        except Exception:
            pass

        v = QVBoxLayout(self.widget)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, "筛选参数 · 档位自定义", self.widget))
        cap = Lbl(CaptionLabel,
                  "识别引擎的坏帧剔除判据，按档位分组。改动保存后立即生效"
                  "（重新扫描 / 一键执行时按所选档位取值）；"
                  "「FWHM 上限」「拉线占比上限」可留空＝不判该条。"
                  "关掉某档「拉线检出」后，该档三个拉线参数自动隐藏。", self.widget)
        cap.setStyleSheet("color:%s;" % HINT_COLOR)
        v.addWidget(cap)

        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(FORM_COL_GAP)
        grid.setVerticalSpacing(FORM_ROW_GAP)
        grid.setColumnMinimumWidth(0, self.LABEL_W)
        for i in range(len(self._levels)):
            grid.setColumnMinimumWidth(i + 1, self.VALUE_COL_MIN_W)
            grid.setColumnStretch(i + 1, 1)
        v.addLayout(grid)

        # 列头：三档档位名（居中，与下面的值列同宽）
        for i, lv in enumerate(self._levels):
            lb = Lbl(StrongBodyLabel, pm.SCREEN_LEVELS[lv], self.widget)
            lb.setObjectName("presetLevelHead")
            lb.setAlignment(Qt.AlignCenter)
            lb.setFixedHeight(M.GAP_XL)
            grid.addWidget(lb, 0, i + 1)

        eff = pm.screen_presets_effective()
        for r, (key, name, kind, allow_blank) in enumerate(
                pm.SCREEN_PARAM_SPECS, start=1):
            # 标签不加「（可留空）」后缀：定宽 LABEL_W 的右对齐 QLabel 会把超出的
            # 部分从**左侧**裁掉（真机 8× 特写下「FH」两个字母直接消失）。留空语义
            # 由上方说明行 + 该列输入框自己的 placeholder 表达，更靠近操作点。
            lb = Lbl(BodyLabel, name, self.widget)
            lb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            lb.setFixedSize(self.LABEL_W, FORM_CTRL_H)
            grid.addWidget(lb, r, 0)

            if kind == "bool":
                # 布尔项用开关（复用 v3.0.32 的三处文本清空规则，否则胶囊里
                # 会残留 qfluentwidgets 默认的 On/Off 并右端裁字）
                for i, lv in enumerate(self._levels):
                    sw = SwitchButton(self.widget)
                    sw.setText("")
                    sw.setOnText("")
                    sw.setOffText("")
                    sw.setFixedSize(M.SW_W, M.GAP_XL)
                    sw.setChecked(bool(eff.get(lv, {}).get(key, True)))
                    sw.setToolTip("「%s」档是否启用该项判据" % pm.SCREEN_LEVELS[lv])
                    self._switches[(key, lv)] = sw
                    if key == "elong":
                        # 拉线总开关：关掉就把**该档**的三个拉线参数格藏起来
                        sw.checkedChanged.connect(
                            lambda _c, lv=lv: self._sync_elong(lv))
                    box = QWidget(self.widget)
                    box.setFixedHeight(FORM_CTRL_H)
                    h = QHBoxLayout(box)
                    h.setContentsMargins(0, 0, 0, 0)
                    h.addStretch(1)
                    h.addWidget(sw)
                    h.addStretch(1)     # 居中：与上下行的输入框同列宽
                    grid.addWidget(box, r, i + 1)
                continue

            for i, lv in enumerate(self._levels):
                e = LineEdit(self.widget)
                e.setObjectName("presetCell")
                e.setFixedHeight(FORM_CTRL_H)
                e.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
                # 校验器只拦「形状」（负号、字母），语义范围留给保存时统一报错，
                # 免得用户想输 0.85 时被中途吞掉按键
                if kind == "int":
                    e.setValidator(QIntValidator(0, 1000000, e))
                else:
                    dv = QDoubleValidator(0.0, 100.0, 6, e)
                    dv.setNotation(QDoubleValidator.StandardNotation)
                    e.setValidator(dv)
                if allow_blank:
                    # 「留空」的提示放在输入框内：正对着需要留空的那一格，
                    # 比塞进标签（会被裁）或只写在上方说明里都更好找
                    e.setPlaceholderText("留空＝不判")
                e.setText("")
                self._cells[(key, lv)] = e
                grid.addWidget(e, r, i + 1)

        # 初值统一走 _fill：它会把 None 渲染成空文本（「粗略」档的 FWHM 上限
        # 就是 None＝关闭上限），不必在每个分支里各写一遍空值判断
        self._fill(eff)

        # 错误提示：原生 QLabel + QSS（Fluent 的 Label 颜色会被全局样式表夺走）
        self.lb_err = QLabel("", self.widget)
        self.lb_err.setObjectName("presetErr")
        self.lb_err.setFixedHeight(M.GAP_XL)     # 常驻占位，出错时卡片高度不跳
        self.lb_err.setStyleSheet("color:%s;background:transparent;" % ERR_COLOR)
        v.addWidget(self.lb_err)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(M.GAP_SM)
        b_reset = PBtn("恢复默认", parent=self.widget)
        b_reset.setObjectName("btnPresetReset")
        b_reset.setFixedHeight(M.CTRL_H)
        b_reset.setToolTip("把三档全部填回内置默认值（还需点「保存」才写入）")
        b_reset.clicked.connect(self._restore)
        b_cancel = PBtn("取消", parent=self.widget)
        b_cancel.setFixedHeight(M.CTRL_H)
        b_cancel.clicked.connect(self.reject)
        b_ok = PBtn("保存", _icon("ACCEPT"), primary=True, parent=self.widget)
        b_ok.setObjectName("btnPresetSave")
        b_ok.setFixedHeight(M.CTRL_H)
        b_ok.setToolTip("校验通过后写入配置，所有项目共用")
        b_ok.clicked.connect(self._save)
        row.addWidget(b_reset)
        row.addStretch(1)
        row.addWidget(b_cancel)
        row.addWidget(b_ok)
        v.addLayout(row)
        self.setClosableOnMaskClicked(True)

    # ---------------- 动作 ---------------- #
    def _fill(self, data):
        """把一份 {level: {key: value}} 写进所有格子（None → 空文本）。"""
        for (key, lv), e in self._cells.items():
            kind = self._SPEC_BY_KEY[key][2]
            val = (data.get(lv) or {}).get(key)
            e.setText("" if val is None else self._fmt(val, kind))
        for (key, lv), sw in self._switches.items():
            sw.setChecked(bool((data.get(lv) or {}).get(key, True)))
        # 开关状态可能随填充变了（内置「粗略」档的「拉线检出」默认就是关的），
        # 显隐必须跟着走——_restore() 也走这条路
        for lv in self._levels:
            self._sync_elong(lv)

    def _sync_elong(self, lv):
        """按「拉线检出」开关显隐**该档**的三个拉线参数格（v3.0.36）。

        隐藏的是格子而不是整行：行在栅格里的位置保留，所以三档的列宽、行距
        都不跳，另外两档的值照常可见可比。格内文本不动——再打开开关还在。
        """
        sw = self._switches.get(("elong", lv))
        if sw is None:
            return
        on = bool(sw.isChecked())
        for key in pm.ELONG_KEYS:
            e = self._cells.get((key, lv))
            if e is not None:
                e.setVisible(on)

    def _restore(self):
        """恢复默认：只改格子里的值，不落盘（仍需点保存）。"""
        self._fill(pm.SCREEN_PRESETS_DEFAULT)
        self.lb_err.setText("已填回内置默认值，点「保存」后生效")

    def _collect(self):
        """读出并校验全部 36 格。返回 (data, "") 或 (None, 错误文案)。

        12 项参数 × 3 档：其中 2 项是开关（6 个），10 项数值（30 个输入框）。
        """
        out = {}
        for lv in self._levels:
            name_lv = pm.SCREEN_LEVELS[lv]
            one = {}
            for key, name, kind, allow_blank in pm.SCREEN_PARAM_SPECS:
                if kind == "bool":
                    one[key] = bool(self._switches[(key, lv)].isChecked())
                    continue
                e = self._cells[(key, lv)]
                txt = e.text().strip()
                # 用 isHidden() 而不是 isVisible()：前者只认「被显式隐藏」，
                # 不受父窗口是否显示影响；用后者会在弹框还没 show 时把全部格子
                # 误判成隐藏（离屏自检就是这么红的）。
                if e.isHidden():
                    # 该档「拉线检出」已关闭 → 格子不显示、也不参与报错。
                    # 合法值仍原样保留（再打开开关时还在）；空值 / 非法值直接
                    # 忽略，回退内置默认——不能因为「看不见」就报必填错误。
                    if txt:
                        try:
                            v = int(txt) if kind == "int" else float(txt)
                        except ValueError:
                            v = None
                        lo, hi = pm.SCREEN_PARAM_RANGES[key]
                        if v is not None and lo <= v <= hi:
                            one[key] = v
                    continue
                if not txt:
                    if allow_blank:
                        one[key] = None
                        continue
                    return None, "「%s」档的「%s」不能留空" % (name_lv, name)
                if kind == "int":
                    try:
                        one[key] = int(txt)
                    except ValueError:
                        return None, "「%s」档的「%s」必须是整数，当前填的是 %s" \
                            % (name_lv, name, txt)
                else:
                    try:
                        one[key] = float(txt)
                    except ValueError:
                        return None, "「%s」档的「%s」必须是数字，当前填的是 %s" \
                            % (name_lv, name, txt)
                lo, hi = pm.SCREEN_PARAM_RANGES[key]
                if not (lo <= one[key] <= hi):
                    return None, "「%s」档的「%s」超出范围：应在 %s ~ %s 之间" \
                        % (name_lv, name, self._fmt(lo, kind), self._fmt(hi, kind))
            # 交叉校验：下限不能超过上限（上限留空＝不判上限，跳过）
            if one.get("fwhm_max") is not None and one["fwhm_min"] > one["fwhm_max"]:
                return None, "「%s」档的 FWHM 下限 %s 不能大于上限 %s" \
                    % (name_lv, self._fmt(one["fwhm_min"], "float"),
                       self._fmt(one["fwhm_max"], "float"))
            out[lv] = one
        return out, ""

    def _save(self):
        data, err = self._collect()
        if data is None:
            self.lb_err.setText(err)
            return
        if not pm.save_screen_presets(data):
            self.lb_err.setText("写入配置失败——配置目录不可写？")
            return
        self.accept()


class ProjectDetailView(QWidget):
    """单个项目的详细配置（v3.0.30 结构重构：三卡合并入处理卡）。

    顶部项目头（返回 / 面包屑 / 项目名 / 状态 / 保存），下方所有配置平铺在一页：
    概览、器材全宽卡片（一行 3~5 个字段），校准 + 输出半宽并排，
    处理（40%）与帧组（60%，树限高内嵌）底部并排——常规最大化窗口不用滚轮看全。
    配置项按深空拍摄的实际流程组织：概览 → 器材 → 校准 → 输出 → 处理 + 帧组。
    """

    onSaved = Signal(object)   # 保存成功，回传 project dict
    onBack = Signal()          # 返回库浏览

    STATUS = ["进行中", "已完成", "搁置"]

    def __init__(self, lib=None):
        super().__init__()
        self.lib = lib
        self.proj = None
        self._w = {}
        self._baseline = None      # v3.0.26：未保存修改判断基线（界面值快照）
        # v3.0.57：新建项目首次扫描后自动定「使用暗平」的一次性开关——
        # 只由 load_project(auto_scan=True) 置位，_on_scan_done 里消费并清位；
        # 已建项目不置位，用户手工设过的值不会被改。
        self._auto_calib = False
        # v3.0.30：封面改由页头图标按钮管理，路径存这里（不再是一个输入框控件）
        self._cover_path = ""
        self._build_ui()
        # v3.0.22：ESC 返回项目库。WidgetWithChildrenShortcut 保证只在详情页
        # 可见且焦点落在本页内时触发，不影响筛选/堆栈页的同键行为。
        try:
            from PySide6.QtGui import QKeySequence, QShortcut
            sc = QShortcut(QKeySequence("Escape"), self)
            sc.setContext(Qt.WidgetWithChildrenShortcut)
            sc.activated.connect(self.onBack.emit)
        except Exception:
            pass

    # ---------------- 骨架 ---------------- #
    def _build_ui(self):
        """单页紧凑布局（v3.0.26 版式重排）。

        头部只留「返回 + 面包屑 + 项目名」（只读标题）——项目名输入框移到概览卡、
        状态显示与保存按钮从此行移除；正文三段：
        概览 | 器材 | 校准 三列并排 → 帧组整行 → 处理 | 输出 并排；
        底部操作栏 = 保存 + 一键执行本项目（保存在一键执行左侧）。
        QScrollArea 仅作小窗口兜底。
        """
        root = QVBoxLayout(self)
        # v3.0.29 8pt 栅格：页面留白 PAD_PAGE(16,8,16,8)；
        # 页头 / 正文 / 底栏同属「一个项目详情」，间距用 FRAME_GAP(8)——比卡距(16)紧。
        root.setContentsMargins(*M.PAD_PAGE)
        root.setSpacing(M.FRAME_GAP)

        # ---------------- 页头 ---------------- #
        head = QWidget(self)
        hl = QHBoxLayout(head)
        hl.setContentsMargins(0, 0, 0, 0)
        hl.setSpacing(M.GAP_SM)
        b_back = TTBtn(_icon("LEFT_ARROW") or _icon("BACK"), parent=self)
        b_back.setToolTip("返回项目库（Esc）")
        b_back.clicked.connect(self.onBack.emit)
        hl.addWidget(b_back)
        # v3.0.22：面包屑「项目库 /」，点文字也可返回——详情属于库的上下文，
        # 返回语义永远指向库（不设顶级页）
        self.crumb_lib = Lbl(CaptionLabel, "项目库 /", self)
        self.crumb_lib.setCursor(Qt.PointingHandCursor)
        self.crumb_lib.setToolTip("返回项目库（Esc）")
        self.crumb_lib.installEventFilter(self)
        hl.addWidget(self.crumb_lib)

        # v3.0.30：项目名搬到页头并「大一号」（14 → 18px），只读显示。
        # 用原生 QLabel + QFont，而不是 Fluent 的 Label——Fluent Label 的字号由
        # 全局 QSS 的 font 简写锁定，setFont / setStyleSheet 都会被其覆盖。
        self.head_name = QLabel("未命名项目", self)
        f_head = self.head_name.font()
        f_head.setPixelSize(18)
        f_head.setBold(True)
        self.head_name.setFont(f_head)
        self.head_name.setStyleSheet("color:#e6e6e6;background:transparent;")
        hl.addWidget(self.head_name)

        # 拍摄设备名（次级色）：新建卡片里填的 gear.telescope，本页只显示不编辑
        self.head_gear = QLabel("", self)
        self.head_gear.setStyleSheet("color:#9a9a9a;background:transparent;")
        hl.addWidget(self.head_gear)

        # 封面：图标按钮，点一下直接开文件选择框（图片 / 单帧 FITS 都能当封面）
        self.b_cover = TTBtn(_icon("PHOTO"), parent=self)
        self.b_cover.setObjectName("btnCoverPick")     # 供自检定位
        self.b_cover.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        self.b_cover.clicked.connect(self._pick_cover)
        hl.addWidget(self.b_cover)

        hl.addStretch(1)
        # v3.0.27：帧数 / 积分 / 滤镜统计（只读摘要，超宽省略号，全文进 tooltip）
        self._w["stat"] = Lbl(CaptionLabel, "", self)
        hl.addWidget(self._w["stat"])
        root.addWidget(head)

        # ---------------- 正文：帧组整行 → 处理 | 输出 并排 ---------------- #
        body = QWidget(self)
        bv = QVBoxLayout(body)
        bv.setContentsMargins(0, 0, 0, 0)
        bv.setSpacing(M.SECTION_GAP)
        c_frames = self._card("帧组", self._page_sessions_card)
        c_frames.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bv.addWidget(c_frames)
        bot = QHBoxLayout()
        bot.setContentsMargins(0, 0, 0, 0)
        bot.setSpacing(M.CARD_GAP)
        # v3.0.30：概览 / 器材 / 校准三张卡取消，字段按用途并入处理卡三段
        c_proc, c_out = (self._card("处理", self._page_process, pairs=2),
                         self._card("输出", self._page_output, pairs=2))
        for c in (c_proc, c_out):
            c.setMinimumWidth(300)
            # 水平方向忽略 sizeHint，宽度纯按 1:1 分（否则内容会把列撑出视口）
            c.setSizePolicy(QSizePolicy.Ignored, QSizePolicy.Preferred)
        bot.addWidget(c_proc, 1)
        bot.addWidget(c_out, 1)
        bv.addLayout(bot, 1)
        root.addWidget(self._scroll(body), 1)

        # 底部操作栏（v3.0.26）：保存 + 一键执行本项目（保存在左）
        foot = QWidget(self)
        fl2 = QHBoxLayout(foot)
        fl2.setContentsMargins(0, 0, 0, 0)
        fl2.setSpacing(8)
        fl2.addStretch(1)
        b_save = PBtn("保存", _icon("SAVE"), parent=self)
        b_save.setObjectName("btnSaveProject")          # v3.0.26：供自检/定位
        b_save.setFixedHeight(28)
        b_save.setToolTip("保存配置（离开详情页时会再问一次）")
        b_save.clicked.connect(self.save)
        fl2.addWidget(b_save)
        b_run = PBtn("一键执行本项目", _icon("PLAY"), primary=True, parent=self)
        b_run.setObjectName("btnRunProject")            # v3.0.16：供自检/定位
        b_run.setFixedHeight(28)
        b_run.setToolTip("保存配置后提交后台处理队列：筛选识别 → 对齐 → 堆栈，"
                         "不占用页面，可继续配置其他项目排队执行")
        b_run.clicked.connect(self._run_project)
        fl2.addWidget(b_run)
        self.b_save = b_save
        self.b_run = b_run
        root.addWidget(foot)

    def _run_project(self):
        """v3.0.16：保存当前编辑并把本项目提交主程序串联运行。

        先 collect_to_project 把界面值写回 self.proj（含 raw_dir / 帧组 / 筛选三档 /
        对齐堆栈参数 / 输出目录），再交给主窗口 run_project_from_library 串联
        筛选→对齐→堆栈。
        """
        if self.proj is None:
            return
        self.collect_to_project()
        app = None
        if self.lib is not None:
            app = getattr(self.lib, "app", None)
        if app is None:
            app = self.window()
        if app is None or not hasattr(app, "run_project_from_library"):
            try:
                InfoBar.error("无法执行", "未找到主窗口运行入口", duration=2200,
                              position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            return
        app.run_project_from_library(self.proj)

    def _goto(self, key):
        """旧接口保留（v3.0.24 单页布局后不再翻页）：滚动回顶部并刷新继承摘要。"""
        if key == "process":
            self._refresh_inherit_hint()

    def eventFilter(self, obj, ev):
        """v3.0.22：面包屑「项目库 /」点击 → 返回项目库。"""
        if obj is getattr(self, "crumb_lib", None):
            try:
                from PySide6.QtCore import QEvent
                if ev.type() == QEvent.MouseButtonRelease:
                    self.onBack.emit()
                    return True
            except Exception:
                pass
        return super().eventFilter(obj, ev)

    # ---------------- 表单小工具 ---------------- #
    def _edit(self, key, text="", placeholder=None):
        e = Edit(text or "", self, placeholder=placeholder)
        e.setFixedHeight(FORM_CTRL_H)     # v3.0.27：控件高度全页统一
        self._w[key] = e
        return e

    def _combo(self, key, items, current=None):
        c = ComboBox(self)
        c.addItems(list(items))
        c.setFixedHeight(FORM_CTRL_H)
        if current is not None:
            c.setCurrentText(str(current))
        self._w[key] = c
        return c

    def _spin(self, key, value=0, lo=0, hi=1000000):
        s = SpinBox(self)
        s.setRange(int(lo), int(hi))
        s.setValue(int(value or 0))
        s.setFixedHeight(FORM_CTRL_H)
        self._w[key] = s
        return s

    def _dspin(self, key, value=0.0, lo=-999.0, hi=99999.0, dec=1):
        s = DoubleSpinBox(self)
        s.setRange(float(lo), float(hi))
        s.setDecimals(int(dec))
        s.setValue(float(value or 0.0))
        s.setFixedHeight(FORM_CTRL_H)
        self._w[key] = s
        return s

    def _switch(self, key, checked=False):
        sw = SwitchButton(self)
        sw.setChecked(bool(checked))
        # v3.0.27：状态由药丸表达，标签在标签列，不再重复。
        # v3.0.32：onText / offText 是另外两个属性，只清 text 会在胶囊内留下
        # 「On」「Off」，40px 宽装不下被切字（详见 FormGrid._fit 注释）。
        sw.setText("")
        sw.setOnText("")
        sw.setOffText("")
        self._w[key] = sw
        return sw

    def _card(self, title, builder, pairs=1):
        """卡片容器：标题 + 表单栅格（v3.0.27）。

        pairs = 该卡每行放几组「标签 + 控件」（概览/器材/校准 = 1，处理/输出 = 2）。
        同一张卡的所有行共用一套列，标签右缘 / 控件左缘 / 控件右缘三类对齐由
        布局保证，不再依赖人工宽度常量。
        """
        card = CardWidget(self)
        v = QVBoxLayout(card)
        # v3.0.29 8pt 栅格：卡片内边距 PAD_CARD(12,8,12,8)——上下留白(8)大于
        # 行距(4)，卡片内容因此「贴边比行间松」，与卡片背景/圆角叠加成分组线索。
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.TITLE_GAP)
        t = Lbl(StrongBodyLabel, title, card)
        t.setStyleSheet("color:%s;" % accent_text_color())
        v.addWidget(t)
        grid = QGridLayout()
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(FORM_COL_GAP)
        grid.setVerticalSpacing(FORM_ROW_GAP)
        v.addLayout(grid)
        builder(FormGrid(grid, card, pairs=pairs))
        # 行有余量的卡片（如校准只有 6 行）：表单留在顶部，余量补在卡尾，
        # 否则 QVBoxLayout 会把整块表单往下推，与旁边卡片第一行错位（v3.0.27）
        v.addStretch(1)
        return card

    def _btn(self, text, icon, width, primary=False, tip=None):
        """行内文字按钮：固定尺寸，绝不参与拉伸（旧版按钮被抻成条的根因）。"""
        b = PBtn(text, _icon(icon), primary=primary, parent=self)
        b.setFixedSize(int(width), FORM_CTRL_H)
        if tip:
            b.setToolTip(tip)
        return b

    def _ibtn(self, icon, tip, slot):
        """行内图标按钮（选目录 / 选文件）：与输入框同高、定宽。"""
        b = TTBtn(_icon(icon), parent=self)
        b.setObjectName("formIconBtn")      # v3.0.27：供自检定位
        b.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        b.setToolTip(tip)
        b.clicked.connect(slot)
        return b

    # ---- 筛选参数三档（v3.0.34） ---- #
    @staticmethod
    def _screen_level_key(text):
        """档位中文名 → 键（取不到回退适中，与数据层同一口径）。"""
        for k, v in pm.SCREEN_LEVELS.items():
            if v == text:
                return k
        return "balanced"

    def _screen_tip(self):
        """「筛选参数」下拉框 tooltip：说明 + 当前档位**生效值**一行摘要。"""
        base = ("识别引擎坏帧剔除强度：严格只留最干净帧，"
                "粗略尽量多留帧、容忍瑕疵")
        try:
            lv = self._screen_level_key(self._w["screen"].currentText())
        except Exception:
            return base
        eff = pm.screen_params(lv)
        mark = "（已自定义）" if pm.screen_presets().get(lv) else ""
        vals = "，".join(
            "%s %s" % (s[1].split("（")[0],
                       "关闭" if eff.get(s[0]) is None else
                       ("开" if eff.get(s[0]) is True else
                        ("关" if eff.get(s[0]) is False else eff.get(s[0]))))
            for s in pm.SCREEN_PARAM_SPECS)
        return "%s\n当前「%s」档%s：%s" % (base, pm.SCREEN_LEVELS[lv], mark, vals)

    def _gear_btn(self):
        """灰色齿轮入口：点开「三档筛选参数」自定义悬浮卡片。

        图标取**固定的次级灰**（#9a9a9a，与页头设备名同色）——不是按主题自动
        取色的 FluentIconBase，而是已着色的 QIcon，这样 hover / 主题切换都不会
        又把它染回主色（qfluentwidgets 的按钮会在主题变化时重设图标）。
        """
        b = TTBtn(FluentIcon.SETTING.icon(color=QColor(HINT_COLOR)), parent=self)
        b.setObjectName("formIconBtn")     # 与选目录图标按钮同款，自检可定位
        b.setFixedSize(FORM_ICON_W, FORM_CTRL_H)
        b.setToolTip(self._gear_tip())
        return b

    def _gear_tip(self):
        """齿轮 tooltip：哪些档位被改过（一眼看出「这项目跑的不是内置值」）。"""
        base = "自定义三档筛选参数（严格 / 适中 / 粗略）"
        try:
            custom = pm.screen_presets()
        except Exception:
            custom = {}
        if not custom:
            return base + "\n当前三档全部使用内置默认值"
        names = "、".join(pm.SCREEN_LEVELS[lv] for lv in pm.SCREEN_LEVELS
                          if lv in custom)
        return "%s\n已自定义的档位：%s（改动对所有项目生效）" % (base, names)

    def _pop_screen_presets(self, btn=None):
        """弹「筛选参数 · 档位自定义」悬浮卡片；保存后刷新两处 tooltip。"""
        dlg = ScreenPresetDialog(self.window())
        if dlg.exec() == QDialog.Accepted:
            if btn is not None:
                btn.setToolTip(self._gear_tip())
            try:
                self._w["screen"].setToolTip(self._screen_tip())
            except Exception:
                pass

    def _set_elided(self, label, text, width=290):
        """单行小字：超宽用省略号，全文进 tooltip（省高度）。"""
        try:
            label.setText(label.fontMetrics().elidedText(str(text), Qt.ElideRight, width))
            label.setToolTip(str(text))
        except Exception:
            label.setText(str(text))

    def _tip(self, widget, text):
        if text:
            widget.setToolTip(text)

    def _dir_box(self, key, tip=None):
        """目录字段：输入框 + 定宽图标按钮，整体占满控件列。"""
        e = self._edit(key)
        if tip:
            e.setToolTip(tip)
        b = self._ibtn("FOLDER", "选择目录", lambda: self._pick_dir(e))
        return _BtnRow(self, e, [b])

    def _pick_dir(self, edit):
        d = QFileDialog.getExistingDirectory(self, "选择目录")
        if d:
            edit.setText(d)

    def _pick_cover(self):
        """封面图标按钮：选一张图（或单帧 FITS）作为项目封面（v3.0.30）。

        旧版封面是「输入框 + 文件夹图标」两件套占一整行，界面原始；现在收成页头
        设备名右侧的一个图标按钮，点一下直接开文件框。封面优先级仍是
        「自定义封面 → 输出目录最新成片 → 程序化星空占位」。
        """
        filt = ("图片 (*.png *.jpg *.jpeg *.tif *.tiff *.bmp *.webp);;"
                "FITS 单帧 (*.fits *.fit *.fts);;所有文件 (*.*)")
        f, _ = QFileDialog.getOpenFileName(self, "选择封面图", self._cover_path or "", filt)
        if f:
            self._cover_path = f
            self._refresh_cover_hint()

    def _msgbox(self, title, text, yes=None, cancel=None, hide_cancel=False):
        """本页统一的 MessageBox 构造入口（v3.0.67：不再裸写 MessageBox）。

        需自定义按钮文案 / 加第三按钮的弹窗走这里；一步封装够用的走
        qt_ui_kit 的 ask / warn / err / info 转发方法。
        """
        return make_message_box(title, text, self, yes=yes, cancel=cancel,
                                hide_cancel=hide_cancel)

    def _scroll(self, inner):
        # v3.0.67：改用全项目统一的滚动框入口（qt_ui_kit.make_scroll_area）——
        # 此前这里是 Qt 原生 QScrollArea，滚动条是系统粗条 + 上下箭头按钮，
        # 与筛选页 / 堆栈页的 Fluent 细条不一致（用户实测报「项目页滚动条样式
        # 和另外两页不一样」）。Fluent ScrollArea 自带主题适配，不再需要
        # make_scroll_theme_aware。
        sc = make_scroll_area(self, inner)
        return sc

    # ---------------- 各配置卡片 ---------------- #

    def _page_output(self, fg):
        """输出卡（底部右栏，v3.0.27 两列栅格）：目录 / 命名 + 四个开关。"""
        # 输出 / 过程目录留空时默认用帧组首个亮帧所在文件夹（引擎空 out_dir 即此行为）
        tpl = self._edit("name_tpl", "{target}_{filter}_{exp}s")
        tpl.setToolTip("配置记录（当前未接入堆栈引擎输出命名）："
                       "{target} {filter} {exp} {date} {frames} {project}")
        fg.row([("输出目录", self._dir_box(
            "out_dir", "留空＝帧组首个亮帧所在文件夹（自动取，可手填覆盖）"), 1),
                ("命名模板", tpl, 1)])
        kp = self._switch("keep_process", False)
        self._tip(kp, "保留对齐 / 叠加的中间文件（过程文件目录）")
        fg.row([("保存 FITS", self._switch("save_fits", True), 1),
                ("PNG", self._switch("save_png", True), 1)])
        # v3.0.71：标签由「报告」改为「对齐报告」—— 这个开关写的就是**对齐报告 /
        # 对齐数据**那份 CSV（同一份文件：每帧变换矩阵 + FWHM + 统计），叫「报告」
        # 一直被误认成「堆栈报告」（用户点名过）。
        rep = self._switch("save_report", True)
        self._tip(rep, "写对齐报告 / 对齐数据 CSV（每帧变换矩阵 + FWHM + 统计列）。"
                       "一键执行时这份数据同时供下次复用对齐矩阵，落在过程文件目录")
        fg.row([("对齐报告", rep, 1),
                ("过程文件", kp, 1)])
        fg.row([("过程目录", self._dir_box(
            "process_dir", "留空＝帧组文件夹下的 process_files（可手填覆盖）"), 1)])

    def _page_process(self, fg):
        """处理卡（v3.0.30 三段式）：分割线分成「堆栈参数 / 器材匹配 / 校准」。

        v3.0.30 结构重构：原「器材」「校准」两张独立卡取消，其中**真的会被堆栈
        引擎读到**的字段并入本卡——增益 / 传感器温度 / Binning / 已用滤镜（暗场
        匹配与滤镜分组的判据）+ 校准 9 项；其余仅作记录的器材字段（相机类型 /
        型号 / 传感器 / 像元 / 偏置 / 口径 / 焦距 / 焦比 / 赤道仪 / 导星）界面
        下线，但**数据层字段全部保留**，旧项目打开只是少显示、不丢值。
        三段共用一套两列栅格，跨段仍然是同一条对齐线。
        """
        screen = self._combo("screen", list(pm.SCREEN_LEVELS.values()),
                             pm.SCREEN_LEVELS["balanced"])
        # v3.0.34：tooltip 不再是死文案——随档位切换显示该档**当前生效**的阈值，
        # 改过自定义值时也能直接看出来，不必开弹框
        self._tip(screen, self._screen_tip())
        screen.currentIndexChanged.connect(
            lambda *_: screen.setToolTip(self._screen_tip()))
        b_gear = self._gear_btn()
        b_gear.clicked.connect(lambda: self._pop_screen_presets(b_gear))
        astr = self._combo("align_strategy", list(pm.ALIGN_STRGY_VALUES.values()),
                           pm.ALIGN_STRGY_VALUES["chain"])
        self._tip(astr, "链式：结果稳定、与历史一致；并行：更快，大位移时风险略高")
        kap = self._edit("kappa", "3")
        self._tip(kap, "Kappa-Sigma 剔野倍数，通常 3（≈3σ）")
        mc = self._edit("min_cover", "1")
        self._tip(mc, "画幅=最大化时，一个像素至少被多少帧覆盖才保留"
                      "（1=保留全体帧并集）。整数，非百分比")
        sn = self._switch("sky_norm", True)
        self._tip(sn, "多夜次 / 混滤镜堆栈时消除亮度台阶，默认开启")
        fg.row([("筛选参数", _BtnRow(self, screen, [b_gear]), 1),
                ("叠加方式", self._combo("stack", list(pm.STACK_VALUES.values()),
                                         pm.STACK_VALUES["kappa"]), 1)])
        fg.row([("对齐模式", self._combo("align", list(pm.ALIGN_VALUES.values()),
                                         pm.ALIGN_VALUES["similarity"]), 1),
                ("对齐策略", astr, 1)])
        fg.row([("参考帧", self._combo("ref", list(pm.REF_VALUES.values()),
                                       pm.REF_VALUES["best"]), 1),
                ("手动参考帧", self._edit("ref_frame", placeholder="序号或文件名"), 1)])
        fg.row([("Kappa 倍数", kap, 1),
                ("Kappa 迭代", self._edit("kappa_iters", "3"), 1)])
        # v3.0.51：「指定段号」策略与「段号」参数一并移除；单字段行由 FormGrid
        # 末字段自动横跨整卡宽度，无需补位。
        # v3.0.57：默认改为「不分段：全部帧一起叠加」（= SEG_TEXTS[-1]，
        # 列表末项；v3.0.51 起索引含义变过，不要再写死数字下标）
        fg.row([("分段策略", self._combo("seg", pm.SEG_TEXTS, pm.SEG_TEXTS[-1]), 1)])
        fg.row([("交集门限", self._combo("seg_min_frac",
                                         ["0.60", "0.70", "0.80", "0.90", "0.95"],
                                         "0.80"), 1),
                ("最小覆盖", mc, 1)])
        fg.row([("画幅", self._combo("canvas", list(pm.CANVAS_VALUES.values()),
                                     pm.CANVAS_VALUES["max"]), 1),
                ("并行档位", self._combo("parallel", list(pm.PAR_VALUES.values()),
                                         pm.PAR_VALUES["balanced"]), 1)])
        fg.row([("GPU", self._combo("gpu", list(pm.GPU_VALUES.values()),
                                    pm.GPU_VALUES["auto"]), 1),
                ("天光归一", sn, 1)])

        # ② 器材匹配：暗场匹配（温度 / 增益 / Binning）与滤镜分组的判据
        fg.section("器材匹配")
        gain = self._spin("gain", 100, 0, 100000)
        self._tip(gain, "增益：暗场按增益匹配时的判据")
        temp = self._dspin("sensor_temp", -10.0, -80.0, 60.0, 1)
        self._tip(temp, "传感器温度：暗场匹配的关键参数，建议与暗场库一致")
        fg.row([("增益", gain, 1), ("温度 ℃", temp, 1)])
        binning = self._combo("binning", ["1", "2", "3", "4"], "1")
        self._tip(binning, "Binning：与暗场匹配时需一致")
        f_edit = self._edit("filters", placeholder="逗号分隔，如 L, R, G, B")
        self._tip(f_edit, "已用滤镜，与帧组里的滤镜列名对应；处理按滤镜分组堆栈")
        b_add = self._btn("添加", "ADD", FORM_BTN_W_ADD,
                          tip="从常用滤镜里挑一个，追加到「已用滤镜」")
        b_add.clicked.connect(lambda: self._pop_filters(b_add))
        fg.row([("Binning", binning, 1),
                ("已用滤镜", _BtnRow(self, f_edit, [b_add]), 1)])

        # ③ 校准：9 项全留（有路径才走校准，空着就是「不校准」）
        # v3.0.57：整段**默认折叠**（用户「校准下面的参数全部折叠起来」）——日常
        # 只是偶尔才动暗场库 / 容差，铺开纯属噪音。点标题行展开 / 收起，收起时
        # 标题右侧给「暗平 开 / 关」摘要（自动判断的结果仍要看得见）。
        fold = _FoldBox(self, "校准", pairs=2)
        self.calib_fold = fold        # 自检用（折叠时几何不可测，量之前先展开）
        fg.full(fold)
        cfold = fold.form
        mode = self._combo("calib_mode", ["主校准库", "同批帧", "不校准"], "主校准库")
        self._tip(mode, "主校准库：用长期积累的暗场 / 平场库；同批帧：用本次拍摄的校准帧")
        # v3.0.57：默认**关**——新建项目首次扫描后由 _apply_auto_flat_dark() 按
        # 帧组决定（有暗场 / 暗平帧组才开，只有亮场保持关）。
        fd = self._switch("use_flat_dark", False)
        self._tip(fd, "平场本身的暗场，短曝光平场可不用；新建项目按帧组自动判断")
        fd.checkedChanged.connect(lambda on: fold.set_summary(
            "暗平 %s" % ("开" if on else "关")))
        fold.set_summary("暗平 %s" % ("开" if fd.isChecked() else "关"))
        cfold.row([("校准方式", mode, 1), ("使用暗平", fd, 1)])
        cfold.row([("暗场库", self._dir_box("dark_lib"), 1)])
        cfold.row([("偏置库", self._dir_box("bias_lib"), 1),
                   ("平场库", self._dir_box("flat_lib"), 1)])
        tt = self._dspin("match_temp_tol", 2.0, 0.0, 20.0, 1)
        self._tip(tt, "暗场与亮帧传感器温度差在此范围内才匹配")
        gt = self._spin("match_gain_tol", 0, 0, 1000)
        self._tip(gt, "增益容差")
        et = self._dspin("match_exp_tol", 0.0, 0.0, 600.0, 1)
        self._tip(et, "曝光容差 ±s")
        # v3.0.31：由「一行 3 格」改为「两行 2 格」。
        # v3.0.32：param 内部改为**直接铺进主栅格**，标签右缘 / 控件左缘与上面
        # 每一行完全重合（旧版把整行包在子栅格里，子标签列只有 44 宽，整行右移
        # 56px，肉眼就是「没和上面对齐」）。
        # v3.0.57：改铺进**折叠块内层的同构栅格**（同样的列数 / 列宽 / 列距、
        # 零内边距），展开后仍与外层各行同一条列线。
        cfold.param([("温度±℃", tt), ("增益", gt), ("曝光±s", et)], ncols=2)

    # ---------------- 帧组：目录扫描 + 分组树（v3.0.14 重构） ---------------- #
    def _page_sessions_card(self, fg):
        """帧组卡内容（v3.0.27）：目录行 + 分组树整行铺满，尾部接继承摘要。"""
        fg.full(self._page_sessions())
        # 已接入亮帧组（来自帧组卡目录级继承）的只读摘要——从处理卡移来，
        # 与「帧组」语义就近（v3.0.27）
        self._w["inherit_hint"] = Lbl(CaptionLabel, "尚未在「帧组」扫描到亮帧目录，"
                                                     "处理暂无可继承的帧。", self)
        self._w["inherit_hint"].setWordWrap(False)
        fg.caption(self._w["inherit_hint"])

    def _apply_tree_theme(self):
        """帧组列表背景 / 表头 / 文字强制深色（v3.0.21）。

        本应用只保留深色主题（apply_theme 恒定 Theme.DARK），此前用 isDarkTheme()
        分支取色，在控件构造早于主题生效的时序下会偶发走到浅色分支、露出刺眼白底；
        这里直接写死深色调，彻底杜绝白底黑字。hover / 选中用半透明高亮，只动
        QTreeWidget 的安全 QSS 片段，不触碰 Fluent 的项渲染。
        """
        bg = "#2b2b2b"
        item_txt = "#e6e6e6"
        head_bg = "#343434"
        head_txt = "#cfcfcf"
        HEAD_SEP = "#4e4e4e"   # v3.0.48：表头列间浅灰竖线（比底色亮一档，比文字暗）
        hover = "rgba(255,255,255,0.07)"
        sel = "rgba(96,205,255,0.22)"
        # id 选择器（#frameTree）优先级最高，不会被 qfluentwidgets 的全局样式覆盖；
        # 再单独给 viewport 兜底底色，避免清空/空白区域在个别 Qt 样式下露出白底。
        # 关键：必须给 ::item 显式设置 background-color。否则在 Windows 原生样式
        # （QWindowsVistaStyle）下，未选中/未悬停的逐行项背景由 QStyle 绘制为白色，
        # 即使 tree 本体已是深色，行内仍白底黑字（v3.0.21 修复）。
        self.tree.setStyleSheet(
            "QTreeWidget#frameTree{background-color:%s;border:none;"
            "border-radius:6px;color:%s;}"
            "QTreeWidget#frameTree::item{height:28px;color:%s;background-color:%s;}"
            "QTreeWidget#frameTree::item:hover{background-color:%s;}"
            "QTreeWidget#frameTree::item:selected{background-color:%s;color:%s;}"
            "QTreeWidget#frameTree QHeaderView::section{background-color:%s;"
            "border:none;border-bottom:1px solid %s;"
            "border-right:1px solid %s;padding:4px 8px;color:%s;"
            "font-weight:600;}"
            % (bg, item_txt, item_txt, bg, hover, sel, item_txt,
               head_bg, head_bg, HEAD_SEP, head_txt))
        try:
            self.tree.viewport().setStyleSheet("background-color:%s;" % bg)
        except Exception:
            pass

    # 帧组树：行高 28（与 QSS 里 ::item height 一致）、表头 32、上下描边约 4
    TREE_ROW_H = 28
    TREE_HEAD_H = 32
    TREE_PAD_H = 4

    def _tree_height_for(self, rows):
        """按「可见分组行数」折算帧组树高度（v3.0.58）。

        分组少时只占 3 行（保持紧凑，不白占纵向空间）；分组多时逐行长高，
        最多 8 行——再多由树自身滚动，整页不被撑高。
        """
        rows = max(3, min(int(rows), 8))
        return self.TREE_HEAD_H + self.TREE_ROW_H * rows + self.TREE_PAD_H

    def _page_sessions(self):
        box = QWidget(self)
        lay = QVBoxLayout(box)
        lay.setContentsMargins(0, 0, 0, 0)
        lay.setSpacing(M.GAP_SM)   # 8：目录行 / 树 / 尾注 三个不同性质的东西
        # ① 目录行（v3.0.27）：标签沿用同一标签列规格，路径框定宽，
        #    三个动作按钮一律固定尺寸——不再被布局抻成长条
        dir_box = QWidget(self)
        dl = QHBoxLayout(dir_box)
        dl.setContentsMargins(0, 0, 0, 0)
        dl.setSpacing(M.LABEL_GAP)   # 12：与 FormGrid 的「标签↔控件」同一档
        lb_raw = Lbl(BodyLabel, "原始素材目录", self)
        lb_raw.setFixedSize(FORM_LABEL_W, FORM_CTRL_H)
        lb_raw.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        dl.addWidget(lb_raw)
        self.raw_dir_edit = LineEdit(self)
        self.raw_dir_edit.setPlaceholderText("选择放原始帧的文件夹（递归扫描）")
        self.raw_dir_edit.setFixedHeight(FORM_CTRL_H)
        b_browse = self._ibtn("FOLDER", "选择素材目录", self._pick_raw_dir)
        path_box = _BtnRow(self, self.raw_dir_edit, [b_browse])
        path_box.setMaximumWidth(FORM_PATH_W)      # 路径框定宽，不跟整行拉长
        dl.addWidget(path_box, 1)
        b_scan = self._btn("扫描", "SEARCH", FORM_BTN_W_SCAN,
                           tip="递归读 FITS 头并按拍摄信息分组")
        b_scan.clicked.connect(self._scan_clicked)
        dl.addWidget(b_scan)
        # v3.0.61：扫描进度条——「扫描」按钮右边就地显示进度，扫完自动隐藏。
        # 用户口径：此前是静默扫描，看不到动静；现在扫描时进度条出现并走字。
        self.scan_bar = QProgressBar(self)
        self.scan_bar.setObjectName("scanBar")
        self.scan_bar.setFixedHeight(6)             # 6 = 4+2，贴近控件高但不抢视觉
        self.scan_bar.setTextVisible(False)
        self.scan_bar.setRange(0, 0)                # 未知总数 → 循环滚动条
        self.scan_bar.setMinimumWidth(180)
        self.scan_bar.setMaximumWidth(280)
        self.scan_bar.setStyleSheet(                # 深色槽 + 品牌蓝进度（写死，见 v3.0.30 铁律）
            "QProgressBar#scanBar{background-color:#3a3a3a;border:none;"
            "border-radius:3px;}"
            "QProgressBar#scanBar::chunk{background-color:#60cdff;"
            "border-radius:3px;}")
        self.scan_bar.hide()
        dl.addWidget(self.scan_bar)
        self.scan_hint = Lbl(CaptionLabel, "", self)   # 「已读 N 帧」
        self.scan_hint.setObjectName("scanHint")
        self.scan_hint.hide()
        dl.addWidget(self.scan_hint)
        dl.addStretch(1)                           # 中间留白：删除动作推到行尾
        # v3.0.65：天区分组门槛——每项目可调（默认 50% = 半个视场）。
        # 用户口径：实际拍摄时移动范围不一定是 50%，可能只挪 30% 就该分开。
        # 放在「目录行」的中段留白里（帧组树正上方），与帧组语义就近；
        # 改完点右侧「重新分组」或直接点「扫描」都会按新门槛重算。
        lb_tol = Lbl(BodyLabel, "天区门槛", self)
        lb_tol.setFixedHeight(FORM_CTRL_H)
        lb_tol.setToolTip("偏移量超过「视场 × 该百分比」就算换了一片天区。\n"
                          "默认 50%（= 半个视场）。拍马赛克想分得更细就调大，\n"
                          "同一片天区被误拆成多张就调小。")
        dl.addWidget(lb_tol)
        self.tol_edit = LineEdit(self)
        self.tol_edit.setObjectName("pointingTolEdit")
        self.tol_edit.setFixedSize(56, FORM_CTRL_H)
        self.tol_edit.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
        self.tol_edit.setToolTip("视场的百分比，5 ~ 100")
        dl.addWidget(self.tol_edit)
        lb_pct = Lbl(BodyLabel, "% 视场", self)
        lb_pct.setFixedHeight(FORM_CTRL_H)
        dl.addWidget(lb_pct)
        b_tol = self._btn("重新分组", "SYNC", 100,
                          tip="按新的天区门槛重新检测并分组（不重新读盘）")
        b_tol.setObjectName("btnResplitPointing")
        b_tol.clicked.connect(self._resplit_pointing)
        dl.addWidget(b_tol)
        dl.addStretch(1)                           # 后半段留白，删除动作仍靠行尾
        b_del = self._btn("移除分组", "DELETE", FORM_BTN_W_DEL,
                          tip="从项目清单移除选中分组（不删除硬盘上的原始文件）")
        b_del.clicked.connect(self._delete_selected)
        dl.addWidget(b_del)
        lay.addWidget(dir_box)
        # ② 分组树：一行 = 一个分组（v3.0.58 起不再展开逐帧明细）
        cols = ["类型", "滤镜", "曝光 s", "帧数", "增益", "温度 ℃",
                "拍摄日期", "目录 / 文件", "备注"]
        self.tree = QTreeWidget(self)
        self.tree.setObjectName("frameTree")   # v3.0.18：id 选择器提高优先级，杜绝被覆盖
        self.tree.setColumnCount(len(cols))
        self.tree.setHeaderLabels(cols)
        self.tree.setAlternatingRowColors(False)
        self.tree.setSelectionMode(QAbstractItemView.ExtendedSelection)
        # v3.0.59：右键某一行 → 「打开文件夹」（资源管理器定位到该分组所在目录）
        self.tree.setContextMenuPolicy(Qt.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._tree_menu)
        # v3.0.58：树只列「分组」，不再展开逐帧明细——去掉展开小三角，去掉
        # 缩进，行高不再有子层错位（用户：「分组里的详细明细不需要再显示了」）。
        self.tree.setRootIsDecorated(False)
        self.tree.setIndentation(0)
        self.tree.setItemsExpandable(False)
        self.tree.setExpandsOnDoubleClick(False)
        # v3.0.24：单页紧凑布局——树限高内嵌，自身滚动，不撑高整页
        # v3.0.27：帧组卡独占整行，树约 4 行分组，超出自身滚动
        # v3.0.29：行高 26→28（半格）后树一并下调 8px，把 8pt 化新增的页内留白
        #          从帧组卡这里换回来，整页纵向溢出不额外恶化
        # v3.0.58：高度改为**随分组数自适应**——分组少（<=3）仍保持 3 行的紧凑
        #          高度；分组多则逐行长高，最多 8 行，再多由树自身滚动（不撑高
        #          整页）。此前是死高 120~132（只能露 3 行），多分组时看不全。
        self.tree.setMinimumHeight(self._tree_height_for(0))
        self.tree.setMaximumHeight(self._tree_height_for(8))
        self._apply_tree_theme()   # v3.0.21：帧组列表强制深色（去掉刺眼白底）
        # v3.0.68：帧组树也是 Qt 原生 QTreeWidget，竖直滚动条同样换成 Fluent 细条
        # （只换竖直，横向不动——9 列在窄窗口下真的需要横向滚动）。
        self.tree_sb = install_fluent_scrollbars(self.tree)
        # 兜底：qfluentwidgets 换主题时会重涂全局 QSS，连上回调确保树配色不被清掉
        try:
            from qfluentwidgets import qconfig
            qconfig.themeChanged.connect(lambda _t=None: self._apply_tree_theme())
        except Exception:
            pass
        # 列宽（v3.0.27）：数字列放宽到不截断（如 200.0 / 21.375），
        # 「目录 / 文件」吃掉剩余宽度——避免旧版 90px 把「亮帧 (Lig…」截成省略号
        try:
            hdr = self.tree.header()
            hdr.setSectionResizeMode(QHeaderView.Interactive)
            for i, wd in enumerate((116, 64, 78, 62, 68, 80, 100)):
                self.tree.setColumnWidth(i, wd)
            hdr.setSectionResizeMode(7, QHeaderView.Stretch)
            self.tree.setColumnWidth(8, 110)
        except Exception:
            pass
        lay.addWidget(self.tree, 1)
        # v3.0.30：删掉卡尾那条固定长说明（用户要求）——扫描规则属于「实现细节」，
        # 不该占着卡片的视觉重量；卡尾只留「继承摘要」这类**状态反馈**（见
        # _page_sessions_card 的 inherit_hint）。
        return box

    def _pick_raw_dir(self):
        d = QFileDialog.getExistingDirectory(self, "选择原始素材目录",
                                            self.raw_dir_edit.text())
        if d:
            self.raw_dir_edit.setText(d)

    def _scan_clicked(self):
        root = self.raw_dir_edit.text().strip()
        if not root or not os.path.isdir(root):
            try:
                InfoBar.warning("未选择目录", "请先选择原始素材目录",
                                duration=2000, position=InfoBarPosition.TOP,
                                parent=self)
            except Exception:
                pass
            return
        # v3.0.61：扫描期间显示进度条 + 「已读 N 帧」，扫完在 _on_scan_done 收起
        self._scan_begin()
        self._scan_worker = _ScanWorker(root)
        self._scan_worker.progress.connect(self._on_scan_progress)
        self._scan_worker.finished.connect(self._on_scan_done)
        self._scan_worker.start()

    def _scan_begin(self):
        """扫描开始：进度条 + 帧数提示就位（v3.0.61）。"""
        try:
            self.scan_bar.setRange(0, 0)           # 循环态（总数未知）
            self.scan_bar.show()
            self.scan_hint.setText("扫描中…")
            self.scan_hint.show()
        except Exception:
            pass

    def _scan_end(self):
        """扫描结束（成功或失败都要收）：隐藏进度条（v3.0.61）。"""
        try:
            self.scan_bar.hide()
            self.scan_hint.hide()
        except Exception:
            pass

    def _on_scan_progress(self, n, name):
        """扫描进度回调（v3.0.61）：只更新帧数提示，进度条走循环态。"""
        try:
            self.scan_hint.setText("已读 %d 帧" % int(n))
        except Exception:
            pass

    def _on_scan_done(self, sessions):
        self._scan_end()
        self._fill_sessions(sessions)
        total = sum(s.get("count", 0) for s in sessions)
        try:
            InfoBar.success("扫描完成",
                            "识别 %d 个分组、共 %d 帧原始帧"
                            % (len(sessions), total), duration=2500,
                            position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass
        if self.proj is not None:
            self.proj["sessions"] = sessions
            # v3.0.57：新建项目首次扫描后按帧组自动定「使用暗平」（一次性）
            if self._auto_calib:
                self._auto_calib = False
                self._apply_auto_flat_dark()
            self._refresh_stat()
            self._refresh_inherit_hint()
        # v3.0.61：扫完检查「帧组里混了多个指向」——有就弹窗问用户是否拆分
        QTimer.singleShot(300, self._check_pointing_split)

    # ------------------------------------------------------------------ #
    # 指向分裂检测与拆分（v3.0.61）
    # ------------------------------------------------------------------ #
    def _split_report(self, sessions):
        """遍历帧组，收集「检测出多片天区」的组 → [(session, report), ...]。

        视场由每帧头里的 FOCALLEN / XPIXSZ 现算（用户明确：不许写死视场），
        读不到光学参数时才退回默认 1° 半视场（detect_pointing_split 内部处理）。
        门槛百分比取项目设置（v3.0.65，见 `_tol_pct`）。
        """
        tol = self._tol_pct()
        hits = []
        for s in (sessions or []):
            if not isinstance(s, dict):
                continue
            if len(s.get("frames") or []) < 2:
                continue
            try:
                rep = pm.detect_pointing_split(s.get("frames") or [], tol_pct=tol)
            except Exception:
                continue
            if rep.get("has_split"):
                hits.append((s, rep))
        return hits

    def _tol_pct(self):
        """当前项目的天区分组门槛（视场百分比）。控件没建好时读 proj。"""
        try:
            return pm.normalize_pointing_tol(self.tol_edit.text())
        except Exception:
            pass
        try:
            return pm.normalize_pointing_tol((self.proj or {}).get("pointing_tol_pct"))
        except Exception:
            return pm.DEFAULT_POINTING_TOL_PCT

    def _resplit_pointing(self):
        """按当前门槛重新检测并分组（v3.0.65，**不重新读盘**）。

        用户口径：门槛是每项目可调的参数，改完要能立刻看到新的分组结果。
        这里直接用项目里已有的帧（frames[].path），只重算坐标聚簇，不重新读 FITS 头。
        """
        if self.proj is None:
            return
        pct = self._tol_pct()
        try:
            self.tol_edit.setText("%g" % pct)
        except Exception:
            pass
        self.proj["pointing_tol_pct"] = pct
        sessions = self.proj.get("sessions") or []
        if not sessions:
            try:
                InfoBar.info("还没扫描", "请先点「扫描」读取帧组",
                             duration=2000, position=InfoBarPosition.TOP,
                             parent=self)
            except Exception:
                pass
            return
        new = pm.split_sessions_by_pointing(sessions, tol_pct=pct)
        if len(new) == len(sessions):
            try:
                InfoBar.info("无需分组", "按当前门槛（视场 %g%%）所有帧都算同一片天区"
                             % pct, duration=2500,
                             position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            self._fill_sessions(sessions)
            return
        self.proj["sessions"] = new
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        try:
            InfoBar.success(
                "已按天区重新分组",
                "%d 个帧组 → %d 片天区（门槛：视场 %g%%）。一键执行会为每片各出一张成品。"
                % (len(sessions), len(new), pct),
                duration=4000, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def _check_pointing_split(self):
        """扫描结束后检查是否有帧组混了多个指向 —— 有则弹窗提醒（v3.0.61）。

        用户口径：
          · 判据 = 位移超过「半个视场」（X 或 Y 任一方向），视场由帧头现算；
          · 扫描完只提醒，拆分要用户手动点；
          · 拆分给两个方案：① 不动原素材（项目内区分）② 硬盘上建子文件夹分开。
        """
        if self.proj is None:
            return
        sessions = self.proj.get("sessions") or []
        hits = self._split_report(sessions)
        if not hits:
            return
        lines = []
        for s, rep in hits[:8]:
            src = "帧头" if rep.get("fov_source") == "header" else "默认"
            cl = rep.get("clusters") or []
            detail = "、".join("第%d片 %d 帧" % (i, c.get("count", 0))
                              for i, c in enumerate(cl, 1))
            lines.append(
                "· %s  %s/%ss  共 %d 帧 → %d 片天区\n    %s（最大位移约视场 %d%%，视场按%s算）"
                % (s.get("kind") or "light", s.get("filter") or "无滤镜",
                   s.get("exposure") or 0, rep.get("n_total", 0),
                   rep.get("n_clusters", 0), detail,
                   rep.get("max_offset_px", 0), src))
        if len(hits) > 8:
            lines.append("… 还有 %d 个分组同样混了多个指向" % (len(hits) - 8))

        msg = ("发现 %d 个帧组里混了**多个拍摄指向**（像是拍马赛克时视角移动过，\n"
               "但文件名没区分开），这样直接堆栈会把两片天区叠在一起：\n\n%s\n\n"
               "要不要现在按天区重新分组？（把同一片天区的帧合成一大组，\n"
               "硬盘上的原始素材不动）" % (len(hits), "\n".join(lines)))
        box = self._msgbox("发现多个拍摄指向", msg,
                           yes="按天区重组", cancel="暂不处理")       # 方案①：不动硬盘，只在项目内重分
        # v3.0.63：这里原来有一句把 yesButton 的 clicked 信号整个 disconnect 掉的代码，
        # 它连 qfluentwidgets MessageBox 里 yesButton 默认的 accept() 也一并断掉了 ——
        # 点「按天区重组」按钮不会关闭对话框（exec 不返回，看着像没反应），
        # 点「暂不处理」/× 关闭时 exec 返回 0，于是两条路都不触发重组。
        # 现改为与「删除项目」一致：不做任何信号处理，直接靠 exec() 真假判断。
        # 第三个选项：硬盘上真正建子文件夹——挂在「暂不处理」的菜单上太绕，
        # 改用 InfoBar 在拆分后再给一次「去硬盘分」的入口（见 _split_in_project）。
        if box.exec():
            self._split_in_project()

    def _split_in_project(self):
        """方案①：不动硬盘，只在项目内存里**按天区重组成 N 大组**（v3.0.62）。

        v3.0.61 初版是「在每个帧组内部一分为二」，于是 15 个批次组被切成 29 个小组；
        用户实测后指出「不是只有 2 片（2 大组）吗」——本版改为**跨组重组**：
        把所有帧汇总后一次性按坐标聚簇，同一片天区合成一个大组（见
        `pm.split_sessions_by_pointing`）。硬盘上的原始素材一动不动。
        """
        if self.proj is None:
            return
        sessions = self.proj.get("sessions") or []
        new = pm.split_sessions_by_pointing(sessions, tol_pct=self._tol_pct())
        if len(new) == len(sessions):
            try:
                InfoBar.info("无需拆分", "所有帧都在同一片天区，没有检测到多个指向",
                             duration=2000, position=InfoBarPosition.TOP,
                             parent=self)
            except Exception:
                pass
            return
        self.proj["sessions"] = new
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        try:
            InfoBar.success(
                "已按天区重组",
                "%d 个帧组 → %d 片天区（硬盘上的原始素材没有动）。\n"
                "一键执行会为每片天区各出一张成品。"
                % (len(sessions), len(new)),
                duration=5000, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    def _split_on_disk(self, session):
        """方案②：在硬盘上把该分组的帧按指向分到 pointing_1 / pointing_2 子文件夹。

        用户口径：移动位置会让已有堆栈记录对不上——「不用管记录对不对得上」，
        所以这里只提醒一次，确认后就移动（`os.replace`，同盘不复制）。
        """
        if self.proj is None or not isinstance(session, dict):
            return
        rep = pm.detect_pointing_split(session.get("frames") or [],
                                       tol_pct=self._tol_pct())
        if not rep.get("has_split"):
            try:
                InfoBar.info("无需拆分", "这个分组没有检测到多个指向",
                             duration=2000, position=InfoBarPosition.TOP,
                             parent=self)
            except Exception:
                pass
            return
        cl = rep.get("clusters") or []
        folder = session.get("dir") or ""
        box = self._msgbox(
            "按坐标拆分到文件夹",
            "将在这个分组所在目录下新建 pointing_1 / pointing_2 … 子文件夹，\n"
            "把 %d 片天区各自 %s 帧分进去（移动，不复制）：\n\n%s\n\n"
            "注意：移动后已有的堆栈记录会对不上，需要重新扫描。确定要做吗？"
            % (len(cl), "/".join(str(c.get("count", 0)) for c in cl),
               folder or "（未知目录）"),
            yes="开始移动", cancel="取消")
        if not box.exec():
            return
        sessions = self.proj.get("sessions") or []
        moved, new, err = pm.split_frames_into_folders(sessions)
        if err:
            try:
                InfoBar.error("拆分未完成", err, duration=4000,
                              position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
        self.proj["sessions"] = new
        self._fill_sessions(new)
        self._refresh_stat()
        self._refresh_inherit_hint()
        if not err:
            try:
                InfoBar.success("已按坐标拆分到文件夹",
                                "移动了 %d 帧，分入 pointing_* 子文件夹" % moved,
                                duration=3500, position=InfoBarPosition.TOP,
                                parent=self)
            except Exception:
                pass

    def _apply_auto_flat_dark(self):
        """按帧组自动定「使用暗平」（v3.0.57；只对新建项目的首次扫描生效）。

        规则在数据层 `pm.auto_use_flat_dark()`：帧组里有 dark（暗场）或 flatdark
        （暗平）任一种 → 开；只有亮场 / 平场 / 偏置 → 关。

        同时写控件与 self.proj：这样「不保存就返回」与「立刻保存」两条路结果一致；
        不重设 `_baseline`——扫描本身已经让项目变脏，返回时的保存询问是预期的
        （与 v3.0.30 起扫描后的行为一致）。
        """
        if self.proj is None:
            return
        try:
            on = bool(pm.auto_use_flat_dark(self.proj))
        except Exception:
            return
        sw = self._w.get("use_flat_dark")
        if sw is not None:
            sw.setChecked(on)
        try:
            self.proj.setdefault("calib", {})["use_flat_dark"] = on
        except Exception:
            pass

    def _fill_sessions(self, sessions=None):
        """帧组树只用「分组」这一层（v3.0.58）。

        旧版每个分组下面还挂一层逐帧明细（文件名 / 单帧曝光等），展开才可见；
        明细信息量低、还把树撑得很难看，用户要求去掉——现在只列分组行。
        `_collect_sessions()` 仍从**数据源**取 frames，不依赖树上的子节点，
        所以去掉子层不影响保存到项目的帧数据。
        """
        if sessions is None:
            sessions = (self.proj or {}).get("sessions", [])
        self.tree.clear()
        for s in sessions:
            top = QTreeWidgetItem(self.tree)
            self._set_group_item(top, s)
        self._sync_tree_height()

    def _sync_tree_height(self):
        """按当前分组数调整帧组树高度（v3.0.58）。

        分组 <=3 → 3 行；4~8 → 跟着长；>8 → 封顶 8 行，树内滚动。
        """
        try:
            n = self.tree.topLevelItemCount()
            self.tree.setFixedHeight(self._tree_height_for(n))
        except Exception:
            traceback.print_exc()

    def _set_group_item(self, item, s):
        item.setText(0, pm.FRAME_KINDS.get(s.get("kind"), s.get("kind") or "light"))
        item.setText(1, str(s.get("filter") or ""))
        item.setText(2, str(s.get("exposure") or 0))
        item.setText(3, str(s.get("count") or len(s.get("frames", []))))
        item.setText(4, str(s.get("gain") or 0))
        item.setText(5, str(s.get("temp") or 0))
        item.setText(6, str(s.get("date") or ""))
        # v3.0.59：目录列显示相对「原始素材目录」的短写法
        #（根目录本身 = `..\`，子文件夹 = `..\名字`），不再铺一长串绝对路径把
        #  后面的列全挤掉。完整路径仍存在 UserRole 里，右键「打开文件夹」用它。
        # v3.0.62：按天区重组的组跨多个文件夹时，`dir` 是「xx 等 N 个文件夹」
        #  概览串 —— 那种情况不做相对化（它不是真路径，rel_dir_display 也认不出）。
        dirv = s.get("dir") or ""
        if " 等 " in dirv:
            shown = dirv
        else:
            shown = self._dir_display(dirv)
        item.setText(7, shown)
        item.setText(8, str(s.get("note") or ""))
        item.setData(0, Qt.UserRole, dict(s))

    def _source_root(self):
        """当前「原始素材目录」（帧组卡目录框里的值）——目录列短写法的基准。"""
        try:
            return (self.raw_dir_edit.text() or "").strip()
        except Exception:
            return ""

    def _dir_display(self, folder):
        """分组目录 → 界面短写法（v3.0.59）。"""
        return pm.rel_dir_display(folder, self._source_root())

    def _set_frame_item(self, item, fr):
        item.setText(0, pm.FRAME_KINDS.get(fr.get("kind"), fr.get("kind") or "light"))
        item.setText(1, str(fr.get("filter") or ""))
        item.setText(2, str(fr.get("exposure") or 0))
        item.setText(3, "")
        item.setText(4, str(fr.get("gain") or 0))
        item.setText(5, str(fr.get("temp") or 0))
        item.setText(6, str(fr.get("date") or ""))
        item.setText(7, str(fr.get("name") or ""))
        item.setText(8, "")
        item.setData(0, Qt.UserRole, dict(fr))

    def _collect_sessions(self):
        """从帧组树回读分组清单（v3.0.58 改从数据源取 frames）。

        树自 v3.0.58 起只列分组、不再挂逐帧子节点，所以**不能**再从子节点收
        frames——否则每组都会被收成空帧、`count` 归零，项目里的帧数据就丢了。
        frames 与 count 一律沿用分组行 `Qt.UserRole` 里存的那份原始 dict
        （由 `_set_group_item` 写入，来自扫描结果 / 项目存档，始终是完整的）。
        """
        out = []
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            s = dict(top.data(0, Qt.UserRole) or {})
            frames = s.get("frames") or []
            if not isinstance(frames, list):
                frames = []
            s["frames"] = frames
            s["count"] = len(frames) or int(s.get("count") or 0)
            out.append(s)
        return out

    def _delete_selected(self):
        """移除选中的分组（v3.0.58）。

        **只从项目的帧组清单里移除，不碰硬盘上的任何文件**（用户明确要求：
        「删除的是原始帧数据库包含的范围，不要删除硬盘文件」）。移除后重扫
        一次素材目录即可恢复。

        旧版这里是「删除选中」并**连带清理磁盘文件**，风险高且与用户预期不符，
        本轮一并改掉（树也只列分组，不再有可单独删除的单帧）。
        """
        items = self.tree.selectedItems()
        if not items:
            return
        removed = 0
        for it in items:
            # 树已无子层，选中项一律是顶层分组
            idx = self.tree.indexOfTopLevelItem(it)
            if idx >= 0:
                self.tree.takeTopLevelItem(idx)
                removed += 1
        self._sync_tree_height()
        if self.proj is not None:
            # 保留被移除分组的 frames 数据，供「按分组删除」后再扫回来
            self.proj["sessions"] = self._collect_sessions()
            self._refresh_stat()
            self._refresh_inherit_hint()
        if removed:
            try:
                InfoBar.success(
                    "已移除 %d 个分组" % removed,
                    "仅从项目清单移除，硬盘上的原始文件未改动；"
                    "需要恢复可重新点「扫描」。",
                    duration=3000, position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass

    def _refresh_stat(self):
        w = self._w
        if self.proj is None or w.get("stat") is None:
            return
        st = pm.project_stats(self.proj)
        # v3.0.27：统计在页头（概览卡省一行）——单行省略 + 全文 tooltip
        self._set_elided(w["stat"],
                         "亮帧 %d · 积分 %.2fh · %s · 创建 %s · 修改 %s"
                         % (st.get("light_frames", 0), st.get("light_hours", 0.0),
                            "/".join(st.get("filters", [])) or "—",
                            self.proj.get("created") or "—",
                            self.proj.get("modified") or "—"), 560)

    def _refresh_inherit_hint(self):
        """帧组卡「已接入亮帧组」摘要（目录级继承，v3.0.14；v3.0.27 由处理卡移来）。

        卡尾注只有一行高度：单行省略 + 全文进 tooltip，不撑高卡片。
        """
        lbl = self._w.get("inherit_hint")
        if lbl is None:
            return
        light_dirs = []
        for s in (self.proj or {}).get("sessions", []):
            if s.get("kind") == "light" and (s.get("dir") or "").strip():
                light_dirs.append(s["dir"].strip())
        dirs = sorted(set(light_dirs))
        if dirs:
            self._set_elided(lbl, "已接入 %d 个亮帧组目录（目录级继承，处理按此分组）：%s"
                                  % (len(dirs), "；".join(dirs)), 1100)
            lbl.setToolTip("已接入 %d 个亮帧组目录（目录级继承）：\n%s"
                           % (len(dirs), "\n".join(dirs)))
        else:
            lbl.setText("尚未在「帧组」扫描到亮帧目录，处理暂无可继承的帧。")
            lbl.setToolTip("")

    def _tree_menu(self, pos):
        """帧组树右键菜单（v3.0.59）。

        在某一行上右键 → 先把该行选中（只选它，避免和左键多选混在一起），
        再弹菜单。「打开文件夹」用资源管理器定位到**该分组自己的目录**
        （不是统一的根目录），选多行时取第一行那一组。
        """
        item = self.tree.itemAt(pos)
        if item is None:
            return
        self.tree.setCurrentItem(item)
        s = item.data(0, Qt.UserRole) or {}
        # v3.0.62：按天区重组后的组可能跨多个文件夹，`dir` 是「xx 等 N 个文件夹」
        # 这种概览串（不是真路径）；真实路径优先取 `open_dir`。
        folder = ""
        if isinstance(s, dict):
            folder = (s.get("open_dir") or s.get("dir") or "").strip()
        if not folder:
            # 目录列显示的是短写法，反查完整路径仍以数据里的 dir 为准
            return
        menu = RoundMenu(parent=self)
        menu.addAction(Action("打开文件夹",
                              triggered=lambda: self._open_folder(folder)))
        # v3.0.61：右键「按坐标拆分到文件夹」——只在真的混了多指向时给入口，
        # 免得单指向的分组也看到一条点了没反应的菜单。
        if isinstance(s, dict):
            try:
                rep = pm.detect_pointing_split(s.get("frames") or [],
                                               tol_pct=self._tol_pct())
            except Exception:
                rep = {}
            if rep.get("has_split"):
                menu.addAction(Action(
                    "按坐标拆分到文件夹（%d 片天区）" % rep.get("n_clusters", 0),
                    triggered=lambda: self._split_on_disk(s)))
        try:
            menu.exec(self.tree.viewport().mapToGlobal(pos))
        except Exception:
            traceback.print_exc()

    def _open_folder(self, folder):
        """用系统文件管理器打开目录（v3.0.59）。目录不存在时给人话提示。"""
        folder = (folder or "").strip()
        if not folder:
            return
        if not os.path.isdir(folder):
            try:
                InfoBar.warning("目录不存在",
                                "这个分组的目录已经找不到了：\n%s" % folder,
                                duration=3000,
                                position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass
            return
        try:
            if sys.platform.startswith("win"):
                os.startfile(folder)          # noqa: S606 —— Windows 资源管理器
            elif sys.platform == "darwin":
                subprocess.Popen(["open", folder])
            else:
                subprocess.Popen(["xdg-open", folder])
        except Exception:
            traceback.print_exc()
            try:
                InfoBar.warning("打开失败", "无法打开目录：\n%s" % folder,
                                duration=3000,
                                position=InfoBarPosition.TOP, parent=self)
            except Exception:
                pass

    def _pop_filters(self, btn):
        """「添加」按钮：弹出常用滤镜菜单，点一项就追加到「已用滤镜」（v3.0.30）。

        v3.0.30 前是「下拉框 + 添加按钮」两个控件占一行；并入处理卡后一行要放
        Binning + 已用滤镜两组字段，空间不够，改成按钮直接弹菜单——少一个常驻
        控件，动作反而更短（点按钮 → 点滤镜名，两步）。
        """
        menu = RoundMenu(parent=self)
        for f in pm.FILTER_PRESETS:
            menu.addAction(Action(f, triggered=(
                lambda _checked=False, name=f: self._add_filter(name))))
        try:
            menu.exec(btn.mapToGlobal(btn.rect().bottomLeft()))
        except Exception:
            traceback.print_exc()

    def _add_filter(self, name=None):
        """把滤镜追加到「已用滤镜」输入框（去重，逗号分隔）。"""
        e = self._w.get("filters")
        name = (name or "").strip()
        if not name or e is None:
            return
        cur = [x.strip() for x in e.text().split(",") if x.strip()]
        if name not in cur:
            cur.append(name)
            e.setText(", ".join(cur))

    def _table_to_sessions(self):
        # v3.0.14：已由 _collect_sessions() 取代（读取分组树而非表格）。
        return self._collect_sessions()

    # ---------------- 载入 / 收集 / 保存 ---------------- #
    def load_project(self, proj, auto_scan=False):
        """把项目载入详情页。

        Args:
            auto_scan: True 时（新建项目首次进页）自动触发一次帧组扫描。
        """
        self.proj = proj
        self._auto_calib = bool(auto_scan)   # v3.0.57：新建项目才自动定「使用暗平」
        self._fill_from_project()
        self._fill_sessions()
        self._goto("overview")
        self._refresh_cover_hint()
        # v3.0.26：记录「刚载入」的界面值快照，作为未保存修改判断的基线
        self._baseline = self._snapshot()
        if auto_scan:
            self.auto_scan_once()

    def auto_scan_once(self):
        """进详情页后自动扫一次帧组目录（v3.0.30）。

        只在「素材目录已填且真实存在」且「当前还没有任何分组」时触发——
        已有分组的项目每次进页都重扫会白等一遍，需要时用户随时可点「扫描」。
        """
        try:
            root = self.raw_dir_edit.text().strip()
        except Exception:
            return
        if not root or not os.path.isdir(root):
            return
        if self.tree.topLevelItemCount() > 0:
            return
        self._scan_clicked()

    # ---------------- 未保存修改与离开确认（v3.0.26） ---------------- #
    def _snapshot(self):
        """把当前界面值 collect 到 proj 副本上并序列化，用于脏比较。

        写副本而非 self.proj，避免判断「有没有改」这件事本身改动数据；
        忽略 modified（collect 每次都会刷新它，会造成永远为脏的假象）。
        """
        if self.proj is None:
            return ""
        try:
            tmp = copy.deepcopy(self.proj)
            if self.collect_to_project(tmp) is None:
                return ""
            tmp.pop("modified", None)
            return json.dumps(tmp, sort_keys=True, ensure_ascii=False, default=str)
        except Exception:
            traceback.print_exc()
            return ""

    def is_dirty(self):
        """当前编辑是否与载入时不一致（有未保存修改）。"""
        if self.proj is None or self._baseline is None:
            return False
        return self._snapshot() != self._baseline

    def confirm_leave(self):
        """离开详情页前的询问（保存 / 不保存 / 取消）。

        Returns:
            bool: True = 可以离开（已保存或用户选择不保存）；False = 用户取消。
        """
        if not self.is_dirty():
            return True
        name = "未命名项目"
        try:
            name = self._w["name"].text().strip() or name
        except Exception:
            pass
        box = self._msgbox("未保存的修改", "「%s」的配置有改动，是否保存？" % name,
                           yes="保存", cancel="不保存")
        choice = {"v": None}
        # 第三态「取消」（继续留在详情页）：Esc / 点遮罩关闭也算取消
        try:
            b_cancel = PushButton("取消", box)
            box.buttonLayout.addWidget(b_cancel)

            def _on_cancel():
                choice["v"] = "cancel"
                box.reject()
            b_cancel.clicked.connect(_on_cancel)
        except Exception:
            traceback.print_exc()
        # 默认的「取消」按钮语义是 reject，这里改成显式「不保存」
        try:
            box.cancelButton.clicked.disconnect()
        except Exception:
            pass

        def _on_discard():
            choice["v"] = "discard"
            box.reject()
        box.cancelButton.clicked.connect(_on_discard)
        res = box.exec()
        if res and choice["v"] is None:
            choice["v"] = "save"
        if choice["v"] == "save":
            self.save()
            return True
        return choice["v"] == "discard"

    def _refresh_cover_hint(self):
        """刷新封面按钮的提示（自定义封面 / 自动封面 / 星空占位）。

        v3.0.30：封面在页头收成了一个图标按钮，没有地方写长提示文字，改成把
        来源写进 tooltip——鼠标停在按钮上就知道这张封面是从哪来的。
        """
        try:
            path, origin = pm.auto_cover(self.proj or {})
        except Exception:
            path, origin = "", ""
        # v3.0.49：已落盘的缩略图优先——界面上真正显示的就是这个文件
        try:
            _cf = (self.proj.get("cover_file") or "").strip()
        except Exception:
            _cf = ""
        if _cf and os.path.isfile(_cf):
            path = _cf
            origin = origin or (self.proj.get("cover_origin") or "默认封面")
        if path and origin:
            msg = "封面：%s（%s）\n点击更换" % (origin, os.path.basename(path))
        elif path:
            msg = "封面：自定义（%s）\n点击更换" % os.path.basename(path)
        else:
            msg = ("封面：未设置，用星空占位（输出目录有成品时会自动取）"
                   "\n点击选择封面图")
        try:
            self.b_cover.setToolTip(msg)
        except Exception:
            pass

    def _fill_from_project(self):
        p = pm.normalize_project(self.proj or {})
        self.proj = p
        g = p.get("gear", {}) or {}
        c = p.get("calib", {}) or {}
        o = p.get("output", {}) or {}
        pr = p.get("process", {}) or {}
        w = self._w
        # v3.0.30：项目名 / 拍摄设备名搬到页头，只读显示（改名入口不在本页）；
        # 天体信息与标签界面下线，数据层保留旧值、本页不再读写。
        self.head_name.setText(p.get("name") or "未命名项目")
        self.head_gear.setText(g.get("telescope") or "")
        self._cover_path = p.get("cover") or ""
        try:
            self.raw_dir_edit.setText(p.get("raw_dir") or "")   # v3.0.16：原始素材目录回填
        except Exception:
            pass
        try:   # v3.0.65：天区门槛回填（没存过 → 显示默认 50）
            self.tol_edit.setText("%g" % pm.normalize_pointing_tol(
                p.get("pointing_tol_pct")))
        except Exception:
            pass
        st = pm.project_stats(p)
        # v3.0.27：统计挪到页头（概览卡省一行）——单行省略，全文进 tooltip
        self._set_elided(w["stat"],
                         "亮帧 %d · 积分 %.2fh · %s · 创建 %s · 修改 %s"
                         % (st.get("light_frames", 0), st.get("light_hours", 0.0),
                            "/".join(st.get("filters", [])) or "—",
                            p.get("created") or "—", p.get("modified") or "—"),
                         560)
        # 器材：只回填「会被堆栈引擎读到」的 4 项（暗场匹配三判据 + 滤镜分组）。
        # 相机类型 / 型号 / 传感器 / 像元 / 偏置 / 口径 / 焦距 / 焦比 / 赤道仪 /
        # 导星界面已下线，数据层字段保留，改别的字段时不会覆盖它们。
        w["gain"].setValue(int(g.get("gain") or 0))
        w["sensor_temp"].setValue(float(g.get("sensor_temp") or 0))
        w["binning"].setCurrentText(str(g.get("binning") or 1))
        w["filters"].setText(", ".join(g.get("filters") or []))
        w["calib_mode"].setCurrentText({"library": "主校准库", "session": "同批帧",
                                        "off": "不校准"}.get(c.get("mode"), "主校准库"))
        w["dark_lib"].setText(c.get("dark_lib") or "")
        w["flat_lib"].setText(c.get("flat_lib") or "")
        w["bias_lib"].setText(c.get("bias_lib") or "")
        w["use_flat_dark"].setChecked(bool(c.get("use_flat_dark")))
        w["match_temp_tol"].setValue(float(c.get("match_temp_tol") or 0))
        w["match_gain_tol"].setValue(int(c.get("match_gain_tol") or 0))
        w["match_exp_tol"].setValue(float(c.get("match_exp_tol") or 0))
        w["out_dir"].setText(o.get("dir") or "")
        w["name_tpl"].setText(o.get("name_tpl") or "")
        w["save_fits"].setChecked(bool(o.get("save_fits")))
        w["save_png"].setChecked(bool(o.get("save_png")))
        w["save_report"].setChecked(bool(o.get("save_report")))
        w["keep_process"].setChecked(bool(o.get("keep_process")))
        w["process_dir"].setText(o.get("process_dir") or "")
        w["screen"].setCurrentText(pm.SCREEN_LEVELS.get(pr.get("screen"),
                                                       pm.SCREEN_LEVELS["balanced"]))
        w["align"].setCurrentText(pm.ALIGN_VALUES.get(pr.get("align"),
                                                     pm.ALIGN_VALUES["similarity"]))
        w["align_strategy"].setCurrentText(
            pm.ALIGN_STRGY_VALUES.get(pr.get("align_strategy"),
                                      pm.ALIGN_STRGY_VALUES["chain"]))
        w["stack"].setCurrentText(pm.STACK_VALUES.get(pr.get("stack"),
                                                      pm.STACK_VALUES["kappa"]))
        w["ref"].setCurrentText(pm.REF_VALUES.get(pr.get("ref"),
                                                  pm.REF_VALUES["best"]))
        w["ref_frame"].setText(pr.get("ref_frame") or "")
        w["kappa"].setText(pm.norm_kappa(pr.get("kappa")))          # v3.0.23
        w["kappa_iters"].setText(pm.norm_kappa(pr.get("kappa_iters")))
        # v3.0.57：缺省兜底同步改为「不分段」（与新建默认一致）
        w["seg"].setCurrentText(pr.get("seg") or pm.SEG_TEXTS[-1])
        w["seg_min_frac"].setCurrentText(str(pr.get("seg_min_frac") or "0.80"))
        cv = pr.get("canvas")
        w["canvas"].setCurrentText(cv if cv in pm.CANVAS_VALUES.values()
                                   else pm.CANVAS_VALUES["min"])
        w["min_cover"].setText(str(pr.get("min_cover") or ""))
        w["parallel"].setCurrentText(pm.PAR_VALUES.get(pr.get("parallel"),
                                                       pm.PAR_VALUES["balanced"]))
        w["gpu"].setCurrentText(pm.GPU_VALUES.get(pr.get("gpu"),
                                                  pm.GPU_VALUES["auto"]))
        w["sky_norm"].setChecked(bool(pr.get("sky_norm")))

    def collect_to_project(self, target=None):
        """把界面控件的值写回 project dict（不落盘）。

        Args:
            target: 可选的目标 dict；不给则写入 self.proj。v3.0.26 起支持写副本，
                供 _snapshot 做「有没有改过」的比较（不污染主数据）。
        """
        if self.proj is None:
            return None
        w = self._w
        p = self.proj if target is None else target
        p["raw_dir"] = self.raw_dir_edit.text().strip()   # v3.0.16：原始素材目录
        # v3.0.65：天区分组门槛（视场百分比，默认 50）——每项目各自记
        try:
            p["pointing_tol_pct"] = pm.normalize_pointing_tol(self.tol_edit.text())
        except Exception:
            pass
        # v3.0.30：name / target.* / tags / status 在本页已无编辑入口——一律保留
        # 原值不覆盖（改别的字段时不会把这些记录冲掉）；封面仍由本页页头按钮管理。
        p["cover"] = self._cover_path
        g = p.setdefault("gear", {})
        # 器材只写回会被引擎读到的 4 项；其余 11 项界面下线，保持原值。
        g["gain"] = int(w["gain"].value())
        g["sensor_temp"] = float(w["sensor_temp"].value())
        try:
            g["binning"] = int(w["binning"].currentText())
        except ValueError:
            g["binning"] = 1
        g["filters"] = [x.strip() for x in w["filters"].text().split(",") if x.strip()]
        c = p.setdefault("calib", {})
        c["mode"] = {"主校准库": "library", "同批帧": "session",
                     "不校准": "off"}.get(w["calib_mode"].currentText(), "library")
        c["dark_lib"] = w["dark_lib"].text().strip()
        c["flat_lib"] = w["flat_lib"].text().strip()
        c["bias_lib"] = w["bias_lib"].text().strip()
        c["use_flat_dark"] = bool(w["use_flat_dark"].isChecked())
        c["match_temp_tol"] = float(w["match_temp_tol"].value())
        c["match_gain_tol"] = int(w["match_gain_tol"].value())
        c["match_exp_tol"] = float(w["match_exp_tol"].value())
        o = p.setdefault("output", {})
        o["dir"] = w["out_dir"].text().strip()
        o["name_tpl"] = w["name_tpl"].text().strip()
        o["save_fits"] = bool(w["save_fits"].isChecked())
        o["save_png"] = bool(w["save_png"].isChecked())
        o["save_report"] = bool(w["save_report"].isChecked())
        o["keep_process"] = bool(w["keep_process"].isChecked())
        o["process_dir"] = w["process_dir"].text().strip()
        pr = p.setdefault("process", {})
        pr["screen"] = {v: k for k, v in pm.SCREEN_LEVELS.items()}.get(
            w["screen"].currentText(), "balanced")
        pr["align"] = {v: k for k, v in pm.ALIGN_VALUES.items()}.get(
            w["align"].currentText(), "similarity")
        pr["align_strategy"] = {v: k for k, v in pm.ALIGN_STRGY_VALUES.items()}.get(
            w["align_strategy"].currentText(), "chain")
        pr["stack"] = {v: k for k, v in pm.STACK_VALUES.items()}.get(
            w["stack"].currentText(), "kappa")
        pr["ref"] = {v: k for k, v in pm.REF_VALUES.items()}.get(
            w["ref"].currentText(), "best")
        pr["ref_frame"] = w["ref_frame"].text().strip()
        pr["kappa"] = pm.norm_kappa(w["kappa"].text())              # v3.0.23
        pr["kappa_iters"] = pm.norm_kappa(w["kappa_iters"].text())
        pr["seg"] = w["seg"].currentText()
        pr["seg_min_frac"] = w["seg_min_frac"].currentText()
        cv = w["canvas"].currentText()
        pr["canvas"] = cv if cv in pm.CANVAS_VALUES.values() else pm.CANVAS_VALUES["min"]
        pr["min_cover"] = w["min_cover"].text().strip()
        pr["parallel"] = {v: k for k, v in pm.PAR_VALUES.items()}.get(
            w["parallel"].currentText(), "balanced")
        pr["gpu"] = {v: k for k, v in pm.GPU_VALUES.items()}.get(
            w["gpu"].currentText(), "auto")
        pr["sky_norm"] = bool(w["sky_norm"].isChecked())
        p["sessions"] = self._table_to_sessions()
        p["modified"] = time.strftime("%Y-%m-%d %H:%M")
        pm.project_stats(p)
        return p

    def save(self):
        try:
            p = self.collect_to_project()
            if p is None:
                return
            ok = (self.lib._save() if self.lib is not None
                  else pm.save_library([p]))
            if ok:
                self._baseline = self._snapshot()   # v3.0.26：保存后不再是「有改动」
                self.onSaved.emit(p)
            else:
                self._msgbox("保存失败", "项目库写入失败，请检查配置目录权限。",
                             hide_cancel=True).exec()
        except Exception:
            traceback.print_exc()
