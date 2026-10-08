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

设计约束（沿用项目铁律）
------------------------
- R4：键名与取值口径**只增不改**；读盘时逐项补齐缺失键，缺失/非法一律回退默认值，
  非法值不写盘。
- R10：与堆栈页口径一致——下面 STACK_* / REF_* 等取值表与 `stack_page_qt.py`
  的取值表**逐项相同**（这里独立定义一份，避免界面数据层反向依赖重型页面模块）。

修订记录
--------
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

import copy
import json
import math
import os
import re
import sys
import time
from collections import Counter

import gear_presets as gp

PROJECTS_FILENAME = "projects.json"
SCREEN_FILENAME = "screen_presets.json"    # v3.0.34：三档筛选参数自定义值
LIB_SCHEMA = 1


def norm_kappa(v):
    """把任意来源的 kappa 值规范化为干净的字符串（v3.0.23，数据层统一定义）。

    - 旧两档格式 "3.0,2.5" 取第一段（引擎只接受单值 kappa）；
    - 整数值去掉小数尾巴（"3.0" → "3"），其余保留 2 位小数；
    - 无法解析（非数字 / 空 / None）→ 默认 "3"（v3.0.19：kappa 默认整数 3）。

    stack_page_qt.StackPageQt._norm_kappa 与本函数语义一致；GUI 侧已改为
    调用本函数，避免两处实现漂移。
    """
    s = v.strip() if isinstance(v, str) else ("" if v is None else str(v).strip())
    if not s:
        return "3"
    s = s.split(",")[0].strip()          # 兼容旧 "高,低" 两档写法
    try:
        f = float(s)
    except ValueError:
        return "3"
    if f != f or f in (float("inf"), float("-inf")):
        return "3"
    return str(int(f)) if f == int(f) else ("%.2f" % f).rstrip("0").rstrip(".")


def base_filter_params():
    """识别参数基准值（v3.0.24，供后台执行器使用）。

    与 astro_filter_gui_qt.PARAM_GROUPS 各 spec 的 default 逐项一致——
    ⚠️ 改 PARAM_GROUPS 默认值时必须同步本函数（_selftest_3024 有一致性断言）。
    enable_* 判据开关默认全开，与筛选页初始状态一致。
    """
    return {
        "min_stars": 30, "fwhm_min": 1.5, "fwhm_max": 6.0,
        "star_sigma": 5.0, "star_percentile": 99.0,
        "min_star_area": 6, "max_star_area": 2000,
        "sat_level": 0.95, "max_sat_ratio": 0.0005,
        "elongated_ratio": 2.2, "small_elongated_ratio": 1.6,
        "max_elongated_ratio": 0.05,
        "trail_pix_sigma": 2.5, "trail_min_line_frac": 0.35,
        "trail_sig_frac": 0.50, "trail_sig_mean": 1.2,
        "trail_downsample": 2, "trail_votes": 100, "trail_max_gap": 60,
        "max_sky_bg": 0.30,
        "enable_min_stars": True, "enable_fwhm_min": True, "enable_fwhm_max": True,
        "enable_sat": True, "enable_elong": True, "enable_trail": True,
        "enable_sky": True,
    }


# 档位预设键名 → 引擎参数名的映射：只有这两个是老写法（当时界面先有名字、
# 引擎后加 enable_ 前缀），其余键名与引擎逐字相同。新加参数请直接用引擎名。
_SCREEN_ALIAS = {"elong": "enable_elong", "trail": "enable_trail"}

# 对外只读一份（界面要拿它把「参数表键名」换成「引擎参数名」做比较，例如
# 旧配置迁移时与 base_filter_params() 逐项比对）。
SCREEN_ALIAS = dict(_SCREEN_ALIAS)

# 需要按整数送进引擎的项（预设里可能被写成 6.0 这类浮点文本）
_SCREEN_INT_KEYS = ("min_stars", "min_star_area", "max_star_area",
                    "trail_downsample", "trail_votes", "trail_max_gap")


def screen_params_merged(level, overlay=None):
    """某档的**界面口径**生效预设 = 该档全局值 ← 微调（overlay）。

    overlay 只放「与全局值不同」的项（手动筛选页的微调），键名与参数表一致；
    未知键一律丢弃。这就是「出厂基准 → 该档全局值 → 本次微调」三层里的后两层，
    界面与一键执行共用同一条链，两边口径不会走偏。
    """
    merged = dict(screen_params(level))
    if isinstance(overlay, dict):
        for k, v in overlay.items():
            if k in SCREEN_PARAM_KEYS:
                merged[k] = v
    return merged


def engine_filter_params(preset):
    """把「界面口径」的预设翻译成识别引擎参数（以 base_filter_params() 为底）。

    v3.0.76：改成**按参数表遍历**——预设里有什么就覆盖什么，不再逐项点名。这样
    以后往 SCREEN_PARAM_SPECS 里加一行，后台执行器自动跟上，不会出现「界面能调、
    引擎收不到」；三档扩到引擎全集也是靠这一条落地的。三处特例仍单独处理：

    · fwhm_max = None → 关掉上限判据；有值时看 enable_fwhm_max 开关（v3.0.77 起
      三档也有了这个开关，与识别页一一对应）。留空就一定判不了，所以留空时开关
      一律视为关，避免出现「开关开着、值却是空的」这种自相矛盾的状态；
    · max_elongated_ratio 留空 → 引擎里这一条判据没有独立开关（只有 enable_elong），
      而占比 n_elongated/n_stars 数学上不可能 > 1.0，拿 1.0 当哨兵即可永不触发
      ——不改引擎、也不与用户手动填 1.0 冲突；
    · elong / trail → 引擎叫 enable_elong / enable_trail。
    """
    p = base_filter_params()
    for k, v in (preset or {}).items():
        if k == "enable_fwhm_max":
            continue                 # 由下面 fwhm_max 那一支统一决定
        if k == "fwhm_max":
            p["enable_fwhm_max"] = (v is not None) and bool(
                preset.get("enable_fwhm_max", True))
            if v is not None:
                p["fwhm_max"] = float(v)
            continue
        if k == "max_elongated_ratio":
            p[k] = 1.0 if v is None else float(v)
            continue
        name = _SCREEN_ALIAS.get(k, k)
        if name not in p:            # 表里有、引擎不认的键：跳过，不塞脏键
            continue
        p[name] = bool(v) if name.startswith("enable_") else v
    for k in _SCREEN_INT_KEYS:
        p[k] = int(p[k])
    return p


def filter_params_for_screen(level, overlay=None):
    """手动筛选页用：档位 + 微调 → 识别引擎参数。

    与一键执行走**同一条合成链**（screen_params_merged → engine_filter_params），
    所以「手动页按某一档跑出来的结果」和「一键执行同一档」口径完全一致。
    """
    return engine_filter_params(screen_params_merged(level, overlay))


def filter_params_for_project(proc):
    """由项目 process 配置生成识别引擎参数（v3.0.24 后台执行器用）。

    三层叠加：base_filter_params()（出厂基准）→ 项目所选档位的全局值 →
    process.screen_overlay（可选微调）。一键执行当前不写 screen_overlay 这个键，
    即恒为空——手动页的微调默认不回写，所以自动流程的结果不受影响。
    """
    proc = proc or {}
    return filter_params_for_screen(proc.get("screen", "balanced"),
                                    proc.get("screen_overlay"))


def merge_screen_overlay_into_preset(level, overlay):
    """把微调**写回**全局「level」档（仅当用户勾选「同时保存到全局」时调）。

    只写 overlay 里登记过的键，覆盖该档现有的全局值。返回 (ok, 说明文字)；
    调用方拿它给用户提示——数据层不弹窗、不碰界面。
    """
    if level not in SCREEN_LEVELS:
        return False, "未知档位：%s" % level
    items = dict((k, v) for k, v in (overlay or {}).items()
                 if k in SCREEN_PARAM_KEYS)
    if not items:
        return False, "没有需要保存的微调"
    eff = screen_presets_effective()
    tgt = dict(eff.get(level) or {})
    tgt.update(items)
    eff[level] = tgt
    if not save_screen_presets(eff):
        return False, "写入全局参数失败（配置目录不可写）"
    return True, ("已把 %d 项微调写入全局「%s」档 —— 所有选用该档的项目"
                  "（含一键执行）都会跟着变"
                  % (len(items), SCREEN_LEVELS.get(level, level)))


# --------------------------------------------------------------------------- #
# 取值表（与 stack_page_qt.py 逐项一致，勿自创）
# --------------------------------------------------------------------------- #
CANVAS_VALUES = {"min": "最小化：全体帧公共交集（推荐）",
                 "cog": "重心：对准数据重心并避开未覆盖角（画幅更大）",
                 "max": "最大化：全体帧并集（画幅最大）"}
STACK_VALUES = {"kappa": "Kappa-Sigma", "mean": "均值", "median": "中位数"}
REF_VALUES = {"best": "星点最多", "cover": "覆盖优先", "first": "首帧",
              "middle": "中间帧", "manual": "手动指定"}
PAR_VALUES = {"eco": "省电（单进程）", "balanced": "均衡（推荐）",
              "aggressive": "激进（最快）"}
GPU_VALUES = {"auto": "自动", "force": "强制", "off": "关闭"}
ALIGN_STRGY_VALUES = {"chain": "链式（默认）", "parallel": "并行"}
ALIGN_VALUES = {"similarity": "相似变换", "translation": "纯平移"}
# 以下三项在堆栈页里以「下拉框当前文本」形式存取（见 stack_page_qt.SEG_VALUES /
# SRC_VALUES），必须逐字相同，否则 apply_config() 认不出来
SEG_TEXTS = ["只堆最大段（推荐）", "逐段全部输出", "不分段：全部帧一起叠加"]
# v3.0.51：移除「指定段号」策略（原索引 2）。索引含义已变——调用方一律用
# **末项** `SEG_TEXTS[-1]` 判定「不分段」，不要再写死 3。
SRC_TEXTS = ["识别结果 OK 帧", "输入目录全部帧", "指定目录"]

# 深空拍摄常用分类（界面下拉用，用户可自由填写，不强制）
TARGET_TYPES = ["发射星云", "反射星云", "暗星云", "行星状星云", "超新星遗迹",
                "星系", "星系团", "球状星团", "疏散星团", "银河 / 星野",
                "彗星 / 小行星", "月面 / 行星", "其它"]
CAMERA_TYPES = {"osc": "彩色相机（OSC）", "mono": "黑白相机 + 滤镜轮",
                "dslr": "单反 / 微单（改机或未改机）", "other": "其它"}
FRAME_KINDS = {"light": "亮帧（Light）", "dark": "暗场（Dark）",
               "flat": "平场（Flat）", "bias": "偏置（Bias）",
               "flatdark": "暗平（Flat-Dark）"}
FILTER_PRESETS = ["L", "R", "G", "B", "Ha", "OIII", "SII", "Hβ", "LRGB",
                  "L-eXtreme", "L-Ultimate", "SHO", "UV/IR Cut", "无（黑白）"]

# --------------------------------------------------------------------------- #
# 处理页「筛选参数」三档（v3.0.14 新增）
# --------------------------------------------------------------------------- #
# 把识别引擎（astro_image_filter.py）里那几个「筛选识别」参数收成三档：
#   严格 → 只留最干净的帧（星点密、无拖线、不过曝）；
#   适中 → 默认平衡；
#   粗略 → 尽量多留帧、容忍瑕疵。
# 取值口径与识别引擎逐项一致；fwhm_max=None 表示关闭该上限。
SCREEN_LEVELS = {"strict": "严格", "balanced": "适中", "coarse": "粗略"}

# v3.0.34：下面这份是**内置默认值**（出厂基准）。用户在「全局设置」页改过的值存到
# config_dir()/screen_presets.json，只存「与内置默认不同的项」，由 screen_params()
# 合并生效——所以内置默认后续可以继续演进，用户没动过的项会自动跟上，不会被一份
# 全量快照锁死。
#
# v3.0.76：三档从 12 项扩到**引擎全集**（20 项数值 + 6 个判据开关）。新增项的内置
# 默认一律取「与识别引擎基准值 base_filter_params() 相同的值」→ 扩表本身**不改变**
# 任何档位现有的判定结果，只是把原先写死在代码里的旋钮交到用户手里。
_SCREEN_TIER_BASE = {
    "strict":   {"min_stars": 80, "fwhm_min": 1.8, "fwhm_max": 3.5,
                 "star_sigma": 6.0, "sat_level": 0.90, "max_sat_ratio": 0.02,
                 "elong": True, "elongated_ratio": 1.8,
                 "small_elongated_ratio": 1.4, "max_elongated_ratio": 0.02,
                 "trail": True, "trail_sig_frac": 0.60,
                 "enable_fwhm_max": True},
    "balanced": {"min_stars": 50, "fwhm_min": 1.2, "fwhm_max": 5.0,
                 "star_sigma": 5.0, "sat_level": 0.95, "max_sat_ratio": 0.05,
                 "elong": True, "elongated_ratio": 2.2,
                 "small_elongated_ratio": 1.6, "max_elongated_ratio": 0.05,
                 "trail": True, "trail_sig_frac": 0.50,
                 "enable_fwhm_max": True},
    "coarse":   {"min_stars": 20, "fwhm_min": 0.5, "fwhm_max": None,
                 "star_sigma": 4.0, "sat_level": 0.98, "max_sat_ratio": 0.15,
                 "elong": False, "elongated_ratio": 2.8,
                 "small_elongated_ratio": 2.0, "max_elongated_ratio": 0.12,
                 "trail": False, "trail_sig_frac": 0.35,
                 "enable_fwhm_max": False},
}

# v3.0.76 新增项：三档同值（＝识别引擎基准值）。想让三档真正拉开差距，由用户在
# 全局设置页里按档改；内置默认不替用户做这个决定，免得悄悄改变已有项目的筛选结果。
_SCREEN_EXTRA_COMMON = {
    "star_percentile": 99.0, "min_star_area": 6, "max_star_area": 2000,
    "trail_pix_sigma": 2.5, "trail_min_line_frac": 0.35, "trail_sig_mean": 1.2,
    "trail_downsample": 2, "trail_votes": 100, "trail_max_gap": 60,
    "max_sky_bg": 0.30,
    "enable_min_stars": True, "enable_fwhm_min": True,
    "enable_sat": True, "enable_sky": True,
}

SCREEN_PRESETS = dict(
    (lv, dict(base, **_SCREEN_EXTRA_COMMON))
    for lv, base in _SCREEN_TIER_BASE.items())

# 内置默认的只读快照（「恢复默认」按钮与护栏断言引用它，避免把字面量 80/50/20
# 散落到测试里——见 _selftest_3034_presets.py）。
SCREEN_PRESETS_DEFAULT = copy.deepcopy(SCREEN_PRESETS)

# 参数分组：**顺序即界面上的行顺序**。SCREEN_PARAM_SPECS 由它逐组展平而来——单一
# 出处，不会出现「表里有、界面没画」或反过来的情况（下方 assert 把关）。
# 组名与逐项中文名一律沿用识别页 PARAM_GROUPS 的措辞，不自创。
SCREEN_PARAM_GROUPS = (
    ("星点检测", ("min_stars", "fwhm_min", "fwhm_max", "star_sigma",
                  "star_percentile", "min_star_area", "max_star_area")),
    ("曝光与拉线", ("sat_level", "max_sat_ratio", "elongated_ratio",
                    "small_elongated_ratio", "max_elongated_ratio")),
    ("轨迹与天光", ("trail_pix_sigma", "trail_min_line_frac", "trail_sig_frac",
                    "trail_sig_mean", "trail_downsample", "trail_votes",
                    "trail_max_gap", "max_sky_bg")),
    ("判据开关", ("enable_min_stars", "enable_fwhm_min", "enable_fwhm_max",
                  "enable_sat", "elong", "trail", "enable_sky")),
)

# key → (中文名, 类型, 是否允许留空)
_SCREEN_SPEC_ATTR = {
    "min_stars":             ("最少星点数量",             "int",   False),
    "fwhm_min":              ("FWHM 下限 (px)",           "float", False),
    "fwhm_max":              ("FWHM 上限 (px)",           "float", True),
    "star_sigma":            ("检出灵敏度 (σ)",           "float", False),
    "star_percentile":       ("背景百分位",               "float", False),
    "min_star_area":         ("最小面积",                 "int",   False),
    "max_star_area":         ("最大面积",                 "int",   False),
    "sat_level":             ("饱和判定线",               "float", False),
    "max_sat_ratio":         ("过曝占比上限",             "float", False),
    "elongated_ratio":       ("拉线形状比",               "float", False),
    "small_elongated_ratio": ("小星点拉线形状比",         "float", False),
    "max_elongated_ratio":   ("拉线占比上限",             "float", True),
    "trail_pix_sigma":       ("轨迹选点阈值 (σ)",         "float", False),
    "trail_min_line_frac":   ("轨迹最短长度(对角比)",     "float", False),
    "trail_sig_frac":        ("轨迹显著占比下限",         "float", False),
    "trail_sig_mean":        ("轨迹沿线均值(σ)",          "float", False),
    "trail_downsample":      ("轨迹降采样倍数",           "int",   False),
    "trail_votes":           ("轨迹 Hough 票数",          "int",   False),
    "trail_max_gap":         ("轨迹最大断裂 (px)",        "int",   False),
    "max_sky_bg":            ("背景天光上限",             "float", False),
    "enable_min_stars":      ("最少星点数量 · 启用",      "bool",  False),
    "enable_fwhm_min":       ("FWHM 下限 · 启用",         "bool",  False),
    "enable_fwhm_max":       ("FWHM 上限 · 启用",         "bool",  False),
    "enable_sat":            ("过曝占比上限 · 启用",      "bool",  False),
    "elong":                 ("拉线检出",                 "bool",  False),
    "trail":                 ("轨迹检出",                 "bool",  False),
    "enable_sky":            ("背景天光上限 · 启用",      "bool",  False),
}

assert set(_SCREEN_SPEC_ATTR) == set(
    _k for _g, _ks in SCREEN_PARAM_GROUPS for _k in _ks), \
    "SCREEN_PARAM_GROUPS 与 _SCREEN_SPEC_ATTR 的键集合必须一致"

# 参数表：顺序 / 中文名 / 类型 / 是否允许留空。界面与校验**共用这一张表**，
# 不要在页面里另抄一份。
#   「允许留空」两项：fwhm_max（留空 = 关闭上限判据 → None）、
#   max_elongated_ratio（留空 = 不判拉线占比）；其余留空一律视为非法、保存时点名报错。
SCREEN_PARAM_SPECS = tuple(
    (k,) + _SCREEN_SPEC_ATTR[k]
    for _grp, _keys in SCREEN_PARAM_GROUPS for k in _keys)

# 参数键集合：微调（overlay）与写回时用来过滤未知键，出处同参数表。
SCREEN_PARAM_KEYS = frozenset(
    k for _grp, _ks in SCREEN_PARAM_GROUPS for k in _ks)
# 允许留空的键（留空 = 不判该条）。界面校验与数据层清洗共用这一条口径。
SCREEN_BLANK_KEYS = frozenset(
    k for k, _n, _t, _b in SCREEN_PARAM_SPECS if _b)

# --------------------------------------------------------------------------- #
# 判据卡片（v3.0.83）——「哪个开关管哪些参数」的唯一出处
#
# 全局设置页按这张表分卡：**一个判据一张卡**，开关与它管的参数在同一张卡里上下
# 相邻（开关行 → 它控制的参数行）。某档的开关关掉 → 该档那些参数格变灰、不可改
# （值照旧保留，重新打开即恢复）。界面不再把 7 个开关集中到最后一张「判据开关」
# 卡里、跟它们管的参数隔着一整屏。取代了 v3.0.76 的孤儿常量 ELONG_KEYS（它当时
# 只登记了拉线的 3 个参数，且没有任何使用点）。
#
#   (卡片名, ((开关键, (受该开关控制的参数键…)), …), …)
#
# 开关键用**参数表里的键名**（拉线 / 轨迹在表里就叫 elong / trail，引擎侧另由
# SCREEN_ALIAS 翻成 enable_elong / enable_trail）。下面的 assert 锁死覆盖：卡里
# 出现过的键 + 基础卡的键，必须**不重不漏**地等于参数表全集——以后往表里加一行
# 却忘了挂到卡上，导入时就报错，不会再出现「表里有、页面没画」。
# --------------------------------------------------------------------------- #
SCREEN_JUDGE_CARDS = (
    ("stars", "星点数量", (("enable_min_stars", ("min_stars",)),)),
    ("fwhm", "星点尺寸 (FWHM)", (("enable_fwhm_min", ("fwhm_min",)),
                                 ("enable_fwhm_max", ("fwhm_max",)))),
    ("sat", "过曝", (("enable_sat", ("sat_level", "max_sat_ratio")),)),
    ("elong", "星点拉线", (("elong", ("elongated_ratio", "small_elongated_ratio",
                                      "max_elongated_ratio")),)),
    ("trail", "轨迹线", (("trail", ("trail_pix_sigma", "trail_min_line_frac",
                                    "trail_sig_frac", "trail_sig_mean",
                                    "trail_downsample", "trail_votes",
                                    "trail_max_gap")),)),
    ("sky", "背景天光", (("enable_sky", ("max_sky_bg",)),)),
)

# 没有判据开关可挂的**检测阈值**（决定「怎么算」，不决定「判不判」）：单独一张卡，
# 卡内参数始终可改、不随任何开关变灰。例如「检出灵敏度」影响的是数出多少颗星，
# 而不是「星点数量偏少」这条判据本身。
SCREEN_BASE_CARD = ("basic", "星点检测基础",
                    ("star_sigma", "star_percentile", "min_star_area",
                     "max_star_area"))

# 卡片表展平出来的键集合（供 assert 与界面遍历共用）。
SCREEN_CARD_SWITCH_KEYS = frozenset(
    _sw for _k, _t, _sws in SCREEN_JUDGE_CARDS for _sw, _owns in _sws)
SCREEN_CARD_PARAM_KEYS = frozenset(
    _k for _c, _t, _sws in SCREEN_JUDGE_CARDS for _sw, _owns in _sws for _k in _owns)
SCREEN_BASE_KEYS = frozenset(SCREEN_BASE_CARD[2])
SCREEN_CARD_KEYS = frozenset(
    [_c for _c, _t, _sws in SCREEN_JUDGE_CARDS] + [SCREEN_BASE_CARD[0]])

assert SCREEN_CARD_SWITCH_KEYS | SCREEN_CARD_PARAM_KEYS | SCREEN_BASE_KEYS \
    == SCREEN_PARAM_KEYS, "判据卡片表与参数表必须键集合一致（不重不漏）"
assert not (SCREEN_CARD_PARAM_KEYS & SCREEN_BASE_KEYS), \
    "同一个参数不能既挂在判据卡上、又出现在检测基础卡里"
assert not (SCREEN_CARD_SWITCH_KEYS & SCREEN_CARD_PARAM_KEYS), \
    "开关键与受控参数键不该重叠"

# 页面上的**分区**（v3.0.84）：把上面这些卡按「看什么」归组，界面照它分区渲染。
# 用户口径——「不要平铺铺满整个页面」，靠分区 + 留白节奏做出层次。
# 每行 = (分区键, 区名, 一句话说明, 该区装的卡片键…)。
SCREEN_JUDGE_SECTIONS = (
    ("shape", "星点形态", "星点有多少、多大、圆不圆、有没有拉线",
     ("stars", "fwhm", "elong", "trail")),
    ("frame", "画面整体", "整幅画面的曝光与背景", ("sat", "sky")),
    ("basic", "检测基础", "数星星用的阈值，不决定「判不判」", ("basic",)),
)
_SECTION_CARD_KEYS = [_k for _s, _t, _n, _ks in SCREEN_JUDGE_SECTIONS for _k in _ks]
assert frozenset(_SECTION_CARD_KEYS) == SCREEN_CARD_KEYS, \
    "分区表与判据卡片表必须键集合一致（有一张卡没归区，或有卡键写错）"
assert len(_SECTION_CARD_KEYS) == len(SCREEN_CARD_KEYS), \
    "同一张卡只能出现在一个分区里（有卡被挂了两次）"

# 数值合法区间（闭区间；用于 load 时的逐项校验收敛，UI 校验同一口径）。
#   6 个判据开关为 bool，不在此表。
#   形状比两项下限 1.0：1 = 正圆，小于 1 没有物理意义（长轴/短轴之比）。
SCREEN_PARAM_RANGES = {
    "min_stars":            (0, 1000000),
    "fwhm_min":             (0.0, 100.0),
    "fwhm_max":             (0.0, 100.0),
    "star_sigma":           (0.1, 100.0),
    "star_percentile":      (0.0, 100.0),
    "min_star_area":        (0, 1000000),
    "max_star_area":        (0, 1000000),
    "sat_level":            (0.01, 1.0),
    "max_sat_ratio":        (0.0, 1.0),
    "elongated_ratio":      (1.0, 10.0),
    "small_elongated_ratio": (1.0, 10.0),
    "max_elongated_ratio":  (0.0, 1.0),
    "trail_pix_sigma":      (0.1, 100.0),
    "trail_min_line_frac":  (0.0, 1.0),
    "trail_sig_frac":       (0.0, 1.0),
    "trail_sig_mean":       (0.0, 100.0),
    "trail_downsample":     (1, 1000),
    "trail_votes":          (1, 1000000),
    "trail_max_gap":        (0, 1000000),
    "max_sky_bg":           (0.0, 10.0),
}

_SCREEN_DROP = object()      # 「非法，丢弃」哨兵：不能与合法的 None（关闭上限）混用

# key → spec 的索引（避免每次取值都重建 dict）
_SCREEN_SPEC_BY_KEY = dict((s[0], s) for s in SCREEN_PARAM_SPECS)


def _coerce_screen_value(key, value):
    """把单个参数值收敛为合法值；非法返回 _SCREEN_DROP。

    只认 SCREEN_PARAM_SPECS 里登记过的 key，未知 key 一律丢弃——这样手改坏了
    配置文件也不会把脏键带进引擎参数。
    """
    spec = _SCREEN_SPEC_BY_KEY.get(key)
    if spec is None:
        return _SCREEN_DROP
    kind = spec[2]
    if kind == "bool":
        return bool(value) if isinstance(value, bool) else _SCREEN_DROP
    # JSON 里 null → Python None：只有允许留空的项能接住
    if value is None:
        return None if spec[3] else _SCREEN_DROP
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return _SCREEN_DROP
    lo, hi = SCREEN_PARAM_RANGES.get(key, (None, None))
    if kind == "int":
        if float(value) != int(value):          # 3.5 不是合法整数
            return _SCREEN_DROP
        value = int(value)
    else:
        value = float(value)
    if lo is not None and value < lo:
        return _SCREEN_DROP
    if hi is not None and value > hi:
        return _SCREEN_DROP
    return value


def clean_screen_overrides(raw):
    """清洗「用户自定义值」结构，只留合法项：{level: {key: value}}。

    - 非 dict / 未知档位 / 未知参数键 → 丢弃；
    - 非法值 → 丢弃（回退内置默认）；
    - 交叉校验：合并后 fwhm_min > fwhm_max 时，把该档上下限的覆盖**一起退回**
      默认（只丢上限没用：冲突也可能来自「只改下限」+「默认上限」）。
    """
    out = {}
    if not isinstance(raw, dict):
        return out
    for level, items in raw.items():
        if level not in SCREEN_LEVELS or not isinstance(items, dict):
            continue
        clean = {}
        for k, v in items.items():
            got = _coerce_screen_value(k, v)
            if got is not _SCREEN_DROP:
                clean[k] = got
        # 交叉校验要拿「合并后的有效值」比，否则默认的 fwhm_max 可能漏检：
        # 只改下限、与**默认上限**冲突时，只丢上限覆盖是没用的（clean 里本来
        # 就没有上限），合并后依然 min > max。所以冲突时把这一对的上下限覆盖
        # **一起退回默认**——落盘后的生效值永远合法（R4：非法一律回退默认）。
        eff = dict(SCREEN_PRESETS_DEFAULT.get(level, {}))
        eff.update(clean)
        if eff.get("fwhm_max") is not None and eff.get("fwhm_min") is not None \
                and eff["fwhm_min"] > eff["fwhm_max"]:
            clean.pop("fwhm_min", None)
            clean.pop("fwhm_max", None)
        if clean:
            out[level] = clean
    return out


def screen_presets():
    """用户自定义覆盖（只含与内置默认不同的项）。每次都读盘，保证多窗口一致。

    文件不存在 / 损坏 / 无权限 → 返回 {}（等同「全部用内置默认」），
    绝不因配置坏掉而让程序起不来。
    兼容两种格式：带外层 `screen_presets` 包装的（本程序写出的），
    以及直接就是 {档位: {...}} 的裸格式（手写/早期版本）。
    """
    try:
        with open(screen_presets_path(), "r", encoding="utf-8") as f:
            raw = json.load(f)
        if isinstance(raw, dict) and isinstance(raw.get("screen_presets"), dict):
            raw = raw["screen_presets"]
        return clean_screen_overrides(raw)
    except Exception:
        return {}


def screen_params(level):
    """返回某档位的**生效**筛选参数（内置默认 ← 用户自定义覆盖）。

    缺省/未知档位回退适中。这是引擎侧唯一入口——`filter_params_for_project`
    通过它拿值，所以用户在齿轮弹框里改完立刻生效，无需改流水线代码。
    """
    base = dict(SCREEN_PRESETS_DEFAULT.get(level)
                or SCREEN_PRESETS_DEFAULT["balanced"])
    base.update(screen_presets().get(level, {}))
    return base


def screen_presets_effective():
    """三档的生效值（弹框初始化用）：{level: {key: value}}。"""
    return dict((lv, screen_params(lv)) for lv in SCREEN_LEVELS)


# 帧组扫描用的扩展名（与识别引擎 astro_image_filter.SUPPORTED_EXTS 同族）
SCAN_EXTS = (".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf", ".dng",
             ".orf", ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")

# v3.0.38：新建项目「探设备型号」只看**纯 FITS**（RAW/PNG 没有标准头可探）。
FITS_EXTS = (".fits", ".fit", ".fts")
# 设备型号关键字优先级：INSTRUME（仪器/相机）→ TELESCOP（望远镜）→ CAMERA。
FITS_DEVICE_KEYS = ("INSTRUME", "TELESCOP", "CAMERA")

# v3.0.39：自动带出时剥掉的**已知后缀**（帧类型 / 处理状态那一类）。
# 大小写不敏感匹配，且**只剥最后一段**——多段名（M42_窄带_SHO）与自带下划线的
# 型号（ASI2600MM_Pro）都不会被误伤。
NAME_SUFFIXES = frozenset((
    "sub", "subs", "light", "lights", "dark", "darks", "flat", "flats",
    "bias", "biases", "calib", "calibration", "raw", "raws", "frame",
    "frames", "stack", "stacked", "master", "align", "aligned", "register",
    "registered", "drizzle", "drizzled", "reject", "rejected", "bad", "good",
    "ok", "compressed", "conv", "converted", "solved", "debayer", "debayered",
))


# --------------------------------------------------------------------------- #
# 路径与读写
# --------------------------------------------------------------------------- #
def config_dir():
    """与 astro_filter_gui_qt.config_dir() 同一口径（这里独立实现，避免循环依赖）。"""
    override = os.environ.get("ASTRO_FILTER_CONFIG_DIR")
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
    return os.path.join(base, "AstroImageFilter")


def library_path():
    return os.path.join(config_dir(), PROJECTS_FILENAME)


def cover_dir():
    """封面缩略图缓存目录。"""
    return os.path.join(config_dir(), "project_covers")


# v3.0.49：封面缩略图落盘（用户要求「新建项目流程里生成并持久化一份封面文件」）
COVER_FILE_EXT = ".jpg"          # 统一 JPG（480×640 星空图约 40KB，PNG 要大一个量级）
# v3.0.54：240×320 → **480×640**。界面 `COVER_W×COVER_H`(240×320) 是**布局基准**
#（卡间距 / 透视焦距 / minHeight 都按它算，k 最大放大 2.0），实际显示最大到
# 480×640——缩略图只有 240×320 就得放大 2 倍，实测锐度 4.6（糊），480×640 是 223。
# 落盘尺寸必须按**显示上限**定，不能按布局基准定。
COVER_FILE_W = 480
COVER_FILE_H = 640
_ILLEGAL_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]')   # Windows 文件名非法字符


def ensure_cover_dir():
    """确保封面目录存在；建不出来（权限 / 只读盘）返回 ""，由调用方记录原因。"""
    d = cover_dir()
    try:
        os.makedirs(d, exist_ok=True)
        return d if os.path.isdir(d) else ""
    except OSError:
        return ""


def safe_filename(name, default="project"):
    """把项目名洗成合法文件名：非法字符 → `_`，压空白，去尾点。

    中文是可用的（Windows / macOS / Linux 都允许），只处理**真的会写失败**的
    9 个 Windows 保留字符 + 控制字符；名字洗完为空时回退 `default`，
    保证「始终有封面落库」（用户边界要求）。
    """
    s = _ILLEGAL_RE.sub("_", (name or "").strip())
    # 尾部点 / 下划线 / 空格一并去掉：Windows 文件名不能以点或空格结尾，而下划线
    # 尾巴（"M42_sub*" → "M42_sub_"）看着像没洗干净的残留
    s = re.sub(r"\s+", " ", s).strip().rstrip("._")
    s = re.sub(r"_{2,}", "_", s)      # 连续下划线压成一个
    return s or default


def cover_file_path_for(proj, ext=COVER_FILE_EXT):
    """算出本项目封面的落盘路径：`<项目名>.jpg`，重名则 `<项目名>_2.jpg`。

    重名判据是「目标文件已存在**且不属于本项目**」——本项目自己的旧封面文件
    直接复用原路径覆盖，否则每重建一次就多一个序号、目录里堆一堆废图。
    """
    d = cover_dir()
    base = safe_filename((proj or {}).get("name"))
    cur = str((proj or {}).get("cover_file") or "").strip()
    cur_abs = os.path.abspath(cur) if cur else ""
    target = os.path.join(d, base + ext)
    if not os.path.exists(target) or os.path.abspath(target) == cur_abs:
        return target
    i = 2
    while i < 1000:
        alt = os.path.join(d, "%s_%d%s" % (base, i, ext))
        if not os.path.exists(alt) or os.path.abspath(alt) == cur_abs:
            return alt
        i += 1
    return os.path.join(d, "%s_%s%s" % (base, (proj or {}).get("id") or "x", ext))


def jpeg_size(path):
    """只读 JPEG 头取 (w, h)，**不解图**（数据层不许依赖 Qt）。

    走到 SOF 段（FFC0~FFCF）就能拿到尺寸，通常在文件头几百字节内；EXIF 可能
    在它前面，故一次读 256KB 兜底。解析不出来返回 (0, 0)——调用方对此应按
    「不当成失效」处理，避免因为读不出尺寸就反复重建。
    """
    try:
        with open(path, "rb") as f:
            data = f.read(262144)
    except Exception:
        return (0, 0)
    if data[:2] != b"\xff\xd8":
        return (0, 0)
    n = len(data)
    i = 2
    while i < n - 9:
        if data[i] != 0xFF:
            i += 1
            continue
        m = data[i + 1]
        if m in (0xD8, 0x01) or 0xD0 <= m <= 0xD7 or m == 0xFF:
            i += 2
            continue
        seg = int.from_bytes(data[i + 2:i + 4], "big")
        if m in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
            return (int.from_bytes(data[i + 7:i + 9], "big"),
                    int.from_bytes(data[i + 5:i + 7], "big"))
        if seg <= 0:
            break
        i += 2 + seg
    return (0, 0)


def cover_file_valid(proj):
    """已落盘的封面缩略图是否**可直接用**（不用重建）。

    两条判据：
      1. 文件还在（项目换机器 / 手删目录后应重新生成）；
      2. v3.0.54：**尺寸够不够**——旧项目落盘的是 240×320，而现目标是
         COVER_FILE_W×COVER_FILE_H（480×640）。尺寸不足即判失效，触发后台
         重建，否则用户打开软件看到的还是会被放大 2 倍的老缩略图。

    尺寸读不出来（非 JPEG / 头损坏）时**判为有效**——宁可先显示，也不要因为
    解析失败就每进一次详情页都重建一遍。
    """
    f = str((proj or {}).get("cover_file") or "").strip()
    if not f or not os.path.isfile(f):
        return False
    w, h = jpeg_size(f)
    if not w or not h:
        return True
    return w >= COVER_FILE_W and h >= COVER_FILE_H


def screen_presets_path():
    """三档筛选参数的用户自定义文件（v3.0.34）。"""
    return os.path.join(config_dir(), SCREEN_FILENAME)


def save_screen_presets(data):
    """原子写「三档筛选参数自定义值」。data 为 {level: {key: value}} 的**生效值**。

    只落盘**与内置默认不同**的项——这样内置默认以后还能继续演进，用户没动过的
    参数会自动跟上，不会被一份全量快照永久锁死。非法键值由 clean_screen_overrides
    丢弃；清洗后为空则删除该文件（等价于「全部恢复默认」）。
    """
    try:
        os.makedirs(config_dir(), exist_ok=True)
        clean = clean_screen_overrides(data)
        diff = {}
        for level, items in clean.items():
            default = SCREEN_PRESETS_DEFAULT.get(level, {})
            d = dict((k, v) for k, v in items.items() if default.get(k) != v)
            if d:
                diff[level] = d
        path = screen_presets_path()
        if not diff:
            # 全部等于默认 → 不留空壳文件，下次改动才是「真·自定义」
            if os.path.exists(path):
                os.remove(path)
            return True
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"schema_version": LIB_SCHEMA, "screen_presets": diff},
                      f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def reset_screen_presets():
    """把三档筛选参数恢复为内置默认（删掉自定义文件）。"""
    try:
        path = screen_presets_path()
        if os.path.exists(path):
            os.remove(path)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# 全局设置文件 settings.json（v3.0.84）
#
# 与 screen_presets.json 分开：那个只装「三档筛选参数」，而且用「只落与出厂默认
# 不同的项」的差异写法——拿它装界面偏好之类的普通键值会把两套规则搅在一起。
# 以后**新增的全局配置项统一进这里**；老的三档留在原文件不动（零迁移风险）。
#
# ⚠️ 取值**只走本节的几个函数**，别处不许自己 open 配置文件——这个项目在
#    「同一个值两处各读一份、各算一套」上反复吃过亏。
# --------------------------------------------------------------------------- #
SETTINGS_FILENAME = "settings.json"

# 全局配置项键名（`settings.json` 的 `stack` 段）——「孤立尺寸出现次数上限」。
# 用途：分组前剔除外挂软件（Siril 等）逐帧裁出来的中间文件；默认 1，可选 1~3。
# 唯一修改入口 `pm.set_isolated_size_max_n()` / 读取口 `pm.isolated_size_max_n()`。
SETTINGS_ISOLATED_SIZE_MAX_N = "isolated_size_max_n"


def settings_path():
    """全局设置文件路径（`config_dir()/settings.json`）。"""
    return os.path.join(config_dir(), SETTINGS_FILENAME)


def load_settings():
    """读全局设置。文件不存在 / 读坏 / 顶层不是对象 → 一律 `{}`（口径同 R4）。"""
    try:
        with open(settings_path(), "r", encoding="utf-8") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_settings(data):
    """原子写全局设置（先写 .tmp 再 os.replace，写坏不留半个 JSON）。"""
    try:
        os.makedirs(config_dir(), exist_ok=True)
        path = settings_path()
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def get_ui_state(key, default=None):
    """读一项**界面状态**（`ui` 段）：记住用户上次的手势、展开态这类偏好。"""
    ui = load_settings().get("ui")
    return ui.get(key, default) if isinstance(ui, dict) else default


def set_ui_state(key, value):
    """写一项界面状态。value 传 `None` 表示删掉这一项（不留垃圾键）。"""
    data = load_settings()
    ui = data.get("ui")
    if not isinstance(ui, dict):
        ui = {}
    if value is None:
        ui.pop(key, None)
    else:
        ui[key] = value
    if ui:
        data["ui"] = ui
    else:
        data.pop("ui", None)
    return save_settings(data)


def _now_str():
    # R9：strftime 格式串内禁止中文，这里全数字格式，安全
    return time.strftime("%Y-%m-%d %H:%M")


def new_id():
    """项目 id（v3.0.24：补随机后缀）。

    旧实现只有秒级时间戳——同一秒内连续新建多个项目会得到相同 id，
    处理队列按 id 匹配（cancel / position_of）会误伤同名项目。
    """
    import uuid
    return "p%s-%s" % (time.strftime("%Y%m%d%H%M%S"), uuid.uuid4().hex[:6])


# --------------------------------------------------------------------------- #
# 默认模板
# --------------------------------------------------------------------------- #
def default_project(name="新建项目"):
    """新建一个项目的完整默认结构（所有键都给默认值，读盘缺失时按此补齐）。

    v3.0.13：器材默认套用 `gear_presets` 的默认机型（ZWO Seestar S30 Pro），
    像素尺寸 / 口径 / 焦距 / 焦比 / 滤镜 / 赤道仪一并填好，用户改型号即可整体换。
    """
    ts = _now_str()
    p = {
        "id": new_id(),
        "name": name,
        "target": {
            "name": "",           # 天体名，如 M42 / NGC 7000
            "type": TARGET_TYPES[0],
            "constellation": "",  # 星座
            "ra": "",             # 赤经（可选，留空即可）
            "dec": "",            # 赤纬（可选）
            "note": "",           # 目标备注
        },
        "created": ts,
        "modified": ts,
        "tags": [],
        "raw_dir": "",            # 原始素材目录（一键执行的筛选输入源；缺则回退首个亮帧组目录）
        # v3.0.65：天区分组门槛（偏移超过「视场 × 该百分比」就算换片）。
        # 默认 50 = 半个视场；每项目可调（详情页帧组卡有入口）。
        "pointing_tol_pct": DEFAULT_POINTING_TOL_PCT,
        # v3.1.3：**上次扫描留下的原始素材清单**（筛掉成品/中间文件之后的帧路径
        # 集合，排序后存）。用途 = 下次点「扫描」时比对素材有没有增减：
        #   · 一样 → 分组不动（除非用户改过门槛值）；
        #   · 增加 / 减少 → 按三级规则完整重跑一遍。
        # ⚠️ 它必须记**扫描那一刻**的清单，不能拿 `sessions` 反推——用户按过
        # 「重新分组」后 `sessions` 已是三级分组结果，反推出来的清单会失真。
        "scan_manifest": [],
        # v3.1.4：上次扫描/重新分组时**实际生效**的门槛值（用来判断用户有没有改过
        # 门槛框）。与 `pointing_tol_pct` 分开：后者是「当前在用值」，
        # 这个是「上次算分组时用的值」，两者不等 = 用户改过 → 需要重算第三层。
        "group_tol_pct": 0.0,
        "cover": "",              # 封面图路径（空=用默认星空占位）
        # v3.0.49：封面缩略图**落盘**。`cover` 是**源图**（用户选的那张大图），
        # `cover_file` 才是界面显示用的小缩略图——二者不要混用。
        "cover_file": "",         # 生成的封面缩略图文件（<配置目录>/project_covers/）
        "cover_origin": "",       # 来源：手动指定 / 成片导出 / 堆栈成品 / 默认封面
        "cover_error": "",        # 上次生成失败的原因（成功为空）
        "status": "进行中",        # 进行中 / 已完成 / 搁置
        "gear": {
            "camera_type": "osc",
            "camera_model": "",
            "sensor": "",          # v3.0.13：传感器型号（预设自动填，可手改）
            "pixel_size": 0.0,     # μm
            "gain": 100,
            "offset": 50,
            "sensor_temp": -10.0,  # 制冷温度 ℃
            "binning": 1,
            "telescope": "",
            "aperture": 0,         # mm
            "focal": 0,            # mm
            "f_ratio": 0.0,
            "mount": "",
            "guiding": "",
            "filters": [],         # 本次用到的滤镜（多选项，界面用复选）
        },
        "sessions": [],            # 帧组：见 default_session()
        "calib": {
            "mode": "library",     # library=用主校准库 / session=用同批帧 / off=不校准
            "dark_lib": "",
            "flat_lib": "",
            "bias_lib": "",
            # v3.0.57：默认**关**（只有亮场时不该开）；新建项目首次扫描后
            # 由 auto_use_flat_dark() 按帧组决定。
            "use_flat_dark": False,
            "match_temp_tol": 2.0,   # 暗场匹配温度容差 ℃
            "match_gain_tol": 0,     # 暗场匹配增益容差
            "match_exp_tol": 0.0,    # 暗场匹配曝光容差 秒
        },
        "output": {
            "dir": "",
            "name_tpl": "{target}_{filter}_{exp}s",
            "save_fits": True,
            "save_png": True,
            "save_report": True,
            "keep_process": False,
            "process_dir": "",
        },
        "process": {               # 键名与 stack_page_qt.collect_config() 保持一致
            "src_mode": "指定目录",
            "src_dir": "",
            "screen": "balanced",    # v3.0.14：筛选参数三档（严格/适中/粗略）
            "align": "similarity",
            "align_strategy": "chain",
            "stack": "kappa",
            "ref": "best",
            "ref_frame": "",
            "kappa": "3",
            "kappa_iters": "3",
            # v1.21：非对称剔除阈值（留空 = 与 kappa 对称，即旧行为）；高侧收紧清热像素、
            # 低侧放宽保住无平场时边缘的暗弱信号
            "kappa_low": "",
            "kappa_high": "",
            # v1.21：稳健 σ（默认关）——开=中位数起点 + 1.4826×MAD，压制固定图案热像素；
            # 实测会把星翼当真离群裁掉（亮星测光暗约 3%），素材无孤立热点时保持关闭
            "robust_sigma": False,
            # v3.0.57：默认改为**不分段：全部帧一起叠加**（用户要求）。
            # 判定「不分段」一律用末项 SEG_TEXTS[-1]（v3.0.51 起索引含义已变）。
            "seg": SEG_TEXTS[-1],
            "seg_min_frac": "0.80",
            "canvas": CANVAS_VALUES["max"],   # v3.0.15：画幅默认最大化
            "min_cover": "1",                  # v3.0.15：最小覆盖帧数（整数；引擎语义，非百分比）
            "parallel": "balanced",
            "gpu": "auto",
            "sky_norm": True,        # v3.0.14：天光背景归一化默认开启
            "sky_norm_mode": "add",  # v1.21：add=加性平移（默认，保通量）；mul=乘性缩放（拉平混滤镜透过率差）
            "out_custom": False,
            "out_dir": "",
        },
        "stats": {                 # 由 project_stats() 重算，界面只读
            "light_frames": 0,
            "light_hours": 0.0,
            "filters": [],
            "last_session": "",
        },
    }
    # v3.0.13：默认器材（ZWO Seestar S30 Pro）。预设缺失时保持上面的空默认值。
    _d = gp.default_preset()
    if _d is not None:
        try:
            gp.apply_preset(p["gear"], _d)
        except Exception:
            pass
    return p


def default_session(kind="light", filt="L", exposure=300.0, count=0, directory=""):
    """一个帧组（同一夜 / 同一滤镜 / 同一曝光的一批帧）。"""
    return {
        "id": "s%s" % time.strftime("%Y%m%d%H%M%S"),
        "kind": kind,          # light / dark / flat / bias / flatdark
        "filter": filt,
        "exposure": exposure,  # 单帧曝光 秒
        "count": count,        # 帧数（可手填，可按目录扫描刷新）
        "gain": 100,
        "temp": -10.0,
        "date": time.strftime("%Y-%m-%d"),
        "dir": directory,
        "note": "",
        "frames": [],          # v3.0.14：扫描得到的逐帧清单（目录级继承用）
    }


# --------------------------------------------------------------------------- #
# 补齐 / 校验
# --------------------------------------------------------------------------- #
def _fill(dst, default):
    """按 default 递归补齐 dst 缺失的键；类型不符的整项回退默认值。"""
    for k, v in default.items():
        if k not in dst:
            dst[k] = v
            continue
        if isinstance(v, dict):
            if not isinstance(dst[k], dict):
                dst[k] = dict(v)
            else:
                _fill(dst[k], v)
        elif isinstance(v, list):
            if not isinstance(dst[k], list):
                dst[k] = list(v)
    return dst


def normalize_project(proj):
    """读盘后补齐字段 + 修正非法取值（非法值一律回退默认，不写盘）。"""
    if not isinstance(proj, dict):
        return default_project()
    p = _fill(proj, default_project(proj.get("name") or "新建项目"))
    if not p.get("id"):
        p["id"] = new_id()
    # v3.0.49：封面三字段一律归一成字符串——老库里没有这些键时由 _fill 补 ""，
    # 若被写成 None / 数字，界面 `os.path.isfile(None)` 会抛，故再兜一层。
    for _k in ("cover", "cover_file", "cover_origin", "cover_error"):
        p[_k] = str(p.get(_k) or "")
    g = p["gear"]
    if g.get("camera_type") not in CAMERA_TYPES:
        g["camera_type"] = "osc"
    c = p["calib"]
    if c.get("mode") not in ("library", "session", "off"):
        c["mode"] = "library"
    pr = p["process"]
    if pr.get("canvas") not in CANVAS_VALUES.values():
        pr["canvas"] = CANVAS_VALUES["min"]
    if pr.get("stack") not in STACK_VALUES:
        pr["stack"] = "kappa"
    # v3.0.23：kappa 在数据层统一清洗——旧项目库里遗留的 "3.0,2.5" / "3.0"
    # 会在 load_library / save_library 时被就地修正为 "3"，详情页不再显示旧值。
    pr["kappa"] = norm_kappa(pr.get("kappa"))
    pr["kappa_iters"] = norm_kappa(pr.get("kappa_iters"))
    if pr.get("ref") not in REF_VALUES:
        pr["ref"] = "best"
    if pr.get("align") not in ALIGN_VALUES:
        pr["align"] = "similarity"
    if pr.get("align_strategy") not in ALIGN_STRGY_VALUES:
        pr["align_strategy"] = "chain"
    if pr.get("parallel") not in PAR_VALUES:
        pr["parallel"] = "balanced"
    if pr.get("gpu") not in GPU_VALUES:
        pr["gpu"] = "auto"
    # v3.0.57：非法值回退仍是 SEG_TEXTS[0]——**只改新建默认、不改既有数据**：
    # normalize 只在读到非法值（如旧版「指定段号」）时才动它，合法取值一律保留。
    if pr.get("seg") not in SEG_TEXTS:
        pr["seg"] = SEG_TEXTS[0]
    if pr.get("src_mode") not in SRC_TEXTS:
        pr["src_mode"] = SRC_TEXTS[2]
    if pr.get("screen") not in SCREEN_LEVELS:
        pr["screen"] = "balanced"
    if "sky_norm" not in pr:          # v3.0.14：缺省默认开启
        pr["sky_norm"] = True
    # v1.21：新增键的就地补缺（旧库无这两项时给安全默认——留空/加性，与旧行为一致）
    pr.setdefault("kappa_low", "")
    pr.setdefault("kappa_high", "")
    pr["robust_sigma"] = bool(pr.get("robust_sigma", False))
    if pr.get("sky_norm_mode") not in ("add", "mul"):
        pr["sky_norm_mode"] = "add"
    for s in p["sessions"]:
        if not isinstance(s, dict):
            continue
        _fill(s, default_session())
        if s.get("kind") not in FRAME_KINDS:
            s["kind"] = "light"
        if not isinstance(s.get("frames"), list):
            s["frames"] = []
    return p


# --------------------------------------------------------------------------- #
# 库读写
# --------------------------------------------------------------------------- #
def load_library():
    """读取项目库；文件不存在 / 损坏时返回空库（调用方按空列表处理）。"""
    try:
        with open(library_path(), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        if not isinstance(data, dict):
            return []
        items = data.get("projects")
        if not isinstance(items, list):
            return []
        return [normalize_project(p) for p in items if isinstance(p, dict)]
    except Exception:
        return []


def save_library(projects):
    """原子写库（先 .tmp 再替换）。projects 为 dict 列表。"""
    try:
        os.makedirs(config_dir(), exist_ok=True)
        path = library_path()
        tmp = path + ".tmp"
        payload = {"schema_version": LIB_SCHEMA,
                   "projects": [normalize_project(p) for p in projects]}
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


# --------------------------------------------------------------------------- #
# 统计
# --------------------------------------------------------------------------- #
def first_frame_dir(proj):
    """返回帧组里首个亮帧（light）所在的目录，作为输出/过程目录的默认值。

    没有亮帧时退回第一个有逐帧清单的帧组目录；再没有则 ""。
    空字符串表示「由引擎按源帧目录兜底」。
    """
    if not isinstance(proj, dict):
        return ""
    for s in (proj.get("sessions") or []):
        if s.get("kind") not in ("light", None, ""):
            continue
        frames = s.get("frames") or []
        if frames:
            d = os.path.dirname(frames[0].get("path") or "")
            if d:
                return d
        if s.get("dir"):
            return s["dir"]
    for s in (proj.get("sessions") or []):
        frames = s.get("frames") or []
        if frames:
            d = os.path.dirname(frames[0].get("path") or "")
            if d:
                return d
    return ""


def default_output_dir(proj):
    """输出目录默认值：帧组首个亮帧所在文件夹（与引擎空 out_dir 行为一致）。"""
    return first_frame_dir(proj)


PROCESS_SUBDIR = "process_files"      # 过程文件子目录名
#  ↑ 与引擎 `astro_stack.PROCESS_SUBDIR` 同名同义（两处必须一致）


def process_dir_of(proj):
    """**过程文件目录 —— 唯一出口（v3.0.81）**。

    星点缓存 / 对齐数据 CSV / 运行流水 / 运行台账 / 筛选报告 / 筛选缓存 /
    堆栈结果 —— 全部落这一个目录，素材目录里只剩素材与成品。

    规则（顺序即优先级）：
      ① 项目设了 `output.process_dir`（详情页「过程目录」框）→ 原样用它；
      ② 没设 → `<素材目录>\\process_files`。素材目录取 `raw_dir`，没有则退到
         「帧组首个亮帧所在文件夹」——与引擎 `process_dir` 为空时的兜底一致；
      ③ 连基准目录都没有 → ""（由调用方决定退到哪）。

    背景：引擎（astro_stack）v1.13 起就默认落 `<源帧文件夹>\\process_files`，
    但 v3.0.47 新建项目时把本字段**显式填成了素材目录本身**，而引擎的规矩是
    「填了就直接用该目录、不再套子目录」→ 过程文件又散回素材目录根。
    v3.0.81 起新建填 `<素材目录>\\process_files`，旧值由 `migrate_process_dir()`
    在打开详情页时修正。
    """
    o = proj if isinstance(proj, dict) else {}
    d = str((o.get("output") or {}).get("process_dir") or "").strip()
    if d:
        return d
    base = str(o.get("raw_dir") or "").strip() or first_frame_dir(o)
    return os.path.join(base, PROCESS_SUBDIR) if base else ""


def default_process_dir(proj):
    """（旧名，等价 `process_dir_of`；保留给既有调用点，新代码请用后者）"""
    return process_dir_of(proj)


def migrate_process_dir(proj):
    """把「过程目录被填成素材目录本身」的旧项目修正成 `<素材目录>\\process_files`。

    v3.0.81：只改**能确定是旧自动值**的（值恰好等于素材目录 / 输出目录 /
    帧组首个亮帧目录）；**用户手填的其它目录一律不碰**。
    返回 `(changed, old, new)`：changed 为 True 时由调用方负责把 proj 落库。
    """
    if not isinstance(proj, dict):
        return False, "", ""
    out = proj.get("output")
    if not isinstance(out, dict):
        return False, "", ""
    cur = str(out.get("process_dir") or "").strip()
    if not cur:
        return False, "", ""

    def _norm(x):
        try:
            return os.path.normcase(os.path.abspath(str(x)))
        except (OSError, ValueError, TypeError):
            return ""

    c = _norm(cur)
    for x in (proj.get("raw_dir"), out.get("dir"), first_frame_dir(proj)):
        if x and c == _norm(x):
            new = os.path.join(cur, PROCESS_SUBDIR)
            out["process_dir"] = new
            return True, cur, new
    return False, cur, cur


def project_stats(proj):
    """重算项目统计：亮帧数 / 总积分（小时）/ 用到的滤镜 / 最近拍摄日期。"""
    frames = 0
    seconds = 0.0
    filts = []
    dates = []
    for s in proj.get("sessions", []):
        if not isinstance(s, dict) or s.get("kind") != "light":
            continue
        try:
            n = int(float(s.get("count") or 0))
            exp = float(s.get("exposure") or 0.0)
        except (TypeError, ValueError):
            continue
        frames += n
        seconds += n * exp
        f = (s.get("filter") or "").strip()
        if f and f not in filts:
            filts.append(f)
        d = (s.get("date") or "").strip()
        if d:
            dates.append(d)
    st = proj.setdefault("stats", {})
    st["light_frames"] = frames
    st["light_hours"] = round(seconds / 3600.0, 2)
    st["filters"] = filts
    st["last_session"] = max(dates) if dates else ""
    return st


def frame_count(proj, kind="light"):
    n = 0
    for s in proj.get("sessions", []):
        if isinstance(s, dict) and s.get("kind") == kind:
            try:
                n += int(float(s.get("count") or 0))
            except (TypeError, ValueError):
                pass
    return n


# --------------------------------------------------------------------------- #
# 帧组自动扫描（v3.0.14 新增，纯数据层、无 Qt 依赖）
# --------------------------------------------------------------------------- #
def read_fits_cards(path, max_blocks=64):
    """轻量解析 FITS 主头所有卡片，返回 {KEY: value_str}；非 FITS / 损坏返回 {}。

    只读头块、不碰像素，与 astro_stack.parse_fits_geometry 思路一致但保留全部
    卡片（类型 / 滤镜 / 曝光 / 拍摄时间 / 增益 / 温度 / 是否已堆栈都从这里取）。
    """
    cards = {}
    try:
        with open(path, "rb") as f:
            for _ in range(max_blocks):
                blk = f.read(2880)
                if len(blk) < 2880:
                    break
                for k in range(0, 2880, 80):
                    card = blk[k:k + 80].decode("ascii", "ignore")
                    if card[:8].strip() == "END":
                        return cards
                    if "=" in card[:9]:
                        key = card[:8].strip().upper()
                        if key and key not in cards:
                            cards[key] = card.split("=", 1)[1].split("/", 1)[0].strip()
    except Exception:
        return {}
    return cards


def _hdr_str(cards, *keys):
    for k in keys:
        v = cards.get(k.upper() if isinstance(k, str) else k)
        if v:
            return str(v).strip().strip("'").strip('"')
    return ""


def _num(cards, *keys):
    v = _hdr_str(cards, *keys)
    if v:
        try:
            return float(v)
        except (TypeError, ValueError):
            return 0.0
    return 0.0


def is_stacked(cards, name):
    """判断该帧是否「已经堆栈/合成好的成品」，扫描时应忽略。

    判定（任一命中即视为已堆栈）：
      - 头 NCOMBINE > 1（多帧合成）；
      - 头 OBJECT/TITLE 含 stack/integrated/master/final/result/auto；
      - 文件名含 stack/master/integrated/final/autostack/drizzle。
    关键词用子串匹配，避开了 _st / stars 这类误伤。
    """
    ncombine = _hdr_str(cards, "NCOMBINE")
    if ncombine:
        try:
            if float(ncombine) > 1:
                return True
        except (TypeError, ValueError):
            pass
    obj = _hdr_str(cards, "OBJECT", "TITLE", "IMAGEID").lower()
    if any(k in obj for k in ("stack", "integrated", "master", "final",
                              "result", "auto")):
        return True
    nl = name.lower()
    if any(k in nl for k in ("stack", "master", "integrated", "final",
                            "autostack", "drizzle")):
        return True
    return False


def _detect_kind(cards, name):
    t = _hdr_str(cards, "IMAGETYP", "FRAME", "OBSTYPE").lower()
    if t:
        if "dark" in t and "flat" in t:
            return "flatdark"
        if "flat" in t:
            return "flat"
        if "bias" in t or "zero" in t:
            return "bias"
        if "dark" in t:
            return "dark"
        if "light" in t:
            return "light"
    n = name.lower()
    if "flatdark" in n or "dflat" in n or "flat_dark" in n:
        return "flatdark"
    if "dark" in n:
        return "dark"
    if "flat" in n:
        return "flat"
    if "bias" in n or "zero" in n:
        return "bias"
    return "light"


def _detect_filter(cards, name):
    f = _hdr_str(cards, "FILTER", "FILT").strip()
    if f and f.lower() not in ("none", "n/a", "clear", "-", ""):
        return f
    nl = name.lower()
    # 优先匹配长 token，避免 "L" 误中 "light" 之类
    for tok in ("sho", "lrgb", "l-ultimate", "l-extreme", "uv/ir cut",
                "ha", "oiii", "sii", "hβ", "hα", "l", "r", "g", "b"):
        if tok in nl:
            # 单字母 token 需要词边界，避免 "l" 误中 "light"/"galaxy"
            if len(tok) == 1 and not re.search(r"(?<![a-z])%s(?![a-z])" % tok, nl):
                continue
            return tok.upper() if len(tok) == 1 else tok
    return ""


def _detect_exposure(cards, name):
    v = _hdr_str(cards, "EXPTIME", "EXPOSURE", "EXP_TIME", "EXPOSURE_TIME")
    if v:
        try:
            return round(float(v), 3)
        except (TypeError, ValueError):
            pass
    m = re.search(r"(\d+(?:\.\d+)?)\s*s\b", name, re.I)
    if m:
        return round(float(m.group(1)), 3)
    return 0.0


def _detect_date(cards, name, mtime):
    v = _hdr_str(cards, "DATE-OBS", "DATE_OBS", "DATE")
    if v:
        d = v.split("T")[0].strip()
        if re.match(r"\d{4}-\d{2}-\d{2}", d):
            return d
    return time.strftime("%Y-%m-%d", time.localtime(mtime))


def strip_name_suffix(name, strip_short=False):
    """剥掉尾部的**下划线后缀**；只剥最后一段，大小写不敏感（v3.0.39）。

    自动带出的项目名 / 设备名常常挂着帧类型尾巴（`M42_sub`、`Seestar S50_sub`），
    用户要的是名字本身。但**不能一律砍最后一段**——多段名 `M42_窄带_SHO` 会被
    砍成 `M42_窄带`、型号 `ASI2600MM_Pro` 会被砍成 `ASI2600MM`，都是误伤。
    所以只认**已知后缀**（`NAME_SUFFIXES`，帧类型 / 处理状态那一类）。

    Args:
        strip_short: True 时额外剥掉「纯数字」或「≤3 个 ASCII 字母」的尾段
            （设备名专用：`S50_001` 的 `001`；项目名不要开，否则中文短尾段
            `M42_窄带` 会被剥掉）。

    剥不动就原样返回；空串 / 无下划线 / 尾段为空都不动。
    """
    s = (name or "").strip()
    if "_" not in s:
        return s
    head, tail = s.rsplit("_", 1)
    if not head or not tail:
        return s                      # 以下划线开头或结尾：不是后缀，不动
    low = tail.lower()
    if low in NAME_SUFFIXES:
        return head
    if strip_short:
        if tail.isdigit():
            return head
        # 限定 ASCII 字母：中文尾段（「窄带」等）isalpha() 也是 True，不能误剥。
        # 且**排除 Title case**（Pro / Max / Mini / Plus 这类首字母大写的型号词）——
        # 只剥全小写或全大写的短标记（cam / v2 不是纯字母、RGB 全大写算标记）。
        if (len(tail) <= 3 and tail.isascii() and tail.isalpha()
                and (tail.islower() or tail.isupper())):
            return head
    return s


def find_first_fits(root, max_items=50000):
    """递归找素材目录里的**第一个** FITS 文件；找不到返回 ""。

    v3.0.38 新建项目用：只需读一个文件的头就能拿到设备型号，不必把所有帧都
    过一遍。遍历顺序稳定（目录内按名排序、子目录按名排序），所以同一个素材
    目录每次探到的都是同一个文件，不会时有时无。

    max_items 是**防卡界面**的上限：只 stat 不读内容，正常素材目录几十毫秒就能
    命中；万一用户指到了整个磁盘根目录，遍历到上限就放弃（返回 ""），不会把
    新建项目对话框卡死。
    """
    root = (root or "").strip()
    if not root or not os.path.isdir(root):
        return ""
    seen = 0
    try:
        for dirpath, dirnames, filenames in os.walk(root):
            dirnames.sort()
            for fn in sorted(filenames):
                seen += 1
                if seen > max_items:
                    return ""
                if os.path.splitext(fn)[1].lower() in FITS_EXTS:
                    return os.path.join(dirpath, fn)
    except Exception:
        return ""
    return ""


def probe_device_name(root):
    """从素材目录探「拍摄设备名称」：找第一个 FITS → 读头取设备型号。

    关键字优先级 **INSTRUME → TELESCOP → CAMERA**，取第一个非空值（INSTRUME 是
    FITS 标准的「仪器 / 相机」键，TELESCOP 是望远镜名，两者覆盖绝大多数情况）。
    只读头块、不碰像素，几十 KB 的 IO，同步调用也不卡。

    探不到（目录里没 FITS、或头里没这几个键）一律返回 **""**，由调用方决定是
    留空还是提示——v3.0.38 起「拍摄设备名称」不再是必填项。

    v3.0.39：读到的值先过 `strip_name_suffix(..., strip_short=True)`，剥掉
    `Seestar S50_sub` 这类尾巴（设备名额外剥纯数字 / ≤3 字母的短段，如 `_001`）。
    """
    fp = find_first_fits(root)
    if not fp:
        return ""
    try:
        cards = read_fits_cards(fp)
    except Exception:
        return ""
    return strip_name_suffix(_hdr_str(cards, *FITS_DEVICE_KEYS),
                             strip_short=True)


def scan_frames(root, exts=None, on_progress=None):
    """递归扫描素材目录，识别原始帧并自动分组（已堆栈的忽略）。

    返回 sessions 列表，每个元素结构与 default_session() 兼容，并额外带 `frames`
    逐帧清单（供处理栏目录级继承与列表展开）：
      {id, kind, filter, exposure, count, gain, temp, date, dir, note, frames:[...]}
    分组键 = (所在文件夹, 拍摄日期, 类型, 滤镜, 曝光)（v3.0.59 起加入文件夹，
    旧版不含文件夹，会把不同子文件夹的素材合并）；按 日期→文件夹→类型→滤镜→曝光 排序。

    非 FITS（RAW/PNG/TIFF）没有标准头，类型/滤镜/曝光靠文件名推断，拍摄日期
    退回文件修改时间；FITS 全部走 read_fits_cards 读头。识别不出细节时留空/0，
    不抛异常。

    on_progress（v3.0.61）：可选回调 `on_progress(已扫描文件数, 当前文件名)`，
    每读一帧调一次——界面据此显示扫描进度（此前是静默扫描，用户提过）。
    """
    if exts is None:
        exts = SCAN_EXTS
    root = (root or "").strip()
    if not root or not os.path.isdir(root):
        return []
    frames = []
    seen = 0
    for dirpath, _, files in os.walk(root):
        for fn in files:
            ext = os.path.splitext(fn)[1].lower()
            if ext not in exts:
                continue
            fp = os.path.join(dirpath, fn)
            seen += 1
            if on_progress is not None:
                try:
                    on_progress(seen, fn)
                except Exception:
                    pass
            try:
                cards = read_fits_cards(fp)
            except Exception:
                cards = {}
            base = os.path.splitext(fn)[0]
            if is_stacked(cards, base):
                continue
            try:
                mtime = os.path.getmtime(fp)
            except OSError:
                mtime = time.time()
            frames.append({
                "path": fp, "name": fn,
                "kind": _detect_kind(cards, base),
                "filter": _detect_filter(cards, base),
                "exposure": _detect_exposure(cards, base),
                "date": _detect_date(cards, base, mtime),
                "gain": _num(cards, "GAIN", "GAIN SET"),
                "temp": _num(cards, "CCD-TEMP", "CCDTEMP", "SET-TEMP",
                             "TEMPERAT", "DET-TEMP"),
            })
    # v3.0.59：分组键加上「所在文件夹」。
    # 旧版是 (日期, 类型, 滤镜, 曝光)，**不看目录**——于是根目录下不同子文件夹
    # 的素材，只要那四项相同就被合并成一组（用户：子文件夹名字常代表「另一批
    # 素材 / 另一个人拍的」，合并后完全分不出来）。
    # 加上目录后每个子文件夹各自成组；同一文件夹内同晚同参数的多帧照旧正常合并。
    groups = {}
    for f in frames:
        key = (os.path.dirname(f["path"]), f["date"], f["kind"],
               f["filter"], f["exposure"])
        groups.setdefault(key, []).append(f)
    sessions = []
    for (folder, date, kind, filt, exp), fr in groups.items():
        fr_sorted = sorted(fr, key=lambda x: x["path"])
        sessions.append({
            "id": "s%s_%d" % (int(time.time()), len(sessions)),
            "kind": kind, "filter": filt, "exposure": exp,
            "count": len(fr_sorted),
            "gain": fr_sorted[0]["gain"], "temp": fr_sorted[0]["temp"],
            "date": date, "dir": folder, "note": "",
            "frames": [{"path": x["path"], "name": x["name"], "kind": x["kind"],
                        "filter": x["filter"], "exposure": x["exposure"],
                        "date": x["date"], "gain": x["gain"], "temp": x["temp"]}
                       for x in fr_sorted],
        })
    sessions.sort(key=lambda s: (s["date"], s["dir"], s["kind"],
                                 s["filter"], s["exposure"]))
    return sessions


# --------------------------------------------------------------------------- #
# 指向分裂检测 / 按坐标拆分（v3.0.61）
# --------------------------------------------------------------------------- #
# 背景：用户拍马赛克时会**移动视角**，但相机自动生成的文件名前后缀完全一样、
# 帧头 OBJECT 也是同一个（实测 IC 4996_sub\lights 里 548 帧全叫
# `Light_IC 4996_60.0s_IRCUT_日期-时间.fit`）。于是程序把它们当成一组，一锅炖。
# 唯一可靠的判据是帧头里的指向中心 RA/DEC：同一片天区即使有指向误差也只差
# 零点几度，换了视角差 2°（实测），一眼可分。
#
# 阈值不写死：视场由帧头光学参数现算 ——
#     像素角尺度(arcsec/px) = 206.264806 × XPIXSZ(μm) / FOCALLEN(mm)
#     视场 = 画幅像素数 × 像素角尺度
# 取不到光学参数时回退到 DEFAULT_HALF_FOV_DEG（保守值）。

DEFAULT_HALF_FOV_DEG = 1.0        # 取不到 FOCALLEN/XPIXSZ 时的半视场兜底（度）

# --------------------------------------------------------------------------- #
# 孤立尺寸剔除（v3.0.106）：把「加工过的中间产物」挡在分组之外
# --------------------------------------------------------------------------- #
# 为什么要这条：叠加时如果混进 Siril / PixInsight 等外部软件留下的中间文件，
# 画布会取并集、边缘覆盖不足 → 成品边上出现黑条。
#
# 实测（J:/seestar/NGC7000  MOSCI）：Siril 对每帧做「旋转对齐 → 裁外接矩形」，
# 于是产出 6 个 `r_L_0000N.fit`，尺寸各异且**离原始尺寸可远可近**——
#   2277×3904 / 2161×3839（旋转后外接矩形变大）
#   1207×2103 / 1183×2090 / 1216×2108 / 1172×2083（裁掉黑边后变小）
# 所以「尺寸≈主尺寸」这种几何判据不成立（能差 5%~12%）。
#
# 可靠判据是**出现次数**：原始素材总是成批的（同尺寸几十上百帧），
# 而加工产物是逐帧单出的 —— 同尺寸在整批里只出现 1 次。
DEFAULT_ISOLATED_SIZE_MAX_N = 1       # 默认 1：同尺寸出现 ≤1 次即视为孤立
ISOLATED_SIZE_MAX_N_MIN = 1           # 可选范围下限
ISOLATED_SIZE_MAX_N_MAX = 3           # 可选范围上限


def normalize_isolated_size_max_n(v):
    """把用户填的「孤立尺寸出现次数上限」夹到合法区间 → int。

    非法 / 空 / ≤0 → 返回默认 1。全局唯一出口，别处不许自己解析。
    """
    try:
        n = int(float(str(v).strip()))
    except (TypeError, ValueError):
        return DEFAULT_ISOLATED_SIZE_MAX_N
    if n <= 0:
        return DEFAULT_ISOLATED_SIZE_MAX_N
    return max(ISOLATED_SIZE_MAX_N_MIN, min(ISOLATED_SIZE_MAX_N_MAX, n))


def isolated_size_max_n():
    """取全局「孤立尺寸出现次数上限」→ int（默认 1）。

    落 `config_dir()/settings.json` 的 `stack` 段（键 `isolated_size_max_n`），
    未设置 / 读坏一律回默认 —— 这是该配置项**唯一**的读取入口。
    """
    st = load_settings().get("stack")
    raw = st.get(SETTINGS_ISOLATED_SIZE_MAX_N) if isinstance(st, dict) else None
    return normalize_isolated_size_max_n(raw)


def set_isolated_size_max_n(value):
    """写全局「孤立尺寸出现次数上限」。value 传 None 表示删掉该项、回默认。"""
    data = load_settings()
    st = data.get("stack")
    if not isinstance(st, dict):
        st = {}
    if value is None:
        st.pop(SETTINGS_ISOLATED_SIZE_MAX_N, None)
    else:
        st[SETTINGS_ISOLATED_SIZE_MAX_N] = normalize_isolated_size_max_n(value)
    if st:
        data["stack"] = st
    else:
        data.pop("stack", None)
    return save_settings(data)


def filter_isolated_size(items, max_n=None):
    """从 `[(宽, 高, 任意载荷), ...]` 里剔掉「孤立的加工产物」→ 新列表。

    参数：
        items : 可迭代，每项是 `(宽, 高, payload)`；宽/高为 0 的项原样保留
                （读不到尺寸就不敢乱删）。
        max_n : 允许的「同尺寸出现次数」上限；None → 取全局配置
                （`isolated_size_max_n()`，默认 1）。

    规则：某个画幅尺寸在整批里出现次数 **≤ max_n** → 视为孤立（逐帧单出的
    加工产物），整档剔掉；出现次数 ≥ max_n+1 的（真正成批的原始素材）全留。
    用户口径：单帧真素材不额外保护。

    返回：保留下来的 `(宽, 高, payload)` 列表。
    """
    rows = list(items)
    if max_n is None:
        max_n = isolated_size_max_n()
    lim = normalize_isolated_size_max_n(max_n)

    counts = {}
    for w, h, _ in rows:
        if w > 0 and h > 0:
            counts[(w, h)] = counts.get((w, h), 0) + 1

    return [(w, h, payload) for w, h, payload in rows
            if w <= 0 or h <= 0 or counts[(w, h)] > lim]


# 天区分组门槛（v3.0.65）：偏移量超过「视场 × 该百分比」就算换了片天区。
# 默认 50% = 取半视场（v3.0.61 起的口径，保持兼容）；可按项目在详情页调整。
# 用户场景：实际拍摄时移动范围不一定是半视场，可能只挪 30% 就该分开，
# 也可能是马赛克重叠、挪 70% 才算换片 —— 所以做成每项目可调的参数。
DEFAULT_POINTING_TOL_PCT = 50.0
POINTING_TOL_MIN = 1.0     # v3.0.95：5 → 1（用户口径「范围改为 1~100%」）
POINTING_TOL_MAX = 100.0


def normalize_pointing_tol(v):
    """把用户填的天区门槛百分比夹到合法区间 → float。

    非法 / 空 → 返回默认 50.0（视为「取半视场」，与旧行为一致）。
    """
    try:
        f = float(str(v).strip().rstrip("%"))
    except (TypeError, ValueError):
        return DEFAULT_POINTING_TOL_PCT
    if f <= 0:
        return DEFAULT_POINTING_TOL_PCT
    return max(POINTING_TOL_MIN, min(POINTING_TOL_MAX, f))


def pointing_tol_of(proj):
    """取某个项目的天区门槛 → (half_x_ratio, half_y_ratio)。

    返回值是**视场的比例**（0.5 = 半个视场）——直接喂给 `cluster_by_pointing`
    的 hx / hy 即可（那里本来就是「半视场」语义）。
    """
    pct = normalize_pointing_tol((proj or {}).get("pointing_tol_pct")
                                 if isinstance(proj, dict) else None)
    r = pct / 100.0
    return r, r


# --------------------------------------------------------------------------- #
# 素材增减比对 / 门槛改动判断（v3.1.3）——「扫描」与「重新分组」两个按钮的判据
# --------------------------------------------------------------------------- #
def scan_manifest(sessions):
    """从扫描结果里取「原始素材清单」→ 排序后的帧路径列表。

    ⚠️ 用户口径（2026-10-09）：**要按完整路径严格比对每一帧**，
    不能只比数量（A 删 5 帧 B 加 5 帧，数量一样但其实换了素材），
    也不能只比文件名（不同子文件夹里的同名文件是两帧）。

    入参是 `scan_frames()` 的产物（已经筛掉了成品与孤立尺寸中间文件），
    所以这里存下来的清单天然就是「筛完之后」的。
    """
    out = set()
    for s in (sessions or []):
        if not isinstance(s, dict):
            continue
        for f in (s.get("frames") or []):
            p = (f or {}).get("path") if isinstance(f, dict) else f
            if p:
                out.add(_frame_key(p))
    return sorted(out)


def compare_manifest(old, new):
    """比对新旧素材清单 → `(delta, added, removed)`（v3.1.3）。

    `delta` = `"same"` / `"add"` / `"del"` / `"mix"`（同时有增有减）；
    `added` / `removed` 是**路径键列表**，供界面报「增减了多少帧」。
    用 `_frame_key`（normcase + abspath）比对，大小写与分隔符差异不算变化。
    """
    o = set(old or [])
    n = set(new or [])
    added = sorted(n - o)
    removed = sorted(o - n)
    if not added and not removed:
        return "same", [], []
    if added and removed:
        return "mix", added, removed
    return ("add", added, []) if added else ("del", [], removed)


def manifest_delta(sessions_old, sessions_new, old_manifest=None):
    """便捷出口：拿「上次清单」和「新扫描结果」比一下（v3.1.3）。

    `old_manifest` 为 None / 空 → 视为**首次扫描**（返回 `("first", 全部, [])`）。
    """
    old = list(old_manifest or [])
    new = scan_manifest(sessions_new)
    if not old:
        return "first", new, []
    return compare_manifest(old, new)


def group_tol_pct_of(proj):
    """取「上次算分组时实际用的门槛值」→ float（v3.1.4）。

    没记过（老项目 / 首次）→ 回 `pointing_tol_pct`，再兜默认值 —— 这样首次
    不会误判成「用户改过门槛」。
    """
    if not isinstance(proj, dict):
        return DEFAULT_POINTING_TOL_PCT
    raw = proj.get("group_tol_pct")
    if raw in (None, "", 0, 0.0):
        return normalize_pointing_tol(proj.get("pointing_tol_pct"))
    return normalize_pointing_tol(raw)


def tol_changed(proj, cur_pct):
    """当前门槛框的值与「上次算分组用的值」不同 → True（v3.1.4）。

    用户口径（2026-10-09）：只有这个数值**有改动**才会有新的划分方式。
    容差 1e-6，避免 `50` 与 `50.0` 这种表示差异被当成改动。
    """
    try:
        a = normalize_pointing_tol(cur_pct)
        b = group_tol_pct_of(proj)
        return abs(a - b) > 1e-6
    except Exception:
        return False


def _fov_from_cards(cards, w=0, h=0):
    """由帧头光学参数算视场 → (fx_deg, fy_deg)；算不出返回 (0.0, 0.0)。

    需要 FOCALLEN（mm）+ XPIXSZ（μm）+ 画幅像素数。缺任一项就算不出来。
    """
    try:
        foc = float((cards.get("FOCALLEN") or "0").split("/")[0])
        px = float((cards.get("XPIXSZ") or cards.get("PIXSIZE") or "0")
                   .split("/")[0])
    except (TypeError, ValueError, AttributeError):
        return 0.0, 0.0
    if foc <= 0 or px <= 0 or w <= 0 or h <= 0:
        return 0.0, 0.0
    scale = 206.264806 * px / foc           # arcsec / px
    return w * scale / 3600.0, h * scale / 3600.0


def frame_pointing(path):
    """读一帧的指向 → (ra_deg, dec_deg, fov_x, fov_y)；读不到返回 (None, None, 0, 0)。

    RA/DEC 是帧头的**图像中心坐标**（实测 ZWO Seestar 会给）。部分设备的
    RA/DEC 只有赤经赤纬、没有画幅信息，此时视场返回 0（交给调用方兜底）。
    """
    try:
        cards = read_fits_cards(path)
    except Exception:
        return None, None, 0.0, 0.0
    if not cards:
        return None, None, 0.0, 0.0

    def _v(*keys):
        for k in keys:
            s = (cards.get(k) or "").split("/")[0].strip().strip("'\"")
            if s:
                try:
                    return float(s)
                except ValueError:
                    continue
        return None

    ra = _v("RA", "OBJCTRA", "CRVAL1")
    dec = _v("DEC", "OBJCTDEC", "CRVAL2")
    if ra is None or dec is None:
        return None, None, 0.0, 0.0
    try:
        w = int(float((cards.get("NAXIS1") or "0").split("/")[0]))
        h = int(float((cards.get("NAXIS2") or "0").split("/")[0]))
    except (TypeError, ValueError):
        w = h = 0
    fx, fy = _fov_from_cards(cards, w, h)
    return ra, dec, fx, fy


def _ang_sep_deg(ra1, dec1, ra2, dec2):
    """两天球坐标的角距离（度）——用球面余弦定律，避免小角度下平面的误判。"""
    r1, d1, r2, d2 = map(math.radians, (ra1, dec1, ra2, dec2))
    c = (math.sin(d1) * math.sin(d2)
         + math.cos(d1) * math.cos(d2) * math.cos(r1 - r2))
    return math.degrees(math.acos(max(-1.0, min(1.0, c))))


def _ang_offsets_deg(ra1, dec1, ra2, dec2):
    """两坐标的相对偏移 (dRA·cosδ, dDEC)（度）——近似画幅的 X / Y 分量。

    用户口径「X 或 Y 任一方向超过半视场」需要一个方向分解的位移量。
    在赤道坐标系里，赤经方向的实际弧长要乘 cosδ。
    """
    dra = _ang_sep_signed(ra1, ra2) * math.cos(math.radians((dec1 + dec2) / 2.0))
    return abs(dra), abs(dec1 - dec2)


def _ang_sep_signed(ra1, ra2):
    """赤经差（度），折算到 [-180, 180]，避免 359.9 与 0.1 之间被算成 359.8。"""
    d = (ra1 - ra2 + 180.0) % 360.0 - 180.0
    return d


def cluster_by_pointing(points, half_fov_x, half_fov_y):
    """按指向把帧聚簇（v3.0.61）。

    points: [(ra, dec, path), ...]
    判据：与**簇内任一成员**的 X 与 Y 方向偏移**都** < 对应半视场 → 归入该簇。
    两个方向都要满足（**与**关系）——任一方向超出半视场就说明视角移动超过半个
    画幅，属于不同指向。用户口径：「X 方向或 Y 方向只要有一个方向位移超过一半
    视场」即为马赛克移动（阈值由帧头光学参数现算，见 detect_pointing_split）。
    连接式聚簇：与簇内任一成员满足即归入，避免「第一个点恰在边缘」导致误分。
    返回 [[path, ...], ...]，按簇内帧数降序。
    """
    hx = max(0.02, float(half_fov_x or DEFAULT_HALF_FOV_DEG))
    hy = max(0.02, float(half_fov_y or DEFAULT_HALF_FOV_DEG))
    clusters = []                       # 每簇: {"pts": [(ra,dec)], "paths": [...]}
    for ra, dec, path in points:
        if ra is None or dec is None:
            continue
        placed = False
        for c in clusters:
            for (pra, pdec) in c["pts"]:
                dx, dy = _ang_offsets_deg(ra, dec, pra, pdec)
                if dx < hx and dy < hy:     # 两方向都在半视场内 → 同簇
                    c["pts"].append((ra, dec))
                    c["paths"].append(path)
                    placed = True
                    break
            if placed:
                break
        if not placed:
            clusters.append({"pts": [(ra, dec)], "paths": [path]})
    clusters.sort(key=lambda c: -len(c["paths"]))
    return [c["paths"] for c in clusters]


def detect_pointing_split(frames, tol_pct=None):
    """检测一批帧里是否混了多个分组 → 报告 dict（v3.0.61，v3.1.2 改跨组统一口径）。

    ⚠️ **v3.1.2 起的重大口径变更**：老版本只按坐标聚簇（不看尺寸/滤镜），
    而且调用方是**逐帧组各自检测**——于是「两个帧组分别用了不同画幅 / 不同滤镜」
    这种跨组问题完全看不见。现在改为：

      · 一次把**传进来的所有帧**汇总，调 `group_frames()` 统一入口
        （尺寸 → 滤镜 → 位移三级 + 剔孤立尺寸），与表格 / 一键执行同一口径；
      · `has_split` = 「三级分组后不止 1 组」**且**「不存在只有单组的退化情况」，
        即：桶数 ≥ 2，或桶数 = 1 但聚出 ≥ 2 簇；
      · `clusters` 里现在也带 `key`（分组键），文案可以说明「是因为尺寸不同 /
        滤镜不同 / 位置不同」分开的。

    frames: 帧 dict 列表（需含 path；用 session["frames"] 直接传即可）。
    tol_pct: 位移门槛（视场的百分比，默认 50 = 半视场）。
    返回：
        {"has_split": bool,          # 是否检测到多组
         "n_clusters": int,
         "n_total": int,             # 能参与分组的帧数
         "n_no_coord": int,          # 读不到坐标的帧数
         "n_dropped": int,           # 被「孤立尺寸」剔掉的帧数
         "n_buckets": int,           # 前两级（尺寸/滤镜）不同的桶数
         "half_fov_x": float, "half_fov_y": float,   # 实际用的门槛（度）
         "tol_pct": float,
         "fov_source": "header"|"default",
         "split_reason": "size"|"filter"|"pointing"|"",  # 主要是哪一级分开的
         "clusters": [{"count":int, "ra":float, "dec":float, "paths":[...],
                       "key":(宽,高,滤镜), "size_text": "2160×3840 / LP"}],
         "max_offset_px": int}       # 最大方向偏移折算成视场百分比（给人看）
    """
    tol_pct = normalize_pointing_tol(tol_pct)
    rows = []
    no_coord = []
    fx = fy = 0.0
    for f in (frames or []):
        if not isinstance(f, dict):
            f = {"path": f}
        p = f.get("path")
        if not p:
            continue
        ra, dec, cfx, cfy = frame_pointing(p)
        if ra is None:
            no_coord.append(f)
            continue
        if cfx > 0 and fx <= 0:         # 拿第一帧能算出视场的作基准（仅供显示）
            fx, fy = cfx, cfy
        bk = _size_filter_key(p, f.get("filter"))
        rows.append((bk[0], bk[1], (bk[2], ra, dec, p, cfx, cfy)))

    src = "header" if fx > 0 else "default"
    hx, hy = ((fx * (tol_pct / 100.0), fy * (tol_pct / 100.0)) if fx > 0
              else (DEFAULT_HALF_FOV_DEG, DEFAULT_HALF_FOV_DEG))
    if not rows:
        return {"has_split": False, "n_clusters": 0, "n_total": 0,
                "n_no_coord": len(no_coord), "n_dropped": 0, "n_buckets": 0,
                "half_fov_x": hx, "half_fov_y": hy,
                "tol_pct": tol_pct, "fov_source": src, "clusters": [],
                "split_reason": "", "max_offset_px": 0}

    gres = group_frames(rows, tol_pct=tol_pct)
    groups = gres.get("groups") or []
    n_buckets = gres.get("n_buckets", 0)
    n_dropped = len(gres.get("dropped") or [])
    no_coord_n = len(no_coord) + len(gres.get("no_coord") or [])

    # 最大方向偏移（以「视场宽度」为 100% 的百分比，给人看的粗量）
    max_pct = 0
    all_pts = []
    for g in groups:
        for payload in g["points"]:
            # payload = (滤镜, ra, dec, path, fx, fy)
            if isinstance(payload, (tuple, list)) and len(payload) >= 3:
                all_pts.append((payload[1], payload[2]))
    if fx > 0 and len(all_pts) > 1:
        span = 0.0
        for i in range(len(all_pts)):
            for j in range(i + 1, len(all_pts)):
                dx, dy = _ang_offsets_deg(all_pts[i][0], all_pts[i][1],
                                          all_pts[j][0], all_pts[j][1])
                span = max(span, dx, dy)
        if span > 0:
            max_pct = int(round(span / fx * 100))

    clusters = []
    for g in groups:
        paths_g = [x[3] for x in g["points"]]
        key = g.get("key")
        clusters.append({"count": len(paths_g), "paths": paths_g,
                         "ra": g.get("ra", 0.0), "dec": g.get("dec", 0.0),
                         "key": key,
                         "size_text": group_size_text(key)})

    # 判定「分开的原因」：桶数 > 1 说明前两级（尺寸/滤镜）就不同了
    reason = ""
    if n_buckets > 1:
        sizes = {(k[0], k[1]) for k in
                 (g.get("key") for g in groups) if k}
        filts = {k[2] for k in (g.get("key") for g in groups) if k}
        if len(sizes) > 1:
            reason = "size"
        elif len(filts) > 1:
            reason = "filter"
        else:
            reason = "size"
    elif len(groups) > 1:
        reason = "pointing"

    has_split = (n_buckets > 1) or (len(groups) > 1)
    return {"has_split": has_split, "n_clusters": len(groups),
            "n_total": len(rows), "n_no_coord": no_coord_n,
            "n_dropped": n_dropped, "n_buckets": n_buckets,
            "half_fov_x": hx, "half_fov_y": hy, "tol_pct": tol_pct,
            "fov_source": src, "clusters": clusters,
            "split_reason": reason, "max_offset_px": max_pct}


def rel_dir_display(folder, root):
    """把素材文件夹路径折成相对「原始素材目录」的短写法（v3.0.59）。

    用户口径：根目录下显示 `..\\`，子文件夹显示 `..\\子文件夹`，孙目录接着往下
    写（`..\\张工\\light`）。**反斜杠**是用户指定的分隔符。
    不在根目录底下（或根目录为空 / 两者不匹配）时，原样返回完整路径，不做截断。
    """
    folder = (folder or "").strip()
    root = (root or "").strip()
    if not folder:
        return ""
    if not root:
        return folder
    try:
        a = os.path.normcase(os.path.normpath(folder))
        b = os.path.normcase(os.path.normpath(root))
    except Exception:
        return folder
    if a == b:
        return "..\\"
    # 必须真在根目录下面，且是路径整段匹配（不是 a\b 这种名字前缀撞车）
    prefix = b if b.endswith(os.sep) else b + os.sep
    if not a.startswith(prefix):
        return folder
    tail = folder[len(os.path.normpath(root).rstrip("\\/")):]
    tail = tail.lstrip("\\/")
    if not tail:
        return "..\\"
    # 统一成反斜杠（用户指定），并去掉尾部分隔符
    return "..\\" + tail.replace("/", "\\").rstrip("\\")



def auto_cover(proj):
    """按优先级挑封面图路径，返回 (路径, 来源说明)。

    优先级（**v3.0.49 重排**——用户要求「自定义封面优先级最高」；v3.0.13~v3.0.48
    把「手动指定」排在最后，于是用户自己挑的图会被输出目录里的成片盖住）：
      1. 手动指定：proj["cover"]（用户选的那张，命中即返回，**连输出目录都不扫**）；
      2. 成片导出图：输出目录里最新的成品位图（PNG / JPG / TIF）——通常就是
         堆栈出图后再做后期、导出的那张（对应「堆栈预览图」这一级）；
      3. 堆栈成品图：输出目录里最新的 FITS（.fits/.fit/.fts），只取**一张**，
         绝不遍历 / 解码 / 合成全部帧；
      4. 都不存在 → 返回 ("", "")，界面用程序化星空占位（v3.0.49 起占位也会落盘）。

    判定「成片 vs 堆栈成品」用文件修改时间：位图比 FITS 新则视为成片导出
    （因为导出必然晚于堆栈）。目录不存在 / 为空时直接降级，不抛异常。

    Returns:
        (path, origin)：path 为 "" 表示没有可用封面；origin 是给界面显示的
        中文来源标记，如 "成片导出" / "堆栈成品" / "手动指定"。
    """
    if not isinstance(proj, dict):
        return "", ""
    # v3.0.49：手动指定提到第 1 级——命中就直接回，省掉一次输出目录扫描
    manual = (proj.get("cover") or "").strip()
    if manual and os.path.isfile(manual):
        return manual, "手动指定"
    out_dir = ((proj.get("output") or {}).get("dir") or "").strip()
    BITMAP = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")
    FITS = (".fits", ".fit", ".fts")
    img_path, img_mt = "", -1.0       # 最新的成片位图
    fits_path, fits_mt = "", -1.0     # 最新的堆栈成品 FITS
    if out_dir and os.path.isdir(out_dir):
        try:
            for fn in os.listdir(out_dir):
                ext = os.path.splitext(fn)[1].lower()
                if ext not in BITMAP and ext not in FITS:
                    continue
                fp = os.path.join(out_dir, fn)
                if not os.path.isfile(fp):
                    continue
                try:
                    mt = os.path.getmtime(fp)
                except OSError:
                    continue
                if ext in BITMAP:
                    if mt > img_mt:
                        img_path, img_mt = fp, mt
                elif mt > fits_mt:
                    fits_path, fits_mt = fp, mt
        except OSError:
            pass
    if img_path and img_mt >= fits_mt:
        return img_path, "成片导出"
    if fits_path:
        return fits_path, "堆栈成品"
    return "", ""


# --------------------------------------------------------------------------- #
# 自动封面更新（v3.0.79）
# --------------------------------------------------------------------------- #
# 用户需求：一键执行 / 手动堆栈**成功出片**后，把项目封面自动换成最新的堆栈预览图；
# 但**用户从别处挑的自定义封面要保留**（不能被自动流程盖掉）。用户补充口径：
# 「如果用户设置的自定义封面其实就是前一轮堆栈的预览图，那就直接更新成最新的；
#   如果用户自定义的封面是其他的则默认不改动。」
#
# 判定收在 `auto_cover_plan()` **一个出口**里 —— 界面只照它执行，不自己拼条件
# （与「同一个东西只能有一个入口」同一条纪律）。公开函数一律不抛异常：封面是
# 次要功能，绝不能反过来影响出图主流程。

# 引擎成品命名（与 `astro_stack.py` 的 `product_base_name()` 逐字对应，v3.0.96 改）：
#   `<前缀>[_g<N>][_seg<k>]_<主体>_<N>f_<滤镜>_<YYYYmmdd_HHMMSS>.ext`，
#   16 位 FITS 是 `<base>_16bit.fits`。**只匹配「结尾一段」**——主体里带空格
#   也不影响识别，前缀怎么起都行。
#   ⚠️ v3.0.96 起**只认新格式**（用户 2026-10-08 明确）：旧的
#   `..._<N>frames_<时间戳>` 不再算成品。影响面只有「自动更新封面」的候选
#   （`latest_stack_preview` / `cover_from_project_output`），旧成品文件本身
#   不动、也照样能打开。
STACK_PRODUCT_RE = re.compile(
    r"_\d+f_[^_\\/]+_\d{8}_\d{6}(_16bit)?\.(png|jpe?g|tiff?|bmp|webp|fits?|fts)$",
    re.IGNORECASE)

# 封面可用的位图扩展名（封面要能直接看，FITS 不算）
COVER_BITMAP_EXTS = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")

COVER_ACTION_KEEP = "keep"        # 保留现有封面（自定义封面来自项目之外）
COVER_ACTION_SKIP = "skip"        # 不动（没有可用的新预览图）
COVER_ACTION_UPDATE = "update"    # 用最新预览图更新封面


def is_stack_product_file(path):
    """文件名是否符合引擎成品命名规则（v3.0.79）。

    Args:
        path: 文件名或完整路径。

    Returns:
        bool：符合 `_<N>f_<滤镜>_<时间戳>` 结尾（允许 `_16bit`；主体可带空格，
        `_g<N>` / `_seg<k>` 在前缀里不影响）→ True。
    """
    try:
        return bool(STACK_PRODUCT_RE.search(os.path.basename(str(path or ""))))
    except Exception:
        return False


def stack_product_dir(proj):
    """堆栈成品的落点目录 = 项目输出目录（未设置时返回 ""）。

    ⚠️ 为什么不拿素材目录兜底：引擎在 `out_dir` 为空时会把成品写回**源帧文件夹**，
    那里全是素材原帧——只靠命名规则过滤虽然安全，但「找最新一张」要遍历整个素材库，
    代价不划算；而本项目所有项目都设了输出目录。**未设输出目录的项目不自动更新封面**，
    属已知边界（要支持得先定「成品到底写去哪」这个口径）。
    """
    if not isinstance(proj, dict):
        return ""
    return str(((proj.get("output") or {}).get("dir")) or "").strip()


def latest_stack_preview(proj):
    """输出目录里最新的**堆栈成品位图**（v3.0.79）。

    只认引擎命名规则（`is_stack_product_file`）且扩展名是可看的位图，**不含 FITS**。

    Args:
        proj: 项目 dict。

    Returns:
        (path, mtime)：没有可用预览图时返回 ("", -1.0)。不抛异常。
    """
    d = stack_product_dir(proj)
    if not d or not os.path.isdir(d):
        return "", -1.0
    best, best_mt = "", -1.0
    try:
        for fn in os.listdir(d):
            if os.path.splitext(fn)[1].lower() not in COVER_BITMAP_EXTS:
                continue
            if not is_stack_product_file(fn):
                continue
            fp = os.path.join(d, fn)
            if not os.path.isfile(fp):
                continue
            try:
                mt = os.path.getmtime(fp)
            except OSError:
                continue
            if mt > best_mt:
                best, best_mt = fp, mt
    except OSError:
        pass
    return best, best_mt


def cover_from_project_output(proj):
    """当前「自定义封面」是否**允许被自动更新接管**（v3.0.79）。

    用户口径分三类：
      ① 没设自定义封面（`cover` 为空）        → 允许（True）；
      ② 设了但那张图已经不在                   → 允许（True），视为失效；
      ③ 设的图**就在本项目输出目录里、且是引擎成品命名** → 允许（True）——它本来就是
         上一轮堆栈出的图，理应跟着更新；
      ④ 其余（用户从别处挑的图）               → 不允许（False），保留不动。

    Returns:
        bool：True = 自动封面更新可以接管。
    """
    manual = str((proj or {}).get("cover") or "").strip()
    if not manual:
        return True
    if not os.path.isfile(manual):
        return True
    d = stack_product_dir(proj)
    if not d:
        return False
    try:
        same = (os.path.normcase(os.path.abspath(os.path.dirname(manual)))
                == os.path.normcase(os.path.abspath(d)))
    except Exception:
        same = False
    if not same:
        return False
    return is_stack_product_file(manual)


def auto_cover_plan(proj):
    """**自动封面更新的唯一判定出口**（v3.0.79）。

    调用时机：一键执行 / 手动堆栈**成功出片**之后（失败、中止一律不调用）。
    界面拿到结果后照做即可 —— 条件判断一行都不在界面里。

    Returns:
        (action, path, reason)：
          · `COVER_ACTION_KEEP`   —— 保留现有封面（自定义封面来自项目之外）；
          · `COVER_ACTION_SKIP`   —— 不动（输出目录里没有可用的新图）；
          · `COVER_ACTION_UPDATE` —— 用 `path` 更新封面（path 非空）。
        `reason` 是给日志/提示用的中文说明。**任何异常都降级成 SKIP**。
    """
    try:
        if not cover_from_project_output(proj):
            return (COVER_ACTION_KEEP, "", "自定义封面来自项目之外，保留不动")
        path, _mt = latest_stack_preview(proj)
        if path:
            return (COVER_ACTION_UPDATE, path, "用最新堆栈预览图更新封面")
        # 没有引擎命名的预览图时，退一步看输出目录里是否有更新的成片位图
        # （用户自己后期导出的图，auto_cover 的第 2 级本来就认它）。
        auto, origin = auto_cover(proj)
        if auto and origin == "成片导出":
            return (COVER_ACTION_UPDATE, auto, "用输出目录最新成片更新封面")
        return (COVER_ACTION_SKIP, "", "输出目录里没有可用的新预览图")
    except Exception:
        return (COVER_ACTION_SKIP, "", "封面判定异常，保持原封面")


# --------------------------------------------------------------------------- #
# 使用暗平：按帧组自动判断（v3.0.57）
# --------------------------------------------------------------------------- #
# 用户：「使用暗平 根据帧组 自动判断要不要打开，只有亮场的话应该是关闭的」。
# 判定规则（与用户确认）：帧组里**存在 dark（暗场）或 flatdark（暗平）任一种**
# 就开，否则关——不要求同时有平场（平场由主校准库 / 同批帧另给，是另一件事）。
#
# 调用时机由界面层掌握：**只在新建项目首次自动扫描后调一次**（ProjectDetailView
# ._apply_auto_flat_dark）；已建项目（含用户手工设过的）一律不动，也不新增
# 「是否已经自动过」的数据字段——改了就是改了，界面所见即所得。

AUTO_FLATDARK_KINDS = ("dark", "flatdark")


def auto_use_flat_dark(proj):
    """按帧组判断「使用暗平」该不该开（v3.0.57）。

    Returns:
        bool：有 dark / flatdark 帧组 → True；否则（只有亮场 / 平场 / 偏置）→ False。
    """
    if not isinstance(proj, dict):
        return False
    for s in proj.get("sessions", []) or []:
        if not isinstance(s, dict):
            continue
        if str(s.get("kind") or "").strip().lower() in AUTO_FLATDARK_KINDS:
            return True
    return False


# --------------------------------------------------------------------------- #
# 堆栈结果信息文件（v3.0.50）
# --------------------------------------------------------------------------- #
# 一键自动处理成功后，把「这次堆栈用了哪些帧 / 堆栈累计时间 / 出了哪些成品」
# 写进输出目录下的 stack_result.json。库首页信息行靠它显示
# 「已堆栈 / 未堆栈」「堆栈累计时间」，并与当前帧组清单比对出「有新素材」。
#
# 为什么落盘而不是写进 projects.json：结果动辄上百条帧路径，塞进项目记录会
# 让每次保存/读取都变重；而它本身属于「产物元数据」，跟产物放一起最自然，
# 也便于用户直接查看或手工删除。

STACK_RESULT_NAME = "stack_result.json"
STACK_RESULT_VERSION = 1
_STACK_RESULT_CACHE = {}      # 路径(规范化) -> (mtime, data)


def stack_result_path(proj):
    """堆栈结果信息文件路径 = {过程文件目录}/stack_result.json（v3.0.81 前在输出目录）。

    与其它过程文件（台账 / 报告 / 对齐数据）同处，素材目录里不再散落杂项；
    无过程目录返回 ""。
    """
    d = process_dir_of(proj)
    return os.path.join(d, STACK_RESULT_NAME) if d else ""


def _frame_key(p):
    """帧路径规范化键（大小写/分隔符无关），用于集合比对。"""
    try:
        return os.path.normcase(os.path.abspath(str(p)))
    except Exception:
        return os.path.normcase(str(p))


def frame_exposure_map(proj):
    """{帧路径键: 曝光秒}——来自帧组已扫描的逐帧清单（零 IO）。"""
    m = {}
    for s in (proj or {}).get("sessions", []) or []:
        if not isinstance(s, dict):
            continue
        for f in s.get("frames") or []:
            if not isinstance(f, dict) or not f.get("path"):
                continue
            try:
                m[_frame_key(f["path"])] = float(f.get("exposure") or 0.0)
            except (TypeError, ValueError):
                pass
    return m


def stack_integration_seconds(frames, proj=None):
    """参与堆栈的帧的曝光总和（秒）——信息行的「堆栈累计时间」。

    优先查帧组已扫描的 exposure（零 IO）；查不到才读该帧头 EXPTIME 兜底
    （只读头块，百帧也就几十毫秒，且调用方本就在后台线程）。
    """
    emap = frame_exposure_map(proj) if proj else {}
    total = 0.0
    for p in frames or []:
        k = _frame_key(p)
        if k in emap:
            total += emap[k]
            continue
        try:
            total += _num(read_fits_cards(p), "EXPTIME", "EXPOSURE", "EXP_TIME")
        except Exception:
            pass
    return round(total, 3)


def save_stack_result(proj, frames, outputs=None, extra=None):
    """一键处理成功后写入堆栈结果；返回写入路径，失败返回 ""。

    先写 .tmp 再 os.replace：写到一半崩溃也不会留下半个坏 JSON。
    """
    path = stack_result_path(proj)
    if not path:
        return ""
    frames = [str(f) for f in (frames or []) if f]
    data = {
        "version": STACK_RESULT_VERSION,
        "project_id": str((proj or {}).get("id") or ""),
        "finished": time.strftime("%Y-%m-%d %H:%M:%S"),
        "frame_count": len(frames),
        "stack_seconds": stack_integration_seconds(frames, proj),
        "frames": frames,
        "outputs": [str(o) for o in (outputs or []) if o],
    }
    if isinstance(extra, dict):
        data.update(extra)
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    _STACK_RESULT_CACHE.pop(os.path.normcase(path), None)
    return path


def merge_stack_result(proj, frames, outputs=None, extra=None):
    """把本次的堆栈结果**并入**已有的堆栈结果文件（v3.0.62）。

    用于「按帧组分别堆栈」：每组堆完各调一次，帧清单取并集、输出取并集、
    积分时长重算（`stack_integration_seconds` 按合并后的全部帧算），这样库首页
    的「已堆栈 / 堆栈累计时间」反映的是**全部组**，而不是最后一组。

    首组（没有旧文件）时等价于 `save_stack_result`。失败返回 ""。
    """
    path = stack_result_path(proj)
    if not path:
        return ""
    old_frames, old_outs = [], []
    try:
        if os.path.isfile(path):
            with open(path, "r", encoding="utf-8") as f:
                old = json.load(f)
            if isinstance(old, dict):
                old_frames = [str(x) for x in (old.get("frames") or []) if x]
                old_outs = [str(x) for x in (old.get("outputs") or []) if x]
    except (OSError, TypeError, ValueError):
        old_frames, old_outs = [], []
    # 并集（保持出现顺序）：老帧在前，本次新帧追加
    merged_frames = list(old_frames)
    seen = {os.path.normcase(p) for p in merged_frames}
    for f in (frames or []):
        f = str(f)
        if f and os.path.normcase(f) not in seen:
            merged_frames.append(f)
            seen.add(os.path.normcase(f))
    merged_outs = list(old_outs)
    for o in (outputs or []):
        o = str(o)
        if o and o not in merged_outs:
            merged_outs.append(o)
    return save_stack_result(proj, merged_frames, merged_outs, extra or None)


def _size_filter_key(path, filter_hint=""):
    """取一帧的「尺寸 + 滤镜」分组键 → `(宽, 高, 滤镜)`。

    ⚠️ **只做「一层半」的粗键**：它只覆盖三级规则里的前两级（尺寸、滤镜），
    第三级「位移」需要坐标，由 `group_frames()` 负责往下切。

    尺寸读 `NAXIS1/NAXIS2`；滤镜优先用**调用方已经判好的**（帧 dict 里的
    `filter` 字段，来自扫描），没给才现读头卡。读不到尺寸返回 0 —— 那种帧
    会自己落进一个 `(0,0,滤镜)` 桶，不影响其它帧的分组。

    别处不必直接调用它，用 `group_key_of()` / `group_frames()`。
    """
    w = h = 0
    try:
        cards = read_fits_cards(path)
        w = int(float((cards.get("NAXIS1") or "0").split("/")[0]))
        h = int(float((cards.get("NAXIS2") or "0").split("/")[0]))
    except (TypeError, ValueError):
        w = h = 0
    if w < 0:
        w = 0
    if h < 0:
        h = 0
    filt = str(filter_hint or "").strip()
    if not filt:
        try:
            filt = _detect_filter(read_fits_cards(path), os.path.basename(path))
        except Exception:
            filt = ""
    return (w, h, filt)


# --------------------------------------------------------------------------- #
# 分组规则的**唯一定义处**（v3.1.2）
# --------------------------------------------------------------------------- #
# 用户铁律：「三层条件分组的口径唯一，一键自动处理也是用这个口径进行分组刷选、
# 对齐、堆栈的。」——所以规则只写在这一节，其余模块（表格 / 一键执行 / 扫描后
# 提示）一律 `import` 这一节的入口函数，不许再自己写一份分桶逻辑。
#
# 三级优先级严格为 **尺寸 → 滤镜 → 位移**：
#   · 尺寸：像素画幅 (宽, 高) 不同 → 直接分到不同组，不再比后面两级。
#           理由：不同画幅混叠会让画布取并集、成品边缘出黑条。
#   · 滤镜：滤镜名不同 → 分到不同组（LP / IRCUT / L 之类不能混叠）。
#   · 位移：同一 (尺寸, 滤镜) 内部再按拍摄指向聚簇；判据 = X 或 Y 方向偏移
#           超过「视场 × 门槛百分比」，由 `cluster_by_pointing` 做连接式聚簇。
#
# 另有一条**前置剔除**（不算第四级，是入场门槛）：画幅尺寸在整批里出现次数
# ≤ `isolated_size_max_n()` 的，视为外部软件逐帧加工的中间产物，不参与分组
# （见 `filter_isolated_size`）。
GROUP_LEVELS = ("size", "filter", "pointing")   # 三级规则的**唯一**层级清单

# 无坐标帧的兜底位移键（它们进不了聚簇，归入「未分组」）
_NO_POINTING_KEY = None


def group_level_names():
    """三级规则的中文名（给人看的/写备注用）→ `["尺寸", "滤镜", "位移"]`。"""
    return {"size": "尺寸", "filter": "滤镜", "pointing": "位移"}


def group_key_of(width, height, filter_name):
    """把「尺寸 + 滤镜」合成前两级的统一分组键 → `(宽, 高, 滤镜)`。

    **这是三级规则第 1、2 级的唯一出口**。任何地方要算「这两帧前两级同不同组」，
    都必须调这里，不许自己拼元组。
    """
    try:
        w = int(width or 0)
    except (TypeError, ValueError):
        w = 0
    try:
        h = int(height or 0)
    except (TypeError, ValueError):
        h = 0
    if w < 0:
        w = 0
    if h < 0:
        h = 0
    return (w, h, str(filter_name or "").strip())


def group_key_of_frame(frame):
    """取一帧 dict 的前两级分组键 → `(宽, 高, 滤镜)`（读盘兜底）。

    **优先零 IO**：帧 dict 里已带 `naxis1`/`naxis2`（或 `width`/`height`）和
    `filter` 就直接用（扫描时已经读过一次头）；缺尺寸才现读 FITS 头。
    接受裸路径字符串（此时必然读盘）。
    """
    if not isinstance(frame, dict):
        return _size_filter_key(str(frame or ""), "")
    w = frame.get("naxis1")
    if w is None:
        w = frame.get("width")
    h = frame.get("naxis2")
    if h is None:
        h = frame.get("height")
    filt = frame.get("filter")
    if w is None or h is None or filt is None:
        # 缺项 → 现读一次头（读到的尺寸/滤镜以头卡为准，filter 仍优先用帧里的）
        bk = _size_filter_key(frame.get("path") or "", filt)
        if w is None:
            w = bk[0]
        if h is None:
            h = bk[1]
        if filt is None:
            filt = bk[2]
    return group_key_of(w, h, filt)


def group_size_text(key):
    """把分组键的前两级写成给人看的短串 → `"2160×3840 / LP"`（可能空）。"""
    if not key:
        return ""
    w, h, filt = (list(key) + [0, 0, ""])[:3]
    size = ("%d×%d" % (w, h)) if (w and h) else ""
    return " / ".join([x for x in (size, filt) if x])


def group_frames(rows, tol_pct=None, max_n=None):
    """★ 三级分组的**唯一总入口**（v3.1.2）。

    输入 `rows`：可迭代，每项 `(宽, 高, payload)`——
      · 宽 / 高：像素画幅（0 表示读不到）；
      · payload：任意对象，调用方自己认得（表格传帧 dict，一键执行传坐标元组）。
    需要按坐标聚簇时，payload 里必须能让 `_payload_pointing()` 取到 `(ra, dec)`；
    取不到坐标的项不会被丢掉，会单独归入「无坐标」一档（见返回值的 `no_coord`）。

    参数：
      · tol_pct：位移门槛（视场百分比，None → 50 = 半视场）。
      · max_n  ：孤立尺寸出现次数上限（None → 全局配置 `isolated_size_max_n()`）。

    返回 dict：
      {"groups": [ {"key": (宽,高,滤镜), "points": [payload, ...],
                    "ra": 质心RA, "dec": 质心DEC} , ... ],
       "no_coord":  [payload, ...],        # 有尺寸但读不到坐标 → 进不了聚簇
       "dropped":   [payload, ...],        # 被「孤立尺寸」剔掉的
       "size_text": {键: "2160×3840 / LP"},  # 给人看的短串
       "n_buckets": int,                    # 前两级不同的桶数
       "tol_pct": float}

    `groups` 按帧数降序。**只有 1 桶且只有 1 簇**时也照常返回（是否「原样不动」
    由调用方按自己的语义决定：表格要保持原 sessions，一键执行要退回整目录）。
    """
    rows = [(w, h, payload) for w, h, payload in rows]
    # 前置剔除：孤立的加工产物不参与分组
    kept = filter_isolated_size(rows, max_n)
    kept_keys = {id(p) for _w, _h, p in kept}
    dropped = [p for _w, _h, p in rows if id(p) not in kept_keys]

    ratio = normalize_pointing_tol(tol_pct) / 100.0

    buckets = {}          # key → [(ra, dec, payload)]
    no_coord = []         # 有尺寸、没坐标
    fovs = {}             # key → (fx, fy)
    for w, h, payload in kept:
        filt = _payload_filter(payload)
        key = group_key_of(w, h, filt)
        ra, dec, fx, fy = _payload_pointing(payload)
        if ra is None or dec is None:
            no_coord.append(payload)
            continue
        buckets.setdefault(key, []).append((ra, dec, payload))
        if key not in fovs and fx and fy:
            fovs[key] = (fx, fy)

    groups = []
    for key, pts in buckets.items():
        cfx, cfy = fovs.get(key, (0.0, 0.0))
        hx, hy = ((cfx * ratio, cfy * ratio) if cfx > 0
                  else (DEFAULT_HALF_FOV_DEG * ratio,
                        DEFAULT_HALF_FOV_DEG * ratio))
        try:
            clusters = cluster_by_pointing(pts, hx, hy)
        except Exception:
            clusters = [p[2] for p in pts] and [[p[2] for p in pts]] or []
        by_payload = {}
        for ra, dec, payload in pts:
            by_payload[id(payload)] = (ra, dec)
        for cl in clusters:
            ras = [by_payload[id(p)][0] for p in cl if id(p) in by_payload]
            decs = [by_payload[id(p)][1] for p in cl if id(p) in by_payload]
            groups.append({
                "key": key,
                "points": list(cl),
                "ra": (sum(ras) / len(ras)) if ras else 0.0,
                "dec": (sum(decs) / len(decs)) if decs else 0.0,
            })
    groups.sort(key=lambda g: -len(g["points"]))

    size_text = {}
    for key in buckets:
        size_text[key] = group_size_text(key)
    return {"groups": groups, "no_coord": no_coord, "dropped": dropped,
            "size_text": size_text, "n_buckets": len(buckets),
            "tol_pct": normalize_pointing_tol(tol_pct)}


def _payload_filter(payload):
    """从任意 payload 里抠出滤镜名（拿不到就返回 ""）—— `group_frames` 内部用。

    认三种形状：
      · dict（帧 dict）→ `payload["filter"]`；
      · 含字符串的元组（一键执行侧 `(滤镜, ra, dec, path, fx, fy)`）→ 第一个串；
      · `(path, ra, dec)` 这种（表格侧）→ 没有滤镜信息，返回 ""。
    """
    if isinstance(payload, dict):
        return str(payload.get("filter") or "").strip()
    if isinstance(payload, (tuple, list)):
        # 一键执行侧：(滤镜, ra, dec, path, fx, fy) —— 首项是滤镜名
        # 表格侧：(path, ra, dec) —— 首项是路径，不能当滤镜
        if len(payload) >= 4:
            first = payload[0]
            if isinstance(first, str) and os.path.sep not in first \
                    and not first.lower().endswith((".fit", ".fits", ".fts")):
                return first.strip()
    return ""


def _payload_pointing(payload):
    """从任意 payload 里抠出 `(ra, dec, fov_x, fov_y)` —— `group_frames` 内部用。

    认三种形状（两种调用方各自传的东西）：
      · dict（帧 dict，含 path）→ 现读头卡 `frame_pointing(path)`；
      · `(滤镜, ra, dec, path, fx, fy)`（一键执行侧）→ 直接取；
      · `(path, ra, dec)`（表格侧）→ 直接取 ra/dec，视场现读一次。
    拿不到坐标 → `(None, None, 0, 0)`（进「无坐标」档，不丢）。
    """
    if isinstance(payload, dict):
        p = payload.get("path")
        if not p:
            return None, None, 0.0, 0.0
        try:
            return frame_pointing(p)
        except Exception:
            return None, None, 0.0, 0.0
    if isinstance(payload, (tuple, list)):
        # 两种形状都从「第一个字符串」开始区分：
        #   表格侧：(path, ra, dec, fx, fy) —— 首项是**路径**（带分隔符/后缀）
        #   一键执行侧：(滤镜, ra, dec, path, fx, fy) —— 首项是**滤镜名**（短、无路径符）
        if len(payload) >= 2 and isinstance(payload[0], str):
            head = payload[0]
            is_path = (os.path.sep in head or "/" in head
                       or head.lower().endswith((".fit", ".fits", ".fts",
                                                 ".tif", ".tiff", ".png",
                                                 ".jpg", ".raw")))
            if is_path:
                return (payload[1], payload[2],
                        payload[3] if len(payload) >= 4 else 0.0,
                        payload[4] if len(payload) >= 5 else 0.0)
            # (滤镜, ra, dec, path, fx, fy)
            if len(payload) >= 6:
                return (payload[1], payload[2],
                        payload[4] or 0.0, payload[5] or 0.0)
        # 兜底：前两个数字当 ra/dec
        nums = [x for x in payload if isinstance(x, (int, float))]
        if len(nums) >= 2:
            return (nums[0], nums[1],
                    float(nums[2]) if len(nums) >= 3 else 0.0,
                    float(nums[3]) if len(nums) >= 4 else 0.0)
    return None, None, 0.0, 0.0


def suggest_pointing_tol(frames, min_pct=None, max_pct=None):
    """★ 按全部帧的位移分布**自动给一个门槛建议**（v3.1.2，C1「找最大断崖」法）。

    为什么：新建项目第一次扫描时用户根本不知道该填多少。与其让他猜，不如把
    全部帧的位移分布算出来，看它在哪个位置「断得最厉害」——那通常正是
    「同一片天区」与「另一片天区」之间的分界。

    算法（C1）：
      1. 逐帧读指向，先按统一入口 `group_frames()` 的**前两级**（尺寸 → 滤镜）
         分桶（同一桶内的帧才比位移，不同尺寸/滤镜的本来就会分开）；
      2. 每个桶内取「离该桶第一帧最远」的那帧的距离当**跨度**，把所有桶的跨度
         收成一个数列；
      3. 若跨度 ≤ 1 个（只有一片）→ 返回 None（**没必要给建议**，保持默认）；
      4. 把跨度升序排，找**相邻两跨度之间比值最大**的那个缝（断崖）；
         门槛建议 = 断崖下方那个跨度 **× 1.05**（留 5% 余量，别卡在分界线上），
         再折算成「视场百分比」；
      5. 夹到 `POINTING_TOL_MIN ~ POINTING_TOL_MAX`，并且**不小于
         默认值的一半**（避免噪声把小位移放大成极端小门槛）。

    frames: 帧 dict 列表。
    返回：建议的百分比 float，或 None（数据不足 / 只有一片 → 不给建议）。
    """
    rows = []
    for f in (frames or []):
        if not isinstance(f, dict):
            f = {"path": f}
        p = f.get("path")
        if not p:
            continue
        ra, dec, fx, fy = frame_pointing(p)
        if ra is None or dec is None or fx <= 0:
            continue
        bk = _size_filter_key(p, f.get("filter"))
        rows.append((bk[0], bk[1], (bk[2], ra, dec, p, fx, fy)))

    if len(rows) < 4:
        return None

    # 只按前两级分桶（位移这一级留着由建议值决定）
    buckets = {}
    for w, h, payload in rows:
        key = group_key_of(w, h, payload[0])
        buckets.setdefault(key, []).append(payload)

    # 每桶的「最大跨度（占视场宽度的百分比）」——同一桶内才比，避免跨尺寸乱比
    spans = []
    for key, pts in buckets.items():
        if len(pts) < 2:
            continue
        fov = next((p[4] for p in pts if p[4] > 0), 0.0)
        if fov <= 0:
            continue
        anchor = pts[0]
        far = 0.0
        for p in pts[1:]:
            dx, dy = _ang_offsets_deg(anchor[1], anchor[2], p[1], p[2])
            far = max(far, dx, dy)
        if far > 0:
            spans.append(far / fov * 100.0)

    if len(spans) < 2:
        return None

    spans.sort()
    # C1：找相邻比值最大的那道缝（断崖）
    best_gap_ratio = 0.0
    best_low = 0.0
    for i in range(len(spans) - 1):
        lo, hi = spans[i], spans[i + 1]
        if lo <= 0:
            continue
        ratio = hi / lo
        if ratio > best_gap_ratio:
            best_gap_ratio = ratio
            best_low = lo
    # 断崖不明显（相邻跨度都差不多，说明是连续漂移而非换片）→ 不给建议
    if best_gap_ratio < 1.6:
        return None

    pct = best_low * 1.05
    lo_lim = max(POINTING_TOL_MIN,
                 (min_pct if min_pct is not None
                  else DEFAULT_POINTING_TOL_PCT / 2.0))
    hi_lim = (max_pct if max_pct is not None else POINTING_TOL_MAX)
    pct = max(lo_lim, min(hi_lim, pct))
    return round(pct, 1)


def split_sessions_by_pointing(sessions, keep_together=None, tol_pct=None):
    """按天区把整批帧重组成 N 大组（**不动硬盘**，只在项目内存里重组）→ 新 sessions。

    v3.0.61 初版：只在**每个原始帧组内部**按坐标一分为二 —— 于是 15 个「按文件夹
    和日期切出来的批次组」被切成 29 个小组（第1片 14 个 + 第2片 14 个 + 单指向 1 个）。
    用户实测后指出：「不是只有 2 片（2 大组）吗」——**这是初版的短板**：拆完没有把
    同一片天区的帧再合回去。

    v3.0.62 改为**跨组重组**（用户口径：按天区合并）：
      · 把所有帧组里**所有**帧汇总到一起，一次性做全量坐标聚簇；
      · 每片天区**合成一个大组**（不再按文件夹 / 日期拆分）；
      · 于是 IC 4996 的 15 组 548 帧 → **2 大组**（RA≈305.5 一片、RA≈303.5 一片），
        一键执行就出 2 张图，正是用户要的。

    v3.1.0 起升级为**三级分组**（与 `pipeline_runner.stackable_groups` 口径一致）：
    优先级严格为 **尺寸 → 滤镜 → 位移**，前一级不同即直接分到不同组，不再比较
    后续维度。做法 = 先按 `(宽, 高, 滤镜)` 预分桶（键不同天然分桶），再在**每个桶
    内部**独立做坐标聚簇。**为什么**：实测项目里混了 `2160×3840` 与 `1080×1920`
    两种画幅，混在一张图里叠加会让画布取并集、成品边缘出现黑条；先把尺寸拆开，
    同尺寸才在一起叠。

    聚簇时以**帧数最多**的那帧为锚点逐簇连接，避免「先来的小组」把两片连起来。
    单指向的项目（所有帧本来就在一片）聚成 1 簇且只有 1 桶 → 返回原 sessions 不动。
    子组的 `dir` 字段只用于显示（给出该片涉及的文件夹概览），硬盘路径不动。

    tol_pct（v3.0.65）：天区分组门槛（视场的百分比，默认 50 = 半视场）。
    """
    keep = set(keep_together or [])
    sess_list = [s for s in (sessions or []) if isinstance(s, dict)]

    # 1) 汇总所有可参与聚簇的帧（带坐标的），保留「帧 → 所属原始组」的映射
    #    同时取画幅尺寸 + 滤镜 → 三级分组的预分桶键（v3.1.0）
    pts = []                  # [(ra, dec, path)]
    frame_by_key = {}
    owner = {}
    bucket_of = {}            # path → (宽, 高, 滤镜)
    n_no_coord = 0
    n_skip = 0
    for s in sess_list:
        if s.get("id") in keep or len(s.get("frames") or []) < 1:
            n_skip += 1
            continue
        for f in (s.get("frames") or []):
            if not isinstance(f, dict) or not f.get("path"):
                continue
            p = f["path"]
            k = _frame_key(p)
            ra, dec, _fx, _fy = frame_pointing(p)
            if ra is None or dec is None:
                n_no_coord += 1
                continue
            pts.append((ra, dec, p))
            frame_by_key[k] = dict(f)
            owner[k] = s
            bucket_of[k] = _size_filter_key(p, f.get("filter"))

    if not pts:
        return list(sess_list)

    # 2) 门槛在统一入口内部处理（tol_pct 默认 50 → 半个视场）
    #    v3.1.2：原来这里要先扫一遍找基准视场，现在由 `group_frames()` 按**每个
    #    桶自己的视场**现算（比全局一个基准更准），那段循环已删。

    # 3) 三级分组：**调统一入口 `group_frames()`**（v3.1.2）
    #
    # 这里不再自己分桶 —— 规则只写在 `group_frames` 一处（见该函数文档），
    # 表格、一键执行、扫描后提示全都走它，口径不可能再有差。
    # 被剔的帧不丢：走 `no_coord` / `dropped` 两档，最后作为「未分组」附回（步骤 5）。
    # payload 用**路径 + 坐标 + 视场**：`group_frames` 原样回传 payload 对象，
    # 用路径做键比 `id()` 稳（元组在传递中被重建会失配）。
    # ⚠️ 视场必须一起带过去 —— 否则 `group_frames` 会退化成默认 1° 半视场兜底，
    # 与一键执行侧（那边带了自己的 fx/fy）算出不同的组数。
    rows = []
    fx_of = {}
    for s in sess_list:
        for f in (s.get("frames") or []):
            if not isinstance(f, dict) or not f.get("path"):
                continue
            _ra, _dec, cfx, cfy = frame_pointing(f["path"])
            if cfx > 0:
                fx_of[_frame_key(f["path"])] = (cfx, cfy)
    for ra, dec, p in pts:
        bk = bucket_of.get(_frame_key(p)) or (0, 0, "")
        fx, fy = fx_of.get(_frame_key(p), (0.0, 0.0))
        rows.append((bk[0], bk[1], (p, ra, dec, fx, fy)))

    gres = group_frames(rows, tol_pct=tol_pct)

    buckets = set()
    clusters = []
    for g in gres.get("groups") or []:
        paths_g = [x[0] for x in g["points"]
                   if isinstance(x, (tuple, list)) and x]
        if paths_g:
            clusters.append(paths_g)
            buckets.add(g["key"])

    # 只有 1 桶且只聚出 1 簇 → 原样不动（老项目 / 单天区行为不变）
    if not clusters:
        return list(sess_list)
    if len(buckets) <= 1 and len(clusters) < 2:
        return list(sess_list)

    clusters.sort(key=len, reverse=True)
    n_clusters = len(clusters)


    # 4) 每片天区合成一个大组（继承第一帧所属组的类型 / 滤镜 / 曝光等）
    out = []
    used_owner = set()
    for i, paths in enumerate(clusters, 1):
        fr = [frame_by_key[_frame_key(p)] for p in paths
              if _frame_key(p) in frame_by_key]
        if not fr:
            continue
        fr.sort(key=lambda x: x.get("path") or "")
        base = owner.get(_frame_key(fr[0]["path"])) or (sess_list[0] if sess_list
                                                        else {})
        # 该片涉及的文件夹（去重），给用户看「这一片来自哪里」
        dirs = []
        for x in fr:
            d = os.path.dirname(x.get("path") or "")
            if d and d not in dirs:
                dirs.append(d)
        # 质心（RA / DEC 平均值）
        cluster_keys = {_frame_key(x["path"]) for x in fr}
        ci = [p for p in pts if _frame_key(p[2]) in cluster_keys]
        ra_c = sum(p[0] for p in ci) / len(ci) if ci else 0.0
        dec_c = sum(p[1] for p in ci) / len(ci) if ci else 0.0
        t = dict(base)
        t["id"] = "%s_pt%d" % (base.get("id") or "s", i)
        t["frames"] = fr
        t["count"] = len(fr)
        t["gain"] = fr[0].get("gain", base.get("gain"))
        t["temp"] = fr[0].get("temp", base.get("temp"))
        # v3.1.0：本片的画幅与滤镜（三级分组键）——表格据此新增「画幅」列，
        # 备注里也带一段，用户一眼看得出「这一片是什么尺寸 / 什么滤镜」。
        # v3.1.2：改从统一入口上取（`bucket_of` 是分桶键表，语义相同）。
        sk = bucket_of.get(_frame_key(fr[0]["path"]))
        t["size_key"] = sk
        size_txt = ("%d×%d" % (sk[0], sk[1])) if (sk and sk[0] and sk[1]) else ""
        filt_txt = (sk[2] if sk else "") or str(fr[0].get("filter") or "")
        t["size_text"] = size_txt
        # 滤镜 / 曝光：三级分组后**同组内必然一致**，取自簇内第一帧（比 base 准——
        # base 是「哪片先来算哪片」，可能与本片实际滤镜不符）。
        t["filter"] = filt_txt or base.get("filter")
        if fr and fr[0].get("exposure") is not None:
            t["exposure"] = fr[0].get("exposure")
        # 日期不再单值：给出跨度（首尾）
        dates = sorted({str(x.get("date") or "") for x in fr if x.get("date")})
        t["date"] = ("%s~%s" % (dates[0], dates[-1])
                     if len(dates) > 1 else (dates[0] if dates
                                             else base.get("date")))
        if len(dirs) == 1:
            t["dir"] = dirs[0]
        elif len(dirs) > 1:
            t["dir"] = "%s 等 %d 个文件夹" % (dirs[0], len(dirs))
        else:
            t["dir"] = base.get("dir") or ""
        # v3.0.62：跨文件夹的组，`dir` 是给人看的概览串（不是真路径）；
        # 另存 `open_dir` = 第一个真实文件夹，供右键「打开文件夹」用。
        t["open_dir"] = dirs[0] if dirs else (base.get("dir") or "")
        # v3.1.0：备注按「尺寸 → 滤镜」把分组规律写清楚（原来是 RA/DEC 为主）
        _tag = " / ".join([x for x in (size_txt, filt_txt) if x])
        if _tag:
            t["note"] = ("第%d片 / 共%d片，%d 帧（%s；RA %.3f DEC %.3f）"
                         % (i, n_clusters, len(fr), _tag, ra_c, dec_c))
        else:
            t["note"] = ("第%d片 / 共%d片，%d 帧（RA %.3f DEC %.3f）"
                         % (i, n_clusters, len(fr), ra_c, dec_c))
        out.append(t)

    # 5) 没有坐标的帧、被当「孤立加工产物」剔掉的帧、以及 keep 的组
    #    → 作为「未分组」附回，别丢帧（v3.1.0 起删除项也走这里）
    in_any = {_frame_key(p) for cl in clusters for p in cl}
    stray = []
    for s in sess_list:
        if s.get("id") in keep:
            stray.append(s)
            continue
        st = [dict(f) for f in (s.get("frames") or [])
              if isinstance(f, dict) and f.get("path")
              and _frame_key(f["path"]) not in in_any]
        if st:
            t = dict(s)
            t["id"] = "%s_nc" % (s.get("id") or "s")
            t["frames"] = st
            t["count"] = len(st)
            # v3.1.0：也让表格的「画幅」列有值（这组里可能有多种尺寸）
            szs = []
            for f in st:
                bk = _size_filter_key(f.get("path") or "", f.get("filter"))
                if bk[0] and bk[1]:
                    k = "%d×%d" % (bk[0], bk[1])
                    if k not in szs:
                        szs.append(k)
            t["size_text"] = (szs[0] if len(szs) == 1
                              else ("%d 种尺寸" % len(szs) if szs else ""))
            # 分别说清楚「为什么没进分组」：读不到坐标，还是被判为加工产物
            n_nc = sum(1 for f in st
                       if frame_pointing(f.get("path"))[0] is None)
            if n_nc == len(st):
                t["note"] = "无坐标，未能参与按天区分组"
            elif n_nc:
                t["note"] = ("%d 帧无坐标 + %d 帧按「孤立尺寸」排除，未参与分组"
                             % (n_nc, len(st) - n_nc))
            else:
                t["note"] = ("%d 帧按「孤立尺寸」排除（疑似外部软件的中间文件），"
                             "未参与分组" % len(st))
            stray.append(t)
    return out + stray


def split_frames_into_folders(sessions, log=None):
    """把多指向的帧组**在硬盘上**分到不同子文件夹（v3.0.61）。

    用户口径：把不同目标的帧放进不同文件夹。做法是在该组所在目录下建
    `pointing_1` / `pointing_2` …，把帧 `os.replace` 进去（同盘移动，不复制）。
    **调用方必须已经让用户确认过** —— 移动位置会让已有的堆栈记录对不上，
    用户明确说「不用管记录对不对得上」。

    返回 (移动数, 新 sessions, 错误信息)。任何一步失败都停下并回报。
    """
    moved = 0
    err = ""
    out = []
    for s in (sessions or []):
        if not isinstance(s, dict) or len(s.get("frames") or []) < 2:
            out.append(s)
            continue
        rep = detect_pointing_split(s.get("frames") or [])
        if not rep.get("has_split"):
            out.append(s)
            continue
        base_dir = s.get("dir") or ""
        # 拆分标记（`...#2`）不是真目录，取第一个帧的实际目录更稳
        if not base_dir or "#" in base_dir:
            for f in (s.get("frames") or []):
                d = os.path.dirname((f or {}).get("path") or "")
                if d:
                    base_dir = d
                    break
        if not base_dir or not os.path.isdir(base_dir):
            out.append(s)
            continue
        by_path = {}
        for f in (s.get("frames") or []):
            if isinstance(f, dict) and f.get("path"):
                by_path[_frame_key(f["path"])] = f
        groups = []
        for i, cl in enumerate(rep.get("clusters") or [], 1):
            fr = [dict(by_path[k]) for k in
                  (_frame_key(p) for p in (cl.get("paths") or [])) if k in by_path]
            if fr:
                groups.append((i, fr))
        if len(groups) < 2:
            out.append(s)
            continue
        for i, fr in groups:
            sub = os.path.join(base_dir, "pointing_%d" % i)
            try:
                os.makedirs(sub, exist_ok=True)
            except OSError as exc:
                err = "建目录失败：%s" % exc
                out.append(s)
                break
            newfr = []
            for f in fr:
                src = f.get("path")
                dst = os.path.join(sub, os.path.basename(src))
                try:
                    if os.path.abspath(src) != os.path.abspath(dst):
                        os.replace(src, dst)
                        moved += 1
                    nf = dict(f)
                    nf["path"] = dst
                    newfr.append(nf)
                except OSError as exc:
                    err = "移动失败：%s（%s）" % (src, exc)
                    newfr.append(f)
            if newfr:
                t = dict(s)
                t["id"] = "%s_p%d" % (s.get("id") or "s", i)
                t["frames"] = sorted(newfr, key=lambda x: x.get("path") or "")
                t["count"] = len(t["frames"])
                t["dir"] = sub
                t["note"] = "已按指向分入 pointing_%d" % i
                out.append(t)
            if err:
                break
        if log and not err:
            log("已按指向拆分 %d 组，移动 %d 帧" % (len(groups), moved))
    return moved, out, err


# --------------------------------------------------------------------------- #
# 筛选结果缓存（v3.0.60）
# --------------------------------------------------------------------------- #
SCREEN_CACHE_NAME = "screen_cache.json"
SCREEN_CACHE_VERSION = 1


def screen_cache_path(proj):
    """筛选缓存路径 = {过程文件目录}/screen_cache.json（v3.0.81 前在输出目录）。

    无过程目录返回 ""（与 `stack_result_path` 同一口径）。
    """
    d = process_dir_of(proj)
    return os.path.join(d, SCREEN_CACHE_NAME) if d else ""


def _stat_sig(path):
    """帧文件的「指纹」：(字节数, 修改时间)。取不到返回 None（该帧不缓存）。"""
    try:
        st = os.stat(str(path))
        return [int(st.st_size), int(st.st_mtime_ns)]
    except OSError:
        return None


def load_screen_cache(proj):
    """读筛选缓存 → dict；无 / 损坏 / 版本不符一律返回 {}（当作没缓存）。

    结构：
        {"version": 1, "params_key": "<筛选参数字符串>",
         "frames": {路径键: {"size":…, "mtime":…, "row": {筛选结论}}}}
    **参数指纹不一致时直接返回空**——筛选阈值变了，旧结论一个都不能信。
    """
    path = screen_cache_path(proj)
    if not path or not os.path.isfile(path):
        return {}
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    if int(data.get("version") or 0) != SCREEN_CACHE_VERSION:
        return {}
    if not isinstance(data.get("frames"), dict):
        return {}
    return data


def save_screen_cache(proj, params_key, rows, path_of=None):
    """把本次筛选结论落盘（先写 .tmp 再 os.replace，跟堆栈结果同一套做法）。

    rows  ：analyze_batch 的返回行（含 path 与各项结论）。
    path_of：可选，把路径转成缓存键的函数（默认 _frame_key）。
    返回写入路径；无输出目录 / 写失败返回 ""。
    """
    path = screen_cache_path(proj)
    if not path:
        return ""
    key_of = path_of or _frame_key
    frames = {}
    for r in (rows or []):
        if not isinstance(r, dict):
            continue
        p = r.get("path")
        if not p:
            continue
        sig = _stat_sig(p)
        if sig is None:
            continue
        frames[key_of(p)] = {"size": sig[0], "mtime": sig[1], "row": r}
    data = {"version": SCREEN_CACHE_VERSION,
            "params_key": str(params_key or ""),
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "frames": frames}
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    return path


def load_stack_result(proj):
    """读堆栈结果（带 mtime 缓存，翻页时不重复读盘）；无 / 损坏返回 {}。"""
    path = stack_result_path(proj)
    if not path or not os.path.isfile(path):
        return {}
    key = os.path.normcase(path)
    try:
        mt = os.path.getmtime(path)
    except OSError:
        return {}
    hit = _STACK_RESULT_CACHE.get(key)
    if hit and hit[0] == mt:
        return hit[1]
    try:
        with open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return {}
    if not isinstance(data, dict):
        return {}
    _STACK_RESULT_CACHE[key] = (mt, data)
    return data


def live_stack_outputs(proj, result=None):
    """堆栈记录里的成品中**当前真实存在**的那些 → (存活路径列表, 缺失数)。

    v3.0.71：修「界面显示已堆栈、文件夹里一个成品都没有」。`stack_result.json`
    是**累计快照** —— `merge_stack_result` 取并集，后来的运行不会清掉旧路径；
    用户一旦把成品挪走 / 删掉（或成品当时压根没写成功），记录里那些路径就成了
    幽灵，界面照样报「已堆栈」（IC 4996 事故）。这里逐条核实文件是否真的在，
    由调用方（库首页信息行）据此显示，**不再让记录单方面说了算**。

    不去改 `load_stack_result()` 的返回值：那里被复用逻辑（`_build_reg_hint` /
    `new_material_frames`）与既有自检**按原样**依赖，过滤输出会连带改语义。

    记录里**没有 outputs 字段**（老版本写的）时返回 ([], 0)，由调用方按老口径
    显示 —— 不能因为老记录没这个字段就一律报「未堆栈」。
    """
    res = result if result is not None else load_stack_result(proj)
    outs = [str(x) for x in ((res or {}).get("outputs") or []) if x]
    if not outs:
        return [], 0
    alive, miss = [], 0
    for o in outs:
        try:
            if os.path.isfile(o):
                alive.append(o)
            else:
                miss += 1
        except OSError:
            miss += 1
    return alive, miss


def new_material_frames(proj, result=None):
    """当前帧组里「上次堆栈之后新加入」的亮帧路径列表（用于「有新素材」提示）。

    判据：帧组扫描清单里有、但上次堆栈结果里没有的亮帧。
    没堆栈过（无结果文件）或帧组没扫过（无逐帧清单）时返回 []——无从对比就不提示，
    避免新项目一进来就挂个莫名的红点。
    """
    res = result if result is not None else load_stack_result(proj)
    done = {_frame_key(p) for p in (res.get("frames") or [])}
    if not done:
        return []
    out = []
    for s in (proj or {}).get("sessions", []) or []:
        if not isinstance(s, dict) or s.get("kind") != "light":
            continue
        for f in s.get("frames") or []:
            if not isinstance(f, dict) or not f.get("path"):
                continue
            if _frame_key(f["path"]) not in done:
                out.append(str(f["path"]))
    return out


def sort_projects(projects, key="modified"):
    """排序：modified / created / name / integration（总积分降序）。"""
    def kf(p):
        if key == "name":
            return (p.get("name") or "").lower()
        if key == "integration":
            return -float(project_stats(p).get("light_hours") or 0)
        return str(p.get(key) or "")
    try:
        return sorted(projects, key=kf, reverse=(key in ("modified", "created")))
    except Exception:
        return list(projects)


if __name__ == "__main__":   # 自检：默认模板可归一化、可存可读
    # v3.0.34：本自检必须与「用户真实配置」隔离——三档筛选参数自本期起可由用户
    # 自定义落盘，不隔离的话用户一改值这里的默认值断言就会变红（假失败）。
    import tempfile as _tf
    os.environ.setdefault("ASTRO_FILTER_CONFIG_DIR",
                          _tf.mkdtemp(prefix="aif_selftest_cfg_"))
    p = default_project("测试项目")
    p["sessions"].append(default_session("light", "Ha", 300, 40, r"H:\data\Ha"))
    project_stats(p)
    assert p["stats"]["light_frames"] == 40
    assert abs(p["stats"]["light_hours"] - round(40 * 300 / 3600.0, 2)) < 1e-9
    bad = {"name": "缺字段项目"}
    n = normalize_project(bad)
    assert n["gear"]["camera_type"] == "osc"
    assert n["process"]["canvas"] == CANVAS_VALUES["max"]   # v3.0.15：画幅默认最大化
    assert n["process"]["min_cover"] == "1"                 # v3.0.15：最小覆盖帧数(整数)
    # v3.0.14：缺省 screen / sky_norm / session.frames
    assert n["process"]["screen"] == "balanced"
    assert n["process"]["sky_norm"] is True
    # 带帧组的项目 normalize 后 frames 缺省补齐为 []
    p2 = default_project()
    p2["sessions"].append(default_session("light", "L", 120, 10, "d:/x"))
    n2 = normalize_project(p2)
    assert n2["sessions"][0]["frames"] == []
    assert n2["sessions"][0]["kind"] == "light"
    assert set(SCREEN_LEVELS.values()) == {"严格", "适中", "粗略"}
    # v3.0.34：改对「内置默认」比较——用户可能在配置目录里存了自定义值，
    # 拿字面量 80 断言会随用户配置变红（护栏同口径，见 _selftest_3034）。
    assert SCREEN_PRESETS_DEFAULT["strict"]["min_stars"] == 80
    # v3.0.34：自定义覆盖的「存 → 读 → 合并」往返
    assert screen_params("strict")["min_stars"] == 80          # 无自定义 = 内置
    _eff = screen_presets_effective()
    _eff["strict"]["min_stars"] = 123
    assert save_screen_presets(_eff)
    assert screen_params("strict")["min_stars"] == 123          # 覆盖生效
    assert screen_params("balanced")["min_stars"] == 50         # 未动的档不受影响
    assert reset_screen_presets()
    assert screen_params("strict")["min_stars"] == 80           # 恢复默认
    # 坏文件不该炸：只丢弃非法项
    assert clean_screen_overrides({"strict": {"min_stars": -5, "nope": 1},
                                   "bogus": {"min_stars": 9}}) == {}
    assert clean_screen_overrides({"coarse": {"fwhm_max": None}}) \
        == {"coarse": {"fwhm_max": None}}
    # v3.0.36：拉线三项进三档，并一路透传到引擎参数（填进预设但 filter_params
    # 不覆盖 = 白改，这里守住整条链）
    _fp = filter_params_for_project({"screen": "strict"})
    assert _fp["elongated_ratio"] == 1.8 and _fp["small_elongated_ratio"] == 1.4
    assert _fp["max_elongated_ratio"] == 0.02 and _fp["enable_elong"] is True
    assert filter_params_for_project({"screen": "coarse"})["enable_elong"] is False
    _eff = screen_presets_effective()
    _eff["strict"]["max_elongated_ratio"] = None      # 留空 = 不判占比
    assert save_screen_presets(_eff)
    assert filter_params_for_project(
        {"screen": "strict"})["max_elongated_ratio"] == 1.0
    assert reset_screen_presets()
    # v3.0.76：三档扩到引擎全集。两条护栏——
    # ① 新增项必须**一路透传到引擎**（填进预设但 filter_params 不覆盖 = 白改）；
    # ② 新增项的内置默认必须与引擎基准一致（扩表本身不改任何档位的行为）。
    assert len(SCREEN_PARAM_SPECS) == 27      # v3.0.77 补「FWHM 上限」开关后 27
    _base = base_filter_params()
    for _lv in SCREEN_LEVELS:
        _pp = filter_params_for_project({"screen": _lv})
        for _k in ("star_percentile", "min_star_area", "max_star_area",
                   "trail_pix_sigma", "trail_min_line_frac", "trail_sig_mean",
                   "trail_downsample", "trail_votes", "trail_max_gap",
                   "max_sky_bg", "enable_min_stars", "enable_fwhm_min",
                   "enable_sat", "enable_sky"):
            assert _pp[_k] == _base[_k], (_lv, _k)
    _eff = screen_presets_effective()
    _eff["balanced"]["max_sky_bg"] = 0.55
    _eff["balanced"]["enable_sky"] = False
    _eff["balanced"]["trail_votes"] = 42
    assert save_screen_presets(_eff)
    _bp = filter_params_for_project({"screen": "balanced"})
    assert _bp["max_sky_bg"] == 0.55 and _bp["enable_sky"] is False
    assert _bp["trail_votes"] == 42 and isinstance(_bp["trail_votes"], int)
    assert reset_screen_presets()
    # v3.0.77：三档参数与手动筛选页打通（用户：「手动筛选页是否应当直接调用这三挡
    # 参数……调整应作为微调而不覆盖全局」）。护栏四条——
    # ① 参数表补上「FWHM 上限 · 启用」开关，两边开关一一对应；
    # ② 三层叠加：微调能盖过该档全局值，且**不落盘**（不污染一键执行）；
    # ③ 一键执行与手动页走同一条合成链（filter_params_for_screen）；
    # ④ 写回全局只在显式调用时发生，且只写登记过的键。
    assert len(SCREEN_PARAM_SPECS) == 27
    assert "enable_fwhm_max" in SCREEN_PARAM_KEYS
    assert SCREEN_BLANK_KEYS == {"fwhm_max", "max_elongated_ratio"}
    _ov = {"min_stars": 7, "max_sky_bg": 0.42, "enable_sky": False}
    _fp = filter_params_for_screen("balanced", _ov)
    assert _fp["min_stars"] == 7 and _fp["max_sky_bg"] == 0.42
    assert _fp["enable_sky"] is False
    assert _fp["fwhm_max"] == 5.0                     # 没动的项仍取该档值
    assert _fp["enable_fwhm_max"] is True             # 「适中」档上限默认开着
    assert screen_params("balanced")["min_stars"] == 50    # 微调不落盘
    assert filter_params_for_project(
        {"screen": "balanced", "screen_overlay": _ov})["min_stars"] == 7
    assert filter_params_for_project({"screen": "balanced"})["min_stars"] == 50
    # 「粗略」档 FWHM 上限内置就是关的（值为 None）；填上值 + 打开开关就应生效
    assert filter_params_for_project({"screen": "coarse"})["enable_fwhm_max"] is False
    _fc = filter_params_for_screen("coarse",
                                   {"fwhm_max": 4.0, "enable_fwhm_max": True})
    assert _fc["enable_fwhm_max"] is True and _fc["fwhm_max"] == 4.0
    # 留空时开关一律视为关：不许出现「开着开关但没有值」
    _fk = filter_params_for_screen("balanced",
                                   {"fwhm_max": None, "enable_fwhm_max": True})
    assert _fk["enable_fwhm_max"] is False
    # 写回全局：只写登记过的键，未知键直接判失败
    _ok, _msg = merge_screen_overlay_into_preset("coarse", {"min_stars": 11})
    assert _ok and screen_params("coarse")["min_stars"] == 11
    assert merge_screen_overlay_into_preset("coarse", {"nope": 1})[0] is False
    assert merge_screen_overlay_into_preset("bogus", {"min_stars": 1})[0] is False
    assert reset_screen_presets()
    # v3.0.14：scan_frames 扫描 + 识别 + 分组（忽略已堆栈）
    import tempfile, shutil
    tmp = tempfile.mkdtemp(prefix="aif_scan_")
    try:
        def _mk_card(key, value):
            return ("%-8s= %s" % (key, value)).ljust(80)[:80]
        def _write_fit(path, **cards):
            blk = ""
            for k, v in cards.items():
                blk += _mk_card(k, v)
            blk += "END".ljust(80)
            blk = blk.ljust(2880)
            with open(path, "wb") as f:
                f.write(blk.encode("ascii"))
        _write_fit(os.path.join(tmp, "m31_ha_01.fit"),
                   **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                      "DATE-OBS": "2026-09-20T22:00:00"})
        _write_fit(os.path.join(tmp, "m31_ha_02.fit"),
                   **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                      "DATE-OBS": "2026-09-20T22:30:00"})
        _write_fit(os.path.join(tmp, "m31_ha_21.fit"),
                   **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                      "DATE-OBS": "2026-09-21T21:00:00"})
        _write_fit(os.path.join(tmp, "dark_300.fit"),
                   **{"IMAGETYP": "'DARK'", "EXPTIME": 300.0,
                      "DATE-OBS": "2026-09-20T20:00:00"})
        _write_fit(os.path.join(tmp, "flat.fit"),
                   **{"IMAGETYP": "'FLAT'", "DATE-OBS": "2026-09-20T20:10:00"})
        _write_fit(os.path.join(tmp, "master_ha.fit"), OBJECT="'M31_stack'",
                   NCOMBINE=10, IMAGETYP="'LIGHT'")
        with open(os.path.join(tmp, "m31_Ha_300s.png"), "wb") as f:
            f.write(b"\x89PNG\r\n\x1a\n")   # 非 FITS，靠文件名推断
        sess = scan_frames(tmp)
        total = sum(s["count"] for s in sess)
        assert total == 6, "应识别 6 帧原始帧（2亮Ha夜1 + 1亮Ha夜2 + 1暗 + 1平 + 1png），实际 %d" % total
        assert all(s["kind"] in FRAME_KINDS for s in sess)
        # 夜1 的亮帧 Ha 300s 应合为一组，count==2
        g = [s for s in sess if s["kind"] == "light" and s["filter"] == "Ha"
             and s["date"] == "2026-09-20" and s["exposure"] == 300.0]
        assert len(g) == 1 and g[0]["count"] == 2, "夜1亮Ha300s 应合并为一组 count=2"
        # 已堆栈的 master_ha.fit 必须被忽略（无 session 含该文件名）
        all_names = [fr["name"] for s in sess for fr in s["frames"]]
        assert "master_ha.fit" not in all_names, "已堆栈帧不应被扫描进列表"
        assert "m31_Ha_300s.png" in all_names, "非FITS应按文件名识别并收入"
    finally:
        shutil.rmtree(tmp, ignore_errors=True)
    print("project_model selftest ok")
