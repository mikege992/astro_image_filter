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

# ---------------------------------------------------------------------------
# 包初始化：先保证项目根在 sys.path 上（子模块要 import 同目录的
# astro_image_filter / stack_page_qt / project_model …），再逐个装子模块，
# 最后把它们的全部名字再导出到包命名空间。
#
# 调用方无需任何改动——`import astro_gui as gui` / `gui.xxx` 照旧可用；
# 顶层入口 `astro_filter_gui_qt.py` 是薄壳，原命令行用法也不变。
#
# ⚠️ 子模块里的名字在**各子模块内部**绑定。若要用「替换类/函数」的方式打桩，
#    必须打到使用它所在的子模块（如 gui.mainwindow.MainWindow）。
# ---------------------------------------------------------------------------
import os as _os
import sys as _sys

_ROOT = _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__)))
if _ROOT not in _sys.path:
    _sys.path.insert(0, _ROOT)

from .version import __version__          # noqa: E402

from . import (config, entry, filterpage, mainwindow,  # noqa: E402,F401
               pipeline, preview, styles, theme, trash, workers,
               _optional)

_SUBMODULES = (config, trash, styles, preview, workers,
               filterpage, pipeline, theme, mainwindow, entry)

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
