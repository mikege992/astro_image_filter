"""AstroImageFilter · ② 对齐堆栈 页（Qt / WinUI-Fluent 版）

把 astro_stack 引擎接到 Qt 界面：抽帧 -> 星点对齐 -> Kappa-Sigma 堆栈 -> 出成品。
本文件是 Tkinter 版 stack_page.py（v2.12.0）的界面层重写版，算法一律不动。

修订记录
--------
v3.0.98 (2026-10-08)  统一「段内交集门限」默认值：界面控件 0.5 -> 0.8，配合项目默认 /
                      引擎 DEFAULTS（1.23.0）/ CLI 四处一致，预设项补进 0.8；顺带修掉
                      apply_config() 的一处静默失效 —— 该项目值原样套进 EditableComboBox
                      时，"0.80" 与预设 "0.8" 精确匹配不上会静默回落到 0，改为按数值
                      规格化后再填。判定逻辑未动。
v3.0.89 (2026-10-06)  同步版本标识（本页无逻辑改动）：项目库与封面流的封面圆角收小并改为四角全圆，改动在 project_lib_qt.py / ui_metrics.py。
v3.0.88 (2026-10-06)  同步版本标识（本页无逻辑改动）：项目库平铺卡片圆角与文字层级重做，改动在 project_lib_qt.py / ui_metrics.py。
v3.0.86 (2026-10-06)  堆栈参数新增「Kappa 低侧 / Kappa 高侧」两格（留空＝同 Kappa，
                      非法值拦下并提示）、「稳健 σ」开关（默认关：清热像素；实测会把
                      星翼当真离群裁掉、亮星测光暗约 3%，故默认关）与「天光方式」下拉
                      （加性平移 / 乘性缩放，归一化关掉时置灰）；_build_params /
                      collect_config / apply_config 三处同步，只增键 kappa_low /
                      kappa_high / robust_sigma / sky_norm_mode。配合引擎 v1.21.0
                      （可分侧阈值 + 稳健 σ 开关 + 天光乘性归一化）。
v3.0.85 (2026-10-06)  同步版本标识（本页无逻辑改动）：项目库平铺视图的选中高亮改
                      「外圈描边」，封面不再被填充盖住，改动在 project_lib_qt.py。
v3.0.84 (2026-10-06)  同步版本标识（本页无逻辑改动）：全局设置页「筛选与判据」改
                      三区 + 三级留白 + 分区可折叠（折叠态落 settings.json）。
v3.0.83 (2026-10-06)  同步版本标识（本页无逻辑改动）：全局设置页改「一个判据一张
  卡」，开关与它管的参数同卡、判据关掉时参数变灰不可改，改动在 settings_page_qt.py
  与 project_model.py。本页功能与布局不变。
v3.0.82 (2026-10-06)  同步版本标识（本页无逻辑改动）：全局设置入口移到顶部导航
  条最右端、设置页改「左侧分类 + 右侧内容」，改动在 astro_filter_gui_qt.py 与
  settings_page_qt.py。本页功能与布局不变。
v3.0.81 (2026-10-06)  运行流水落点改「过程文件目录」（用户：「过程文件单独占一个
  子文件夹，包括项目日志」）：引擎配置里已注入的 `process_dir` 优先，没有则按
  首个源帧文件夹的 `process_files` 兜底，再退到输出目录 —— 不再散在成品目录根。
  本页仍只给「放哪、算哪一类」，格式与留存一律在 applog。
v3.0.80 (2026-10-06)  同步版本标识（本页无逻辑改动）：项目库封面下方的摘要补
  「堆栈累计时间」，落在 project_lib_qt.py（`_cover_note` / `_reload_stack_hours`）。
  本页只随发布同步 __version__。
v3.0.79 (2026-10-06)  自动封面更新（本页只负责「喊一声」，判定与执行不在本页）：
  新增 `_cover_hook`（主窗口注入）+ `_fire_cover_hook()` —— 堆栈**成功出片**后把
  成品所在目录回调给主窗口，由它按输出目录反查项目并刷新封面。目录取自引擎结果里
  的 `out_png/out_fits` 真实路径（比读界面输入框准：留空时引擎会写回源帧文件夹）。
  失败 / 用户中止**不回调**。与 v3.0.78 停用的 `_pipeline_hook` 无关（不复用）。
v3.0.74 (2026-10-05)  同步版本标识（本页无逻辑改动）：进度卡片进度文案补单位
  （帧 / 帧 / 条带，在 astro_filter_gui_qt.py 的 PipelineCard）。本页自 v1.15.1
  起「堆栈」段就直接显示引擎下发的整句（参与叠加 N 帧 ｜ 内存分带 x/y），不受影响。
v3.0.68 (2026-10-05)  同步版本标识（本页无逻辑改动）：视图滚动条统一
  （qt_ui_kit.install_fluent_scrollbars）落在 project_lib_qt.py 的平铺视图与帧组树；
  护栏脚本扩 L 组。
v3.0.67 (2026-10-05)  滚动框统一走 qt_ui_kit.make_scroll_area（全项目唯一入口）：
  本页 self.scroll 由裸 ScrollArea() 改为调该入口，按钮文案 / 滚动条样式不变。
  配套加了一致性护栏 _selftest_3067_consistency.py，防止「同一个东西两种做法」复发。
v3.0.66 (2026-10-05)  结构整理（**界面行为零变化**）：把原先本文件与
  astro_filter_gui_qt.py 各写一份的「滚轮转发」（_WheelRelay / WheelRelay /
  install_wheel_relay）与「消息弹窗」（_ask / _warn / _err）统一收进
  qt_ui_kit.py。本文件只保留同名转发方法（取父窗口仍走 _parent_window），
  调用点一字未改；顺手清掉因此不再使用的导入。
v3.0.62 (2026-10-04)  同步版本标识（本页无逻辑改动）：「一键执行按帧组分别处理」
  落在 pipeline_runner.py 与 project_model.py。
v3.0.61 (2026-10-04)  同步版本标识（本页无逻辑改动）：帧组多指向的扫描进度 /
  提醒 / 按坐标拆分落在 project_lib_qt.py 与 project_model.py。
v3.0.0 (2026-09-26)
  1. 由 Tkinter 版 stack_page.py v2.12.0 迁移为 PySide6 + qfluentwidgets 实现，
     界面按 WinUI(Fluent) 风格重置（卡片式分组、圆角控件、跟随主题的浅色/暗色）。
  2. 功能逐项对齐 v2.12.0：① 帧来源（识别 OK 帧 / 输入目录全部帧 / 指定目录）
     ＋ 可用帧统计 ＋ 刷新；② 对齐与堆栈（对齐模式 / 堆栈模式 / Kappa 倍数 /
     迭代轮数）；③ 叠加策略（分段 / 参考帧 / 段号 / 段内交集门限 / 画幅 /
     最低覆盖帧数 / 对齐模式下拉 ＋ 并行档位 ＋ GPU ＋ 本机性能推荐行）；
     ④ 输出（自定义输出目录 / 成品 FITS / PNG / 对齐报告 / 过程文件目录 /
     运行结束后清理过程文件）；⑤ 运行（开始对齐堆栈 / 中止 / 进度条 / 进度文案）。
  3. 双维度进度文案与完成摘要口径保持 v2.10.1：堆栈阶段直接显示引擎下发的
     「参与叠加 N 帧 ｜ 内存分带 x/y」；完成摘要给全「参与叠加 / 剔除 / 分带 /
     画幅」，并单独给出剔除原因分布与本次生效的对齐档位。
  4. 成品预览（v2.9.5 / v2.10.0 口径）：堆栈完成后自动回读成品数据，支持
     亮度 EV / 白点 / asinh 三滑块现场重拉伸（只动屏幕像素，不写 PNG、
     不改成品 FITS）、「自动」一键回到方案 D 口径、「打开 FITS」载入磁盘任意成品预览。
  5. 悬停风险提示（v2.12.0 文案）：改用 Qt 原生 ToolTip 实现（ToolTipFilter，
     延时 350ms、移开/点击即收），挂在「对齐模式」「并行档位」两个下拉上。
  6. 后台任务改用 QThread + 信号槽：引擎在工作线程运行，日志/进度/完成/异常
     一律经信号回主线程刷新，界面不阻塞（禁止在工作线程触碰任何控件）。
  7. 运行区（开始对齐堆栈 / 中止 / 进度）钉在左栏底部不随滚动；参数区放进
     可滚动容器，并实装滚轮转发过滤器——悬停在子控件（下拉/按钮/标签）上时
     滚轮同样能滚动参数区，修复 Tk 版「滚轮绑在子控件上失效」的历史缺陷。
  8. 配置读写完全沿用 Tk 版口径：collect_config() / apply_config() 的键名与
     取值方式逐项一致，config.json 的 "stack" 节保持向后兼容（含 v2.12.0 的
     align_strategy、v2.11.0 的 parallel / gpu、v2.9.5 的 pv_* 滑块口径）。
  9. 引擎 astro_stack.py 一行未改；旧 Tkinter 版 stack_page.py 保留不删。
 10. 成品 FITS 开关文案改为「堆栈成品 FITS（32 位，另附 16 位整数版）」——引擎
     默认 save_fits16=True，勾选后会写出 32 位与 16 位各 1 个 FITS（与 Tk 版
     实际行为一致），原「只写这 1 个文件」表述与实际产物不符，此处更正文案。
 11. _build_params() 末尾支持 self._extra_params 覆盖引擎参数（仅供 --selftest
     回归验证使用，正常运行时不设置，不影响用户侧行为）。

v3.0.1 (2026-09-27)
  1. 修暗色模式下「左侧参数列底色仍为白色」：参数区 ScrollArea 的视口与内容承载件
     按 Qt 调色板取色，而 qfluentwidgets 的 setTheme() 只重设已注册控件的 QSS、
     不动调色板，深色下便残留浅色。现对参数区滚动容器调用
     qt_ui_kit.make_scroll_theme_aware()，让视口 / 承载件透明、透出页面底色。
  2. 分栏手柄配色随主题（qt_ui_kit.apply_splitter_style），并新增
     refresh_theme_colors() 供主窗口在切换浅色/暗色后回调刷新。
  3. 页面切换导航由「左侧导航栏」改为「窗口顶部横向导航栏」（改动在主文件
     astro_filter_gui_qt.py），本页自身功能与布局不变。

v3.0.57 (2026-10-03)  新建项目默认分段策略同步为「不分段：全部帧一起叠加」：
  1. `seg_box` 默认值由 SEG_LARGEST（只堆最大段）改为 **SEG_OFF**（不分段），
     与项目详情页「新建项目」的默认口径一致（用户要求：新建项目默认不分段、
     全部帧一起叠加）；
  2. 只改**默认值**——用户手选过的仍由 config.json 的 stack 节回填，
     旧配置不受影响。

v3.0.51 (2026-10-02)  移除「指定段号」叠加策略与「段号」参数（用户：「分段策略
  里面有个指定段号策略，删除不要了，相应的段号参数也不要了」）：
  1. 删掉 `SEG_ONE` 常量并从 `SEG_VALUES` 移除，下拉只剩 只堆最大段（推荐）/
     逐段全部输出 / 不分段：全部帧一起叠加；
  2. 左栏「段号」输入框 `segno_edit` 整行删除，`_sync_seg_state()` 里对应的
     enable 联动一并去掉（只留「交集门限」的联动）；
  3. `_build_params()` 删掉 `elif seg == SEG_ONE` 分支——非「不分段」时
     `seg_index` 一律 0，段由引擎自行决定；
  4. `collect_config()` 不再产出 `seg_no` 键、`apply_config()` 不再回填它
     （旧 config.json 里残留的 `seg_no` 无害，只是不再被读取）。

v3.0.45 (2026-10-02)  同步版本标识（本页无逻辑改动）：自动处理消息卡三处修饰
  （删「项目：」重复行 / 停止按钮紧凑化 / 图标提示框改 ToolTipFilter），见
  astro_filter_gui_qt.py 的 v3.0.45 条目。

v3.0.42 (2026-10-02)  同步版本标识（本页无逻辑改动）：启动体验两处修正——顶层
  窗口不再闪白（Qt 顶层窗口默认不按 QPalette.Window 绘制自身，改为开启
  setAutoFillBackground）、`启动_GUI.bat` 的第 4 段由「写死 ping -n 11 干等
  10 秒」改为短轮询（2 秒先看一次，查不到再续等）。实测归因见
  astro_filter_gui_qt.py 的 v3.0.42 条目。
v3.0.39 (2026-10-02)
  同步版本标识（本页无逻辑改动）：新建项目自动带出的项目名 / 设备名剥掉下划线
  后缀（`M42_sub` → `M42`，只剥已知帧类型后缀且只剥最后一段）。改动在
  project_model.py 与 project_lib_qt.py。本页自身功能与布局不变。

v3.0.38 (2026-10-02)
  同步版本标识（本页无逻辑改动）：新建项目卡片「素材存放位置」提到首行并自动
  带出项目名（文件夹名）与拍摄设备名称（探素材 FITS 头的 INSTRUME/TELESCOP/
  CAMERA），拍摄设备名称取消必填。改动在 project_model.py 与
  project_lib_qt.py。本页自身功能与布局不变。

v3.0.37 (2026-10-02)
  同步版本标识（本页无逻辑改动）：三档筛选参数补上拉线判据（拉线检出开关 +
  拉线形状比 / 小星点拉线形状比 / 拉线占比上限），在 project_model.py 与
  project_lib_qt.py。本页自身功能与布局不变。

v3.0.34 (2026-10-02)
  同步版本标识（本页无逻辑改动）：项目详情页「筛选参数」档位可自定义（下拉框
  右侧灰色齿轮 → 三档并排弹框）在 project_lib_qt.py 与 project_model.py。
v3.0.33 (2026-10-02)
  同步版本标识（本页无逻辑改动）：项目库开关宽度由 40 收回 44（胶囊右端被裁
  4px、圆角被切平）在 project_lib_qt.py 与 ui_metrics.py。
v3.0.32 (2026-10-02)
  同步版本标识（本页无逻辑改动）：开关内「On」「Off」文字清除与校准段参数行
  并入主栅格在 project_lib_qt.py。
v3.0.31 (2026-10-01)
  同步版本标识（本页无逻辑改动）：项目库四项缺陷修复（新建项目打开错项目 /
  返回与删除卡顿 / 删除后光标跳回第一个 / 开关右缘参差）在 project_lib_qt.py。
v3.0.30 (2026-10-01)
  同步版本标识（本页无逻辑改动）：新建项目悬浮卡片、项目详情页结构重构
  （概览/器材/校准三卡并入处理卡三段）均在 project_lib_qt.py。
v3.0.29 (2026-10-01)
  界面间距改由 8pt 栅格令牌供给（新增 ui_metrics.py，界面间距的唯一出处）：
  本页所有 setSpacing / setContentsMargins 不再写字面量——页根
  PAD_PAGE(16,8,16,8) + FRAME_GAP(8)；左栏 / 运行区 / 预览卡 / 帧列表卡
  PAD_CARD(12,8,12,8)，参数卡之间 CARD_GAP(16)，卡内行距 ROW_GAP(4)
  （与控件高 28 合成行节距 32 = 8×4）；参数区承载件右留白 8→16 给滚动条让位。
  本页自身功能、参数口径与布局结构均未改动。
v3.0.28 (2026-10-01)
  同步版本标识（本页无逻辑改动）：左下角进度浮层卡片底板修复在
  astro_filter_gui_qt.py。
v3.0.27 (2026-10-01)
  同步版本标识（本页无逻辑改动）：详情页排版栅格化在 project_lib_qt.py。
v3.0.26 (2026-10-01)
  同步版本标识（本页无逻辑改动）：详情页版式重排与离开保存询问在 project_lib_qt.py
  与主窗口 astro_filter_gui_qt.py。
v3.0.25 (2026-10-01)
  同步版本标识（本页无逻辑改动）：详情页表单对齐修订在 project_lib_qt.py。
v3.0.24 (2026-10-01)
  同步版本标识（本页无逻辑改动）：自动处理已迁到 pipeline_runner 独立后台
  执行器。v3.0.78 起本页的手工执行事件**不再注入**左下角进度卡片
  （卡片只呈现自动处理；手动执行状态就留在本页状态栏上，见 _on_batch_done）。
v3.0.23 (2026-09-30)
  Kappa 清洗统一走数据层：_norm_kappa 改为委托 project_model.norm_kappa，
  唯一定义在数据层 normalize_project（读/存库时就地修正旧值），本页不再自持实现。
v3.0.22 (2026-09-30)
  1. 接入全局执行状态条（PipelineBar 在 astro_filter_gui_qt.py，本页只上报）：
     新增 _pipeline_hook + _fire_pipeline 注入惯例（同 _worker_done_hook）。
     start → 对齐段 running；_on_step_ui 引擎 kind 映射：load/align → 对齐段、
     stack/out → 叠加段；_on_done → done（用户中止 → idle）；
     _on_error（worker 级崩溃，sig_done 不会发）→ 两段 error。

v3.0.21 (2026-09-30)
  1. 本版本仅同步版本标识，本页代码未改动。本次功能改动落在 project_lib_qt.py：
     帧组分组树配色彻底深色化（不再依赖 isDarkTheme() 分支）+ 帧组默认收拢。

v3.0.20 (2026-09-30)
  1. 修复「打开 GUI 后堆栈页 Kappa 默认值不对」：config.json / 项目传入的旧值（"3.0" 或
     历史两档写法 "3.0,2.5"）会被 apply_config 原样套入输入框，覆盖掉默认 "3"。新增
     _norm_kappa() 清洗——剥去 .0 显示为 "3"、截断两档逗号取第一段、无法解析回退 "3"，
     保证打开后稳定显示整数 3。

v3.0.19 (2026-09-30)
  1. Kappa 默认参数从 "3.0" 改为整数 "3"（与 project_model.py / astro_stack.py 统一，
     修复项目库 "3.0,2.5" 经一键执行导致的 float 解析崩溃）。本页唯一改动点。

v3.0.15 (2026-09-30)
  1. 本版本仅同步版本标识，本页代码未改动。项目库相关的天体识别、智能镜锁定、
     翻页/平铺、配色统一、封面比例、输出目录默认、GPU 检测等改动落在
     project_lib_qt.py / catalog.py / project_model.py。

v3.0.14 (2026-09-30)
  1. 本版本仅同步版本标识，本页代码未改动。帧组页扫描/分组、处理页筛选三档、
     天光归一化默认开等改动落在 project_lib_qt.py / project_model.py。

v3.0.13 (2026-09-30)
  1. 本版本仅同步版本标识，本页代码未改动。器材预设库、默认 Seestar S30 Pro、
     详情保存按钮改小、封面自动取用本页堆栈/导出成品（扫描项目输出目录）等
     改动落在 gear_presets.py / project_model.py / project_lib_qt.py。

v3.0.12 (2026-09-30)
  1. 本版本仅同步版本标识，本页代码未改动。修项目详情页「配置分组」左栏配色
     （左栏改自绘 GroupNavWidget，不再破坏 qfluentwidgets 按钮 QSS）落在
     project_lib_qt.py。

v3.0.11 (2026-09-30)
  1. 本版本仅同步版本标识，本页代码未改动。新增「① 项目库」页（project_model.py +
     project_lib_qt.py）落在主文件与新模块；项目详情里的「处理」分组沿用本页的
     取值口径（canvas / stack / ref / parallel / gpu / align_strategy 等），
     「在堆栈页打开」时走本页 apply_config()，与本页控件一一对应。

v3.0.10 (2026-09-30)
  1. 本版本仅同步版本标识，本页代码未改动。去掉切页「弹入 / 下拉」动画（关闭
     FluentWindow stackedWidget 的 PopUpAniStackedWidget 位移）落在主文件
     astro_filter_gui_qt.py 的 _setup_top_navigation() / _switch_page()。

v3.0.9 (2026-09-29)
  1. 本版本仅同步版本标识，本页代码未改动。① 页结果表格的配色改造（中性斑马纹 +
     判定徽章 VerdictDelegate）全部落在 astro_filter_gui_qt.py。

v3.0.8 (2026-09-29)
  1. 修预览摩尔纹：PvView 原先直接把整幅 QPixmap 交给 QPainter 缩到显示尺寸，
     Qt 的 SmoothPixmapTransform 是双线性，把 4K 帧压到几百像素宽时相当于欠采样，
     星点密集区出现摩尔纹 / 锯齿。现新增 _display_pix()：缩小显示时改由 PIL 用
     LANCZOS（带 reducing_gap 预降采样）先算出目标尺寸的图再做 1:1 绘制；放大
     显示仍走原路径，不做无谓重采样。结果按尺寸缓存，换图 / 清空时作废。
     （① 页单帧预览与本页成品预览共用 PvView，两处同时受益。）
  2. 深色单主题：本页无独立主题控件，随主窗口恒定深色，原有 isDarkTheme() 分支
     保持不动、继续正常工作。
  3. 配置键、引擎调用方式、进度与预览的既有行为一律未改动。

v3.0.7 (2026-09-29)
  1. 修复「① 页筛完之后转到 ② 页，目录 / OK 帧 / 可用帧数量全都没继承过来」：
     根因是本页 self.app 拿到的是主窗口 MainWindow，而识别结果 rows 与输入目录
     input_path() 挂在筛选页 FilterPageQt 上，MainWindow 两者都没有——
     _ok_frames() 的 getattr(self.app, "rows") 恒为 None、_all_frames() 的
     self.app.input_path() 恒抛 AttributeError 被吞掉，于是「识别结果 OK 帧」与
     「输入目录全部帧」两个来源永远收不到帧、「可用帧」永远显示 0、帧列表也拿不到
     ①页星点数据。现新增 _filter_page() 统一解析筛选页（优先主窗口的 filter_page，
     取不到再退回 self.app，兼容自检直接传筛选页的写法），三处取数改走它。
  2. 新增 sync_from_filter(path)：① 页输入目录一变化就同步进本页「指定目录」输入框，
     仅在该框为空、或当前内容正是上一次自动同步进去的值时才覆盖——用户手工挑过目录
     就不动，不顶掉用户选择。此前只在「帧来源＝指定目录且输入框为空」时才同步，
     默认档位（识别结果 OK 帧）下目录永远带不过来。
  3. 界面布局、引擎调用方式、配置键、进度与预览等既有行为一律未改动。

v3.0.6 (2026-09-29)
  1. 新增「天光背景归一化」勾选项（默认关闭），位于「③ 叠加策略」卡片内，直接映射
     引擎 astro_stack.py v1.19.0 的 sky_norm：勾上后合成前逐帧估计天光背景并加性平移
     到统一基准，消除大位移 / 多夜次 / 混滤镜（LP + IRCUT）堆栈时「不同区域实际参与
     合成的帧子集不同」造成的亮度台阶（成品左区相对中心偏暗的平滑落差）。
  2. 悬停提示说明该功能只做加法、不做乘性缩放（目标上的相对通量不变），并注明关闭
     （默认）时引擎输出与 v1.18.0 逐位一致，可与历史成品直接对比。
  3. 配置口径只增不改：collect_config() 新增 stack.sky_norm（布尔），apply_config()
     读不到该键时回退默认「关闭」，旧 config.json 仍可正常载入。
  4. 界面布局、引擎调用方式、进度与预览等既有功能一律未改动。

v3.0.5 (2026-09-28)
  按用户反馈修左栏三处宽度 / 对齐问题（只动界面布局，不碰引擎与算法）：
  1. 「① 帧来源」的「指定目录」下拉框不再 setMinimumWidth(240) 撑宽——改为按最长
     选项文字定宽、行尾留白；左栏变窄时随栏收缩，选中的完整文字与选项文字均可悬停
     查看（下拉框、目录输入框、开关、被限宽的标签都补了悬停提示）。
  2. 「② 对齐与堆栈」四个参数行不再被 QGridLayout 的拉伸列顶到整行最右：统一改为
     「标签左对齐固定宽 + 控件紧随其后 + 行尾留白」——标签列宽按最长标签的字体宽度
     统一推算（下限 LABEL_W_MIN / 上限 LABEL_W_CAP），下拉与短输入框按内容定宽，
     路径输入框只在同行剩余空间内自适应并封顶。
  3. 「③ 叠加策略」逐行排查越界：删除全部 setMinimumWidth(180~300) 硬下限（左栏被
     拖窄时它们会顶破左栏、遮挡内容）；原「参考帧 + 指定参考帧」「段号 + 段内交集
     门限 + ×原图」「并行档位 + GPU + 下拉」三行控件总宽超出左栏，现拆为独立行；
     所有控件宽度一律由 _LeftWidthPolicy 按字体与左栏可用宽度推算，任何控件都不
     越出左栏、不遮挡。
  4. 新增左栏宽度策略 _LeftWidthPolicy：首建、分栏拖动（splitterMoved）、窗口缩放
     （resizeEvent）时重新推算，控件宽度始终跟随左栏宽度；左栏最小宽度按字体推算，
     分栏手柄拖到最窄也放得下「标签 + 控件」。
  5. 过长的开关文案（输出目录 / 对齐报告 / 清理过程文件）精简到左栏放得下，细节仍由
     卡片下方说明文字承载；长说明文字统一允许折行，不再撑宽左栏。
  6. 可用宽度口径加固：控件宽度按「左栏自身宽度 - 固定损耗」与「滚动视口宽度 - 固定
     损耗」两者的较小值推算（VIEW_CONTENT_PAD）——首帧或分栏结算过程中承载件几何
     滞后时不会把控件算宽、导致内容被左栏裁掉；首次显示后由事件循环下一拍再复算一次。
  7. 行尾留白加固：所有「标签 + 宽控件」行、以及「扫描目录 / 输出目录 / 过程文件
     目录」等路径行都在行尾显式 addStretch(1)——控件到达宽度上限后剩余空间落在行尾，
     不再被行内均摊到行首（否则标签会被挤离左对齐线，出现 7px 缩进）。
  8. 既有功能、配置读写口径（collect_config / apply_config）、浅 / 暗主题与可拖动
     分栏一律不变。

v3.0.4 (2026-09-27)
  按用户反馈微调本页三处界面问题（只动界面，不碰引擎与算法）：
  1. 「① 帧来源」的目录输入框不再一路拉满整栏：按当前字体宽度限制其最大宽度，
     「浏览」按钮紧贴输入框右侧，行尾留白由布局承担；占位文案精简为「指定帧目录
     路径」，避免缩窄后提示文字被截断。
  2. 整体收窄左栏：页面级分栏初始比例由 [430, 860] 调整为 [360, 930]，并给左右两栏
     补设拉伸因子（左 0 / 右 1），窗口变大时新增宽度全部给右栏；比例驱动、不用硬编码
     像素卡死，分栏手柄照旧可拖动。
  3. 帧列表「文件名」列过长时折叠显示为「前段*后段」——保留开头 FOLD_HEAD 个字符 +
     「*」+ 结尾 FOLD_TAIL 个字符（结尾段至少覆盖扩展名，保证格式仍可辨认），总长
     不超过 FOLD_MAX_LEN；该列加悬停提示显示完整文件名。折叠逻辑抽成模块级纯函数
     fold_filename()，便于回归验证；列宽沿用原有 Stretch 自适应。
  4. 输出选项、预览回读、三滑块现场重拉伸、进度与对齐档位等既有功能与浅 / 暗主题
     适配均未改动。

v3.0.3 (2026-09-27)
  本页布局与功能未改动，仅随主程序同步版本标识（主窗口改为默认启动即最大化，
  见 astro_filter_gui_qt.py 的 v3.0.3 修订说明）。

v3.0.2 (2026-09-27)
  1. 右栏布局对齐 Tkinter 版 stack_page.py v2.12.0 结构（只动布局，不动功能）：
     原为「预览 / 帧列表」上下竖排、运行日志横跨页面底部；现右栏垂直分为上下两块
     —— 上方再水平分为左右（左＝成品预览框，占比明显更大；右＝帧列表，占比较小），
     下方为运行日志框。
  2. 三处分栏一律用 QSplitter 实现、可拖动：页面级左右分栏 self._splitter（参数区 |
     右栏）、右栏上下分栏 self._right_split（预览/帧列表 | 日志）、右上左右分栏
     self._top_split（成品预览 | 帧列表，初始 [900, 380]，预览侧拉伸因子更大）；
     手柄配色随主题（qt_ui_kit.apply_splitter_style），refresh_theme_colors() 一并刷新。
  3. 日志框（self.log_txt）取消原 150px 高度上限，改由上下分栏与 96px 最小高度约束，
     否则拖动分栏时日志框无法长高；预览框最小高度 240px、帧列表最小高度保持原样。
  4. 预览回读、三滑块现场重拉伸、自动 / 打开 FITS、帧列表单选预览 / 双击设参考帧、
     双维度进度、对齐档位、输出选项等既有功能与浅 / 暗主题适配均未改动。

对外接口（供 astro_filter_gui_qt 调用）：
    StackPageQt(app, parent=None)   构造即完成布局
    .collect_config() -> dict       取当前设置写入 config.json
    .apply_config(dict)             启动时回填设置
"""

import json
import os
import traceback

import applog                  # v3.0.70：全项目唯一的日志出口（本文件只做薄调用）
import project_model as pm     # v3.0.23：kappa 清洗统一走数据层，避免实现漂移

from PySide6.QtCore import Qt, QTimer, Signal, QThread
from PySide6.QtGui import QImage, QPixmap, QPainter, QColor, QFont
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QSplitter, QFileDialog,
    QSizePolicy, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QScrollArea,
)
from qfluentwidgets import (
    CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel, TitleLabel,
    ComboBox, EditableComboBox, LineEdit, PushButton, PrimaryPushButton, TransparentPushButton,
    SwitchButton, Slider, TableWidget, PlainTextEdit, ProgressBar, ScrollArea,
    ToolTipFilter, ToolTipPosition, FluentIcon, InfoBar, InfoBarPosition,
    isDarkTheme,
)
from qt_ui_kit import (PBtn, TTBtn, Edit, Lbl, HSlider, accent_text_color,
                       apply_splitter_style, make_scroll_theme_aware,
                       make_scroll_area,
                       install_wheel_relay,
                       ask as ask_box, warn as warn_box,
                       err as err_box, info as info_box)
import ui_metrics as M      # v3.0.29：8pt 栅格间距令牌（界面间距的唯一出处）

from PIL import Image

try:
    import astro_stack as ast
except Exception:                                            # 引擎缺失不致命
    ast = None

try:
    import astro_image_filter as af
except Exception:
    af = None

__version__ = "3.0.99"

EXTS = tuple(getattr(af, "SUPPORTED_EXTS", (
    ".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf", ".dng", ".orf",
    ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")))

# ---- 下拉取值表（与 Tk 版逐项一致，配置口径不变） ---- #
SRC_OK = "识别结果 OK 帧"
SRC_ALL = "输入目录全部帧"
SRC_DIR = "指定目录"
SRC_VALUES = [SRC_OK, SRC_ALL, SRC_DIR]

SEG_LARGEST = "只堆最大段（推荐）"
SEG_ALL = "逐段全部输出"
SEG_OFF = "不分段：全部帧一起叠加"
# v3.0.51：移除「指定段号」策略（SEG_ONE）与段号参数 seg_no——下拉只剩三项，
# 段由引擎自动选（只堆最大段）或逐段全出，不再让用户按段号指定。
SEG_VALUES = [SEG_LARGEST, SEG_ALL, SEG_OFF]

CANVAS_ITEM = {"最小化：全体帧公共交集（推荐）": "min",
               "重心：对准数据重心并避开未覆盖角（画幅更大）": "cog",
               "最大化：全体帧并集（画幅最大）": "max"}
CANVAS_ITEM_R = {v: k for k, v in CANVAS_ITEM.items()}
ALIGN_ITEM = {"相似变换（平移+旋转+缩放）": "similarity", "纯平移": "translation"}
ALIGN_ITEM_R = {v: k for k, v in ALIGN_ITEM.items()}
STACK_ITEM = {"Kappa-Sigma（推荐）": "kappa", "均值": "mean", "中位数": "median"}
STACK_ITEM_R = {v: k for k, v in STACK_ITEM.items()}
# v1.21：天光归一化方式（引擎 sky_norm_mode）——add=加性平移（保通量）；mul=乘性缩放（拉平滤镜差）
SKY_MODE_ITEM = {"加性平移": "add", "乘性缩放": "mul"}
SKY_MODE_ITEM_R = {v: k for k, v in SKY_MODE_ITEM.items()}
REF_ITEM = {"星点最多（推荐）": "best",
            "覆盖优先：帧数最多的段内取": "cover",
            "首帧": "first",
            "中间帧": "middle",
            "手动指定（填序号或文件名）": "manual"}
REF_ITEM_R = {v: k for k, v in REF_ITEM.items()}
PAR_ITEM = {"省电：单进程（占用最低）": "eco",
            "均衡：物理核-1（推荐）": "balanced",
            "激进：逻辑核-1（最快，占用最高）": "aggressive"}
PAR_ITEM_R = {v: k for k, v in PAR_ITEM.items()}
GPU_ITEM = {"自动：有 CUDA 设备才用，否则回退 CPU（推荐）": "auto",
            "强制：允许 OpenCL 旁路": "force",
            "关闭：只用 CPU": "off"}
GPU_ITEM_R = {v: k for k, v in GPU_ITEM.items()}
ALIGN_STRGY_ITEM = {"链式（默认）：逐帧依赖上一帧，结果与历史逐位一致": "chain",
                    "并行：每帧独立对参考帧解算（可多进程，速度快）": "parallel"}
ALIGN_STRGY_ITEM_R = {v: k for k, v in ALIGN_STRGY_ITEM.items()}

# 悬停风险提示文案（沿用 v2.12.0 原文）
TIP_ALIGN_STRGY = (
    "风险提示：并行对齐会解除逐帧链式约束，在大位移或星点稀少时可能引入对齐偏差。\n"
    "追求与链式完全一致的像素结果，请保持「链式」（默认）。\n"
    "链式：每帧先直接对参考帧解算，失败则链式对齐上一成功帧，可救回大位移帧，只能串行。\n"
    "并行：每帧独立对同一参考帧解算，帧间零依赖、可多进程并行，速度快。")
TIP_PARALLEL = (
    "并行档位：控制多进程并发的规模（星点检测 / 对齐全并行 / 分带叠加共用本档位）。\n"
    "省电=单进程；均衡=物理核-1（默认）；激进=逻辑核-1（最快，内存占用最高）。\n"
    "注意：仅在「对齐模式」选「并行」时，本档位才会影响对齐阶段的耗时；\n"
    "选「链式」时对齐阶段逐帧链式依赖，保持串行，本档位只作用于星点检测与分带叠加。")
# v3.0.6：天光背景归一化（引擎 v1.19.0）开关说明
TIP_SKY_NORM = (
    "天光背景归一化（引擎 v1.19.0，默认关闭）：\n"
    "勾上后，合成前逐帧估计天光背景水平并加性平移到统一基准（只做加法、不做乘性缩放），\n"
    "用于消除大位移 / 多夜次 / 混滤镜（LP + IRCUT）堆栈时「不同区域实际参与合成的帧子集\n"
    "不同」造成的亮度台阶（成品一边偏亮、一边偏暗的平滑落差）。\n"
    "星点与目标的相对通量不变；关闭（默认）时引擎输出与 v1.18.0 逐位一致，可与历史成品对比。\n"
    "注意：它只把背景水平拉平，不改变单帧内的光害梯度与滤镜造成的目标色差。")


TIP_ROBUST_SIGMA = (
    "稳健 σ（引擎 v1.21.0，默认关闭）：\n"
    "开启后 Kappa-Sigma 的起点改用中位数、σ 改用 1.4826×MAD（沿帧轴逐像素），\n"
    "用于压制固定图案热像素——旧口径下同一位点反复偏高会把均值与 σ 一起抬高，\n"
    "离群点反而躲进 μ+κσ 里剔不掉。\n"
    "⚠️ 默认关闭：MAD 在星翼这种「带真实视宁度散布」的非高斯分布上偏小，会把星翼当真\n"
    "离群裁掉（孔径测光实测亮星变暗约 2.8%~7.5%）。素材无孤立热点时不要开；关闭时输出\n"
    "与旧版 v1.20.2 逐位一致。")


# ====================================================================== #
# 小工具
# ====================================================================== #
def pil_to_pixmap(pil_img):
    """PIL.Image -> QPixmap（RGB 统一转换，避免通道数不一致炸掉渲染）。"""
    img = pil_img
    if img.mode != "RGB":
        img = img.convert("RGB")
    data = img.tobytes("raw", "RGB")
    qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def _add_to_splitter(parent, widget, stretch):
    """v3.0.2：把卡片加进 QSplitter（QSplitter.addWidget 不接受 stretch 参数），
    同时用 setStretchFactor 表达「预览大 / 帧列表小」的占比意图。"""
    parent.addWidget(widget)
    try:
        parent.setStretchFactor(parent.indexOf(widget), stretch)
    except Exception:
        pass


# v3.0.4：帧列表「文件名」列的折叠口径（超出 FOLD_MAX_LEN 才折叠）
FOLD_MAX_LEN = 34      # 折叠后显示的最大字符数（含「*」与扩展名）
FOLD_HEAD = 21         # 折叠时保留的开头字符数
FOLD_TAIL = 12         # 折叠时保留的结尾字符数（至少覆盖扩展名）


def fold_filename(name, max_len=FOLD_MAX_LEN, head=FOLD_HEAD, tail=FOLD_TAIL):
    """v3.0.4：过长文件名折叠成「前段*后段」，返回 (显示名, 是否折叠)。

    规则：
      1. 长度不超过 max_len 的名字原样返回（不折叠、不加「*」）；
      2. 超长时保留开头 head 个字符 +「*」+ 结尾 tail 个字符，总长不超过 max_len；
      3. 结尾段至少覆盖扩展名（tail 不小于扩展名长度），保证「.fits / .tif」等
         格式后缀仍可辨认；
      4. 纯函数、不依赖控件，便于回归验证；折叠后若并不比原名短则仍按原名显示。
    """
    name = str(name or "")
    if len(name) <= max_len:
        return name, False
    ext = os.path.splitext(name)[1]
    tail = max(int(tail), len(ext))
    tail = min(tail, max(1, max_len - 2))
    head = max(1, max_len - tail - 1)
    if head + tail + 1 >= len(name):
        return name, False
    return name[:head] + "*" + name[-tail:], True


# ====================================================================== #
# 预览画布（滚轮缩放 / 拖拽平移，居中适配）
# ====================================================================== #
class PvView(QWidget):
    """成品/单帧预览：适配窗口居中显示，滚轮缩放、拖拽平移（不写盘）。"""

    def __init__(self, parent=None):
        super().__init__(parent)
        self._pix = None
        self._pil = None            # v3.0.8：保留原始 PIL 供高质量重采样
        self._sc_pix = None         # v3.0.8：降采样结果缓存
        self._sc_key = None
        self._zoom = 1.0
        self._off_x = 0
        self._off_y = 0
        self._drag = None
        self.hint = "堆栈完成后在此预览（滚轮缩放 / 拖拽平移）"
        self.setMinimumSize(240, 180)
        self.setSizePolicy(QSizePolicy.Expanding, QSizePolicy.Expanding)
        self.setMouseTracking(True)

    # ---- 数据 ---- #
    def set_pil(self, pil, reset_view=False):
        try:
            self._pix = pil_to_pixmap(pil)
        except Exception:
            self._pix = None
        self._pil = pil
        self._sc_pix = None         # 换图即作废缓存
        self._sc_key = None
        if reset_view:
            self._zoom = 1.0
            self._off_x = 0
            self._off_y = 0
        self.update()

    def clear(self, hint=None):
        self._pix = None
        self._pil = None
        self._sc_pix = None
        self._sc_key = None
        if hint is not None:
            self.hint = hint
        self._zoom = 1.0
        self._off_x = 0
        self._off_y = 0
        self.update()

    def has_image(self):
        return self._pix is not None

    def zoom_to(self, factor):
        self._zoom = max(0.05, min(12.0, float(factor)))
        self.update()

    def zoom_by(self, ratio):
        self.zoom_to(self._zoom * ratio)

    def fit(self):
        self._zoom = 1.0
        self._off_x = 0
        self._off_y = 0
        self.update()

    @property
    def zoom(self):
        return self._zoom

    # ---- 绘制 ---- #
    def _display_pix(self, nw, nh):
        """按目标尺寸取出用于绘制的 QPixmap（v3.0.8：修摩尔纹）。

        原先直接把整幅 QPixmap 交给 QPainter 缩到显示尺寸——Qt 的
        SmoothPixmapTransform 是双线性，把 4K 帧压到几百像素宽时相当于欠采样，
        星点密集区会出现摩尔纹 / 锯齿。这里在缩小显示时改由 PIL 用 LANCZOS
        （带 reducing_gap 预降采样）先算出目标尺寸的图，再做 1:1 绘制；
        放大显示（nw 不小于原宽）仍走原路径，避免无谓的重采样开销。
        """
        src = self._pil
        if src is None or nw >= int(src.size[0]):
            return self._pix
        key = (nw, nh)
        if self._sc_key == key and self._sc_pix is not None:
            return self._sc_pix
        try:
            resample = getattr(getattr(Image, "Resampling", Image), "LANCZOS")
        except Exception:
            resample = getattr(Image, "LANCZOS", getattr(Image, "BICUBIC", 3))
        try:
            small = src.resize((nw, nh), resample, reducing_gap=3.0)
        except TypeError:                 # 老版本 Pillow 无 reducing_gap 参数
            small = src.resize((nw, nh), resample)
        try:
            pix = pil_to_pixmap(small)
        except Exception:
            return self._pix
        self._sc_key = key
        self._sc_pix = pix
        return pix

    def paintEvent(self, _ev):
        p = QPainter(self)
        p.fillRect(self.rect(), QColor("#00000000"))
        w, h = self.width(), self.height()
        if self._pix is None or self._pix.isNull():
            p.setPen(QColor("#7d9cc9" if isDarkTheme() else "#5f7ea8"))
            p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.hint)
            p.end()
            return
        base = min(max(80, w - 12) / self._pix.width(),
                   max(80, h - 12) / self._pix.height())
        z = base * self._zoom
        nw = max(1, int(self._pix.width() * z))
        nh = max(1, int(self._pix.height() * z))
        cx = (w - nw) // 2 + self._off_x
        cy = (h - nh) // 2 + self._off_y
        p.setRenderHint(QPainter.SmoothPixmapTransform, True)
        p.drawPixmap(cx, cy, self._display_pix(nw, nh))
        p.end()

    # ---- 交互 ---- #
    def wheelEvent(self, ev):
        d = ev.angleDelta().y()
        if d:
            self.zoom_by(1.15 if d > 0 else 1 / 1.15)
        ev.accept()

    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._drag = (ev.position().x(), ev.position().y(),
                          self._off_x, self._off_y)
            self.setCursor(Qt.ClosedHandCursor)

    def mouseMoveEvent(self, ev):
        if self._drag is not None:
            x0, y0, ox, oy = self._drag
            self._off_x = ox + int(ev.position().x() - x0)
            self._off_y = oy + int(ev.position().y() - y0)
            self.update()

    def mouseReleaseEvent(self, _ev):
        self._drag = None
        self.unsetCursor()


# ====================================================================== #
# 工作线程（QThread + 信号槽；禁止在线程内触碰控件）
# ====================================================================== #
class _StackWorker(QThread):
    sig_log = Signal(str)
    sig_step = Signal(str, int, int, str)
    sig_done = Signal(object)
    sig_error = Signal(str, str)

    def __init__(self, files, params, seg_all, stop_fn, parent=None):
        super().__init__(parent)
        self._files = files
        self._params = params
        self._seg_all = seg_all
        self._stop_fn = stop_fn

    def run(self):
        try:
            if self._seg_all:
                results = ast.run_stack_all_segments(
                    self._files, self._params, on_step=self.sig_step.emit,
                    stop_flag=self._stop_fn, log=self.sig_log.emit)
            else:
                results = [ast.run_stack(
                    self._files, self._params, on_step=self.sig_step.emit,
                    stop_flag=self._stop_fn, log=self.sig_log.emit)]
        except Exception as exc:
            self.sig_error.emit("%s: %s" % (type(exc).__name__, exc),
                                traceback.format_exc())
            return
        self.sig_done.emit(results)


# ====================================================================== #
# ② 对齐堆栈页
# ====================================================================== #

# v3.0.5：输出区开关文案（精简到左栏放得下，完整说明在卡片下方 + 悬停提示）
OUT_SW_TEXT = "自定义输出目录"
FITS_SW_TEXT = "堆栈成品 FITS（32 + 16 位）"
PNG_SW_TEXT = "PNG 预览（界面内可看）"
REP_SW_TEXT = "对齐报告 CSV"
CLEAN_SW_TEXT = "运行结束后清理过程文件"

# ====================================================================== #
# v3.0.5：左栏（参数区）宽度策略
# ====================================================================== #
# 统一口径：一行 = [标签（左对齐固定宽）] + [控件（紧随其后）] + [行尾留白]。
# 控件宽度一律按「字体宽度 x 字符数」与「左栏当前可用宽度」推算，不硬编码像素：
# 下拉框 / 短输入框按内容所需定宽（不拉满整栏、不顶到最右），路径输入框在同行剩余
# 空间内自适应并封顶；左栏被拖窄时同步收缩，放不下的文字靠悬停提示看全。
LEFT_CONTENT_PAD = 56      # 左栏可用内容宽度的固定损耗（滚动条 + 承载件 + 卡片边距 + 余量）
VIEW_CONTENT_PAD = 40      # 滚动视口内可用内容宽度的固定损耗（承载件 + 卡片边距 + 余量）
LABEL_W_MIN = 68           # 标签列宽下限
LABEL_W_CAP = 132          # 标签列宽上限（超出部分靠悬停提示看全）
CTRL_GAP = 8               # 标签与控件、行内控件之间的水平间距
ROW_GAP = 8                # 同行其它控件的占位间距（与布局 spacing 一致）
TEXT_PAD = 44              # 下拉 / 输入框内容两侧留白（下拉箭头 + 内边距）
CTRL_W_MIN = 64            # 控件宽度下限
FLEX_W_MIN = 24            # 伸缩控件（路径输入框）可收缩到的下限


def _left_min_panel_width(fm):
    """左栏最小宽度：按字体推算（分栏手柄拖到最窄也放得下「标签 + 控件」）。"""
    return int(LEFT_CONTENT_PAD + LABEL_W_CAP + CTRL_GAP +
               fm.horizontalAdvance("0") * 16)


class _LeftWidthPolicy:
    """左栏参数区宽度策略（v3.0.5）：按字体与左栏可用宽度推算控件宽度上限。

    label() 登记标签，统一为「左对齐固定宽」，使各行标签对齐；
    fit()   登记定宽控件（下拉框 / 短输入框），按内容定宽并随左栏收缩；
    flex()  登记伸缩控件（路径输入框），在同行剩余空间内自适应并封顶；
    apply(avail) 在左栏可用内容宽度变化时（首建 / 分栏拖动 / 窗口缩放）重新推算。
    """

    def __init__(self):
        self._labels = []
        self._items = []
        self.label_w = LABEL_W_MIN

    # ---- 登记 ---- #
    def label(self, lb):
        self._labels.append(lb)
        return lb

    def fit(self, widget, texts=None, chars=None, ratio=0.9, label=None, reserve=()):
        self._items.append({"w": widget, "texts": texts, "chars": chars,
                            "ratio": float(ratio), "label": label,
                            "reserve": list(reserve), "flex": False})
        return widget

    def flex(self, widget, chars=16, ratio=0.8, label=None, reserve=()):
        self._items.append({"w": widget, "texts": None, "chars": chars,
                            "ratio": float(ratio), "label": label,
                            "reserve": list(reserve), "flex": True})
        widget.setSizePolicy(QSizePolicy.Expanding, widget.sizePolicy().verticalPolicy())
        widget.setMinimumWidth(FLEX_W_MIN)
        return widget

    # ---- 应用 ---- #
    def apply(self, avail):
        """按左栏可用内容宽度重算标签列宽与各控件宽度上限。"""
        avail = max(180, int(avail))
        # 1) 标签列：取最长标签所需宽度并封顶，全页统一宽度（左对齐、各行标签对齐）
        need = LABEL_W_MIN
        for lb in self._labels:
            try:
                need = max(need, int(lb.sizeHint().width()))
            except Exception:
                continue
        self.label_w = int(min(LABEL_W_CAP, max(LABEL_W_MIN, need)))
        for lb in self._labels:
            lb.setFixedWidth(self.label_w)
            try:
                text_w = lb.fontMetrics().horizontalAdvance(lb.text())
            except Exception:
                text_w = 0
            # 标签被限宽后可能显示不全：悬停给出完整文字
            lb.setToolTip(lb.text() if text_w > self.label_w - 4 else "")
        # 2) 各控件：先扣掉标签列与同行其它控件，再按内容所需与宽度比例封顶
        for it in self._items:
            w = it["w"]
            try:
                fm = w.fontMetrics()
                cw = max(1, fm.horizontalAdvance("0"))
                base = avail - (self.label_w + CTRL_GAP if it["label"] is not None else 0)
                for other in it["reserve"]:
                    base -= other.sizeHint().width() + ROW_GAP
                base = max(0, int(base))
                if it["texts"]:
                    need_w = max(fm.horizontalAdvance(str(t)) for t in it["texts"]) + TEXT_PAD
                elif it["chars"]:
                    need_w = cw * int(it["chars"]) + TEXT_PAD
                else:
                    need_w = cw * 16 + TEXT_PAD
                cap = max(CTRL_W_MIN, min(int(need_w), int(avail * it["ratio"])))
                if it["flex"]:
                    # 伸缩控件：只设上限（宽度由布局在剩余空间内分配），窄栏时允许收缩
                    limit = min(cap, base) if base >= CTRL_W_MIN else cap
                    w.setMaximumWidth(int(max(CTRL_W_MIN, limit)))
                else:
                    # 定宽控件：宽度 = 内容所需与可用宽度较小值，紧随标签之后
                    w.setFixedWidth(int(max(CTRL_W_MIN, min(cap, base))))
            except Exception:
                continue


class StackPageQt(QWidget):
    """② 对齐堆栈页（Qt / Fluent 版，v3.0.0）。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self._running = False
        self._stop = False
        self._results = []
        self._worker = None
        self._runlog = None        # v3.0.70：本次堆栈的运行流水（见 applog）
        self._cover_hook = None    # v3.0.79：主窗口注入；成功后按输出目录刷新项目封面
        self._list_files = []
        self._pv_job = None
        self._stack_pil = None
        self._stack_src = None
        self._stack_src_note = ""
        self._preview_mode = "stack"
        self._pv_sliders = {}
        self._pv_val_lb = {}
        self._pv_jobs = {}
        self._test_frame_limit = 0     # 自检用：>0 时只取前 N 帧（正常使用恒为 0）
        # v3.0.7：上一次由①页自动同步进来的目录（用于判断能否覆盖「指定目录」）
        self._auto_src_dir = ""
        # v3.0.5：左栏宽度策略（登记标签与控件，按字体 + 左栏可用宽度推算宽度上限）
        self._width = _LeftWidthPolicy()
        self._build()

    # ------------------------------------------------------------------ #
    # 界面骨架
    # ------------------------------------------------------------------ #
    def _build(self):
        root = QVBoxLayout(self)
        # v3.0.29 8pt 栅格：PAD_PAGE(16,8,16,8) + FRAME_GAP(8)
        root.setContentsMargins(*M.PAD_PAGE)
        root.setSpacing(M.FRAME_GAP)

        head = QHBoxLayout()
        head.addWidget(Lbl(StrongBodyLabel, "② 对齐堆栈（成品直接落在源帧文件夹，不新建子目录）"))
        head.addStretch(1)
        root.addLayout(head)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)
        self._splitter = split

        # ---- 左栏：参数区（可滚动）+ 运行区（钉底） ---- #
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(M.SECTION_GAP)

        # v3.0.5：左栏最小宽度按字体推算——分栏手柄拖到最窄也放得下「标签 + 控件」，
        # 保证任何控件都不会越出左栏；宽于此值时控件随左栏自适应收缩。
        left.setMinimumWidth(self._left_min_width())

        self.scroll = make_scroll_area()          # v3.0.67：统一滚动框入口
        self.scroll.setWidgetResizable(True)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        # 右留 16：给 Fluent 滚动条留位
        hv.setContentsMargins(M.GAP_XS, M.GAP_XS, M.GAP_LG, M.GAP_XS)
        hv.setSpacing(M.CARD_GAP)   # 16：参数卡之间 = 卡片间距
        self.scroll.setWidget(holder)
        make_scroll_theme_aware(self.scroll)   # v3.0.1：参数区底色随主题
        lv.addWidget(self.scroll, 1)

        self._build_group1(hv)
        self._build_group2(hv)
        self._build_group3(hv)
        self._build_group4(hv)
        hv.addStretch(1)

        runbar = CardWidget()
        rv = QVBoxLayout(runbar)
        rv.setContentsMargins(*M.PAD_CARD)
        rv.setSpacing(M.GAP_SM)
        self.btn_run = PBtn("开始对齐堆栈", FluentIcon.PLAY, primary=True)
        self.btn_run.clicked.connect(self.start)
        self.btn_stop = PBtn("中止", FluentIcon.CANCEL)
        self.btn_stop.clicked.connect(self.stop)
        self.btn_stop.setEnabled(False)
        rv.addWidget(self.btn_run)
        rv.addWidget(self.btn_stop)
        self.prog = ProgressBar()
        self.prog.setRange(0, 1)
        self.prog.setValue(0)
        rv.addWidget(self.prog)
        self.ptext = Lbl(CaptionLabel, "就绪")
        self.ptext.setWordWrap(True)
        rv.addWidget(self.ptext)
        lv.addWidget(runbar, 0)

        split.addWidget(left)

        # ---- 右栏（v3.0.2）：上下分栏 -> 右上再左右分栏 -> 右下日志 ---- #
        right = QWidget()
        rvv = QVBoxLayout(right)
        rvv.setContentsMargins(0, 0, 0, 0)
        rvv.setSpacing(M.SECTION_GAP)

        self._right_split = QSplitter(Qt.Vertical)   # 上（预览/帧列表） | 下（日志）
        rvv.addWidget(self._right_split, 1)

        top = QWidget()
        tv = QHBoxLayout(top)
        tv.setContentsMargins(0, 0, 0, 0)
        tv.setSpacing(M.CARD_GAP)
        self._top_split = QSplitter(Qt.Horizontal)   # 左（成品预览，占比大） | 右（帧列表）
        tv.addWidget(self._top_split, 1)
        self._build_preview(self._top_split)
        self._build_frame_list(self._top_split)
        self._top_split.setSizes([900, 380])
        apply_splitter_style(self._top_split)

        logcard = CardWidget()
        lc = QVBoxLayout(logcard)
        lc.setContentsMargins(12, 8, 12, 8)
        lc.setSpacing(4)
        lc.addWidget(Lbl(StrongBodyLabel, "运行日志"))
        self.log_txt = PlainTextEdit()
        self.log_txt.setReadOnly(True)
        self.log_txt.setMaximumBlockCount(3000)
        self.log_txt.setMinimumHeight(96)
        # v3.0.2：日志改为右栏下分区后，取消原来的 150px 高度上限，
        # 否则拖动上下分栏时日志框无法长高；高度由分栏与最小高度共同约束。
        lc.addWidget(self.log_txt)

        self._right_split.addWidget(top)
        self._right_split.addWidget(logcard)
        self._right_split.setSizes([560, 160])
        self._right_split.setStretchFactor(0, 1)
        self._right_split.setStretchFactor(1, 0)
        apply_splitter_style(self._right_split)

        split.addWidget(right)
        # v3.0.4：整体收窄左栏——初始比例由 [430, 860] 调整为 [360, 930]，并补设
        # 拉伸因子（左 0 / 右 1），窗口变大时新增宽度全部给右栏；比例驱动、不硬编码
        # 像素卡死，分栏手柄照旧可拖动。
        split.setSizes([360, 930])
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        apply_splitter_style(split)   # v3.0.1：分栏手柄配色随主题

        self._relay = install_wheel_relay(self.scroll)

        # v3.0.5：宽度策略先按当前左栏宽度应用一次；分栏拖动（splitterMoved）与窗口
        # 缩放（resizeEvent / showEvent）时重新推算，控件宽度始终不超出左栏可用宽度。
        self._apply_width_policy()
        st = getattr(split, "splitterMoved", None)
        if st is not None:
            st.connect(lambda *_: self._apply_width_policy())

        # 状态联动初值
        self._sync_src_state()
        self._sync_seg_state()
        self._sync_ref_state()
        self._sync_canvas_state()
        self._sync_out_state()
        self._sync_proc_state()
        self._sync_pv_state()

    # ---- 通用小构件 ---- #
    @staticmethod
    def _card(title):
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)   # 4：参数行节距 28+4 = 32 = 8×4
        v.addWidget(Lbl(StrongBodyLabel, title))
        return card, v

    # ---- v3.0.5：左栏宽度策略 ---- #
    def _width_avail(self):
        """左栏参数区当前可用内容宽度（扣掉滚动条 / 承载件 / 卡片边距等固定损耗）。

        v3.0.5：口径取「左栏自身宽度」与「滚动视口宽度」两者的最小值——
        首帧 / 分栏结算过程中承载件几何可能滞后于左栏，只看视口会把控件算宽、
        导致内容被左栏裁掉；只看左栏又可能忽略已经出现的纵向滚动条。
        取最小值可保证任何瞬时状态下控件都不会超出左栏可见宽度。
        """
        cands = []
        split = getattr(self, "_splitter", None)
        if split is not None and split.count() > 0:
            left = split.widget(0)
            if left is not None and left.width() > 0:
                cands.append(int(left.width()) - LEFT_CONTENT_PAD)
        scroll = getattr(self, "scroll", None)
        if scroll is not None:
            vw = int(scroll.viewport().width())
            if vw > 0:
                cands.append(vw - VIEW_CONTENT_PAD)
        if not cands:
            cands.append(int(self.width()) - LEFT_CONTENT_PAD)
        return max(0, int(min(cands)))

    def _left_min_width(self):
        """左栏最小宽度：按字体推算（分栏拖到最窄也放得下「标签 + 控件」）。"""
        return _left_min_panel_width(self.fontMetrics())

    def _apply_width_policy(self):
        """按左栏当前可用宽度重算标签列与各控件宽度上限。"""
        self._width.apply(self._width_avail())

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self._apply_width_policy()

    def showEvent(self, e):
        super().showEvent(e)
        self._apply_width_policy()
        # v3.0.5：首次显示时左栏 / 分栏几何可能还没结算完，事件循环下一拍按真实
        # 宽度再复算一次（单次延时，不会递归触发）。
        QTimer.singleShot(0, self._apply_width_policy)

    def _fit(self, widget, texts=None, chars=None, ratio=0.9, label=None, reserve=()):
        """登记定宽控件（下拉框 / 短输入框）：按内容定宽，不拉满整栏、不顶到最右。"""
        return self._width.fit(widget, texts=texts, chars=chars, ratio=ratio,
                               label=label, reserve=reserve)

    def _flex(self, widget, chars=16, ratio=0.8, label=None, reserve=()):
        """登记伸缩控件（路径输入框）：同行剩余空间内自适应并封顶。"""
        return self._width.flex(widget, chars=chars, ratio=ratio,
                                label=label, reserve=reserve)

    def _bind_tip(self, widget, texts=None):
        """v3.0.5：文字放不下时悬停看全——下拉按当前项刷新，输入框跟随文本。"""
        if texts:
            widget.setToolTip(str(texts[0]))
            widget.currentTextChanged.connect(lambda t: widget.setToolTip(str(t)))
        else:
            widget.setToolTip(widget.text() or "")
            widget.textChanged.connect(lambda *_: widget.setToolTip(widget.text() or ""))
        return widget

    def _lbl(self, text):
        """参数行标签：统一「左对齐固定宽」（宽度由宽度策略按字体推算）。"""
        lb = Lbl(BodyLabel, text)
        self._width.label(lb)
        return lb

    def _note(self, text):
        lb = Lbl(CaptionLabel, text)
        lb.setWordWrap(True)
        lb.setMinimumWidth(0)   # v3.0.5：长文案折行收缩，不撑宽左栏
        return lb

    def _sw_fit(self, sw):
        """v3.0.5：开关（含指示器）宽度不超过左栏可用宽度，长文案悬停看全。"""
        self._width.flex(sw, chars=26, ratio=1.0)
        return sw

    def _hint(self, text):
        """行内补充说明：宽度不足时折行，绝不越界。"""
        lb = Lbl(CaptionLabel, text)
        lb.setWordWrap(True)
        lb.setMinimumWidth(0)
        return lb

    # ------------------------------------------------------------------ #
    # ① 帧来源
    # ------------------------------------------------------------------ #
    def _build_group1(self, parent):
        card, v = self._card("① 帧来源")

        # v3.0.5：下拉框不再用 setMinimumWidth(240) 撑宽（原会超出左栏可用宽度、
        # 选中文字被截断）——改按最长选项文字定宽、行尾留白；左栏变窄时随栏收缩，
        # 完整文字悬停可见。
        row0 = QHBoxLayout()
        row0.setContentsMargins(0, 0, 0, 0)
        row0.setSpacing(CTRL_GAP)
        self.src_box = ComboBox()
        self.src_box.addItems(SRC_VALUES)
        self.src_box.setCurrentText(SRC_OK)
        self.src_box.currentTextChanged.connect(lambda _t: self._sync_src_state())
        self._bind_tip(self.src_box, SRC_VALUES)
        row0.addWidget(self._fit(self.src_box, texts=SRC_VALUES, ratio=0.8), 0)
        row0.addStretch(1)
        v.addLayout(row0)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        self.src_dir_edit = Edit()
        self.src_dir_edit.setPlaceholderText("指定帧目录路径")
        self.src_dir_edit.textChanged.connect(lambda _t: self._sync_src_state())
        self._bind_tip(self.src_dir_edit)
        self.btn_src_dir = PBtn("浏览")
        self.btn_src_dir.clicked.connect(self._pick_src_dir)
        # v3.0.4：输入框不拉满整个左栏、「浏览」紧贴其后、行尾留白；
        # v3.0.5：上限改由宽度策略按字体 + 左栏可用宽度推算，左栏变窄时同步收缩。
        row.addWidget(self._flex(self.src_dir_edit, chars=26, ratio=0.8,
                                 reserve=[self.btn_src_dir]), 1)
        row.addWidget(self.btn_src_dir, 0)
        # v3.0.5：行尾显式留白——输入框到上限后的剩余空间不会被均摊到行首。
        row.addStretch(1)
        v.addLayout(row)

        self.src_info = Lbl(CaptionLabel, "可用帧：0")
        v.addWidget(self.src_info)
        btn_refresh = PBtn("刷新帧统计")
        btn_refresh.clicked.connect(self._refresh_src_info)
        v.addWidget(btn_refresh, 0, Qt.AlignLeft)
        parent.addWidget(card)

    # ------------------------------------------------------------------ #
    # ② 对齐与堆栈
    # ------------------------------------------------------------------ #
    def _build_group2(self, parent):
        card, v = self._card("② 对齐与堆栈")

        # v3.0.5：参数行统一为「标签左对齐固定宽 + 控件紧随其后 + 行尾留白」，
        # 不再用 QGridLayout 的拉伸列把控件顶到整行最右；控件按内容定宽、随左栏收缩。
        def _row(label_text, widget, **kw):
            r = QHBoxLayout()
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(CTRL_GAP)
            lb = self._lbl(label_text)
            r.addWidget(lb, 0)
            r.addWidget(self._fit(widget, label=lb, **kw), 0)
            r.addStretch(1)          # 行尾留白：控件不再被顶到最右
            v.addLayout(r)
            return r

        self.align_box = ComboBox()
        self.align_box.addItems(list(ALIGN_ITEM.keys()))
        self.align_box.setCurrentText(ALIGN_ITEM_R["similarity"])
        self._bind_tip(self.align_box, list(ALIGN_ITEM.keys()))
        _row("对齐模式", self.align_box, texts=list(ALIGN_ITEM.keys()), ratio=0.85)

        self.stack_box = ComboBox()
        self.stack_box.addItems(list(STACK_ITEM.keys()))
        self.stack_box.setCurrentText(STACK_ITEM_R["kappa"])
        self._bind_tip(self.stack_box, list(STACK_ITEM.keys()))
        _row("堆栈模式", self.stack_box, texts=list(STACK_ITEM.keys()), ratio=0.85)

        self.kappa_edit = Edit("3")
        _row("Kappa 倍数", self.kappa_edit, chars=8, ratio=0.5)

        self.kiter_edit = Edit("2")
        _row("迭代轮数", self.kiter_edit, chars=8, ratio=0.5)

        # v1.21：非对称剔除阈值（留空＝与 Kappa 对称，即旧行为）
        self.klo_edit = Edit("")
        self.klo_edit.setPlaceholderText("留空＝同 Kappa")
        _row("Kappa 低侧", self.klo_edit, chars=8, ratio=0.5)

        self.khi_edit = Edit("")
        self.khi_edit.setPlaceholderText("留空＝同 Kappa")
        _row("Kappa 高侧", self.khi_edit, chars=8, ratio=0.5)

        # v1.21：稳健 σ（引擎 robust_sigma，默认关）——中位数起点 + 1.4826×MAD 估 σ，
        # 压制固定图案热像素；实测会把星翼当真离群裁掉、亮星测光暗约 3%，无热点时别开
        self.robust_sw = SwitchButton()
        self.robust_sw.setOnText("稳健 σ（清热像素）")
        self.robust_sw.setOffText("稳健 σ（清热像素）")
        self.robust_sw.setChecked(False)
        self.robust_sw.setToolTip(TIP_ROBUST_SIGMA)
        self.robust_tip = ToolTipFilter(self.robust_sw, 350, ToolTipPosition.TOP)
        self._sw_fit(self.robust_sw)
        v.addWidget(self.robust_sw)
        parent.addWidget(card)

    # ------------------------------------------------------------------ #
    # ③ 叠加策略（分段 / 画幅 / 对齐档位 / 性能）
    # ------------------------------------------------------------------ #
    def _build_group3(self, parent):
        card, v = self._card("③ 叠加策略（分段 / 画幅）")

        # v3.0.5：逐行排查越界——删除全部 setMinimumWidth(180~300) 硬下限（左栏被拖窄
        # 时它们会顶破左栏、遮挡内容）；控件宽度一律由宽度策略按字体与左栏可用宽度推算。
        def _row(label_text, widget, **kw):
            r = QHBoxLayout()
            r.setContentsMargins(0, 0, 0, 0)
            r.setSpacing(CTRL_GAP)
            lb = self._lbl(label_text)
            r.addWidget(lb, 0)
            r.addWidget(self._fit(widget, label=lb, **kw), 0)
            r.addStretch(1)          # 行尾留白：控件不再被顶到最右
            v.addLayout(r)
            return r

        self.seg_box = ComboBox()
        self.seg_box.addItems(SEG_VALUES)
        # v3.0.57：默认改为「不分段：全部帧一起叠加」（与项目详情页新建项目一致）
        self.seg_box.setCurrentText(SEG_OFF)
        self.seg_box.currentTextChanged.connect(lambda _t: self._sync_seg_state())
        self._bind_tip(self.seg_box, SEG_VALUES)
        _row("分段方式", self.seg_box, texts=SEG_VALUES, ratio=0.85)

        self.ref_box = ComboBox()
        self.ref_box.addItems(list(REF_ITEM.keys()))
        self.ref_box.setCurrentText(REF_ITEM_R["best"])
        self.ref_box.currentTextChanged.connect(lambda _t: self._sync_ref_state())
        self._bind_tip(self.ref_box, list(REF_ITEM.keys()))
        _row("参考帧", self.ref_box, texts=list(REF_ITEM.keys()), ratio=0.8)

        # v3.0.5：原「参考帧 + 指定参考帧输入框」同行总宽超出左栏，拆为两行
        self.ref_frame_edit = Edit()
        self.ref_frame_edit.setPlaceholderText("整批序号 / 文件名片段")
        self.ref_frame_edit.textChanged.connect(lambda _t: self._sync_ref_state())
        self._bind_tip(self.ref_frame_edit)
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        lb = self._lbl("指定参考帧")
        row.addWidget(lb, 0)
        row.addWidget(self._flex(self.ref_frame_edit, chars=14, ratio=0.8, label=lb), 1)
        # v3.0.5：输入框到上限后剩余空间不再被均摊到行首（否则标签被挤离左对齐线），
        # 行尾显式留白。
        row.addStretch(1)
        v.addLayout(row)

        # v3.0.51：左栏「段号」输入框随「指定段号」策略一并移除

        # v3.0.5：原「段号 + 段内交集门限 + ×原图」一行控件总宽超出左栏，拆为两行
        self.segminf_box = EditableComboBox()
        # v3.0.98：默认值 0.5 -> 0.80，与项目默认 / 引擎 DEFAULTS / CLI 统一；
        # 预设里补进 0.8（原先没有，用户改过再切回来对不上默认值）
        self.segminf_box.addItems(["0", "0.35", "0.5", "0.7", "0.8", "0.9"])
        self.segminf_box.setCurrentText("0.8")
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        lb = self._lbl("段内交集门限")
        hint = self._hint("×原图")
        row.addWidget(lb, 0)
        row.addWidget(self._fit(self.segminf_box, chars=6, ratio=0.6, label=lb,
                                reserve=[hint]), 0)
        row.addWidget(hint, 0)
        row.addStretch(1)
        v.addLayout(row)

        self.canvas_box = ComboBox()
        self.canvas_box.addItems([CANVAS_ITEM_R["min"], CANVAS_ITEM_R["cog"],
                                  CANVAS_ITEM_R["max"]])
        self.canvas_box.setCurrentText(CANVAS_ITEM_R["min"])
        self.canvas_box.currentTextChanged.connect(lambda _t: self._sync_canvas_state())
        self._bind_tip(self.canvas_box, [CANVAS_ITEM_R["min"], CANVAS_ITEM_R["cog"],
                                         CANVAS_ITEM_R["max"]])
        _row("画幅", self.canvas_box,
             texts=[CANVAS_ITEM_R["min"], CANVAS_ITEM_R["cog"],
                    CANVAS_ITEM_R["max"]], ratio=0.85)

        self.mincover_edit = Edit("1")
        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        lb = self._lbl("最低覆盖帧数")
        hint = self._hint("（仅最大化时用）")
        row.addWidget(lb, 0)
        row.addWidget(self._fit(self.mincover_edit, chars=6, ratio=0.5, label=lb,
                                reserve=[hint]), 0)
        row.addWidget(hint, 0)
        row.addStretch(1)
        v.addLayout(row)

        # 对齐档位（v2.12.0）：链式（默认）/ 并行；悬停弹出风险提示
        self.astrgy_box = ComboBox()
        self.astrgy_box.addItems([ALIGN_STRGY_ITEM_R["chain"],
                                  ALIGN_STRGY_ITEM_R["parallel"]])
        self.astrgy_box.setCurrentText(ALIGN_STRGY_ITEM_R["chain"])
        self.astrgy_box.currentTextChanged.connect(lambda _t: self._on_astrgy_changed())
        self.astrgy_box.setToolTip(TIP_ALIGN_STRGY)
        self.astrgy_tip = ToolTipFilter(self.astrgy_box, 350, ToolTipPosition.TOP)
        _row("对齐模式", self.astrgy_box,
             texts=[ALIGN_STRGY_ITEM_R["chain"], ALIGN_STRGY_ITEM_R["parallel"]],
             ratio=0.85)

        # 性能自适应（v2.11.0）：并行档位 + GPU 旁路
        self.par_box = ComboBox()
        self.par_box.addItems([PAR_ITEM_R["eco"], PAR_ITEM_R["balanced"],
                               PAR_ITEM_R["aggressive"]])
        self.par_box.setCurrentText(PAR_ITEM_R["balanced"])
        self.par_box.setToolTip(TIP_PARALLEL)
        self.par_tip = ToolTipFilter(self.par_box, 350, ToolTipPosition.TOP)
        _row("并行档位", self.par_box, chars=14, ratio=0.85)

        # v3.0.5：原「并行档位 + GPU + 下拉」同行总宽超出左栏，拆为两行
        self.gpu_box = ComboBox()
        self.gpu_box.addItems([GPU_ITEM_R["auto"], GPU_ITEM_R["force"], GPU_ITEM_R["off"]])
        self.gpu_box.setCurrentText(GPU_ITEM_R["auto"])
        self._bind_tip(self.gpu_box, [GPU_ITEM_R["auto"], GPU_ITEM_R["force"],
                                      GPU_ITEM_R["off"]])
        _row("GPU 旁路", self.gpu_box,
             texts=[GPU_ITEM_R["auto"], GPU_ITEM_R["force"], GPU_ITEM_R["off"]],
             ratio=0.85)

        # v3.0.6：天光背景归一化（引擎 v1.19.0，默认关闭）——消除大位移 / 多夜次 /
        # 混滤镜堆栈时「不同区域实际参与合成的帧子集不同」造成的亮度台阶
        self.sky_norm_sw = SwitchButton()
        self.sky_norm_sw.setOnText("天光背景归一化")
        self.sky_norm_sw.setOffText("天光背景归一化")
        self.sky_norm_sw.setChecked(False)
        self.sky_norm_sw.setToolTip(TIP_SKY_NORM)
        self.sky_norm_tip = ToolTipFilter(self.sky_norm_sw, 350, ToolTipPosition.TOP)
        self._sw_fit(self.sky_norm_sw)
        v.addWidget(self.sky_norm_sw)

        # v1.21：归一化方式（引擎 sky_norm_mode）；归一化关掉时置灰不可改
        self.sky_mode_box = ComboBox()
        self.sky_mode_box.addItems(list(SKY_MODE_ITEM.keys()))
        self.sky_mode_box.setCurrentText(SKY_MODE_ITEM_R["add"])
        self.sky_norm_sw.checkedChanged.connect(
            lambda on: self.sky_mode_box.setEnabled(bool(on)))
        self.sky_mode_box.setEnabled(bool(self.sky_norm_sw.isChecked()))
        _row("天光方式", self.sky_mode_box, texts=list(SKY_MODE_ITEM.keys()), ratio=0.85)

        self.perf_lb = self._note("")
        v.addWidget(self.perf_lb)
        self.perf_lb.setText(self._perf_hint() or
                             "本机性能探测不可用，将按档位默认值执行（均衡=物理核-1）")
        v.addWidget(self._note(
            "门限 0＝关闭该约束；不分段＝全部帧一起叠加\n"
            "参考帧「覆盖优先」按帧数最多的段挑；「手动指定」填整批序号或文件名"))
        parent.addWidget(card)

    # ------------------------------------------------------------------ #
    # ④ 输出
    # ------------------------------------------------------------------ #
    def _build_group4(self, parent):
        card, v = self._card("④ 输出")
        # v3.0.5：开关文案精简到左栏放得下（细节仍由卡片下方说明文字承载），
        # 开关宽度一律不超过左栏可用宽度。
        self.out_custom_sw = SwitchButton()
        self.out_custom_sw.setOnText(OUT_SW_TEXT)
        self.out_custom_sw.setOffText(OUT_SW_TEXT)
        self.out_custom_sw.setToolTip("自定义输出目录（默认：源帧所在文件夹）")
        self.out_custom_sw.checkedChanged.connect(lambda _b: self._sync_out_state())
        self._sw_fit(self.out_custom_sw)
        v.addWidget(self.out_custom_sw)

        row = QHBoxLayout()
        row.setContentsMargins(0, 0, 0, 0)
        row.setSpacing(CTRL_GAP)
        self.out_dir_edit = Edit()
        self.out_dir_edit.setPlaceholderText("成品输出目录")
        self._bind_tip(self.out_dir_edit)
        self.btn_out_dir = PBtn("浏览")
        self.btn_out_dir.clicked.connect(self._pick_out_dir)
        row.addWidget(self._flex(self.out_dir_edit, chars=26, ratio=0.8,
                                 reserve=[self.btn_out_dir]), 1)
        row.addWidget(self.btn_out_dir, 0)
        # v3.0.5：行尾显式留白——输入框到上限后的剩余空间不会被均摊到行首。
        row.addStretch(1)
        v.addLayout(row)

        self.save_fits_sw = SwitchButton()
        self.save_fits_sw.setOnText(FITS_SW_TEXT)
        self.save_fits_sw.setOffText(FITS_SW_TEXT)
        self.save_fits_sw.setToolTip("堆栈成品 FITS（32 位，另附 16 位整数版）")
        self.save_fits_sw.setChecked(True)
        self._sw_fit(self.save_fits_sw)
        v.addWidget(self.save_fits_sw)

        self.save_png_sw = SwitchButton()
        self.save_png_sw.setOnText(PNG_SW_TEXT)
        self.save_png_sw.setOffText(PNG_SW_TEXT)
        self.save_png_sw.setToolTip("PNG 预览（默认不写盘，界面内可直接看）")
        self._sw_fit(self.save_png_sw)
        v.addWidget(self.save_png_sw)

        self.save_rep_sw = SwitchButton()
        self.save_rep_sw.setOnText(REP_SW_TEXT)
        self.save_rep_sw.setOffText(REP_SW_TEXT)
        self.save_rep_sw.setToolTip("对齐报告 CSV（默认不写盘，落在过程文件目录）")
        self._sw_fit(self.save_rep_sw)
        v.addWidget(self.save_rep_sw)

        row2 = QHBoxLayout()
        row2.setContentsMargins(0, 0, 0, 0)
        row2.setSpacing(CTRL_GAP)
        lb = self._lbl("过程文件目录")
        self.proc_dir_edit = Edit()
        self.proc_dir_edit.setPlaceholderText("留空＝源帧文件夹\\process_files")
        self._bind_tip(self.proc_dir_edit)
        self.btn_proc_dir = PBtn("浏览")
        self.btn_proc_dir.clicked.connect(self._pick_proc_dir)
        self.btn_proc_reset = PBtn("默认")
        self.btn_proc_reset.clicked.connect(self._reset_proc_dir)
        row2.addWidget(lb, 0)
        row2.addWidget(self._flex(self.proc_dir_edit, chars=18, ratio=0.7, label=lb,
                                  reserve=[self.btn_proc_dir,
                                           self.btn_proc_reset]), 1)
        row2.addWidget(self.btn_proc_dir, 0)
        row2.addWidget(self.btn_proc_reset, 0)
        # v3.0.5：行尾显式留白——输入框到上限后的剩余空间不会被均摊到行首，
        # 保证「过程文件目录」标签与其它行左对齐线一致。
        row2.addStretch(1)
        v.addLayout(row2)

        self.clean_proc_sw = SwitchButton()
        self.clean_proc_sw.setOnText(CLEAN_SW_TEXT)
        self.clean_proc_sw.setOffText(CLEAN_SW_TEXT)
        self.clean_proc_sw.setToolTip("运行结束后清理过程文件（星点缓存 / 对齐数据 / 对齐报告）")
        self.clean_proc_sw.checkedChanged.connect(lambda _b: self._sync_proc_state())
        self._sw_fit(self.clean_proc_sw)
        v.addWidget(self.clean_proc_sw)

        v.addWidget(self._note(
            "留空＝源帧文件夹\\process_files；清理只删本次生成的过程文件，"
            "成品 FITS / PNG 不受影响"))
        parent.addWidget(card)

    # ------------------------------------------------------------------ #
    # 右栏：成品预览
    # ------------------------------------------------------------------ #
    def _build_preview(self, parent):
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.GAP_SM)

        head = QHBoxLayout()
        head.addWidget(Lbl(StrongBodyLabel, "成品预览"))
        self.prev_hint = Lbl(CaptionLabel, "堆栈完成后在此预览（滚轮缩放 / 拖拽平移）")
        self.prev_hint.setWordWrap(True)
        head.addWidget(self.prev_hint, 1)
        self.btn_back_stack = PBtn("回成品")
        self.btn_back_stack.clicked.connect(self._show_stack_preview)
        self.btn_back_stack.setEnabled(False)
        head.addWidget(self.btn_back_stack, 0)
        v.addLayout(head)

        self.view = PvView()
        self.view.setMinimumHeight(240)
        v.addWidget(self.view, 1)

        specs = (("ev", "亮度", -30, 40, lambda v: "%+.1f EV" % (v / 10.0)),
                 ("hi", "白点", 9500, 9999, lambda v: "%.2f%%" % (v / 100.0)),
                 ("asinh", "asinh", 0, 300, lambda v: "%.1f" % (v / 10.0)))
        self._pv_specs = specs
        g = QGridLayout()
        g.setHorizontalSpacing(8)
        g.setVerticalSpacing(4)
        g.setColumnStretch(1, 1)
        for r, (key, text, lo, hi, fmt) in enumerate(specs):
            lb = Lbl(BodyLabel, text)
            lb.setMinimumWidth(52)
            g.addWidget(lb, r, 0)
            s = Slider()
            s.setOrientation(Qt.Horizontal)
            s.setRange(lo, hi)
            s.valueChanged.connect(lambda _v, k=key: self._on_pv_slider(k))
            g.addWidget(s, r, 1)
            vlb = Lbl(CaptionLabel, fmt(lo))
            vlb.setMinimumWidth(70)
            vlb.setAlignment(Qt.AlignRight | Qt.AlignVCenter)
            g.addWidget(vlb, r, 2)
            self._pv_sliders[key] = s
            self._pv_val_lb[key] = (vlb, fmt)
        v.addLayout(g)

        bar = QHBoxLayout()
        self.btn_pv_auto = PBtn("自动")
        self.btn_pv_auto.clicked.connect(self._auto_pv_sliders)
        self.btn_pv_open = PBtn("打开 FITS")
        self.btn_pv_open.clicked.connect(self._open_fits_preview)
        bar.addWidget(self.btn_pv_auto, 0)
        bar.addWidget(self.btn_pv_open, 0)
        bar.addStretch(1)
        v.addLayout(bar)
        v.addWidget(self._note(
            "滑块只改屏幕预览（对成品 FITS 现场重拉伸），不写 PNG、不改成品；"
            "黑点自动＝各通道中位-2.8σ（含边缘暗区）"))

        # 默认滑块值 = 方案 D 口径
        self._set_pv_defaults()
        _add_to_splitter(parent, card, 3)   # v3.0.2：预览侧占比更大

    # ------------------------------------------------------------------ #
    # 右栏：帧列表
    # ------------------------------------------------------------------ #
    def _build_frame_list(self, parent):
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.GAP_SM)
        v.addWidget(Lbl(StrongBodyLabel, "帧列表（单击预览 / 双击设参考帧）"))

        self.frame_list = TableWidget()
        self.frame_list.setColumnCount(5)
        self.frame_list.setHorizontalHeaderLabels(["#", "文件名", "星点数", "FWHM", "判定"])
        self.frame_list.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.frame_list.setSelectionMode(QAbstractItemView.SingleSelection)
        self.frame_list.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.frame_list.verticalHeader().setVisible(False)
        hh = self.frame_list.horizontalHeader()
        # v3.0.4：文件名列维持 Stretch 自适应（窄了由 Qt 省略号兜底、悬停可见全名），
        # 初始宽度略收一点，把空间让给「星点数 / FWHM / 判定」等窄列，避免相邻列被挤。
        for i, (wdt, mode) in enumerate([(44, QHeaderView.Fixed),
                                         (200, QHeaderView.Stretch),
                                         (74, QHeaderView.Fixed),
                                         (74, QHeaderView.Fixed),
                                         (58, QHeaderView.Fixed)]):
            hh.setSectionResizeMode(i, mode)
            self.frame_list.setColumnWidth(i, wdt)
        self.frame_list.itemSelectionChanged.connect(self._on_list_select)
        self.frame_list.cellDoubleClicked.connect(lambda _r, _c: self._on_list_double())
        self.frame_list.setContextMenuPolicy(Qt.CustomContextMenu)
        v.addWidget(self.frame_list, 1)

        self.list_info = Lbl(CaptionLabel, "")
        self.list_info.setWordWrap(True)
        v.addWidget(self.list_info)
        _add_to_splitter(parent, card, 1)   # v3.0.2：帧列表侧占比较小

    # ------------------------------------------------------------------ #
    # 联动状态
    # ------------------------------------------------------------------ #
    def _sync_src_state(self):
        need = self.src_box.currentText() == SRC_DIR
        self.src_dir_edit.setEnabled(need)
        self.btn_src_dir.setEnabled(need)

    def _sync_seg_state(self):
        # v3.0.51：段号输入框已移除，只剩「交集门限」的启用联动
        val = self.seg_box.currentText()
        self.segminf_box.setEnabled(val != SEG_OFF)

    def _sync_ref_state(self):
        manual = REF_ITEM.get(self.ref_box.currentText(), "best") == "manual"
        self.ref_frame_edit.setEnabled(manual)
        self._mark_ref_row()

    def _sync_canvas_state(self):
        is_max = CANVAS_ITEM.get(self.canvas_box.currentText(), "min") == "max"
        self.mincover_edit.setEnabled(is_max)

    def _sync_out_state(self):
        on = self.out_custom_sw.isChecked()
        self.out_dir_edit.setEnabled(on)
        self.btn_out_dir.setEnabled(on)

    def _sync_proc_state(self):
        clean = self.clean_proc_sw.isChecked()
        self.save_rep_sw.setEnabled(not clean)
        if clean:
            self.save_rep_sw.setChecked(False)

    def _on_astrgy_changed(self):
        self.perf_lb.setText(self._perf_hint() or
                             "本机性能探测不可用，将按档位默认值执行（均衡=物理核-1）")

    # ------------------------------------------------------------------ #
    # 目录选择
    # ------------------------------------------------------------------ #
    def _pick_dir(self, title, edit):
        d = QFileDialog.getExistingDirectory(self, title, edit.text().strip() or "")
        if d:
            edit.setText(d)

    def _pick_src_dir(self):
        self._pick_dir("选择指定帧目录", self.src_dir_edit)

    def _pick_out_dir(self):
        self._pick_dir("选择成品输出目录", self.out_dir_edit)

    def _pick_proc_dir(self):
        self._pick_dir("选择过程文件目录", self.proc_dir_edit)

    def _reset_proc_dir(self):
        self.proc_dir_edit.setText("")

    # ------------------------------------------------------------------ #
    # 帧收集
    # ------------------------------------------------------------------ #
    def _filter_page(self):
        """返回「① 筛选识别页」实例（v3.0.7）。

        self.app 在正常运行中是主窗口 MainWindow，而识别结果 rows 与输入目录
        input_path() 挂在筛选页 FilterPageQt 上；此前直接读 self.app.rows /
        self.app.input_path() 恒为空（MainWindow 两者都没有），导致本页收不到
        OK 帧与输入目录。这里统一解析：优先取主窗口的 filter_page，取不到再退回
        self.app（自检可能直接把筛选页当 app 传入）。
        """
        for cand in (getattr(self.app, "filter_page", None), self.app):
            if cand is not None and hasattr(cand, "rows"):
                return cand
        return self.app

    def _ok_frames(self):
        out = []
        for r in (getattr(self._filter_page(), "rows", None) or []):
            if not isinstance(r, dict):
                continue
            if str(r.get("verdict")) != "OK":
                continue
            p = r.get("path")
            if p and os.path.exists(p) and p.lower().endswith(EXTS):
                out.append(p)
        return sorted(out)

    def _all_frames(self):
        d = ""
        try:
            # v3.0.7：输入目录在筛选页上，不再问主窗口要
            d = self._filter_page().input_path()
        except Exception:
            d = ""
        if not d or not os.path.exists(d):
            return []
        if os.path.isfile(d):
            return [d]
        files = af.collect_files(d, EXTS) if af is not None else []
        return [f for f in files
                if not os.path.basename(f).upper().startswith("STACK_")]

    def _dir_frames(self):
        d = self.src_dir_edit.text().strip()
        if not d or not os.path.isdir(d):
            return []
        out = []
        for root, _dirs, names in os.walk(d):
            for nm in sorted(names):
                if nm.lower().endswith(EXTS):
                    out.append(os.path.join(root, nm))
        return sorted(out)

    def _gather_files(self, quiet=False):
        mode = self.src_box.currentText()
        if mode == SRC_OK:
            files = self._ok_frames()
            if not files and not quiet:
                self._warn("暂无 OK 帧",
                           "① 页还没有识别结果。请先到「筛选识别」页跑一次识别，\n"
                           "或把帧来源改成「输入目录全部帧」。")
            return files
        if mode == SRC_ALL:
            files = self._all_frames()
            if not files and not quiet:
                self._warn("无可用帧", "输入目录里没找到支持的图像文件。")
            return files
        files = self._dir_frames()
        if not files and not quiet:
            self._warn("无可用帧", "指定目录不存在或没有支持的图像文件。")
        if self._test_frame_limit > 0:      # 自检用（正常使用恒为 0）
            files = files[:self._test_frame_limit]
        return files

    def _refresh_src_info(self):
        mode = self.src_box.currentText()
        try:
            files = list(self._gather_files(quiet=True))
        except Exception:
            files = []
        if mode == SRC_OK:
            txt = "可用帧：%d（① 页识别 OK 帧）" % len(files)
        elif mode == SRC_ALL:
            txt = "可用帧：%d（输入目录全部帧）" % len(files)
        else:
            txt = "可用帧：%d（指定目录全部帧）" % len(files)
        self.src_info.setText(txt)
        self._fill_frame_list(files)

    def refresh_source_info(self):
        self._refresh_src_info()

    def sync_from_filter(self, path):
        """把①页的输入目录同步到本页「指定目录」输入框（v3.0.7）。

        覆盖条件刻意收紧：只有该输入框为空、或当前内容正是上一次自动同步进去的值
        时才写入。用户手工挑过目录（内容既非空也不等于上次自动值）就一律不动，
        避免①页换目录时把用户的选择顶掉。

        返回是否真的改动了输入框，供调用方决定要不要顺带刷新帧统计。
        """
        path = (path or "").strip()
        if not path or not os.path.isdir(path):
            return False
        cur = self.src_dir_edit.text().strip()
        if cur and cur != self._auto_src_dir:
            return False        # 用户手工指定过，不覆盖
        if cur == path:
            return False        # 已经是这个目录，无需重复写（免得触发多余刷新）
        self.src_dir_edit.setText(path)
        self._auto_src_dir = path
        return True

    # ------------------------------------------------------------------ #
    # 帧列表
    # ------------------------------------------------------------------ #
    @staticmethod
    def _norm_path(path):
        try:
            return os.path.normcase(os.path.abspath(path))
        except Exception:
            return str(path)

    def _row_map(self):
        out = {}
        # v3.0.7：星点数据来自筛选页 rows，走 _filter_page() 解析
        for r in (getattr(self._filter_page(), "rows", None) or []):
            if not isinstance(r, dict):
                continue
            p = r.get("path")
            if p:
                out[self._norm_path(p)] = r
        return out

    @staticmethod
    def _fmt_num(v, nd):
        if v is None or v == "":
            return "-"
        try:
            f = float(v)
        except (TypeError, ValueError):
            return str(v)
        if nd <= 0:
            return str(int(round(f)))
        return ("%%.%df" % nd) % f

    @staticmethod
    def _verdict_color(verdict):
        dark = isDarkTheme()
        if verdict == "OK":
            return QColor("#5fe39a" if dark else "#0f7b3f")
        if verdict == "ERROR":
            return QColor("#9aa7b8" if dark else "#5a6472")
        return QColor("#ff8f9d" if dark else "#b3161f")

    def _fill_frame_list(self, files):
        self._list_files = list(files or [])
        rows = self._row_map()
        tbl = self.frame_list
        tbl.setRowCount(0)
        tbl.setRowCount(len(self._list_files))
        n_known = 0
        for i, path in enumerate(self._list_files, 1):
            r = rows.get(self._norm_path(path)) or {}
            if r:
                n_known += 1
            verdict = str(r.get("verdict") or "-")
            # v3.0.4：文件名过长折叠成「前段*后段」显示（保留扩展名段），
            # 该列悬停提示始终给出完整文件名，避免折叠后认不出是哪个文件。
            fname = os.path.basename(path)
            shown, _folded = fold_filename(fname)
            vals = [str(i), shown,
                    self._fmt_num(r.get("n_stars"), 0),
                    self._fmt_num(r.get("mean_fwhm"), 2), verdict]
            for c, txt in enumerate(vals):
                it = QTableWidgetItem(txt)
                if c in (0, 2, 3, 4):
                    it.setTextAlignment(Qt.AlignCenter)
                if c == 1:
                    it.setToolTip(fname)          # 悬停显示完整文件名
                if c == 4:
                    it.setForeground(self._verdict_color(verdict))
                tbl.setItem(i - 1, c, it)
        self._mark_ref_row()
        self.list_info.setText(
            "共 %d 帧（%d 帧带①页星点数据）；FWHM 越小星点越锐，序号＝引擎整批 1-based 序号"
            % (len(self._list_files), n_known))

    def _reload_frame_list(self, files=None):
        if files is None:
            try:
                files = self._gather_files(quiet=True)
            except Exception:
                files = []
        self._fill_frame_list(files)

    def _ref_target_row(self):
        spec = self.ref_frame_edit.text().strip()
        mode = REF_ITEM.get(self.ref_box.currentText(), "best")
        files = self._list_files
        if mode != "manual" or not spec:
            return None
        if spec.lstrip("#").isdigit():
            idx = int(spec.lstrip("#"))
            return (idx - 1) if 1 <= idx <= len(files) else None
        low = spec.lower()
        for i, f in enumerate(files):
            if low in os.path.basename(f).lower():
                return i
        return None

    def _mark_ref_row(self):
        tbl = self.frame_list
        target = self._ref_target_row()
        try:
            tbl.clearSelection()
        except Exception:
            pass
        if target is None or target >= tbl.rowCount():
            return
        try:
            tbl.selectRow(target)
            tbl.scrollToItem(tbl.item(target, 0))
        except Exception:
            pass

    def _on_list_select(self):
        rows = self.frame_list.selectionModel().selectedRows()
        if not rows:
            return
        self._preview_frame(rows[0].row() + 1)

    def _on_list_double(self):
        rows = self.frame_list.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row() + 1
        files = self._list_files
        if not (1 <= idx <= len(files)):
            return
        self.ref_box.setCurrentText(REF_ITEM_R["manual"])
        self.ref_frame_edit.setText(str(idx))
        self._sync_ref_state()
        self._append_log("参考帧 → 第 %d 帧：%s（已切到「手动指定」）"
                         % (idx, os.path.basename(files[idx - 1])))

    def _preview_frame(self, idx):
        """读单帧并拉伸成 8bit 显示在预览区（只读，不写盘）。"""
        files = self._list_files
        if ast is None or not (1 <= idx <= len(files)):
            return
        path = files[idx - 1]
        try:
            p = ast.default_params()
            res = ast.read_frame_hwc(path, p)
            hwc = res[0] if isinstance(res, tuple) else res
            img8 = ast.stretch_to_8bit(hwc, p["png_lo_pct"], p["png_hi_pct"],
                                       p["png_asinh"], lo_mode=p["png_lo_mode"],
                                       lo_sigma=p["png_lo_sigma"])
            arr = img8
            pil = Image.fromarray(arr if getattr(arr, "ndim", 2) == 2
                                  else arr[:, :, :3])
        except Exception as exc:
            self._append_log("预览第 %d 帧失败：%s: %s"
                             % (idx, type(exc).__name__, exc))
            if not self.view.has_image():
                self.view.clear("第 %d 帧读取失败：%s（详见下方日志）"
                                % (idx, os.path.basename(path)))
                self.prev_hint.setText("第 %d 帧读取失败：%s"
                                       % (idx, os.path.basename(path)))
            return
        self._preview_mode = "frame"
        self._stack_pil = self._stack_pil      # 保留成品图（回成品按钮用）
        self.view.set_pil(pil, reset_view=True)
        self.prev_hint.setText("单帧预览 #%d ｜ %s（双击该行可设为参考帧）"
                               % (idx, os.path.basename(path)))
        self.btn_back_stack.setEnabled(self._stack_pil is not None)

    def _show_stack_preview(self):
        if self._stack_pil is None:
            return
        self._preview_mode = "stack"
        self.view.set_pil(self._stack_pil, reset_view=False)
        self.prev_hint.setText("成品预览（滚轮缩放 / 拖拽平移）")
        self.btn_back_stack.setEnabled(False)

    # ------------------------------------------------------------------ #
    # 参数与性能提示
    # ------------------------------------------------------------------ #
    def _perf_hint(self):
        """本机性能自动推荐值（v2.11.0 口径）：只读探测，失败返回空串。"""
        if ast is None:
            return ""
        try:
            cores = int(ast.physical_core_count())
            lg = int(ast.logical_core_count())
            mem = ast.available_memory_mb()
            budget = int(ast.auto_mem_budget_mb())
        except Exception:
            return ""
        mem_txt = ("%.1f GB" % (mem / 1024.0)) if mem else "未知"
        txt = ("自动推荐：均衡 %d 进程 ｜ 激进 %d 进程 ｜ 内存预算自动 ≈ %d MB（本机物理核 "
               "%d / 逻辑核 %d，当前可用内存 %s）"
               % (max(1, cores - 1), max(1, lg - 1), budget, cores, lg, mem_txt))
        if self._astrgy_value() == "parallel":
            txt += "　｜　对齐模式＝并行（对齐阶段可 %d 进程）" % max(1, cores - 1)
        else:
            txt += ("　｜　对齐模式＝链式（对齐阶段串行，并行档位只作用于星点检测与"
                    "分带叠加）")
        return txt

    def _astrgy_value(self):
        return ALIGN_STRGY_ITEM.get(self.astrgy_box.currentText(), "chain")

    def _build_params(self):
        if ast is None:
            self._warn("引擎缺失", "未找到 astro_stack.py，无法执行对齐堆栈。")
            return None
        p = ast.default_params()
        p["align_mode"] = ALIGN_ITEM.get(self.align_box.currentText(), "similarity")
        p["align_strategy"] = self._astrgy_value()
        p["stack_mode"] = STACK_ITEM.get(self.stack_box.currentText(), "kappa")
        try:
            p["kappa"] = float(self.kappa_edit.text())
            p["kappa_iters"] = int(float(self.kiter_edit.text()))
        except ValueError:
            self._warn("参数错误", "Kappa 倍数 / 迭代轮数必须是数字。")
            return None
        # v1.21：非对称剔除阈值（留空＝None＝与 Kappa 对称）与天光归一化方式
        for _k, _e in (("kappa_low", self.klo_edit), ("kappa_high", self.khi_edit)):
            _t = _e.text().strip()
            if _t:
                try:
                    p[_k] = float(_t)
                except ValueError:
                    self._warn("参数错误", "Kappa 低侧 / 高侧必须是数字，或留空（留空＝与 Kappa 对称）。")
                    return None
            else:
                p[_k] = None
        p["robust_sigma"] = bool(self.robust_sw.isChecked())   # v1.21：稳健 σ（默认关）
        p["sky_norm_mode"] = SKY_MODE_ITEM.get(self.sky_mode_box.currentText(), "add")

        p["ref_mode"] = REF_ITEM.get(self.ref_box.currentText(), "best")
        p["ref_frame"] = self.ref_frame_edit.text().strip()
        if p["ref_mode"] == "manual" and not p["ref_frame"]:
            self._warn("参数错误", "参考帧选了「手动指定」，请填整批序号（如 37）或文件名片段。")
            return None

        seg = self.seg_box.currentText()
        if seg == SEG_OFF:
            p["segment_mode"] = "off"
            p["seg_index"] = 0
        else:
            # v3.0.51：只剩「只堆最大段 / 逐段全部输出」，段号一律由引擎自行决定
            p["seg_index"] = 0
            p["segment_mode"] = "largest"

        p["canvas_mode"] = CANVAS_ITEM.get(self.canvas_box.currentText(), "min")
        try:
            p["min_cover"] = max(1, int(float(self.mincover_edit.text())))
        except ValueError:
            self.mincover_edit.setText("1")
            p["min_cover"] = 1
        if seg == SEG_OFF:
            p["seg_min_frac"] = 0.0
        else:
            try:
                frac = float(self.segminf_box.currentText())
                if not (0.0 <= frac <= 0.95):
                    raise ValueError
                p["seg_min_frac"] = frac
            except ValueError:
                self._warn("参数错误", "段内交集门限需填 0~0.95 之间的数字（0 = 关闭该约束）。")
                return None

        if self.out_custom_sw.isChecked():
            d = self.out_dir_edit.text().strip()
            if not d:
                self._warn("输出目录为空", "勾了自定义输出目录但没填路径。")
                return None
            p["out_dir"] = d
        else:
            p["out_dir"] = ""

        p["save_fits"] = bool(self.save_fits_sw.isChecked())
        p["save_png"] = bool(self.save_png_sw.isChecked())
        p["save_report"] = bool(self.save_rep_sw.isChecked())
        p["parallel_level"] = PAR_ITEM.get(self.par_box.currentText(), "balanced")
        p["parallel_workers"] = 0
        p["gpu_accel"] = GPU_ITEM.get(self.gpu_box.currentText(), "auto")
        p["sky_norm"] = bool(self.sky_norm_sw.isChecked())   # v3.0.6：天光背景归一化
        p["mem_budget_mb"] = 0
        p["process_dir"] = self.proc_dir_edit.text().strip()
        p["clean_process"] = bool(self.clean_proc_sw.isChecked())
        if p["clean_process"]:
            p["save_report"] = False
        if not p["save_fits"] and not p["save_png"] and not p["save_report"]:
            if not self._ask("不写任何文件",
                             "三个输出都未勾选，堆栈结果将只显示在界面里、不落盘。\n是否继续？"):
                return None
        p.update(getattr(self, "_extra_params", None) or {})   # 自检用：追加/覆盖引擎参数
        return p

    # ------------------------------------------------------------------ #
    # 运行
    # ------------------------------------------------------------------ #
    def _fire_cover_hook(self):
        """v3.0.79：堆栈成功出片后，把成品所在目录交给主窗口（刷新项目封面）。

        与 `_fire_pipeline` 同一惯例：本页不知道主窗口存在，没注入 hook 就静默跳过。
        目录取自**引擎结果里的真实输出路径**——比读界面上的输入框准：用户可能留空，
        那时引擎会把成品写回源帧文件夹。
        """
        hook = getattr(self, "_cover_hook", None)
        if not callable(hook):
            return
        out_dir = ""
        for r in (self._results or []):
            if not isinstance(r, dict) or not r.get("ok"):
                continue
            p = (r.get("out_png") or r.get("out_fits")
                 or r.get("out_fits16") or "")
            if p:
                out_dir = os.path.dirname(str(p))
                break
        if not out_dir:
            return
        try:
            hook(out_dir)
        except Exception:
            traceback.print_exc()

    def _fire_pipeline(self, key, state):
        """v3.0.22：向主窗口上报执行事件（hook 由 MainWindow 注入）。

        与 astro_filter_gui_qt.FilterPageQt._worker_done_hook 同一惯例：
        getattr 判断、异常吞掉，主窗口缺席时静默跳过。

        v3.0.78：主窗口**不再注入** hook —— 手动执行不进「自动处理」浮层卡片
        （用户反馈手动消息混进去、把项目信息顶掉）。本方法自然空转，保留是为了
        以后若要接回一个真正的页面级上报口时不用再改调用点。
        """
        hook = getattr(self, "_pipeline_hook", None)
        if callable(hook):
            try:
                hook(key, state)
            except Exception:
                pass

    def start(self):
        if self._running:
            return
        if ast is None:
            self._warn("引擎缺失", "未找到 astro_stack.py，无法执行对齐堆栈。")
            return
        files = self._gather_files()
        if not files:
            return
        p = self._build_params()
        if p is None:
            return

        self._running = True
        self._stop = False
        self._results = []
        self._stack_pil = None
        self._preview_mode = "stack"
        self.btn_back_stack.setEnabled(False)
        self.view.clear("堆栈进行中…完成后在此预览")
        self.prev_hint.setText("堆栈进行中…完成后在此预览")
        self._clear_log()
        # v3.0.70：开一份「运行流水」——出问题时把这份文件拿出来即可定位。
        # 落点＝本次输出目录（没设输出目录时退到过程目录 / 首帧所在文件夹）；
        # 格式、保留份数、超限处理一律在 applog 里，本页只给「放哪、算哪一类」。
        # v3.0.81：落点改「过程文件目录」（与其它过程文件同处）——栈页不认识项目，
        # 就用引擎配置里已注入的 process_dir；没有则按首个源帧文件夹的
        # process_files 兜底，再退到输出目录。
        _proc = str(p.get("process_dir") or "").strip()
        if not _proc and files:
            _proc = os.path.join(os.path.dirname(os.path.abspath(files[0])),
                                 "process_files")
        self._runlog = applog.open_run(
            _proc or applog.run_dir_of(p.get("out_dir"),
                                       files[0] if files else ""),
            "堆栈",
            head=["帧数：%d" % len(files),
                  "输出目录：%s" % (p.get("out_dir") or "（源帧所在文件夹）")])
        if self._runlog:
            try:
                self._runlog.write("[堆栈参数] %s" % json.dumps(
                    p, ensure_ascii=False, sort_keys=True, default=str))
            except Exception:
                pass
        self.prog.setRange(0, max(1, len(files)))
        self.prog.setValue(0)
        self.ptext.setText("准备中…")
        self._append_log("共 %d 帧，开始对齐堆栈（大画幅会按内存预算自动分带，带数与帧数无关）"
                         % len(files))
        self._append_log("输出位置：%s" % (p["out_dir"] or "源帧所在文件夹（不新建子目录）"))
        self._append_log("过程文件位置：%s" % (
            p["process_dir"] or "源帧所在文件夹\\process_files（默认）"))
        if p.get("clean_process"):
            self._append_log("过程文件：运行结束后自动清理（成品 FITS / PNG 保留）")
        self.btn_run.setEnabled(False)
        self.btn_stop.setEnabled(True)
        self._status("堆栈中…")
        self._save_config()

        seg_all = (self.seg_box.currentText() == SEG_ALL)
        self._worker = _StackWorker(files, p, seg_all, lambda: self._stop, self)
        self._worker.sig_log.connect(self._append_log)
        if self._runlog:           # 引擎的逐行日志同时进流水文件
            self._worker.sig_log.connect(self._runlog.write)
        self._worker.sig_step.connect(self._on_step_ui)
        self._worker.sig_error.connect(self._on_error)
        self._worker.sig_done.connect(self._on_done)
        self._fire_pipeline("align", "running")   # v3.0.22：状态条点亮对齐段
        self._worker.start()

    def stop(self):
        if self._running:
            self._stop = True
            self.ptext.setText("正在中止…（等当前帧处理完）")

    def _on_step_ui(self, kind, i, total, text):
        names = {"load": "加载", "align": "对齐", "stack": "堆栈", "out": "输出"}
        nm = names.get(kind, str(kind))
        # v3.0.22：引擎阶段 → 状态条。加载/对齐属「对齐」段，堆栈/输出属「叠加」段
        if kind in ("load", "align"):
            self._fire_pipeline("align", "running")
        elif kind in ("stack", "out"):
            self._fire_pipeline("stack", "running")
        if total:
            self.prog.setRange(0, max(1, int(total)))
            self.prog.setValue(int(i))
        if kind == "stack" and text:
            self.ptext.setText(text)
        else:
            self.ptext.setText("%s %d/%d %s" % (nm, i, total, text or ""))

    def _on_error(self, msg, tb):
        # v3.0.70：崩溃也要给流水一个结论（此前只有界面弹窗与内存日志）
        applog.finish(self._runlog, ok=False, msg=msg)
        self._runlog = None
        self._running = False
        self._append_log("堆栈失败：%s" % msg)
        self._append_log(tb)
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        self._status("堆栈失败")
        self.ptext.setText("失败：%s" % msg)
        self._fire_pipeline("align", "error")   # v3.0.22：worker 级崩溃（sig_done 不再发）
        self._fire_pipeline("stack", "error")
        self._err("堆栈失败", msg)

    def _on_done(self, results):
        self._running = False
        self._results = results or []
        # v3.0.70：收尾运行流水（引擎失败是「返回带 error 的 dict」，不是抛异常，
        # 所以这里按 ok / stopped 自己判，别指望异常信号）
        _okn = sum(1 for r in self._results if r and r.get("ok"))
        _stopd = any(r and r.get("stopped") for r in self._results)
        applog.finish(self._runlog, ok=bool(_okn) and not _stopd,
                      msg="成功 %d / 共 %d 段%s"
                          % (_okn, len(self._results),
                             "（用户中止）" if _stopd else ""))
        self._runlog = None
        self.btn_run.setEnabled(True)
        self.btn_stop.setEnabled(False)
        # v3.0.22：状态条收尾——用户主动中止则回到待命，正常结束两段打勾
        if any(r and r.get("stopped") for r in self._results):
            self._fire_pipeline("align", "idle")
            self._fire_pipeline("stack", "idle")
        else:
            self._fire_pipeline("align", "done")
            self._fire_pipeline("stack", "done")
            # v3.0.79：成功出片后才通知主窗口刷新项目封面（中止 / 失败都不动）
            self._fire_cover_hook()

        ok = [r for r in self._results if r and r.get("ok")]
        stopped = any(r and r.get("stopped") for r in self._results)
        for r in self._results:
            if not r:
                continue
            if r.get("ok"):
                n_seg_r = int(r.get("n_seg", 1) or 1)
                seg_prefix = ("第 %d/%d 段 ｜ " % (r.get("seg_no", 1), n_seg_r)
                              if n_seg_r > 1 else "")
                self._append_log("✔ %s%s"
                                 % (seg_prefix,
                                    os.path.basename(r.get("out_fits") or r.get("out_png")
                                                     or r.get("out_reg") or "?")))
                shape = tuple(r.get("shape") or (0, 0))
                try:
                    _w, _h = int(shape[1]), int(shape[0])
                except Exception:
                    _w = _h = 0
                _n_used = int(r.get("used", 0) or 0)
                _n_drop = int(r.get("n_dropped", 0) or 0)
                _n_drop_a = int(r.get("n_drop_align", 0) or 0)
                _n_drop_r = int(r.get("n_drop_read", 0) or 0)
                _n_kept = int(r.get("n_drop_kept", 0) or 0)
                _n_bands = int(r.get("bands", 0) or 0)
                _n_lf = int(r.get("n_load_fail", 0) or 0)
                self._append_log("  参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 分带 %s ｜ 画幅 %d×%d"
                                 % (_n_used, _n_drop,
                                    ("%d" % _n_bands) if _n_bands else "-", _w, _h))
                if _n_drop:
                    self._append_log("  剔除原因：对齐失败 %d 帧 ｜ 读取失败 %d 帧"
                                     % (_n_drop_a, _n_drop_r))
                elif _n_kept:
                    self._append_log("  对齐失败 %d 帧已按原位参与堆栈（未剔除）" % _n_kept)
                if _n_lf > _n_drop_r:
                    self._append_log("  另有 %d 帧读取失败但不属本段（未参与本次叠加）"
                                     % (_n_lf - _n_drop_r))
                if r.get("out_fits"):
                    self._append_log("  成品：%s" % r["out_fits"])
                n_lf = len(r.get("load_fail") or [])
                _as = str(r.get("align_strategy") or "chain")
                _aw = int(r.get("align_workers", 1) or 1)
                self._append_log("  对齐档位：%s"
                                 % (("并行（%d 进程）" % _aw) if _as == "parallel"
                                    else "链式（串行）"))
                rmode = r.get("ref_mode") or ""
                rmode_txt = REF_ITEM_R.get(rmode, rmode)
                self._append_log("  参考帧 %s%s ｜ 耗时 %.1fs%s"
                                 % (r.get("ref", "?"),
                                    ("（%s）" % rmode_txt) if rmode_txt else "",
                                    r.get("elapsed", 0.0),
                                    " ｜ 读取失败 %d 帧（全批）" % n_lf if n_lf else ""))
            else:
                self._append_log("✘ 未出图：%s" % (r.get("error") or "未知原因"))

        if not ok:
            self.ptext.setText("未生成堆栈成品")
            self._status("堆栈未完成")
            return

        if stopped:
            self._append_log("已中止：已完成 %d 段" % len(ok))

        first = ok[0]
        self._stack_src = first.get("preview_src")
        self._stack_src_note = ""
        if self._stack_src is not None:
            sc = int(first.get("preview_src_scale") or 1)
            self._stack_src_note = "%s%s" % (
                os.path.basename(first.get("out_fits") or "成品"),
                "（1/%d 降采样）" % sc if sc > 1 else "")
        self._preview_mode = "stack"
        self._sync_pv_state()
        if self._stack_src is not None:
            self._pv_refresh_now()
        img8 = first.get("preview8")
        if img8 is not None and self._stack_src is None:
            try:
                arr = img8
                if getattr(arr, "ndim", 2) == 2:
                    self._stack_pil = Image.fromarray(arr)
                else:
                    self._stack_pil = Image.fromarray(arr[:, :, :3])
                self.view.set_pil(self._stack_pil, reset_view=True)
                self.prev_hint.setText(
                    "成品预览 ｜ %s" % os.path.basename(first.get("out_fits") or "内存预览（未落盘）"))
                self.btn_back_stack.setEnabled(False)
            except Exception:
                traceback.print_exc()

        _tot_used = sum(int(r.get("used", 0) or 0) for r in ok)
        _tot_drop = sum(int(r.get("n_dropped", 0) or 0) for r in ok)
        self.ptext.setText("完成：%d 段成品 ｜ 参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 总耗时 %.1fs"
                           % (len(ok), _tot_used, _tot_drop,
                              sum(r.get("elapsed", 0.0) for r in ok)))
        self._status("堆栈完成 %d 段" % len(ok))

    # ------------------------------------------------------------------ #
    # 成品预览滑块（v2.9.5 / v2.10.0 口径）
    # ------------------------------------------------------------------ #
    def _set_pv_defaults(self):
        d = ast.DEFAULTS if ast is not None else {}
        try:
            hi = float(d.get("png_hi_pct", 99.0))
        except Exception:
            hi = 99.0
        try:
            k = float(d.get("png_asinh", 10.0))
        except Exception:
            k = 10.0
        self._pv_sliders["ev"].setValue(0)
        self._pv_sliders["hi"].setValue(int(round(hi * 100)))
        self._pv_sliders["asinh"].setValue(int(round(k * 10)))
        for key in ("ev", "hi", "asinh"):
            self._sync_pv_label(key)

    def _pv_raw(self, key):
        return {"ev": self._pv_sliders["ev"].value() / 10.0,
                "hi": self._pv_sliders["hi"].value() / 100.0,
                "asinh": self._pv_sliders["asinh"].value() / 10.0}[key]

    def _sync_pv_label(self, key):
        lb, fmt = self._pv_val_lb[key]
        lb.setText(fmt(self._pv_sliders[key].value()))

    def _pv_values(self):
        """当前滑块值 → (gain, 白点%, asinh, EV, 黑点口径, σ 倍数)。"""
        ev = round(self._pv_raw("ev") / 0.1) * 0.1
        hi = round(self._pv_raw("hi") / 0.05) * 0.05
        k = round(self._pv_raw("asinh") / 0.5) * 0.5
        d = ast.DEFAULTS if ast is not None else {}
        lo_mode = str(d.get("png_lo_mode", "auto_sigma"))
        try:
            lo_sigma = float(d.get("png_lo_sigma", 2.8))
        except Exception:
            lo_sigma = 2.8
        return 2.0 ** ev, hi, k, ev, lo_mode, lo_sigma

    def _sync_pv_state(self):
        on = self._stack_src is not None
        for w in self._pv_sliders.values():
            w.setEnabled(on)
        self.btn_pv_auto.setEnabled(on)
        self.btn_pv_open.setEnabled(ast is not None)

    def _on_pv_slider(self, key):
        self._sync_pv_label(key)
        self._pv_schedule()

    def _pv_schedule(self):
        """拖动节流：60ms 内的连续回调只保留最后一次（拖动不打满 CPU）。"""
        if self._stack_src is None or ast is None:
            return
        job = self._pv_jobs.get("pv")
        if job is not None:
            try:
                job.stop()
            except Exception:
                pass
        t = QTimer(self)
        t.setSingleShot(True)
        t.timeout.connect(self._pv_refresh_now)
        self._pv_jobs["pv"] = t
        t.start(60)

    def _pv_refresh_now(self):
        job = self._pv_jobs.pop("pv", None)
        if job is not None:
            try:
                job.stop()
            except Exception:
                pass
        src = self._stack_src
        if src is None or ast is None:
            return
        gain, hi, k, ev, lo_mode, lo_sigma = self._pv_values()
        try:
            img8 = ast.stretch_to_8bit(src, 0.25, hi, k, neutralize=True, gain=gain,
                                       lo_mode=lo_mode, lo_sigma=lo_sigma)
            arr = img8
            pil = Image.fromarray(arr if getattr(arr, "ndim", 2) == 2
                                  else arr[:, :, :3])
        except Exception as exc:
            self._append_log("成品预览重拉伸失败：%s: %s" % (type(exc).__name__, exc))
            self._stack_src = None
            self._sync_pv_state()
            return
        self._stack_pil = pil
        if self._preview_mode == "stack":
            self.view.set_pil(pil, reset_view=False)
        self.prev_hint.setText(
            "成品预览 ｜ %s ｜ 白点 %.2f%% ｜ 黑点 自动(中位-%.1fσ) ｜ 亮度 %+.1fEV ｜ asinh %.1f"
            % (self._stack_src_note or "成品数据", hi, lo_sigma, ev, k))
        if self._preview_mode == "stack":
            self.btn_back_stack.setEnabled(False)

    def _auto_pv_sliders(self):
        """「自动」：一键回到方案 D 默认口径（黑点自动 / 白点 99.0% / asinh 10 / 0EV）。"""
        self._set_pv_defaults()
        self._pv_schedule()

    def _open_fits_preview(self):
        """「打开 FITS」：选磁盘上任意成品 FITS，只读载入预览区现场拉伸显示。"""
        if ast is None:
            self._warn("打开 FITS", "astro_stack 引擎不可用，无法预览。")
            return
        init = (self.out_dir_edit.text().strip() or self.src_dir_edit.text().strip() or "")
        path, _f = QFileDialog.getOpenFileName(
            self, "打开成品 FITS 预览", init,
            "FITS 成品 (*.fits *.fit *.fts);;所有文件 (*.*)")
        if not path:
            return
        try:
            hwc = ast.read_stack_hwc(path)
            src = ast.downsample_hwc(hwc, 1800)
            sc = int(max(1, round(float(max(hwc.shape[0], hwc.shape[1])) /
                                  float(max(src.shape[0], src.shape[1])))))
        except Exception as exc:
            self._append_log("打开 FITS 失败：%s: %s" % (type(exc).__name__, exc))
            self._err("打开 FITS", "读取失败：%s: %s" % (type(exc).__name__, exc))
            return
        self._stack_src = src
        self._stack_src_note = "%s%s" % (os.path.basename(path),
                                        "（1/%d 降采样）" % sc if sc > 1 else "")
        self._preview_mode = "stack"
        self._sync_pv_state()
        self._pv_refresh_now()
        self._append_log("已载入成品预览：%s" % path)

    # ------------------------------------------------------------------ #
    # 日志 / 提示 / 状态
    # ------------------------------------------------------------------ #
    def _append_log(self, msg):
        try:
            self.log_txt.appendPlainText(str(msg))
        except Exception:
            pass

    def _clear_log(self):
        try:
            self.log_txt.clear()
        except Exception:
            pass

    def _status(self, text):
        try:
            self.app.set_status(text)
        except Exception:
            pass

    def _parent_window(self):
        try:
            return self.window()
        except Exception:
            return None

    # v3.0.66：弹窗实现已收进 qt_ui_kit，这里只做转发（取父窗口统一走 _parent_window）
    def _ask(self, title, text):
        return ask_box(title, text, self._parent_window())

    def _warn(self, title, text):
        warn_box(title, text, self._parent_window())

    def _err(self, title, text):
        err_box(title, text, self._parent_window())

    # ------------------------------------------------------------------ #
    # 主题刷新（v3.0.1：主窗口切换浅色/暗色后回调）
    # ------------------------------------------------------------------ #
    def refresh_theme_colors(self):
        """让参数区滚动容器与分栏手柄的配色跟上当前主题（修暗色白底残留）。"""
        try:
            make_scroll_theme_aware(getattr(self, "scroll", None))
        except Exception:
            pass
        apply_splitter_style(getattr(self, "_splitter", None))
        apply_splitter_style(getattr(self, "_right_split", None))   # v3.0.2：右栏上下分栏
        apply_splitter_style(getattr(self, "_top_split", None))     # v3.0.2：右栏右上左右分栏
        try:
            self.view.update()
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # 配置读写（键名与 Tk 版 v2.12.0 逐项一致）
    # ------------------------------------------------------------------ #
    def collect_config(self):
        return {
            "src_mode": self.src_box.currentText(),
            "src_dir": self.src_dir_edit.text().strip(),
            "align": ALIGN_ITEM.get(self.align_box.currentText(), "similarity"),
            "align_strategy": self._astrgy_value(),
            "stack": STACK_ITEM.get(self.stack_box.currentText(), "kappa"),
            "ref": REF_ITEM.get(self.ref_box.currentText(), "best"),
            "ref_frame": self.ref_frame_edit.text().strip(),
            "kappa": self.kappa_edit.text().strip(),
            "kappa_iters": self.kiter_edit.text().strip(),
            "kappa_low": self.klo_edit.text().strip(),
            "kappa_high": self.khi_edit.text().strip(),
            "robust_sigma": bool(self.robust_sw.isChecked()),   # v1.21：只增键，旧配置兼容
            "seg": self.seg_box.currentText(),
            "seg_min_frac": self.segminf_box.currentText().strip(),
            "canvas": self.canvas_box.currentText(),
            "min_cover": self.mincover_edit.text().strip(),
            "parallel": self.par_box.currentText(),
            "gpu": self.gpu_box.currentText(),
            "sky_norm": bool(self.sky_norm_sw.isChecked()),   # v3.0.6：只增键，旧配置兼容
            "sky_norm_mode": SKY_MODE_ITEM.get(self.sky_mode_box.currentText(), "add"),
            "out_custom": bool(self.out_custom_sw.isChecked()),
            "out_dir": self.out_dir_edit.text().strip(),
            "save_fits": bool(self.save_fits_sw.isChecked()),
            "save_png": bool(self.save_png_sw.isChecked()),
            "save_report": bool(self.save_rep_sw.isChecked()),
            "process_dir": self.proc_dir_edit.text().strip(),
            "clean_process": bool(self.clean_proc_sw.isChecked()),
            "pv_ev": round(self._pv_raw("ev"), 2),
            "pv_hi": round(self._pv_raw("hi"), 3),
            "pv_asinh": round(self._pv_raw("asinh"), 2),
        }

    def _norm_kappa(self, v):
        """kappa 清洗统一委托 pm.norm_kappa（v3.0.23，数据层唯一定义）。"""
        return pm.norm_kappa(v)

    def apply_config(self, d):
        if not isinstance(d, dict):
            return
        try:
            v = d.get("src_mode")
            if v in SRC_VALUES:
                self.src_box.setCurrentText(v)
            v = d.get("src_dir")
            if isinstance(v, str):
                self.src_dir_edit.setText(v)
            v = d.get("align")
            if v in ALIGN_ITEM_R:
                self.align_box.setCurrentText(ALIGN_ITEM_R[v])
            v = d.get("align_strategy")
            if v in ALIGN_STRGY_ITEM_R:
                self.astrgy_box.setCurrentText(ALIGN_STRGY_ITEM_R[v])
                self._on_astrgy_changed()
            v = d.get("stack")
            if v in STACK_ITEM_R:
                self.stack_box.setCurrentText(STACK_ITEM_R[v])
            v = d.get("ref")
            if v in REF_ITEM_R:
                self.ref_box.setCurrentText(REF_ITEM_R[v])
            v = d.get("ref_frame")
            if isinstance(v, str):
                self.ref_frame_edit.setText(v)
            v = d.get("kappa")
            if isinstance(v, str) and v.strip():
                self.kappa_edit.setText(self._norm_kappa(v))
            v = d.get("kappa_iters")
            if isinstance(v, str) and v.strip():
                self.kiter_edit.setText(v)
            v = d.get("kappa_low")
            if isinstance(v, str):
                self.klo_edit.setText(v.strip())
            v = d.get("kappa_high")
            if isinstance(v, str):
                self.khi_edit.setText(v.strip())
            v = d.get("robust_sigma")               # v1.21：旧配置无此键 -> 保持默认关
            if isinstance(v, bool):
                self.robust_sw.setChecked(v)
            v = d.get("seg")
            if v in SEG_VALUES:
                self.seg_box.setCurrentText(v)
            v = d.get("seg_min_frac")
            if isinstance(v, str) and v.strip():
                try:
                    # v3.0.98：EditableComboBox 是**字符串精确匹配**，项目里存的 "0.80"
                    # 与预设项 "0.8" 对不上会静默回落到第 0 项（=0），用户看到的默认值
                    # 一直是错的。这里改成「先按数值规格化为 %g 再填」，兼容 0.8 / 0.80 /
                    # 0.800 等历史写法；规格化后仍不在预设里才追加进去（保留自定义值）。
                    fv = float(v)
                    if 0.0 <= fv <= 0.95:
                        s = "%g" % fv
                        if self.segminf_box.findText(s) < 0:
                            self.segminf_box.addItem(s)
                        self.segminf_box.setCurrentText(s)
                except ValueError:
                    pass
            v = d.get("canvas")
            if v in CANVAS_ITEM:
                self.canvas_box.setCurrentText(v)
            v = d.get("min_cover")
            if isinstance(v, str) and v.strip():
                try:
                    if int(float(v)) >= 1:
                        self.mincover_edit.setText(v.strip())
                except ValueError:
                    pass
            v = d.get("parallel")
            if v in PAR_ITEM_R:
                self.par_box.setCurrentText(PAR_ITEM_R[v])
            v = d.get("gpu")
            if v in GPU_ITEM_R:
                self.gpu_box.setCurrentText(GPU_ITEM_R[v])
            v = d.get("sky_norm")                     # v3.0.6：旧配置无此键 -> 保持默认关
            if isinstance(v, bool):
                self.sky_norm_sw.setChecked(v)
            v = d.get("sky_norm_mode")
            if v in SKY_MODE_ITEM_R:
                self.sky_mode_box.setCurrentText(SKY_MODE_ITEM_R[v])
            v = d.get("out_custom")
            if isinstance(v, bool):
                self.out_custom_sw.setChecked(v)
            v = d.get("out_dir")
            if isinstance(v, str):
                self.out_dir_edit.setText(v)
            for key, sw in (("save_fits", self.save_fits_sw),
                            ("save_png", self.save_png_sw),
                            ("save_report", self.save_rep_sw)):
                v = d.get(key)
                if isinstance(v, bool):
                    sw.setChecked(v)
            v = d.get("process_dir")
            if isinstance(v, str):
                self.proc_dir_edit.setText(v)
            v = d.get("clean_process")
            if isinstance(v, bool):
                self.clean_proc_sw.setChecked(v)
            # 成品预览滑块回填（越界值一律忽略）
            for key, skey, lo, hi in (("pv_ev", "ev", -3.0, 4.0),
                                      ("pv_hi", "hi", 95.0, 99.99),
                                      ("pv_asinh", "asinh", 0.0, 30.0)):
                v = d.get(key)
                if isinstance(v, (int, float)) and lo <= float(v) <= hi:
                    self._pv_sliders[skey].setValue(int(round(float(v) * 10)))
        except Exception:
            traceback.print_exc()
        self._sync_src_state()
        self._sync_seg_state()
        self._sync_ref_state()
        self._sync_canvas_state()
        self._sync_out_state()
        self._sync_proc_state()
        for key in ("ev", "hi", "asinh"):
            self._sync_pv_label(key)
        self._reload_frame_list()

    def _save_config(self):
        """把本页设置并回主界面的配置写盘（不覆盖其它节）。"""
        try:
            self.app.save_config_now()
        except Exception:
            traceback.print_exc()
