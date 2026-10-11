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

import os as _os
import sys as _sys

# 子模块要 import 项目根下的 astro_stack / applog / project_model / qt_ui_kit 等，
# 先把项目根塞进 sys.path（与原单文件被导入时的效果一致）。
_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT not in _sys.path:
    _sys.path.insert(0, _ROOT)

from .version import __version__                       # noqa: E402,F401
from . import (                                        # noqa: E402,F401
    _optional, build, cfg, const, layout, page, pvview, run, state, utils, worker,
)

# 全名再导出：拆分前 `stack_page_qt.<name>` 能取到的名字，包上必须一样能取到
# （含下划线开头的内部名，如 _StackWorker / _LeftWidthPolicy / _add_to_splitter）。
_SUBMODULES = (_optional, const, utils, pvview, worker, layout,
               build, state, run, cfg, page)
__all__ = []
for _m in _SUBMODULES:
    for _k, _v in vars(_m).items():
        if _k.startswith("__") and _k.endswith("__"):
            continue
        globals()[_k] = _v
        if _k not in __all__:
            __all__.append(_k)
for _m in _SUBMODULES:
    globals().setdefault(_m.__name__.rsplit(".", 1)[-1], _m)
del _m, _k, _v
