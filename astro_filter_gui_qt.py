#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AstroImageFilter GUI（Qt / WinUI-Fluent 版）—— 天文摄影照片识别工具
=====================================================================
基于 astro_image_filter 引擎的图形界面，按 WinUI(Fluent) 风格整体重置：

    ① 筛选识别页
       - 输入目录 / 单张图片（收在左侧列，不占顶部整行）
       - 按判据分组的识别参数（滑动开关可启停判据，关闭即折叠其参数且不参与判定）
       - 并行进程选择、跳过堆栈成品
       - 预设档位（全局三档）+ 本页微调；微调可「还原为本档」，默认不写回全局
       - ① 页运行区（开始 / 暂停 / 停止 + 进度条 + 状态）钉在左栏底部，不随参数滚动
       - 结果表格（全部指标 + 判定，斑马纹，点表头排序）
       - 单击行 → 右侧预览（灰度拉伸 + 星点标记：绿=正常、红=拉线）
       - 双击行 → 手动切换 OK/BAD；右键 / Delete → 删除选中图片（进回收站，可还原）
       - 导出结果为 CSV
    ② 对齐堆栈页
       - 见 stack_page_qt.py（参数 / 成品预览 / 双维度进度 / 完成摘要 / 对齐档位 / 输出）

界面修订记录
------------
v3.0.99 2026-10-08  自动处理「完成提示」改为逐条弹出（用户反馈：多个项目排队时只看到最后一个）。
                    原因：队列完成信息原本只有一个状态位（PipelineCard._done_name 单值覆盖），
                    且队列非空时摘要行优先显示「正在处理」，前几个的完成直接被顶掉、无从看见。
                    改为：① 每个项目结束弹一条 InfoBar（成功/中止/失败三态，多通道天然逐条排队），
                    不再互相覆盖；② 同一批全部跑完后另弹一条汇总（N 成功 / N 中止）；
                    ③ 排队被取消的项目不计入本批统计。卡片本身（运行中进度）行为不变。
                    配套 pipeline_runner（v3.0.99）：sig_project_done 载荷补 extra={"secs": 耗时}，
                    队列记入队/开跑时刻；两个既有槽的签名一并加 extra 参数。
v3.0.98 2026-10-08  同步版本标识（本文件无逻辑改动）：统一「段内交集门限」默认值为 0.80，
                    改动在 stack_page_qt.py 与 astro_stack.py（引擎 v1.23.0）。本文件导航、切页与主题一字未改。
v3.0.97 2026-10-08  按用户要求彻底修「启动先白一下、要最小化再还原才变深色」：① 造窗口**之前**
                    先 setTheme(DARK)（控件库出厂是浅色，晚了会先按浅色画一轮）；② 造好窗口立刻
                    关掉 Win11 mica（开着时窗口自己不涂底色、整块交给系统画，Win7/10/11 从此一条路）；
                    ③ 保留 setAutoFillBackground 并在首帧显示前再确认一次表面。仅此三处，功能未动。
v3.0.89 2026-10-06  同步版本标识（本文件无逻辑改动）：项目库与封面流的封面圆角收小并改为四角全圆（含倒影），改动在 project_lib_qt.py / ui_metrics.py。
v3.0.88 2026-10-06  同步版本标识（本文件无逻辑改动）：项目库平铺卡片的圆角、封面裁切、文字层级与封面流配色统一，改动落在 project_lib_qt.py / ui_metrics.py。本文件导航、切页与主题一字未改。
v3.0.86 2026-10-06  同步版本标识（本文件无逻辑改动）：堆栈页新增「Kappa 低侧 / 高侧」
                    两格 +「稳健 σ」开关（默认关），叠加策略区新增「天光方式」下拉，
                    项目详情页同步；底层引擎升至 v1.21.0（可分侧阈值 + 稳健 σ 开关 +
                    天光乘性归一化），改动落在 stack_page_qt.py / project_lib_qt.py /
                    astro_stack.py。本文件导航、切页与主题一字未改。
v3.0.85 2026-10-06  同步版本标识（本文件无逻辑改动）：项目库**平铺视图的选中高亮
                    改「外圈描边」** —— 封面不再被半透明填充盖住，改动落在
                    project_lib_qt.py。本文件导航、切页与主题一字未改。
v3.0.84 2026-10-06  同步版本标识（本文件无逻辑改动）：全局设置页「筛选与判据」改
                    **三区 + 三级留白 + 分区可折叠**，档位列头移出滚动区，
                    卡头加状态摘要。
v3.0.83 2026-10-06  同步版本标识（本文件无逻辑改动）：全局设置页「筛选与判据」
                    改「一个判据一张卡」—— 开关与它管的参数同卡相邻，判据关掉时
                    参数变灰不可改。改动落在 settings_page_qt.py（页面本体）与
                    project_model.py（卡片划分表）。本文件的导航、切页与高亮
                    一字未改。
v3.0.82 2026-10-06  全局设置入口移到顶部导航条**最右端**，设置页改
                    「左侧分类 + 右侧内容」（用户：「全局设置入口我希望能调整到
                    新的位置」；「请一并设计其整体结构、分类方式、扩展机制与后续
                    新增配置项的接入规范」）：
  1. 「④ 全局设置」从导航组里摘出来 —— 设置不是工作流水线的一步，与①②③
     并列会让导航语义变模糊。现单列一段 `nav_set`（同款 SegmentedWidget）放
     最右端，与左侧三个之间留白。
  2. 两段导航**互斥高亮**：在设置页时左侧不高亮、右侧高亮，反之相反。
     qfluentwidgets 的 SegmentedWidget 没有「取消选中」接口，靠新增的模块级
     `_seg_clear()` 清 `_currentRouteKey`（它的 paintEvent 在 currentItem()
     为空时不画高亮）。
  3. 页面形态与分类骨架在 settings_page_qt.py（左侧分类栏 + 右侧内容区，
     分类清单 SETTINGS_SECTIONS 驱动，加分类只改那一份清单）。
  4. `_goto_start_page()` 不再自己 setCurrentItem —— 高亮统一由 `_switch_page()`
     收尾调 `_sync_nav_highlight(key)` 处理，免得两处各判一套。
v3.0.81 2026-10-06  过程文件（含项目日志）统一落 `<素材目录>\\process_files`
                    （用户：「过程文件单独占一个子文件夹，包括项目日志」）：
  仅本文件一处逻辑改动 —— 识别页的运行流水落点改为 `<输入目录>\\process_files`
  （不再直接散在输入目录里）。过程目录的**唯一出口** `pm.process_dir_of()`、
  台账落点（run_ledger）、详情页与新建项目的填值都在各自模块里。
v3.0.80 2026-10-06  同步版本标识（本文件无逻辑改动）：项目库封面下方的摘要补
  「堆栈累计时间」（用户：「项目封面 下面 显示 简单摘要，只有素材累计的时间，
  没有一键堆栈之后的时间」）。文案与预取逻辑全在 project_lib_qt.py
  （`_cover_note` / `_reload_stack_hours`），本文件只随发布同步 __version__。
v3.0.79 2026-10-06  自动封面更新（用户：「自动处理完成后自动为项目更新封面」）：
  1. 主窗口只做**转发** —— 判定与执行分别在 `project_model.auto_cover_plan()`
     与 `ProjectLibraryPage.refresh_auto_cover*()`，本文件不重复条件判断。
  2. 一键执行：给 `ProjectPipelineQueue.sig_project_done` 多接一个槽
     `_on_pipeline_project_done`，**ok 才**转 `refresh_auto_cover_for_project(pid)`。
  3. 手动堆栈：给栈页注入 `_cover_hook`（新名字，**不复用** v3.0.78 已停用的
     `_pipeline_hook`），栈页成功出片后把成品目录回调过来 → 按输出目录反查项目。
  4. 失败 / 用户中止一律不更新封面。
v3.0.77 2026-10-06  识别页直接调用全局三档参数（用户：「既然全局设置中已定义三挡
                   参数，手动筛选页是否应当直接调用这三挡参数，用户在手动筛选页的
                   调整应作为微调而不覆盖全局参数……同时是否可提供一个选项，让用户
                   自行决定微调是否覆盖全局设置中的参数」）。三档预设的合成与写回
                   全在 project_model，本页只做「读进来 / 收上去 / 标出来」：
                   ① 参数卡顶部新增「预设档位」下拉（严格 / 适中 / 粗略）：选中即
                      按该档全局值**整片回填**；首次打开默认「适中」，之后记住上次
                      选的（存 config.json 的 screen_level）。切换档位会清空微调，
                      有微调时先问一次。
                   ② 手改过的行标签前加 **•** 标记并给出「本档全局值为 X」的悬停
                      说明，右上角摘要写「已微调 N 项（只影响本次识别）」，配一个
                      「还原为本档」按钮（清空微调回到该档）。原来的「恢复默认参数」
                      按钮已由它取代，从任务设置卡移到这里。
                   ③ 新增复选框「开始识别时，把本次微调一并保存到全局该档」，
                      **默认不勾**；勾了才在开始识别时写回（写前有警示提示，写后给
                      成功/失败提示）。不勾时微调只作用于本次运行，一键执行完全不受
                      影响 —— 一键执行仍按项目选的档位取值。
                   ④ 参数值不再以「一份全量快照」形式落盘，改成「档位 + 相对该档的
                      微调」；旧 config.json 的 params / judges 会自动迁移（只把与
                      出厂基准不同的项当成微调），不会凭空多出一堆「已微调」标记。
                   ⑤ 取参数改走 project_model.filter_params_for_screen()，与一键执行
                      同一条合成链；参数值显示改用 qt_ui_kit.fmt_param_text()，与
                      三档设置页**共用同一个格式化实现**（两页显示必须一致）。
v3.0.74 2026-10-05  进度卡片文案补单位（用户：「叠加输出 后面的两个数字是什么意思？
                   没单位也看不懂代表了什么意思」）。实查：同一个「N/M」位置，前两段
                   （筛选识别 / 对齐）数的是**帧**，第三段数的是**内存分带** —— 叠加时
                   输出画幅按内存预算横切成若干条、一条条合成，条数只与内存有关、
                   与帧数无关（引擎 total_bands = ceil(画幅高 / 带高)）。单位一换却
                   没标，于是「叠加输出 9/31」无从判读。改法：
                   ① 新增 `STAGE_UNIT = {筛选:帧, 对齐:帧, 叠加:条带}`，进度文案改为
                      「叠加输出 9/31 条带」，三格口径各自写明；
                   ② 纯文案，不碰算法与进度计算，出图结果一字不变。
                   引擎其实已把完整说明（参与叠加 N 帧 ｜ 内存分带 x/y ｜ 已完成 a/b 帧）
                   下发，是进度卡片只取了后两个数字（堆栈页 v1.15.1 起已显示全，本卡片
                   漏了）；本版只补最小必要的单位，未改成整句以免卡片换行变高。
v3.0.73 2026-10-05  图标按钮尺寸统一（用户：「收起/展开、隐藏按钮好像都有点大，是统一
                   标注大小的吗？整个程序图标大小设计标准统一了吗？」）。结论：图标本身
                   一致（16×16，界面库写死）；不一致的是**外框**——项目页那批显式定了
                   28×28，没定的走界面库默认 36×30，本卡片头部的收起/隐藏与排队行的
                   取消按钮都在后者（用户看到的「大」就是它）。改法：标准表 `ui_metrics`
                   补 `ICON_BTN`（= 28），`qt_ui_kit.TTBtn()` 统一按它 setFixedSize，
                   图标按钮的唯一造处兜底 → 漏网 3 处（本卡片收起/隐藏、排队行取消、
                   项目页返回箭头）自动归位。另删掉本文件未被使用的 TransparentToolButton
                   导入（留着等于告诉人「可以绕过 TTBtn 直接造」，正是病根）。
v3.0.72 2026-10-05  自动处理进度卡片两处（用户截图反馈）：
  1. **位置可以拖了**。原来位置写死左下角，`reposition()` 每次把它拽回去，
     挡住内容时只能关掉重开。现在按住卡片空白处即可拖动（标题行 / 摘要行已设
     `WA_TransparentForMouseEvents` 鼠标穿透，不留拖不动的死区；按钮、进度条、
     节点条照常响应自己的点击）；拖过之后记住位置（`_user_pos`），窗口 resize
     时按新位置重算并**夹在窗口内**；拖动途中 `reposition()` 主动让路，否则
     布局回调会一边跟手一边把卡片拽回锚点。位置只在本次会话有效，不写配置。
  2. **显示「第几片天区 / 共几片 / 本片多少帧」**。一键执行按拍摄坐标把素材聚成
     N 片、**串行**各跑一遍筛选→对齐→叠加，此前卡片只显示项目名，看不出在跑
     哪一片、这片多大（用户：「跑的 4996 里是分两个小任务的，只显示了项目名称」）。
     摘要行加「｜ 第 1/2 片天区」（收起时也看得见），主体补一行「本片 56 帧素材」；
     片号由 `_ProjectWorker` 新增的 `sig_group` 信号带过来（筛/对齐/堆栈之外单发，
     因为「第几片」与「三档阶段」是两个维度，混在 stage 里分不清「换片重来」与
     「阶段回退出错」）。同时修掉连带毛病：第 2 片回到「筛选识别」时，上一片遗留
     的 done 圆点会被清空重来（检测「阶段回退」），不再自相矛盾；换项目同样清片号。
     另把「开始执行」处的三行复位收成 `reset_progress()`，免得以后加状态又漏清一处。
v3.0.68 2026-10-05  同步版本标识（本页无逻辑改动）：视图滚动条统一
                    （`qt_ui_kit.install_fluent_scrollbars`）落在 project_lib_qt.py
                    的平铺视图与帧组树；护栏脚本扩 L 组。
v3.0.67 2026-10-05  滚动框统一走 `qt_ui_kit.make_scroll_area()`（全项目唯一入口）：
                    本页 `self.scroll` 由裸 `ScrollArea()` 改为调该入口，按钮文案 /
                    滚动条样式不变（本来就是 Fluent 细条）。配套加了一致性护栏
                    `_selftest_3067_consistency.py`，防止「同一个东西两种做法」复发。
v3.0.66 2026-10-05  结构整理（**界面行为零变化**）：把原先本文件与 stack_page_qt.py
                    各写一份的「滚轮转发」（WheelRelay / install_wheel_relay）与
                    「消息弹窗」（_ask / _warn / _err / _info）统一收进 qt_ui_kit.py。
                    本文件只保留同名转发方法（取父窗口仍走 _win），调用点一字未改。
v3.0.62 2026-10-04  同步版本标识（本页无逻辑改动）：「一键执行按帧组分别处理」
                    落在 pipeline_runner.py（挑组 + 逐组堆栈 + 成品名带 _gN）与
                    project_model.py（merge_stack_result 并入堆栈结果）。
                    标题栏版本号取自本文件 __version__，已随发布同步为 3.0.62。
v3.0.61 2026-10-04  同步版本标识（本页无逻辑改动）：帧组里混了多个拍摄指向时的
                    「扫描进度条 + 扫完提醒 + 按坐标拆分」全部落在
                    project_lib_qt.py（界面）与 project_model.py（数据层）。
                    标题栏版本号取自本文件 __version__，已随发布同步为 3.0.61。
v3.0.45 2026-10-02  自动处理消息卡三处修饰（用户截图反馈）：
  1. 删除「项目：×××」行——与摘要行「正在处理：×××」完全重复
     （用户：「第二行 项目：*** 多余了」），运行/空闲状态由摘要行承担；
  2. 「停止当前项目」按钮紧凑化：默认 33px 高 → 28px（4pt 半格）+ 9pt 字
     （用户：「按钮太大了」）；
  3. 收起/关闭/取消排队三个图标的提示框从 native setToolTip（深色主题下弹
     系统浅色黄框，配色不对）改为 qfluentwidgets ToolTipFilter——跟随主题
     的深色气泡。

v3.0.42 2026-10-02  启动体验两处修正（用户：「双击 bat 后主界面为什么要等 10 秒，
  且主界面出现时一开始是全白的」）：
  1. **顶层窗口不再闪白**（`_apply_app_palette`）：Qt 的顶层窗口默认不按
     QPalette.Window 绘制自身，于是 showMaximized() 之后、子控件完成
     polish / 布局之前，露出的是系统白底——就是用户看到的「先全白一下」。
     加 `setAutoFillBackground(True)` 后窗口一出现即为深色。
     刻意走调色板而非 setStyleSheet：后者会整个替换 FluentWindow 自身的
     样式表，把 Fluent 控件打回 Qt 原生外观。
  2. 配套 `启动_GUI.bat` 第 4 段由「写死 ping -n 11 干等 10 秒」改为
     **短轮询**（2 秒先看一次，查不到再续等两次 5 秒）。那 10 秒本就不是在
     等界面（`start` 是异步起的），只是为了让 tasklist 能查到进程以判断
     启动成败；改后通常 2 秒即提示「已启动」，失败仍会正确报出。
  3. 实测归因（探针 `_probe_boot.py` / `_probe_boot2.py` / `_probe_boot3.py`）：
     进程→首帧约 9.0 s，其中 import ~0.7 s、MainWindow() 构造 ~2.2 s、
     show 后到内容画完 ~5.9 s；而 5.9 s 里 **5.7 s 属于 ProjectLibraryPage
     的 show**（另两页各 36 ms），根因是封面流首次 paintEvent 同步生成
     14 张封面（每张都要 auto_cover 扫目录 + 读原图 + 缩放），缓存只在
     第二次以后生效。该项另案处理（改 project_lib_qt）。
v3.0.39 2026-10-02  同步版本标识（本页无逻辑改动）：新建项目自动带出的**项目名与
                    设备名剥掉下划线后缀**（`M42_sub` → `M42`），只剥已知帧类型后缀
                    且只剥最后一段，多段名与自带下划线的型号不被误砍。
                    改动落在 project_model.py（新增 NAME_SUFFIXES /
                    strip_name_suffix，probe_device_name 接入清洗）与
                    project_lib_qt.py 的 _apply_dir。
                    标题栏版本号取自本文件 __version__，已随发布同步为 3.0.39。
v3.0.38 2026-10-02  同步版本标识（本页无逻辑改动）：新建项目卡片改为**素材存放位置
                    排首行**，选好 / 手敲目录后自动带出项目名（文件夹名）与
                    拍摄设备名称（从素材里第一个 FITS 的头探 INSTRUME→TELESCOP→
                    CAMERA），**拍摄设备名称取消必填**，探不到就留空。
                    改动落在 project_model.py（新增 find_first_fits /
                    probe_device_name）与 project_lib_qt.py 的 NewProjectDialog
                    （_apply_dir 自动带出 + 「不覆盖手填」策略）。
                    标题栏版本号取自本文件 __version__，已随发布同步为 3.0.38。
v3.0.37 2026-10-02  同步版本标识（本页无逻辑改动）：三档筛选参数补上**拉线判据**
                    ——「拉线检出」总开关 + 拉线形状比 / 小星点拉线形状比 /
                    拉线占比上限，内置默认严格 1.8/1.4/0.02、适中 2.2/1.6/0.05、
                    粗略 2.8/2.0/0.12；关掉某档拉线检出后该档三格自动隐藏。
                    改动落在 project_model.py（三档字典 / 参数表 /
                    filter_params_for_project 覆盖链）与 project_lib_qt.py 的
                    ScreenPresetDialog（_sync_elong 联动）上。
                    标题栏版本号取自本文件 __version__，已随发布同步为 3.0.37。v3.0.34 2026-10-02  同步版本标识（本页无逻辑改动）：项目详情页「筛选参数」下拉框
                    右侧新增灰色齿轮入口，点开可自定义严格 / 适中 / 粗略三档阈值，
                    改动落在 project_lib_qt.py 的 ScreenPresetDialog 与
                    project_model.py 的 screen_presets 读写上。
                    标题栏版本号取自本文件 __version__，已随发布同步为 3.0.34。
v3.0.33 2026-10-02  同步版本标识（本页无逻辑改动）：项目库开关宽度由 40 收回 44
                    （qfluentwidgets 的 SwitchButton 内部 Indicator 硬编码 42×22，
                    加 hBox 左边距 2 → 至少需 44px；设 40 会裁掉胶囊右端 4px、
                    圆角被切平）在 project_lib_qt.py 与 ui_metrics.py。
                    标题栏版本号取自本文件 __version__，已随发布同步为 3.0.33。
v3.0.32 2026-10-02  同步版本标识（本页无逻辑改动）：开关内「On」「Off」文字清除
                    （text / onText / offText 是三套独立属性）与校准段参数行并入
                    主栅格在 project_lib_qt.py。已随发布同步为 3.0.32。
v3.0.31 2026-10-01  同步版本标识（本页无逻辑改动）：项目库四项缺陷修复（新建项目
                    打开错项目 / 返回与删除卡顿 / 删除后光标跳回第一个 / 开关右缘
                    参差）全部在 project_lib_qt.py。已随发布同步为 3.0.31。
v3.0.30 2026-10-01  同步版本标识（本页无逻辑改动）：新建项目悬浮卡片与项目详情页
                    结构重构（概览/器材/校准三卡并入处理卡三段）在 project_lib_qt.py。
                    标题栏版本号取自本文件 __version__，已随发布同步为 3.0.30。
v3.0.29 2026-10-01  界面间距改由 8pt 栅格令牌供给（新增 ui_metrics.py，界面
                    间距的唯一出处）：
                    ① 本页所有 setSpacing / setContentsMargins 不再写字面量——
                    页根 PAD_PAGE(16,8,16,8) + FRAME_GAP(8)；左栏 / 表格卡 /
                    预览卡 PAD_CARD(12,8,12,8) + 卡间距 16；参数卡行距取 ROW_GAP(4)
                    与控件高 28 合成行节距 32 = 8×4；
                    ② 参数行内侧边距由 (4,1,4,1) + spacing 6 改为 (4,0,4,0) +
                    INLINE_GAP(4)：旧写法把「margin 2 + spacing 6」两处相加，节奏
                    算不清，现在行距只由外层一处给出；
                    ③ 左下角进度浮层：CARD_W 316→320（8×40）、MARGIN 18→24、
                    内边距 (12,8,12,8)、根间距 6→8、主体行距 5→4、节点条高 22→24、
                    排队行距 3→4，NodeStrip 自绘的圆点/箭头间距（2/6/22/16）也一并
                    归整为 4/8/24/16；顶部导航条 (16,6,16,6)+12 → (16,8,16,8)+12。
v3.0.28 2026-10-01  修左下角进度浮层「没有背景填充」（用户反馈）：
                    ① 真凶一：NodeStrip.paintEvent 里用了 QRectF 但模块没 import，
                    每次重绘都抛 NameError —— 三个节点（筛选识别/对齐/叠加输出）
                    从来没画出来过，卡片只剩文字浮着。已补 import；并给 3022 自检
                    加了「整树 grab 不抛异常」的通用护栏，这类漏 import 以后必被拦住。
                    ② 真凶二：底板取色与身后的 Fluent 卡片同色（都 #2b2b2b，只差 11
                    级灰度），看起来就像没填色。改为抬升两级的浮层表面 #333333 +
                    #5a5a5a 描边 + QGraphicsDropShadowEffect 投影，MARGIN 12→18
                    给投影留余量。
                    ③ 底板从 setStyleSheet 改为 paintEvent 自绘圆角矩形（QWidget
                    子类的样式表 background 不保证生效，且会给整棵子树挂上
                    QStyleSheetStyle，正踩本文件 v3.0.12 记的老坑）。
                    ④ 底板高度改为收敛式计算：reposition() 里只调一次 adjustSize()
                    拿到的是上一帧的 sizeHint（实测 182 vs 应有 210），真机中文折行
                    后会把底部「停止当前项目 / 排队」切掉。改为先 activate() 布局，
                    再由 show_card / _toggle_fold / on_stage 挂 QTimer.singleShot(0,
                    _settle) 在事件循环后补一次收口；消息行定宽 CARD_W-24。
v3.0.27 2026-10-01  同步版本标识（本页无逻辑改动）：详情页排版栅格化在
                    project_lib_qt.py——新增 FormGrid（标签列定宽右对齐、
                    控件列等分填满），行内按钮与图标按钮一律定宽，数值参数格
                    保证 >= 96px；页头右侧新增只读统计小字（概览卡省一行）。
v3.0.26 2026-10-01  详情页离开保存询问接线（版式改动在 project_lib_qt.py）：
                    ① `_switch_page` 切走前先调 library_page.request_leave_detail()，
                    用户选「取消」则中止切换并把导航高亮切回项目库；
                    ② `closeEvent` 关窗前同样先问，取消则 ignore 事件不关窗。
v3.0.25 2026-10-01  同步版本标识（本页无逻辑改动）：详情页表单对齐修订在
                    project_lib_qt.py（标签定宽右对齐、输入控件限宽、开关垂直居中）。
v3.0.24 2026-10-01  自动处理后台化 + 左下角进度卡片（五大需求落地）：
                    ① 一键执行筛选输入只认帧组「原始素材目录」最顶层地址（删除回退
                    亮帧子目录的逻辑）；② 新增 pipeline_runner.py 独立后台执行器，
                    直接调识别/堆栈引擎，不占筛选/堆栈页 worker，FIFO 队列串行处理
                    多个项目（可连续提交排队）；③ v3.0.22 顶部 PipelineBar 移除，
                    改左下角 PipelineCard 浮层（运行项目+三节点+进度+排队列表+取消/
                    停止，手动页执行也汇入）；④ run_project_from_library 重写为入队
                    入口，不再跳页；⑤ 详情页改单页紧凑布局（改动在 project_lib_qt.py）。
v3.0.23 2026-09-30  Kappa 旧值在详情页复现（数据层源头治理）：project_model 新增
                    norm_kappa() 统一清洗并挂入 normalize_project（load/save 库时
                    就地修正 "3.0,2.5"/"3.0" → "3"）；堆栈页 _norm_kappa 改为委托
                    数据层；旧 projects.json 已备份后清洗。GUI 本体无逻辑改动。
v3.0.22 2026-09-30  全局执行状态条 + 详情页面包屑/ESC（编排有自己的脸）：
  1. 新增自绘 PipelineBar（筛选识别 → 对齐 → 叠加输出 三段步骤指示器），常驻
     顶部导航下方。配色写死深色值（沿用 v3.0.21 教训，不用 isDarkTheme 分支），
     整体自绘不碰 setStyleSheet，与 Fluent 零冲突。
  2. 接线沿用 _worker_done_hook 注入惯例：filter_page / stack_page 各加
     _pipeline_hook + _fire_pipeline，页面不知道主窗口存在。信号点：
     筛选 start_batch→running、_on_batch_done→done；堆栈 start→对齐 running、
     _on_step_ui 的引擎 kind（load/align→对齐，stack/out→叠加）、
     _on_done→done（中止→idle）、_on_error（worker 崩溃，sig_done 不发）→error。
  3. run_project_from_library：状态条 reset + set_context("项目：X")。
  4. 详情页归属定为「留在库内」（不升顶级页）：补面包屑「项目库 /」
     （可点击返回）+ ESC 快捷键（WidgetWithChildrenShortcut，仅本页生效）。
v3.0.21 2026-09-30  同步版本标识（本次改动全在 project_lib_qt.py）：
                    ① 帧组分组树配色彻底深色化——不再依赖 isDarkTheme() 分支取色
                    （该分支在构造早于主题生效时会露出白底黑字，是用户反复反馈
                    "改不动"的根因），#frameTree / #tileList 直接写死深色调，并接
                    qconfig.themeChanged 回调重涂。
                    ② 帧组默认收拢：_fill_sessions 由 expandAll() 改 collapseAll()，
                    默认只显示分组行，展开看逐帧需手动点开。
                    本文件 __version__ 升至 3.0.21（兼作窗口标题，须跟随发布版本）。

v3.0.20 2026-09-30  同步版本标识（改动全在 stack_page_qt.py）：堆栈页 apply_config 新增
                    kappa 清洗（_norm_kappa），修复「打开 GUI 后堆栈页 Kappa 默认值不对」
                    （config/项目传入的旧值 "3.0"、历史两档 "3.0,2.5" 被原样套入输入框）。
                    本文件 __version__ 随之升至 3.0.20（兼作窗口标题，须跟随发布版本）。

v3.0.19 2026-09-30  Kappa 默认参数统一为整数 3（修复项目库 "3.0,2.5" 经一键执行导致
                    的 float 解析崩溃）；同时把本文件 __version__ 升至 3.0.19——它兼作窗口
                    标题（setWindowTitle 用 % __version__），须跟随发布版本，此前停在 3.0.16
                    导致标题显示旧号。引擎 astro_stack.py 升至 1.19.2。
v3.0.18 2026-09-30  同步版本标识（本次改动全在 project_lib_qt.py）：
  帧组详情页的分组树配色加固：tree 设 objectName="frameTree"，QSS 改用 #frameTree
  id 选择器 + viewport 兜底底色，确保深色主题下不露出白底。
v3.0.16 2026-09-30  新增「一键执行本项目」串联入口（改动在 project_lib_qt.py +
                    MainWindow.run_project_from_library）：
  1. 项目详情页底部新增「一键执行本项目」主按钮（primary）：保存当前配置并把本项目
     提交主程序，自动串联 筛选识别 → 对齐 → 堆栈（筛选完成后经 _worker_done_hook
     自动转入堆栈页，帧来源强制＝识别结果 OK 帧）。
  2. MainWindow 新增 run_project_from_library(proj)：把筛选三档参数 / 输入目录 /
     堆栈处理参数写入对应页面，自动启动筛选批次；缺失素材目录时安全退出并提示。
  3. 详情页新增「原始素材目录 raw_dir」回填/收集（之前仅内存），作为一键执行的筛选
     输入源；缺则回退首个有效亮帧组目录。
v3.0.15 2026-09-30  同步版本标识（具体改动全在 project_lib_qt.py / catalog.py / project_model.py）：
  项目库主页新增平铺式预览 + 翻页循环、天体离线识别按钮、智能望远镜参数锁定、
  帧组/平铺/表头配色统一主题、封面固定比例、输出/过程目录默认取帧组目录、画幅默认
  最大化、首页底部 GPU 检测入口等；详见 project_lib_qt.py 与 catalog.py 修订记录。
v3.0.14 2026-09-30  同步版本标识（具体改动落在 project_lib_qt.py / project_model.py）：
  帧组页改为「目录扫描 + 分组树（仅保留删除选中）」，处理页新增「筛选参数」三档
  下拉、天光背景归一化默认开、移除「帧来源/指定目录」、新增「继承帧组」摘要。
v3.0.13 2026-09-30  三项（改动全在 project_lib_qt.py / gear_presets.py / project_model.py，
                    引擎未动）：
  1. 器材预设：新增 `gear_presets.py`（联网采集、附规格来源）——12 款智能望远镜
     （Seestar S30 Pro / S50 Pro / S50 / S30、DWARF 3 / DWARF II、Unistellar
     eVscope2 / eQuinox2 / Odyssey Pro、Celestron Origin、Vaonis Vespera II / 一代）
     + 8 款常用天文相机（ASI2600 / 533 / 294 / 183 / 6200 / 1600 等）。
     新建项目默认 **ZWO Seestar S30 Pro**；详情页「相机型号」改可编辑下拉，
     选中即自动填像元尺寸 / 口径 / 焦距 / 焦比 / 传感器 / 滤镜 / 赤道仪；
     gear 新增 `sensor` 键。
  2. 项目详情「保存」按钮改小（72×28，只用几何属性，不碰 QSS）。
  3. 封面：优先级「成片导出图 > 堆栈成品 FITS > 手动指定 > 程序化占位」，
     自动扫描项目输出目录取最新成品；支持指定**单帧 FITS**（走 astro_stack
     读帧 + 拉伸，含 Bayer 去马赛克）；新增「封面来源」提示。
v3.0.12 2026-09-30  修项目详情页「配置分组」左栏配色（用户反馈：配色有问题）：
                    左栏由 PBtn 按钮墙改为自绘 GroupNavWidget 竖排导航（改动在
                    project_lib_qt.py）。根因：v3.0.11 选中项用
                    setStyleSheet("font-weight:600;") 标记，会把 qfluentwidgets
                    按钮自带的整套 Fluent QSS 替换掉，选中按钮退化成 Qt 原生样式
                    （深色界面里突兀的原生灰白按钮）。自绘导航选中项为半透明白
                    圆角底 + 左侧 3px accent 竖条，与 Fluent 深色风格统一，且不再
                    调用 setStyleSheet。本页其余逻辑未动。
v3.0.11 2026-09-30  新增「① 项目库」页（用户要求：管理多个深空拍摄项目，界面参考
                    Cover Flow 风格，详情配置按深空拍摄特性组织）：
  1. 新增 `project_model.py`（数据层）：项目库存 `config_dir()/projects.json`
     （与 config.json 同目录、同样受 ASTRO_FILTER_CONFIG_DIR 隔离）；字段分
     概览 / 器材 / 帧组 / 校准 / 输出 / 处理 六组；读盘逐项补齐缺失键、非法值
     回退默认（R4）；处理参数键名与 stack_page_qt.collect_config() 完全一致，
     「在堆栈页打开」= 直接 apply_config()，不另起一套口径。
  2. 新增 `project_lib_qt.py`（界面层）：CoverFlowView 自绘 iPod 式翻页浏览——
     中间封面正面放大、两侧按距离缩放暗化、封面下方渐变倒影、滚轮 / ← → 翻页、
     点击选中、再点或双击进详情；无缩略图时按项目名哈希程序化生成星空占位封面。
  3. 详情视图：顶部项目头（返回 / 项目名 / 状态 / 保存）+ 左侧竖排分组导航 +
     右侧分组表单；帧组用可编辑表格（类型 / 滤镜 / 曝光 / 帧数 / 增益 / 温度 /
     日期 / 目录 / 备注），支持「扫描目录填帧数」。
  4. 主窗口：导航由两项变三项（① 项目库 ② 筛选识别 ③ 对齐堆栈），项目库在最前；
     新增 config 键 `last_page`（只增不改）记住上次停留的页面，首次运行进项目库；
     库页可把项目目录直接带到筛选页 / 堆栈页。
  5. 切页动画仍保持关闭（v3.0.10）；引擎、筛选页、堆栈页既有逻辑一律未改。
v3.0.10 2026-09-30  去掉切页时的「弹入 / 下拉」动画（用户反馈：① ② 页互切时整页会
                    下拉一下）：
  1. 根因：FluentWindow 的 stackedWidget 是 qfluentwidgets 的 StackedWidget，内部
     套的是 PopUpAniStackedWidget；addSubInterface() 注册页面时默认带 deltaY=76，
     于是 setCurrentWidget() 每次都把新页面先放到 y=+76px 处再用 300ms 动画弹回
     y=0——视觉上就是整页向下滑一下。
  2. 修法：_setup_top_navigation() 内对 stackedWidget 调 setAnimationEnabled(False)，
     切页变为直接切换、不再有位移动画；后续所有切页入口（顶部导航 _switch_page、
     switchTo）一并受益。
  3. _switch_page() 同时显式传 popOut=False，即使将来动画被重新打开也不会再位移。
  4. 只动界面切换行为：页面内容、跨页继承（v3.0.7）、表格配色（v3.0.9）、引擎调用
     一律未改。
v3.0.9 2026-09-29  ① 页结果表格改配色（用户反馈：行底色与整体风格不搭、BAD 不够明显）：
  1. 斑马纹去掉旧 Tk 版深蓝色板（#13233c / #182c49）——那是为深蓝窗口设计的，放在
     Fluent 中性深灰界面里发蓝、不搭；改为中性深灰 #2b2b2b / #2f2f2f。
  2. 判定列改用徽章绘制（新增 VerdictDelegate）：BAD = 实心红块 #c42b1c + 白字加粗，
     OK / ERROR 只描边不铺底。BAD 与行底的块面对比度 2.36，是旧方案（1.13）的约 2 倍。
     色值取自 Fluent 官方语义色 common/color.py FluentSystemColor 的深色档。
  3. BAD 行的文件名同步转淡红 #ff99a4，横向扫视时可直接定位废帧；OK 行保持中性，
     视觉重心全部让给 BAD（用户选择）。
  4. 判定格不再 setBackground（避免与徽章叠色），所有列统一中性行底。
v3.0.8 2026-09-29  按用户反馈的三项改动：
  1. 配色只保留深色：移除顶部「浅色 / 暗色切换」按钮与 toggle_theme()，apply_theme()
     的入参一律忽略、恒定应用深色；config.json 的 "theme" 键照旧写入（旧配置仍可
     载入），但读进来不再生效；自检截图步骤随之只出深色两张。
  2. ① 页单帧预览：① 修摩尔纹——预览把整幅图交给 QPainter 用 Qt 双线性缩到显示
     尺寸，4K 帧压到几百像素宽时属欠采样，星点密集区出摩尔纹 / 锯齿；改由
     stack_page_qt.py 的 PvView 在缩小显示时先用 PIL LANCZOS（带 reducing_gap
     预降采样）算出目标尺寸再 1:1 绘制（堆栈成品预览同一处受益）。② 新增「彩色 /
     黑白」切换按钮——彩色走堆栈引擎的去马赛克读帧（与成品同一套 Bayer 映射表），
     其它格式走 cv2 读彩色；星点检测仍走亮度图，判据与口径不变；同一帧缓存两份，
     切换不重读盘，无彩色信息的文件按钮置灰并给出原因。
  3. 配合引擎 astro_stack.py v1.19.1（参考帧星点数不再恒显示 150）。
v3.0.7 2026-09-29  修复「① 页筛完转到 ② 页，目录 / OK 帧 / 可用帧数量都没继承」：
                   根因是②页 StackPageQt 拿到的 self.app 是本主窗口，而识别结果 rows
                   与输入目录 input_path() 挂在筛选页上，本窗口两者都没有——
                   ②页 _ok_frames() 读 self.app.rows 恒为 None、_all_frames() 调
                   self.app.input_path() 恒抛异常被吞掉，于是「识别结果 OK 帧」与
                   「输入目录全部帧」两个来源永远收不到帧，「可用帧」永远显示 0，
                   帧列表也拿不到①页的星点数据。
  1. stack_page_qt.py 新增 _filter_page() 统一解析筛选页（优先本窗口 filter_page，
     取不到再退回 self.app），_ok_frames / _all_frames / _row_map 三处取数改走它。
  2. stack_page_qt.py 新增 sync_from_filter(path)：①页目录一变化就同步进②页「指定
     目录」，仅在该框为空或仍是上次自动同步的值时才写入，用户手工挑过目录就不动。
  3. 本文件 _on_input_changed() 改为调用 sync_from_filter()（原先只在②页「帧来源＝
     指定目录且输入框为空」时才同步，默认档位下目录永远带不过来），并在切到②页时、
     以及①页识别结束时各刷新一次②页帧统计，保证转过去就是最新数字。
  4. 配置键、引擎调用方式、识别页既有功能一律未改动。
v3.0.6 2026-09-29  ② 对齐堆栈页新增「天光背景归一化」开关（默认关闭），映射引擎
                   astro_stack.py v1.19.0 的 sky_norm；本文件仅同步版本标识与启动横幅：
  1. 勾选后引擎在合成前逐帧估计天光背景水平并加性平移到统一基准（只做加法、不做乘性
     缩放），消除大位移 / 多夜次 / 混滤镜（LP + IRCUT）堆栈时「不同区域实际参与合成的
     帧子集不同」造成的亮度台阶；星点与目标的相对通量不变。
  2. 默认关闭；关闭时引擎输出与 v1.18.0 逐位一致，可与历史成品直接对比。
  3. 配置只增键（stack 节新增 sky_norm），旧 config.json 仍可正常载入；界面其余部分、
     引擎调用方式与识别页一律未改动。
v3.0.5 2026-09-28  按用户反馈修复 ② 对齐堆栈页左栏三处宽度 / 对齐问题（只动界面，
                   不碰引擎与算法，改动集中在 stack_page_qt.py；本文件仅同步版本标识）：
  1. 「① 帧来源」的「指定目录」下拉框不再用 setMinimumWidth(240) 撑宽（原会超出左栏
     可用宽度、选中文字被截断）——改按最长选项文字定宽、行尾留白；左栏变窄时随栏收缩，
     完整文字可悬停查看。
  2. 「② 对齐与堆栈」四个参数行不再被 QGridLayout 的拉伸列顶到整行最右：统一改为
    「标签左对齐固定宽 + 控件紧随其后 + 行尾留白」，标签列宽按最长标签的字体宽度统一
     推算，各行标签对齐；下拉与短输入框按内容定宽，不再贴到右边缘。
  3. 「③ 叠加策略」逐行排查越界：删除全部 setMinimumWidth(180~300) 硬下限（左栏被拖窄
     时会顶破左栏、遮挡内容）；原「参考帧 + 指定参考帧」「段号 + 段内交集门限」「并行
     档位 + GPU + 下拉」三行控件总宽超出左栏，现拆为独立行；控件宽度一律按字体与左栏
     可用宽度推算，任何控件都不越出左栏、不遮挡。
  4. 新增左栏宽度策略：首建、分栏拖动、窗口缩放时按左栏宽度重新推算，控件宽度始终跟随
     左栏；左栏最小宽度也按字体推算，分栏手柄拖到最窄仍放得下「标签 + 控件」。
  5. 过长的开关文案精简到左栏放得下（细节由卡片下方说明与悬停提示承载），长说明文字
     允许折行，不再撑宽左栏。
  6. 既有功能、配置读写口径、浅 / 暗主题与可拖动分栏一律不变。
v3.0.4 2026-09-27  按用户反馈微调 ② 对齐堆栈页三处界面问题（只动界面，不碰引擎与算法，
                   改动集中在 stack_page_qt.py；本文件仅同步版本标识）：
  1. 左栏「① 帧来源」的目录输入框不再一路拉满整栏——按当前字体宽度限制其最大宽度，
    「浏览」按钮紧贴输入框右侧，行尾留白交给布局；占位文案精简为「指定帧目录路径」，
    避免缩窄后提示文字被截断。
  2. 整体收窄左栏：页面级分栏初始比例由 [430, 860] 调整为 [360, 930]，并给左右两栏
    补设拉伸因子（左 0 / 右 1），窗口变大时新增宽度全部给右栏；比例驱动、不硬编码
    像素卡死，分栏手柄照旧可拖动。
  3. 右栏帧列表「文件名」列过长时折叠显示为「前段*后段」（保留开头与结尾，结尾段至少
    覆盖扩展名，保证格式仍可辨认），并按列宽自适应；该列加悬停提示显示完整文件名。
    折叠逻辑抽成模块级纯函数 fold_filename()，便于回归验证。
  4. 输出选项、预览回读、进度与对齐档位等既有功能与浅 / 暗主题适配均未改动。
v3.0.3 2026-09-27  按用户要求让主窗口「默认启动即最大化」：
  1. main() 中改为 showMaximized() 启动，由系统按屏幕「可用区」铺满，任务栏不被
     遮挡；此前 _apply_geometry() 设好的普通尺寸 / 位置被 Qt 记为 normalGeometry。
  2. config.json 新增 "maximized" 键记录是否最大化启动：老配置 / 首次运行（无该键）
     默认最大化；用户点「还原」为非最大化后关闭窗口，下次按普通窗口启动并还原其
     此前的大小与位置。
  3. geometry_str() 在最大化 / 全屏时改取 normalGeometry()（Qt 记录的普通窗口几何）；
     若其无效（窗口从未以普通状态显示过），退回 _apply_geometry() 启动时记下的
     _normal_geom。这样「还原窗口」仍能得到用户先前调整过的尺寸与位置，而不是
     把最大化尺寸当成 geometry 写回。
  4. 只动窗口显示行为，不碰引擎、算法与各页功能。
v3.0.2 2026-09-27  按用户要求把 ② 对齐堆栈页右栏布局对齐 Tkinter 版 v2.12.0：
  1. 右栏由「成品预览 / 帧列表」上下竖排 + 页面底部横跨式运行日志，改为老版结构
     —— 右栏垂直分上下两块，上方再水平分左右（左＝成品预览框，占比明显更大；
     右＝帧列表，占比较小），下方为运行日志框。
  2. 三处分栏（页面左右 / 右栏上下 / 右上左右）全部用 QSplitter 实现、可拖动，
     手柄配色随主题；日志框取消原 150px 高度上限以便拖动长高。
  3. 只动界面布局，不碰引擎与算法；① 筛选识别页、预览回读、滑块拉伸、进度与
     对齐档位等功能及浅 / 暗主题适配均保持不变。
v3.0.1 2026-09-27  按用户反馈修订两处界面问题（只动界面，不碰引擎与算法）：
  1. 页面切换导航由「左侧导航栏」改为「窗口顶部横向导航栏」：隐藏 FluentWindow
     自带的左侧 NavigationInterface，改用 qfluentwidgets SegmentedWidget 在窗口
     顶部横排「① 筛选识别 / ② 对齐堆栈」两个页面按钮，主题切换按钮一并移到顶部
     导航右端；浅色 / 暗色切换、页面切换、窗口几何、分栏位置等既有行为保持不变。
  2. 修复暗色模式下参数列底色残留浅色（「白底」）的问题：参数区 ScrollArea 及其
     视口、内容承载件改为背景随主题自适应——它们原先按 QPalette 取色，而只调用
     qfluentwidgets 的 setTheme() 不会改 Qt 调色板，于是暗色下仍是浅色
     （#f0f0f0 / #ffffff），这正是「白底残留」的来源；同时把应用级 QPalette 跟随
     主题（暗色换暗色调色板、浅色还原系统标准调色板），并给分栏手柄配色，一并消除
     滚动条槽 / 分栏手柄 / 右键菜单等「按调色板取色」部件在暗色下泛白的问题；页面
     内唯一一处硬编码强调色 #6ea8ff 与预览提示色 #7d9cc9 也改为按主题取色。
v3.0.0 2026-09-26  「整体重置为 Qt（PySide6 + qfluentwidgets）版」，界面按
                   WinUI(Fluent) 风格重做，保留 Tkinter 版（astro_filter_gui.py
                   v2.10.1 与 stack_page.py v2.12.0）全部功能：
  1. 技术栈：PySide6 + qfluentwidgets；卡片式分组、圆角控件、FluentWindow 导航。
  2. 浅色 / 暗色一键切换（qfluentwidgets 自带机制），切换结果记入 config.json
     的 "theme" 键，下次启动自动恢复。
  3. config.json 结构完全兼容：参数（params）、判据开关（judges）、输入目录
     （input_dir）、并行进程（workers）、窗口几何（geometry）、表格列宽
     （columns）、分栏位置（sash）、堆栈节（stack）沿用原有键名与取值口径；
     缺失 / 损坏 / 非法项一律回退内置默认值，新增的 "theme" 键对旧版无害。
  4. 后台任务改用 QThread + 信号槽（禁止阻塞 UI）：识别与单帧预览均在工作线程
     执行，行回填 / 进度 / 完成 / 异常一律经信号回主线程刷新控件。
  5. 修复历史遗留缺陷：
     (a) 窗口 geometry 按屏幕可用区（availableGeometry）钳制——尺寸不超过可用区、
         位置不出屏幕，避免上次拖到副屏或超大尺寸导致「打开看不见窗口」；
     (b) ① 页参数区滚轮转发过滤器——悬停在下拉 / 按钮 / 标签等子控件上时，滚轮
         同样能滚动参数区（Tk 版 MouseWheel 不冒泡，逐个后代绑定容易失效）。
  6. 筛选页删除功能跨平台实现（不静默）：
     Windows → SHFileOperationW 移入回收站；macOS → send2trash / Finder 进废纸篓
     （缺失时明确提示 pip install send2trash）；其它 → send2trash 走 freedesktop
     回收站。只读属性、所在位置无回收站（U 盘 / 网络 / 光盘）、被占用等失败原因
     原样上屏，绝不静默 chmod、绝不做不可还原的永久删除提示以外的处理。
  7. 引擎文件 astro_image_filter.py 与 astro_stack.py 一行未改；旧 Tkinter 版
     astro_filter_gui.py / stack_page.py 保留备份不删，与新界面并存互不影响。
  8. 不额外生成占空间的 fit：识别流程全程只在内存里算，不落任何中间 FITS；
     堆栈成品仅按用户勾选写盘（引擎默认另附 1 个 16 位整数 FITS，开关文案已
     据实标注），PNG / CSV 默认不写盘；本工具不产生任何隐藏的中间 fit。

依赖：PySide6、PySide6-Fluent-Widgets（qfluentwidgets）、numpy、opencv-python、
      pillow；删除到废纸篓建议另装 send2trash（macOS / Linux）。
用法：python astro_filter_gui_qt.py

自检用法（供回归验证，正常使用时无需传入）：
    python astro_filter_gui_qt.py --selftest shots  --out-dir <截图目录>
    python astro_filter_gui_qt.py --selftest filter --input <目录> --limit 6 --shot <截图>
    python astro_filter_gui_qt.py --selftest stack  --input <目录> --limit 8
    python astro_filter_gui_qt.py --selftest stack  --input <目录> --limit 12 \
                                  --out-dir <成品目录> --shot <截图> --png-only
    （--shot 留存跑完后的界面截图；--png-only 只写 1 张 PNG、不写 FITS，用于控体积）
"""

import os
import sys
import re
import csv
import json
import time
import traceback
import unicodedata
import subprocess

import numpy as np
import cv2

# 优先使用同目录引擎
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import astro_image_filter as af

try:                              # ② 对齐堆栈页（Qt 版；缺失时不影响筛选识别）
    import stack_page_qt as stack_qt
except Exception:                 # pragma: no cover
    stack_qt = None
    traceback.print_exc()

try:                              # ① 项目库页（v3.0.11 新增；缺失时不影响其它两页）
    import project_lib_qt as project_lib
except Exception:                 # pragma: no cover
    project_lib = None
    traceback.print_exc()

try:                              # ④ 全局设置页（v3.0.76 新增）
    import settings_page_qt
except Exception:                 # pragma: no cover
    settings_page_qt = None
    traceback.print_exc()

try:                              # 数据层（v3.0.77：识别页直接用三档参数 + 微调合成）
    import project_model as pm
except Exception:                 # pragma: no cover
    pm = None
    traceback.print_exc()

from PIL import Image, ImageDraw

from PySide6.QtCore import (Qt, QTimer, QThread, Signal, QEvent, QRect, QRectF,
                            QSize, QPoint, QPointF)
from PySide6.QtGui import (QColor, QGuiApplication, QImage, QPixmap, QPainter,
                           QPalette, QBrush, QPen, QFont, QFontMetricsF)
from PySide6.QtWidgets import (
    QWidget, QVBoxLayout, QHBoxLayout, QGridLayout, QSplitter, QFileDialog,
    QSizePolicy, QComboBox, QLineEdit,
    QPlainTextEdit, QTextEdit, QTableWidgetItem, QHeaderView, QAbstractItemView,
    QScrollArea, QLabel, QMenu, QApplication, QStyledItemDelegate,
    QGraphicsDropShadowEffect, QToolTip,
)
from qfluentwidgets import (
    FluentWindow, NavigationItemPosition, FluentIcon, Theme, setTheme,
    CardWidget, StrongBodyLabel, BodyLabel, CaptionLabel, ComboBox, LineEdit,
    CheckBox,
    PushButton, PrimaryPushButton, SwitchButton, Slider,
    TableWidget, ProgressBar, ScrollArea, ToolTipFilter, ToolTipPosition,
    InfoBar, InfoBarPosition, SegmentedWidget, isDarkTheme, qconfig,
)
from qt_ui_kit import (PBtn, TTBtn, Edit, Lbl, HSlider, accent_text_color,
                       fmt_param_text,
                       apply_splitter_style, make_scroll_theme_aware,
                       make_scroll_area,
                       install_wheel_relay,
                       ask as ask_box, warn as warn_box,
                       err as err_box, info as info_box)
import ui_metrics as M      # v3.0.29：8pt 栅格间距令牌（界面间距的唯一出处）
import applog               # v3.0.70：全项目唯一的日志出口（本文件只做薄调用）

__version__ = "3.1.4"

# ---------------------------------------------------------------- #
# 配置持久化（与 Tkinter 版同名同位置同结构，直接复用已有 config.json）
# ---------------------------------------------------------------- #
CONFIG_SCHEMA = 1
CONFIG_DIRNAME = "AstroImageFilter"
CONFIG_FILENAME = "config.json"


def config_dir():
    """配置目录：按平台定位；环境变量缺失时回退用户主目录下的标准路径"""
    override = os.environ.get("ASTRO_FILTER_CONFIG_DIR")   # 自检用：隔离真实配置
    if override:
        return override
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config")
    if not base:
        base = os.path.expanduser("~")
    return os.path.join(base, CONFIG_DIRNAME)


def config_path():
    return os.path.join(config_dir(), CONFIG_FILENAME)


def load_config():
    """读取配置；文件不存在 / 损坏 / 类型不符时返回 {}（全走默认值）"""
    try:
        with open(config_path(), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(data):
    """原子写入配置（先写 .tmp 再替换）；失败仅记日志，绝不影响识别主流程"""
    try:
        os.makedirs(config_dir(), exist_ok=True)
        path = config_path()
        tmp = path + ".tmp"
        payload = dict(data)
        payload["schema_version"] = CONFIG_SCHEMA
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        _write_error_log("配置写入失败", sys.exc_info())
        return False


def _write_error_log(title, exc_info=None):
    """错误日志：v3.0.70 起**转发给 applog**（本文件不再自己拼路径与格式）。

    历史上这里是一份独立实现（路径、时间戳、traceback 拼接都写死在这），
    与 `astro_stack` / 数据层各自的写法互不相干。现在统一由 `applog.error()`
    负责：写用户目录下的 error.log + 同步到 stderr，失败也不抛异常。
    保留本函数只为不改动十来个既有调用点，签名与行为对外一致。
    """
    return applog.error(title, exc_info)


def parse_geometry(geo):
    """解析 'WxH+X+Y'（支持负坐标）-> (w, h, x, y)；解析失败返回 None"""
    if not isinstance(geo, str):
        return None
    m = re.match(r"^(\d+)x(\d+)", geo.strip())
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    nums = re.findall(r"-?\d+", geo[m.end():])
    if len(nums) >= 2:
        return w, h, int(nums[0]), int(nums[1])
    return w, h, None, None


# ---------------------------------------------------------------- #
# 跨平台删除：移入系统「回收站 / 废纸篓」（可还原），失败原因原样返回
#   Windows → SHFileOperationW(FO_DELETE | FOF_ALLOWUNDO)
#   macOS   → send2trash（NSFileManager → 废纸篓）；缺失时回退 Finder AppleScript
#   其它     → send2trash（Linux 走 freedesktop 回收站）
#   约定：所有删除函数都不抛异常，统一返回 (ok, 失败原因)；不静默改属性、不做永久删除
# ---------------------------------------------------------------- #
TRASH_NAME = {"win32": "回收站", "darwin": "废纸篓"}.get(sys.platform, "回收站")

SHFILE_ERR = {
    0x71: "源与目标是同一个文件", 0x72: "源与目标的映射关系不合法",
    0x73: "源与目标不在同一目录", 0x74: "源目录为根目录", 0x75: "操作被中断",
    0x76: "目标位于源目录树内", 0x78: "拒绝访问（只读 / 被其他程序占用 / 权限不足）",
    0x79: "路径层级过深", 0x7A: "目标多于一个", 0x7C: "文件名无效（含非法字符）",
    0x7D: "目标与源是同一目录树", 0x7E: "目标中的目录与文件重名",
    0x80: "源与目标类型不匹配", 0x81: "文件名过长", 0x85: "文件超过可删除体积上限",
    0x88: "系统内部错误", 0xB7: "安全性错误（权限不足）", 0xB8: "未链接错误（卷不支持）",
    0x402: "文件被其他程序占用（共享冲突）",
}


def path_key(path):
    """路径比较键：realpath 归一 + macOS NFD→NFC + Windows 大小写/分隔符归一"""
    try:
        p = os.path.realpath(path)
    except Exception:
        p = os.path.abspath(path)
    try:
        p = unicodedata.normalize("NFC", p)
    except Exception:
        pass
    return os.path.normcase(p)


def is_readonly(path):
    """只读检查：Windows 看只读属性位，POSIX 看是否可写（失败视为不可判定）"""
    try:
        if sys.platform == "win32":
            import stat as _stat
            return not (os.stat(path).st_mode & _stat.S_IWRITE)
        return not os.access(path, os.W_OK)
    except Exception:
        return False


def trash_target_ok(path, plat=None):
    """目标位置是否支持「可还原删除」，返回 (是否可用, 位置说明)"""
    plat = plat or sys.platform
    if plat == "win32":
        try:
            import ctypes
            drive = os.path.splitdrive(os.path.abspath(path))[0]
            if not drive:
                return False, "UNC 网络路径"
            dtype = ctypes.windll.kernel32.GetDriveTypeW(drive + "\\")
        except Exception:
            return True, ""
        if dtype == 2:
            return False, "可移动磁盘"
        if dtype == 4:
            return False, "网络位置"
        if dtype == 5:
            return False, "光盘"
        if dtype == 6:
            return False, "内存盘"
        return True, ""
    try:
        folder = os.path.dirname(os.path.abspath(path)) or "."
        if not os.access(folder, os.W_OK):
            return False, "所在目录不可写"
    except Exception:
        pass
    return True, ""


def _trash_windows(path):
    """Windows：SHFileOperationW 移入回收站"""
    import ctypes
    from ctypes import wintypes

    class SHFILEOPSTRUCTW(ctypes.Structure):
        _fields_ = [
            ("hwnd", wintypes.HWND), ("wFunc", wintypes.UINT),
            ("pFrom", wintypes.LPCWSTR), ("pTo", wintypes.LPCWSTR),
            ("fFlags", ctypes.c_ushort), ("fAnyOperationsAborted", wintypes.BOOL),
            ("hNameMappings", ctypes.c_void_p), ("lpszProgressTitle", wintypes.LPCWSTR),
        ]

    FO_DELETE = 3
    FOF_SILENT = 0x0004
    FOF_NOCONFIRMATION = 0x0010
    FOF_ALLOWUNDO = 0x0040
    FOF_NOERRORUI = 0x0400

    src = os.path.abspath(path)
    if len(src) >= 260 and not src.startswith("\\\\?\\"):
        src = "\\\\?\\" + src
    op = SHFILEOPSTRUCTW(None, FO_DELETE, src + "\0\0", None,
                         FOF_ALLOWUNDO | FOF_NOCONFIRMATION | FOF_SILENT | FOF_NOERRORUI,
                         False, None, None)
    res = ctypes.windll.shell32.SHFileOperationW(ctypes.byref(op))
    if res == 0 and not op.fAnyOperationsAborted:
        return True, ""
    if op.fAnyOperationsAborted:
        return False, "操作被中断（可能已移入回收站，请确认后再试）"
    return False, "系统回收站接口返回 0x%X —— %s" % (res, SHFILE_ERR.get(res, "未知错误码"))


def _trash_macos(path):
    """macOS：send2trash → 废纸篓；未安装时回退 Finder(osascript)"""
    try:
        from send2trash import send2trash as _s2t
    except Exception:
        _s2t = None
    if _s2t is not None:
        try:
            _s2t(path)
            return True, ""
        except Exception as e:
            return False, "移入废纸篓失败：%s" % e
    try:
        esc = path.replace("\\", "\\\\").replace('"', '\\"')
        script = 'tell application "Finder" to delete (POSIX file "%s" as alias)' % esc
        r = subprocess.run(["osascript", "-e", script],
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=30)
        if r.returncode == 0:
            return True, ""
        err = (r.stderr or b"").decode("utf-8", "replace").strip().splitlines()
        return False, "Finder 删除失败：%s" % (err[-1] if err else "退出码 %d" % r.returncode)
    except Exception as e:
        return False, "无法调用废纸篓（建议执行 pip install send2trash 后重试）：%s" % e


def _trash_generic(path):
    """其它平台：send2trash（Linux 为 freedesktop 回收站）"""
    try:
        from send2trash import send2trash as _s2t
    except Exception:
        return False, "当前系统未安装 send2trash，无法移入回收站（pip install send2trash）"
    try:
        _s2t(path)
        return True, ""
    except Exception as e:
        return False, "移入回收站失败：%s" % e


def send_to_trash(path, plat=None):
    """把单个文件移入回收站 / 废纸篓。返回 (ok, 失败原因)，不抛异常。"""
    plat = plat or sys.platform
    base = os.path.basename(path)
    if not os.path.lexists(path):
        return False, "文件不存在（可能已被外部移动或删除）"
    if os.path.isdir(path):
        return False, "是目录，本工具只删除图片文件"
    if not os.path.isfile(path):
        return False, "不是普通文件（软链接 / 特殊文件），已跳过"
    if plat == "darwin" and base.startswith("."):
        return False, "macOS 隐藏文件（. 或 ._ 开头），已跳过"
    try:
        if plat == "win32":
            ok, why = _trash_windows(path)
        elif plat == "darwin":
            ok, why = _trash_macos(path)
        else:
            ok, why = _trash_generic(path)
    except Exception as e:
        _write_error_log("删除失败", sys.exc_info())
        return False, "调用系统接口异常：%s" % e
    if not ok and is_readonly(path):
        why += "；该文件为只读属性，本工具不会自动改属性，请去除只读后重试"
    return ok, why


# ---------------------------------------------------------------- #
# 识别参数分组（判据开关 + 参数行；与 Tkinter 版逐项一致）
# ---------------------------------------------------------------- #
# v3.0.77：识别页不再自带一套值，而是走「全局档位 + 本页微调」（合成见
# project_model.screen_params_merged / filter_params_for_screen）。下面是配套的两件
# 小事：需要整数形态的字段名单，以及「识别页判据名 → 三档参数表键名」的换算。

INT_PARAM_KEYS = ("min_stars", "min_star_area", "max_star_area",
                  "trail_downsample", "trail_votes", "trail_max_gap")


def _preset_key_of(judge):
    """识别页的判据名 → 三档参数表里的键名。

    两者只差一对历史别名：识别页的「拉线检出 / 轨迹检出」在参数表里就叫
    elong / trail（不带 enable_ 前缀），另外五个都是 enable_ + 判据名。
    """
    eng = "enable_" + str(judge)
    if pm is not None and eng in pm.SCREEN_PARAM_KEYS:
        return eng
    return str(judge)


PARAM_GROUPS = [
    ("星点检测", [
        dict(judge="min_stars", switch=True, pkey="min_stars",
             label="最少星点数量", default=30),
        dict(judge="fwhm_min", switch=True, pkey="fwhm_min",
             label="FWHM 下限 (px)", default=1.5),
        dict(judge="fwhm_max", switch=True, pkey="fwhm_max",
             label="FWHM 上限 (px)", default=6.0),
        dict(pkey="star_sigma", label="检出灵敏度 (σ)", default=5.0),
        dict(pkey="star_percentile", label="背景百分位", default=99.0),
        dict(pkey="min_star_area", label="最小面积", default=6),
        dict(pkey="max_star_area", label="最大面积", default=2000),
    ]),
    ("曝光与拉线", [
        dict(pkey="sat_level", label="饱和判定线", default=0.95),
        dict(judge="sat", switch=True, pkey="max_sat_ratio",
             label="过曝占比上限", default=0.0005),
        dict(pkey="elongated_ratio", label="拉线形状比", default=2.2),
        dict(pkey="small_elongated_ratio", label="小星点拉线形状比", default=1.6),
        dict(judge="elong", switch=True, pkey="max_elongated_ratio",
             label="拉线占比上限", default=0.05),
    ]),
    ("轨迹与天光", [
        dict(judge="trail", switch=True, label="轨迹检出（卫星/流星/飞机线）"),
        dict(judge="trail", pkey="trail_pix_sigma", label="轨迹选点阈值 (σ)", default=2.5),
        dict(judge="trail", pkey="trail_min_line_frac",
             label="轨迹最短长度(对角比)", default=0.35),
        dict(judge="trail", pkey="trail_sig_frac", label="轨迹显著占比下限", default=0.50),
        dict(judge="trail", pkey="trail_sig_mean", label="轨迹沿线均值(σ)", default=1.2),
        dict(judge="trail", pkey="trail_downsample", label="轨迹降采样倍数", default=2),
        dict(judge="trail", pkey="trail_votes", label="轨迹 Hough 票数", default=100),
        dict(judge="trail", pkey="trail_max_gap", label="轨迹最大断裂 (px)", default=60),
        dict(judge="sky", switch=True, pkey="max_sky_bg", label="背景天光上限", default=0.30),
    ]),
]

WORKER_VALUES = ("自动", "1", "2", "3", "4", "6", "8", "12")
TABLE_COLS = ("file", "verdict", "n_stars", "fwhm", "elong", "sat",
              "satellite", "airplane", "sky", "issues")
HEADERS = {"file": "文件", "verdict": "判定", "n_stars": "星点数", "fwhm": "FWHM",
           "elong": "拉线数", "sat": "过曝%", "satellite": "卫星", "airplane": "飞机",
           "sky": "天光", "issues": "原因"}


def col_widths():
    return {"file": 300, "issues": 220, "verdict": 60, "n_stars": 70, "fwhm": 76,
            "elong": 70, "sat": 70, "satellite": 58, "airplane": 58, "sky": 58}


# ====================================================================== #
# 判定徽章配色（v3.0.9）
#   行底一律中性深灰（与 Fluent 深色同系），把视觉重心全部让给 BAD：
#   BAD = 全表唯一的「实心红块 + 白字」，OK / ERROR 只描边不铺底。
#   色值取自 Fluent 官方语义色 common/color.py FluentSystemColor 的深色档
#   （成功 #6ccb5f / 危险 #ff99a4 / 实心危险 #c42b1c），与整体风格同源。
# ====================================================================== #
BADGE_BAD_BG = "#c42b1c"     # BAD 徽章实心底（与行底对比度 2.36）
BADGE_BAD_TX = "#ffffff"     # 徽章白字（对比度 5.66）
BADGE_OK_TX = "#6ccb5f"      # OK 描边 + 文字同色（对比度 6.60）
BADGE_ERR_TX = "#b0b0b0"
BADGE_ERR_BD = "#8a8a8a"
BAD_ROW_TX = "#ff99a4"       # BAD 行文件名文字色，便于横向扫视定位废帧
ZEBRA_ODD = ("#2b2b2b", "#ffffff")    # (深色, 浅色) 斑马纹 —— 去掉旧版深蓝调
ZEBRA_EVEN = ("#2f2f2f", "#f5f7fb")
TEXT_NORMAL = ("#d5d5d5", "#1b1b1b")


def verdict_tint(kind):
    """判定 → (徽章底色, 文字色, 描边色)。底色为 None 表示只描边、不铺底。"""
    k = str(kind or "").strip().upper()
    if k == "OK":
        return (None, BADGE_OK_TX, BADGE_OK_TX)
    if k == "BAD":
        return (BADGE_BAD_BG, BADGE_BAD_TX, None)
    if k == "ERROR":
        return (None, BADGE_ERR_TX, BADGE_ERR_BD)
    return (None, TEXT_NORMAL[0] if isDarkTheme() else TEXT_NORMAL[1], None)


class VerdictDelegate(QStyledItemDelegate):
    """判定列徽章：BAD 实心红块 + 白字加粗，OK / ERROR 描边 + 同色字。

    v3.0.9：旧实现只给判定格 setBackground，BAD 底色与深蓝斑马纹的对比度仅
    1.13，且其余 9 列不染色，横向扫视时几乎看不出废帧；而斑马纹沿用的是 Tk
    老版的深蓝色板（#13233c / #182c49），放在 Fluent 中性深灰界面里发蓝、不搭。
    改为中性行底 + 徽章后，BAD 的块面对比度 2.36（约 2 倍），配色也与主题同源。
    """

    def paint(self, painter, option, index):
        txt = str(index.data(Qt.DisplayRole) or "").strip().upper()
        bg, fg, border = verdict_tint(txt)
        r = option.rect
        bw = max(24, min(46, r.width() - 8))
        bh = max(14, min(20, r.height() - 8))
        rect = QRect(r.left() + (r.width() - bw) // 2,
                     r.top() + (r.height() - bh) // 2, bw, bh)
        p = painter
        p.save()
        p.setRenderHint(QPainter.Antialiasing, True)
        if bg:
            p.setPen(Qt.NoPen)
            p.setBrush(QColor(bg))
            p.drawRoundedRect(rect, bh / 2.0, bh / 2.0)
        elif border:
            p.setBrush(Qt.NoBrush)
            p.setPen(QPen(QColor(border), 1))
            p.drawRoundedRect(rect, bh / 2.0, bh / 2.0)
        f = QFont(option.font)
        f.setBold(bool(bg))          # 只有实心徽章（BAD）加粗
        p.setFont(f)
        p.setPen(QColor(fg))
        p.drawText(rect, Qt.AlignCenter, txt)
        p.restore()

    def sizeHint(self, option, index):
        return QSize(46, 26)


# ====================================================================== #
# 滚轮转发过滤器（修复「滚轮绑在子控件上失效」）
# ====================================================================== #
# ====================================================================== #
# 预览画布
# ====================================================================== #
if stack_qt is not None:
    PvView = stack_qt.PvView
else:                                        # 兜底：极简预览（仅显示图片）
    class PvView(QWidget):                   # pragma: no cover
        def __init__(self, parent=None):
            super().__init__(parent)
            self._pix = None
            self.hint = ""
            self._zoom = 1.0

        def set_pil(self, pil, reset_view=False):
            try:
                img = pil.convert("RGB")
                data = img.tobytes("raw", "RGB")
                qimg = QImage(data, img.width, img.height, img.width * 3,
                              QImage.Format_RGB888)
                self._pix = QPixmap.fromImage(qimg.copy())
            except Exception:
                self._pix = None
            self.update()

        def clear(self, hint=None):
            self._pix = None
            if hint is not None:
                self.hint = hint
            self.update()

        def has_image(self):
            return self._pix is not None

        @property                    # v3.0.75：与 stack_page_qt.PvView 同形（属性）
        def zoom(self):
            return self._zoom

        def zoom_by(self, ratio):
            self._zoom = max(0.05, min(12.0, self._zoom * ratio))
            self.update()

        def fit(self):
            self._zoom = 1.0
            self.update()

        def paintEvent(self, _ev):
            p = QPainter(self)
            if self._pix is None:
                p.setPen(QColor(accent_text_color()))   # v3.0.1：随主题取色
                p.drawText(self.rect(), Qt.AlignCenter | Qt.TextWordWrap, self.hint)
                return
            base = min(max(80, self.width() - 12) / self._pix.width(),
                       max(80, self.height() - 12) / self._pix.height())
            nw = max(1, int(self._pix.width() * base * self._zoom))
            nh = max(1, int(self._pix.height() * base * self._zoom))
            p.drawPixmap((self.width() - nw) // 2, (self.height() - nh) // 2, nw, nh, self._pix)


# ====================================================================== #
# 工作线程
# ====================================================================== #
class BatchWorker(QThread):
    """识别工作线程：引擎 analyze_batch 在工作线程跑，行/进度经信号回主线程。"""

    sig_row = Signal(int, object, int)
    sig_done = Signal(int, int, int, int, bool, int)
    sig_error = Signal(str, str)

    def __init__(self, files, params, workers, reserved, stop_fn, pause_fn, parent=None):
        super().__init__(parent)
        self._files = files
        self._params = params
        self._workers = workers
        self._reserved = reserved
        self._stop_fn = stop_fn
        self._pause_fn = pause_fn

    def run(self):
        n_ok = n_bad = n_err = 0
        stopped = False
        used = 0
        total_so_far = 0

        def on_row(idx, row, total):
            self.sig_row.emit(int(idx), row, int(total or 0))

        try:
            _rows, n_ok, n_bad, n_err, stopped, used = af.analyze_batch(
                self._files, self._params, workers=self._workers, use_parallel=True,
                reserved_cores=self._reserved, on_row=on_row,
                should_stop=self._stop_fn, should_pause=self._pause_fn)
        except Exception as e:
            _write_error_log("批量分析失败", sys.exc_info())
            self.sig_error.emit("%s: %s" % (type(e).__name__, e), traceback.format_exc())
            self.sig_done.emit(0, 0, 1, 0, True, 0)
            return
        self.sig_done.emit(n_ok, n_bad, n_err, total_so_far, bool(stopped), int(used or 0))


class PreviewWorker(QThread):
    """单帧预览工作线程：读图 + 灰度拉伸 + 星点标记（绿/红圈），结果经信号回传。"""

    sig_ok = Signal(object, object, object, object, str, str, str)
    sig_fail = Signal(str, str)

    def __init__(self, row, params, marks, parent=None):
        super().__init__(parent)
        self._row = row
        self._params = params
        self._marks = marks

    def _is_elong(self, star):
        """复用引擎的拉线判据（小/大星点分开判定 + 双星粘连排除）"""
        try:
            return bool(af._is_elongated(star, self._params))
        except Exception:
            aspect = float(star.get("aspect", 1.0))
            thr = (self._params or {}).get("elongated_ratio", 2.2)
            return aspect >= float(thr)

    @staticmethod
    def _stretch_u8(chan, lo_pct=2.0, hi_pct=98.0, fallback=None):
        """单通道百分位拉伸到 0~255（与黑白预览同一口径）。

        fallback=(lo, hi) 是该通道自身没有动态范围时的兜底（纯色 / 死区通道）。
        少了这层兜底，hi<=lo 会走 max(hi-lo, 1e-6) 把整个通道压成全黑——
        纯色测试图上表现为「明明是红图却显示成黑图」。
        """
        lo, hi = np.percentile(chan, lo_pct), np.percentile(chan, hi_pct)
        if (not np.isfinite(lo)) or (not np.isfinite(hi)) or hi <= lo:
            if fallback is not None:
                lo, hi = fallback
        d = np.clip((np.asarray(chan, np.float32) - lo) / max(float(hi - lo), 1e-6), 0, 1)
        return (d * 255.0 + 0.5).astype(np.uint8)

    def _color_bgr(self, path):
        """取彩色显示用的 BGR uint8 数组（v3.0.8）。

        FITS 走堆栈引擎的 read_frame_hwc()：单通道 Bayer 帧按 BAYERPAT 去马赛克、
        彩色立方按 (3,H,W) 归一，与最终成品用同一套映射表，预览颜色与成品一致。
        其它格式（JPG / PNG / TIF）直接 cv2 读彩色，避免走引擎通道序被当成 RGB
        而红蓝互换。返回 (bgr, 备注)：拿不到彩色时 bgr=None、备注写原因。
        """
        ast = getattr(stack_qt, "ast", None) if stack_qt is not None else None
        ext = os.path.splitext(path)[1].lower()
        if ext in (".fits", ".fit", ".fts"):
            if ast is None:
                return None, "堆栈引擎不可用，仅黑白"
            try:
                hwc, _layout = ast.read_frame_hwc(path, dict(ast.DEFAULTS))
            except Exception as exc:
                return None, "彩色读取失败（%s），仅黑白" % type(exc).__name__
            if hwc is None or getattr(hwc, "ndim", 2) != 3 or hwc.shape[2] < 3:
                return None, "该文件无彩色信息（灰度相机 / 无 BAYERPAT）"
            rgb = np.asarray(hwc[:, :, :3], np.float32)
            fb = (float(np.percentile(rgb, 2)), float(np.percentile(rgb, 98)))
            out = np.empty(rgb.shape[:2] + (3,), np.uint8)
            for c in range(3):
                out[:, :, c] = self._stretch_u8(rgb[:, :, c], fallback=fb)
            return np.ascontiguousarray(out[:, :, ::-1]), ""
        img = cv2.imread(path, cv2.IMREAD_COLOR)
        if img is None or getattr(img, "ndim", 2) != 3 or img.shape[2] < 3:
            return None, "该文件无彩色信息，按黑白显示"
        fb = (float(np.percentile(img, 2)), float(np.percentile(img, 98)))
        out = np.empty(img.shape[:2] + (3,), np.uint8)
        for c in range(3):
            out[:, :, c] = self._stretch_u8(img[:, :, c], fallback=fb)
        return np.ascontiguousarray(out), ""

    @staticmethod
    def _bgr_to_pil(bgr):
        return Image.fromarray(cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB))

    def run(self):
        row = self._row
        path = row.get("path") or ""
        try:
            gray = af.load_image(path)
        except Exception as e:
            self.sig_fail.emit("预览失败: %s" % e, path)
            return
        if gray is None:
            self.sig_fail.emit("无法读取图像", path)
            return
        try:
            h, w = gray.shape
            stars = []
            n_elong = 0
            if self._marks and self._params:
                gray_u8 = np.clip(gray * 255.0, 0, 255).astype(np.uint8)
                scale = 4
                small = cv2.resize(gray_u8, (max(2, w // scale), max(2, h // scale)),
                                   interpolation=cv2.INTER_AREA)
                small_bg = cv2.medianBlur(small, 31)
                bg_u8 = cv2.resize(small_bg, (w, h), interpolation=cv2.INTER_LINEAR)
                bg = bg_u8.astype(np.float32) / 255.0
                sub = gray - bg
                try:
                    stars = af.detect_stars(sub, self._params) or []
                except Exception:
                    stars = []
                for s in stars:
                    if self._is_elong(s):
                        n_elong += 1

            lo, hi = np.percentile(gray, 2), np.percentile(gray, 98)
            disp = np.clip((gray - lo) / max(hi - lo, 1e-6), 0, 1)
            mono_bgr = cv2.cvtColor((disp * 255).astype(np.uint8),
                                    cv2.COLOR_GRAY2BGR)
            color_bgr, color_note = self._color_bgr(path)

            def _mark(bgr):
                out = bgr.copy()
                for s in stars:
                    cx, cy = int(s.get("cx", 0)), int(s.get("cy", 0))
                    r = max(6, int(float(s.get("fwhm", 3.0)) * 1.5))
                    color = (0, 0, 255) if self._is_elong(s) else (0, 255, 0)   # BGR
                    cv2.circle(out, (cx, cy), r, color, 2)
                    cv2.circle(out, (cx, cy), 1, color, -1)
                return out

            plain_mono = self._bgr_to_pil(mono_bgr)
            marked_mono = self._bgr_to_pil(_mark(mono_bgr))
            if color_bgr is not None:
                plain_color = self._bgr_to_pil(color_bgr)
                marked_color = self._bgr_to_pil(_mark(color_bgr))
            else:
                plain_color = marked_color = None

            info = ("%s ｜ 判定=%s ｜ 星点 %d（拉线 %d） ｜ 尺寸 %d×%d%s"
                    % (os.path.basename(path), row.get("verdict", "-"),
                       len(stars), n_elong, w, h,
                       (" ｜ " + color_note) if color_note else " ｜ 彩色可用"))
            self.sig_ok.emit(plain_mono, marked_mono, plain_color, marked_color,
                             info, path, "")
        except Exception as e:
            self.sig_fail.emit("预览渲染失败: %s" % e, path)


# ====================================================================== #
# ① 筛选识别页
# ====================================================================== #
class FilterPageQt(QWidget):
    """① 筛选识别页（Qt / Fluent 版，v3.0.0）。"""

    def __init__(self, app, parent=None):
        super().__init__(parent)
        self.app = app
        self.rows = []
        self.files = []
        self.running = False
        self.paused = False
        self.stop_requested = False
        self._workers = None
        self._reserved = 1
        self._t0 = None
        self._worker = None
        self._pv_worker = None
        self._runlog = None          # v3.0.70：本次筛选的运行流水（见 applog）
        self._preview_path = None
        self._preview_plain = None
        self._preview_marked = None
        self._preview_info = ""
        # v3.0.8：彩色预览（同一帧缓存黑白 / 彩色两份，切换不重读盘）
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._color_mode = False     # False=黑白（默认，与历史行为一致）
        self._sort_col = None
        self._sort_rev = False
        self._test_limit = 0        # 自检用：>0 时只取前 N 个文件（正常使用恒为 0）
        self._param_groups = PARAM_GROUPS
        self.params_vars = {}
        self.judge_switches = {}
        self._group_rows = {}
        self._accent_labels = []    # v3.0.1：随主题取色的强调色标题
        # v3.0.77：识别页直接调用全局三档参数 —— 页面上的值 = 该档全局值 + 本页微调。
        self._screen_level = "balanced"   # 首次打开默认「适中」，之后记住上次选的
        self._screen_overlay = {}         # 只放「与该档全局值不同」的项（含 enable_*）
        self._row_by_key = {}             # 参数表键名 → (行控件, 标签)，画微调标记用
        self._specs = (dict((s[0], s) for s in pm.SCREEN_PARAM_SPECS)
                       if pm is not None else {})
        self._filling = False             # 回填期间置位：别让 textChanged 白刷标记
        self._build()

    # ------------------------------------------------------------------ #
    # 布局
    # ------------------------------------------------------------------ #
    def _build(self):
        root = QVBoxLayout(self)
        # v3.0.29 8pt 栅格：PAD_PAGE(16,8,16,8) + FRAME_GAP(8)
        root.setContentsMargins(*M.PAD_PAGE)
        root.setSpacing(M.FRAME_GAP)

        split = QSplitter(Qt.Horizontal)
        root.addWidget(split, 1)

        # ================= 左栏：参数区（滚动）+ 运行区（钉底） ================= #
        left = QWidget()
        lv = QVBoxLayout(left)
        lv.setContentsMargins(0, 0, 0, 0)
        lv.setSpacing(M.SECTION_GAP)

        self.scroll = make_scroll_area()          # v3.0.67：统一滚动框入口
        self.scroll.setWidgetResizable(True)
        holder = QWidget()
        hv = QVBoxLayout(holder)
        # 右留 16：给 Fluent 滚动条留位（原 8 会把卡片压到条底下）
        hv.setContentsMargins(M.GAP_XS, M.GAP_XS, M.GAP_LG, M.GAP_XS)
        hv.setSpacing(M.CARD_GAP)   # 16：参数卡之间 = 卡片间距，同级
        self.scroll.setWidget(holder)
        make_scroll_theme_aware(self.scroll)   # v3.0.1：参数区底色随主题
        lv.addWidget(self.scroll, 1)

        self._build_task_card(hv)
        self._build_params_card(hv)
        self._build_legend_card(hv)
        hv.addStretch(1)

        runbar = CardWidget()
        rv = QVBoxLayout(runbar)
        rv.setContentsMargins(*M.PAD_CARD)
        rv.setSpacing(M.GAP_SM)   # 8：三个按钮 + 进度条 + 状态行，平级并列
        self.btn_run = PBtn("开始识别", FluentIcon.PLAY, primary=True)
        self.btn_run.clicked.connect(self.start_batch)
        self.btn_pause = PBtn("暂停识别", FluentIcon.PAUSE)
        self.btn_pause.clicked.connect(self.toggle_pause)
        self.btn_pause.setEnabled(False)
        self.btn_stop = PBtn("停止识别", FluentIcon.CANCEL)
        self.btn_stop.clicked.connect(self.request_stop)
        self.btn_stop.setEnabled(False)
        rv.addWidget(self.btn_run)
        rv.addWidget(self.btn_pause)
        rv.addWidget(self.btn_stop)
        self.progress = ProgressBar()
        self.progress.setRange(0, 1)
        self.progress.setValue(0)
        rv.addWidget(self.progress)
        self.status_lb = Lbl(CaptionLabel, "就绪")
        self.status_lb.setWordWrap(True)
        rv.addWidget(self.status_lb)
        lv.addWidget(runbar, 0)

        split.addWidget(left)

        # ================= 中部：结果表格 ================= #
        table_card = CardWidget()
        tv = QVBoxLayout(table_card)
        tv.setContentsMargins(*M.PAD_CARD)
        tv.setSpacing(M.GAP_SM)
        thead = QHBoxLayout()
        thead.addWidget(Lbl(StrongBodyLabel, "识别结果（单击行预览 / 双击改判定）"))
        thead.addStretch(1)
        self.btn_export = PBtn("导出 CSV", FluentIcon.SAVE)
        self.btn_export.clicked.connect(self.export_csv)
        self.btn_export.setEnabled(False)
        thead.addWidget(self.btn_export, 0)
        self.btn_delete = PBtn("删除选中", FluentIcon.DELETE)
        self.btn_delete.clicked.connect(self.delete_selected_images)
        thead.addWidget(self.btn_delete, 0)
        tv.addLayout(thead)

        self.stat_lb = Lbl(CaptionLabel, "进度 0/0 ｜ 已用 0.0s ｜ 单帧均 - ｜ 预计剩余 -")
        tv.addWidget(self.stat_lb)

        self.table = TableWidget()
        self.table.setColumnCount(len(TABLE_COLS))
        self.table.setHorizontalHeaderLabels([HEADERS[c] for c in TABLE_COLS])
        self.table.setSelectionBehavior(QAbstractItemView.SelectRows)
        self.table.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.table.setEditTriggers(QAbstractItemView.NoEditTriggers)
        self.table.verticalHeader().setVisible(False)
        self.table.setWordWrap(False)
        # v3.0.9：判定列改用徽章绘制（BAD 实心红块，OK / ERROR 描边）
        self.table.setItemDelegateForColumn(1, VerdictDelegate(self.table))
        hh = self.table.horizontalHeader()
        wds = col_widths()
        for i, c in enumerate(TABLE_COLS):
            if c == "issues":
                hh.setSectionResizeMode(i, QHeaderView.Stretch)
            else:
                hh.setSectionResizeMode(i, QHeaderView.Interactive)
                self.table.setColumnWidth(i, wds[c])
            self.table.horizontalHeaderItem(i).setText(HEADERS[c])
        hh.sectionClicked.connect(self._on_header_clicked)
        self.table.itemSelectionChanged.connect(self.on_select)
        self.table.cellDoubleClicked.connect(lambda _r, _c: self.on_double_click())
        self.table.setContextMenuPolicy(Qt.CustomContextMenu)
        self.table.customContextMenuRequested.connect(self._show_table_menu)
        self._menu = QMenu(self)
        act_del = self._menu.addAction("删除选中的图片（移入%s）" % TRASH_NAME)
        act_del.triggered.connect(self.delete_selected_images)
        tv.addWidget(self.table, 1)
        split.addWidget(table_card)

        # ================= 右栏：单帧预览 ================= #
        pv_card = CardWidget()
        pvv = QVBoxLayout(pv_card)
        pvv.setContentsMargins(*M.PAD_CARD)
        pvv.setSpacing(M.GAP_SM)
        ph = QHBoxLayout()
        ph.addWidget(Lbl(StrongBodyLabel, "单帧预览"))
        ph.addStretch(1)
        self.btn_zoom_out = PBtn("－ 缩小")
        self.btn_zoom_out.clicked.connect(lambda: self.zoom_preview(0.8))
        self.btn_zoom_in = PBtn("＋ 放大")
        self.btn_zoom_in.clicked.connect(lambda: self.zoom_preview(1.25))
        self.btn_fit = PBtn("适应窗口")
        self.btn_fit.clicked.connect(self.fit_preview)
        # v3.0.8：彩色 / 黑白显示切换（按钮文案＝当前模式，无彩色信息时置灰）
        ph.addWidget(Lbl(CaptionLabel, "色彩"), 0)
        self.btn_color = PBtn("黑白")
        self.btn_color.setEnabled(False)
        self.btn_color.clicked.connect(self.toggle_color_mode)
        ph.addWidget(self.btn_color, 0)
        self.marks_sw = SwitchButton()
        self.marks_sw.setOnText("显示标记")
        self.marks_sw.setOffText("显示标记")
        self.marks_sw.setChecked(True)
        self.marks_sw.checkedChanged.connect(lambda _b: self.toggle_marks())
        self.zoom_lb = Lbl(CaptionLabel, "100%")
        self.zoom_lb.setMinimumWidth(48)
        self.zoom_lb.setAlignment(Qt.AlignCenter)
        for w in (self.btn_zoom_out, self.btn_zoom_in, self.btn_fit, self.marks_sw,
                  self.zoom_lb):
            ph.addWidget(w, 0)
        pvv.addLayout(ph)
        self.view = PvView()
        self.view.setMinimumHeight(220)
        self.view.clear("点击左侧表格行，查看该帧星点检测结果")
        pvv.addWidget(self.view, 1)
        self.pv_info = Lbl(CaptionLabel, "")
        self.pv_info.setWordWrap(True)
        pvv.addWidget(self.pv_info)
        split.addWidget(pv_card)
        split.setSizes([420, 560, 620])

        self._splitter = split
        apply_splitter_style(self._splitter)   # v3.0.1：分栏手柄配色随主题
        self._relay = install_wheel_relay(self.scroll)

        # 运行中刷新统计条
        self._stat_timer = QTimer(self)
        self._stat_timer.setInterval(500)
        self._stat_timer.timeout.connect(self._tick_stat)

        self._sync_marks_state()

    # ---- 主题相关刷新（v3.0.1） ---- #
    def refresh_theme_colors(self):
        """主题切换后刷新页面内「随主题取色」的样式（强调色标题 / 分栏手柄 / 预览）。"""
        css = "color:%s;" % accent_text_color()
        for lb in getattr(self, "_accent_labels", []):
            try:
                lb.setStyleSheet(css)
            except Exception:
                pass
        apply_splitter_style(getattr(self, "_splitter", None))
        try:
            self.view.update()
        except Exception:
            pass

    def _card(self, parent, title):
        """参数卡容器：PAD_CARD 内边距 + ROW_GAP 行距。
        v3.0.29：行距取 ROW_GAP(4)，与行高 28 合起来节距 32 = 8×4；
        参数行数量最多（识别参数 30+ 行），节距对齐栅格的效果在这里最明显。
        """
        card = CardWidget()
        v = QVBoxLayout(card)
        v.setContentsMargins(*M.PAD_CARD)
        v.setSpacing(M.ROW_GAP)
        v.addWidget(Lbl(StrongBodyLabel, title))
        parent.addWidget(card)
        return v

    # ---- 任务设置 ---- #
    def _build_task_card(self, parent):
        v = self._card(parent, "任务设置")
        v.addWidget(Lbl(BodyLabel, "输入目录 / 文件"))
        row = QHBoxLayout()
        self.input_edit = Edit()
        self.input_edit.setPlaceholderText("选择亮场目录，或单张图片")
        self.input_edit.textChanged.connect(lambda _t: self.on_input_changed())
        row.addWidget(self.input_edit, 1)
        self.btn_browse = PBtn("浏览")
        self.btn_browse.clicked.connect(self.browse_input)
        row.addWidget(self.btn_browse, 0)
        v.addLayout(row)

        row2 = QHBoxLayout()
        row2.addWidget(Lbl(BodyLabel, "并行进程"))
        self.worker_box = ComboBox()
        self.worker_box.addItems(list(WORKER_VALUES))
        self.worker_box.setCurrentText("自动")
        self.worker_box.setMinimumWidth(110)
        row2.addWidget(self.worker_box, 0)
        row2.addStretch(1)
        v.addLayout(row2)

        self.skip_stack_sw = SwitchButton()
        self.skip_stack_sw.setOnText("跳过堆栈成品（stack_ 前缀）")
        self.skip_stack_sw.setOffText("跳过堆栈成品（stack_ 前缀）")
        self.skip_stack_sw.setChecked(True)
        v.addWidget(self.skip_stack_sw)

        # v3.0.77：「恢复默认参数」按钮搬到识别参数卡顶部、与「预设档位」下拉放在
        # 一起（还原的对象就是那一档的全局值），不再单独挂在任务设置里。

    # ---- 识别参数 ---- #
    def _build_params_card(self, parent):
        v = self._card(parent, "识别参数（开关可启停判据）")
        self._build_level_head(v)
        for grp_name, spec_rows in self._param_groups:
            glb = Lbl(StrongBodyLabel, grp_name)
            glb.setStyleSheet("color:%s;" % accent_text_color())
            self._accent_labels.append(glb)
            v.addWidget(glb)
            self._group_rows[grp_name] = []
            for spec in spec_rows:
                judge = spec.get("judge")
                is_switch_row = bool(spec.get("switch"))
                fr = QWidget()
                fl = QHBoxLayout(fr)
                # 垂直 0：行距完全由外层 v.setSpacing(ROW_GAP=4) 给出，
                # 否则「margin 2 + spacing 6」两处相加，节奏就算不清了
                fl.setContentsMargins(M.GAP_XS, 0, M.GAP_XS, 0)
                fl.setSpacing(M.INLINE_GAP)
                sw = None
                if is_switch_row:
                    sw = SwitchButton()
                    sw.setChecked(True)
                    sw.checkedChanged.connect(lambda _b: self._on_judge_toggled())
                    self.judge_switches[judge] = sw
                    fl.addWidget(sw, 0)
                else:
                    fl.addSpacing(M.GAP_3X + M.GAP_LG if judge else M.GAP_SM)
                lbl = Lbl(BodyLabel, spec["label"])
                lbl.setMinimumWidth(150)
                fl.addWidget(lbl, 0)
                ent = None
                if spec.get("pkey"):
                    pk = spec["pkey"]
                    blank_ok = pm is not None and pk in pm.SCREEN_BLANK_KEYS
                    # v3.0.77：初值留空、由 _reload_from_level() 按档位回填；数据层
                    # 缺失（pm=None）时退回出厂默认，保持老行为。
                    var = Edit("" if pm is not None else str(spec["default"]))
                    var.setMaximumWidth(96)
                    if blank_ok:
                        var.setPlaceholderText("留空＝不判")
                    var.textChanged.connect(lambda _t: self._on_param_edited())
                    fl.addWidget(var, 0)
                    self.params_vars[pk] = var
                    ent = var
                fl.addStretch(1)
                fr._judge_key = judge
                fr._switch_row = is_switch_row
                fr._entry_widget = ent
                fr._label_widget = lbl
                fr._switch = sw
                v.addWidget(fr)
                self._group_rows[grp_name].append(fr)
                if judge:                       # 参数表键名（elong/trail 不带前缀）
                    self._row_by_key[_preset_key_of(judge)] = (fr, lbl)
                if spec.get("pkey"):
                    self._row_by_key[spec["pkey"]] = (fr, lbl)
            if grp_name == "曝光与拉线":
                note = Lbl(CaptionLabel, "拉线形状比：1=正圆，>1 即拉线，数值越大要求拉线越明显")
                note.setWordWrap(True)
                v.addWidget(note)
        self._reload_from_level()
        self._apply_fold()
        self._sync_marks_state()

    # ---- v3.0.77：预设档位 + 微调 ---- #
    def _build_level_head(self, v):
        """识别参数卡顶部：「预设档位」下拉 + 微调摘要 + 还原 + 「一并存回全局」勾选。

        页面上的值 = 「该档全局值」+ 本页微调（三层里的后两层，合成见
        project_model.screen_params_merged）。选档即整片回填；手改过的行标签前带
        • 标记，点「还原为本档」清掉全部微调。改动**默认只作用于本次识别**，
        不碰全局；只有勾了下面那个复选框才会在开始识别时写回该档。
        """
        if pm is None:              # 数据层缺失：退回老行为（页面自己一套值）
            return
        row = QHBoxLayout()
        row.addWidget(Lbl(BodyLabel, "预设档位"))
        self.level_box = ComboBox()
        self.level_box.addItems([pm.SCREEN_LEVELS[k] for k in pm.SCREEN_LEVELS])
        self.level_box.setMinimumWidth(96)
        self.level_box.currentIndexChanged.connect(lambda _i: self._on_level_changed())
        row.addWidget(self.level_box, 0)
        self.btn_restore = PBtn("还原为本档")
        self.btn_restore.setToolTip("清掉本页的全部微调，参数回到该档的全局值")
        self.btn_restore.clicked.connect(self._restore_level)
        row.addWidget(self.btn_restore, 0)
        self.level_note = Lbl(CaptionLabel, "")
        row.addWidget(self.level_note, 1)
        v.addLayout(row)

        self.wb_sw = CheckBox("开始识别时，把本次微调一并保存到全局该档")
        self.wb_sw.setToolTip(
            "默认不勾：微调只作用于本次识别，全局参数与「一键执行」都不受影响。\n"
            "勾选后，开始识别时会把带 • 的项写进全局设置里对应的那一档 ——\n"
            "⚠️ 所有选用该档的项目（含一键执行）都会跟着变。")
        self.wb_sw.setChecked(False)
        self.wb_sw.setEnabled(False)
        v.addWidget(self.wb_sw)
        self._sync_level_widgets()

    def _sync_level_widgets(self):
        """下拉框的位置同步到当前档位（blockSignals，避免触发 _on_level_changed）。"""
        box = getattr(self, "level_box", None)
        if box is None or pm is None:
            return
        keys = list(pm.SCREEN_LEVELS)
        idx = keys.index(self._screen_level) if self._screen_level in keys else 0
        if box.currentIndex() != idx:
            box.blockSignals(True)
            box.setCurrentIndex(idx)
            box.blockSignals(False)

    def _level_key_now(self):
        """下拉框当前文本 → 档位键名。"""
        box = getattr(self, "level_box", None)
        if box is None or pm is None:
            return self._screen_level
        txt = box.currentText()
        for k, name in pm.SCREEN_LEVELS.items():
            if name == txt:
                return k
        return "balanced"

    def _on_level_changed(self):
        """换档：以该档全局值整片回填，并**清空微调**（微调是相对某一档的偏移）。"""
        if pm is None:
            return
        new = self._level_key_now()
        if new == self._screen_level:
            return
        n = len(self._collect_overlay()[0])
        if n and not self._ask(
                "切换预设档位",
                "本页有 %d 项微调，切换档位会清空它们（那些格子会被新档的全局值\n"
                "覆盖）。是否继续？" % n):
            self._sync_level_widgets()          # 用户取消：下拉弹回原档
            return
        self._screen_level = new
        self._screen_overlay = {}
        self._reload_from_level()
        self._save_config()
        self.status_lb.setText("已切到「%s」档" % pm.SCREEN_LEVELS[new])

    def _reload_from_level(self):
        """用「当前档全局值 + 已有微调」整片回填界面。

        回填后立刻把微调重新叠上去——否则切档或重载回来微调就丢了。
        """
        if pm is None:
            return
        merged = pm.screen_params_merged(self._screen_level, self._screen_overlay)
        self._filling = True              # 回填期间别让 textChanged 触发标记刷新
        try:
            for key, w in self.params_vars.items():
                spec = self._specs.get(key)
                w.setText(fmt_param_text(merged.get(key),
                                        spec[2] if spec else "float"))
            for judge, sw in self.judge_switches.items():
                sw.setChecked(bool(merged.get(_preset_key_of(judge), True)))
        finally:
            self._filling = False
        self._sync_level_widgets()
        self._apply_fold()
        self._refresh_overlay_marks()

    def _on_param_edited(self):
        """数值格被改动：刷新微调标记与摘要（回填过程中跳过，免得白刷二十多行）。"""
        if self._filling or pm is None:
            return
        self._refresh_overlay_marks()

    def _on_judge_toggled(self):
        """判据开关被拨动：先按开关折叠参数行，再刷新微调标记。"""
        self._apply_fold()
        self._on_param_edited()

    def _collect_overlay(self):
        """界面值与「该档全局值」逐项比对，返回 (微调字典, 非法的键列表)。

        既是取本次运行参数的入口（get_params 用），也是「哪些行算微调」的判定。
        留空：只有参数表登记过允许留空的项（FWHM 上限 / 拉线占比上限）留空 = None
        （＝不判），其余项留空或非法一律进 bad。
        """
        base = pm.screen_params(self._screen_level)
        overlay = {}
        bad = []
        for key, w in self.params_vars.items():
            txt = w.text().strip()
            if not txt and key in pm.SCREEN_BLANK_KEYS:
                val = None
            else:
                try:
                    val = float(txt)
                except ValueError:
                    bad.append(key)
                    continue
            if base.get(key) != val:            # 50 == 50.0，不会误判成微调
                overlay[key] = val
        for judge, sw in self.judge_switches.items():
            key = _preset_key_of(judge)
            if key not in pm.SCREEN_PARAM_KEYS:
                continue
            val = bool(sw.isChecked())
            if bool(base.get(key)) != val:
                overlay[key] = val
        return overlay, bad

    def _overlay_ui_keys(self):
        """界面上当前算「微调」的键集合（不看合法性，纯标记用）。"""
        base = pm.screen_params(self._screen_level)
        keys = set()
        for key, w in self.params_vars.items():
            txt = w.text().strip()
            try:
                val = None if (not txt and key in pm.SCREEN_BLANK_KEYS) else float(txt)
            except ValueError:
                continue
            if base.get(key) != val:
                keys.add(key)
        for judge, sw in self.judge_switches.items():
            key = _preset_key_of(judge)
            if key in pm.SCREEN_PARAM_KEYS and bool(base.get(key)) != bool(sw.isChecked()):
                keys.add(key)
        return keys

    def _refresh_overlay_marks(self):
        """给微调过的行加 • 标记 + 悬停说明，并刷新顶部摘要与勾选框可用性。"""
        if pm is None:
            return
        base = pm.screen_params(self._screen_level)
        tweaked = self._overlay_ui_keys()
        for key, (_fr, lbl) in self._row_by_key.items():
            txt = lbl.text().lstrip("• ").strip()
            if key in tweaked:
                lbl.setText("• " + txt)
                spec = self._specs.get(key)
                lbl.setToolTip("已微调：本档全局值为 %s"
                               % (fmt_param_text(base.get(key),
                                                 spec[2] if spec else "float") or "不判"))
            else:
                lbl.setText(txt)
                lbl.setToolTip("")
        n = len(tweaked)
        name = pm.SCREEN_LEVELS.get(self._screen_level, self._screen_level)
        self.level_note.setText("已微调 %d 项（只影响本次识别）" % n if n
                                else "与「%s」档一致" % name)
        wb = getattr(self, "wb_sw", None)
        if wb is not None:
            wb.setEnabled(n > 0 and not self.running)

    def _restore_level(self):
        """还原为本档：清掉全部微调，参数回到该档的全局值。"""
        if pm is None:
            return
        name = pm.SCREEN_LEVELS.get(self._screen_level, self._screen_level)
        n = len(self._overlay_ui_keys())
        if not n:
            self.status_lb.setText("本页与「%s」档一致，无需还原" % name)
            return
        if not self._ask("还原为本档",
                         "将把 %d 项微调清除，全部参数回到「%s」档的全局值，\n"
                         "是否继续？" % (n, name)):
            return
        self._screen_overlay = {}
        self._reload_from_level()
        self._save_config()
        self.status_lb.setText("已还原为「%s」档" % name)

    def _maybe_write_back_overlay(self, overlay):
        """勾了「一并保存到全局」才把微调写回该档；返回 True 表示确实写回了。

        默认不勾：微调只作用于本次运行，全局参数与「一键执行」都不受影响。
        写回成功后就地清空微调并重刷界面（那些项现在与全局值一致，• 标记随之消失）。
        """
        wb = getattr(self, "wb_sw", None)
        if pm is None or not overlay or wb is None or not wb.isChecked():
            return False
        ok, msg = pm.merge_screen_overlay_into_preset(self._screen_level, overlay)
        cls = InfoBar.success if ok else InfoBar.warning
        try:
            cls("已写入全局参数" if ok else "未写入全局参数", msg,
                duration=4200, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass
        if ok:
            self._screen_overlay = {}
            self._reload_from_level()
        return ok

    # ---- 图例 ---- #
    def _build_legend_card(self, parent):
        v = self._card(parent, "图例")
        p0 = {}
        try:
            p0 = af.default_params() or {}
        except Exception:
            p0 = {}
        er = p0.get("elongated_ratio", 2.2)
        ser = p0.get("small_elongated_ratio", 1.6)
        lb = Lbl(CaptionLabel, 
            "● 绿圈 = 正常星点（形状比接近 1 = 正圆）\n"
            "● 红圈 = 拉线星点（小星点面积 6-9 形状比 ≥%.1f；\n"
            "        大星点面积 ≥10 形状比 ≥%.1f；非双星粘连）\n"
            "形状比 = 长轴/短轴：1=正圆，>1 拉长，越大拉线越明显\n"
            "自动判定 OK/BAD：任一启用中的判据异常即判 BAD\n"
            "滑块开关 = 启停对应判据（关闭即折叠参数且不参与判定）\n"
            "双击表格行可手动切换 OK/BAD；右键 / Delete 删除选中图片（移入%s）"
            % (ser, er, TRASH_NAME))
        lb.setWordWrap(True)
        v.addWidget(lb)

    # ------------------------------------------------------------------ #
    # 判据开关折叠
    # ------------------------------------------------------------------ #
    def _apply_fold(self):
        for _grp, rows in self._group_rows.items():
            for fr in rows:
                judge = getattr(fr, "_judge_key", None)
                is_switch_row = getattr(fr, "_switch_row", False)
                on = True
                if judge:
                    sw = self.judge_switches.get(judge)
                    on = bool(sw.isChecked()) if sw is not None else True
                if judge and not is_switch_row and not on:
                    fr.setVisible(False)
                    continue
                fr.setVisible(True)
                ent = getattr(fr, "_entry_widget", None)
                if ent is not None:
                    ent.setVisible(bool(on))
                lbl = getattr(fr, "_label_widget", None)
                if lbl is not None and is_switch_row:
                    lbl.setEnabled(bool(on))

    def _sync_marks_state(self):
        """标记开关联动：控件尚未构建时安全跳过"""
        sw = getattr(self, "marks_sw", None)
        if sw is None:
            return
        on = bool(sw.isChecked())
        for name in ("btn_zoom_out", "btn_zoom_in", "btn_fit"):
            w = getattr(self, name, None)
            if w is not None:
                w.setEnabled(True)
        if getattr(self, "_pv_source", None) is not None:
            self.pv_info.setText("星点标记：%s" % ("开" if on else "关"))

    # ------------------------------------------------------------------ #
    # 交互：输入 / 浏览
    # ------------------------------------------------------------------ #
    def on_input_changed(self):
        path = self.input_edit.text().strip()
        if path and os.path.exists(path):
            self.status_lb.setText("输入：%s" % path)

    def input_path(self):
        return self.input_edit.text().strip()

    def browse_input(self):
        start = self.input_path() or ""
        path = QFileDialog.getExistingDirectory(self, "选择亮场目录", start)
        if not path:
            path, _f = QFileDialog.getOpenFileName(
                self, "或选择单张图片", start,
                "天文图像 (*.fit *.fits *.fts *.tif *.tiff *.png *.jpg *.cr2 *.nef "
                "*.arw *.dng);;所有文件 (*.*)")
        if path:
            self.input_edit.setText(path)

    # ------------------------------------------------------------------ #
    # 参数读取
    # ------------------------------------------------------------------ #
    def get_params(self):
        """取本次识别的引擎参数：**全局该档 + 本页微调**，交给数据层合成。

        v3.0.77：本页不再自己拼参数字典 —— 合成链与「一键执行」是同一条
        （project_model.filter_params_for_screen），所以「手动页按某一档跑」与
        「一键执行同一档」口径必然一致。非法数字仍旧弹窗并返回 None（Tk 版口径）。
        留空：只有参数表登记允许留空的项（FWHM 上限 / 拉线占比上限）留空＝不判。
        """
        if pm is None:              # 数据层缺失：退回老行为（只送界面上那几项）
            params = {}
            bad = []
            for key, w in self.params_vars.items():
                try:
                    params[key] = float(w.text().strip())
                except ValueError:
                    bad.append(key)
            if bad:
                self._err("参数错误", "以下参数不是有效数字：\n" + "\n".join(bad))
                return None
            for key in ("min_stars", "min_star_area", "max_star_area"):
                params[key] = int(params[key])
            for key, sw in self.judge_switches.items():
                params["enable_" + key] = bool(sw.isChecked())
            return params
        overlay, bad = self._collect_overlay()
        if bad:
            detail = "\n".join(
                "%s（%s）" % (self._specs[k][1] if k in self._specs else k, k)
                for k in bad)
            self._err("参数错误", "以下参数不是有效数字：\n" + detail)
            return None
        return pm.filter_params_for_screen(self._screen_level, overlay)

    def collect_files(self, quiet=False):
        inp = self.input_path()
        if not inp:
            if not quiet:
                self._warn("提示", "请先选择输入目录或文件")
            return None
        if not os.path.exists(inp):
            if not quiet:
                self._err("错误", "输入路径不存在: %s" % inp)
            return None
        files = af.collect_files(inp, af.SUPPORTED_EXTS)
        if self.skip_stack_sw.isChecked():
            files = [f for f in files
                     if not os.path.basename(f).upper().startswith("STACK_")]
        if self._test_limit > 0:          # 自检用（正常使用恒为 0）
            files = files[:self._test_limit]
        if not files:
            if not quiet:
                self._warn("提示", "未找到支持的图像文件")
            return None
        return files

    # ------------------------------------------------------------------ #
    # 开始 / 暂停 / 停止识别
    # ------------------------------------------------------------------ #
    def start_batch(self):
        if self.running:
            return
        params = self.get_params()
        if params is None:
            return
        files = self.collect_files()
        if files is None:
            return

        self.files = files
        self.rows = []
        # v3.0.77：本页的值 = 全局该档 + 微调。只有勾了「一并保存到全局」才把微调
        # 写回该档；默认不写回 —— 识别页里的临时实验不该悄悄改变一键执行的结果
        # （一键执行按项目选的档位取值，与这里无关）。
        overlay, _unused = (self._collect_overlay() if pm is not None else ({}, []))
        self._maybe_write_back_overlay(overlay)
        self._save_config()             # 开始识别即落盘，防止异常退出丢失参数
        self.table.setRowCount(0)
        self._preview_plain = None
        self._preview_marked = None
        self._preview_path = None
        self._preview_info = ""
        self._clear_color_cache()
        self.view.clear("识别中…点击表格行查看该帧星点检测结果")
        self.pv_info.setText("")
        self.progress.setRange(0, max(1, len(files)))
        self.progress.setValue(0)
        self._t0 = time.time()
        self.stat_lb.setText("进度 0/%d ｜ 已用 0.0s ｜ 单帧均 - ｜ 预计剩余 -" % len(files))

        sel = self.worker_box.currentText()
        if sel == "自动":
            self._workers = None
            self._reserved = 1          # GUI 预留 1 核
        else:
            self._workers = max(1, int(sel))
            self._reserved = 0
        mode_txt = ("自动" if self._workers is None else
                    ("%d 进程" % self._workers if self._workers > 1 else "串行"))

        self.btn_run.setEnabled(False)
        self.btn_pause.setEnabled(True)
        self.btn_pause.setText("暂停识别")
        self.btn_stop.setEnabled(True)
        self._fire_pipeline("filter", "running")   # v3.0.22：状态条点亮筛选段
        self.worker_box.setEnabled(False)
        self.btn_export.setEnabled(False)
        self.running = True
        self.paused = False
        self.stop_requested = False
        self.status_lb.setText("识别 %d 个文件...（处理模式：%s）" % (len(files), mode_txt))
        self._stat_timer.start()

        # v3.0.70：本次筛选的运行流水。本页的 worker 不发逐行日志（只回填表格行），
        # 所以这里记的是「参数 + 起止 + 结果」三段 —— 足够回答「当时怎么设的、
        # 跑完什么结果」，格式与留存一律交给 applog。
        try:
            # v3.0.81：落点改「输入目录\\process_files」（过程文件子目录，与项目
            # 口径一致），不再直接散在输入目录里；输入目录算不出来才退回老口径。
            _in = self.input_path()
            _proc = os.path.join(_in, "process_files") if _in else ""
            self._runlog = applog.open_run(
                _proc or applog.run_dir_of(_in), "筛选",
                head=["输入：%s" % self.input_path(),
                      "文件数：%d" % len(files),
                      "预设档位：%s" % (pm.SCREEN_LEVELS.get(self._screen_level, "-")
                                     if pm is not None else "（数据层不可用）"),
                      "本页微调：%s" % json.dumps(overlay, ensure_ascii=False,
                                                sort_keys=True, default=str)])
            if self._runlog:
                self._runlog.write("[筛选参数] %s" % json.dumps(
                    params, ensure_ascii=False, sort_keys=True, default=str))
        except Exception:
            self._runlog = None

        self._worker = BatchWorker(files, params, self._workers, self._reserved,
                                   lambda: self.stop_requested, lambda: self.paused, self)
        self._worker.sig_row.connect(self.on_row)
        self._worker.sig_done.connect(self._on_batch_done)
        self._worker.sig_error.connect(self._on_batch_error)
        self._worker.start()

    def toggle_pause(self):
        if not self.running:
            return
        self.paused = not self.paused
        self.btn_pause.setText("继续识别" if self.paused else "暂停识别")
        if self.paused:
            self.status_lb.setText("已暂停：%d/%d" % (len(self.rows), len(self.files)))
        else:
            self.status_lb.setText("继续识别...")

    def request_stop(self):
        if not self.running:
            return
        self.stop_requested = True
        self.btn_stop.setEnabled(False)
        self.btn_pause.setEnabled(False)
        self.status_lb.setText("正在停止...")

    # ---- 行回填（主线程） ---- #
    def on_row(self, idx, row, total):
        self.rows.append(row)
        self._append_table_row(row)
        n_ok = sum(1 for r in self.rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in self.rows if r.get("verdict") == "BAD")
        n_err = sum(1 for r in self.rows if r.get("verdict") == "ERROR")
        t = total or len(self.files)
        self.status_lb.setText("处理中 %d/%d | OK:%d BAD:%d 错误:%d"
                               % (idx, t, n_ok, n_bad, n_err))
        self.progress.setRange(0, max(1, t))
        self.progress.setValue(idx)

    def _on_batch_error(self, msg, tb):
        self._write_error_log_note(msg, tb)
        # v3.0.70：筛选崩了也要给流水一个结论（applog.finish 容忍重复收尾）
        applog.finish(self._runlog, ok=False, msg=msg)
        self._runlog = None

    def _write_error_log_note(self, msg, tb):
        # v3.0.70：转发给 applog（含已格式化好的 traceback 文本）
        applog.error("批量分析失败：%s\n%s" % (msg, tb))

    def _fire_pipeline(self, key, state):
        """v3.0.22：向主窗口状态条上报执行事件（hook 由 MainWindow 注入）。

        与 _worker_done_hook 同一惯例：页面不知道主窗口存在，getattr 判断，
        主窗口缺席（离屏自检直接构造页面）时静默跳过。
        """
        hook = getattr(self, "_pipeline_hook", None)
        if callable(hook):
            try:
                hook(key, state)
            except Exception:
                pass

    def _on_batch_done(self, n_ok, n_bad, n_err, total, stopped, workers):
        # v3.0.70：收尾运行流水（applog 容忍重复收尾：worker 崩溃时 error 先到，
        # 这里再调一次是空操作）
        applog.finish(self._runlog, ok=not stopped,
                      msg="OK %d / BAD %d / 错误 %d，共 %d 个文件%s"
                          % (n_ok, n_bad, n_err, total or len(self.files),
                             "（用户中止）" if stopped else ""))
        self._runlog = None
        self._fire_pipeline("filter", "done")   # v3.0.22：筛选段完成（中止也算收尾）
        self.running = False
        self.paused = False
        self.stop_requested = False
        self._stat_timer.stop()
        self.btn_run.setEnabled(True)
        self.btn_pause.setEnabled(False)
        self.btn_pause.setText("暂停识别")
        self.btn_stop.setEnabled(False)
        self.worker_box.setEnabled(True)
        self.btn_export.setEnabled(bool(self.rows))
        if n_err and n_ok == 0 and not self.rows:
            self._err("识别失败", "批量分析发生异常，详见用户目录下 error.log")
        if workers <= 0:
            mode = ""
        elif workers > 1:
            mode = "（%d 进程）" % workers
        else:
            mode = "（串行）"
        account = self._account_text()
        done = len(self.rows) if stopped else (total or len(self.files))
        if stopped:
            self.status_lb.setText("已停止%s：处理 %d | OK %d | BAD %d | 错误 %d%s"
                                   % (mode, done, n_ok, n_bad, n_err, account))
            self.stat_lb.setText("已停止 ｜ 已处理 %d 帧%s" % (len(self.rows), account))
        else:
            self.status_lb.setText("完成%s：共 %d | OK %d | BAD %d | 错误 %d%s"
                                   % (mode, done, n_ok, n_bad, n_err, account))
            self.stat_lb.setText("进度 %d/%d ｜ 已结束%s" % (len(self.rows),
                                                            len(self.rows), account))
        self.progress.setValue(len(self.rows))
        hook = getattr(self, "_worker_done_hook", None)
        if callable(hook):
            try:
                hook(n_ok, n_bad, n_err, total, stopped, workers)
            except Exception:
                traceback.print_exc()
        # v3.0.7：识别结果一变就同步刷新②页「可用帧」与帧列表——
        # 这样即便用户此刻正停在②页（识别在后台跑），数字也会跟着更新。
        sp = getattr(getattr(self, "app", None), "stack_page", None)
        if sp is not None:
            fn = getattr(sp, "refresh_source_info", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass

    # ------------------------------------------------------------------ #
    # 统计
    # ------------------------------------------------------------------ #
    @staticmethod
    def _fmt_dur(sec):
        sec = max(0.0, float(sec))
        if sec < 60:
            return "%.0fs" % sec
        m, s = divmod(int(round(sec)), 60)
        if m < 60:
            return "%d分%02ds" % (m, s)
        h, m = divmod(m, 60)
        return "%d时%02d分" % (h, m)

    def _tick_stat(self):
        if not self.running or not self._t0:
            return
        i = len(self.rows)
        total = len(self.files)
        elapsed = time.time() - self._t0
        per = elapsed / i if i else 0.0
        eta = max(0.0, (total - i) * per)
        self.stat_lb.setText("进度 %d/%d ｜ 已用 %.1fs ｜ 单帧均 %.2fs ｜ 预计剩余 %s"
                             % (i, total, elapsed, per, self._fmt_dur(eta)))

    def _account_text(self):
        rows = self.rows
        done = len(rows)
        wall = (time.time() - self._t0) if self._t0 else 0.0
        cpu_sum = sum(float(r.get("elapsed") or 0.0) for r in rows)
        txt = " ｜ 总用时 %.1fs" % wall
        if done:
            txt += " ｜ 单帧均 %.2fs" % (wall / done)
        if done and cpu_sum > 0:
            txt += " ｜ 等效串行均 %.2fs" % (cpu_sum / done)
            if wall > 0 and cpu_sum / wall >= 1.05:
                txt += " ｜ 加速 %.1fx" % (cpu_sum / wall)
        return txt

    # ------------------------------------------------------------------ #
    # 表格
    # ------------------------------------------------------------------ #
    def _row_values(self, row):
        trail_on = row.get("trail_on", True)
        sat_txt = ("是" if row.get("satellite") else "否") if trail_on else "-"
        plane_txt = ("是" if row.get("airplane") else "否") if trail_on else "-"
        return (os.path.basename(row.get("path", "")), row.get("verdict", ""),
                row.get("n_stars", 0), row.get("mean_fwhm", 0.0),
                row.get("n_elongated", 0), "%.4f" % (float(row.get("sat_ratio", 0.0)) * 100),
                sat_txt, plane_txt, "%.4f" % float(row.get("sky_bg", 0.0)),
                row.get("issues", ""))

    @staticmethod
    def _tint(kind):
        """判定 → (徽章底色, 文字色, 描边色)。v3.0.9 起统一走 verdict_tint。

        旧口径是「判定格整格铺底」，底色沿用 Tk 版深蓝色板，与 Fluent 深灰界面
        不同系，且 BAD / OK 的突出程度几乎一样（对比度 1.13 vs 1.14）。现在只有
        BAD 会拿到实心底色，OK / ERROR 只描边。
        """
        return verdict_tint(kind)

    def _zebra(self, idx):
        """斑马纹。v3.0.9：改为中性深灰，去掉旧 Tk 版的深蓝调（#13233c）。"""
        dark = isDarkTheme()
        pair = ZEBRA_ODD if idx % 2 == 0 else ZEBRA_EVEN
        return QColor(pair[0] if dark else pair[1])

    def _append_table_row(self, row):
        idx = self.table.rowCount()
        self.table.insertRow(idx)
        self._fill_row(idx, row)

    def _fill_row(self, idx, row):
        verdict = str(row.get("verdict") or "").strip().upper()
        zebra = self._zebra(idx)
        is_bad = verdict == "BAD"
        for c, txt in enumerate(self._row_values(row)):
            it = self.table.item(idx, c)
            if it is None:
                it = QTableWidgetItem()
                self.table.setItem(idx, c, it)
            it.setText(str(txt))
            it.setTextAlignment(Qt.AlignCenter if c not in (0, 9)
                                else (Qt.AlignLeft | Qt.AlignVCenter))
            # v3.0.9：所有列统一中性行底；判定格的徽章交给 VerdictDelegate 绘制，
            # 这里不再给判定格铺底色，避免与徽章叠色
            it.setBackground(zebra)
            # BAD 行的文件名同步转淡红，横向扫视时能一眼定位废帧；
            # 其余行清空自定义前景色，回退到主题默认文字色（防止复用 item 时残留）
            if is_bad and c == 0:
                it.setForeground(QBrush(QColor(BAD_ROW_TX)))
            else:
                it.setForeground(QBrush())
        self._mark_ref_row()

    def refresh_table(self):
        self.table.setRowCount(0)
        for idx, row in enumerate(self.rows):
            self._append_table_row(row)

    def _on_header_clicked(self, col_idx):
        if col_idx < 0 or col_idx >= len(TABLE_COLS):
            return
        col = TABLE_COLS[col_idx]
        if self._sort_col == col:
            self._sort_rev = not self._sort_rev
        else:
            self._sort_col = col
            self._sort_rev = False
        self.rows.sort(key=self._sort_key(col), reverse=self._sort_rev)
        for i, c in enumerate(TABLE_COLS):
            suffix = ""
            if c == self._sort_col:
                suffix = " ▼" if self._sort_rev else " ▲"
            self.table.horizontalHeaderItem(i).setText(HEADERS[c] + suffix)
        self.refresh_table()

    def _sort_key(self, col):
        if col == "file":
            return lambda r: os.path.basename(r.get("path", "")).lower()
        if col == "verdict":
            order = {"OK": 0, "BAD": 1, "ERROR": 2}
            return lambda r: order.get(r.get("verdict"), 9)
        if col == "n_stars":
            return lambda r: r.get("n_stars", 0)
        if col == "fwhm":
            return lambda r: r.get("mean_fwhm", 0.0)
        if col == "elong":
            return lambda r: r.get("n_elongated", 0)
        if col == "sat":
            return lambda r: float(r.get("sat_ratio", 0.0)) * 100
        if col == "satellite":
            return lambda r: 0 if r.get("satellite") else 1
        if col == "airplane":
            return lambda r: 0 if r.get("airplane") else 1
        if col == "sky":
            return lambda r: float(r.get("sky_bg", 0.0))
        return lambda r: str(r.get("issues", ""))

    def _mark_ref_row(self):
        pass

    # ------------------------------------------------------------------ #
    # 双击改判定
    # ------------------------------------------------------------------ #
    def on_double_click(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        idx = rows[0].row()
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        if row.get("verdict") == "ERROR":
            self._warn("无法修改", "该帧分析失败（ERROR），无法手动标记 OK/BAD。")
            return
        old = row.get("verdict")
        row["verdict"] = "BAD" if old == "OK" else "OK"
        self._fill_row(idx, row)
        n_ok = sum(1 for r in self.rows if r.get("verdict") == "OK")
        n_bad = sum(1 for r in self.rows if r.get("verdict") == "BAD")
        n_err = sum(1 for r in self.rows if r.get("verdict") == "ERROR")
        self.status_lb.setText("OK:%d BAD:%d 错误:%d 共 %d（双击行可手动切换）"
                               % (n_ok, n_bad, n_err, len(self.rows)))
        if self._preview_path and path_key(self._preview_path) == path_key(row.get("path", "")):
            self._preview_info = self._preview_info.replace(
                "判定=" + old, "判定=" + row["verdict"], 1)
            self.pv_info.setText(self._preview_info)

    # ------------------------------------------------------------------ #
    # 删除（跨平台：回收站 / 废纸篓）
    # ------------------------------------------------------------------ #
    def _show_table_menu(self, pos):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        self._menu.exec(self.table.viewport().mapToGlobal(pos))

    def delete_selected_images(self):
        rows = self.table.selectionModel().selectedRows()
        if not rows:
            return
        idxs = sorted({r.row() for r in rows}, reverse=True)
        sel_rows = [self.rows[i] for i in idxs if 0 <= i < len(self.rows)]
        paths = [r.get("path") for r in sel_rows if r.get("path")]
        if not paths:
            return
        names = "\n".join(os.path.basename(p) for p in paths[:5])
        if len(paths) > 5:
            names += "\n... 等共 %d 张" % len(paths)

        readonly = [p for p in paths if is_readonly(p)]
        norecycle = []
        for p in paths:
            ok_pos, why_pos = trash_target_ok(p)
            if not ok_pos:
                norecycle.append((p, why_pos))
        tip = ""
        if readonly:
            tip += ("\n\n注意：其中 %d 张为只读文件（本工具不会自动修改文件属性，"
                    "若失败请先去除只读）。" % len(readonly))

        if not self._ask("删除确认",
                         "确定删除选中的 %d 张图片并移入%s？\n%s%s"
                         % (len(paths), TRASH_NAME, names, tip)):
            return

        if norecycle:
            detail = "\n".join("- %s（%s）" % (os.path.basename(p), why)
                               for p, why in norecycle[:8])
            if len(norecycle) > 8:
                detail += "\n... 等共 %d 张" % len(norecycle)
            if not self._ask("该位置没有%s，将永久删除" % TRASH_NAME,
                             "以下 %d 张位于没有%s的位置，删除后无法还原（永久删除）：\n%s\n\n"
                             "仍要继续吗？" % (len(norecycle), TRASH_NAME, detail)):
                return

        QApplication.setOverrideCursor(Qt.WaitCursor)
        self.status_lb.setText("正在删除 %d 张图片…" % len(paths))
        QApplication.processEvents()
        removed_keys = set()
        failed = []
        missing = []
        try:
            for p in paths:
                try:
                    if not os.path.lexists(p):
                        missing.append(p)
                        removed_keys.add(path_key(p))
                        continue
                    ok_one, why = send_to_trash(p)
                except Exception as e:
                    _write_error_log("删除失败", sys.exc_info())
                    ok_one, why = False, "未知异常：%s" % e
                if ok_one:
                    removed_keys.add(path_key(p))
                else:
                    failed.append((p, why))
        finally:
            QApplication.restoreOverrideCursor()

        sel_keys = {path_key(p) for p in paths}
        keep = []
        for r in self.rows:
            k = path_key(r.get("path", ""))
            if k in sel_keys and (k in removed_keys or not os.path.lexists(r.get("path", ""))):
                continue
            keep.append(r)
        self.rows = keep
        self.refresh_table()
        self.btn_export.setEnabled(bool(self.rows))

        if self._preview_path is not None and path_key(self._preview_path) in removed_keys:
            self._preview_plain = None
            self._preview_marked = None
            self._preview_path = None
            self._preview_info = ""
            self._clear_color_cache()
            self.view.clear("已删除该帧，请点击其它行预览")
            self.pv_info.setText("")

        n_done = len(removed_keys)
        self.status_lb.setText("已删除 %d 张（移入%s），剩余 %d 张"
                               % (n_done, TRASH_NAME, len(self.rows)))

        if failed:
            detail = "\n".join("- %s：%s" % (os.path.basename(p), why)
                               for p, why in failed[:10])
            if len(failed) > 10:
                detail += "\n... 其余 %d 张：%s" % (len(failed) - 10, failed[10][1])
            extra = ""
            if missing:
                extra = "\n另有 %d 张在删除前已不在磁盘上，已按删除处理。" % len(missing)
            head = (("已移入%s %d 张，%d 张失败：" % (TRASH_NAME, n_done, len(failed))
                     if n_done else "%d 张全部删除失败：" % len(failed)))
            if n_done:
                self._warn("部分删除失败", head + "\n" + detail + extra)
            else:
                self._err("删除失败", head + "\n" + detail + extra)
        elif missing:
            self._warn("删除完成", "已删除 %d 张；另有 %d 张在删除前已不在磁盘上。"
                        % (n_done, len(missing)))

    # ------------------------------------------------------------------ #
    # 导出 CSV
    # ------------------------------------------------------------------ #
    def export_csv(self):
        if not self.rows:
            self._warn("导出 CSV", "当前没有可导出的识别结果。")
            return
        default = os.path.join(
            os.path.dirname(self.input_path()) if os.path.isfile(self.input_path())
            else (self.input_path() or os.path.expanduser("~")),
            "AstroImageFilter_识别结果.csv")
        path, _f = QFileDialog.getSaveFileName(self, "导出识别结果 CSV", default,
                                               "CSV 文件 (*.csv)")
        if not path:
            return
        if not path.lower().endswith(".csv"):
            path += ".csv"
        try:
            with open(path, "w", newline="", encoding="utf-8-sig") as f:
                w = csv.writer(f)
                w.writerow(["文件", "完整路径", "判定", "星点数", "平均FWHM",
                            "中位FWHM", "拉线数", "过曝%", "卫星", "飞机", "天光",
                            "耗时s", "原因"])
                for r in self.rows:
                    trail_on = r.get("trail_on", True)
                    w.writerow([
                        os.path.basename(r.get("path", "")), r.get("path", ""),
                        r.get("verdict", ""), r.get("n_stars", 0),
                        "%.3f" % float(r.get("mean_fwhm", 0.0)),
                        "%.3f" % float(r.get("median_fwhm", 0.0)),
                        r.get("n_elongated", 0),
                        "%.4f" % (float(r.get("sat_ratio", 0.0)) * 100),
                        (("是" if r.get("satellite") else "否") if trail_on else "-"),
                        (("是" if r.get("airplane") else "否") if trail_on else "-"),
                        "%.4f" % float(r.get("sky_bg", 0.0)),
                        "%.2f" % float(r.get("elapsed") or 0.0),
                        r.get("issues", "")])
            self.status_lb.setText("已导出 %d 行到 %s" % (len(self.rows), path))
            self._info("导出完成", "已导出 %d 行识别结果：\n%s" % (len(self.rows), path))
        except Exception as e:
            _write_error_log("导出 CSV 失败", sys.exc_info())
            self._err("导出失败", "写入失败：%s: %s" % (type(e).__name__, e))

    # ------------------------------------------------------------------ #
    # 预览
    # ------------------------------------------------------------------ #
    def on_select(self):
        sel = self.table.selectionModel().selectedRows()
        if not sel:
            return
        idx = sel[0].row()
        if idx >= len(self.rows):
            return
        row = self.rows[idx]
        if not row.get("path"):
            return
        try:
            params = self.get_params()
        except Exception:
            params = None
        self.pv_info.setText("正在渲染 %s …" % os.path.basename(row.get("path", "")))
        self._pv_worker = PreviewWorker(row, params, self.marks_sw.isChecked(), self)
        self._pv_worker.sig_ok.connect(self._on_preview_ok)
        self._pv_worker.sig_fail.connect(self._on_preview_fail)
        self._pv_worker.start()

    def _on_preview_ok(self, plain_mono, marked_mono, plain_color, marked_color,
                       info, path, _note):
        self._preview_plain = plain_mono
        self._preview_marked = marked_mono
        # v3.0.8：彩色份（本帧无彩色信息时为 None，届时按钮自动退回黑白）
        self._preview_plain_c = plain_color
        self._preview_marked_c = marked_color
        self._preview_has_color = plain_color is not None
        self._preview_path = path
        self._preview_info = info
        self.pv_info.setText(info)
        self._sync_color_btn()
        if self._color_mode and not self._preview_has_color:
            self._color_mode = False        # 该帧无彩色，退回黑白并同步按钮文案
        self._render_preview_now(reset=True)

    def _on_preview_fail(self, msg, path):
        self.pv_info.setText(msg)
        self.view.clear("%s\n%s" % (os.path.basename(path or ""), msg))

    def _render_preview_now(self, reset=False):
        pil = self._cur_preview()
        if pil is None:
            return
        if reset:
            self.view.clear()
        self.view.set_pil(pil, reset_view=reset)
        # v3.0.75：`zoom` 是 PvView 的**只读属性**（@property），此前多写了一对
        # 括号当成方法调用 → `'float' object is not callable`，预览一渲染就抛异常。
        self.zoom_lb.setText("%d%%" % int(round(self.view.zoom * 100)))

    def _cur_preview(self):
        """按「标记开关 + 彩色/黑白」取当前应显示的 PIL。"""
        marked = self.marks_sw.isChecked()
        if self._color_mode and getattr(self, "_preview_has_color", False):
            return (self._preview_marked_c if marked else self._preview_plain_c)
        return (self._preview_marked if marked else self._preview_plain)

    def _clear_color_cache(self):
        """v3.0.8：丢弃彩色预览缓存并把按钮复位（换帧 / 清空预览时调用）。"""
        self._preview_plain_c = None
        self._preview_marked_c = None
        self._preview_has_color = False
        self._color_mode = False
        btn = getattr(self, "btn_color", None)
        if btn is not None:
            self._sync_color_btn()

    def _sync_color_btn(self):
        """彩色按钮：本帧有彩色才可用，文案显示当前显示模式。"""
        has = bool(getattr(self, "_preview_has_color", False))
        self.btn_color.setEnabled(has)
        self.btn_color.setText("彩色" if self._color_mode else "黑白")
        self.btn_color.setToolTip(
            "单帧预览的显示方式：点击在彩色 / 黑白之间切换\n"
            + ("当前：%s" % ("彩色" if self._color_mode else "黑白"))
            + ("" if has else "\n（本帧无彩色信息，仅黑白可用）"))

    def toggle_color_mode(self):
        """v3.0.8：单帧预览在彩色 / 黑白之间切换（同一帧已缓存两份，切换不重读盘）。"""
        if not getattr(self, "_preview_has_color", False):
            self.status_lb.setText("本帧无彩色信息，只能按黑白显示")
            return
        self._color_mode = not self._color_mode
        self._sync_color_btn()
        if self._cur_preview() is None:
            return
        self.view.clear()
        self._render_preview_now(reset=True)
        self.status_lb.setText("预览色彩：%s" % ("彩色" if self._color_mode else "黑白"))

    def toggle_marks(self):
        if self._preview_plain is None:
            return
        self._render_preview_now(reset=False)
        self.status_lb.setText("预览标记：%s" % ("显示" if self.marks_sw.isChecked() else "隐藏"))

    def zoom_preview(self, ratio):
        if not self.view.has_image():
            return
        self.view.zoom_by(ratio)
        # v3.0.75：`zoom` 是 PvView 的**只读属性**（@property），此前多写了一对
        # 括号当成方法调用 → `'float' object is not callable`，预览一渲染就抛异常。
        self.zoom_lb.setText("%d%%" % int(round(self.view.zoom * 100)))

    def fit_preview(self):
        if not self.view.has_image():
            return
        self.view.fit()
        self.zoom_lb.setText("100%")

    # ------------------------------------------------------------------ #
    # 配置：读 / 写 / 恢复默认
    # ------------------------------------------------------------------ #
    def _legacy_overlay(self, cfg):
        """旧配置（只有全量 params / judges）→ 微调字典。

        旧版识别页的出厂默认就是 pm.base_filter_params()，所以只有**与基准不同**
        的项才算「用户改过」；否则会把一整份默认值当成微调，页面上二十多行全带 •。
        """
        base = pm.base_filter_params() if pm is not None else {}
        ov = {}
        saved = cfg.get("params")
        if isinstance(saved, dict):
            for key, val in saved.items():
                if key not in pm.SCREEN_PARAM_KEYS:
                    continue
                try:
                    fv = float(val)
                except (TypeError, ValueError):
                    continue
                if key in INT_PARAM_KEYS:
                    fv = int(fv)
                if base.get(key) != fv:
                    ov[key] = fv
        saved_judges = cfg.get("judges")
        if isinstance(saved_judges, dict):
            for judge, val in saved_judges.items():
                key = _preset_key_of(judge)
                if key not in pm.SCREEN_PARAM_KEYS:
                    continue
                eng = pm.SCREEN_ALIAS.get(key, key)
                if bool(base.get(eng)) != bool(val):
                    ov[key] = bool(val)
        return ov

    def apply_config(self, cfg):
        """启动时回填；缺失 / 损坏 / 非法项一律保持内置默认值。

        v3.0.77：认两组键 —— 新的 `screen_level` / `screen_overlay`（档位 + 微调），
        以及旧版的 `params` / `judges`（一份全量参数）。旧键会**迁移**成微调：只有
        与出厂基准不同的项才算用户改过的，免得把一整份默认值当成微调。
        """
        if not isinstance(cfg, dict):
            return
        if pm is not None:
            lv = cfg.get("screen_level")
            self._screen_level = lv if lv in pm.SCREEN_LEVELS else "balanced"
            ov = cfg.get("screen_overlay")
            self._screen_overlay = (
                dict((k, v) for k, v in ov.items() if k in pm.SCREEN_PARAM_KEYS)
                if isinstance(ov, dict) else self._legacy_overlay(cfg))
            self._reload_from_level()
        else:
            saved_params = cfg.get("params")
            if isinstance(saved_params, dict):
                for key, w in self.params_vars.items():
                    if key not in saved_params:
                        continue
                    try:
                        w.setText(str(float(saved_params[key])))
                    except (TypeError, ValueError):
                        pass
            saved_judges = cfg.get("judges")
            if isinstance(saved_judges, dict):
                for key, sw in self.judge_switches.items():
                    if key in saved_judges:
                        try:
                            sw.setChecked(bool(saved_judges[key]))
                        except Exception:
                            pass
            self._apply_fold()

        saved_input = cfg.get("input_dir")
        if isinstance(saved_input, str) and saved_input.strip():
            self.input_edit.setText(saved_input)

        saved_workers = cfg.get("workers")
        if isinstance(saved_workers, str) and saved_workers in WORKER_VALUES:
            self.worker_box.setCurrentText(saved_workers)

        v = cfg.get("skip_stack")
        if isinstance(v, bool):
            self.skip_stack_sw.setChecked(v)

        saved_cols = cfg.get("columns")
        if isinstance(saved_cols, dict):
            for i, c in enumerate(TABLE_COLS):
                try:
                    width = int(saved_cols.get(c))
                except (TypeError, ValueError):
                    continue
                if 40 <= width <= 3000:
                    self.table.setColumnWidth(i, width)

    def collect_config(self):
        """落盘本页配置。

        v3.0.77：不再存「一份全量参数」，改存「选了哪一档 + 相对该档的微调」——
        这样用户在全局设置里改完某档，本页**没微调过的项会自动跟上**；此前是把
        一份全量快照锁死，改完全局这边也纹丝不动（用户问的「相互覆盖 / 割裂」
        就是这个）。
        """
        cfg = {
            "screen_level": self._screen_level,
            "screen_overlay": {},
            "input_dir": self.input_path(),
            "workers": self.worker_box.currentText(),
            "skip_stack": bool(self.skip_stack_sw.isChecked()),
            "geometry": self.app.geometry_str(),
            "columns": {c: int(self.table.columnWidth(i))
                        for i, c in enumerate(TABLE_COLS)},
        }
        if pm is not None:
            cfg["screen_overlay"] = self._collect_overlay()[0] or {}
        else:                                # 数据层缺失：退回存全量（老格式）
            params = {}
            for key, w in self.params_vars.items():
                try:
                    params[key] = float(w.text().strip())
                except ValueError:
                    continue                 # 非法输入不写盘，保留上次有效值
            cfg["params"] = params
            cfg["judges"] = {k: bool(sw.isChecked())
                             for k, sw in self.judge_switches.items()}
        try:
            sizes = self._splitter.sizes()
            if sizes and sizes[0] > 100:
                cfg["sash"] = int(sizes[0])
        except Exception:
            pass
        return cfg

    def _save_config(self):
        self.app.save_config_now()

    # ------------------------------------------------------------------ #
    # 提示框（v3.0.66：实现已收进 qt_ui_kit，这里只做转发，取父窗口统一走 _win）
    # ------------------------------------------------------------------ #
    def _win(self):
        try:
            return self.window()
        except Exception:
            return None

    def _ask(self, title, text):
        return ask_box(title, text, self._win())

    def _warn(self, title, text):
        warn_box(title, text, self._win())

    def _err(self, title, text):
        err_box(title, text, self._win())

    def _info(self, title, text):
        info_box(title, text, self._win())


# ====================================================================== #
# v3.0.24 左下角自动处理进度浮层卡片（取代 v3.0.22 顶部 PipelineBar）
# ====================================================================== #
class PipelineCard(QWidget):
    """自动处理进度浮层卡片：项目队列 + 三节点状态 + 手动执行状态（v3.0.24）。

    背景：v3.0.16～v3.0.22 的一键执行是「页面驱动」——自动填筛选页、跳页、
    完成后静默填堆栈页再跳页。v3.0.24 改为独立后台执行器（pipeline_runner），
    页面不再被占用，进度由本卡片集中呈现：
      · 运行中项目：名称 + ●筛选识别 ●对齐 ●叠加输出 三节点 + 进度条 + 最近消息
      · 排队列表：后续项目 + 各自的「取消」按钮；运行中的项目可「停止」
    v3.0.78 起**不再**呈现手动执行状态 —— 此前手动筛选 / 手动堆栈的一行状态也混进
    这张卡，既把「正在处理 / 已完成」的项目信息顶掉，又与卡片自身的自动进度互相
    干扰。手动执行的状态留在筛选 / 堆栈页各自的状态栏上。

    定位：作为 MainWindow 的子控件绝对定位在左下角，随窗口 resize 重排
    （见 MainWindow.resizeEvent）。配色遵循 v3.0.21 教训：写死深色，不碰
    qfluentwidgets 托管控件的 setStyleSheet；节点圆点用自绘 NodeStrip。

    v3.0.72（用户反馈两条）：

    ① **位置可以拖了**。原来位置写死左下角、`reposition()` 每次把它拽回去，
       挡住内容时只能关掉。现在按住卡片空白处（标题行 / 摘要行都算空白处，已让
       这两处的标签鼠标穿透）即可拖动；拖过之后记住位置（`_user_pos`），窗口
       resize 时按新位置重算并**夹在窗口内**，不会被拖丢。拖动过程中
       `reposition()` 主动让路（否则布局回调会把卡片拽回去）。位置只在本次会话
       有效，不写配置（用户没要求落盘）。

    ② **显示「第几片天区 / 共几片 / 本片多少帧」**。一键执行会把素材按拍摄坐标
       聚成 N 片、**串行**各跑一遍筛选→对齐→叠加；此前卡片只显示项目名，看不出
       在跑哪一片、这片多大（用户：「跑的 4996 里是分两个小任务的，只显示了项目
       名称」）。片号来自 `_ProjectWorker` 新加的 `sig_group` 信号（筛/对齐/堆栈
       之外单发一发）。同时修掉一个连带毛病：第 2 片开始会回到「筛选识别」，而
       三个圆点还留着第 1 片的完成状态 —— 现在检测到**阶段回退**就先把圆点清空
       重来，不再自相矛盾。

    v3.0.78（用户截图反馈三条：手动消息混入 / 项目信息被顶掉 / 停止按钮太大）：
       ① 手动执行不再进本卡（连同 manual_event / manual_lb 一并撤除）；
       ② 摘要行在队列跑空后改报「已完成：×××」，与主体里的结果数字配合；
       ③ 停止按钮改 28×28 图标、收进标题行右侧，空闲即整颗隐藏、不再占位。
    """

    NODES = [("filter", "筛选识别"), ("align", "对齐"), ("stack", "叠加输出")]
    # v3.0.74：进度文案的单位。同一个「N/M」位置，前两段数的是**帧**，第三段数的
    # 却是**内存分带** —— 叠加时输出画幅按内存预算横切成若干条、一条条合成，条数
    # 只取决于内存（引擎 astro_stack：total_bands = ceil(画幅高 / 带高)），与参与
    # 帧数完全无关。此前裸显示「叠加输出 9/31」，用户看不懂（「没单位也看不懂代表
    # 了什么」）。此处把单位显式标出，避免重演「堆栈 12/240 被误读成只有 240 帧」
    # （引擎 v1.15.1 注释有记，当时补的是堆栈页文案，进度卡片没跟上）。
    STAGE_UNIT = {"filter": "帧", "align": "帧", "stack": "条带"}
    CARD_W = 320          # 卡片宽（8pt：40 格）；内容宽 = 320 - 2×12 = 296
    MARGIN = M.FLOAT_MARGIN  # 24：距窗口左/下边（留出投影的 8px 余量）
    RADIUS = 10            # 圆角半径
    # 浮层表面：必须比它可能压住的任何东西都亮一档，否则会「看起来没填色」——
    # 实测应用里页面底 #202020、Fluent 卡片 #2b2b2b，旧卡片也用 #2b2b2b，
    # 与身后的卡片同色（只差 11 级灰度），用户反馈「没有背景颜色填充」。
    # 这里按深色界面浮层惯例抬升两级：#333333 表面 + #5a5a5a 描边 + 投影。
    BG = QColor("#333333")
    BORDER = QColor("#5a5a5a")

    class NodeStrip(QWidget):
        """三节点状态条（自绘，深色写死）。"""

        def __init__(self, parent=None):
            super().__init__(parent)
            self._state = {k: "idle" for k, _t in PipelineCard.NODES}
            self.setFixedHeight(M.GAP_XL)   # 24：8pt 3 格
            self._c = {
                "idle":    (QColor("#6b6b6b"), QColor("#9a9a9a")),
                "running": (QColor("#60cdff"), QColor("#ffffff")),
                "done":    (QColor("#3fb26f"), QColor("#d5d5d5")),
                "error":   (QColor("#e24b4a"), QColor("#ffcccc")),
            }

        def set_state(self, key, state):
            if key in self._state:
                self._state[key] = state
                self.update()

        def reset(self):
            for k in self._state:
                self._state[k] = "idle"
            self.update()

        def paintEvent(self, _ev):
            p = QPainter(self)
            p.setRenderHint(QPainter.Antialiasing)
            f = QFont(self.font())
            f.setPointSizeF(9.0)
            p.setFont(f)
            x, cy = M.GAP_XS, self.height() // 2
            for i, (key, txt) in enumerate(PipelineCard.NODES):
                st = self._state[key]
                dot_c, txt_c = self._c.get(st, self._c["idle"])
                p.setPen(Qt.NoPen)
                p.setBrush(dot_c)
                p.drawEllipse(QPointF(x + M.GAP_SM, cy), M.GAP_XS, M.GAP_XS)
                if st == "running":
                    pen = QPen(QColor(96, 205, 255, 90))
                    pen.setWidthF(1.4)
                    p.setPen(pen)
                    p.setBrush(Qt.NoBrush)
                    p.drawEllipse(QPointF(x + M.GAP_SM, cy), 7, 7)
                x += M.GAP_MD
                p.setPen(txt_c)
                w = QFontMetricsF(f).horizontalAdvance(txt)
                p.drawText(QRectF(x, 0, w + 2, self.height()),
                           Qt.AlignVCenter | Qt.AlignLeft, txt)
                x += w + M.GAP_SM
                if i < len(PipelineCard.NODES) - 1:
                    pen = QPen(QColor("#3fb26f") if st == "done"
                               else QColor("#4a4a4a"))
                    pen.setWidthF(1.2)
                    p.setPen(pen)
                    p.drawLine(QPointF(x, cy), QPointF(x + M.GAP_LG, cy))
                    p.drawLine(QPointF(x + M.GAP_MD, cy - 3),
                               QPointF(x + M.GAP_LG, cy))
                    p.drawLine(QPointF(x + M.GAP_MD, cy + 3),
                               QPointF(x + M.GAP_LG, cy))
                    x += M.GAP_XL
            p.end()

    def __init__(self, win):
        super().__init__(win)
        self._win = win
        self._snap = []                 # 队列快照 [{"id","name","state"}...]
        self._pending_rows = []
        self._collapsed = False
        # v3.0.78：手动执行不再进本卡（用户：「会显示手动执行的消息，不需要显示」）。
        # 这两个字段改记「最近一个自动项目」的名字与结果，供摘要行在队列跑空后继续
        # 显示「已完成：×××」，而不是被手动消息顶掉或退回「暂无任务」。
        self._done_name = ""
        self._done_ok = None
        self._group = {}                # v3.0.72：当前片天区 {"seq","total","frames"}
        self._run_pid = None            # v3.0.72：当前运行的 pid（换项目要清片号）
        self._stage_idx = -1            # v3.0.72：上一阶段序号（用于检测「阶段回退」）
        # v3.0.72：拖动状态。`_user_pos` 为 None 时仍锚在左下角（默认行为）。
        self._user_pos = None
        self._drag_from = None
        self._drag_orig = None
        self.setCursor(Qt.OpenHandCursor)
        self.setFixedWidth(self.CARD_W)
        self.setObjectName("pipelineCard")

        root = QVBoxLayout(self)
        root.setContentsMargins(*M.FLOAT_PAD)
        root.setSpacing(M.GAP_SM)   # 8：标题行 / 摘要行 / 主体 三层

        # 头部：标题 + 收起 + 关闭
        head = QHBoxLayout()
        head.setContentsMargins(0, 0, 0, 0)
        # v3.0.72：标题鼠标穿透 —— 让按住标题行也能拖动卡片（QLabel 默认吃鼠标
        # 事件，不透传的话「自动处理」那一片就成了拖不动的死区）。
        title_lb = Lbl(StrongBodyLabel, "自动处理", self)
        title_lb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        head.addWidget(title_lb)
        head.addStretch(1)
        # v3.0.78：停止按钮从主体底部那颗宽扁的 PushButton 改成与收起/关闭同规格的
        # 28×28 图标按钮，收进标题行右侧（用户：「停止当前项目的按钮太大了，位置也有
        # 点不合理」）。只在有运行中的自动项目时出现，空闲时整颗隐藏、不占位。
        self.btn_stop = TTBtn(FluentIcon.CANCEL.icon(), parent=self)
        self.btn_stop.setToolTip("停止当前项目（当前断点处退出）")
        self.btn_stop.installEventFilter(
            ToolTipFilter(self.btn_stop, 300, ToolTipPosition.TOP))
        self.btn_stop.clicked.connect(self._stop_running)
        self.btn_stop.hide()
        head.addWidget(self.btn_stop)
        self.btn_fold = TTBtn(FluentIcon.UP.icon(), parent=self)
        self.btn_fold.setToolTip("收起 / 展开")
        # v3.0.45：native setToolTip 在深色主题下弹系统浅色黄框，配色不对
        # （用户反馈）。换 qfluentwidgets 的 ToolTipFilter——跟随主题的深色气泡。
        self.btn_fold.installEventFilter(
            ToolTipFilter(self.btn_fold, 300, ToolTipPosition.TOP))
        self.btn_fold.clicked.connect(self._toggle_fold)
        self.btn_close = TTBtn(FluentIcon.CLOSE.icon(), parent=self)
        self.btn_close.setToolTip("隐藏（后台任务继续运行）")
        self.btn_close.installEventFilter(
            ToolTipFilter(self.btn_close, 300, ToolTipPosition.TOP))
        self.btn_close.clicked.connect(self.hide)
        head.addWidget(self.btn_fold)
        head.addWidget(self.btn_close)
        root.addLayout(head)

        # 摘要行（收起时唯一可见的内容）
        self.summary_lb = Lbl(BodyLabel, "暂无任务", self)
        self.summary_lb.setStyleSheet("color:#9a9a9a;")
        self.summary_lb.setAttribute(Qt.WA_TransparentForMouseEvents, True)
        root.addWidget(self.summary_lb)

        # 主体（可折叠）
        self.body = QWidget(self)
        bl = QVBoxLayout(self.body)
        bl.setContentsMargins(0, 0, 0, 0)
        bl.setSpacing(M.ROW_GAP)   # 4：节点条 / 进度条 / 消息 / 按钮，同一信息块
        # v3.0.45：删除「项目：×××」行——与摘要行「正在处理：×××」完全重复
        # （用户：「第二行 项目：*** 多余了」），运行/空闲状态由摘要行承担
        # v3.0.72：补一行「片天区」信息 —— 一键执行按拍摄坐标分 N 片**串行**跑，
        # 光有项目名看不出在跑哪一片、这片多大（用户反馈）。无分组时整行隐藏。
        self.group_lb = Lbl(CaptionLabel, "", self.body)
        self.group_lb.setStyleSheet("color:#cfcfcf;")
        self.group_lb.hide()
        bl.addWidget(self.group_lb)
        self.nodes = self.NodeStrip(self.body)
        bl.addWidget(self.nodes)
        self.prog = ProgressBar(self.body)
        self.prog.setRange(0, 100)
        self.prog.setValue(0)
        bl.addWidget(self.prog)
        self.msg_lb = Lbl(CaptionLabel, "", self.body)
        self.msg_lb.setStyleSheet("color:#9a9a9a;")
        self.msg_lb.setWordWrap(True)
        # v3.0.28：固定文本宽 = 卡片宽 - 左右内边距，折行高度与布局时序解耦
        self.msg_lb.setFixedWidth(self.CARD_W - 2 * M.FLOAT_PAD[0])
        bl.addWidget(self.msg_lb)
        # 排队列表
        self.pend_box = QWidget(self.body)
        self.pend_lay = QVBoxLayout(self.pend_box)
        self.pend_lay.setContentsMargins(0, M.GAP_XS, 0, 0)
        self.pend_lay.setSpacing(M.ROW_GAP)   # 4：排队行之间
        bl.addWidget(self.pend_box)
        root.addWidget(self.body)

        # 卡片底板（v3.0.28 改为 paintEvent 自绘）
        #
        # 原实现只有一行 setStyleSheet("QWidget#pipelineCard { background-color… }")。
        # 对 QWidget 的**子类**来说，样式表里的 background 不保证被涂抹——Qt 需要该
        # 控件带 WA_StyledBackground，且 Fluent 全局 QSS 在主题变化时会整体重涂，
        # 一旦规则被顶掉，卡片就变成「文字浮在页面上、没有底色」（用户反馈的现象）。
        # 这里按 v3.0.21 的老规矩办：写死深色、自己画，不依赖任何样式表分支。
        self.setObjectName("pipelineCard")      # 保留：供自检 / 定位用
        self.setAttribute(Qt.WA_StyledBackground, True)   # 兜底，防外部再挂样式表
        # 浮层质感：深色投影把卡片从页面内容里「托」起来（不占布局，纯视觉）
        try:
            sh = QGraphicsDropShadowEffect(self)
            sh.setBlurRadius(24)
            sh.setOffset(0, 5)
            sh.setColor(QColor(0, 0, 0, 180))
            self.setGraphicsEffect(sh)
        except Exception:
            pass
        self.hide()

    # ---------------- 底板绘制 ---------------- #
    def paintEvent(self, _ev):
        """自绘圆角深色底板 + 1px 描边（控件子树不动，避免污染 Fluent 控件样式）。"""
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        r = QRectF(self.rect()).adjusted(0.5, 0.5, -0.5, -0.5)
        p.setPen(QPen(self.BORDER, 1))
        p.setBrush(self.BG)
        p.drawRoundedRect(r, self.RADIUS, self.RADIUS)
        p.end()

    # ---------------- 定位 / 显隐 ---------------- #
    def reposition(self):
        """左下角定位 + 按内容重算高度。

        v3.0.28：光调 adjustSize() 不够。on_snapshot() 刚往排队列表里插完行、
        _refresh_summary() 刚换过会折行的文案，此时 Qt 还没跑布局，缓存的
        sizeHint 是上一帧的（实测：喂完快照 height=182，而真实需求 210）——
        底板比内容矮一截，真机（中文字体更长、摘要行会折成两行）会把
        「停止当前项目 / 排队」那几行切掉。这里先 activate() 并入新行，
        另由 show_card() 在事件循环跑完一轮后补一次定位收口。
        """
        w = self._win
        if w is None:
            return
        lay = self.layout()
        if lay is not None:
            lay.activate()
        self.adjustSize()
        if self._drag_from is not None:
            # v3.0.72：正在拖动 → 让路。拖动途中布局仍会回调到这里，若不跳过就会
            # 一边跟手一边被拽回锚点（卡片抖成筛子）。
            self.raise_()
            return
        if self._user_pos is None:
            # 默认：左下角（原行为一字不变）
            self.move(self.MARGIN,
                      max(self.MARGIN, w.height() - self.height() - self.MARGIN))
        else:
            # v3.0.72：用户拖过 → 按新位置来，并夹在窗口内（窗口缩小也不丢）
            self.move(self._clamp(self._user_pos))
        self.raise_()

    def _clamp(self, pos):
        """把位置夹进 owner 窗口可视区（留 0 边距：拖到贴边也允许）。"""
        w = self._win
        if w is None:
            return pos
        x = max(0, min(int(pos.x()), max(0, w.width() - self.width())))
        y = max(0, min(int(pos.y()), max(0, w.height() - self.height())))
        return QPoint(x, y)

    # ---------------- 拖动（v3.0.72） ---------------- #
    # 只有卡片自身的空白处会收到这些事件：标题 / 摘要行已设鼠标穿透，按钮、进度条、
    # 节点条等交互控件照常响应自己的点击，不会被拖动抢走。
    def mousePressEvent(self, ev):
        if ev.button() == Qt.LeftButton:
            self._drag_from = ev.globalPosition().toPoint()
            self._drag_orig = self.pos()
            self.setCursor(Qt.ClosedHandCursor)
            self.raise_()
            ev.accept()
            return
        super().mousePressEvent(ev)

    def mouseMoveEvent(self, ev):
        if self._drag_from is not None and (ev.buttons() & Qt.LeftButton):
            delta = ev.globalPosition().toPoint() - self._drag_from
            self.move(self._drag_orig + delta)
            ev.accept()
            return
        super().mouseMoveEvent(ev)

    def mouseReleaseEvent(self, ev):
        if self._drag_from is not None:
            self._drag_from = None
            self._drag_orig = None
            self.setCursor(Qt.OpenHandCursor)
            # 先记下用户放下的位置，再让 reposition() 按**最新高度**夹进窗口 ——
            # 这里若自己夹一次，重排时高度略有出入就会看到卡片「跳」一下
            # （自检第 8 项正是这么发现的）。夹完把最终位置回写，语义仍是
            # 「用户放下的位置」，下次打开还照它摆。
            self._user_pos = QPoint(self.pos())
            self.reposition()
            self._user_pos = QPoint(self.pos())
            ev.accept()
            return
        super().mouseReleaseEvent(ev)

    def _settle(self):
        """事件循环跑完一轮后补一次定位（布局 sizeHint 此时才稳定）。"""
        try:
            if self.isVisible():
                self.reposition()
        except RuntimeError:
            pass          # 窗口已析构（延迟触发晚于销毁）

    def show_card(self):
        self.show()
        self.reposition()
        # v3.0.28：布局要等一轮事件循环才给得出稳定 sizeHint，补一次定位收口
        QTimer.singleShot(0, self._settle)

    def _toggle_fold(self):
        self._collapsed = not self._collapsed
        self.body.setVisible(not self._collapsed)
        self.reposition()
        QTimer.singleShot(0, self._settle)

    # ---------------- 队列事件 ---------------- #
    def on_snapshot(self, items):
        items = list(items or [])
        # v3.0.72：换项目 → 清掉上一片的片号 / 阶段进度，别让新项目顶着旧片号跑
        pid = items[0].get("id") if items else None
        if pid != self._run_pid:
            self._run_pid = pid
            self._group = {}
            self._stage_idx = -1
            self._refresh_group()
        self._snap = items
        running = next((x for x in self._snap if x.get("state") == "running"), None)
        pend = [x for x in self._snap if x.get("state") == "pending"]
        # v3.0.78：停止按钮只在真有条目在跑时出现（此前是「一直显示、空闲时置灰」，
        # 一颗用不上的灰按钮占着卡片位置）。
        self.btn_stop.setVisible(bool(running))
        if running:
            self._done_name = ""        # 有活干：清掉上一轮的「已完成：×××」
        # 重建排队行
        while self.pend_lay.count():
            it = self.pend_lay.takeAt(0)
            w = it.widget()
            if w is not None:
                w.deleteLater()
        for x in pend:
            row = QWidget(self.pend_box)
            rl = QHBoxLayout(row)
            rl.setContentsMargins(0, 0, 0, 0)
            rl.setSpacing(M.INLINE_GAP)   # 4：标签与「取消」按钮是同一行的紧邻元素
            lb = Lbl(CaptionLabel, "排队：%s" % x.get("name"), row)
            lb.setStyleSheet("color:#cfcfcf;")
            rl.addWidget(lb, 1)
            b = TTBtn(FluentIcon.CLOSE.icon(), parent=row)
            b.setToolTip("取消排队")
            b.installEventFilter(ToolTipFilter(b, 300, ToolTipPosition.TOP))
            pid = x.get("id")
            b.clicked.connect(lambda _c=False, _p=pid: self._cancel(_p))
            rl.addWidget(b, 0)
            self.pend_lay.addWidget(row)
        self.pend_box.setVisible(bool(pend))
        self._refresh_summary()
        if self._snap:
            self.show_card()
        else:
            self.reposition()

    def on_stage(self, pid, stage, i, total):
        if not self._snap or self._snap[0].get("id") != pid:
            return
        order = [k for k, _t in self.NODES]
        if stage in order:
            idx = order.index(stage)
            # v3.0.72：阶段「回退」= 换了一片天区（或换了一个项目）重新从头跑。
            # 此时上一片遗留的 done 圆点必须清掉，否则会出现「第 2 片正在筛选」
            # 却显示「对齐 / 叠加已完成」这种自相矛盾的画面。进度条一并归零。
            if idx <= self._stage_idx:
                self.nodes.reset()
                self.prog.setValue(0)
            self._stage_idx = idx
            for k in order[:idx]:
                self.nodes.set_state(k, "done")
            self.nodes.set_state(stage, "running")
        if total:
            self.prog.setRange(0, max(1, int(total)))
            self.prog.setValue(min(int(i), int(total)))
            # v3.0.74：带单位（帧 / 帧 / 条带），否则「9/31」无从判读
            self.msg_lb.setText("%s %d/%d %s" % (
                dict(self.NODES).get(stage, stage), int(i), int(total),
                self.STAGE_UNIT.get(stage, "")))
        self._refresh_summary()
        if self.isVisible():
            QTimer.singleShot(0, self._settle)   # v3.0.28：文案换行后底板跟着长

    def on_group(self, pid, info):
        """一键执行进入新的一片天区（`_ProjectWorker.sig_group`，v3.0.72）。

        `info` = {"seq": 第几片, "total": 共几片, "frames": 本片帧数}。
        只更新片号与帧数（阶段圆点由 `on_stage` 的「阶段回退」检测负责清空）。
        """
        if self._snap and self._snap[0].get("id") != pid:
            return
        self._group = dict(info or {})
        self._refresh_group()
        self._refresh_summary()
        if self.isVisible():
            QTimer.singleShot(0, self._settle)

    def on_project_done(self, pid, ok, msg, extra=None):
        # v3.0.99：末位 extra（dict，含 secs 耗时）只为对齐队列新签名，本卡不用它
        # v3.0.78：记下完成的项目名 —— 队列随即跑空（snapshot 变空），摘要行得靠它
        # 继续报「已完成：×××」，否则用户只看到一条结果数字、看不到是哪个项目。
        for _x in self._snap:
            if _x.get("id") == pid:
                self._done_name = _x.get("name") or ""
                break
        self._done_ok = bool(ok)
        if ok:
            for k, _t in self.NODES:
                self.nodes.set_state(k, "done")
        else:
            # 失败/中止：把当前 running 节点标 error（中止语义也走这里，
            # 详细区分留待后续「详细进度展示」设计）
            for k, _t in self.NODES:
                pass
            cur = next((k for k, _t in self.NODES), None)
            self.nodes.set_state(cur, "error")
        self.prog.setValue(self.prog.maximum())
        self.msg_lb.setText(str(msg or ""))
        self.btn_stop.setVisible(False)
        self._refresh_summary()
        self.show_card()

    # ---------------- 内部 ---------------- #
    def _refresh_summary(self):
        if self._snap:
            run = self._snap[0]
            txt = "正在处理：%s" % run.get("name")
            # v3.0.72：带上「第几片 / 共几片」。一键执行按拍摄坐标分 N 片串行跑，
            # 收起卡片时只剩这一行 —— 片号必须在这里，否则看不出在跑哪一片。
            g = self._group or {}
            if g and int(g.get("total") or 1) > 1:
                txt += " ｜ 第 %d/%d 片天区" % (int(g.get("seq") or 1),
                                               int(g.get("total") or 1))
            n = len(self._snap) - 1
            if n > 0:
                txt += "（另 %d 个排队）" % n
        elif self._done_name:
            # v3.0.78：队列跑空后接住「最近一个项目」——收起卡片时也看得出是谁完成了
            txt = "%s：%s" % ("已完成" if self._done_ok else "已中止",
                             self._done_name)
        else:
            txt = self.msg_lb.text() or "暂无任务"
        self.summary_lb.setText(txt)

    def _refresh_group(self):
        """刷新主体里那行「本片 N 帧素材」；没有分组信息时整行隐藏。"""
        g = self._group or {}
        if g and g.get("total"):
            self.group_lb.setText("本片 %d 帧素材" % int(g.get("frames") or 0))
            self.group_lb.show()
        else:
            self.group_lb.setText("")
            self.group_lb.hide()

    def reset_progress(self):
        """清空阶段圆点 / 进度条 / 片号 / 消息（开始新任务时由主窗口调用）。

        v3.0.72：原来这三行散在 MainWindow._run_pipeline 里；补上片号与阶段序号
        的复位后，改成一句话收在此处，免得以后再加状态时又漏清一处。
        """
        self.nodes.reset()
        self.prog.setValue(0)
        self.msg_lb.setText("")
        self._group = {}
        self._stage_idx = -1
        self._done_name = ""
        self._done_ok = None
        self._refresh_group()
        self._refresh_summary()

    def _cancel(self, pid):
        q = getattr(self._win, "pipeline_queue", None)
        if q is not None:
            q.cancel(pid)

    def _stop_running(self):
        if self._snap:
            self._cancel(self._snap[0].get("id"))
            self.btn_stop.setVisible(False)
            self.msg_lb.setText("正在停止…（当前断点处退出）")


def _seg_clear(seg):
    """取消一个 SegmentedWidget 的选中高亮（v3.0.82）。

    qfluentwidgets 的 Pivot / SegmentedWidget **没有**公开的「取消选中」接口 ——
    setCurrentItem() 只接受 items 里已有的 key，传别的值直接 return。但它的
    paintEvent 第一句就是 `if not self.currentItem(): return`：**没有当前项就不画
    高亮**。于是把 `_currentRouteKey` 置空、再把每一项 setSelected(False)，视觉上
    就是「这段导航不高亮」。设置页独立成段后，靠它做两段互斥。
    """
    try:
        for _k, item in getattr(seg, "items", {}).items():
            item.setSelected(False)
        seg._currentRouteKey = None
        seg.update()
    except Exception:
        traceback.print_exc()


# ====================================================================== #
# 主窗口
# ====================================================================== #
def _dark_palette():
    """深色调色板（v3.0.97：**唯一出处**）。

    启动前预热（`prime_dark_theme`）与运行时刷新（`_apply_app_palette`）共用同一份
    取值，避免两处各写一套颜色后走偏。
    """
    pal = QPalette()
    window = QColor(32, 32, 32)
    text = QColor(240, 240, 240)
    pal.setColor(QPalette.Window, window)
    pal.setColor(QPalette.WindowText, text)
    pal.setColor(QPalette.Base, QColor(32, 32, 32))
    pal.setColor(QPalette.AlternateBase, window)
    pal.setColor(QPalette.Text, text)
    pal.setColor(QPalette.Button, QColor(45, 45, 45))
    pal.setColor(QPalette.ButtonText, text)
    pal.setColor(QPalette.ToolTipBase, QColor(32, 32, 32))
    pal.setColor(QPalette.ToolTipText, text)
    return pal


def _apply_tooltip_style(app, dark=True):
    """应用级 QToolTip 配色（v3.0.58 的实现，v3.0.97 抽到模块级以便启动前复用）。

    在 Windows 上 QToolTip 的底色由**系统主题**决定（实测 #ffffe1 淡黄），
    `QApplication.setPalette` 里设的 ToolTipBase 并不会被它采纳——于是深色界面里
    到处弹淡黄 / 白色的框。这里用应用级样式表一次性根治：所有 `setToolTip` 的控件
    都跟主题。**只设 QToolTip 这一个选择器**，不碰任何 Fluent 控件。
    """
    try:
        tip_bg = "#2b2b2b" if dark else "#fbfbfb"
        tip_fg = "#e6e6e6" if dark else "#1a1a1a"
        tip_bd = "#4e4e4e" if dark else "#c8c8c8"
        rule = ("QToolTip{background-color:%s;color:%s;"
                "border:1px solid %s;border-radius:4px;"
                "padding:5px 8px;}" % (tip_bg, tip_fg, tip_bd))
        # 幂等：可能被多次调用，先摘掉旧规则再挂新的，
        # 否则样式表里会逐次堆积同样的 QToolTip 段（实测重复 3 次）。
        old = app.styleSheet() or ""
        keep = "".join(
            seg + "}" for seg in old.split("}")
            if seg.strip() and "QToolTip{" not in seg)
        app.setStyleSheet(keep + rule)
    except Exception:
        traceback.print_exc()


def prime_dark_theme():
    """v3.0.97：在**造窗口之前**就把深色落地。

    这套控件库的出厂默认主题是**浅色**（不跟随系统）。此前我们是在 MainWindow
    把所有页面都造完之后才 `setTheme(DARK)`，于是：

    1. 所有控件先按浅色被 polish / 上样式表，之后才被改回来；
    2. Windows 11 上 `FluentWindow` 构造时按当时的 `isDarkTheme()`（＝浅色）调用
       `setMicaEffect()`，把窗口玻璃底设成**浅色**；而 mica 生效时窗口自己
       **不画底**（`_normalBackgroundColor()` 返回全透明），整块背景交给系统合成
       ——启动瞬间露出的就是那片浅色毛玻璃。

    在 QApplication 建好、任何 QWidget 存在之前先 `setTheme`，上面两条一次消掉：
    控件从第一帧起就是深色，mica 的首次落地也直接是深色。幂等，可重复调用。
    """
    try:
        setTheme(Theme.DARK)
    except Exception:
        traceback.print_exc()
    app = QApplication.instance()
    if app is None:
        return
    try:
        app.setPalette(_dark_palette())
    except Exception:
        traceback.print_exc()
    _apply_tooltip_style(app, True)


class MainWindow(FluentWindow):
    """AstroImageFilter 主窗口（项目库 + 筛选识别 + 对齐堆栈 三个子页面）。"""

    def __init__(self):
        super().__init__()
        # v3.0.97：关掉 Win11 的 mica 系统背景，窗口表面改由程序自己涂不透明深色。
        # mica 生效时窗口不画底、整块交给系统合成，启动瞬间只能靠系统那层玻璃兜着；
        # 关掉之后 `_normalBackgroundColor()` 返回 `_darkBackgroundColor`(#202020)，
        # 走的是和 Win7 / Win10 **完全相同**的路径——三个系统一套行为，不再有分支。
        self._disable_mica()
        self.setWindowTitle("AstroImageFilter v%s —— 天文摄影照片识别 / 对齐堆栈"
                            % __version__)
        self._status_text = "就绪"
        # v3.0.11：项目库页挂在最前，作为进入项目的入口
        self.library_page = None
        if project_lib is not None:
            try:
                self.library_page = project_lib.ProjectLibraryPage(self)
                self.library_page.setObjectName("libraryPageQt")
                self.addSubInterface(self.library_page, FluentIcon.ALBUM,
                                     "① 项目库")
            except Exception:
                traceback.print_exc()
                self.library_page = None

        self.filter_page = FilterPageQt(self)
        self.filter_page.setObjectName("filterPageQt")
        self.addSubInterface(self.filter_page, FluentIcon.SEARCH, "② 筛选识别")

        self.stack_page = None
        if stack_qt is not None:
            try:
                self.stack_page = stack_qt.StackPageQt(self)
                self.stack_page.setObjectName("stackPageQt")
                self.addSubInterface(self.stack_page, FluentIcon.PHOTO, "③ 对齐堆栈")
            except Exception:
                traceback.print_exc()
                self.stack_page = None

        # v3.0.76：④ 全局设置页。筛选参数三档预设从「项目详情 → 处理卡齿轮」搬到
        # 这里——那份配置本来就落在 config_dir()/screen_presets.json、所有项目共用
        # 一套，入口挂在单个项目里语义对不上（用户要求「入口调整为全局」）。项目
        # 详情里只留「选哪一档」的下拉框。
        self.settings_page = None
        if settings_page_qt is not None:
            try:
                self.settings_page = settings_page_qt.GlobalSettingsPage(self)
                self.settings_page.setObjectName("settingsPageQt")
                self.addSubInterface(self.settings_page, FluentIcon.SETTING,
                                     "④ 全局设置")
            except Exception:
                traceback.print_exc()
                self.settings_page = None

        # v3.0.1：页面切换导航从「左侧导航栏」改为「窗口顶部横向导航栏」
        self._setup_top_navigation()

        # v3.0.78：手动筛选 / 手动堆栈的执行事件**不再注入**进度卡片
        # （用户：「自动处理的悬浮框里，会显示手动执行的消息，不需要显示」）。
        # 页面的 _fire_pipeline 是 getattr 调用，没有 hook 就静默跳过；手动执行的
        # 状态本来就在各自页面的状态栏上（_on_batch_done → set_status）。

        # v3.0.79：栈页手动堆栈**成功出片**后，把成品目录回调回来刷新项目封面。
        # 这是**新的**独立 hook（`_cover_hook`），与被停用的 `_pipeline_hook` 无关：
        # 它不碰进度卡片，只做「按输出目录找项目 → 更新封面」一件事。
        if self.stack_page is not None:
            try:
                self.stack_page._cover_hook = self._on_manual_stack_done
            except Exception:
                traceback.print_exc()

        # v3.0.24：后台自动处理队列 + 左下角进度浮层卡片。
        # 队列直接调引擎（pipeline_runner），不占筛选/堆栈页 worker；
        # 卡片只消费队列信号呈现**自动处理**进度。
        import pipeline_runner as plr
        self.pipeline_queue = plr.ProjectPipelineQueue(self)
        self.pipeline_card = PipelineCard(self)
        self.pipeline_queue.sig_snapshot.connect(self.pipeline_card.on_snapshot)
        self.pipeline_queue.sig_stage.connect(self.pipeline_card.on_stage)
        # v3.0.72：片天区信息（第几片 / 共几片 / 本片帧数）
        self.pipeline_queue.sig_group.connect(self.pipeline_card.on_group)
        self.pipeline_queue.sig_project_done.connect(
            self.pipeline_card.on_project_done)
        # v3.0.79：队列里某个项目跑完后，按规则自动更新它的封面（只在成功时）。
        self.pipeline_queue.sig_project_done.connect(
            self._on_pipeline_project_done)
        # v3.0.99：每个项目结束弹一条完成提示（多通道，逐条排队，不再互相覆盖）
        self.pipeline_queue.sig_project_done.connect(
            self._on_pipeline_done_toast)

        # v3.0.8：产品只保留深色配色方案，浅色分支与切换入口一并移除
        self._theme = "dark"
        self._start_maximized = True   # v3.0.3：默认启动即最大化（_load_config 会按配置覆盖）
        self._normal_geom = None       # v3.0.3：普通窗口几何（最大化时回写 config 用）
        self._load_config()
        self._apply_app_palette(self._theme)
        self.filter_page.input_edit.textChanged.connect(
            lambda _t: self._on_input_changed())
        # v3.0.11：配置读完后再决定启动页（项目库 / 上次停留的页面）
        self._goto_start_page()

    # ------------------------------------------------------------------ #
    # 状态栏
    # ------------------------------------------------------------------ #
    def set_status(self, text):
        self._status_text = str(text)
        for page in (self.library_page, self.filter_page, self.stack_page):
            lb = getattr(page, "status_lb", None)
            if lb is not None:
                try:
                    lb.setText(self._status_text)
                except Exception:
                    pass

    def geometry_str(self):
        """返回用于写盘的窗口几何（v3.0.3）。

        最大化 / 全屏时改取「普通窗口几何」：优先 Qt 记录的 normalGeometry()，
        它无效时（窗口从未以普通状态显示过，例如「启动即最大化」）退回启动时由
        _apply_geometry() 记下的 _normal_geom。否则会把最大化尺寸写进 config.json，
        使下次「还原窗口」直接变成全屏大小，并覆盖用户此前调整过的大小 / 位置。
        """
        if self.isMaximized() or self.isFullScreen():
            ng = self.normalGeometry()
            if ng.width() > 0 and ng.height() > 0:
                return "%dx%d+%d+%d" % (ng.width(), ng.height(), ng.x(), ng.y())
            g = getattr(self, "_normal_geom", None)
            if g is not None and g.width() > 0 and g.height() > 0:
                return "%dx%d+%d+%d" % (g.width(), g.height(), g.x(), g.y())
        g = self.geometry()
        self._normal_geom = QRect(g)      # 非最大化：顺手记住当前普通几何
        return "%dx%d+%d+%d" % (g.width(), g.height(), g.x(), g.y())

    def _on_input_changed(self):
        # v3.0.7：①页目录变化 → 同步给②页「指定目录」+ 刷新②页可用帧统计。
        # 原先只在②页「帧来源＝指定目录且输入框为空」时才同步，而默认档位是
        # 「识别结果 OK 帧」，于是目录永远带不过去；是否覆盖由 sync_from_filter()
        # 内部判断（用户手工挑过目录就不动）。
        path = self.filter_page.input_path()
        if self.stack_page is not None:
            try:
                self.stack_page.sync_from_filter(path)
                self.stack_page.refresh_source_info()
            except Exception:
                pass

    # ------------------------------------------------------------------ #
    # v3.0.79 自动封面更新（一键执行 / 手动堆栈成功后）
    # ------------------------------------------------------------------ #
    # ------------------------------------------------------------------ #
    # v3.0.99 完成提示（逐条 InfoBar + 批次汇总）
    # ------------------------------------------------------------------ #
    def _batch_reset_toast_tally(self):
        """开新一批前的统计复位：本批成功 / 中止（含失败）各几个、已通知几个。"""
        self._toast_batch_total = 0
        self._toast_batch_ok = 0
        self._toast_batch_bad = 0
        self._toast_batch_active = True    # 本批是否还在进行（最后一项未完成时不清零）

    def _pipeline_name_of(self, pid):
        """按 pid 从队列快照里取项目名；快照里没有（刚跑完就出队）时退回缓存。"""
        try:
            for _x in self.pipeline_queue.snapshot():
                if _x.get("id") == pid:
                    return _x.get("name") or ""
        except Exception:
            pass
        return (getattr(self, "_toast_name_cache", None) or {}).get(str(pid), "")

    def _pipeline_outdir_of(self, pid):
        """按 pid 取该项目的**输出目录**（给完成提示里的「打开输出目录」按钮用）。

        优先现查项目库（用户可能在排队期间改了输出目录），查不到再退回提交时
        缓存的（v3.1.4，同 `_toast_name_cache` 的理由：完成瞬间项目已出队）。
        取不到 / 空 → 返回 ""，提示条就不显示那个图标。
        """
        want = str(pid or "")
        if want:
            try:
                lst = getattr(self.library_page, "projects", None) or []
                for p in lst:
                    if str((p or {}).get("id") or "") == want:
                        d = str((((p or {}).get("output") or {})
                                 .get("dir")) or "").strip()
                        if d:
                            return d
            except Exception:
                pass
        return (getattr(self, "_toast_outdir_cache", None) or {}).get(want, "")

    def _open_path_in_explorer(self, folder):
        """用系统文件管理器打开目录（v3.1.4）。目录不存在时给人话提示。"""
        folder = (folder or "").strip()
        if not folder:
            return
        if not os.path.isdir(folder):
            try:
                InfoBar.warning("目录不存在",
                                "输出目录找不到了（可能还没生成或已被移动）：\n%s"
                                % folder, duration=3200,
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
            try:
                InfoBar.warning("打开失败", "无法打开目录：\n%s" % folder,
                                duration=3200, position=InfoBarPosition.TOP,
                                parent=self)
            except Exception:
                pass

    def _toast_add_open_dir_btn(self, bar, pid):
        """往完成提示条右侧塞一个「打开输出目录」文件夹图标（v3.1.4）。

        实现依据：qfw 1.11.3 的 `InfoBar` 内部有一个**空的 `widgetLayout`**
        （横向模式下位于正文右边、关闭按钮左边），且自带公开方法
        `addWidget(widget)` —— 正好是留给自定义控件的槽位。所以这里把 `InfoBar`
        工厂方法的返回值接住，再 `addWidget` 一个文件夹图标即可，外观与原生一致。

        取不到输出目录 → 不塞按钮（免得点了个空）。
        """
        out_dir = self._pipeline_outdir_of(pid)
        if not out_dir:
            return
        try:
            btn = TTBtn(FluentIcon.FOLDER, bar)
            btn.setToolTip("打开输出目录\n%s" % out_dir)
            try:
                btn.setToolTipDuration(4000)
            except Exception:
                pass
            btn.clicked.connect(
                lambda _=False, d=out_dir: self._open_path_in_explorer(d))
            bar.addWidget(btn)
        except Exception:
            pass

    def _on_pipeline_done_toast(self, pid, ok, msg, extra=None):
        """队列里一个项目结束 → 弹一条 InfoBar；本批全部跑完再补一条汇总。

        与卡片摘要行的分工：**卡片报「当前在跑什么」（状态位，会被覆盖），
        本槽报「谁完成了」（事件流，逐条不丢）**。此前只有前者，多个项目排队时
        前几个的完成根本看不到（用户反馈）。
        """
        if not hasattr(self, "_toast_batch_active"):
            self._batch_reset_toast_tally()

        # 名字：先用快照，快照里已出队就靠缓存（完成瞬间 _finish 已 _emit_snapshot，
        # 所以这里多半取不到，缓存由 ② 的 enqueue 侧在提交时就写好）
        name = self._pipeline_name_of(pid) or "未命名项目"

        # 耗时（队列 v3.0.99 起给；缺失就不报）
        secs = None
        try:
            secs = (extra or {}).get("secs")
        except Exception:
            secs = None
        dur = ""
        if isinstance(secs, (int, float)) and secs >= 0:
            _m = int(round(secs / 60.0))
            dur = ("　耗时 %d 分" % _m) if _m >= 1 else ("　耗时 %d 秒" % int(round(secs)))

        # 三态：成功 / 已中止 / 失败。stopped 与 ok=False 都走 warning 档，
        # 但文案区分开 —— 「中止」是用户主动停的，「失败」是有错。
        _low = str(msg or "")
        stopped = ("中止" in _low) or ("停止" in _low)
        if ok:
            title = "✓ %s 已完成" % name
            body = (_low or "处理完成") + dur
            cls, pos = InfoBar.success, InfoBarPosition.TOP
        elif stopped:
            title = "■ %s 已中止" % name
            body = (_low or "已中止") + dur
            cls, pos = InfoBar.warning, InfoBarPosition.TOP
        else:
            title = "✗ %s 失败" % name
            body = (_low or "处理失败") + dur
            cls, pos = InfoBar.error, InfoBarPosition.TOP

        try:
            _bar = cls(title, body, duration=6000, position=pos, parent=self)
            # v3.1.4：项目名右边加一个「打开输出目录」文件夹图标（只有**完成**才给；
            # 中止 / 失败时输出目录多半不完整，不给入口，免得误导）。
            if ok and _bar is not None:
                self._toast_add_open_dir_btn(_bar, pid)
        except Exception:
            pass

        # 批次统计
        self._toast_batch_total += 1
        if ok:
            self._toast_batch_ok += 1
        else:
            self._toast_batch_bad += 1

        # 本批最后一项：队列已空 → 补一条汇总，然后复位统计。
        # 判据用「队列里还有没有活」而不是计数，因为同一批可能被中途加塞。
        try:
            still_busy = bool(self.pipeline_queue.busy())
        except Exception:
            still_busy = False
        n_pend = 0
        try:
            n_pend = len([x for x in self.pipeline_queue.snapshot()
                          if x.get("state") == "pending"])
        except Exception:
            n_pend = 0
        if not still_busy and n_pend == 0 and self._toast_batch_total > 0:
            # 只在「本批不止一个」时才汇总，单项目完成不必再重复报一次
            if self._toast_batch_total > 1:
                t = "本批 %d 个项目已完成" % self._toast_batch_total
                if self._toast_batch_bad:
                    t += "（%d 成功 / %d 中止或失败）" % (
                        self._toast_batch_ok, self._toast_batch_bad)
                try:
                    InfoBar.info("本批处理结束", t, duration=5200,
                                 position=InfoBarPosition.TOP, parent=self)
                except Exception:
                    pass
            self._toast_batch_active = False

    def _on_pipeline_project_done(self, pid, ok, msg, extra=None):
        """一键执行队列里某个项目结束（`sig_project_done`）→ 成功才更新封面。

        **判定与执行都不在本文件**：`library_page.refresh_auto_cover_for_project`
        内部走 `pm.auto_cover_plan()`（保留自定义封面 / 跳过 / 更新三选一）。
        """
        if not ok:
            return
        fn = getattr(self.library_page, "refresh_auto_cover_for_project", None)
        if not callable(fn):
            return
        try:
            fn(pid)
        except Exception:
            traceback.print_exc()

    def _on_manual_stack_done(self, out_dir):
        """栈页手动堆栈成功出片 → 按**输出目录**反查项目并更新封面。

        栈页是独立页面、不知道"当前项目"是谁，所以只能按成品落点反查
        （`refresh_auto_cover_for_out_dir`）。找不到匹配项目就什么都不做。
        """
        if not out_dir:
            return
        fn = getattr(self.library_page, "refresh_auto_cover_for_out_dir", None)
        if not callable(fn):
            return
        try:
            fn(out_dir)
        except Exception:
            traceback.print_exc()

    def run_project_from_library(self, proj):
        """v3.0.24：一键执行本项目 → 后台队列执行（不跳页、不占页面 worker）。

        v3.0.16～v3.0.23 是「页面驱动」：把参数写进筛选/堆栈页、跳页、串联
        两个页面的 worker。v3.0.24 起改为独立后台执行器（pipeline_runner）：
        直接调识别/堆栈引擎，FIFO 串行队列，用户可连续提交多个项目排队处理，
        期间照常使用各页面。进度统一由左下角 PipelineCard 呈现。

        筛选输入目录只认帧组页「原始素材目录」（raw_dir，用户输入的最顶层
        地址；子文件夹递归由引擎处理，GUI 不做目录推断）。
        """
        if not isinstance(proj, dict):
            return
        raw = (proj.get("raw_dir") or "").strip()
        if not raw or not os.path.isdir(raw):
            try:
                InfoBar.error("缺少素材目录",
                              "请先在项目『帧组』区设置原始素材目录（最顶层文件夹）",
                              duration=3000, position=InfoBarPosition.TOP,
                              parent=self)
            except Exception:
                pass
            return
        name = proj.get("name") or "未命名"
        # v3.0.99：本批统计复位 + 缓存项目名 —— 完成瞬间该项目已出队，
        # 快照里取不到名字，只能提交时就记下来。队列每次真的跑空即视作新一批。
        if not getattr(self, "_toast_batch_active", False):
            self._batch_reset_toast_tally()
        if not hasattr(self, "_toast_name_cache"):
            self._toast_name_cache = {}
        if proj.get("id"):
            self._toast_name_cache[str(proj.get("id"))] = name
            # v3.1.4：同理由，把**输出目录**也提前缓存 —— 完成提示里那个
            # 「打开输出目录」图标按钮要用它。取不到就存空串，界面按「不显示图标」处理。
            try:
                _od = str(((proj.get("output") or {}).get("dir")) or "").strip()
            except Exception:
                _od = ""
            if not hasattr(self, "_toast_outdir_cache"):
                self._toast_outdir_cache = {}
            self._toast_outdir_cache[str(proj.get("id"))] = _od
        pos = self.pipeline_queue.enqueue(proj)
        self.pipeline_card.reset_progress()
        self.pipeline_card.show_card()
        try:
            if pos <= 1:
                InfoBar.info("开始执行",
                             "「%s」已开始自动处理：筛选识别 → 对齐 → 堆栈" % name,
                             duration=2600, position=InfoBarPosition.TOP, parent=self)
            else:
                InfoBar.info("已加入队列",
                             "「%s」排队第 %d 位，前一个项目完成后自动开始"
                             % (name, pos - 1),
                             duration=2600, position=InfoBarPosition.TOP, parent=self)
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # 主题
    # ------------------------------------------------------------------ #
    def apply_theme(self, name, save=False):
        """应用配色（v3.0.8：只保留深色，入参一律忽略）。

        保留 name / save 两个形参是为了不动既有调用点（配置回填、自检截图流程、
        主题刷新回调），但内部不再有浅色分支——任何时候都恒定应用深色。
        """
        name = "dark"
        self._theme = name
        setTheme(Theme.DARK)
        # 原生容器（ScroollArea 视口 / 参数容器 / 分栏）不在 styleSheetManager 内，
        # setTheme 不会更新它们，需手动同步调色板，否则深色下残留白底。
        self._apply_app_palette(name)
        # 主题切换后刷新表格配色与预览
        try:
            self.filter_page.refresh_table() if self.filter_page.rows else None
            self.filter_page._render_preview_now(reset=False)
        except Exception:
            pass
        for page in (self.library_page, self.filter_page, self.stack_page,
                     self.settings_page):
            fn = getattr(page, "refresh_theme_colors", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    traceback.print_exc()
        if save:
            self.save_config_now()

    # ------------------------------------------------------------------ #
    # v3.0.1 顶部横向导航（隐藏 FluentWindow 左侧导航栏）
    # ------------------------------------------------------------------ #
    def _setup_top_navigation(self):
        """隐藏左侧 NavigationInterface，在窗口顶部自建 SegmentedWidget 切换两页。"""
        # 1) 顶部导航条
        # v3.0.11：导航增到三项，项目库在最前（没有项目库模块时自动退回两项）
        self.nav_seg = SegmentedWidget(self)
        if self.library_page is not None:
            self.nav_seg.addItem("library", "① 项目库",
                                 lambda: self._switch_page("library"))
        self.nav_seg.addItem("filter", "② 筛选识别", lambda: self._switch_page("filter"))
        self.nav_seg.addItem("stack", "③ 对齐堆栈", lambda: self._switch_page("stack"))
        self.nav_top = QWidget(self)
        top_lay = QHBoxLayout(self.nav_top)
        top_lay.setContentsMargins(M.GAP_LG, M.GAP_SM, M.GAP_LG, M.GAP_SM)
        top_lay.setSpacing(M.GAP_MD)
        top_lay.addWidget(self.nav_seg, 0, Qt.AlignVCenter)
        top_lay.addStretch(1)
        # v3.0.82：④ 全局设置从导航组里摘出来，单独放在**最右端**（用户要求）。
        # 它是设置、不是工作流水线的一步，与①②③并列会让导航语义变模糊；右侧本来
        # 就空着（v3.0.8 移除明暗切换按钮后一直留白）。两段的高亮互斥由
        # _sync_nav_highlight() 统一处理。
        self.nav_set = None
        if self.settings_page is not None:
            self.nav_set = SegmentedWidget(self)
            self.nav_set.addItem("settings", "设置",
                                 lambda: self._switch_page("settings"))
            self.nav_set.setToolTip("全局设置（与所有项目共用的配置）")
            top_lay.addWidget(self.nav_set, 0, Qt.AlignVCenter)

        # 2) 隐藏左栏，把 stackedWidget 取出，套上「顶部导航 + 页面堆栈」再放回 widgetLayout
        self.navigationInterface.hide()
        self.navigationInterface.setExpandWidth(0)
        stacked = self.stackedWidget
        # v3.0.10：关掉页面堆栈的弹入动画。FluentWindow 的 stackedWidget 内部是
        # PopUpAniStackedWidget，注册页面时默认 deltaY=76，切页会把新页先放到
        # y=+76px 再用 300ms 弹回——看起来就是「整页下拉一下」。关掉后直接切换。
        try:
            stacked.setAnimationEnabled(False)
        except Exception:
            pass
        try:
            self.widgetLayout.removeWidget(stacked)
        except Exception:
            pass
        body = QWidget(self)
        body_lay = QVBoxLayout(body)
        body_lay.setContentsMargins(0, 0, 0, 0)
        body_lay.setSpacing(0)
        body_lay.addWidget(self.nav_top)
        body_lay.addWidget(stacked, 1)
        self.widgetLayout.addWidget(body)
        self._top_body = body

        self.nav_seg.setCurrentItem("filter")
        try:
            stacked.setCurrentWidget(self.filter_page, False)
        except TypeError:
            stacked.setCurrentWidget(self.filter_page)

    def _switch_page(self, key):
        """顶部导航切换页面，后续接口直接走 stackedWidget，不依赖左栏导航记录。"""
        # v3.0.26：从「项目库详情页」切走时，若配置有改动先问是否保存；
        # 用户取消则中止本次切换（导航高亮回到项目库）。
        lp = self.library_page
        if lp is not None and key != "library":
            try:
                if not lp.request_leave_detail():
                    try:
                        self.nav_seg.setCurrentItem("library")
                    except Exception:
                        pass
                    return
            except Exception:
                traceback.print_exc()
        if key == "stack":
            page = self.stack_page if self.stack_page is not None else self.filter_page
        elif key == "library":
            page = self.library_page if self.library_page is not None else self.filter_page
        elif key == "settings" and self.settings_page is not None:
            page = self.settings_page
        else:
            page = self.filter_page
            key = "filter"
        # v3.0.10：显式 popOut=False——即便动画开关被重新打开也不再产生位移。
        try:
            self.stackedWidget.setCurrentWidget(page, False)
        except TypeError:
            # 旧版 StackedWidget.setCurrentWidget 不接受 popOut 参数
            self.stackedWidget.setCurrentWidget(page)
        except Exception:
            traceback.print_exc()
        # v3.0.10：兜底复位——万一此前有动画把页面挪到 y=76 后被打断（动画 stop /
        # 快速连点），位置不会自己回位，这里显式归零，页面永远贴在 (0,0)。
        if page is not None:
            try:
                page.move(0, 0)
            except Exception:
                pass
        # v3.0.7：切到②/③页时按①页最新结果刷新「可用帧」与帧列表，
        # 否则转过去看到的是上次（或初始）的 0 帧；项目库页刷新封面统计。
        if page is not None and page is not self.filter_page:
            fn = getattr(page, "refresh_source_info", None)
            if callable(fn):
                try:
                    fn()
                except Exception:
                    pass
        if page is not None and self.library_page is not None and page is self.library_page:
            try:
                self.library_page.refresh()
            except Exception:
                pass
        # v3.0.82：两段导航互斥高亮（左侧①②③ / 右侧「设置」）——统一在这里收尾，
        # 免得每加一个切页入口就多一处判法。
        self._sync_nav_highlight(key)
        # v3.0.11：记住当前页，下次启动回到这里
        self._last_page = key

    def _sync_nav_highlight(self, key):
        """把「当前在哪一页」同步到顶部两段导航的高亮上（v3.0.82）。

        设置页独立成段后，两段必须**互斥**：在设置页时左侧不高亮、右侧高亮；回到
        工作页时相反。qfluentwidgets 的 SegmentedWidget 没有公开的「取消选中」接口，
        用模块级 _seg_clear() 处理。
        """
        try:
            if key == "settings":
                _seg_clear(self.nav_seg)
                if self.nav_set is not None:
                    self.nav_set.setCurrentItem("settings")
            else:
                if self.nav_set is not None:
                    _seg_clear(self.nav_set)
                if key in getattr(self.nav_seg, "items", {}):
                    self.nav_seg.setCurrentItem(key)
        except Exception:
            traceback.print_exc()

    # ------------------------------------------------------------------ #
    # v3.0.1 深色模式：原生容器调色板同步
    # ------------------------------------------------------------------ #
    def _apply_app_palette(self, name):
        """setTheme 不改 QApplication 调色板，这里手动同步，保证未注册 QSS 的原生容器
        （QScrollArea 视口 / 参数容器 / QFrame）在深色下不再残留白底。"""
        dark = (name == "dark")
        app = QApplication.instance()
        if dark:
            # v3.0.97：深色取值统一走 _dark_palette()（与启动前预热同一份）。
            pal = _dark_palette()
        else:
            pal = QPalette()
            # 浅色：还原系统标准调色板（避免残留上一次的暗色取值）
            if app is not None:
                try:
                    pal = app.style().standardPalette()
                except Exception:
                    pal = QPalette()
            else:
                pal = QPalette()
            pal.setColor(QPalette.Base, QColor(255, 255, 255))
            pal.setColor(QPalette.Window, QColor(243, 243, 243))
            pal.setColor(QPalette.WindowText, QColor(20, 20, 20))
            pal.setColor(QPalette.Text, QColor(20, 20, 20))
        if app is not None:
            app.setPalette(pal)
        self.setPalette(pal)
        # v3.0.58：原生悬停提示气泡统一深色。
        # 此前各处零散用 setToolTip（裸 Qt 原生提示），在 Windows 上 QToolTip 的
        # 底色由**系统主题**决定（实测 #ffffe1 淡黄），QApplication.setPalette 里
        # 设的 ToolTipBase 并不会被它采纳——于是深色界面里到处弹淡黄/白色的框
        # （v3.0.45 只把三处改成了 ToolTipFilter，治标不治本）。
        # 这里用应用级 QToolTip 样式表一次性根治：所有 setToolTip 的控件都跟主题。
        # v3.0.97：实现抽到模块级 _apply_tooltip_style()，启动前预热可复用同一份。
        if app is not None:
            _apply_tooltip_style(app, dark)
        # v3.0.41：顶层窗口开启「自动填充背景」。
        # Qt 的顶层窗口默认**不**用 QPalette.Window 绘制自身（调色板只被子控件
        # 继承），于是 showMaximized() 之后、子控件完成 polish / 布局之前，露出
        # 的是系统白底——用户看到的就是「主界面先全白一下」。打开自动填充后，
        # 窗口一出现即为深色。这里走调色板而不是 setStyleSheet：后者会整个替换
        # 掉 FluentWindow 自身的样式表，把 Fluent 控件打回 Qt 原生外观。
        self.setAutoFillBackground(True)
        # 页面内原生容器显式透出窗口背景
        for page in (self.filter_page, self.stack_page):
            for attr in ("scroll", "_param_panel", "_panel"):
                w = getattr(page, attr, None)
                if w is not None:
                    fn = getattr(w, "enableTransparentBackground", None)
                    if callable(fn):
                        try:
                            fn()
                        except Exception:
                            pass
        try:
            self.titleBar.update()
        except Exception:
            pass

    # ------------------------------------------------------------------ #
    # v3.0.97 启动底色：窗口表面恒由程序自己涂深色（Win7 / Win10 / Win11 一套行为）
    # ------------------------------------------------------------------ #
    def _disable_mica(self):
        """关掉 Win11 的 mica 系统背景（Win7 / Win10 上本就不生效，直接返回）。

        `FluentWidget.__init__` 默认 `setMicaEffectEnabled(True)`；开启后
        `_normalBackgroundColor()` 返回**全透明**，窗口自身那层 paintEvent 等于
        什么都没画，整块背景交给 DWM 的毛玻璃——系统还没把玻璃换成深色时，
        露出来的就是用户看到的白（最小化再还原会触发重新落地，所以那一下能恢复）。
        关掉后窗口按 `_darkBackgroundColor`(#202020) 自己涂满，与 Win10 表现一致。
        Windows 11 少一点点毛玻璃质感，但底色本来就是 #202020，肉眼几乎无差。
        """
        try:
            fn = getattr(self, "setMicaEffectEnabled", None)
            if callable(fn):
                fn(False)
        except Exception:
            traceback.print_exc()
        # 兜底：万一控件库改了实现、早退路径没把 _isMicaEnabled 置回 False，
        # 这里直接钉死，保证 _normalBackgroundColor() 一定走不透明分支。
        try:
            self._isMicaEnabled = False
        except Exception:
            pass

    def _confirm_dark_surface(self):
        """窗口首次显示时、首帧绘制**之前**再确认一遍表面（v3.0.97）。

        `setAutoFillBackground(True)` 管的是「paintEvent 尚未跑到那一帧」，而
        Fluent 窗口的底色是在 paintEvent 里按 `self.backgroundColor` 画的。
        这里把「原生句柄已创建 + DWM 状态已落地」之后再同步一次调色板并强制重绘，
        等于把「最小化再还原之后才变深色」那一下**主动提前**到启动时做掉，
        用户不需要再手动最小化。
        """
        try:
            self._disable_mica()
            self._apply_app_palette("dark")
            self.update()
            tb = getattr(self, "titleBar", None)
            if tb is not None:
                tb.update()
        except Exception:
            traceback.print_exc()

    def showEvent(self, event):
        # v3.0.97：只在**首次**显示时确认一次；此后最小化 / 还原不再重复这套。
        super().showEvent(event)
        if getattr(self, "_dark_surface_confirmed", False):
            return
        self._dark_surface_confirmed = True
        self._confirm_dark_surface()

    def resizeEvent(self, event):
        """左栏隐藏后标题栏不再需要为它留 46px 偏移。"""
        super().resizeEvent(event)
        try:
            self.titleBar.move(0, 0)
            self.titleBar.resize(self.width(), self.titleBar.height())
        except Exception:
            pass
        # v3.0.24：左下角进度浮层卡片随窗口重排
        card = getattr(self, "pipeline_card", None)
        if card is not None and card.isVisible():
            try:
                card.reposition()
            except Exception:
                pass

    # v3.0.8：toggle_theme() 随浅色模式一并移除（只保留深色，不再需要切换入口）

    # ------------------------------------------------------------------ #
    # 配置读写
    # ------------------------------------------------------------------ #
    def _load_config(self):
        cfg = load_config()
        self.apply_config(cfg)

    def apply_config(self, cfg):
        """把外部配置字典应用到两个页面（与旧 Tk 版键名一致，多余键忽略）。"""
        cfg = cfg if isinstance(cfg, dict) else {}
        if self.stack_page is not None:
            try:
                self.stack_page.apply_config(cfg.get("stack") if cfg else None)
            except Exception:
                traceback.print_exc()
        try:
            self.filter_page.apply_config(cfg or {})
        except Exception:
            traceback.print_exc()
        # 主题：v3.0.8 起只保留深色。config.json 的 "theme" 键照旧写入（保持向后
        # 兼容，旧配置也能直接载入），但读进来不再生效，一律按深色渲染。
        self.apply_theme("dark")
        # 窗口几何：按屏幕可用区钳制（尺寸不超可用区、位置不出屏幕）
        self._apply_geometry(cfg.get("geometry"))
        # v3.0.3：启动是否最大化。config.json 里没有 "maximized" 键（老配置 / 首次
        # 运行）一律默认最大化；用户取消最大化后关闭窗口会写回 False，下次按普通
        # 窗口启动并还原上面刚设好的尺寸与位置。
        mx = cfg.get("maximized") if isinstance(cfg, dict) else None
        self._start_maximized = True if mx is None else bool(mx)
        # 分栏位置（布局完成后再设）
        try:
            sash = int(cfg.get("sash"))
        except (TypeError, ValueError):
            sash = 0
        if sash > 100:
            QTimer.singleShot(300, lambda: self._set_sash(sash))
        if self.stack_page is not None:
            try:
                self.stack_page.refresh_source_info()
            except Exception:
                traceback.print_exc()
        # v3.0.11：上次停留的页面（只增键；缺失 / 非法一律 None，由 _goto_start_page
        # 决定默认页）。旧 config.json 没有这个键，行为不变（首次默认项目库）。
        lp = cfg.get("last_page") if isinstance(cfg, dict) else None
        self._last_page = lp if lp in ("library", "filter", "stack", "settings") else None

    def _goto_start_page(self):
        """启动页：优先上次停留的页面，首次运行进项目库（作为进入项目的入口）。"""
        key = str(getattr(self, "_last_page", "") or "")
        if key not in ("library", "filter", "stack", "settings"):
            key = "library" if self.library_page is not None else "filter"
        if key == "library" and self.library_page is None:
            key = "filter"
        # v3.0.82：高亮统一由 _switch_page() 收尾的 _sync_nav_highlight() 负责，
        # 这里不再重复设（此前对 "settings" 调 nav_seg.setCurrentItem 是空操作，
        # 设置页启动时左侧会残留高亮）。
        self._switch_page(key)

    def _set_sash(self, sash):
        try:
            sizes = self.filter_page._splitter.sizes()
            total = sum(sizes)
            if total > sash:
                self.filter_page._splitter.setSizes([sash, total - sash - sizes[2], sizes[2]])
        except Exception:
            pass

    def _apply_geometry(self, geo):
        """窗口几何：尺寸与位置一律钳制到屏幕可用区（修复跑到屏幕外 / 超大）。"""
        screen = QGuiApplication.primaryScreen()
        avail = screen.availableGeometry() if screen else QRect(0, 0, 1440, 940)
        parsed = parse_geometry(geo) if geo else None
        if not parsed:
            w = min(1520, avail.width() - 40)
            h = min(940, avail.height() - 40)
            self.resize(max(900, w), max(620, h))
            self._normal_geom = QRect(self.geometry())
            return
        w, h, x, y = parsed
        w = max(900, min(int(w), avail.width()))
        h = max(620, min(int(h), avail.height()))
        if x is None or y is None:
            self.resize(w, h)
            self._normal_geom = QRect(self.geometry())
            return
        x = max(avail.left(), min(int(x), avail.right() - w))
        y = max(avail.top(), min(int(y), avail.bottom() - h))
        self.setGeometry(x, y, w, h)
        # v3.0.3：记下「普通窗口几何」，供最大化时回写 config（见 geometry_str）
        self._normal_geom = QRect(self.geometry())

    def collect_config(self):
        cfg = self.filter_page.collect_config()
        cfg["theme"] = self._theme
        cfg["geometry"] = self.geometry_str()
        cfg["maximized"] = bool(self.isMaximized())   # v3.0.3：记住是否最大化启动
        # v3.0.11：只增键——记住上次停留的页面，下次启动直接回到那里
        cfg["last_page"] = str(getattr(self, "_last_page", "filter") or "filter")
        if self.stack_page is not None:
            try:
                cfg["stack"] = self.stack_page.collect_config()
            except Exception:
                traceback.print_exc()
        return cfg

    def save_config_now(self):
        save_config(self.collect_config())

    def closeEvent(self, ev):
        # v3.0.26：停在项目详情页且有未保存改动时，先问是否保存（取消则不关窗）
        lp = getattr(self, "library_page", None)
        if lp is not None:
            try:
                if not lp.request_leave_detail():
                    ev.ignore()
                    return
            except Exception:
                traceback.print_exc()
        try:
            self.save_config_now()
        finally:
            super().closeEvent(ev)

    # ------------------------------------------------------------------ #
    # 自检（仅命令行 --selftest 触发，正常使用不涉及）
    # ------------------------------------------------------------------ #
    def selftest_shots(self, out_dir):
        """输出截图（每页一张），完成后退出。v3.0.8 起只有深色一套。"""
        os.makedirs(out_dir, exist_ok=True)
        # v3.0.8：只保留深色配色，浅色截图步骤随之取消
        steps = [("dark", self.filter_page, "01_筛选识别.png"),
                 ("dark", self.stack_page, "02_对齐堆栈.png")]
        queue = list(steps)
        done = []

        def shot():
            if not queue:
                self.set_status("截图完成：%d 张" % len(done))
                print("SHOTS_DONE", json.dumps(done, ensure_ascii=False))
                QTimer.singleShot(300, QApplication.quit)
                return
            theme, page, name = queue.pop(0)
            if theme != self._theme:
                self.apply_theme(theme)
            if page is not None:
                self.switchTo(page)
            QTimer.singleShot(700, lambda: capture(theme, page, name))

        def capture(theme, page, name):
            try:
                pix = self.grab()
                path = os.path.join(out_dir, name)
                pix.save(path)
                done.append(path)
                print("SHOT", path, pix.width(), pix.height())
            except Exception as e:
                print("SHOT_FAIL", name, e)
            QTimer.singleShot(250, shot)

        QTimer.singleShot(1200, shot)

    def selftest_filter(self, input_dir, limit, out_json, shot_path=""):
        """真实跑一次筛选识别流程，完成/失败后打印结果并退出。"""
        self.switchTo(self.filter_page)
        if input_dir:
            self.filter_page.input_edit.setText(input_dir)
        self.filter_page._test_limit = int(limit or 0)
        self.filter_page.worker_box.setCurrentText("自动")

        def on_done(*_a):
            result = {
                "files": len(self.filter_page.files),
                "rows": len(self.filter_page.rows),
                "ok": sum(1 for r in self.filter_page.rows if r.get("verdict") == "OK"),
                "bad": sum(1 for r in self.filter_page.rows if r.get("verdict") == "BAD"),
                "err": sum(1 for r in self.filter_page.rows if r.get("verdict") == "ERROR"),
                "status": self.filter_page.status_lb.text(),
                "stat": self.filter_page.stat_lb.text(),
                "sample": [{"file": os.path.basename(r.get("path", "")),
                            "verdict": r.get("verdict"),
                            "n_stars": r.get("n_stars"),
                            "fwhm": round(float(r.get("mean_fwhm") or 0.0), 3)}
                           for r in self.filter_page.rows[:8]],
            }
            print("FILTER_DONE", json.dumps(result, ensure_ascii=False))
            if out_json:
                try:
                    with open(out_json, "w", encoding="utf-8") as f:
                        json.dump(result, f, ensure_ascii=False, indent=2)
                except Exception:
                    pass
            if shot_path:      # 自检用：留存实跑完成后的界面截图
                try:
                    os.makedirs(os.path.dirname(shot_path), exist_ok=True)
                    if self.grab().save(shot_path):
                        print("FILTER_SHOT", shot_path)
                except Exception:
                    pass
            QTimer.singleShot(400, QApplication.quit)

        self.filter_page._worker_done_hook = on_done
        try:
            self.filter_page._worker.sig_done.disconnect()
        except Exception:
            pass
        QTimer.singleShot(1500, self.filter_page.start_batch)

        def wait():
            if not self.filter_page.running and self.filter_page.rows:
                on_done()
                return
            QTimer.singleShot(800, wait)

        self.filter_page._stat_timer.start()
        QTimer.singleShot(2500, wait)

    def selftest_stack(self, input_dir, limit, out_dir, out_json, shot_path="",
                       png_only=False):
        """真实跑一次对齐堆栈流程（成品落到 out_dir），完成后打印并退出。

        png_only=True 时只写盘一张 PNG 预览（不写 FITS），用于自检时控制体积。
        """
        if self.stack_page is None:
            print("STACK_DONE", json.dumps({"error": "stack_page_qt 未加载"},
                                          ensure_ascii=False))
            QApplication.quit()
            return
        sp = self.stack_page
        self.switchTo(sp)
        if input_dir:
            sp.src_box.setCurrentText("指定目录")
            sp.src_dir_edit.setText(input_dir)
        sp._test_frame_limit = int(limit or 0)
        sp.out_custom_sw.setChecked(True)
        sp.out_dir_edit.setText(out_dir)
        sp.save_fits_sw.setChecked(not png_only)
        sp.save_png_sw.setChecked(bool(png_only))
        sp.save_rep_sw.setChecked(False)
        sp.clean_proc_sw.setChecked(True)
        if png_only:
            sp._extra_params = {"save_fits16": False}      # 自检用：不额外写 16 位 FITS
        sp._sync_src_state()
        sp._sync_out_state()
        sp._sync_proc_state()
        os.makedirs(out_dir, exist_ok=True)

        def poll():
            if not sp._running and (sp._results or sp.ptext.text().startswith("失败")):
                ok = [r for r in sp._results if r and r.get("ok")]
                result = {
                    "segments": len(ok),
                    "used": int(ok[0].get("used", 0)) if ok else 0,
                    "dropped": int(ok[0].get("n_dropped", 0)) if ok else 0,
                    "align_strategy": (ok[0].get("align_strategy") if ok else ""),
                    "out_fits": (ok[0].get("out_fits") if ok else ""),
                    "summary": sp.ptext.text(),
                    "log_tail": sp.log_txt.toPlainText().splitlines()[-14:],
                }
                result["out_png"] = (ok[0].get("out_png") if ok else "")
                print("STACK_DONE", json.dumps(result, ensure_ascii=False))
                if out_json:
                    try:
                        with open(out_json, "w", encoding="utf-8") as f:
                            json.dump(result, f, ensure_ascii=False, indent=2)
                    except Exception:
                        pass
                if shot_path:      # 自检用：留存实跑完成后的界面截图
                    try:
                        os.makedirs(os.path.dirname(shot_path), exist_ok=True)
                        if self.grab().save(shot_path):
                            print("STACK_SHOT", shot_path)
                    except Exception:
                        pass
                QTimer.singleShot(500, QApplication.quit)
                return
            QTimer.singleShot(1000, poll)

        QTimer.singleShot(1500, sp.start)
        QTimer.singleShot(3000, poll)


# ====================================================================== #
# 入口
# ====================================================================== #
def _parse_argv(argv):
    args = {"selftest": "", "out_dir": "", "input": "", "limit": "0", "json": "",
            "shot": "", "png_only": False}
    i = 0
    while i < len(argv):
        a = argv[i]
        if a == "--selftest" and i + 1 < len(argv):
            args["selftest"] = argv[i + 1]
            i += 2
        elif a == "--out-dir" and i + 1 < len(argv):
            args["out_dir"] = argv[i + 1]
            i += 2
        elif a == "--input" and i + 1 < len(argv):
            args["input"] = argv[i + 1]
            i += 2
        elif a == "--limit" and i + 1 < len(argv):
            args["limit"] = argv[i + 1]
            i += 2
        elif a == "--json" and i + 1 < len(argv):
            args["json"] = argv[i + 1]
            i += 2
        elif a == "--shot" and i + 1 < len(argv):
            args["shot"] = argv[i + 1]
            i += 2
        elif a == "--png-only":
            args["png_only"] = True
            i += 1
        else:
            i += 1
    return args


def main():
    if sys.platform == "win32":
        try:                       # 任务栏图标按进程聚合显示
            import ctypes
            ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
                "AstroImageFilter.Qt.3")
        except Exception:
            pass
    # v3.0.70：日志出口初始化。① 注入**权威** config_dir（就用本文件已有的那个，
    # 不另起一套口径）；② 装全局崩溃兜底 —— 此前 Qt 版一个都没装，任何没被主动
    # 接住的异常都会静默消失（pythonw 启动时连控制台都没有），这正是「失败被当成
    # 成功」能瞒过去的帮凶之一。
    applog.configure(config_dir=config_dir(), app_version=__version__)
    applog.install_crash_handler()
    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough)
    app = QApplication(sys.argv)
    # v3.0.97：**造窗口之前**先把深色落地。控件库出厂默认是浅色主题，晚了会被
    # 先按浅色构造一轮（Win11 上还会连带把 mica 玻璃底落成浅色），这正是
    # 「启动先白一下」的根。详见 prime_dark_theme()。
    prime_dark_theme()
    win = MainWindow()
    # v3.0.3：默认启动即最大化。showMaximized() 由系统按「屏幕可用区」铺满，
    # 任务栏不被遮挡；此前 _apply_geometry() 设好的普通尺寸 / 位置会被 Qt 记为
    # normalGeometry，用户点「还原」即可回到原来的大小与位置。
    if getattr(win, "_start_maximized", True):
        win.showMaximized()
    else:
        win.show()
    args = _parse_argv(sys.argv[1:])
    if not args["selftest"]:
        print("AstroImageFilter v%s（Qt/Fluent GUI）—— 识别引擎 astro_image_filter 未改动；"
              "堆栈引擎 astro_stack v1.19.0（新增天光背景归一化，默认关闭，"
              "关闭时与 v1.18.0 逐位一致）" % __version__)
        print("配置：%s" % config_path())
    if args["selftest"] == "shots":
        win.selftest_shots(args["out_dir"] or os.path.join(os.getcwd(), "shots"))
    elif args["selftest"] == "filter":
        win.selftest_filter(args["input"], args["limit"], args["json"], args["shot"])
    elif args["selftest"] == "stack":
        win.selftest_stack(args["input"], args["limit"],
                           args["out_dir"] or os.path.join(os.getcwd(), "stack_out"),
                           args["json"], args["shot"], args["png_only"])
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
