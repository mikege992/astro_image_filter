#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AstroImageFilter · 项目库数据层（v3.0.11 新增）

职责：项目列表的读写、默认模板、字段补齐、统计计算、封面缓存路径。
只做数据，不含任何 Qt 依赖——界面层在 `project_lib_qt.py`。

存储位置
--------
`config_dir()/projects.json`，与 `config.json` 同目录：
Windows `%APPDATA%\\AstroImageFilter\\projects.json`，
自检时由环境变量 `ASTRO_FILTER_CONFIG_DIR` 隔离（与 config.json 同一套规则）。

v3.1.66 起用户可以把整个数据目录搬到别处（D 盘 / 移动硬盘 / 网盘同步目录）：
默认位置留一张指针 `datadir.json`，`config_dir()` 优先读它。指针指向的目录
不可用时自动退回默认位置。搬家 / 备份 / 恢复 / 素材路径重写见 `datadir.py`。

设计约束（沿用项目铁律）
------------------------
- R4：键名与取值口径**只增不改**；读盘时逐项补齐缺失键，缺失/非法一律回退默认值，
  非法值不写盘。
- R10：与堆栈页口径一致——下面 STACK_* / REF_* 等取值表与 `stack_page_qt.py`
  的取值表**逐项相同**（这里独立定义一份，避免界面数据层反向依赖重型页面模块）。

修订记录
--------
v3.1.77 2026-10-22  项目信息摘要的数据层（用户：「素材累计…堆栈累计…拍摄者」）。
  · `stackresult.py` 新增 `project_summary(proj)`（摘要行与「详细」窗口**共用**这一份）、
    `scan_stack_products(proj)`（扫输出目录成品，按 `_g<N>` 每个天区取最新一份，
    读头 `NCOMBINE × EXPTIME`，带 mtime 缓存）、`contributor_of(path, root)`（从素材
    路径的第一级文件夹推拍摄者，去序号取第一段；`lights` 这类帧类型名 → 留空）。
  · 堆栈累计三级退让：成品头 → `stack_result.json`（`frame_count/stack_seconds`，
    成品删了也能报）→ 0。**不解析日志**：`OK x` 帧数 ≠ 堆进成品的帧数。
  · ⚠️ 成品对「当前第几片」只能靠头里的 `REFFRAME`；`_g<N>` 是历史序号，不是片号。
v3.1.76 2026-10-22  扫描不再把后期处理文件当素材（用户：「扫描会把后期处理的过程文件或者
  jpg、png 文件也扫入帧组，能不能自动剔除掉」）。`stack/L_00008.fit` 与真素材
  `L_00108.fit` 是同一套命名，靠文件名永远分不出来 —— 判据只能是**所在目录**。
  · `paths.py`：新增 `SCAN_SKIP_DIRS`（stack / stacked / process / process_files /
    aligned / registered / converted / debayer / drizzle / integrated / 旧成品 / 成品）
    与 `SCAN_SKIP_EXTS`（png / jpg / jpeg / tif / tiff）。`SCAN_EXTS` **不动** ——
    ③ 对齐堆栈页仍按自己的 `DEFAULTS_EXT` 收帧（行星月面的 PNG/TIFF 要用）。
  · `frames.py`：新增 `is_ignored_source(path, root)`（**唯一判据出口**）与
    `skip_walk_dir(name)`；`scan_frames()` 的 `os.walk` 整目录剪枝 + 扩展名过滤；
    `find_first_fits()` 同步剪枝（新建项目探设备型号不再从 stack/ 里读成品）。
    ⚠️ 判据只比「相对素材根目录的路径段」，素材根本身叫 stack 时不会整个跳掉。
v3.1.66 2026-10-19  数据目录可搬家 / 可备份（用户：「把拍摄项目保存信息的位置留下入口，
  方便用户寻找或者另外找个地方保存，如果用户重装电脑也不会丢失项目信息」）：
  · `paths.py`：`config_dir()` 改为「环境变量 → 自定义（可用时）→ 平台默认」。
    自定义位置记在**默认位置**的指针 `datadir.json`（`{"data_dir": "D:/..."}`）——
    指针不能跟着数据搬，否则搬完没人知道新位置。新增 `default_config_dir()` /
    `datadir_pointer_path()` / `custom_data_dir()` / `data_dir_state()` /
    `set_data_dir()` / `reset_config_dir_cache()`。指针指向的目录不可用时（移动硬盘
    没插）自动退回默认位置，不让软件打不开。
  · 新增模块 `datadir.py`：`migrate_data_dir()`（搬家）/ `backup_to()`（备份）/
    `restore_from()`（恢复，先自动备份现有数据）/ `rewrite_prefix()`（素材路径前缀
    批量替换，治换电脑后盘符变化）/ `suggest_old_root()` / `dir_usage()`。
    项目库一律「读成内存 → 改 → 原子写」，不直接拷文件（避免拷到半截 JSON）。
v3.1.65 2026-10-19  全面体检，本包侧 4 处：
  · `grouping.split_session_into()`：碎片簇合并写错（`clusters[j] = clusters[j] +
    clusters.pop(i)` 先取后按旧下标赋值）→ 特定输入直接 IndexError，改为先加再 pop；
  · `grouping._payload_pointing()` / `_payload_path()`：payload 末位不一定是路径
    （老数据 / 外部调用），加 `_looks_like_path()` 判据，先看第 4 位路径再看第 1 位；
  · `grouping.detect_pointing_split()`：删掉没人读的 O(n²) `max_offset_px` 计算
    （7898 帧实测约 18 秒），字段保留为 0；
  · `frames._fits_card_value()`：FITS 卡片值只在**引号外**遇 `/` 才截注释，
    修 `FILTER = 'UV/IR Cut'` 被截成 `'UV`。
v3.1.64 2026-10-18  帧组备注按**当前位置**重编「第N片 / 共M片」（用户：「手动分组之后，帧组
  里的备注和漂移预览图里不一致，备注不应该按天区 1片、2片、3片 备注吗？」）。根因＝备注是
  「分组那一刻」写死的一句话（自动写「第7片 / 共11片」、手动写「手动合并 2 组，共 709 帧」），
  而漂移图是按**当前行序**现算组号 —— 合并 / 拆分之后两边必然对不上。
  · 新增 `grouping.renumber_sessions(sess)`（**唯一出口**）：按行序重写备注，编号与漂移图
    同一个序、同一个叫法；只剩一组仍写「单天区」（v3.1.14 口径）；「未参与分组」的杂项行
    不参与编号；合并 / 拆分的来历存 `edit` 字段、附在括号末；老项目首次重编号时用
    `_EDIT_RE` 从旧备注里捞出这段来历，升级不丢信息。
  · `merge_sessions()` / `split_session_into()` 不再自己拼 note，一律 `return renumber_sessions(out)`。
v3.1.61 2026-10-18  **让「重新分组」不用再逐帧读盘**（用户：「如果原帧数量很多，按下重新
  分组按钮之后，程序会卡住」）。实测：7898 帧冷读 72.5 s、坐标在手聚簇 0.04 s。
  · `frames.py`：新增 `size_from_cards()` / `pointing_from_cards()`；
    `scan_frames()` **扫描时顺手把 `ra/dec/fov_x/fov_y` + `naxis1/naxis2` 存进帧记录**
    （头本来就已读完，零额外开销）。另加共享的**画幅记忆** `cached_size()/remember_size()`
    —— 坐标与分组前两级从此共读一次盘。
  · `grouping.py`：新增 `pointing_of_frame(f)`（**优先用存档坐标**，缺了才读盘）与
    坐标记忆 `cache_pointing()/clear_pointing_cache()`；`frame_pointing()` 命中记忆直接返回；
    `split_sessions_by_pointing()` 加 `on_progress(done,total)`；`detect_pointing_split` /
    `_pointing_buckets` / `split_session_into` / 未分组分支全部改走新入口，
    前两级键统一用 `group_key_of_frame()`（有 `naxis1/2` 就零 IO）。
  · `stackresult.py`：`_size_filter_key()` 先问 `cached_size()`，再加一层进程内记忆。
  ⚠️ 记忆只按路径做键、不查 mtime（原始帧只读，内容不会变）；换素材 / 重扫时由
    界面调 `clear_pointing_cache()` + `clear_size_cache()` 一把清掉。
v3.1.60 2026-10-18  `model.py` 加一个顶层键 **`sessions_manual`**（bool，默认 False）：
  用户手动合并 / 拆分过帧组就置真，一键执行据此**不再按坐标重算分组**。
  同时 `normalize_project()` 把它归一成 bool —— 库里手改成 `"0"` / 空串时
  不能被 `if proj.get(...)` 当成真（`""` 会静默失效、`"0"` 会静默生效，两头都错）。
  置位 / 清除的调用点全在界面层（`project_lib_qt/detail/`），数据层不认识界面。
v3.1.58 2026-10-18  新增**手动合并 / 拆分**（用户：「这个功能是给用户更自由的对原始帧组
  进行划分」）。`grouping.py` 两个新函数，都是**纯内存、不碰硬盘**：
    · `merge_sessions(sessions, indices)` → `(新 sessions, 错误串)`。多组并一组；
      画幅或滤镜不一致**返回错误串**（界面据此把「合并」按钮置灰）——理由与三级分组
      同源：混画幅叠出来画布取并集、成品边缘出黑边；属性取帧数最多的那组，位置＝
      最靠前的那个，同一帧只留一份。
    · `split_session_into(session, n_groups, tol_pct)` → `(新分组列表, 错误串)`。
      按**坐标聚簇**拆（用户选定，不是按日期、不是平均分）：先用当前门槛聚自然簇，
      多了合并质心最近的、少了把跨度最大的沿主轴二分；碎片簇（< 平均 1/4）先并进
      最近的簇（否则 107 帧拆 2 组会得到「1 帧 + 106 帧」）；读不到坐标的帧并进第
      1 组，不丢。
    · 两者共用 `_session_from_frames()` 重算 count / 日期区间 / 目录概览 / note，
      并**丢掉旧的 ra/dec**（成员变了，留旧质心只会误导）。
  ⚠️ 口径：手动结果只落在 `proj["sessions"]`，点「扫描 / 重新分组」会按坐标重算
  （用户定的「重扫即覆盖」，界面操作后提示一句）。
  护栏：`_selftest_3058_groupedit.py`（23 项，坐标伪造、不读真 FITS）。
v3.1.49 2026-10-17  分组结果补「每组漂移 / 覆盖率」（扫描结果弹窗改用表格，见
  `project_lib_qt/detail/scan.py`）。`detect_pointing_split()` 的每个 cluster 新增：
    · span_x / span_y：组内 X / Y 方向**跨度**（度），口径与 `cluster_by_pointing`
      完全一致（以簇内第一帧为基准取带符号赤经差 ×cosδ、赤纬差，跨度 = max−min）；
    · fov_x / fov_y：该组视场（度），取组内第一帧能算出的值（算不出退回全局基准）；
    · drift_x_pct / drift_y_pct：跨度占视场宽 / 高的百分比（用户要的就是这个口径，
      与门槛同一把尺，一眼看出这道门槛把哪几片分开了）；
    · cover：**组内覆盖率**＝（1−跨度x/视场宽）×（1−跨度y/视场高），夹 0~1，
      即这一片堆出来最保守还能保住的画幅（相对单帧）。
  ⚠️ 只**加返回字段**，不改分组结果 → 不动 `GROUP_ALGO` 版本号。
v3.1.46 2026-10-17  堆栈累计时长**只加不减**（用户：「项目摘要里的两个时间好像不对」）：
  1. 症状：NGC 1499 马赛克摘要显示「8817 帧 · 86.3h/143.7h」，前面那个 86.3h
     说不通 —— 素材 143.7h 是对的（8426×60s + 391×30s），堆栈那半边偏小。
  2. 根因：`merge_stack_result` 一直拿**合并后的全部帧重算**积分时长，而重算时
     素材已被搬走 / 删除的帧（该项目 9362 条记录里有 3658 条路径不存在，含 1401
     条老 `K:` 盘路径）曝光读不到 → 按 0 计 → 累计值随时间**越堆越少**。
  3. 修法：合并时只算**本次新增**的帧（`new_only`），加在旧值上；同一批帧重复
     并入不重复计时。旧记录没写 `stack_seconds` 时仍走全量重算（老文件兼容）。
  4. 现存坏值一次性重算：NGC 1499 86.31h → 83.89h（＝现在还能核对上的 5704 帧）。
     ⚠️ 这是**下限**：那 3658 帧的时长已无从恢复，重跑堆栈只会把还没堆过的素材加上去。
v3.0.84 2026-10-06  判据卡片**分区**（用户：「全局设置界面展开后，不要将全部内容平铺铺满
                    整个页面……采用分区、折叠、分组或渐进式展示等方式控制信息密度」）：
  1. 新增 `SCREEN_JUDGE_SECTIONS`：六张判据卡 + 检测基础卡按「看什么」归到**三区**
     （星点形态 / 画面整体 / 检测基础）。界面照它分区渲染，**分区只在这一处定义**。
  2. `SCREEN_JUDGE_CARDS` 每项前面补一个**稳定卡片键**（stars / fwhm / sat / elong /
     trail / sky），`SCREEN_BASE_CARD` 补 `basic` —— 分区表按键引用卡片，不按标题
     （标题是给人看的文案，随时可能改）。
  3. 新增两条 assert：分区表展平的键集合必须与卡片表**不重不漏**（漏挂一张卡、
     或同一张卡挂进两个区，都会在导入时直接报错）。
  4. 新增**全局设置文件** `settings.json` 的读写口：`settings_path()` /
     `load_settings()` / `save_settings()` / `get_ui_state()` / `set_ui_state()`。
     与 `screen_presets.json` 分开——那个只装三档筛选参数、且用「只落与出厂默认
     不同的项」的差异写法，不适合塞普通键值。**取值只走这几个函数**，别处不许
     自己 open 配置文件。现有第一个使用方：设置页记住「哪些分区被用户收起了」。
v3.0.81 2026-10-06  过程文件（含项目日志）统一落 `<素材目录>\\process_files`
                    （用户：「过程文件单独占一个子文件夹，包括项目日志」）：
  1. 新增 **唯一出口** `process_dir_of(proj)`：项目设了 `output.process_dir`
     就用它，没设则 `<素材目录>\\process_files`（素材目录 = `raw_dir`，缺则
     帧组首个亮帧所在文件夹 —— 与引擎空 `process_dir` 的兜底一致）。
  2. `default_process_dir()` 降为它的旧名别名；`screen_cache_path()` /
     `stack_result_path()` 一律改走它 —— 筛选缓存与堆栈结果不再散在素材目录根。
  3. 新增 `migrate_process_dir(proj)`：v3.0.47 曾把 `output.process_dir` 写成
     **素材目录本身**（引擎规矩是「填了就直接用、不再套子目录」→ 过程文件散在
     素材目录根）。打开详情页时把这种「旧自动值」修正为 `<素材目录>\\process_files`，
     **用户手填的其它目录一律不碰**。
  4. 背景：引擎 `astro_stack` v1.13 起就默认落 `<源帧文件夹>\\process_files`，
     是 v3.0.47 的自动填值把它顶掉了。
v3.0.79 2026-10-06  自动封面更新（用户：「自动处理完成后自动为项目更新封面：从最新
                    的预览图中选取一张更新为项目封面」）。**判定只在本文件、出口只有
                    一个 `auto_cover_plan()`**，界面只照它执行：
                    ① 新增 `STACK_PRODUCT_RE` / `is_stack_product_file()`——「哪些文件
                       是引擎产出的成品」靠引擎命名规则认（`<前缀>_<N>frames_<时间戳>`，
                       分段多 `_seg<k>`、FITS16 多 `_16bit`），不看扩展名、不看目录，
                       于是同目录里的素材原帧（`Light_xxx.fit`）永远不会被误认；
                    ② 新增 `latest_stack_preview(proj)`：输出目录里最新的**成品位图**
                       （png/jpg/tif/bmp/webp，**不含 FITS**——封面要能直接看）；
                    ③ 新增 `cover_from_project_output(proj)`：判断「自定义封面」能不能
                       被自动更新。用户口径——**若自定义封面本来就是本项目堆栈出的图
                       （在输出目录里且符合成品命名）就跟随更新；从别处挑的一律保留**；
                       封面文件已丢失也算失效、交给自动接管；
                    ④ 新增 `auto_cover_plan(proj)` → (action, path, reason)，action 取
                       keep（保留自定义封面）/ skip（没有新预览图）/ update（换封面）。
                       `auto_cover()` 本身**一行未改**（优先级仍是「自定义封面 > 输出
                       目录最新位图 > 最新 FITS > 星空占位」）。
v3.0.77 2026-10-06  三档参数与识别页打通（用户：「既然全局设置中已定义三挡参数，
                    手动筛选页是否应当直接调用这三挡参数……用户在手动筛选页的调整
                    应作为微调而不覆盖全局参数」）。本文件负责「合成与写回」，界面
                    只读结果、不自己拼参数：
                    ① 参数表 +1（enable_fwhm_max，「FWHM 上限 · 启用」），26 → 27：
                       此前三档只有 6 个判据开关、且「FWHM 上限」靠**留空**表达关闭，
                       与识别页 7 个开关对不上。现补上，两边一一对应；留空仍表示不判，
                       且留空时开关一律视为关（不留「开着开关却没有值」的矛盾态）。
                       三档默认：严格/适中 True、粗略 False（与它 fwhm_max=None 一致）。
                    ② 新增 SCREEN_PARAM_KEYS / SCREEN_BLANK_KEYS：微调与写回时过滤
                       未知键、界面校验共用「哪几项允许留空」这一条口径。
                    ③ 合成链拆成三段、单一出处：
                       原 filter_params_for_project 里的翻译逻辑抽成 engine_filter_params
                       （界面口径预设 → 引擎参数），叠层逻辑抽成 screen_params_merged
                       （该档全局值 ← 微调）。新增 **filter_params_for_screen(level,
                       overlay)** 供手动识别页调用——与一键执行**同一条链**，
                       所以「手动页按某档跑」与「一键执行同档」口径必然一致；
                       filter_params_for_project 退化成它的一层薄包装（多读一个
                       process.screen_overlay，一键执行当前不写该键，行为一字未变）。
                    ④ 新增 merge_screen_overlay_into_preset(level, overlay)：把微调
                       写回全局某档（只写登记过的键）。仅当用户在识别页勾选「同时保存
                       到全局」时才调用 —— 默认不写回，微调只作用于本次运行。
v3.0.76 2026-10-06  三档筛选参数扩到**引擎全集**（用户：「把所有的参数都罗列出来」）：
                    ① 三档字典由 12 项扩到 26 项——20 项数值 + 6 个判据开关
                       （新增 enable_min_stars / enable_fwhm_min / enable_sat /
                       enable_sky，与既有 elong / trail 合起来对应引擎的 6 条判据）。
                       新增数值项：背景百分位 / 最小面积 / 最大面积 / 轨迹选点阈值 /
                       轨迹最短长度 / 轨迹沿线均值 / 轨迹降采样倍数 / 轨迹 Hough 票数 /
                       轨迹最大断裂 / 背景天光上限。
                    ② 新增项的内置默认**一律取引擎基准值 base_filter_params() 的值**，
                       且三档同值 → 扩表本身不改变任何档位现有的判定结果，只是把原先
                       写死在代码里的旋钮交到用户手里（想分档由用户自己改）。
                    ③ 新增 SCREEN_PARAM_GROUPS（组名 + 键序），SCREEN_PARAM_SPECS
                       由它逐组展平而来——单一出处，界面不会再「表里有、界面没画」；
                       附 module 级 assert 守住两组键集合一致。
                    ④ filter_params_for_project() 由「逐项点名覆盖」改成**按参数表遍历**：
                       预设里有什么就覆盖什么。以后往表里加一行，后台执行器自动跟上，
                       不会再出现「界面能调、引擎收不到」（v3.0.36 就踩过这个坑）。
                    ⑤ SCREEN_PARAM_RANGES 补齐 10 项新区间。
                    ⑥ 入口从「项目详情 → 处理卡齿轮」搬到新增的全局设置页（界面层），
                       本文件只负责取值与透传，一行未动即可生效。
v3.0.62 2026-10-04  按天区重组成 N 大组（修正 v3.0.61 拆分粒度过细）+ 结果可并入：
  1. **`split_sessions_by_pointing` 改为跨组重组**：v3.0.61 初版只在**每个帧组
     内部**一分为二，用户实测 15 个批次组被切成 29 个小组，追问「不是只有 2 片
     （2 大组）吗」——属实是短板。本版把所有帧汇总后**一次性全量聚簇**，同一片
     天区的帧**合成一个大组**：IC 4996 的 15 组 548 帧 → **2 组**（464 + 385）。
     每组 `date` 显示跨度（`起~止`），`dir` 跨文件夹时显示「xx 等 N 个文件夹」，
     另存 `open_dir` = 第一个真实文件夹供右键「打开文件夹」用；
  2. 新增 `merge_stack_result(proj, frames, outputs, extra)`：把本次的堆栈结果
     **并入**已有的 stack_result.json —— 帧清单与输出取**并集**（按出现顺序，
     重复帧只算一次），积分时长由 `save_stack_result` 按合并后的全部帧重算。
     用于按帧组分别堆栈时「每组各记一次」，保证库首页的「已堆栈 / 累计时长」
     反映**全部组**，不被最后一组覆盖。首组（无旧文件）等价于 save_stack_result；
  3. 拆分 note 文案改「第N片 / 共M片，X 帧（RA … DEC …）」。

v3.0.61 2026-10-04  指向分裂检测与拆分（帧组里混了多个拍摄指向；用户要求）：
  1. 场景：同一帧组里其实拍的是两片天区（文件名 / OBJECT 全一样，只**图像中心
     坐标**差约 2°），无法分开对齐堆栈。加按坐标聚簇的能力：
  2. `_fov_from_cards(cards, w, h)`：视场**由帧头现算**（用户明确不许写死）——
     `scale(arcsec/px) = 206.264806 × XPIXSZ(μm) / FOCALLEN(mm)`，视场 = 画幅像素
     × scale；取不到光学参数回退 `DEFAULT_HALF_FOV_DEG = 1.0`（保守半视场）；
  3. `frame_pointing(path)`：读单帧中心 `RA/DEC` + 视场；`_ang_offsets_deg`：把
     两坐标差分解成画幅 X/Y 分量（`dx = |dRA|·cosδ`、`dy = |dDEC|`），
     `_ang_sep_signed` 把赤经差折到 [-180,180]；
  4. `cluster_by_pointing(points, hx, hy)`：连接式聚簇。判据 = 与簇内**任一**成员
     的 X **与** Y 偏移**都** < 对应半视场。**必须是「与」**——曾误写成「或」，
     导致 DEC 差 0 时 Y 判据恒成立、两片天区被连成一片（实测 IC 4996 548 帧
     被聚成 1 簇）；改成「与」后 285+263 正确切开；
  5. `detect_pointing_split(frames)`：报告 dict —— 簇数 / 每簇质心与帧数 /
     无坐标帧数 / 实际半视场 / `fov_source`（header|default）/ 最大方向偏移
     占视场百分比；
  6. `split_sessions_by_pointing()`：**只在项目内存里**按指向拆组（子组 `dir`
     加 `#2` `#3` 后缀便于界面区分），不动硬盘；
  7. `split_frames_into_folders()`：**硬盘上**在该组所在目录建 `pointing_1` /
     `pointing_2`…，`os.replace` 移入（同盘移动不复制）；调用方须先经用户确认
     （用户口径：移动后堆栈记录对不上「不用管」）；
  8. `scan_frames(..., on_progress=None)`：加进度回调 `on_progress(已扫描文件数,
     当前文件名)`，供界面显示扫描进度（此前是静默扫描，用户提过）。

v3.0.57 2026-10-03  新建项目默认「不分段」+「使用暗平」按帧组自动判断（用户要求）：
  1. `default_project()` 的 process.seg 由 SEG_TEXTS[0]（只堆最大段）改为
     **SEG_TEXTS[-1]（不分段：全部帧一起叠加）**——新建项目默认先把全部帧叠
     在一起，要按段出图再自己改；
  2. calib.use_flat_dark 默认 True → **False**（只有亮场时不该开），真值由
     新建项目首次扫描后的 `auto_use_flat_dark()` 决定；
  3. 新增 `auto_use_flat_dark(proj)` + 常量 `AUTO_FLATDARK_KINDS`：
     帧组里存在 dark（暗场）或 flatdark（暗平）任一种 → True，否则 False。
     纯数据、无 Qt 依赖（与 auto_cover 同层）；
  4. `normalize_project()` 里 seg 非法值回退仍是 SEG_TEXTS[0]——**只改新建默认、
     不改既有数据**，旧项目的合法取值一律不动。

v3.0.54 2026-10-03  封面清晰度：落盘缩略图 240×320 → **480×640**（用户「分辨率很低」）：
  1. 尺寸才是主因——界面 `COVER_W×COVER_H`(240×320) 是**布局基准**，而 v3.0.44 起
     中心卡会按 `k=min(2.0, h/560)` 放大，4K 全屏实际要 480×640，240×320 等于放大
     2 倍（实测锐度 4.6 vs 223）。落盘尺寸必须按**显示上限**定；
  2. 新增 `jpeg_size()`：纯 Python 读 JPEG SOF 头取尺寸（数据层不依赖 Qt）；
  3. `cover_file_valid()` 增加**尺寸校验**，不足 480×640 即判失效 → 旧封面自动
     后台重建；尺寸读不出来时判为有效（避免反复重建）。

v3.0.51 2026-10-02  移除「指定段号」策略与 `seg_no` 参数（用户点名删除）：
  1. `SEG_TEXTS` 由 4 项减为 3 项（删「指定段号」）——索引含义已变，调用方
     一律改用末项 `SEG_TEXTS[-1]` 判定「不分段」，不再依赖硬编码索引 3；
  2. `default_project()` 的 process 模板删掉 `seg_no`（不再产出该字段）；
  3. 旧项目兼容：`normalize_project()` 里 `seg not in SEG_TEXTS` 的回退不变，
     原选「指定段号」的项目自动回退为「只堆最大段（推荐）」；已存的 `seg_no`
     字段**不清理、也不再读取**（只增不改，不动用户数据）。

v3.0.50 2026-10-02  **堆栈结果信息文件**（配套界面层库首页信息行改造）：
  1. 新增 `{输出目录}/stack_result.json`：一键自动处理成功时落盘，记
     version / project_id / finished / frame_count / stack_seconds / frames /
     outputs。写 .tmp 再 os.replace，写坏不留半个 JSON；
  2. 新增纯数据层函数（无 Qt 依赖，可后台线程直接调）：
     `stack_result_path()` / `frame_exposure_map()` /
     `stack_integration_seconds()` / `save_stack_result()` /
     `load_stack_result()`（带 mtime 缓存，翻页不重复读盘）/
     `new_material_frames()`（当前帧组里上次堆栈之后新加入的亮帧）；
  3. 新增常量 `STACK_RESULT_NAME` / `STACK_RESULT_VERSION=1`。
     为什么**落盘而不塞进 projects.json**：上百条帧路径会让每次存/取项目库都变重，
     而它本质是产物元数据，跟产物放一起最自然，也便于用户直接查看或手工删除。

v3.0.49 2026-10-02  封面缩略图**落盘**配套（生成与显示都在界面层 `project_lib_qt.py`，
  本文件只提供数据层支撑）：
  1. 新增项目字段 `cover_file`（生成的缩略图文件）/ `cover_origin`（来源）/
     `cover_error`（失败原因），`normalize_project()` 自动补齐旧项目并统一成
     字符串；
  2. `auto_cover()` 优先级**重排为 手动指定 > 成片导出 > 堆栈成品**——原实现把
     「手动指定」放在末位，用户自己挑的封面会被输出目录里的成片盖住；手动命中
     时提前返回，连输出目录都不扫；
  3. 新增 `ensure_cover_dir()` / `safe_filename()`（清洗 Windows 9 个非法字符、
     去尾部点下划线、空名回退 `project`）/ `cover_file_path_for()`（文件名=项目名，
     重名加 `_2`；**本项目自己的旧封面文件复用不递增**）/ `cover_file_valid()`；
  4. 新增常量 `COVER_FILE_EXT=".jpg"` / `COVER_FILE_W=240` / `COVER_FILE_H=320`，
     与界面 `COVER_W×COVER_H` 同一口径（界面层引用本处，避免两处打架）。

v3.0.39 2026-10-02  自动带出的名字剥掉**下划线后缀**（用户要求：文件夹名 / 设备名里
                    的 `_sub` 之类尾巴不要带进项目名与设备名）：
                    ① 新增 `NAME_SUFFIXES`（已知帧类型 / 处理状态后缀集合）与
                      `strip_name_suffix(name, strip_short=False)`：只剥**最后一段**、
                      大小写不敏感、只认已知后缀——避免把 `M42_窄带_SHO` 砍成
                      `M42_窄带`、`ASI2600MM_Pro` 砍成 `ASI2600MM`；
                    ② `strip_short=True`（设备名专用）额外剥纯数字与 ≤3 个 ASCII
                      字母的短段，但**排除 Title case**（Pro/Max/Mini 是型号词），
                      且限定 ASCII 字母以免误剥中文尾段；
                    ③ `probe_device_name` 返回值先过一遍清洗（strip_short=True），
                      于是 `INSTRUME='ZWO Seestar S50_sub'` → `ZWO Seestar S50`。
v3.0.38 2026-10-02  新建项目「探设备型号」的两个底层工具（界面层 NewProjectDialog 用）：
                    ① `find_first_fits(root)`：递归找素材目录里的第一个 FITS
                       （.fits/.fit/.fts），只 stat 不读内容，带 50000 条上限——
                       用户指到磁盘根目录时不会把对话框卡死；目录内按名排序、
                       子目录按名排序，同一个素材目录每次探到的都是同一文件。
                    ② `probe_device_name(root)`：读那一个文件的头，按
                       INSTRUME → TELESCOP → CAMERA 取第一个非空值
                       （`FITS_DEVICE_KEYS`）；复用已有的 read_fits_cards /
                       _hdr_str，只读头块不碰像素。探不到（没 FITS / 没这几个键 /
                       坏头）一律返回 ""，由调用方决定留空——「拍摄设备名称」
                       自此不再是必填项。
v3.0.36 2026-10-02  三档筛选参数补上**拉线判据**四项：
                    ① 新增 elong（拉线检出总开关）/ elongated_ratio（拉线形状比）/
                       small_elongated_ratio（小星点拉线形状比）/
                       max_elongated_ratio（拉线占比上限），三档字典与
                       SCREEN_PARAM_SPECS 同步；
                    ② 内置默认：严格 1.8/1.4/0.02、适中 2.2/1.6/0.05（＝引擎基准值，
                       老用户行为不变）、粗略 2.8/2.0/0.12；elong 开关严格/适中开、
                       粗略关（与既有 trail 的档位语义一致）；
                    ③ filter_params_for_project() 覆盖循环加三项，并映射
                       enable_elong —— **漏了这步就等于白改**（引擎一直吃 base 的
                       2.2/1.6/0.05，改不到）；
                    ④ max_elongated_ratio 留空 = 不判占比：引擎该判据没有独立开关，
                       占比 n_elongated/n_stars 数学上不可能 > 1.0，用 1.0 作哨兵值；
                    ⑤ 新增 ELONG_KEYS 常量（界面层据此做开关联动显隐）。
v3.0.34 2026-10-02  三档筛选参数改为「内置默认 + 用户自定义」：SCREEN_PRESETS
                    定位为出厂基准（另加只读快照 SCREEN_PRESETS_DEFAULT），
                    新增 SCREEN_FILENAME / screen_presets_path() /
                    screen_presets() / save_screen_presets() /
                    reset_screen_presets() / screen_presets_effective() /
                    SCREEN_PARAM_SPECS / SCREEN_PARAM_RANGES /
                    clean_screen_overrides()；screen_params() 改为合并生效。
                    落盘只存「与内置默认不同的项」（原子写；全等于默认则删文件），
                    于是内置默认后续演进时用户没动过的参数会自动跟上。
                    非法键值/非法值/越界一律丢弃回退默认，坏文件不炸程序。
                    filter_params_for_project() 与流水线**一行未改**即自动生效。
v3.0.24 2026-10-01  ① 后台执行器参数构造：新增 base_filter_params()（与
                    PARAM_GROUPS 默认值一致，_selftest_3022 有一致性断言）与
                    filter_params_for_project()（筛选三档 → 引擎参数）。
                    ② new_id() 补 uuid 随机后缀——旧秒级时间戳在同一秒连续新建
                    项目时 id 冲突，队列按 id 匹配（cancel/position_of）会误伤。
v3.0.23 2026-09-30  Kappa 数据层统一清洗：新增 norm_kappa()（旧两档 "3.0,2.5"
                    取首段、整数去尾 ".0"、非法回退 "3"），并挂入
                    normalize_project()——load_library / save_library 时对全部
                    项目的 process.kappa / kappa_iters 就地修正，根治旧库数据
                    在详情页复现旧默认值的问题。
v3.0.14 2026-09-30  ① 处理页「筛选参数」三档：新增 SCREEN_LEVELS /
                    SCREEN_PRESETS（严格 / 适中 / 粗略，按识别引擎口径填值）与
                    screen_params()；default_project 的 process 加 screen=balanced、
                    sky_norm 默认 True（原 False）。
                    ② 帧组自动扫描：新增 read_fits_cards / is_stacked / scan_frames
                    及一众 detect_* 助手——递归扫素材目录、读 FITS 头识别
                    类型/滤镜/曝光/拍摄时间/增益/温度、忽略已堆栈帧、按
                    (日期,类型,滤镜,曝光) 分组并返回带 frames 逐帧清单的 sessions。
                    ③ normalize 补齐 screen（缺省 balanced）、sky_norm（缺省 True）、
                    session.frames（缺省 []）。
v3.0.13 2026-09-30  ① 器材预设：新建项目默认套用 gear_presets 的默认机型
                    （ZWO Seestar S30 Pro），gear 新增 `sensor` 键（只增不改）；
                    ② 封面：新增 auto_cover()——自动优先用「成片导出图 > 堆栈
                    成品图」，其次手动指定，最后程序化占位。
v3.0.11 2026-09-30  首次加入：项目库（管理多个深空拍摄项目及其配置）。
"""

# ---------------------------------------------------------------------------
# 对外接口：把各子模块的全部名字再导出到包命名空间。
# 调用方无需任何改动——`import project_model as pm` / `pm.xxx` /
# `from project_model import xxx` 一律照旧可用（含下划线开头的内部名）。
# ---------------------------------------------------------------------------
from . import (cache, cover, datadir, frames, grouping, groupruns,  # noqa: F401
               model, paths, screen, skymap_solve, stackresult)

_SUBMODULES = (paths, screen, model, frames, grouping, cover, stackresult, cache,
               datadir, groupruns)
# `skymap_solve` 只按 `pm.skymap_solve.xxx` 访问，**不**并进下面的扁平命名空间：
# 里面有 `clear` / `store` / `solved` 这类通用名，摊平会覆盖别的模块的同名函数。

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
