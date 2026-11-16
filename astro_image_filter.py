#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
AstroImageFilter —— 天文摄影照片质量识别工具
============================================

用途：
    对天文摄影（深空 / 星野）拍摄的原始帧逐帧提取质量指标并生成识别结果，
    供堆栈（叠加）前人工参考。工具只做识别与提示，不对照片做 OK/BAD 决定性
    判断，不修改原图；是否采用某帧由你自行决定。
    自动识别并提示以下问题：
        1. 星点过大 / 过小（对焦不实、脱焦、欠采样、风的影响）
        2. 过曝（星点中心饱和、高光溢出）
        3. 卫星线 / 流星轨迹（连续细亮线）
        4. 飞机线（一串等间距亮点的点状轨迹）
        5. 星点拉线（赤道仪跟踪失败、极轴未对准）
        6. 背景光害不均（月亮夜 / 光害整幅照亮 = 水位；背景一头亮一头暗 = 坡度；
           平面解释不了的驳杂分布 = 方向性）。v2.11.0 起，后两项按「本批全体帧的
           中位数 × 倍数」判定 —— 只在**相对本批**明显偏离时才判 BAD。
    顺带统计星点数量、背景天光、FWHM 等指标，辅助判断云量 / 雾霾 / 光害。

依赖：
    numpy, opencv-python            （必装）
    astropy （可选，仅读取 FITS）
    rawpy   （可选，仅读取 RAW，如 CR2/NEF/ARW/DNG）

用法示例：
    python astro_image_filter.py D:\\astro\\lights
    python astro_image_filter.py D:\\astro\\lights\\light_001.cr2

判定说明：
    工具自动判定每帧 OK/BAD（任一异常指标判 BAD，全部通过判 OK），
    判定为自动初筛，可在 GUI 中双击表格行手动修改 OK/BAD；
    不按结果复制或移动文件；所有阈值均可通过命令行参数调整，
    请结合自己的设备与拍摄习惯微调。
"""

# --------------------------------------------------------------------------- #
# 版本号
#   规则：每次修改本工具（识别引擎或 GUI）代码后，必须递增此版本号；
#        GUI 窗口标题栏与界面均自动读取本常量显示，不要再另行硬编码版本。
#   修订记录：
#     v2.6.0 2026-09-18  画幅策略 + 分段判据修正（随 AstroStack 引擎 v1.6.0）：
#                       ① 堆栈页新增「④ 画幅策略」：最小化（全体帧公共交集，
#                       默认）/ 最大化（全体帧并集，画幅最大），最大化可设「最低
#                       覆盖帧数」（默认 1）。此前成品只会取交集，多片指向硬堆时
#                       会窄成长条（实测 600 帧 2160×3840 → 443×3583）而无法选择。
#                       ② 新增「段内交集门限」seg_min_frac（默认 0.5，0=关闭）：
#                       原分段只判相邻帧能否对齐，遇到持续同向漂移（段内公共交集
#                       只剩几百像素宽）不会切段；现叠加「段内公共交集 ≥ 门限×
#                       原图」约束，不满足即在此处切开，逐段各出一张正常画幅成品。
#                       ③ 「逐段全部输出」＝真切开、段内受门限约束，每段各出一张
#                       成品（非拼接大画布）。CLI 新增 --canvas / --min-cover /
#                       --seg-min-frac。
#     v2.5.0 2026-09-18  零临时文件堆栈（随 AstroStack 引擎 v1.5.0）：此前堆栈前会
#                       把全批帧去马赛克后写成 float32 临时 memmap（临时峰值 = 帧数 ×
#                       99.5MB，707 帧约 70GB，空间不足直接拒跑）；现每帧按需只读映射
#                       源 FITS、按行带取像素，临时占用归零，内存只驻留当前行带，
#                       mem_budget_mb 真正生效。数值与 v2.4.0 等价：整帧比对
#                       maxabs=0，分带差异仅为 float32 舍入（≤5 ADU/65535）。
#     v2.4.0 2026-09-18  彩色堆栈（随 AstroStack 引擎 v1.4.0）：Seestar S30 的
#                       .fit 是未去马赛克的 2D uint16 + BAYERPAT='GRBG'，此前全程
#                       按单通道处理，预览永远是黑白；现读帧后即按 BAYERPAT 去马赛克
#                       （warp 前完成，避免在 Bayer 域插值串色），星点检测走亮度图，
#                       堆栈/拉伸/PNG 预览均按 3 通道，预览恢复彩色。FITS 头新增
#                       NCHAN/DEBAYER/BAYPAT/COLORTYP。参数 bayer_pattern=
#                       auto/none/GRBG/RGGB/BGGR/GBRG，CLI --no-debayer / --bayer。
#                       代价：临时 memmap 与内存耗时约 ×3（104 帧 1080p ≈ 2.6GB）。
#     v2.3.0 2026-09-18  堆栈页修复（随 AstroStack 引擎 v1.3.0）：
#                       ① 「逐段全部输出」退化为重复堆同一段——堆栈页把该选项
#                       映射成 segment_mode="off"（不分段），引擎随即拿全部帧去
#                       对同一个参考帧，段 2~5 的帧视场不重叠、只能被丢弃；现改为
#                       映射 "largest"（=启用分段），段号在逐段循环里显式下发。
#                       实测 K:\seestar\NGC 7000\lights 共 104 帧切 5 段，逐段输出
#                       各出各图：24 / 22 / 16 / 25 / 17 帧，全部堆栈成功。
#                       ② 逐段模式复用一次加载 + 星点检测 + 分段（引擎抽出
#                       _prepare / _release），不再每段重读盘重检测，5 段总耗时
#                       约 14s；段外帧也不再进对齐循环刷「丢弃帧」。
#                       ③ 修复堆栈完成瞬间 GUI 崩溃：日志里「对齐失败 %d 帧」把
#                       load_fail（列表）直接塞进 %d，抛 TypeError。
#                       ④ 堆栈日志按段分节，逐段输出时显示「第 k/n 段」与各段帧数。
#     v2.1.1 2026-09-17  跨平台适配（Windows / macOS 行为对齐，算法零改动）：
#                       ① 配置目录按平台定位——Windows 仍为 %APPDATA%\
#                       AstroImageFilter，macOS 为 ~/Library/Application Support/
#                       AstroImageFilter，其它平台回退 ~/.config/AstroImageFilter；
#                       ② GUI 界面字体按平台选择——Windows 用 Microsoft YaHei UI，
#                       macOS 用 PingFang SC，其它平台用 DejaVu Sans（修复 macOS
#                       下中文显示为方框的问题）；③ 新增 macOS 启动脚本与
#                       build_mac.sh 打包脚本。识别算法、判定链、阈值与 CLI 输出
#                       格式完全未改动，与 v2.1 结果一致。
#     v2.1  2026-09-16  GUI 新增参数记忆（配置持久化）：判据开关、全部阈值、输入
#                       目录、并行进程数、窗口尺寸与位置、表格列宽、分栏位置保存到
#                       %APPDATA%\AstroImageFilter\config.json，启动时自动恢复；
#                       配置缺失 / 损坏 / 非法项逐项回退内置默认值；新增「恢复默认
#                       参数」按钮（确认后一键回出厂值）。识别算法与判定逻辑未改动。
#     v2.0  2026-09-16  轨迹（卫星/流星线）判定判据更换，消除噪声误报：原判据
#                       「沿线高通值 z>0 的像素占比 >= 0.45」对噪声无区分度
#                       （随机长直线该占比期望即 0.43~0.50，实测纯噪声长线
#                       28.5% 通过门槛；某 103 帧目录误报 37 帧、占 36%），改为
#                       沿线显著性双门槛：沿线 z>0.5sigma 像素占比 >=
#                       trail_sig_frac（默认 0.50）且 沿线均值/sigma >=
#                       trail_sig_mean（默认 1.2）。实测真线（204309/210523）
#                       占比 0.68/0.80、沿线均值 1.69/2.59sigma，噪声线占比
#                       <=0.36、均值 <=1.04sigma，两类分离清晰。检测链条
#                       （2x 降采样 / 三次 box 高通 / 选点 2.5sigma / Hough
#                       多档投票合并）完全不变；两阈值 GUI 与 CLI 均可调，
#                       --trail-pos-thr 弃用保留（不再参与判定）。
#     v1.7  2026-09-15  修复弱卫星线漏检（204208 帧）：轨迹判定链的 HoughLinesP
#                       由单次调用改为「多档投票门槛合并」——以 trail_votes
#                       （默认 100）派生的 {0.5x, 0.67x, 1x} 三档 threshold 各跑
#                       一次，合并候选线段后再按沿线 pos 判定。原因：204208 帧存在
#                       真实卫星线（沿线信号仅 3.29σ、全图等效长 2222px），原
#                       threshold=150 下返回 0 段而漏检；且实测 HoughLinesP 输出
#                       对 threshold 非单调（该线在 50/65/70/80/85/100 出现，在
#                       40/60/75/90/110 消失），单一阈值不可靠。选点阈值 2.5σ、
#                       最短长度 0.35*diag、maxGap=60、沿线 pos>=0.45 均不变。
#     v1.6  2026-09-14  移除输出目录与 CSV 报告：GUI 删除「输出目录」栏、浏览按钮
#                       与「导出 CSV」按钮（识别结果仅在结果表格中查看，不落盘）；
#                       引擎删除写 CSV 报告逻辑与 --out / --report 参数；两文件
#                       不再依赖 csv 模块。
#     v1.5  2026-09-14  七条判据全部支持独立开关（params 中的 enable_*，默认全开，
#                       缺失即视为开启，向后兼容）：min_stars / fwhm_min / fwhm_max /
#                       sat / elong / trail / sky。GUI 每条判据一行横向滑动开关，
#                       关闭即折叠其参数、该判据不参与判定；关闭「轨迹检出」时连
#                       detect_trails 计算一并跳过（表格卫星/飞机列与 CSV 显示 "-"）。
#                       CLI 新增 --no-min-stars / --no-fwhm-min / --no-fwhm-max /
#                       --no-sat / --no-elong / --no-trail / --no-sky。
#                       各阈值与判定链本身未改动。
#     v1.4  2026-09-14  移除邻帧差分轨迹通道 detect_trails_diff 及其全部参数
#                       （--no-diff 与 --diff-*）。373 帧全片完整流程验证：该通道
#                       命中 45 帧、沿线 SNR 仅 0.2~2.3σ，其中 32 帧为 90° 满幅
#                       竖线（长度≈图像高度 3840px），系帧间位移造成的画面边缘接缝
#                       伪影；且 LP 组 307 帧跨多个夜晚，帧间差分前提不成立。
#                       轨迹检测回归单通道（单帧阈值），全片命中 2 帧、零误报，与
#                       此前保守档回归结论一致。
#     v1.3  2026-09-14  轨迹线判定链整体替换（保守档）：2x 降采样 + 三次 box
#                       近似高斯高通(sigma~40) + 选点阈值 5sigma→2.5sigma +
#                       去掉星点掩膜 + Hough 长线(diag*0.35, gap=60, votes=150)
#                       + 沿线高通值 >0 占比 >=0.45 判定。全片 373 帧回归命中
#                       2 条（204309 pos=0.834 / 210523 pos=0.708），其余零误报。
#                       新增参数 --trail-pix-sigma / --trail-min-line-frac /
#                       --trail-pos-thr / --trail-downsample / --trail-votes /
#                       --trail-max-gap；--trail-sigma / --trail-cap /
#                       --trail-threshold / --trail-percentile 保留但不再参与判定。
#     v1.2  2026-09-13  新增邻帧差分轨迹通道 detect_trails_diff：单帧阈值法
#                       对暗弱瞬态轨迹（单像素远低于 5σ）必然漏检，改为在
#                       相邻帧差分图上"低阈值选亮点 -> 亮点共线判定 ->
#                       沿线信噪比验证"，并将轨迹来源/角度/长度/SNR 写入结果
#                       供 GUI 与 CSV 展示（不在预览图上画线）。
#     v1.1  2026-09-11  兼容 Seestar 彩色堆叠帧 (3,H,W)：FITS 改 memmap=False，
#                       3 通道取最大值合成灰度；2D 单帧路径保持不变。
#     v1.0  2026-08-25  初版：星点/FWHM/过曝/拉线/轨迹检测 + GUI。
#     v1.8  2026-09-15  ① 读取加速：FITS 改为自解析头 + numpy.fromfile + float32
#                       数值路径，单帧读取 0.3~0.6s → ~6ms（实测整帧加载 0.596s
#                       → 0.119s，gray 最大偏差 6e-8 属 float32 舍入）；② 引擎
#                       内置自适应多进程批量分析 analyze_batch：默认
#                       min(物理核数-预留, 内存许可, 上限 8, 帧数)，实测 6 进程
#                       4.07x；GUI 预留 1 核；结果严格按文件顺序回吐；
#                       CLI 新增 --workers / --max-workers / --no-parallel，
#                       环境变量 ASTROFILTER_WORKERS 可覆盖；③ 判定链、阈值与
#                       CLI 输出格式完全未改动，串行结果与 v1.7 一致。
#     v2.7  2026-09-20  堆栈页叠加策略补齐「不分段：全部帧一起叠加」（SEG_OFF）：
#                       选中后忽略自动切段，全部帧对同一参考帧一起叠加并只出一张，
#                       段内交集门限随之置 0；分段选择与画幅策略合并为同一「叠加
#                       策略」块，压缩左栏高度。
#     v2.8  2026-09-20  堆栈页「③ 叠加策略」新增参考帧选择（引擎 astro_stack
#                       1.9.0）：星点最多（默认）/ 覆盖优先（帧数最多的段内取，
#                       不分段时不再被偶然的「星点最多帧」锁死在小段）/ 首帧 /
#                       中间帧 / 手动指定（填整批序号或文件名，手动可指定参与
#                       叠加集合之外的帧作锚点）。
#     v2.9.5 2026-09-24  堆栈页成品预览改为直接预览成品 FITS（引擎 astro_stack
#                       1.14.0）：预览源＝成品 FITS 回读（最长边降采样到 1800px
#                       内），预览区新增 亮度 EV / 白点 / asinh 三个滑块现场重拉伸，
#                       预览不再生成任何 PNG；预览默认口径白点 99.5%、黑点固定
#                       0.25%（黑点不动），滑块口径随配置持久化。
#     v2.10.0 2026-09-24 成品预览默认口径改为「方案 D」（引擎 astro_stack 1.15.0）：
#                       黑点＝各通道中位 - 2.8×稳健 σ（1.4826×MAD，自适应背景噪声，
#                       边缘压框暗区保留不剔除），白点 99.0%、asinh 10、亮度 0EV；
#                       三个滑块保留做微调，新增「自动」按钮一键回到该口径，新增
#                       「打开 FITS」按钮可载入磁盘上任意成品 FITS 现场预览（只读）。
#                       实测：旧的固定 0.25% 分位口径在不同图上极不稳定（有的整体
#                       死黑、有的背景发灰），自动 σ 口径两张实测图背景中位落在
#                       32/90，均干净可用。
#     v2.10.1 2026-09-24  GUI 布局修复（仅界面，识别算法与判定逻辑零改动）：
#                       「① 筛选识别」页左栏的「控制」区（开始识别 / 暂停识别 /
#                       停止识别 / 并行进程 / 跳过堆栈成品 / 恢复默认参数）原先
#                       也挂在滚动区内，当「任务设置 + 识别参数 + 图例」总高超过
#                       窗口可用高度时按钮被挤出屏幕外（实测 btn_run y=1454、而
#                       窗口高仅 1017，完全点不到）；现把控制区从滚动区移出、钉在
#                       左栏底部，参数区仍可独立垂直滚动，做法与「② 对齐堆栈」页
#                       运行区（runbar）钉底一致，任何窗口高度下按钮均可见。
#     v2.10.2 2026-09-25  堆栈进度与完成摘要口径修正（仅显示层，随 AstroStack 引擎
#                       1.15.1、stack_page 2.10.1；识别算法与判定逻辑零改动）：
#                       用户反馈「639 帧 OK 帧堆栈，进度却显示 240」——240 实为内存
#                       预算把 2160×3840 画幅切出的行带数（带高下限 16 行），与帧数
#                       无关，被误读成漏帧。现：① 堆栈进度文案同时给出「参与叠加 N 帧
#                       ｜ 内存分带 x/y」两个维度，不再出现裸 x/y；② 完成摘要补齐
#                       「参与叠加 N 帧 ｜ 剔除 M 帧 ｜ 分带 T ｜ 画幅 W×H」，并列出
#                       剔除原因分布（对齐失败 / 读取失败）；③ 开始堆栈时日志提示
#                       「带数与帧数无关」。本文件仅同步版本号，改动在 stack_page.py。
#     v2.11.0 2026-10-14  新增「背景光害」三判据（引擎**首次**破例改动，用户 2026-10-
#                       14 逐条确认后授权）：
#                       · 新增 `_bg_uniformity()`：在**未拉伸**的原始亮度（ADU）上算
#                         水位（5×5 网格块背景中位数的中位数）、坡度（块中位数极差）、
#                         方向性（25 块拟合倾斜平面的残差 RMS ÷ 坡度）；沿用引擎同款
#                         背景估计（4 倍降采样 + 31 中值），不额外读图。
#                       · 为什么必须用未拉伸图：筛选在算指标前会先把整帧拉进 0~1，
#                         整幅一起变亮时拉伸上下限跟着变、拉完回原位 → 水位差异被抵消
#                         （实测月亮夜实际亮 35%~61%，拉伸后的 sky_bg 只在 0.298~0.304
#                         晃、甚至判 OK）。
#                       · 新增 `apply_relative_verdicts()`：门槛 = **本批全体帧中位数
#                         × 倍数**，只能在批量跑完后回判（`analyze_batch` 收尾调用，
#                         图像不重读）。逐帧 `analyze_image()` 只算指标、不下结论，老判据
#                         的逐条结论存进 `_base_issues` 供叠加。
#                       · 分工：坡度=主判据（修不了）；水位=兜底（归一化能修，门槛放宽）；
#                         方向性=**仅当坡度也超标时**才参与（单独判会误伤幅度极小、形态
#                         驳杂的干净帧 —— 实测 1005 夜 146 帧全部误伤）。
#                       红线：老判据（星点 / FWHM / 过曝 / 拉线 / 轨迹 / 天光）的阈值
#                       与算法逐位不变；新判据默认参数下**只在背景真的不均时才剔除**。
#     v2.11.1 2026-10-29 修复「大星点拉线检不出」的两处口径错误（用户反馈
#                       K:\\test 帧：图里明显椭圆拖尾的亮星一个都没标成拉线）：
#                       ① 饱和判定尺度混用 —— `_is_elongated` 的「近饱和不判
#                       拉线」拿**拉伸后**的 peak（0~1）去比 sat_level（原始
#                       ADU 比例）。sub 已被拉进 0~1，p99.9 映到 1.0，于是
#                       p90 附近的亮星全被当成饱和：实测 2768 星里误杀 511 颗
#                       （18.5%），真饱和只有 6 颗（0.22%），面积最大的 15 颗
#                       星 13 颗被白跳过。改为按**原始 ADU 是否达到饱和线**
#                       判定（detect_stars 新增 sat_line / raw 参数与 sat 字段）。
#                       ② 峰数判据在亮星上失效 —— count_peaks 的二维局部极大
#                       被噪声平台污染，40x45 的亮星数出 32~50 个"峰"，于是
#                       走「峰数>1 必须 bbox 细长」的排除分支，而大星 bbox 被
#                       饱和白块撑成方形（长宽比 0.85~0.97）→ 必然排除。改为
#                       数峰前小核平滑 + 新增 `ridge_peaks()`（沿长轴亮度剖面
#                       数峰，对大小星都稳）。
#                       效果（K:/test 2160x3840 帧）：拉线星点 92 → 131 颗，
#                       含那 6 颗大星；帧级占比 3.3% → 4.7%，仍在 6.5% 门槛
#                       之下，OK/BAD 结论不变。`n_sat_stars` 同样改用原始口径
#                       （旧口径整幅显示 0，实际 6）。
#     v2.11.2 2026-10-29 新增「星点重影」帧级判据（用户反馈：每颗星出现两个
#                       拷贝的帧判不出 BAD）：新增 `count_ghost_pairs()`——把星点
#                       坐标叠成位置图做自相关，重影帧在"重影偏移向量"处出现强
#                       偏心峰，峰高归一化即重影星占比；`analyze_image()` 写出
#                       `n_ghost` / `ghost_ratio`；超过 `max_ghost_ratio`（默认
#                       0.12）判 BAD 并提示「星点重影占比偏高」。阈值锚点取自全
#                       分辨率 FITS 实测（正常 0~1.6% / 整幅重影 ~24%）；命令行
#                       `--max-ghost-ratio` 与开关 `--no-ghost` 可调。
#     v2.11.3 2026-10-30 修「稍微大一点的星点判不出拉线」（用户 2026-10-30 截图：
#                       最大几颗红了，再小一档全绿）：形状比门槛改为**按星点大小
#                       分三档**，新增 `big_elongated_ratio`（默认 1.8）管面积
#                       >= BIG_STAR_AREA(100) 的大星。原因是量出来的：大星的大而
#                       圆的光晕会把拖尾稀释，形状比随面积系统性下降——同一批星
#                       面积 565 时 2.56、443 时 1.57，肉眼明显拖尾却卡在 2.2 之下。
#                       实测（K:/test 帧 2768 星）：只给大星放宽到 1.8，拉线 101→
#                       113 颗、占比 3.65%→4.08%，帧结论不变；而**所有星**一起降到
#                       1.8 会到 6.76% 直接判 BAD，所以只能按尺寸分档、不能全局调低。
#     v2.12.0 2026-10-31 新增「亮星口径」的星点偏大判据（用户 2026-10-31：「这张星点
#                       明显偏大，为什么没识别出来」）：取**最亮 N 颗**（默认 200）的
#                       FWHM 中位，按**本批中位数 × 系数**判，不用绝对像素门槛。
#                       根因是量出来的：旧口径用全帧平均，而检出阈值是全帧第
#                       `star_percentile` 百分位（相对值）—— 噪声一高阈值抬高、暗弱
#                       小星先被滤掉，剩下的偏亮偏大，平均值虚高。12 帧两台设备实测：
#                       平均与噪声相关 +0.87、中位 +0.89、亮星口径只有 −0.50；且同亮度下
#                       两台设备星点一样大（3.7~4.7），证明差异主要是采样偏置不是画质。
#                       旧的平均口径保留（`enable_fwhm_max`），但界面三档默认关。
#     v2.14.1 2026-11-09 解除并行进程数的写死上限（用户 2026-11-09：「筛选引擎里的进程
#                       数量写死了上限，24 核 / 36 核的机器也只有 12 个进程」）：
#                       `auto_worker_count()` 的封顶由**写死 8 + 物理核**改成
#                       **逻辑核 - 预留**（与堆栈「激进档＝逻辑核-1」同口径），
#                       24 线程→23、36 线程→35；内存探测改走新增的
#                       `available_memory_mb()`（psutil → GlobalMemoryStatusEx →
#                       /proc/meminfo），psutil 缺失时不再按 8 封顶（原来是这个
#                       隐性天花板：没装 psutil 的机器无论多少核都只有 8 个进程）；
#                       显式 `max_workers`（CLI `--max-workers`，默认由 8 改 0=不限）
#                       仍可压上限。界面下拉同步改为按本机逻辑核数生成（不再写死到 12）。
# --------------------------------------------------------------------------- #
__version__ = "2.14.3"

import os
import re
import sys
import math
import argparse
import glob
import datetime
import time
import multiprocessing
from concurrent.futures import ProcessPoolExecutor, wait, FIRST_COMPLETED

import numpy as np
import cv2

VERSION = "1.0.0"


# --------------------------------------------------------------------------- #
# 图像读取
# --------------------------------------------------------------------------- #

FITS_DTYPE = {8: np.dtype(np.uint8), 16: np.dtype(np.int16),
              32: np.dtype(np.int32), 64: np.dtype(np.int64),
              -32: np.dtype(np.float32), -64: np.dtype(np.float64)}


def read_fits_array(path):
    """快速读取 FITS 主 HDU 数据（v1.8）。

    只读 header 块取 BITPIX/NAXIS/BZERO/BSCALE，再用 numpy.fromfile 一次性读
    原始数据段，按 BZERO/BSCALE 换算——与 astropy 常规读取数值等价（实测 gray
    最大偏差 6e-8，属 float32 舍入），但省掉逐像素 scaling 与对象开销：
    单帧读取 0.3~0.6s → ~6ms。

    任何异常（非常规头、扩展 HDU、压缩/平铺数据等）自动回退 astropy 常规读取。
    """
    try:
        from astropy.io import fits
        with open(path, "rb") as f:
            hdr = fits.Header.fromfile(f, sep="", endcard=True, padding=True)
            bitpix = int(hdr["BITPIX"])
            naxis = int(hdr["NAXIS"])
            if bitpix not in FITS_DTYPE or naxis < 1:
                raise ValueError("非常规 BITPIX/NAXIS")
            dt = FITS_DTYPE[bitpix]
            shape = tuple(int(hdr["NAXIS%d" % i]) for i in range(naxis, 0, -1))
            n = 1
            for s in shape:
                n *= s
            raw = np.fromfile(f, dtype=dt.newbyteorder(">"), count=n)
        if raw.size != n:
            raise IOError("FITS 数据段长度不足（可能为压缩/平铺 HDU）")
        arr = raw.astype(dt)                       # 大端 -> 本机字节序
        bscale = float(hdr.get("BSCALE", 1.0))
        bzero = float(hdr.get("BZERO", 0.0))
        if bscale != 1.0 or bzero != 0.0:
            arr = arr.astype(np.float32) * np.float32(bscale) + np.float32(bzero)
        if len(shape) > 1:
            arr = arr.reshape(shape)
        return arr
    except Exception:
        try:
            from astropy.io import fits
        except ImportError:
            raise RuntimeError("读取 FITS 需要安装 astropy：pip install astropy")
        with fits.open(path, memmap=False) as hdul:
            return np.asarray(hdul[0].data, dtype=np.float64)


def load_image(path, sat_level=0.95, return_meta=False, return_raw=False):
    """读取图像为 float32 灰度数组（0~1）。

    归一化策略：使用 p0.1/p99.9 百分位拉伸替代 min-max，
    避免帧内含饱和像素时（dmax=65535）整帧动态范围被压缩，
    暗卫星线/飞机线信号被压到极低值而漏检。

    返回：
        return_meta=False -> gray (float32, 0~1)
        return_meta=True  -> (gray, meta)，
        meta = {"sat_ratio": 原始数据中 >= sat_level*raw_max 的像素占比,
                "raw_max": 原始数据最大值, "raw_min": 原始数据最小值,
                "p01": p0.1, "p999": p99.9}
    """
    ext = os.path.splitext(path)[1].lower()
    data = None

    if ext in (".fits", ".fit", ".fts"):
        # v1.8：快速路径（自解析头 + numpy.fromfile），异常自动回退 astropy
        data = read_fits_array(path)

    elif ext in (".cr2", ".nef", ".arw", ".raf", ".dng", ".orf", ".rw2"):
        try:
            import rawpy
        except ImportError:
            raise RuntimeError("读取 RAW 需要安装 rawpy：pip install rawpy")
        with rawpy.imread(path) as raw:
            rgb = raw.postprocess(use_camera_wb=True, no_auto_bright=True)
        data = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY).astype(np.float64)

    else:
        img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
        if img is None:
            return None
        if img.ndim == 3:
            img = cv2.cvtColor(img, cv2.COLOR_BGR2GRAY)
        data = img.astype(np.float64)

    if data is None:
        return None

    # 3 通道（RGB）数据兼容：Seestar 彩色堆叠图按 (3, H, W) 保存
    # 取通道最大值合成亮度，避免暗弱轨迹/星点信号被通道均值稀释
    if data.ndim == 3:
        if data.shape[0] in (3, 4) and data.shape[0] < min(data.shape[1], data.shape[2]):
            planes = data[:3]                                  # (3, H, W)
        elif data.shape[-1] in (3, 4):
            planes = np.moveaxis(data[..., :3], -1, 0)          # (H, W, 3) -> (3, H, W)
        else:
            planes = data.reshape(-1, data.shape[-2], data.shape[-1])[:3]
        data = np.max(planes, axis=0)

    raw_max = float(np.max(data))
    raw_min = float(np.min(data))
    # 饱和占比在原始数据上计算（归一化后的百分位空间无法表达绝对饱和）
    if raw_max > raw_min:
        sat_ratio = float(np.mean(data >= raw_max * sat_level))
    else:
        sat_ratio = 0.0

    # 百分位拉伸归一化到 0~1（鲁棒于饱和像素）
    lo = float(np.percentile(data, 0.1))
    hi = float(np.percentile(data, 99.9))
    if hi <= lo:
        return None
    raw_gray = data.astype(np.float32)   # 归一化前原始灰度（ADU），供差分通道使用
    data = np.clip((data - lo) / (hi - lo), 0.0, 1.0)
    gray = data.astype(np.float32)
    meta = {"sat_ratio": sat_ratio, "raw_max": raw_max, "raw_min": raw_min,
            "p01": lo, "p999": hi}
    if return_raw and return_meta:
        return gray, meta, raw_gray
    if return_raw:
        return gray, raw_gray
    if return_meta:
        return gray, meta
    return gray


# --------------------------------------------------------------------------- #
# 星点检测
# --------------------------------------------------------------------------- #

def detect_stars(sub, params, sat_line=None, raw=None):
    """从扣除背景后的图像中检测星点。

    阈值采用天文图像处理标准做法：基于 MAD 噪声估计的 sigma 倍数，
    避免饱和热像素 / 亮星把最大亮度拉高导致阈值失真。

    参数：
        sat_line: 原始 ADU 的饱和线（raw_max × sat_level），可为 None。
        raw: 未拉伸的原始亮度图（ADU，与 sub 同尺寸），可为 None。
            两者都给定时，每颗星额外带 `sat` 字段 = **该星 bbox 内是否
            存在原始亮度达到饱和线的像素**。这是唯一物理上正确的饱和
            口径 —— `sub` 已被拉伸进 0~1，拿它跟 sat_level（原始 ADU
            比例）比会把 p90 附近的亮星全部误判成饱和（实测一张 2768
            星的图，误判 511 颗、真饱和仅 6 颗）。

    返回列表，每项：
        cx, cy   中心坐标
        peak     峰值强度
        fwhm     等效半高全宽（像素，按 FWHM 区域等效圆直径估算）
        area     像素面积
        aspect   形状比=长轴/短轴（1=正圆；>1拉长，越大拉线越明显）
        bbox     (x, y, w, h)
        sat      是否真饱和（仅 sat_line 与 raw 都给定时存在）
    """
    # 噪声水平（MAD 鲁棒估计，除以 0.6745 还原为标准差）
    med = float(np.median(sub))
    mad = float(np.median(np.abs(sub - med)))
    noise = mad / 0.6745 if mad > 0 else 1e-6
    thr = max(noise * params["star_sigma"],
              float(np.percentile(sub, params["star_percentile"])))
    _, mask = cv2.threshold(sub.astype(np.float32), thr, 1.0, cv2.THRESH_BINARY)
    mask = mask.astype(np.uint8)

    # 形态学开运算去掉孤立噪点
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3))
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel)

    n, labels, stats, centroids = cv2.connectedComponentsWithStats(mask)
    stars = []
    for i in range(1, n):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < params["min_star_area"] or area > params["max_star_area"]:
            continue
        x = int(stats[i, cv2.CC_STAT_LEFT])
        y = int(stats[i, cv2.CC_STAT_TOP])
        w = int(stats[i, cv2.CC_STAT_WIDTH])
        h = int(stats[i, cv2.CC_STAT_HEIGHT])

        comp = sub[y:y + h, x:x + w].copy()
        comp[labels[y:y + h, x:x + w] != i] = 0.0
        peak = float(comp.max())
        if peak <= 0:
            continue

        # FWHM：统计强度大于峰值一半的像素数，按等效圆直径估算
        half_mask = comp > (peak * 0.5)
        n_half = int(half_mask.sum())
        fwhm = 2.0 * math.sqrt(n_half / math.pi) if n_half > 0 else 1.0

        # 长短轴比（强度加权二阶矩，对拉线敏感且抗离散噪声；仅用 bbox 局部掩膜计算）
        local_mask = labels[y:y + h, x:x + w] == i
        aspect = star_aspect_intensity(comp)
        # 峰数：区分真实拉线（1 条亮脊）与密近双星/粘连（>=2 个亮斑）
        n_peaks = count_peaks(comp, peak)
        # 沿长轴的亮度剖面峰数：二维局部极大在亮星上被噪声起伏污染
        # （实测 40x45 的亮星数出 32~50 个"峰"），改用一维剖面后稳定为 1
        # （真拖尾）或 >=2（真双星）。
        ridge = ridge_peaks(comp)

        stars.append({
            "cx": float(centroids[i][0]),
            "cy": float(centroids[i][1]),
            "peak": peak,
            "fwhm": fwhm,
            "area": area,
            "aspect": aspect,
            "n_peaks": n_peaks,
            "ridge": ridge,
            "bbox": (x, y, w, h),
        })
        if sat_line is not None and raw is not None:
            frac = _bbox_sat_frac(raw, (x, y, w, h), sat_line)
            stars[-1]["sat_frac"] = frac
            stars[-1]["sat"] = frac >= SAT_STAR_FRAC
    return stars


# 星点"算不算被饱和毁掉"的门槛：bbox 内达到饱和线的像素占比。
# 为什么不能是"有一颗像素过线就算"：亮星核心打满 16bit 极常见，但只占
# bbox 的千分之几（实测 6 颗 40x45 的拖尾大星占 0.1%~0.4%），拖尾晕的形状
# 完全可测，整颗跳过等于把最该看的星全放过。取 5%：真被饱和毁掉的星
# （核心大面积死白）通常在 10% 以上，这里有十倍余量。
SAT_STAR_FRAC = 0.05

# 「大星」的面积下限（像素）。面积 ≥ 它才算大星，用更敏感的形状比门槛
# （big_elongated_ratio）判拉线。本机实测（2160×3840、FWHM 3~5px）：
# 正常星面积 10~60，面积 100 约当 FWHM 11px，已是肉眼一眼看出的"大星"。
BIG_STAR_AREA = 100


def _bbox_sat_frac(raw, bbox, sat_line):
    """bbox 内达到饱和线的像素占比（0~1；拿不到原始数据时返回 0.0）。"""
    try:
        x, y, w, h = bbox
        if w <= 0 or h <= 0 or sat_line is None or raw is None:
            return 0.0
        roi = raw[y:y + h, x:x + w]
        if roi.size == 0:
            return 0.0
        return float((roi >= sat_line).mean())
    except Exception:
        return 0.0


def star_aspect(mask):
    """用图像二阶矩计算连通域长短轴比（>=1）。"""
    m = cv2.moments(mask.astype(np.uint8))
    mu20, mu02, mu11 = m["mu20"], m["mu02"], m["mu11"]
    if mu20 + mu02 < 1e-9:
        return 1.0
    # 协方差矩阵特征值 -> 长短轴
    cov = np.array([[mu20, mu11], [mu11, mu02]])
    try:
        eig = np.linalg.eigvalsh(cov)
        major = math.sqrt(max(eig[1], 1e-9))
        minor = math.sqrt(max(eig[0], 1e-9))
    except Exception:
        return 1.0
    if minor <= 1e-9:
        return 1.0
    return major / minor


def star_aspect_intensity(comp):
    """强度加权二阶矩长短轴比（>=1）。

    相比二值掩膜矩（star_aspect），用像素强度加权更能反映真实 PSF 形状，
    对小面积星点的离散化噪声明显更稳，避免 10~30px 小星点被误判为拉线。
    """
    c = comp.astype(np.float64)
    total = float(c.sum())
    if total <= 1e-9:
        return 1.0
    ys, xs = np.mgrid[0:c.shape[0], 0:c.shape[1]]
    cx = float((c * xs).sum() / total)
    cy = float((c * ys).sum() / total)
    mu20 = float((c * (xs - cx) ** 2).sum() / total)
    mu02 = float((c * (ys - cy) ** 2).sum() / total)
    mu11 = float((c * (xs - cx) * (ys - cy)).sum() / total)
    cov = np.array([[mu20, mu11], [mu11, mu02]])
    try:
        eig = np.linalg.eigvalsh(cov)
        major = math.sqrt(max(eig[1], 1e-12))
        minor = math.sqrt(max(eig[0], 1e-12))
    except Exception:
        return 1.0
    if minor <= 1e-12:
        return 1.0
    return major / minor


def count_peaks(comp, peak, frac=0.25):
    """统计 bbox 区域内显著亮度峰的数量。

    用于区分真正的星点拉线（沿长轴一条连续亮脊，峰数=1）
    与密近双星 / 粘连星点（两个或更多分离亮斑，峰数>=2，易被误判为拉线）。

    v2.11.1：数峰前先做一次小核高斯平滑。亮星的噪声平台上遍布伪局部极大，
    不平滑时 40x45 的亮星能数出 32~50 个"峰"（实测），峰数判据随之完全失效；
    平滑（sigma=1.2）后降到 1~2 个。
    """
    if comp.size == 0 or peak <= 0:
        return 1
    comp = cv2.GaussianBlur(comp.astype(np.float32), (5, 5), 1.2)
    peak = float(comp.max())
    thr = peak * frac
    k = np.ones((3, 3), np.uint8)
    dilated = cv2.dilate(comp, k)
    peaks = ((comp >= dilated) & (comp >= thr)).astype(np.uint8)
    n, _ = cv2.connectedComponents(peaks, connectivity=8)
    return max(1, n - 1)


def ridge_peaks(comp, frac=0.5):
    """沿长轴把亮度投影成一维剖面，数显著峰的数量（>=1）。

    为什么不用二维局部极大：亮星区域的噪声平台上伪峰遍布（见 count_peaks），
    而一维剖面把整颗星压成"沿拖尾方向的一条亮度曲线"后，信号集中、噪声平均掉：
    实测同批大星，二维数峰 32~50 个，剖面稳定为 1（真拖尾）或 >=2（真双星）。

    判据：剖面上 >= frac x 峰值 的连续段数。拉线 = 单段；双星 = 两段。
    """
    c = comp.astype(np.float64)
    total = float(c.sum())
    if total <= 1e-9 or c.size == 0:
        return 1
    ys, xs = np.mgrid[0:c.shape[0], 0:c.shape[1]]
    cx = float((c * xs).sum() / total)
    cy = float((c * ys).sum() / total)
    mu20 = float((c * (xs - cx) ** 2).sum() / total)
    mu02 = float((c * (ys - cy) ** 2).sum() / total)
    mu11 = float((c * (xs - cx) * (ys - cy)).sum() / total)
    # 二阶矩主轴角：把 x/y 旋到"沿长轴 / 沿短轴"两个方向
    ang = 0.5 * math.atan2(2.0 * mu11, mu20 - mu02)
    proj = (xs - cx) * math.cos(ang) + (ys - cy) * math.sin(ang)
    span = float(proj.max() - proj.min())
    if span <= 1e-9:
        return 1
    nb = int(min(256, max(16, span)))
    idx = np.clip(((proj - proj.min()) / span * (nb - 1)).astype(int), 0, nb - 1)
    curve = np.bincount(idx.ravel(), weights=c.ravel(), minlength=nb)
    cmax = float(curve.max())
    if cmax <= 0:
        return 1
    hi = curve >= cmax * frac
    return int(max(1, np.count_nonzero(hi[1:] & ~hi[:-1]) + (1 if hi[0] else 0)))


def _is_elongated(star, params):
    """判定单个星点是否为拉线（仅识别，不构成帧级好坏判定）。

    规则：
    1. 真饱和星不判拉线（饱和溢出/衍射伪影会干扰形状估计）。判"饱和"只看
       **原始 ADU 是否达到饱和线**（star["sat"]）——绝不能拿拉伸后的
       peak（0~1）去比 sat_level：实测一张 2768 星的图，p90 附近 18.5% 的
       亮星被误判成饱和（511 颗），真饱和只有 6 颗，面积最大的 15 颗星里
       13 颗被白跳过。拿不到原始数据（无 sat 字段）时退回旧口径。
    2. 小星点（面积 < 10）使用更敏感的 small_elongated_ratio（默认 1.6），
       小星点的短拖线/抖动拉长通常较短、形状比不会很高，需单独放宽
    3. 面积 >= 10 的可靠星点使用 elongated_ratio
    3b. 大星（面积 >= BIG_STAR_AREA=100）使用 big_elongated_ratio（默认 1.8）：
       大星的大而圆的光晕会把拖尾稀释，形状比随面积系统性下降（实测同一批
       星，565px 时 2.56、443px 时 1.57），沿用 2.2 会让中等偏大的拖尾星漏判
    4. 沿长轴的亮度剖面只有 1 个峰：单条连续亮脊，视为拉线
    5. 剖面多峰（真双星/粘连）但 bbox 明显细长（min/max < 0.7）：拉线亮度
       沿长轴波动导致脊线断裂成多段，仍视为拉线（密近双星/粘连通常 bbox
       接近方形）
    6. 剖面多峰且 bbox 接近方形：双星 / 星点粘连，排除
    """
    if star.get("sat") is True:
        return False
    sat_level = params.get("sat_level", 0.95)
    # 无原始数据时的旧口径（peak 已被拉伸进 0~1，与 sat_level 不同尺度，
    # 只会误杀不会漏放：过亮的星一律不判）
    if "sat" not in star and star.get("peak", 0) >= sat_level * 0.97:
        return False
    area = star.get("area", 0)
    if area < params.get("min_star_area", 6):
        return False
    ratio = star.get("aspect", 1.0)
    # 形状比门槛按**星点大小**分三档：大星的圆形光晕会把拖尾稀释——实测同一批
    # 星，面积 565 的形状比 2.56、面积 443 只剩 1.57，同一个 2.2 去量大星天然
    # 吃亏（用户 2026-10-30：「稍微大一点的星点检测不出来」，指的正是这一档）。
    # 分档口径与「小星 1.6 / 普通 2.2」同一套。
    if area < 10:
        thr = params.get("small_elongated_ratio", 1.6)
    elif area >= BIG_STAR_AREA:
        thr = params.get("big_elongated_ratio", 1.8)
    else:
        thr = params.get("elongated_ratio", 2.2)
    if ratio < thr:
        return False
    # 峰数：优先用沿长轴剖面（对大小星都稳）；老字段 n_peaks 保留作参考
    n_peaks = star.get("ridge", star.get("n_peaks", 1))
    if n_peaks <= 1:
        return True
    x, y, w, h = star.get("bbox", (0, 0, 1, 1))
    if max(w, h) <= 0:
        return False
    bbox_ratio = min(w, h) / float(max(w, h))
    return bbox_ratio < 0.7


def count_ghost_pairs(stars, params):
    """帧级「星点重影」判据：用星点位置图的互相关找"一致偏移"副本。

    重影（光学鬼影 / 重复曝光 / 对齐错位）让每颗星多出一个**整体平移**出来的
    拷贝——把所有星点的坐标当一张图，把这张图平移"重影偏移向量"后，会和原图
    几乎完全重合（每颗星对上自己的拷贝）。因此星点位置图的**自相关**会在该
    偏移处出现一个很强的偏心峰；正常帧没有这种全局平移对称性，偏心峰很弱。

    这比"数近距离孪生星"稳得多：密集星场里真星往往比重影离得更近，"最近孪生"
    会被真星抢走、完全数不到重影；而互相关看的是**全局**平移对齐，与星场疏密
    无关，偏移大（分离可见）还是小（紧挨）都能抓住（仅极紧 <~8px 的合并型受
    中心遮罩限制）。

    返回 (重影星数, 总星数)；重影星数 ≈ 最强偏心自相关峰 / 自相关中心峰 的
    归一化高度 × 总星数（该高度即被对齐的星占比）。
    """
    n = len(stars)
    if n < 4:
        return 0, n
    xs = np.array([s["cx"] for s in stars], dtype=float)
    ys = np.array([s["cy"] for s in stars], dtype=float)
    w = int(round(xs.max())) + 2
    h = int(round(ys.max())) + 2
    if w < 4 or h < 4:
        return 0, n
    binp = 4  # 位置图分箱（像素/格）
    bw = max(1, w // binp)
    bh = max(1, h // binp)
    M = np.zeros((bh, bw), dtype=np.float32)
    bx = (xs / binp).astype(int).clip(0, bw - 1)
    by = (ys / binp).astype(int).clip(0, bh - 1)
    np.add.at(M, (by, bx), 1.0)

    F = np.fft.fft2(M)
    acf = np.fft.ifft2(F * np.conj(F)).real
    acf = np.fft.fftshift(acf)
    ch, cw = acf.shape
    cyc, cxc = ch // 2, cw // 2
    center = float(acf[cyc, cxc])
    if center <= 0:
        return 0, n

    # 遮掉中心区（重影偏移至少数格；极紧的合并型重影不在此判据范围）
    mind = 2  # 2 格 = 8px
    m = acf.copy()
    y0, y1 = max(0, cyc - mind), min(ch, cyc + mind + 1)
    x0, x1 = max(0, cxc - mind), min(cw, cxc + mind + 1)
    m[y0:y1, x0:x1] = -1.0
    peak_y, peak_x = np.unravel_index(int(np.argmax(m)), m.shape)
    peak = float(m[peak_y, peak_x])
    norm = peak / center
    ddx = (peak_x - cxc) * binp
    ddy = (peak_y - cyc) * binp
    off_px = math.hypot(ddx, ddy)
    # 偏移必须合理：至少 6px、不超过半幅（避免把整图结构当重影）
    if norm <= 0 or off_px < 6.0 or off_px > min(w, h) * 0.5:
        return 0, n
    ghost_frac = min(1.0, norm)
    return int(round(ghost_frac * n)), n


# --------------------------------------------------------------------------- #
# 轨迹线检测（卫星 / 流星 / 飞机）
# --------------------------------------------------------------------------- #

def _trail_pos_ratio(z, x1, y1, x2, y2):
    """沿线（高通图 z）取值 >0 的占比，用于衡量弱亮线的连续性。"""
    n = max(int(math.hypot(x2 - x1, y2 - y1)), 2)
    xs = np.linspace(x1, x2, n)
    ys = np.linspace(y1, y2, n)
    xi = np.clip(np.rint(xs).astype(np.int32), 0, z.shape[1] - 1)
    yi = np.clip(np.rint(ys).astype(np.int32), 0, z.shape[0] - 1)
    return float((z[yi, xi] > 0).mean())


def _trail_line_stats(z, x1, y1, x2, y2, sigma):
    """沿线显著性统计（v2.0 判定依据）。

    返回 (沿线均值/σ, 沿线 z>0.5σ 像素占比)：
      - 噪声长直线期望：占比约 0.31（z>0.5σ 属正态尾部），实测 <=0.36，
        沿线均值 <=1.04σ；
      - 真实卫星/流星线实测：占比 0.68~0.80，沿线均值 1.69~2.59σ。
    相比 v1.x 的「沿线 z>0 占比」（噪声期望即 0.43~0.50，无区分度）分离清晰。
    """
    n = max(int(math.hypot(x2 - x1, y2 - y1)), 2)
    xs = np.linspace(x1, x2, n)
    ys = np.linspace(y1, y2, n)
    xi = np.clip(np.rint(xs).astype(np.int32), 0, z.shape[1] - 1)
    yi = np.clip(np.rint(ys).astype(np.int32), 0, z.shape[0] - 1)
    vz = z[yi, xi]
    mean_sigma = float(vz.mean() / sigma) if sigma > 0 else 0.0
    frac = float((vz > 0.5 * sigma).mean())
    return mean_sigma, frac


def _trail_highpass(g2):
    """三次 box 平滑近似高斯高通（sigma~40），压低低频背景梯度。"""
    b = cv2.blur(g2, (41, 41))
    b = cv2.blur(b, (41, 41))
    b = cv2.blur(b, (41, 41))
    return g2.astype(np.float32) - b.astype(np.float32)


def detect_trails(gray, bg, stars, params):
    """检测亮轨迹（卫星 / 流星）。

    v1.3 保守档：整条判定链替换为 高通 + 低阈值选点 + 长线 Hough + 沿线占比。
    v2.0：末段判据由「沿线 z>0 占比」更换为「沿线显著性双门槛」
         （沿线 z>0.5σ 像素占比 + 沿线均值/σ），检测链条其余环节不变。

    历史问题：原链条要求轨迹像素亮于噪声 5 倍（trail_noise_sigma=5.0）才会被
    选成亮点，贯穿全图的暗弱轨迹线上没有一个像素够格，亮点集合为空、共线判定
    无从做起，导致这类弱亮线必然漏检；且星点掩膜会连同穿亮星的轨迹一并吞掉。

    链条：
      1) 2x 降采样（INTER_AREA）压读出噪声，同时大幅降耗时；
      2) 高通：三次 box 平滑近似高斯 sigma~40，取代低频背景差分；
      3) 选点阈值 = MAD 噪声 x trail_pix_sigma（默认 2.5，原 5.0），不做星点掩膜；
      4) HoughLinesP 多档投票门槛合并：minLineLength = 对角线 x trail_min_line_frac
         （默认 0.35），maxLineGap = trail_max_gap（默认 60）；以 trail_votes
         （默认 100）派生 {0.5x, 0.67x, 1x} 三档 threshold 各跑一次再合并候选线段
         （HoughLinesP 输出对 threshold 非单调，单一阈值会让弱线时隐时现）；
      5) 判定（v2.0）：沿线显著性双门槛——沿线 z>0.5σ 像素占比 >=
         trail_sig_frac（默认 0.50）且 沿线均值/σ >= trail_sig_mean（默认 1.2）。
         原「沿线 z>0 占比 >= 0.45」对噪声无区分度，已弃用。
    """
    result = {"satellite": False, "airplane": False,
              "angle": 0.0, "length": 0.0, "pos": 0.0,
              "sig_frac": 0.0, "sig_mean": 0.0}
    if gray is None:
        return result

    ds = max(int(params.get("trail_downsample", 2)), 1)
    h0, w0 = gray.shape
    if ds > 1:
        g2 = cv2.resize(gray.astype(np.float32),
                        (max(w0 // ds, 8), max(h0 // ds, 8)),
                        interpolation=cv2.INTER_AREA)
    else:
        g2 = gray.astype(np.float32)

    z = _trail_highpass(g2)

    med = float(np.median(z))
    mad = float(np.median(np.abs(z - med)))
    sigma = mad / 0.6745 if mad > 0 else 1e-6
    thr = float(params.get("trail_pix_sigma", 2.5)) * sigma
    m = ((z > thr).astype(np.uint8)) * 255

    hh, ww = z.shape
    diag = math.hypot(hh, ww)
    min_len = max(8, int(diag * float(params.get("trail_min_line_frac", 0.35))))
    max_gap = int(params.get("trail_max_gap", 60))
    vote_base = int(params.get("trail_votes", 100))
    # HoughLinesP 的输出对 threshold 非单调：同一弱卫星线在不同 threshold 下时隐
    # 时现（实测 204208 帧的线在 50/65/70/80/85/100 出现、在 40/60/75/90/110 消失），
    # 故以主门槛 trail_votes 派生 0.5x / 0.67x / 1.0x 三档阈值，各跑一次后合并候选。
    vote_list = sorted({max(8, int(round(vote_base * f))) for f in (0.5, 0.67, 1.0)})
    cand = []
    for v in vote_list:
        res = cv2.HoughLinesP(m, 1, np.pi / 360, threshold=v,
                              minLineLength=min_len, maxLineGap=max_gap)
        if res is not None and len(res):
            cand.append(np.asarray(res).reshape(-1, 4))
    if not cand:
        return result
    lines = np.vstack(cand)

    # v2.0 判定：沿线显著性双门槛。原「沿线 z>0 占比 >= 0.45」无区分度——
    # 噪声长直线该占比期望即 0.43~0.50（实测纯噪声长线 28.5% 过门槛），
    # 某 103 帧目录因此误报 37 帧、占 36%。改为按沿线显著性取最优线：
    # 沿线 z>0.5σ 像素占比 与 沿线均值/σ 均需过门槛。
    sig_frac_thr = float(params.get("trail_sig_frac", 0.50))
    sig_mean_thr = float(params.get("trail_sig_mean", 1.2))
    best = None
    for l in np.asarray(lines).reshape(-1, 4):
        x1, y1, x2, y2 = [int(v) for v in l]
        mean_sig, frac_sig = _trail_line_stats(z, x1, y1, x2, y2, sigma)
        if best is None or (frac_sig, mean_sig) > (best[0], best[1]):
            best = (frac_sig, mean_sig, math.hypot(x2 - x1, y2 - y1),
                    math.degrees(math.atan2(y2 - y1, x2 - x1)) % 180.0,
                    x1, y1, x2, y2)
    if best is not None and best[0] >= sig_frac_thr and best[1] >= sig_mean_thr:
        result["satellite"] = True
        result["sig_frac"] = round(best[0], 4)
        result["sig_mean"] = round(best[1], 3)
        result["pos"] = round(_trail_pos_ratio(z, best[4], best[5],
                                               best[6], best[7]), 4)
        result["length"] = int(round(best[2] * ds))
        result["angle"] = round(best[3], 1)
    return result


# --------------------------------------------------------------------------- #
# 单帧分析
# --------------------------------------------------------------------------- #

def _bg_uniformity(raw, meta, grid=5):
    """在**未拉伸**的原始亮度上估「水位 / 坡度 / 方向性」（v3.1.25）。

    水位  = 5×5 网格块背景中位数的中位数（ADU）—— 整幅被照亮了多少
    坡度  = 这些块中位数的「最大 − 最小」（ADU）—— 背景平不平（不分方向）
    方向性 = 把 25 个块拟合成一块倾斜平面后的残差 RMS ÷ 坡度
             （小 = 规整单向倾斜；大 = 平面解释不了的驳杂分布，如多区域光害）

    为什么不用拉伸后的图：筛选在算任何指标前会先把整帧拉进 0~1，整幅一起变亮时
    拉伸上下限跟着变亮、拉完就回原位 —— **水位差异正好被抵消**（实测月亮夜实际亮
    35%~61%，拉伸后的 sky_bg 却只在 0.298~0.304 之间晃，甚至判 OK）。所以这三项
    一律在原始图上算，三者同域、可横向比大小。

    实现沿用引擎同款背景估计（4 倍降采样 + 31 像素中值滤波，等效约 124 px 尺度），
    在降采样小图上取块中位数，最后按拉伸系数反换算回 ADU —— 不额外读图、不多跑
    全尺寸滤波，代价接近零。

    返回 (water, grad, lin)；数据不足时一律回 (0.0, 0.0, 0.0)。
    """
    if raw is None:
        return (0.0, 0.0, 0.0)
    lo, hi = float(meta.get("p01", 0.0)), float(meta.get("p999", 0.0))
    if not (hi > lo):
        return (0.0, 0.0, 0.0)
    h, w = raw.shape
    u8 = np.clip((raw - lo) / (hi - lo) * 255.0, 0, 255).astype(np.uint8)
    scale = 4
    sw, sh = max(2, w // scale), max(2, h // scale)
    small = cv2.resize(u8, (sw, sh), interpolation=cv2.INTER_AREA)
    small_bg = cv2.medianBlur(small, 31)
    vals = []
    for gy in range(grid):
        y0 = int(round(gy * sh / grid))
        y1 = int(round((gy + 1) * sh / grid))
        for gx in range(grid):
            x0 = int(round(gx * sw / grid))
            x1 = int(round((gx + 1) * sw / grid))
            blk = small_bg[y0:y1, x0:x1]
            if blk.size:
                vals.append(float(np.median(blk)))
    if len(vals) != grid * grid:
        return (0.0, 0.0, 0.0)
    adu = np.asarray(vals, dtype=np.float64) / 255.0 * (hi - lo) + lo
    water = float(np.median(adu))
    grad = float(adu.max() - adu.min())
    lin = 0.0
    if grad > 1e-9:
        xs = np.tile((np.arange(grid) + 0.5) / grid, grid)
        ys = np.repeat((np.arange(grid) + 0.5) / grid, grid)
        A = np.column_stack([np.ones_like(xs), xs, ys])
        coef = np.linalg.lstsq(A, adu, rcond=None)[0]
        resid = adu - (A @ coef)
        lin = float(np.sqrt(np.mean(resid ** 2)) / grad)
    return (round(water, 1), round(grad, 1), round(lin, 4))


def analyze_image(path, params):
    """分析单张图像，返回指标 dict；读取失败返回 None。"""
    loaded = load_image(path, sat_level=params["sat_level"], return_meta=True,
                        return_raw=True)
    if loaded is None:
        return None
    gray, meta, raw_gray = loaded
    if gray is None:
        return None
    h, w = gray.shape
    diag = math.hypot(h, w)

    # 背景估计（下采样 4 倍做中值滤波，再放大回原尺寸；显著提速且等效大核平滑）
    gray_u8 = np.clip(gray * 255.0, 0, 255).astype(np.uint8)
    scale = 4
    sw, sh = max(2, w // scale), max(2, h // scale)
    small = cv2.resize(gray_u8, (sw, sh), interpolation=cv2.INTER_AREA)
    small_bg = cv2.medianBlur(small, 31)
    bg_u8 = cv2.resize(small_bg, (w, h), interpolation=cv2.INTER_LINEAR)
    bg = bg_u8.astype(np.float32) / 255.0
    sub = gray - bg

    # v3.1.25：背景光害三指标 —— 一律在**未拉伸**的原始亮度上算（见 _bg_uniformity
    # 的说明：拉伸会把「整幅一起变亮」抵消掉）。此处只用已有数据，不额外读图。
    sky_adu, sky_grad, sky_lin = _bg_uniformity(raw_gray, meta)

    # 1) 过曝检测：饱和像素占比（在 load_image 中基于原始数据计算）
    sat_ratio = meta["sat_ratio"]

    # 2) 星点检测与统计
    #    sat_line 用**原始 ADU** 口径（raw_max × sat_level）：sub 已拉伸进
    #    0~1，拿它比 sat_level 会把 p90 附近的亮星全误判成饱和。
    sat_line = float(meta.get("raw_max", 0.0)) * float(params["sat_level"]) \
        if meta.get("raw_max") else None
    stars = detect_stars(sub, params, sat_line=sat_line, raw=raw_gray)
    n_stars = len(stars)
    fwhms = [s["fwhm"] for s in stars]
    mean_fwhm = float(np.mean(fwhms)) if fwhms else 0.0
    median_fwhm = float(np.median(fwhms)) if fwhms else 0.0
    # v2.12.0：**亮星口径**的星点大小 —— 取最亮 N 颗的 FWHM 中位。
    # 为什么要有它：全帧平均/中位都被「这一帧检出了哪些星」带偏 —— 检出阈值是
    # 全帧第 `star_percentile` 百分位（相对值），背景噪声一高阈值就抬高，暗弱小星
    # 先被滤掉，剩下的偏亮偏大，平均值自然虚高。实测 12 帧两台设备：平均 FWHM
    # 与噪声的相关系数 +0.87、中位 +0.89，而「最亮 200 颗中位」只有 −0.50；
    # 且按同亮度比，两台设备的星点其实一样大（3.7~4.7）。所以跨帧可比的是这个。
    top_n = int(params.get("fwhm_top_n", 200) or 200)
    fwhm_top, fwhm_top_n = 0.0, 0
    if fwhms:
        _order = np.argsort([s["peak"] for s in stars])[::-1][:max(1, top_n)]
        _picked = [fwhms[int(i)] for i in _order]
        fwhm_top = float(np.median(_picked))
        fwhm_top_n = len(_picked)
    elongated = [s for s in stars if _is_elongated(s, params)]
    n_elongated = len(elongated)
    # 星点重影：近距离孪生星占比（整幅星点被复制时显著抬高）
    n_ghost, _ = count_ghost_pairs(stars, params)
    ghost_ratio = (n_ghost / n_stars) if n_stars else 0.0
    # 星点饱和数：同样只看原始 ADU 是否达到饱和线（旧口径用拉伸后的 peak
    # 比 sat_level，实测整幅显示 0，实际有 6 颗）
    if any("sat_frac" in s for s in stars):
        n_sat_stars = sum(1 for s in stars if (s.get("sat_frac") or 0.0) > 0.0)
    else:
        n_sat_stars = sum(1 for s in stars if s["peak"] >= params["sat_level"])

    # 3) 轨迹线检测（单帧阈值通道）
    #    开关关闭时连检测计算一起跳过（省时；表格/CSV 中轨迹列显示 "-"）
    enable_trail = bool(params.get("enable_trail", True))
    if enable_trail:
        trail = detect_trails(gray, bg, stars, params)
    else:
        trail = {"satellite": False, "airplane": False,
                 "angle": 0.0, "length": 0.0, "pos": 0.0}
    trail.setdefault("angle", 0.0)
    trail.setdefault("length", 0.0)
    trail.setdefault("pos", 0.0)

    # 4) 背景天光
    sky_bg = float(np.mean(bg))

    # 5) 判定结果：任一异常指标判 BAD，全部通过判 OK（可在 GUI 中双击手动修改）
    notes = []
    if params.get("enable_min_stars", True) and n_stars < params["min_stars"]:
        notes.append("星点数量偏少(可能对焦失败/云/雾): %d 个" % n_stars)
    if (params.get("enable_fwhm_min", True)
            and n_stars > 0 and mean_fwhm < params["fwhm_min"]):
        notes.append("星点偏小(欠采样): FWHM=%.2f px" % mean_fwhm)
    if (params.get("enable_fwhm_max", True)
            and n_stars > 0 and mean_fwhm > params["fwhm_max"]):
        notes.append("星点偏大(脱焦/风): FWHM=%.2f px" % mean_fwhm)
    if params.get("enable_sat", True) and sat_ratio > params["max_sat_ratio"]:
        notes.append("过曝: 饱和像素占比 %.4f%%" % (sat_ratio * 100.0))
    if (params.get("enable_elong", True)
            and n_stars > 0
            and n_elongated / n_stars > params["max_elongated_ratio"]):
        notes.append("星点拉线占比偏高: %d/%d (%.1f%%)" % (
            n_elongated, n_stars, n_elongated * 100.0 / n_stars))
    if (params.get("enable_ghost", True)
            and n_stars > 0
            and ghost_ratio > params.get("max_ghost_ratio", 0.12)):
        notes.append("星点重影占比偏高: %d/%d (%.1f%%)" % (
            n_ghost, n_stars, ghost_ratio * 100.0))
    # v2.14.0：亮星 FWHM 的**绝对上限**（用户 2026-10-31 最终口径）。
    # 为什么用绝对线而不是「比本组中位大多少」：
    #   中位由多数帧决定 —— 一组里多数是烂帧时，中位就跟着烂，
    #   烂帧全是 1.0 倍「不算差」全放过去，好帧反被牵连（用户原话：
    #   「差的帧不应该去影响好的帧，差的就应该是差的」）。
    # 绝对线是**逐帧**判，跟组里有多少烂帧、别的夜晚多糊完全无关，
    # 跨晚互不牵连 —— 各晚都用同一条线，各晚的水平差异自然被容纳。
    # ⚠️ 绝对像素与**像元尺度**绑定（换设备/换像元要重标这条线）。
    if (params.get("enable_fwhm_top_abs", True)
            and fwhm_top > 0
            and fwhm_top > float(params.get("fwhm_top_abs", 6.0))):
        notes.append("星点偏大(脱焦/风): 最亮 %d 颗中位 FWHM=%.2f px"
                     "（绝对上限 %.2f px）"
                     % (fwhm_top_n, fwhm_top, float(params.get("fwhm_top_abs", 6.0))))
    trail_info = ""
    if enable_trail and (trail["satellite"] or trail["airplane"]):
        kinds = []
        if trail["satellite"]:
            kinds.append("卫星/流星轨迹")
        if trail["airplane"]:
            kinds.append("飞机线(点状轨迹)")
        if trail["length"] > 0:
            trail_info = ("%s [单帧阈值] 角度%.1f° 长度%dpx 沿线显著占比%.2f"
                          " 沿线均值%.2fσ") % (
                "+".join(kinds), trail["angle"],
                int(round(trail["length"])), trail.get("sig_frac", 0.0),
                trail.get("sig_mean", 0.0))
        else:
            trail_info = "%s [单帧阈值]" % "+".join(kinds)
        notes.append("检测到" + "+".join(kinds))
    if params.get("enable_sky", True) and sky_bg > params["max_sky_bg"]:
        notes.append("背景天光偏高(光害/月光): %.3f" % sky_bg)

    return {
        "file": os.path.basename(path),
        "path": os.path.abspath(path),
        "n_stars": n_stars,
        "mean_fwhm": round(mean_fwhm, 2),
        "median_fwhm": round(median_fwhm, 2),
        # v2.12.0：最亮 N 颗的 FWHM 中位（跨帧可比的星点大小口径）
        "fwhm_top": round(fwhm_top, 2),
        "fwhm_top_n": fwhm_top_n,
        "sat_ratio": round(sat_ratio, 6),
        "n_sat_stars": n_sat_stars,
        "n_elongated": n_elongated,
        "n_ghost": n_ghost,
        "ghost_ratio": round(ghost_ratio, 4),
        "satellite": trail["satellite"],
        "airplane": trail["airplane"],
        "trail_info": trail_info,
        "sky_bg": round(sky_bg, 4),
        "sky_adu": sky_adu, "sky_grad": sky_grad, "sky_lin": sky_lin,
        "trail_on": enable_trail,
        "verdict": "BAD" if notes else "OK",
        "issues": "; ".join(notes),
        # v3.1.25：老判据的逐条结论存档 —— 水位 / 坡度 / 方向性要等**全体帧跑完**
        # 才能判（门槛 = 本批中位数 × 倍数），届时由 apply_relative_verdicts() 在
        # 这份存档上追加新判据，而不是把逐帧算出来的结论推翻重算。
        "_base_issues": list(notes),
    }


# --------------------------------------------------------------------------- #
# 文件收集
# --------------------------------------------------------------------------- #

SUPPORTED_EXTS = (".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf",
                  ".dng", ".orf", ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")


def collect_files(input_path, exts):
    """收集待分析文件。input_path 可为文件或目录。"""
    if os.path.isfile(input_path):
        files = [input_path]
    else:
        files = []
        for ext in exts:
            files.extend(glob.glob(os.path.join(input_path, "*" + ext)))
            files.extend(glob.glob(os.path.join(input_path, "**", "*" + ext), recursive=True))
        files = sorted(set(files))
    return files


# --------------------------------------------------------------------------- #
# 批量分析与并行调度（v1.8）
# --------------------------------------------------------------------------- #

def cpu_physical_cores():
    """物理核数；psutil 缺失时按逻辑核数一半估算。"""
    try:
        import psutil
        n = psutil.cpu_count(logical=False)
        if n:
            return int(n)
    except Exception:
        pass
    return max(1, (os.cpu_count() or 2) // 2)


def cpu_logical_cores():
    """逻辑核数（含超线程）。"""
    try:
        return max(1, int(os.cpu_count() or 1))
    except Exception:
        return 1


# 可用内存打 85% 折再用（v2.14.3，用户 2026-11-16「内存可能会实时变动」）。
# 只探一次就按满额派活，等于把「跑起来之后会不会变紧」全押在探测那一刻。
MEM_SAFETY_FRAC = 0.85


def _raw_available_memory_mb():
    """原始探测（未打折）；探测不到返回 None。口径见 `available_memory_mb()`。"""
    phys = None
    try:
        import psutil
        phys = max(0, int(psutil.virtual_memory().available) // (1024 * 1024))
    except Exception:
        pass
    if os.name == "nt":
        try:
            import ctypes

            class _MEMSTATUS(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong),
                            ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            st = _MEMSTATUS()
            st.dwLength = ctypes.sizeof(_MEMSTATUS)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                if phys is None:
                    phys = max(0, int(st.ullAvailPhys) // (1024 * 1024))
                commit = int(st.ullAvailPageFile) // (1024 * 1024)
                if commit > 0:
                    return min(phys, commit)
                return phys
        except Exception:
            pass
        return phys
    if phys is not None:
        return phys
    try:
        with open("/proc/meminfo", "r") as f:
            for line in f:
                if line.startswith("MemAvailable:"):
                    return max(0, int(line.split()[1]) // 1024)
    except Exception:
        pass
    return None


def available_memory_mb():
    """可用于分配的预算（MB）；探测不到返回 None（调用方跳过内存约束）。

    顺序：① psutil → ② Windows kernel32.GlobalMemoryStatusEx → ③ Linux/macOS
    `/proc/meminfo`。v2.14.1 加后两级的原因见 `auto_worker_count` 注释：psutil 不是
    本程序的依赖，缺了它原先会按「8 进程」硬封顶，大机器等于白买。

    ★ v2.14.2（用户 2026-11-16）：Windows 上取「物理可用」与「系统可提交额度」
    的较小值。物理还剩 8GB 但 commit 只剩 5GB 时，真正会失败的是后者 ——
    2026-11-16 堆栈那 24 片 MemoryError 就是只看了物理可用。

    ★ v2.14.3：再乘 `MEM_SAFETY_FRAC`（0.85）留波动余量。口径与
    `astro_stack.available_memory_mb()` 完全一致，两边算出的数必须对得上。
    """
    v = _raw_available_memory_mb()
    if v is None:
        return None
    return max(0, int(v * MEM_SAFETY_FRAC))


def auto_worker_count(n_files, reserved_cores=0, max_workers=None):
    """自动并行进程数 = min(逻辑核数-预留, 内存许可, 帧数)，下限 1。

    v2.14.1（用户反馈：24 / 36 核的机器也被压到 12 个进程）：
      · 上限不再写死 8，改按**逻辑核数 - 预留**（24 线程给 23、36 线程给 35），
        与堆栈引擎「激进档＝逻辑核-1」同一口径；
      · 估算基准由物理核改成逻辑核 —— 筛选是纯计算、每进程一张图，超线程有收益
        （实测 12 线程 / 6 物理核时，超过 6 进程仍有提升，只是递减）；
      · 内存探测统一走 `available_memory_mb()`，psutil 缺失时不再按 8 封顶；
        探测不到可用内存就**跳过**内存约束（宁可少一层保护，也不凭空压核数）。
    每进程仍按 512MB 估算；显式给 max_workers（CLI `--max-workers`）时才作为上限。
    任何探测失败都回退为 1（串行），保证不会因并行不可用而失败。
    """
    mem_mb = available_memory_mb()
    mem_cap = (max(1, int(mem_mb) // 512) if mem_mb else None)
    cores = max(1, cpu_logical_cores() - max(0, int(reserved_cores)))
    n = min(cores, max(1, int(n_files)))
    if mem_cap:
        n = min(n, mem_cap)
    if max_workers:
        n = min(n, int(max_workers))
    return max(1, int(n))


def _pool_init():
    """子进程初始化：OpenCV 限制单线程，避免 进程数 x 线程数 超订。"""
    try:
        import cv2 as _cv2
        _cv2.setNumThreads(1)
    except Exception:
        pass


def _worker_task(task):
    """子进程执行单元：(path, params) -> (path, row, error, elapsed)

    elapsed 为该帧自身分析耗时（秒，不含排队等待），供 GUI 统计单帧均耗时与加速比。
    """
    path, params = task
    t0 = time.perf_counter()
    try:
        return path, analyze_image(path, params), None, time.perf_counter() - t0
    except Exception as e:
        return path, None, "%s: %s" % (type(e).__name__, e), time.perf_counter() - t0


def make_error_row(path, reason):
    """构造与串行路径字段一致的 ERROR 行，便于 CSV/GUI 统一处理。"""
    return {"file": os.path.basename(path), "path": os.path.abspath(path),
            "n_stars": 0, "mean_fwhm": 0.0, "median_fwhm": 0.0,
            # v2.12.0：亮星口径置 None（同 sky_* 的理由——不能拿 0 去污染本批中位）
            "fwhm_top": None, "fwhm_top_n": 0,
            "sat_ratio": 0.0, "n_sat_stars": 0, "n_elongated": 0,
            "satellite": False, "airplane": False, "trail_info": "",
            "trail_on": True, "sky_bg": 0.0, "elapsed": 0.0,
            # v3.1.25：三个背景光害指标置 None（而非 0）—— 回判时靠 None 把 ERROR
            # 行排除在「本批中位数」的统计之外，否则一堆 0 会把中位数拉垮。
            "sky_adu": None, "sky_grad": None, "sky_lin": None,
            "_base_issues": [],
            "verdict": "ERROR", "issues": reason}


# 一夜至少这么多帧，它的「夜中位」才纳入基准计算（1~2 帧的中位太抖）
_NIGHT_MIN_FRAMES = 3

_NAME_TS = re.compile(r"((?:19|20)\d{6})[-_ T]?(\d{2})(\d{2})(\d{2})")


def _night_of(path):
    """这帧属于哪个「观测夜」，返回 'YYYY-MM-DD'；取不到返回 ''。

    来源：优先文件名里的 `YYYYMMDD-HHMMSS`（各家相机基本都这么命名），
    取不到再读 FITS 头 `DATE-OBS`。

    ★ 规则：**中午 12 点前算前一晚** —— 22:00 与次日 03:00 属于同一夜
    （视宁度、对焦状态连续）。不这么归并的话跨午夜会把一夜劈成两半，
    两边都凑不出稳的中位。
    """
    name = os.path.basename(str(path or ""))
    day = hh = None
    m = _NAME_TS.search(name)
    if m:
        day, hh = m.group(1), int(m.group(2))
    else:
        try:
            from astropy.io import fits
            v = str(fits.getheader(str(path)).get("DATE-OBS") or "")
            dg = "".join(ch for ch in v[:10] if ch.isdigit())
            if len(dg) >= 8:
                day = dg[:8]
                hh = int(v[11:13]) if len(v) >= 13 and v[11:13].isdigit() else 12
        except Exception:
            return ""
    if not day or len(day) != 8:
        return ""
    if hh is not None and hh < 12:
        try:
            d = datetime.date(int(day[:4]), int(day[4:6]), int(day[6:8]))
            day = (d - datetime.timedelta(days=1)).strftime("%Y%m%d")
        except Exception:
            pass
    return "%s-%s-%s" % (day[:4], day[4:6], day[6:])


def apply_relative_verdicts(rows, params):
    """按「相对本批中位数」的门槛回判 水位 / 坡度 / 方向性（v3.1.25）。

    ⚠️ 例外：**「星点偏大」的尺子 = 各夜中位的中位**（v2.14.0），不是全帧中位。
    一片天区常混好几个夜晚，各夜视宁度差 25~35%，用全帧中位等于以最锐那晚为尺。

    为什么必须放在汇总处、而不是逐帧判：门槛 = **本批全体帧的中位数 × 倍数**。
    筛选是逐帧独立并行跑的，算单帧时拿不到全体分布，所以 analyze_image 只算指标
    值、不下结论，由这里等全部跑完统一回判。**图像不重读**（指标每帧已算好），
    所以这一步的代价≈0。

    三条判据的分工（用户 2026-10-14 逐条确认）：

    · **坡度 = 主判据** —— 帧内坡度修不了（全项目没有这个开关），只能靠剔帧；
    · **水位 = 兜底** —— 它是天光归一化本来就能拉平的东西，判掉等于白丢帧数，
      所以门槛刻意放宽（默认 1.6 倍），只在极端月亮夜（归一化都压不平）才出手；
    · **方向性 = 只联合坡度** —— 仅当该帧坡度**已超本档门槛**时，再看方向性是否
      也超（「坡又大又乱」= 1 阶平面也修不掉的多区域光害，才是真正只能剔的）。
      ⚠️ 刻意不给它独立触发路径：方向性 = 残差 ÷ 坡度，坡度小时分母小、比值天然
      虚高，单独按它判会误伤幅度极小、形态驳杂的**干净**帧（实测 1005 夜 146 帧
      全部被误伤，而那是全批坡度最平的一夜）。

    就地更新每行的 verdict / issues，返回 (n_ok, n_bad)。
    """
    live = [r for r in rows
            if r.get("verdict") != "ERROR" and r.get("sky_adu") is not None]
    if not live:
        return (0, 0)
    adus = np.asarray([float(r.get("sky_adu") or 0.0) for r in live])
    grads = np.asarray([float(r.get("sky_grad") or 0.0) for r in live])
    lins = np.asarray([float(r.get("sky_lin") or 0.0) for r in live])
    med_adu = float(np.median(adus))
    med_grad = float(np.median(grads))
    thr_adu = med_adu * float(params.get("max_water", 1.60))
    thr_grad = med_grad * float(params.get("max_grad", 1.50))
    lim_lin = float(params.get("max_lin", 0.22))
    en_water = bool(params.get("enable_water", True))
    en_grad = bool(params.get("enable_grad", True))
    en_lin = bool(params.get("enable_lin", True))
    # v2.12.0：亮星口径的「星点偏大」——不设绝对像素门槛。
    # v2.13.0：基准改「同夜中位」。
    # v2.14.0（用户 2026-10-31 最终口径）：**一把组级的尺 + 落刀按帧**。
    #   尺子 = 各夜中位的**中位**（每夜等权，避免某晚帧多把尺子拉偏）；
    #   落刀 = 每一帧各自跟这把尺比，超了才判这一帧。
    # 为什么要绕这一圈：一片天区常混好几个夜晚，各夜视宁度差 25~35% 很常见
    # （实测同一组 3.39~7.14 px）。直接取全帧中位 = 以最锐那晚为尺，其余夜晚
    # 整批被判「偏大」；改成各夜等权的中位，跨夜差异不再只因「比最锐那晚大」
    # 就判罪，而同一晚里真正离群的帧照样抓得出来。
    tops = np.asarray([float(r.get("fwhm_top") or 0.0) for r in live
                       if r.get("fwhm_top")])
    med_top = float(np.median(tops)) if tops.size else 0.0
    k_top = float(params.get("fwhm_top_factor", 1.25))
    en_top = bool(params.get("enable_fwhm_top", True))
    nights = [_night_of(r.get("path")) for r in live]
    per_night = {}
    for r, nt in zip(live, nights):
        t = float(r.get("fwhm_top") or 0.0)
        if t > 0 and nt:
            per_night.setdefault(nt, []).append(t)
    night_med = {nt: float(np.median(v)) for nt, v in per_night.items()
                 if len(v) >= _NIGHT_MIN_FRAMES}
    base_top = float(np.median(list(night_med.values()))) if night_med else med_top
    n_ok = n_bad = 0
    for r in live:
        notes = list(r.get("_base_issues") or [])
        a = float(r.get("sky_adu") or 0.0)
        g = float(r.get("sky_grad") or 0.0)
        lin = float(r.get("sky_lin") or 0.0)
        over_grad = en_grad and med_grad > 0 and g > thr_grad
        if over_grad:
            notes.append("背景不均(坡度): %.0f ADU（本批中位 %.0f 的 %.2f 倍）"
                         % (g, med_grad, (g / med_grad) if med_grad else 0.0))
        if en_water and med_adu > 0 and a > thr_adu:
            notes.append("背景偏亮(水位): %.0f ADU（本批中位 %.0f 的 %.2f 倍）"
                         % (a, med_adu, (a / med_adu) if med_adu else 0.0))
        if en_lin and over_grad and lin > lim_lin:
            notes.append("多区域光害(方向性): 杂乱度 %.3f（上限 %.2f）" % (lin, lim_lin))
        t = float(r.get("fwhm_top") or 0.0)
        if en_top and base_top > 0 and t > base_top * k_top:
            notes.append("星点偏大(亮星脱焦/风): 最亮 %d 颗中位 FWHM=%.2f px"
                         "（本组中位 %.2f 的 %.2f 倍）"
                         % (int(r.get("fwhm_top_n") or 0), t, base_top,
                            (t / base_top) if base_top else 0.0))
        r["issues"] = "; ".join(notes)
        r["verdict"] = "BAD" if notes else "OK"
        if notes:
            n_bad += 1
        else:
            n_ok += 1
    return (n_ok, n_bad)


def analyze_batch(files, params, workers=None, use_parallel=True, reserved_cores=0,
                  max_workers=None, on_row=None, should_stop=None, should_pause=None):
    """批量分析 files，按文件顺序回调 on_row(idx, row, total)（idx 从 1 起）。

    返回 (rows, n_ok, n_bad, n_err, stopped, workers)。
    - workers=None 时自动取值；use_parallel=False 或 workers<=1 走串行；
    - should_stop() 为真：取消未启动任务并返回（已提交的少量在途任务丢弃）；
    - should_pause() 为真：暂停补充提交，在途任务自然收尾；
    - 池级异常（受限环境/打包问题）自动回退串行补齐剩余文件，保证结果完整。
    """
    files = list(files)
    total = len(files)
    rows = []
    counters = {"OK": 0, "BAD": 0, "ERROR": 0}
    stopped = False

    if workers is None:
        workers = auto_worker_count(total, reserved_cores=reserved_cores,
                                    max_workers=max_workers)
    workers = max(1, int(workers))
    if not use_parallel or total <= 1:
        workers = 1

    def to_row(path, row, err, elapsed=0.0):
        if row is None:
            row = make_error_row(path, err if err else "图像数据无效")
        row["elapsed"] = float(elapsed)
        counters[row["verdict"]] = counters.get(row["verdict"], 0) + 1
        return row

    def emit(idx, row):
        rows.append(row)
        if on_row:
            on_row(idx, row, total)

    def finalize():
        """v3.1.25：全部帧跑完 → 按「本批中位数 × 倍数」回判背景光害三判据。

        emit 时累加的计数器记的是**逐帧老判据**的结论，回判后可能整批变化，所以
        必须在这里重算一遍再返回。图像不重读，代价≈0。
        """
        apply_relative_verdicts(rows, params)
        c = {"OK": 0, "BAD": 0, "ERROR": 0}
        for r in rows:
            c[r["verdict"]] = c.get(r["verdict"], 0) + 1
        return c

    # ---------------- 串行 ---------------- #
    if workers <= 1:
        for idx, fp in enumerate(files, 1):
            if should_stop and should_stop():
                stopped = True
                break
            if should_pause:
                while should_pause() and not (should_stop and should_stop()):
                    time.sleep(0.1)
                if should_stop and should_stop():
                    stopped = True
                    break
            t_f = time.perf_counter()
            try:
                row, err = analyze_image(fp, params), None
            except Exception as e:
                row, err = None, "%s: %s" % (type(e).__name__, e)
            emit(idx, to_row(fp, row, err, time.perf_counter() - t_f))
        counters = finalize()
        return (rows, counters["OK"], counters["BAD"], counters["ERROR"],
                stopped, 1)

    # ---------------- 并行 ---------------- #
    pending = {}
    buf = {}
    next_emit = 1
    submitted = 0
    pool_failed = None

    def submit_more(ex):
        nonlocal submitted
        while submitted < total and len(pending) < workers * 2:
            path = files[submitted]
            pending[ex.submit(_worker_task, (path, params))] = submitted + 1
            submitted += 1

    ex = None
    try:
        ex = ProcessPoolExecutor(max_workers=workers, initializer=_pool_init)
        submit_more(ex)
        while pending:
            if should_stop and should_stop():
                stopped = True
                break
            done, _ = wait(list(pending), timeout=0.2,
                           return_when=FIRST_COMPLETED)
            for fut in done:
                idx = pending.pop(fut)
                path = files[idx - 1]
                try:
                    _, row, err, frame_elapsed = fut.result()
                except Exception as e:
                    row, err, frame_elapsed = None, "%s: %s" % (type(e).__name__, e), 0.0
                buf[idx] = to_row(path, row, err, frame_elapsed)
            while next_emit in buf:
                emit(next_emit, buf.pop(next_emit))
                next_emit += 1
            if should_pause and should_pause() and not stopped:
                continue
            submit_more(ex)
    except Exception as e:
        pool_failed = e
    finally:
        if ex is not None:
            if stopped or pool_failed is not None:
                for fut in list(pending):
                    try:
                        fut.cancel()
                    except Exception:
                        pass
                try:
                    ex.shutdown(wait=False, cancel_futures=True)
                except TypeError:
                    ex.shutdown(wait=False)
            else:
                ex.shutdown(wait=True)

    if pool_failed is not None:
        # 池不可用：串行补齐尚未输出的文件，保证结果完整
        for idx in range(next_emit, total + 1):
            if stopped:
                break
            fp = files[idx - 1]
            t_f = time.perf_counter()
            try:
                row, err = analyze_image(fp, params), None
            except Exception as e:
                row, err = None, "%s: %s" % (type(e).__name__, e)
            emit(idx, to_row(fp, row, err, time.perf_counter() - t_f))
        workers = 1

    counters = finalize()
    return (rows, counters["OK"], counters["BAD"], counters["ERROR"],
            stopped, workers)


def main():
    parser = argparse.ArgumentParser(
        description="天文摄影照片质量判定工具（堆栈前逐帧提取指标，自动判定 OK/BAD）",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("input", help="输入图像文件，或包含图像的目录（递归扫描）")
    parser.add_argument("--ext", default=",".join(SUPPORTED_EXTS),
                        help="要扫描的扩展名，逗号分隔")
    parser.add_argument("--workers", type=int, default=0,
                        help="并行进程数；0=自动（按物理核数/内存自适应），1=串行")
    parser.add_argument("--max-workers", type=int, default=0,
                        help="自动并行时的进程数上限；0=不另设上限（按逻辑核数/内存自适应）")
    parser.add_argument("--no-parallel", dest="use_parallel", action="store_false",
                        help="强制串行逐帧处理（排查问题用）")

    # 星点相关阈值
    parser.add_argument("--min-stars", type=int, default=30, help="最少星点数量")
    parser.add_argument("--fwhm-min", type=float, default=1.5, help="星点 FWHM 下限（像素），低于视为欠采样/对焦过紧")
    parser.add_argument("--fwhm-max", type=float, default=6.0, help="星点 FWHM 上限（像素），高于视为脱焦/风")
    parser.add_argument("--star-sigma", type=float, default=5.0,
                        help="星点检测噪声倍数阈值（MAD 噪声的倍数，越大检出越少越可靠）")
    parser.add_argument("--star-percentile", type=float, default=99.0,
                        help="星点检测阈值百分位下限（防止噪声极低时误检）")
    parser.add_argument("--min-star-area", type=int, default=6, help="星点最小连通域面积")
    parser.add_argument("--max-star-area", type=int, default=2000, help="星点最大连通域面积（排除月面/云等）")

    # 过曝相关
    parser.add_argument("--sat-level", type=float, default=0.95,
                        help="饱和判定线（归一化亮度，0.95 即 95%% 动态范围）")
    parser.add_argument("--max-sat-ratio", type=float, default=0.0005,
                        help="允许的最大饱和像素占比（0.0005=0.05%%）")

    # 拉线相关
    parser.add_argument("--elongated-ratio", type=float, default=2.2,
                        help="星点形状比（长轴/短轴，1=正圆）超过该值视为拉线；适用于面积>=10像素的可靠星点；调小更敏感，调大只认明显拉线")
    parser.add_argument("--small-elongated-ratio", type=float, default=1.6,
                        help="小星点（面积6~9像素）的拉线形状比阈值，小星点短拖线形状比较低需单独放宽")
    parser.add_argument("--big-elongated-ratio", type=float, default=1.8,
                        help="大星（面积>=100像素）的拉线形状比阈值（v2.11.3）：大星圆形光晕会稀释拖尾，"
                             "形状比随面积系统性下降，故用比 --elongated-ratio 更低的门槛")
    parser.add_argument("--max-elongated-ratio", type=float, default=0.05,
                        help="拉线星点占比阈值（超过判 BAD）")

    # 重影相关（v2.11.2）
    parser.add_argument("--max-ghost-ratio", type=float, default=0.12,
                        help="星点重影（近距离孪生星）占比阈值（超过判 BAD）")

    # 轨迹线相关
    parser.add_argument("--trail-percentile", type=float, default=99.5,
                        help="轨迹线亮度阈值百分位（兼容保留，不再参与阈值计算）")
    parser.add_argument("--trail-threshold", type=float, default=0.35,
                        help="轨迹线相对峰值阈值乘数")
    parser.add_argument("--trail-sigma", type=float, default=5.0,
                        help="轨迹线检测噪声倍数（MAD 鲁棒噪声的倍数；调小更灵敏，调大更稳）")
    parser.add_argument("--trail-cap", type=float, default=0.5,
                        help="轨迹线阈值封顶（归一化空间，防止超亮星拉飞阈值）")
    parser.add_argument("--trail-pix-sigma", type=float, default=2.5,
                        help="轨迹线选点阈值（高通图 MAD 噪声倍数；原 5.0 会漏掉弱亮线）")
    parser.add_argument("--trail-min-line-frac", type=float, default=0.35,
                        help="轨迹线最小长度（画面对角线占比）")
    parser.add_argument("--trail-sig-frac", type=float, default=0.50,
                        help="轨迹线判定(v2.0)：沿线 z>0.5σ 像素占比下限"
                             "（噪声约 0.31~0.36，真线 0.68 以上）")
    parser.add_argument("--trail-sig-mean", type=float, default=1.2,
                        help="轨迹线判定(v2.0)：沿线均值/σ 下限"
                             "（噪声 <=1.04σ，真线 1.7σ 以上）")
    parser.add_argument("--trail-pos-thr", type=float, default=0.45,
                        help="[已弃用 v2.0] 旧判据参数，不再参与判定，"
                             "仅为兼容旧命令行保留")
    parser.add_argument("--trail-downsample", type=int, default=2,
                        help="轨迹线检测降采样倍数（1=原分辨率，2=半分辨率）")
    parser.add_argument("--trail-votes", type=int, default=100,
                        help="HoughLinesP 主累加器阈值（v1.7 起派生出 0.5x/0.67x/1x 三档合并，防弱线漏检）")
    parser.add_argument("--trail-max-gap", type=int, default=60,
                        help="HoughLinesP 允许的最大线段断裂间隙（像素）")

    # 背景天光
    parser.add_argument("--max-sky-bg", type=float, default=0.30,
                        help="背景天光上限（归一化亮度），过高说明光害/月光严重")

    # 背景光害三判据（v3.1.25）—— 前两项是「相对本批中位数的倍数」，需要全体帧统计，
    # 所以只在批量跑完后的汇总阶段判定（单张输入时等于拿它自己当基准）。
    parser.add_argument("--max-water", type=float, default=1.60,
                        help="水位上限（本批背景中位数的倍数），过高说明整幅被月光/光害照亮")
    parser.add_argument("--max-grad", type=float, default=1.50,
                        help="坡度上限（本批坡度中位数的倍数），过高说明背景一头亮一头暗")
    parser.add_argument("--max-lin", type=float, default=0.22,
                        help="方向性（杂乱度）上限，仅当坡度也超标时才参与判定")

    # 判据开关（默认全部启用；加对应 --no-xxx 即停用该条判据，不参与判定）
    parser.add_argument("--no-min-stars", dest="enable_min_stars", action="store_false",
                        help="停用判据：星点数量偏少")
    parser.add_argument("--no-fwhm-min", dest="enable_fwhm_min", action="store_false",
                        help="停用判据：星点偏小（欠采样）")
    parser.add_argument("--no-fwhm-max", dest="enable_fwhm_max", action="store_false",
                        help="停用判据：星点偏大（脱焦/风）")
    parser.add_argument("--no-sat", dest="enable_sat", action="store_false",
                        help="停用判据：过曝")
    parser.add_argument("--no-elong", dest="enable_elong", action="store_false",
                        help="停用判据：星点拉线占比")
    parser.add_argument("--no-ghost", dest="enable_ghost", action="store_false",
                        help="停用判据：星点重影占比")
    parser.add_argument("--no-trail", dest="enable_trail", action="store_false",
                        help="停用判据：轨迹检出（同时跳过轨迹检测计算）")
    parser.add_argument("--no-sky", dest="enable_sky", action="store_false",
                        help="停用判据：背景天光")
    parser.add_argument("--no-water", dest="enable_water", action="store_false",
                        help="停用判据：水位偏高（整幅被照亮）")
    parser.add_argument("--no-grad", dest="enable_grad", action="store_false",
                        help="停用判据：背景不均衡（坡度）")
    parser.add_argument("--no-lin", dest="enable_lin", action="store_false",
                        help="停用判据：多区域光害（方向性）")

    args = parser.parse_args()

    exts = tuple(e.strip().lower() if e.strip().startswith(".") else "." + e.strip().lower()
                 for e in args.ext.split(",") if e.strip())
    params = {
        "min_stars": args.min_stars,
        "fwhm_min": args.fwhm_min,
        "fwhm_max": args.fwhm_max,
        "star_sigma": args.star_sigma,
        "star_percentile": args.star_percentile,
        "min_star_area": args.min_star_area,
        "max_star_area": args.max_star_area,
        "sat_level": args.sat_level,
        "max_sat_ratio": args.max_sat_ratio,
        "elongated_ratio": args.elongated_ratio,
        "small_elongated_ratio": args.small_elongated_ratio,
        "big_elongated_ratio": args.big_elongated_ratio,
        "max_elongated_ratio": args.max_elongated_ratio,
        "max_ghost_ratio": args.max_ghost_ratio,
        "enable_ghost": args.enable_ghost,
        "trail_percentile": args.trail_percentile,
        "trail_threshold": args.trail_threshold,
        "trail_noise_sigma": args.trail_sigma,
        "trail_cap": args.trail_cap,
        "trail_pix_sigma": args.trail_pix_sigma,
        "trail_min_line_frac": args.trail_min_line_frac,
        "trail_sig_frac": args.trail_sig_frac,
        "trail_sig_mean": args.trail_sig_mean,
        "trail_downsample": args.trail_downsample,
        "trail_votes": args.trail_votes,
        "trail_max_gap": args.trail_max_gap,
        "max_sky_bg": args.max_sky_bg,
        # v3.1.25：背景光害三判据（水位 / 坡度是倍数，方向性是绝对值）
        "max_water": args.max_water,
        "max_grad": args.max_grad,
        "max_lin": args.max_lin,
        # 判据开关（默认全开）
        "enable_min_stars": args.enable_min_stars,
        "enable_fwhm_min": args.enable_fwhm_min,
        "enable_fwhm_max": args.enable_fwhm_max,
        "enable_sat": args.enable_sat,
        "enable_elong": args.enable_elong,
        "enable_trail": args.enable_trail,
        "enable_sky": args.enable_sky,
        "enable_water": args.enable_water,
        "enable_grad": args.enable_grad,
        "enable_lin": args.enable_lin,
    }

    files = collect_files(args.input, exts)
    if not files:
        print("未找到任何支持的图像文件（扩展名: %s）" % ", ".join(exts))
        sys.exit(1)

    # 进程数：环境变量 ASTROFILTER_WORKERS 优先于 --workers（便于脚本调用降级串行）
    env_workers = os.environ.get("ASTROFILTER_WORKERS", "").strip()
    pick = int(env_workers) if env_workers.isdigit() else args.workers
    if pick and pick > 0:
        n_workers = pick
    elif args.use_parallel:
        n_workers = auto_worker_count(len(files), max_workers=args.max_workers)
    else:
        n_workers = 1
    n_workers = max(1, int(n_workers))

    print("共发现 %d 个图像文件，开始分析..." % len(files))
    print("处理模式: %s\n" % ("%d 进程并行" % n_workers if n_workers > 1 else "串行（单进程）"))

    t0 = datetime.datetime.now()

    def _print_row(idx, row, total):
        print("[%d/%d] %s" % (idx, total, row["file"]))
        if row["verdict"] == "ERROR":
            print("    读取/分析失败: %s" % row["issues"])
        status = {"OK": "OK", "BAD": "BAD", "ERROR": "ERR"}.get(
            row["verdict"], row["verdict"])
        detail = row["issues"] if row["issues"] else "全部指标通过"
        trail_txt = (" | 轨迹: " + row["trail_info"]) if row.get("trail_info") else ""
        if row.get("trail_on", True):
            trail_col = "卫星=%s 飞机=%s" % (row["satellite"], row["airplane"])
        else:
            trail_col = "轨迹检测=已关闭"
        print("    [%s] 星点=%d FWHM=%.2f 拉线=%d 过曝=%.4f%% %s%s | %s" % (
            status, row["n_stars"], row["mean_fwhm"], row["n_elongated"],
            row["sat_ratio"] * 100.0, trail_col, trail_txt, detail))

    rows, n_ok, n_bad, n_err, stopped, used_workers = analyze_batch(
        files, params, workers=n_workers, use_parallel=args.use_parallel,
        max_workers=args.max_workers, on_row=_print_row)

    elapsed = (datetime.datetime.now() - t0).total_seconds()
    # v3.1.25：背景光害三判据的门槛取决于「本批全体帧中位数」，只能在全部跑完之后
    # 定 —— 上面逐行打印时看到的是老判据的即时结论，最终判定以下面这份汇总为准。
    _bg_tags = ("背景不均(坡度)", "背景偏亮(水位)", "多区域光害(方向性)")
    _bg_bad = [r for r in rows if r.get("verdict") == "BAD"
               and any(t in (r.get("issues") or "") for t in _bg_tags)]
    if _bg_bad:
        print("\n---- 背景光害判据（按本批中位数判定）判出的 BAD ----")
        for r in _bg_bad:
            print("  %s | %s" % (r["file"], r["issues"]))
    print("\n================ 判定完成 ================")
    print("总数: %d | 合格(OK): %d | 不合格(BAD): %d | 失败(ERROR): %d" % (
        len(rows), n_ok, n_bad, n_err))
    print("注: 判定为自动初筛，可在 GUI 中双击行手动修改 OK/BAD。")
    print("耗时: %.1f 秒（%s）" % (
        elapsed, "%d 进程并行" % used_workers if used_workers > 1 else "串行"))


if __name__ == "__main__":
    multiprocessing.freeze_support()     # PyInstaller 多进程打包必需
    main()
