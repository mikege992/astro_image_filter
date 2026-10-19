#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AstroImageFilter / AstroStack —— 星点对齐与堆栈引擎
====================================================

定位：
    AstroImageFilter（废帧筛选）的下游工序：把通过筛选的亮场帧按星点对齐后
    堆栈成一张主图，解决「帧间漂移 / 视场旋转导致直接叠加星点变大、噪声压不下去」
    的问题。纯自研实现（numpy + OpenCV），不依赖 DSS / Siril 等外部程序。

流程：
    ① 读帧（FITS 走快速解析，其它走 OpenCV / rawpy；单通道 Bayer 原始帧按
       BAYERPAT 去马赛克成彩色，须在 warp 之前完成）→ 逐帧星点检测
    ①b 指向分段：按「相邻帧能否对齐 + 段内公共交集不低于原图的 seg_min_frac」把数据
       切成若干「指向段」（望远镜中途重新指向、视场不重叠时，硬堆在一起会拖垮整张图）；
       默认只堆帧数最多的段，也可指定段号或逐段各出一张
    ② 选参考帧（段内星点最多者，或首帧 / 中间帧）→ 逐帧三角形描述子匹配 +
       RANSAC 相似变换（平移+旋转+缩放），失败帧可回退纯平移，再失败则丢弃并记录
    ③ 画幅策略：min=全体帧公共交集（默认）；max=全体帧并集（画幅最大，边缘逐像素按
       实际覆盖到的帧合成，min_cover 可过滤覆盖过少的边缘）；cog=重心（在公共交集
       内取「每像素都被全部帧覆盖」的最大矩形，位置对准全体帧有效区重心）
    ④ 对齐后按行带（内存预算内）分块堆栈：Kappa-Sigma 均值（默认）/ 均值 / 中位数；
       Kappa 档默认用普通 σ（与旧版逐位一致），剔除阈值可分低 / 高侧
       （kappa_low / kappa_high，留空=对称）；可选稳健 σ（robust_sigma，默认关，
       1.4826×MAD，用于压制固定图案热像素）
    ④b 天光背景归一化（可选 sky_norm，默认关闭）：合成前逐帧估计天光水平并归一化到统一
       基准，消除大位移 / 多夜次 / 混滤镜造成的区域亮度台阶；sky_norm_mode=add（默认，
       只做加法、保通量）/ mul（乘性缩放，连混滤镜透过率差一起拉平）
    ④c 帧内背景压平（可选 sky_flat，默认关闭，v1.29.0）：合成前逐帧拟合低阶背景曲面
       （sky_flat_order=1 倾斜平面 / 2 平面+弯曲）并在合成时减掉，压平帧内光害坡度；
       曲面零均值（不改变该帧原本的亮度水平），与 ④b 同时启用时**先帧内、后组**
    ⑤ 输出 FITS（float32 保真）+ PNG 预览（百分位 + asinh 拉伸）+ 对齐报告

设计约束（与项目红线一致）：
    - 不改动原图；不产生像素级临时文件（帧像素始终留在源文件里）
    - 堆栈阶段按行带用 np.memmap(mode='r') 只读映射源帧取像素，内存只驻留行带
    - 算法零外部依赖（不引入 scipy / scikit-image），全部由 numpy / cv2 实现

版本：1.22.0（v1.0 随 AstroImageFilter v2.2 引入；v1.1 增加指向分段与逐段堆栈；
      v1.2 抽出 _prepare/_release；v1.3 修复「逐段全部输出」退化为重复堆同一段，
      并让逐段模式复用一次加载/星点/分段结果；v1.4 彩色堆栈：读帧后按 FITS 头部的
      BAYERPAT 去马赛克（warp 之前完成，避免 Bayer 域插值串色），星点检测走亮度图，
      堆栈/拉伸/PNG 按 3 通道处理，FITS 头补 NCHAN/DEBAYER/BAYPAT/COLORTYP；
      v1.5 取消临时 memmap：改为「只读映射源 FITS + 按行带取像素」，临时占用从
      「帧数 × 全画幅 × 通道 × 4 字节」降到 0（2160p 彩色原先约 99.5MB/帧、707 帧
      即 70GB），并把「每带都 warp 整幅」改为只 warp 本带，速度随之显著提升；
      v1.6 画幅策略 + 分段判据修正：新增 canvas_mode（min=公共交集 / max=并集，配
      min_cover 最低覆盖帧数）与 seg_min_frac（段内公共交集约束）。此前分段只判
      「相邻帧能否对齐」，缓慢漂移持续累积时会把公共交集已被压到 20% 的帧群判作
      同一段，成品退化成细长条；画幅也只有交集一种口径。实测 600 帧双指向数据：
      seg_min_frac=0.5 时正确切成 2 段（A 群 388 帧→1622×3585、B 群 212 帧→
      1972×3633），最大化画幅可出整幅 3875×4094）；
      v1.7 FITS 轴序改为标准 RGB 立方体（NAXIS1=W、NAXIS2=H、NAXIS3=3）：此前按
      (H, W, 3) 写出会让 NAXIS1=3（通道在最内轴），通用 FITS 查看器把 NAXIS1 当
      宽度，预览成 3 像素宽的细竖条（真实画幅由 NAXIS2×NAXIS3 给出）；
      v1.8 分段模式补齐「不分段」档：segment_mode="off" 时不做自动切段，全部帧对
      同一参考帧一起叠加且只输出一张，报告 / FITS 头记 SEGMENT=0、SEGMODE=off；
      CLI 新增 --no-seg（优先于 --all-segments）。此前该档仅在 GUI 侧映射，
      引擎无独立开关，也无法在命令行触发；
      v1.9 参考帧选择扩展：ref_mode 新增 cover（覆盖优先——以帧数最多的指向段为
      基准、段内取星点最多的帧；不分段时不再被「恰好星点最多的那个偶然帧」把可
      对齐帧数锁死在它所在的那一段）与 manual（手动指定参考帧：整批 1-based 序号
      或文件名/片段，配 ref_frame）；manual 未匹配时回退 best 并打印星点最多的
      前 10 帧候选（含序号，便于直接复制）；FITS 头补 REFMODE/REFIDX；CLI 新增
      --ref-frame；逐段输出（--all-segments/GUI 逐段）时 cover 与 manual 自动回退
      为段内 best——各段视场不同，跨段参考帧必然把其它段全判为对齐失败；
      v1.10 四项借鉴自 Siril 的工程化改进：① 参考帧二级排序——星点数相同时按 FWHM
      更小（更锐）者优先，选帧不再靠「谁恰好多一颗星」的偶然；② 画幅新增 cog（重心：
      尺寸取「不超过公共交集、且每像素都被全部帧覆盖」的最大矩形，位置对准全体帧
      有效区重心 —— 交集框有旋转/边缘不齐时四角并非全帧覆盖，重心裁剪既避开这些
      未覆盖角又贴近数据重心；交集为规整矩形时自动退化为与 min 一致）；③ 星点缓存
      （star_cache，可选、默认关）——把星点 / 帧级 FWHM / 高通小图存成单个 .npz，
      同批数据二次运行跳过读盘与检测；缓存按「文件名+大小+修改时间+检测参数签名」
      校验，源帧或参数有改动即自动重算，绝不拿旧数据凑合；④ 对齐数据落盘解耦
      （reg_out / reg_in / compute_only）——每帧变换矩阵写进对齐报告 CSV（新增
      FWHM 与 M00..M12 列），改画幅 / 堆栈方式时可复用矩阵直接重跑 warp，不必重算对齐。
      1.10.1 修正 cog：初版把平移量在交集框内钳位求重心，实测恒为 (0,0)（结构性空
      操作，输出与 min 逐像素一致）；重写为「以全体帧有效区重心为中心，二分搜索不超
      过公共交集、且每像素都被全部帧覆盖的最大矩形」，长边短边各向独立求解。
      v1.11 修正彩色帧去马赛克映射表错配：BAYER2CV 表里 GRBG/BGGR 与 RGGB/GBRG
      两组互换，彩色成品红蓝通道对调、背景发蓝；FITS 头新增 BAYMAP 记录映射表版本，
      v1.10.1 及更早的彩色成品需重跑。
      1.12 过程文件落点统一到「目标帧所在文件夹」：星点缓存与对齐报告 / 对齐数据 CSV
      一律写源帧目录，不再跟随 out_dir、也不落到其它位置（此前缓存实际跟着 out_dir
      走，与文档写的「源帧目录」不符）。用户在目标文件夹里直接确认 / 清理即可，二次
      运行也就地命中（缓存复用、矩阵复用）；--save-reg / --use-reg 只给文件名时同样
      解析到目标帧文件夹。成品（FITS / PNG）仍按 out_dir 输出，不受影响。
      v1.13 过程文件目录可配置 + 运行后自动清理：① 过程文件默认落「源帧文件夹\
      process_files」子目录（不再散落在源帧根目录，便于整目录打包/删除）；process_dir
      参数可指定任意目录（填了就直接用该目录，不再套子目录）。② clean_process=True
      时，整批运行结束后删除本次写出的过程文件（星点缓存 / 对齐数据 CSV / 对齐报告
      CSV），目录随之清空则一并移除该空目录；成品 FITS / PNG 不受影响。
      v1.14 预览口径调整 + 成品 FITS 直读预览：① 默认白点从 99.9% 收到 99.5%
      （黑点仍是 0.25%），背景中位数抬高、暗弱星云结构在预览里显出来；② 新增
      png_gain 亮度增益（线性域乘 2^EV 后再拉伸，只影响预览 / PNG，不动 FITS 数据）；
      ③ 新增 read_stack_hwc / downsample_hwc：GUI「成品预览」直接读已写出的成品
      FITS 重拉伸，改预览参数不必重跑堆栈、也不落任何 PNG 文件。
      v1.15 预览黑点改为自动 σ 口径（方案 D）：png_lo_mode="auto_sigma" 时黑点＝
      各通道中位数 - png_lo_sigma（默认 2.8）× 稳健噪声 σ（1.4826×MAD，不是普通
      std——亮星 / 星云 / 天光梯度会把 std 抬到背景噪声的几十上百倍，直接减
      2.8×std 会把黑点压成负数、预览整体发灰）；默认白点再收到 99.0%；png_lo_pct
      退为 pct 口径的备用参数（lo_mode="pct" 时仍生效）。FITS 头新增 PREVLOMD /
      PREVSIG。实测两张成品背景中位落在 32 / 90，均干净可用、星云结构可见。
      --use-reg 裸文件名查找兼容旧位置（先找 process_files，再回退源帧根目录）。
      v1.15.1 进度与完成口径修正（显示层，算法与像素零改动）：① 堆栈阶段的进度回调
      文案不再只给裸「带 x/y」，改为同时标明两个维度——「参与叠加 N 帧 ｜ 内存分带
      x/y」，消除「分带数被误读成帧位」的歧义（实测 639 帧 OK 帧叠加大画幅时，内存
      预算把画幅切成 240 带，GUI 原样显示「堆栈 12/240」被误读为「只有 240 帧」）；
      ② 返回值补齐统计字段：n_sel（本批参与对齐帧数）、n_used（实际参与叠加帧数）、
      n_dropped（被剔除帧数）、n_drop_align / n_drop_read（剔除原因分布：对齐失败 /
      读取失败，读取失败帧不再被重复计入对齐失败）、n_drop_kept（对齐失败但按原位
      参与堆栈的帧数，drop_failed=False 时）、n_load_fail、bands / band_h（内存分带数
      与带高）、drop_dist（原因分布字典），GUI 据此直接输出完成摘要而无需反推；
      ③ 分带前补一条日志「内存分带：画幅 WxH 共 T 带（每带 bh 行，参与叠加 N 帧）」。
      返回值与日志为纯新增字段，旧调用方（CLI / 旧 GUI）完全不受影响。
      v1.16.0 性能自适应与并行加速（算法口径零改动：并行后叠加数值与 v1.15.1 串行
      结果逐位一致，分带切分保持确定性）：
      ① 星点检测多进程化：帧级任务（读帧 → 亮度图 → 星点检测 → 高通小图）提交进程池，
        进程数按并行档位取「物理核数-1」（默认均衡档），子进程初始化时
        cv2.setNumThreads(1)，防「进程数 × 线程数」超订；子进程只回传星点坐标 /
        流量 / 帧级 FWHM / 高通小图，像素不回传，主进程内存占用与串行一致；
      ② 叠加阶段分带并行：每个带内「逐帧 warp」提交同一进程池并发执行，band_buf 仍按
        aligns 顺序回填、仍由 combine_band 逐带合成，故成品逐位一致；并发带数由可用
        内存 ÷（单带缓冲 × 3）决定，下限 1（= 串行内存口径），上限为总带数；
      ③ 内存预算自适应：mem_budget_mb=0（新默认）表示启动时探测可用物理内存并按
        （可用 - 预留 2GB）× 60% 自动推算，再夹到 64..8192MB；显式给正数则沿用原值
        （兼容旧配置）；探测失败回退历史保守值 512MB 并如实写日志；
      ④ 并行档位：parallel_level ∈ eco 省电（单进程）/ balanced 均衡（物理核-1，默认）/
        aggressive 激进（逻辑核-1）；parallel_workers > 0 时以显式值为准（GUI 滑块 / CLI
        覆盖）；GUI 提供下拉 + 自动推荐值，CLI 新增 --parallel-level / --workers /
        --no-parallel；
      ⑤ GPU 加速旁路（只读探测，不装 Toolkit、不改驱动）：探测 cv2.cuda 设备数与
        OpenCL；有 CUDA 设备才走 GPU，否则静默回退 CPU。OpenCL（本机 NVD3D11）默认
        不参与——不同插值实现可能与 CPU 存在 ULP 差异，破坏「逐位一致」红线，仅在
        gpu_accel="force" 时启用；
      ⑥ 并行进度聚合：进度改为主进程统一上报「已完成帧数 / 总帧数」（带内 warp 完成
        数），子进程不直接写日志，消除多进程日志互踩；文案仍保留「参与叠加 N 帧 ｜
        内存分带 x/y」双维度；
      ⑦ 修复损坏帧读取兜底：非 FITS 内容的 .fit/.fits（无 SIMPLE 卡）此前会把未捕获
        的 OSError 抛到最外层、整批任务中断且不计入统计；现统一走既有 load_fail 容错
        路径（该帧剔除并计入「读取失败 N 帧」）。首帧损坏仍按致命错误处理（没有任何
        可对齐基准），语义不变。
      新增参数与返回字段均为纯新增，旧调用方（CLI / 旧 GUI）不传时行为与原一致。
      v1.16.1 修复「读取失败帧仍混在参与集合里」的连带缺陷（承 v1.16.0 ⑦ 的兜底）：
       v1.16.0 把损坏 .fit 从「未捕获 OSError 中断整批」改成走 load_fail 之后，这类帧
       的像素槽位（sources）为 None，却仍留在参与集合 sel 中，随后在选参考帧处
       `len(star_pts[i])` 抛 TypeError: object of type 'NoneType' has no len()，整批以
       「未出图」结束——兜底只走了一半。现改为：sel 确定后立即剔除 sources 为 None
       的帧（它们没有像素，无法参与对齐与叠加），统计口径改用剔除前的 _sel_all 还原
       （n_sel / n_dropped / n_drop_read 语义不变）；drop_failed=False 时读取失败帧不再
       混进「按原位参与堆栈」计数，单独计入剔除。实测（37 帧含 1 个非 FITS 坏帧，串行 vs
       并行各跑一遍）ok=True、n_sel=37 / n_used=36 / n_dropped=1 / n_drop_read=1，两路
       成品逐位一致（最大绝对差 0）。
      v1.17.0 新增「对齐全并行」档位（align_strategy：chain 链式默认 / parallel 并行）：
       ① chain（默认）：完全沿用历史路径 —— 逐帧先与参考帧直接匹配，失败再与「上一
          成功帧」链式匹配并把相对矩阵复合同参考坐标系；帧间存在 prev 依赖，只能串行。
          本次实测链式档位成品与 v1.16.1 逐位一致（最大绝对差 0），红线保持。
       ② parallel：解除逐帧链式约束，每帧只做「独立对同一参考帧解算」，帧间零依赖
          → 帧级任务提交既有进程池全并行（子进程初始化 cv2.setNumThreads(1)；参考帧
          星点 + 高通小图随 initializer 每进程下发一次，任务只传本帧星点与小图，像素
          与结果矩阵都不在进程间来回传）。档位=省电 / parallel_enable=False / 任务数
          不足 1 时为主进程串行解算，口径与并行完全一致（每帧独立、与提交顺序无关）。
          代价：大位移或星点稀少时，链式回退能救回的帧在并行档位下会判为对齐失败，
          像素结果与链式档位可能存在差异（本次实测统计见实测记录，非「逐位一致」）。
       ③ align_strategy 为纯新增参数，旧调用方（CLI / 旧 GUI）不传时行为与 v1.16.1
          完全一致；FITS 头新增 ALGNSTG 记录本次实际档位，返回值新增 align_strategy；
          并行档位下对齐阶段进度按「并行对齐 x/y 帧」由主进程统一上报（子进程不写日志）。
       ④ CLI 新增 --align-strategy {chain,parallel}（默认 chain）。
      v1.18.0 修复 max 画幅低覆盖区亮度塌陷（合成口径修正，仅影响 canvas_mode="max"）：
       ① 缺陷：max 画幅的输出是全体帧并集，边缘像素只有部分帧覆盖；而此前 _finish_band
          只用全局 keep_mask（cover ≥ min_cover）做 NaN 掩码，未按「每帧自身有效区」
          屏蔽该帧的越界像素。warp 越界区被 BORDER_CONSTANT 填 0 后仍参与 Kappa-Sigma
          平均，等于把 0 当有效观测计入逐像素分母 —— 低覆盖区亮度被整体乘上「覆盖率」
          而变暗（实测：左缘列亮度比 ≈ 该列覆盖率，相关系数 0.978；覆盖率低的左区噪声
          反而只有中心 0.2 倍，因越界 0 把叠加结果整体压平）。
       ② 修法：新增 valid_cols_in_band() —— 把输出像素反投影回源图、按行解析求出本带
          内每帧的覆盖区间（与 valid_mask_for 同口径，边界留 1px 余量），max 画幅下与
          keep_mask 相与后再置 NaN，使每个像素的 Kappa-Sigma 平均只用真实覆盖该像素的
          帧。逐带解析成本 O(带高)，不必为 240 个内存分带重复 warp 整幅掩码（也避免逐帧
          缓存掩码的 GB 级内存）。
       ③ 边界不变：Kappa-Sigma 迭代 / 行带省内存 / 多进程分带 / 分带切分与合成顺序全部
          不动；canvas_mode="min" 与 "cog" 的输出与 v1.17.0 逐位一致（这两种画幅每个
          输出像素本就被全部帧覆盖，vmb 分支不启用）；crop=False 且 canvas=max 时同样
          受益（画幅为原图，越界区不再把 0 计入分母）。
       ④ 修复后同一像素亮度与中心一致（比值 → 1.00），噪声按统计规律恢复为
          √(总帧数 / 该像素覆盖帧数)，这是「只用真实覆盖帧」的正确代价。
      v1.19.2 默认 Kappa 倍数由 3.0 改为整数 3（语义不变，仅常数默认值；3 与 3.0 在
          Kappa-Sigma 迭代 `mu ± kappa*σ` 中结果一致）。CLI --kappa 默认值随之变为 3。
      v1.22.0 成品名带「拍摄主体 / 参与帧数 / 滤镜」（按用户要求，配合 GUI v3.0.96）：
         成品名 = `stack[_gN][_segK]_<主体>_<N>f_<滤镜>_<YYYYmmdd_HHMMSS>`，例
         `stack_IC1396B_123f_LP_20261008_004000.fits`（旧 = `STACK_123frames_...`）。
         主体取自**源帧文件名**（`Light_<主体>_<曝光>s_...`，空格保留；取不到用项目名
         兜底、再退回 `stack`），滤镜取自参考帧 FILTER/FILT 头卡（兜底 `L`），N 为
         **实际参与叠加的帧数**（`len(aligns)`）。同时成品 FITS 头的 `OBJECT` 由写死
         占位 `"stack"` 改为写这个主体名（源帧头里本来有 `OBJECT` 仍以它为准）——
         Siril 认主体读的是头，只改文件名不解决问题。`out_prefix` 默认 `STACK`→`stack`。
         命名收口在 `product_base_name()`；与 `project_model.STACK_PRODUCT_RE` 必须
         成对修改（该正则已同步改）。
      v1.21.0 剔除与归一化针对性增强：
       ① Kappa-Sigma 两处改进（仅 stack_mode="kappa"；默认两处都不生效，输出与 v1.20.2
          逐位一致）：
          (a) 阈值可分侧：新增 kappa_low / kappa_high（留空=沿用 kappa，即原对称行为，
              逐位不变），判据 μ − κ_low·σ ≤ x ≤ μ + κ_high·σ —— 高侧收紧清热像素 /
              坏点 / 卫星轨迹，低侧放宽保住无平场时边缘的暗弱信号。新增 CLI
              --kappa-low / --kappa-high 与 FITS 头 KAPLO / KAPHI（写实际生效值）。
          (b) 稳健 σ：新增显式开关 robust_sigma（默认 False）。开时以中位数为起点、
              按 1.4826×MAD（沿帧轴逐像素）估 σ，用于压制**固定图案热像素**（旧口径下
              同一位点反复偏高会把均值与普通 σ 一起抬高，离群点反躲进 μ+κσ 里剔不掉；
              实测 20 帧中 8 帧热像素时阈值被抬到 μ+3σ≈6610，4000 的热像素一个都剔不掉，
              输出还偏高一倍）。**默认关**的原因：MAD 在星翼这种「带真实视宁度散布」的
              非高斯分布上比普通 σ 系统性偏小，会把星翼当真离群裁掉 —— 孔径测光实测亮星
              变暗约 2.8%（对称 κ=3）～ 7.5%（高侧 1.5），而素材里并无孤立热点可清，
              净收益为负。新增 CLI --robust-sigma 与 FITS 头 ROBUST。
          代价：仅开启 (b) 时每内存带多两次沿帧轴取中位（partition），单带耗时与峰值
          内存上升。
       ② 天光归一化新增**乘性档**（sky_norm_mode，默认 "add" 即 v1.19.0 行为逐位不变）：
          "mul" 时改用「基准 / 本帧」的增益缩放（增益夹在 SKY_GAIN_MIN..MAX），用于拉平
          **混滤镜**的透过率差（LP 帧天光与信号被整体压低，加性平移补不了）。代价：
          会改变目标绝对亮度、并同步放大低信号区的噪声 —— 故默认关、只在混滤镜时开。
          新增 CLI --sky-norm-mode 与 FITS 头 SKYNMODE；返回值新增 sky_norm_mode。
      v1.20.0 成品 FITS 头继承源帧天文卡（用户报「Siril 解析不成功」）：此前
          save_fits_stack / save_fits_stack16 是 fits.PrimaryHDU 从零新建头块，
          除 BZERO/BSCALE 与软件自己的处理参数外一无所有 —— 没有天体坐标
          （RA/DEC）、没有光学参数（FOCALLEN/XPIXSZ），Siril 的 plate solving
          找不到起点与像素尺度，直接失败。现从**参考帧**（REFIDX 那帧）读头，
          按两类抄进成品：字符串卡（OBJECT/IMAGETYP/FILTER/TELESCOP/INSTRUME/
          CREATOR/PRODUCER/OBSERVER/APERTURE）与数值卡（RA/DEC/FOCALLEN/
          XPIXSZ/YPIXSZ/XBINNING/YBINNING/GAIN/CCD-TEMP/SITELAT/SITELONG/
          FOCPOS…），另抄日期卡（DATE-OBS/DATE-EXP）。派生卡由本次堆栈给出：
          EXPTIME=单帧曝光、LIVETIME=单帧×参与帧数、STACKCNT=参与帧数、
          PROGRAM=生成软件。**源帧真值优先于软件占位值**（OBJECT 由 'stack'
          改为源帧的对象名，如 'V2119 Cygni' —— 用户确认此改动）。画幅裁剪时
          按 (CROPX, CROPY) 平移源帧的 XORGSUBF/YORGSUBF，保证坐标不偏；
          max 画幅不裁（CROPX=CROPY=0）时此段自动跳过。只抄源帧真有值的卡，
          缺哪条跳过哪条，不硬编、不造假值；读不到头则原样继续、不影响出图。
          成品头仍保留全部原有软件参数卡（COLORTYP/NCOMBINE/KAPPA/REFFRAME/
          PREVxxx 等），Siril 不认但不影响它解算。
      v1.20.2 「对齐报告不再跑完即消失」+「不再重复写副本」（配合 GUI v3.0.71）：
          用户反馈「对齐有报告，实际等于没有」。查实两处都是本引擎的锅：
          ① `clean_process_files()` 原来把 `out_reg`（对齐数据 / 报告 CSV）一并列进
             清理名单 —— 勾了「不保留过程文件」就把它删了。而这份 CSV 一人兼两职：
             既是给人看的「对齐报告」，又是**下次复用对齐矩阵的唯一输入**
             （复用条件就是「它还在」）。删掉 = 报告没了 + 复用永远命中不了。
             本版把它从清理名单移出，只清星点缓存（真·中间产物，大且可再生）。
          ② `save_report` 原来只在「报告路径恰好等于对齐数据路径」时才复用同一份，
             否则照写第二份内容一样的 CSV —— 用户看到的「报告」与「对齐数据」于是
             各是一份、容易被当成两件事。本版改为：**有对齐数据就直接指向它**，
             不另写副本；只有没给对齐数据（如堆栈页未指定 reg_out）才单独写一份。
          不改任何计算与成品内容，出图结果与 v1.20.1 完全一致。
      v1.20.1 失败原因「立刻进日志」（配合 GUI v3.0.69 修「堆栈失败被当成成功」）：
          本引擎出错时是**返回带 error 的结果 dict、不抛异常**，而调用方此前不看
          返回值 —— 于是「跑完却没有任何成品」时界面上一个字都没有，只能靠猜
          （内存？磁盘？）。本版在三条失败出口补 `_log()`：
          ① `run_stack()` 的兜底 except（读盘 / 对齐 / 分带 / 写盘的任何异常）；
          ② `_prepare()` 的兜底 except（读盘、星点检测、指向分段失败 —— 大批量
             「秒退且无产出」多半栽在这里）；
          ③ `_prepare()` 开头「没有可堆栈的帧」。
          只加日志，不改任何计算与返回值，出图结果与 v1.20.0 完全一致。
      v1.19.1 修正「参考帧星点数被写成 150」：star_pts 在 detect_align_stars() 里
          按亮度排序后被 max_stars（默认 150）截断，而参考帧日志打印的是截断后的
          长度——只要该帧星点多于 150，日志就恒显示 150，看不出参考帧到底多密。
          现在只在已选出的参考帧上、且仅当截断数已撞上 max_stars 上限时，临时放大
          max_stars 重检一次取真实检出数，日志改为「星点 N 个（参与匹配 M）」；
          未撞上限时截断数即真值，不做任何额外检测。手动参考帧未匹配时的候选列表
          同样在撞上限处标注「（已达上限 150，实际更多）」。
          不动星点缓存格式、进程池通路与对齐算法，关闭 / 不撞上限时行为与 v1.19.0
          完全一致。
      v1.19.0 新增「天光背景归一化」（可选参数 sky_norm，默认关闭；关闭时与 v1.18.0
      逐位一致）：
       ① 动机：大位移 / 多夜次 / 混滤镜数据里，成品各区域实际参与合成的帧子集不同，
          而各帧天光背景水平本就不同（实测 LP 帧天光 1189.9 ADU、IRCUT 帧 2191.6 ADU，
          比 1.842），叠加后左区与中心残留约 -19.8% 的平滑亮度落差（v1.18.0 已排除
          分母口径问题，落差全部来自帧子集的天光差）。
       ② 做法：合成前为每一帧估计一个标量天光水平，再把它加性平移到「全体帧估计值的
          中位数」这一统一基准。估计值取自画幅中心窗口（默认 256 行，ch<256 时取全高）
          内该帧有效区的逐通道 sigma-clipped 中位数（3σ × 3 轮，对亮星 / 星云结构不
          敏感）；窗口只 warp 一次、常量在全画幅一致，故不会在内存分带边界留下亮度
          台阶（逐带各估一次会因天光梯度产生带间条纹）。
       ③ 只做加法、绝不乘性缩放：目标相对背景的通量严格不变（平移不改变目标与其背景
          之差）；NaN（未覆盖 / 被 keep_mask 掩掉）像素保持 NaN，不产生新的无效像素；
          warp 失败帧仍按零值参与、不被平移到基准（保持原语义）。逐通道独立平移，
          滤镜造成的背景色偏随之被拉平，目标色比不受影响。
       ④ 关闭（默认）时 sky_shift 恒为 None，_finish_band 走原分支，与 v1.18.0 逐位
          一致；Kappa-Sigma 迭代 / 行带省内存 / 多进程 / min·cog·max 三种画幅口径一律
          不变。新增参数 sky_norm（bool，默认 False）、CLI --sky-norm、FITS 头 SKYNORM
          与 SKYBASE（本次采用的基准天光水平），返回值新增 sky_norm / sky_base。
      v1.24.0 堆栈进度改「真帧数」口径（用户 2026-10-12 截图反馈「进度提示有问题」；
      纯显示层 —— 算法、像素、返回字段、日志文本一律零改动）：
       ① 病灶：`_finish_band` 每处理完**一条带**就把全部参与帧再记一遍，于是
          「已完成 %d/%d 帧」的分子 = 已完带数 × 参与帧数、分母 = 参与帧数 × 总带数。
          实测 226 帧 / 16 带时显示「已完成 1356/3616 帧」：总共才 226 帧参与，却报
          已完成 1356 帧，与同一行的「参与叠加 226 帧」当场打架；且 1356/3616 恒等于
          6/16，与「内存分带 6/16」说的是同一件事（单位写「帧」也是错的，数的是帧次）。
       ② 改法：逐帧上报 —— 串行路径每 warp 完一帧、并行路径每取回一个 warp 结果就
          上报一次（收池由「整带收齐再报」改为逐帧）。文字改为
          「参与叠加 N 帧 ｜ 内存分带 x/y ｜ 本带已完成 k/N 帧」：k 只在本带内计数，
          故**永不超过参与帧数**，不再与全局帧数自相矛盾。
       ③ 同一处把 i / total 由「带」换算成「帧次」（i = 已 warp 的帧次，
          total = 参与帧数 × 总带数）——进度条由 16 级跳变改为逐帧平滑推进。
          调用方影响：进度卡（`astro_gui/pipeline.py`）此前用 i/total 显示
          「叠加输出 x/y 条带」，条带只在 GUI 自己有「带」概念时才对得上，故该处同步
          改报百分比；返回字段（bands / band_h / used / n_dropped …）与完成摘要没动。
       ④ 红线：进程池提交顺序、收池顺序（按最小编号带）、分带切分与合成顺序全部不变，
          故叠加数值与 v1.23.0 **逐位一致**；串行路径的 warp→combine 调用序也不变。
      v1.25.0 运行日志可读性（用户 2026-10-12 反馈「对齐堆栈页面的运行日志不够详细」；
      纯日志输出 —— 算法、像素、返回字段、缓存签名输入一律不变）：
       ① 分节：主流程按「读盘 · 星点检测 · 分段 / 对齐 / 画幅 · 分带堆栈 / 写出」插入
          分节标题行，每节结束报本节耗时，结尾报总耗时。复用外部 prep 时不重复打第一步。
       ② 逐帧对齐明细：对齐阶段每帧输出一行（星点 / 匹配 / 位移 / 旋转 / NCC / RMS /
          采用方法），失败帧另附原因与「已丢弃 / 按原始位置参与」。明细只走 log 回调，
          不进 rows、不进 CSV、不参与任何计算。
       ③ 红线：所有数值、行带切分、并发与收池顺序、进度上报、返回字段均与 v1.24.0
          逐位一致；界面侧时间戳由 stack_page_qt 自行添加（流水文件 applog 本就自带）。
      v1.26.0 分段进度上报（用户 2026-10-12 反馈「这个阶段 日志没显示，看不出来引擎在
      干嘛」；纯进度回调 —— 算法、像素、日志文案、返回字段一律不变）：
       ① `split_segments()` 新增可选参数 `on_step`，每比较一对相邻帧前回调一次
          `on_step("seg", 第几对, 总对数, "")`；`_prepare()` 把引擎进度口接进去。
          那次运行第一步耗时 145.1 s（星点检测 81 s + 分段 62 s），分段全程只有
          「段边界」一行、星点检测一行都没有，用户截图点名。
       ② 为什么单独开一个 kind（而不是塞进 load）：`load` 一帧一次、`seg` 一对一次，
          两者计数单位不同，混用会让界面的进度与预计剩余一起算错。
       ③ 红线：段划分结果、`solve_pair` 调用顺序与参数、日志行全部不变 —— 只是多了
          一次进度回调；调用方不传 `on_step` 时与 v1.25.0 完全一致（CLI 等零影响）。
      v1.27.0 内存预算比例可调 + 上限放开（用户 2026-10-12 要求「在全局设置里的性能
      里面增加一个入口，让用户决定内存用多少百分比」；选项默认值不变）：
       ① `auto_mem_budget_mb()` 新增可选参数 `frac`（None=沿用 MEM_AUTO_FRAC 0.60），
          夹到 MEM_AUTO_FRAC_MIN..MAX（0.10~0.95）；参数 `mem_auto_frac` 走
          `_prepare` / `run_stack` 两处自动推算点。**不传新参数时结果与 v1.26.0
          逐位一致**（默认仍是 60%）。
       ② 硬上限 8192MB → `MEM_MAX_MB` 32768MB（两处夹幅：normalize_params 的正数路径
          与 auto_mem_budget_mb 的自动路径）。原因：上限是「比例写死 60%」年代定的，
          比例可调后它成了天花板 —— 16GB 可用内存取 60% 本应 8.4GB 却被削到 8192，
          再往上调百分比毫无变化。日志在撞上限时补写「（已到上限 NMB）」。
       ③ 并行档位新增合法值 `custom`（自定义进程数，配 `parallel_workers` 使用）+
          PARALLEL_LEVEL_TEXT 对应文案；未给显式进程数时退化为物理核-1（原行为）。
       ④ 红线：分带高度、像素数值、返回字段、默认内存预算（60% / 8192MB 场景）全部
          不变；新增参数都可选，旧调用方（CLI 不带新参数）行为逐位一致。
      v1.28.0 画幅计算阶段补日志（用户 2026-10-12 反馈「引擎在做什么？为什么日志里没有
      显示，看不到进度」；纯日志 —— 像素、画幅、返回字段一律不变）：
       ① 第三步「画幅 · 分带堆栈」进入画幅计算**之前**先落一行「画幅计算：逐帧累加
          覆盖图（N 帧，原图 WxH）」，之后每 10% 落一行（带已用秒数）。
          原因：这段要逐帧跑 `valid_mask_for` 累加覆盖图，568 帧 / 2160x3840 视场下
          实测独占 **71 s**（v1.27.0 那次运行 21:12:25 → 21:13:36），全程既不 `_log`
          也不 `on_step` —— 用户截图时界面日志框停在「第三步」不动，误以为卡死。
       ② `canvas_mode="cog"` 还要**再跑一整轮**逐帧有效区重心统计，此前同样空白；
          现补「画幅计算：统计每帧有效区重心」+ 每 10% 一行。这轮是 cog 独有的，
          也正解释了为何 cog 的静默时长约为 min/max 的两倍。
       ③ 画幅算完补一行「画幅计算完成：耗时 X.Xs」，紧邻既有的「输出画幅」，
          便于一眼分清「画幅搜索本身」与「后面的分带堆栈」各占多久。
       ④ 红线：`keep_mask` / `x0,y0,x1,y1` / 画幅尺寸 / 像素数值 / 返回字段全部不变；
          新增的只是 3 类 `_log` 文案，调用方（GUI / CLI）零改动。
      v1.29.0 帧内背景压平（用户 2026-10-14 对齐「不平均的光害 3 条路」后选定；
      界面侧新增「天光归一化」5 档下拉：关闭 / 只做组 / 只做帧内 / 两者都做 / 全自动）：
       ① 新增 `_estimate_sky_planes()`：逐帧拟合帧内背景曲面，口径与识别引擎的
          「坡度 / 方向性」一致 —— 帧先按 `SKY_PLANE_DECIM`×4 降采样 warp，再在
          `SKY_PLANE_GRID`×5 网格内取 sigma-clipped 中位数（稳健，亮星 / 星云块不
          拉偏），最后最小二乘拟合多项式。`sky_flat_order=1` 用 [1, x, y]（倾斜
          平面，推荐），=2 用 [1, x, y, x², xy, y²]（平面+弯曲）；坐标按全画幅
          中心归一到 [-1, 1]，使系数与画幅尺寸无关。
       ② 曲面**零均值**：拟合后再减去它在参与块上的均值 —— 只压掉不平的部分，
          不改变该帧原本的亮度水平，避免引入新的帧间台阶（用户明确要求）。
       ③ 异常帧保护：曲面幅度超「本批幅度中位数 × `SKY_PLANE_MAX_FACTOR`(3.0)」的
          帧判为「大尺度星云被当成坡度」，该帧**跳过**帧内修正（系数置 0），编号
          写进日志。没有这道闸，含大面积星云的帧会被削薄（不可逆有损）。
       ④ 执行顺序**先帧内、后组**：`_estimate_sky_shifts()` 新增可选参数
          `planes` / `plane_order`，天光估计在「已压平」的图上做，与合成时一致；
          `_finish_band()` 里也是先减平面、再加/乘天光修正。
       ⑤ 新参数 `sky_flat`（bool，默认 False）与 `sky_flat_order`（int，默认 1，
          `normalize_params` 夹到 1~2）；CLI 新增 `--sky-flat` / `--sky-flat-order`；
          FITS 头新增 SKYFLAT / SKYFORD；返回值新增 sky_flat / sky_flat_order /
          sky_plane_skip。
       ⑥ 红线：`sky_flat=False`（默认）时，`sky_planes` 恒为 None，`_finish_band`
          走原分支、`_estimate_sky_shifts` 不做减法 —— **输出与 v1.28.0 逐位一致**。
          帧内修正只作用于 warp 后的像素，不改动任何源帧。
      1.30.0 分带合成的内存账重算（用户 2026-10-16 报「12219 帧不分段、画幅 max 并集
      2160x3840、并行激进 15 进程 → 未出图：MemoryError: Unable to allocate 402. MiB
      for an array with shape (12196, 16, 2160) and data type bool」）：
       ① 病根：分带内存只按「单带缓冲 × 6」估（本批 4823.6MB），而**并行进程数完全不
          进内存账**；主进程在合成一步同时压着「band_buf + 一整份 subs + 合成本身 4~6 份
          同尺寸临时数组」—— 崩的正是 `combine_band` 开头 `np.isfinite(data)` 那张
          (参与帧数 × 带高 × 带宽) 的 bool 表。此缺陷自 v1.16 分带并行起就存在。
       ② 合成改按列分块（`combine_chunk_cols`，单块目标 96MB）：输出像素在帧轴上各算
          各的、互不影响，故按列切块与整带**逐位一致**，只是临时数组降为块大小。
       ③ 不再攒一整带的 subs：收到一帧就按掩码 / 天光修正写进 `band_buf`（写的是互不
          重叠的第 k 行），主进程少留一份与 band_buf 等大的列表。
       ④ 分带前把主进程的整帧缓存（`FrameSource` 类级，额度 = 内存预算）清零让出来 ——
          它与分带缓冲是两笔独立开销，同时压着更容易顶爆。
       ⑤ 新增带高保险丝 `_shrink_band_h`：单带缓冲超过可用内存四成就逐次减半（下限
          4 行）—— 帧数特别大时 16 行地板自己就能吃光内存。带高只改切分、不改数值。
       ⑥ 红线：算法、像素数值、返回字段、日志文案一律不变 —— ②③④⑤ 只改「同一批数据
          怎么切、临时数组多大」，成品与 v1.29.0 **逐位一致**。
      1.31.0 内存上限不再写死（用户 2026-10-16：「内存使用上限肯定不能写死，应该看实际
      运行的电脑的物理内存大小和可用内存大小，不是每一台电脑的内存大小都是一样的」）：
       ① 废除写死常数 `MEM_MAX_MB = 32768`，改为**按本机物理内存总量动态推导**：
          新增 `total_memory_mb()`（探测物理内存总量，与 `available_memory_mb()` 同一
          套路：psutil → GlobalMemoryStatusEx.ullTotalPhys → /proc/meminfo）与
          `mem_ceiling_mb()`（= 物理内存总量 − 预留 2GB；探测失败回退保守值
          `MEM_CEILING_FALLBACK_MB`）。64GB / 96GB 的机器不再被一律削到 32GB。
       ② 预算口径本身不变，仍是「（可用 − 预留 2GB）× 比例」，只是把天花板从固定常数
          换成「本机物理内存 − 2GB」。两处夹幅（`normalize_params` 的正数路径与
          `auto_mem_budget_mb` 的自动路径）同步改；日志撞顶时写「（已到本机上限 NMB）」。
       ③ 自动档默认比例 `MEM_AUTO_FRAC` 0.60 → **0.90**（用户 2026-10-16 明确要求）。
          界面只存**档位**（`"auto"` = 跟随引擎默认），故档位表数值不用动，但 `"auto"`
          一档的显示文案要跟着改（见 `project_model/screen.py` 的 `MEM_PCT_VALUES`）。
       ④ 红线：分带高度、像素数值、算法、返回字段一律不变 —— 只改「预算这个数怎么封顶」。
          同一台机器若显式给了 `mem_budget_mb`（正数，不超本机物理内存）或显式给了比例
          0.60，结果与 v1.30.0 **逐位一致**；只有「自动档」因默认比例 0.60→0.90 而变化。

    1.31.1 2026-10-16  保命线纳入「整带回传结果」（第 11 次破例）
       ① 病根（20000 帧 × 16MB/帧 模拟实测查实）：并行路径一次把**整条带**的 warp 任务
          全部 submit，取回前每个任务的结果都驻留（`inflight[bi]` 列表 + 各自的结果），
          直到整带逐帧取完才释放 → 主进程峰值 = **单带缓冲 × 2 + 合成块**，而
          `_shrink_band_h` 只按「单带 × 1」跟 `BAND_SAFE_FRAC` 比，等于漏算了一份。
          实测：20000 帧、2900×2900、3 通道时每行带 664MB，保险丝把带高从 16 砍到 8、
          单带 5310MB，但真实峰值仍到 11247MB（可用 17976MB，靠机器内存够才没崩）。
       ② `_shrink_band_h()` 新增 `copies=1` 参数，比较时按「单带 × copies」；调用处把
          `resolve_parallel_workers()` 提到保险丝之前，`workers > 1` 时传 `copies=2`
          （串行路径不驻留回传结果，仍是 1 份，口径不变）。
       ③ 红线：只改「带高怎么切」，像素数值、算法、返回字段一律不变 → 成品与 v1.31.0
          **逐位一致**；帧数少的普通单（单带远小于可用内存四成）带高不变，行为完全相同。

    1.31.2 2026-10-16  对齐小图（smalls）不再整批常驻内存（第 12 次破例）
       ① 病根：为对齐校验算出来的高通小图（2160×3840 时 **1.98MB/帧**）由 `_prepare`
          逐帧算好后塞进一个普通 list，**整批一直留到运行结束**（堆栈阶段压根用不到），
          没有任何上限 —— 20000 帧就是 38.6GB，与并行档位 / 内存预算设置都无关。
          这是「不管内存多大都不能崩」这句话当前唯一的硬钉子。
       ② 新增 `SmallStore`（像 list 一样用：`len()` / `smalls[i]` / `... is None`）与
          `plan_smalls_store()`，按「放不放得进内存」三档走：
            · **mem**（总量 ≤ 可用内存 − 2GB）：全留内存 —— 与旧行为、旧速度完全一致；
            · **disk**（超出但盘够）：整批改写硬盘暂存（`过程文件目录/smalls_cache/`，
              一帧一个 float32 文件，**不压缩不降精度**），用到哪帧读哪帧；
            · **none**（盘用不了 / 空间不足）：什么都不存，由调用方既有的「取不到就
              到时现算」兜底。
          判据在检测开工前一次算清，不做跑到一半再切换；可用内存探测不到按「装不下」走。
       ③ 并行路径也改掉两处「整批小图压在父进程」的写法：星点检测子进程**自己写盘**
          （只回传星点），并行对齐的每个任务只带**暂存路径**、由子进程自己读回（读不到
          或现算档就在子进程里按源帧现算）—— 否则「一次全提交」会把刚省下的内存吃回去。
       ④ 分段与对齐的取数点不写法术：小图容器取不到值时返回 None，两处本来就有的
          「取不到就现算」分支自然接管；`split_segments` 新增可选 `recompute` 回调补上
          它此前缺的兜底（只保留最近两张，自己不成一笔新账）。
       ⑤ 新增「跑完即删」：小图暂存是纯中间产物，成功 / 失败 / 中止都清（`_drop_smalls_temp`，
          与 `clean_process` 开关无关；逐段堆栈在整批结束后统一清）。对齐阶段一结束
          （进分带之前）就把手上这份放掉。
       ⑥ 顺带补一个边角：带高保险丝依赖的可用内存两次探测都失败时，回退用**物理内存
          总量**，不再「原样返回」而让保险丝整个失效。
       ⑦ 红线：小图仍由同一段代码、从同一帧算出（现算档也一样），故三种档位的成品与
          v1.31.1 **逐位一致**，代价只是「多读一遍盘」；内存档（普通批次）行为、速度、
          日志都看不出变化。

    1.31.3 2026-10-16  亮度图改「两次 np.maximum」（第 13 次破例）
       ① 病根：`frame_luma()` 由 `np.max(hwc[:, :, :3], axis=2)` 取通道最大值。沿轴的
          归约走的是通用算子，2160×3840×uint16 实测 **185.9ms/帧**；而检测阶段**每帧**
          都要取一次亮度（子进程里紧跟读帧之后），12000 帧就是约 37 分钟纯等这一行。
       ② 改成两次 `np.maximum` 串联（`max(max(R,G),B)`，整块向量化）：同机同样本实测
          **19.1ms/帧**，约 9.7 倍。语义完全相同 —— 都是「三个通道逐像素取最大」。
       ③ 红线：整数 / 浮点、NaN 传播、非连续内存（CHW 经 moveaxis 成的 HWC）、
          C=1 / 3 / 4 共七种形状全部**逐位一致**（比对 `np.ascontiguousarray(...).tobytes()`
          与 NaN 掩码）；返回仍是新数组（非视图）、dtype 不变 → 星点、对齐、成品一律
          与 v1.31.2 **逐位一致**，只快不改数。

    1.31.4 2026-10-18  对齐增强：残差场局部修正治星点发胖（第 14 次破例）
       背景：LBN 576 实测（12570 帧跨 11 夜，AIF 1.19.5 vs Siril 1.4.4 同帧数）——
       AIF 星点 FWHM 3.52px vs Siril 2.89px（胖 18%）。根因：全局相似变换（4 自由度）
       校不掉「场旋在天区不同位置偏移不同」的位置相关残差（2.5px 内仅 11% 的星能匹配）。
       ① 残差场局部修正（local_warp，默认开）：RANSAC 后用内点星残差按源坐标系分箱
          8×8 网格（每格中位数、裁剪 ±3px），warp 走 remap：采样位置 = M⁻¹p − L⁻¹@e。
          合成验证（偏心切向残差 2.5px）：星点位置误差 2.32px → 0.55px（改善 76%）。
          画布计算四边内缩 2px；FITS 头 LOCALWRP / LOCALN。
       ② 对齐质量筛选（quality_filter，默认开）：堆栈前剔除 RMS > max(中位×2.5, 2.5px)
          的帧；FITS 头 QUALFLT。
       ③ 迭代精修（refine，默认关）：RANSAC 后用全部内点再拟合一轮取 RMS 更小者；
          FITS 头 REFINE。
       ④ 旋转上限 8° → 15°（上限放宽到 45°）、星点数上限 150 → 400（放宽到 5000）。
       ⑤ 对齐档位默认 chain → parallel（残差不累积、可多进程；老项目存 chain 的照旧）。
       ⑥ 镜头畸变模型（桶形/枕形、TPS）：用户明确待定，未做。

    1.31.5 2026-10-19  治星点发胖的真凶：两处双线性插值（第 15 次破例）
       背景：v1.31.4 上线后复测 LBN 576（V2 10618 帧 vs Siril 12368 帧，同天区
       配准 RMS 0.11px、逐像素相关 0.9995）——星点一点没变瘦（3.35 vs 2.76），
       说明「场旋位置相关残差致胖」不是主因。查 Siril 源码（1.4.4，librtprocess）
       后定位到两处插值：
       ① 去马赛克（demosaic_quality，默认开）：
          OpenCV 的 cvtColor(COLOR_Bayer*2BGR) 是**双线性**。合成星场实测（真值
          FWHM 2.75px）：双线性 → 亮度 3.23（+0.48px）、R +0.56、B +0.54，而 G
          只 +0.25 —— 这正是实测 V2「R 3.66 / G 3.18 / B 3.52 三通道不齐」的来源。
          改用 Malvar-He-Cutler（ICASSP 2004）固定 5x5 核 → 亮度 2.74（+0.14px），
          三通道齐平。Siril 走的是 librtprocess 的 RCD（更高阶，但 MHC 已回收大部分）。
       ② 对齐重采样（warp_interp，默认 lanczos4）：
          cv2.warpAffine/remap 原来用 INTER_LINEAR，在「平移+旋转」下单次重采样
          就固定加宽 0.19~0.21px（与角度无关）；Lanczos4 只 +0.00~0.03px。
       账目闭合：Siril 2.760 + 0.473（去马赛克）+ 0.190（重采样）= 3.423，
       实测 V2 3.460，残差 0.04px。FITS 头 DEBAYALG / WARPINT。
       ③ 已排除（均为实测）：叠加/kappa/合成（整像素输入 +0.8%）、局部残差修正
          （开关无差别）、半分辨率找星（误差被 400 星最小二乘平均）、场旋/畸变/
         拖线（孤立星 elong 1.095 vs 1.086）、帧数（16→1024 帧结果稳定）、
          按噪声加权（账目已闭合，不需要）。

    1.31.6 2026-10-19  内存预算补上「去马赛克峰值」这一笔（第 16 次破例）
       背景：v1.31.5 把去马赛克换成 Malvar-He-Cutler，实测（2160x3840x3、GRBG）
       单次峰值分配 **379.7MB**，是旧 OpenCV 双线性（189.8MB）的两倍 —— 而这
       笔钱**不在任何预算里**：`resolve_parallel_workers()` 只按核数定进程数，
       `_shrink_band_h()` 与 `compute_bands_in_flight()` 用的都是**整机**可用内存。
       12 进程等于凭空多出 4.6GB，内存小的机器会开始换页，反而更慢。
       改法（只动「预算怎么扣」，三处）：
       ① 新增 `DEBAYER_PEAK_COPIES=4.0` 与 `_debayer_extra_mb()`：按「画幅 float32
          输出 × 4 份」估单进程瞬时峰值（实测 379.7MB / 95.3MB = 4.0）；非 Bayer
          帧、或 `demosaic_quality=False` 走双线性时返回 0。
       ② `_shrink_band_h()` 新增 `extra_mb`：保险丝上限先让出这笔再比带缓冲；
       ③ `compute_bands_in_flight()` 新增 `extra_mb`：并发带数同理（否则带高降了
          L 会补回来，主进程照旧把可用内存分光）。
       ④ 调用处乘进程数传入，并在日志里报「为 N 个进程各留 X MB」。
       红线：只改带怎么切、带并发几份 —— **像素数值、算法、返回字段一律不变**；
       帧数少的普通单（单带远小于上限）带高与并发带数都不变，行为完全相同。

    1.31.7 2026-10-19  内存预算的三处系数统一读用户设置（第 17 次破例）
       背景：用户指出「物理内存够用就尽量用起来，全局设置里不是能调高吗」——
       查下来「内存预算」（设置页 40%~90%，默认自动=90%）**只有一处**在读：
       `auto_mem_budget_mb(frac=)` 定单带预算 → `_band_height` 定带高。而
       `_shrink_band_h()` 用写死的 `BAND_SAFE_FRAC=0.40`、`compute_bands_in_flight()`
       用写死的 `* 0.5`。于是在大项目上，用户选 90%，实际只用掉 40%/50%，
       剩下那份物理内存白放着（也正是用户看到的「内存还有富余，带却切得很碎、
       并发只有 1 带」）。
       改法：
       ① 新增 `_mem_frac(p)`：从 `mem_auto_frac` 取同一个比例（None→90%，
          夹到 0.10~0.95），**唯一出口**；
       ② `_shrink_band_h(frac=...)`：额度 =（可用内存 − 预留）× frac − extra_mb，
          与 `auto_mem_budget_mb` 同口径（原先是 可用 × 0.40，既没减预留也没读设置）；
          `frac=None` 时仍用 0.40 兜底（老脚本 / 直接调用）；
       ③ `compute_bands_in_flight(frac=...)`：并发带数用同一比例替代 `* 0.5`；
       ④ 两个调用处都传 `frac=_mem_frac(p)`，日志加「内存预算按 N% 分配」。
       红线：只改**额度算法**，切分结果仍只影响带数/并发带数，像素数值与成品
       逐位不变；`frac=0.40` 的老机器行为与改动前一致（只多减了 2GB 预留）。
       注：进程数（`resolve_parallel_workers`）**故意不动** —— 实测本机 12 进程
       比 6 进程慢 8%（内存带宽饱和），加进程不等于更快。"""


from __future__ import annotations

import argparse
import csv
import json
import math
import os
import re
import shutil
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed

import numpy as np
import cv2

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

try:
    import astro_image_filter as af
except Exception:                                   # 独立运行时的兜底
    af = None

__version__ = "1.31.7"


# --------------------------------------------------------------------------- #
# 参数默认值（GUI / CLI / 配置文件共用一套口径）
# --------------------------------------------------------------------------- #

DEFAULTS = {
    # 对齐
    "align_mode": "similarity",   # similarity=平移+旋转+缩放（推荐）；translation=纯平移
    "ref_mode": "best",           # best=星点最多的帧（默认）；cover=覆盖优先（帧数最多的段内取）；
                                  # first=首帧；middle=中间帧；manual=手动指定（见 ref_frame）
    "ref_frame": "",              # ref_mode=manual 时指定参考帧：整批 1-based 序号（如 "37"）
                                  # 或文件名（可只给片段，忽略大小写）
    "max_stars": 400,             # 参与匹配的最亮星点数（v1.31.4：150→400，
                                  # 星点在图上分布更均匀、边缘拟合更准）
    "star_sigma": 6.0,            # 星点检出阈值（背景噪声 sigma 倍数）
    "star_min_area": 3,           # 星点最小像素面积
    "star_max_area": 800,         # 星点最大像素面积
    "neighbor_stars": 6,          # 每颗星的最近邻数（构建三角形用）
    "max_tris": 800,              # 每帧最多保留的三角形数（按最长边择优）
    "match_tol": 0.015,           # 三角形形状描述子匹配容差（比值空间）
    "min_pairs": 8,               # 判定对齐成功所需最少匹配星点对数
    "ransac_px": 2.0,             # RANSAC 重投影阈值（像素）
    "ransac_cand_max": 400,       # 送入 RANSAC 的候选点对上限（按投票数取前 N）
    "scale_min": 0.85,            # 允许的缩放下限（合理性校验）
    "scale_max": 1.18,            # 允许的缩放上限
    "max_rot_deg": 15.0,          # 允许的最大旋转角（度）（v1.31.4：8→15，
                                  # 跨夜长焦距场旋常超 8°，超限帧原本回退纯平移＝没校旋转）
    "min_ncc": 0.55,              # 对齐校验：高通降采样 NCC 最低通过值
    "drop_failed": True,          # 对齐失败的帧是否剔除（False 则按原始位置堆栈）
    # v1.31.4 三项对齐增强（默认值见下；全局设置页「堆栈对齐参数」可改）：
    "local_warp": True,           # 残差场局部修正：全局变换拟合后用内点星残差建
                                  #       位移图，逐帧局部微调 —— 治「场旋在天区不同
                                  #       位置偏移不同」的位置相关残差（星点被抹开）
    "local_grid": 8,              # 残差场网格边数（8=8x8=64 格，双线性插值）
    "local_max_px": 3.0,          # 单格残差修正量上限（像素），防过拟合
    "quality_filter": True,       # 对齐质量筛选：堆栈前剔除 RMS 残差超标的帧
    "quality_rms_factor": 2.5,    # 剔除阈值 = 中位 RMS x 此倍数（同时不低于 2.5px）
    "refine": False,              # 迭代精修：RANSAC 后再用内点星迭代一轮
                                  #       （引擎内部已有 LM 精修，默认关）
    "segment_mode": "largest",    # largest=自动分段后堆最大段；off=不分段（全部帧对同一参考帧）
    "seg_index": 0,               # >0 时堆第 N 段（1-based），优先于 segment_mode
    # 堆栈
    "stack_mode": "kappa",        # kappa=Kappa-Sigma 均值（推荐）；mean=均值；median=中位数
    "kappa": 3,                   # Kappa 倍数（默认 3σ）
    "kappa_iters": 2,             # Kappa-Sigma 迭代轮数
    # v1.21.0 非对称剔除阈值（可选，留空=沿用 kappa 的对称阈值）：
    # 高侧收紧清掉热像素 / 坏点 / 卫星轨迹，低侧放宽保住无平场时边缘的暗弱信号
    "kappa_low": None,            # 低侧倍数（None=用 kappa）；60s 无暗场建议 3.0
    "kappa_high": None,           # 高侧倍数（None=用 kappa）；60s 无暗场建议 2.0
    # v1.21.0 稳健 σ（默认关）：False=均值起点 + 普通 σ（与 v1.20.2 逐位一致）；
    # True=中位数起点 + 1.4826×MAD，压制固定图案热像素。⚠️ 会把星翼当真离群裁掉
    # （亮星测光暗约 3%），素材无孤立热点时不要开
    "robust_sigma": False,
    # v1.19.0 天光背景归一化（默认关闭；关闭时与 v1.18.0 逐位一致）
    "sky_norm": False,            # True=合成前逐帧估计天光背景（中心窗口内 sigma-clipped
                                  # 中位数）并归一化到全体帧中位基准，消除大位移 /
                                  # 多夜次 / 混滤镜造成的区域亮度台阶
    # v1.21.0 归一化方式：add=加性平移（默认，保目标相对通量，与 v1.19.0 逐位一致）；
    # mul=乘性缩放（连混滤镜透过率差一起拉平，代价是改变目标绝对亮度、放大低信号噪声）
    "sky_norm_mode": "add",
    # v1.29.0 帧内背景压平（默认关闭；关闭时与 v1.28.0 逐位一致）
    "sky_flat": False,            # True=合成前逐帧拟合低阶背景曲面（网格稳健中位数 +
                                  # 最小二乘）并在合成时减掉，压平帧内光害坡度
    "sky_flat_order": 1,          # 1=倾斜平面（默认，对应识别引擎「方向性」小的规整倾斜）；
                                  # 2=平面 + 弯曲（能修拱形 / 碗形背景，更易贴到星云尺度）
    # v1.16：内存预算自助 —— 0 表示「启动时按本机可用物理内存自动推算」（预留 2GB、
    # 取可用量的比例，v1.31.0 起默认 90%）；显式给正数则沿用原值（旧配置 / 手动压测兼容），
    # 范围 64..本机物理内存−2GB（v1.31.0 起上限不再写死；原 MEM_MAX_MB=32768）
    "mem_budget_mb": 0,           # 单带处理的内存预算（MB）；0=自动（探测可用物理内存）
    # v1.27.0：自动档的比例（None=用 MEM_AUTO_FRAC，v1.31.0 起默认 0.90）。界面
    # 「全局设置 → 性能 → 内存预算」传 0.40~0.90；只在 mem_budget_mb<=0 时起作用。
    "mem_auto_frac": None,        # 自动预算取「可用 − 预留」的比例；None=默认 0.90
    # v1.16 性能自适应：并行档位 / 进程数 / GPU 旁路（详见文件头 v1.16.0 修订记录）
    "parallel_level": "balanced",  # eco=省电（单进程）/ balanced=均衡（物理核-1，默认）/
                                   # aggressive=激进（逻辑核-1）/ custom=自定义（配合
                                   # parallel_workers，v1.27.0 起界面可选）
    "parallel_workers": 0,        # 手动指定进程数（>0 时优先于 parallel_level；0=按档位自动）
    "parallel_enable": True,      # 并行总开关（False=强制串行：对照实测 / 排障用）
    "gpu_accel": "auto",          # auto=有 CUDA 设备才走 GPU，否则静默回退 CPU；
                                  # force=允许 OpenCL 旁路；off=只用 CPU
    # v1.17 对齐档位（详见文件头 v1.17.0 修订记录）
    # v1.31.4：默认改 parallel —— LBN 576 实测（12570 帧跨 11 夜）链式逐帧复合会把
    # 对齐残差逐帧累积（星点被抹开、FWHM 3.52px vs Siril 2.89px）；parallel 每帧
    # 独立对参考帧解算、帧间零依赖，残差不累积，且可多进程全并行（速度也更快）。
    # 代价：大位移 / 星点稀少的帧失去链式回退，可能多判几帧对齐失败（由 drop_failed
    # 与对齐质量筛选兜底）。要逐位复现历史结果可手动改回 chain。
    "align_strategy": "parallel",  # parallel=并行（默认）：每帧独立对同一参考帧解算，
                                  #       帧间零依赖、可多进程全并行、残差不累积；
                                  # chain=链式：逐帧先直接匹配参考帧、失败再链式匹配
                                  #       上一成功帧，逐位与历史结果一致，只能串行
    "crop": True,                 # 自动裁掉对齐后无共同数据的边缘
    "canvas_mode": "min",         # 画幅策略：min=全体帧公共交集（默认，每像素都用满全部帧）；
                                  #          max=全体帧并集（画幅最大，边缘按实际覆盖到的帧合成）；
                                  #          cog=重心（尺寸取最大全覆盖矩形，位置对准全体帧有效区重心）
    "min_cover": 1,               # canvas_mode=max 时，覆盖帧数低于此值的边缘不输出（1=保留全部并集）
    "seg_min_frac": 0.8,          # 分段判据：加入新帧后段内公共交集（宽或高）低于原图的此比例即切段；
                                  # 0=关闭该约束（退化为只判相邻帧能否对齐）
                                  # v3.0.98：0.5 -> 0.8，与界面控件默认 / 项目默认 / CLI 四处统一
    # 彩色
    "debayer": True,              # 单通道 Bayer 原始帧按 BAYERPAT 去马赛克（须在 warp 前）
    "bayer_pattern": "auto",      # auto=读 FITS 头 BAYERPAT；none=关闭；也可强制 GRBG/RGGB/BGGR/GBRG
    "demosaic_quality": True,     # v1.31.5：True=Malvar-He-Cutler 5x5 高质量核（锐）；
                                  #           False=OpenCV 双线性（快，星点胖约 0.5px）
    "warp_interp": "lanczos4",    # v1.31.5：lanczos4=对齐重采样用 Lanczos4（锐，默认）；
                                  #           linear=双线性（快，旋转下固定加宽 0.19px）
    # 输出
    "out_dir": "",                # 输出目录（空=源帧所在文件夹，不另建子目录）
    "out_prefix": "stack",        # 输出文件名前缀（v3.0.96 起固定小写开头）
    "name_target": "",            # 成品名里的主体兜底（源帧文件名取不到时用；空=退回 stack）
    "save_fits": True,
    "save_fits16": True,          # 另存 16 位整数 FITS（Siril / ASIFitsView 通用）
    "fits16_scale": 0.0,          # 16bit 标度：0=自动（保持源帧 ADU；峰值超 65535 才压缩）
    "save_png": True,
    "save_report": True,
    "png_asinh": 10.0,            # 预览 asinh 拉伸强度（0=线性；越大暗部提得越猛）
    "png_lo_mode": "auto_sigma",  # 预览黑点口径（v1.15 方案 D）：auto_sigma=各通道中位-lo_sigma×σ
    "png_lo_sigma": 2.8,          # auto_sigma 口径的稳健 σ 倍数（v1.15 方案 D；越小越黑）
    "png_lo_pct": 0.25,           # pct 口径的黑点分位（历史口径，auto_sigma 时不生效）
    "png_hi_pct": 99.0,           # 预览白点分位（v1.15 方案 D：99.5 → 99.0）
    "png_neutralize": True,       # 预览按通道黑点做背景中性化（去天光/LP 色偏，色比不动）
    "png_gain": 1.0,              # 预览亮度增益（线性域倍数；UI 的 EV 换算成 2^EV，1.0=不提亮）
    # 对齐数据复用 / 星点缓存（v1.10，可选，默认全部关闭：不写多余文件）
    # 过程文件默认落「源帧文件夹\process_files」（v1.13 起为子目录，不跟随 out_dir），
    # 便于就地清理 / 二次复用；process_dir 可改成任意目录
    "star_cache": False,          # 复用并保存星点缓存：命中帧跳过读盘与星点检测
    "star_cache_path": "",        # 缓存文件路径（空=过程文件目录/<out_prefix>_星点缓存.npz）
    "reg_out": "",                # 把本次对齐数据（每帧变换矩阵+统计）写入该 CSV；
                                  # 只给文件名时写过程文件目录
    "reg_in": "",                 # 复用该 CSV 的对齐数据，跳过逐帧对齐（只重做 warp/画幅/堆叠）；
                                  # 只给文件名时先在过程文件目录找（兼容旧的源帧根目录）
    "compute_only": False,        # 只算对齐数据（配 reg_out），不 warp、不出成品
    # 过程文件目录 / 清理（v1.13）
    "process_dir": "",            # 过程文件目录（空=源帧文件夹\process_files；填了=直接用该目录）
    "clean_process": False,       # 整批结束后删除本次生成的过程文件（星点缓存 / 对齐数据 / 对齐报告）
}

_INT_KEYS = ("max_stars", "star_min_area", "star_max_area", "neighbor_stars",
             "max_tris", "min_pairs", "kappa_iters", "mem_budget_mb", "ransac_cand_max",
             "seg_index", "min_cover", "parallel_workers", "sky_flat_order")
_FLOAT_KEYS = ("star_sigma", "match_tol", "ransac_px", "kappa", "scale_min", "scale_max",
               "max_rot_deg", "min_ncc", "png_asinh", "png_lo_pct", "png_hi_pct",
               "png_lo_sigma", "kappa_low", "kappa_high", "mem_auto_frac",
               "seg_min_frac", "fits16_scale", "png_gain")


def default_params():
    return dict(DEFAULTS)


def normalize_params(params):
    """把外部传入的参数归一化：类型纠正 + 非法值回退默认。"""
    p = dict(DEFAULTS)
    for k, v in (params or {}).items():
        if k not in p:
            continue
        try:
            if k in _INT_KEYS:
                p[k] = int(float(v))
            elif k in _FLOAT_KEYS:
                p[k] = float(v)
            elif isinstance(p[k], bool):
                p[k] = (v.strip().lower() not in ("0", "false", "no", "off", "")
                        if isinstance(v, str) else bool(v))
            else:
                p[k] = str(v)
        except (TypeError, ValueError):
            continue
    if p["align_mode"] not in ("similarity", "translation"):
        p["align_mode"] = "similarity"
    if p["stack_mode"] not in ("kappa", "mean", "median"):
        p["stack_mode"] = "kappa"
    if p.get("sky_norm_mode") not in ("add", "mul"):
        p["sky_norm_mode"] = "add"
    # v1.29.0：帧内曲面阶数只认 1（倾斜平面）/ 2（平面+弯曲），其余一律回 1
    p["sky_flat_order"] = 1 if int(p.get("sky_flat_order") or 1) < 2 else 2
    if p["ref_mode"] not in ("best", "cover", "first", "middle", "manual"):
        p["ref_mode"] = "best"
    p["ref_frame"] = str(p["ref_frame"] or "").strip().strip('"').strip("'")
    if p["segment_mode"] not in ("largest", "off"):
        p["segment_mode"] = "largest"
    if p["canvas_mode"] not in ("min", "max", "cog"):
        p["canvas_mode"] = "min"
    p["star_cache_path"] = str(p["star_cache_path"] or "").strip()
    p["reg_in"] = str(p["reg_in"] or "").strip()
    p["reg_out"] = str(p["reg_out"] or "").strip()
    p["process_dir"] = str(p["process_dir"] or "").strip().strip('"').strip("'")
    if p.get("compute_only") and p.get("clean_process"):
        # 「只算对齐」模式的唯一产物就是那份对齐数据，清理它等于把结果删掉：忽略清理开关
        p["clean_process"] = False
    p["seg_index"] = max(0, min(999, p["seg_index"]))
    p["min_cover"] = max(1, min(9999, p["min_cover"]))
    p["seg_min_frac"] = max(0.0, min(0.95, p["seg_min_frac"]))
    p["fits16_scale"] = max(0.0, min(1000.0, p["fits16_scale"]))
    p["bayer_pattern"] = str(p["bayer_pattern"] or "auto").strip().upper()
    if p["bayer_pattern"] not in ("AUTO", "NONE", "GRBG", "RGGB", "BGGR", "GBRG"):
        p["bayer_pattern"] = "AUTO"
    p["max_stars"] = max(8, min(5000, p["max_stars"]))   # v1.31.4：上限 1000→5000
    p["max_rot_deg"] = max(1.0, min(45.0, float(p["max_rot_deg"])))  # v1.31.4
    for _k in ("local_warp", "quality_filter", "refine"):
        p[_k] = bool(p.get(_k, True if _k != "refine" else False))
    p["local_grid"] = max(2, min(16, int(p.get("local_grid", 8) or 8)))
    p["local_max_px"] = max(0.5, min(10.0, float(p.get("local_max_px", 3.0) or 3.0)))
    p["quality_rms_factor"] = max(1.2, min(10.0, float(
        p.get("quality_rms_factor", 2.5) or 2.5)))
    p["min_pairs"] = max(4, min(200, p["min_pairs"]))
    p["neighbor_stars"] = max(2, min(12, p["neighbor_stars"]))
    p["kappa"] = max(0.5, min(10.0, p["kappa"]))
    p["kappa_iters"] = max(1, min(5, p["kappa_iters"]))
    # v1.21.0：非对称阈值（None=沿用 kappa，保持原对称行为）；给值则夹到与 kappa 同区间
    for _k in ("kappa_low", "kappa_high"):
        if p.get(_k) is not None:
            p[_k] = max(0.5, min(10.0, float(p[_k])))
    # v1.16 性能自适应：内存预算（0=自动推算，正数=沿用原值并夹幅）、并行档位 / 进程数
    # 与 GPU 旁路。自动推算在 _prepare 启动时执行（那时才探测本机可用物理内存）。
    p["mem_budget_mb"] = 0 if p["mem_budget_mb"] <= 0 else max(
        64, min(mem_ceiling_mb(), p["mem_budget_mb"]))
    # v1.27.0：自动档比例（None=引擎默认，v1.31.0 起为 90%），夹到 MEM_AUTO_FRAC_MIN..MAX
    _mfrac = p.get("mem_auto_frac", None)
    if _mfrac is None:
        p["mem_auto_frac"] = None
    else:
        try:
            p["mem_auto_frac"] = max(MEM_AUTO_FRAC_MIN,
                                     min(MEM_AUTO_FRAC_MAX, float(_mfrac)))
        except (TypeError, ValueError):
            p["mem_auto_frac"] = None
    p["parallel_level"] = str(p["parallel_level"] or "balanced").strip().lower()
    if p["parallel_level"] not in ("eco", "balanced", "aggressive", "custom"):
        p["parallel_level"] = "balanced"
    p["parallel_workers"] = max(0, min(64, int(p["parallel_workers"])))
    p["gpu_accel"] = str(p["gpu_accel"] or "auto").strip().lower()
    if p["gpu_accel"] not in ("auto", "force", "off"):
        p["gpu_accel"] = "auto"
    # v1.17 对齐档位：parallel=对齐全并行（v1.31.4 起为默认）；chain=链式（逐位与旧结果一致）
    p["align_strategy"] = str(p["align_strategy"] or "parallel").strip().lower()
    if p["align_strategy"] not in ("chain", "parallel"):
        p["align_strategy"] = "parallel"
    # v1.15：预览黑点口径（auto_sigma=各通道中位-lo_sigma×σ，方案 D；pct=历史低分位）
    if str(p["png_lo_mode"]) not in ("auto_sigma", "pct"):
        p["png_lo_mode"] = "auto_sigma"
    p["png_lo_sigma"] = max(0.0, min(10.0, p["png_lo_sigma"]))
    # v1.31.5：去马赛克质量 / 对齐重采样插值
    p["demosaic_quality"] = bool(p.get("demosaic_quality", True))
    p["warp_interp"] = str(p.get("warp_interp") or "lanczos4").strip().lower()
    if p["warp_interp"] not in ("lanczos4", "linear"):
        p["warp_interp"] = "lanczos4"
    return p


# --------------------------------------------------------------------------- #
# 性能自适应：内存探测 / 并行档位 / GPU 旁路 / 多进程工作单元（v1.16）
# --------------------------------------------------------------------------- #

MEM_RESERVE_MB = 2048      # 自动推算内存预算时留给系统 / 桌面 / GUI 的余量
MEM_AUTO_FRAC = 0.90       # 自动预算取「可用 - 预留」的**默认**比例（界面可覆盖，见下）
# v1.27.0：比例可由界面指定（全局设置 → 性能 → 内存预算），并放开硬上限。
# v1.31.0：默认比例 0.60 → 0.90（用户 2026-10-16 明确要求）；同时**废除写死的上限
# 常数 MEM_MAX_MB(32768)** —— 每台机器内存不同，上限改由 mem_ceiling_mb() 按本机
# 物理内存总量动态推导（物理内存 − 预留 2GB）。64GB / 96GB 机器不再被一律削到 32GB。
MEM_AUTO_FRAC_MIN = 0.10   # 比例夹幅（界面给 40%~90%，这里留更宽的余量给 CLI）
MEM_AUTO_FRAC_MAX = 0.95
MEM_CEILING_FALLBACK_MB = 8192  # 物理内存总量探测失败时的保守上限（原写死的 32768）
MEM_FALLBACK_MB = 512      # 探测失败时的保守回退值（= v1.15.1 的历史写死值）

PARALLEL_LEVEL_TEXT = {
    "eco": "省电（单进程，占用最低）",
    "balanced": "均衡（物理核-1 进程，默认）",
    "aggressive": "激进（逻辑核-1 进程，吃满 CPU）",
    "custom": "自定义（用界面指定的进程数）",     # v1.27.0
}
GPU_BACKEND_TEXT = {"cpu": "CPU（回退）", "cuda": "CUDA", "opencl": "OpenCL"}

# v1.17 对齐档位口径（GUI 下拉 / 日志 / FITS 头注释共用）
ALIGN_STRATEGY_TEXT = {
    "chain": "链式（默认：逐帧依赖上一成功帧，逐位与历史结果一致，只能串行）",
    "parallel": "并行（每帧独立对同一参考帧解算，可多进程全并行；大位移 / 星点稀少时精度可能略降）",
}
ALIGN_STRATEGY_TRANSFORM = {"chain": "prev-chain", "parallel": "ref-only"}


def physical_core_count():
    """物理核数（优先复用 astro_image_filter 的实现，兜底逻辑核折半）。"""
    try:
        if af is not None and hasattr(af, "cpu_physical_cores"):
            n = int(af.cpu_physical_cores())
            if n > 0:
                return n
    except Exception:
        pass
    try:
        n = int(os.cpu_count() or 2)
    except Exception:
        n = 2
    return max(1, (n // 2) if n > 2 else n)


def logical_core_count():
    """逻辑核数（含 SMT 线程）。"""
    try:
        return max(1, int(os.cpu_count() or 1))
    except Exception:
        return 1


def available_memory_mb():
    """当前可用物理内存（MB）；探测不到返回 None（调用方走保守回退）。

    只读探测，不加载第三方依赖、不改动系统状态：
    ① psutil（未装则跳过）→ ② Windows kernel32.GlobalMemoryStatusEx →
    ③ Linux /proc/meminfo MemAvailable。
    """
    try:
        import psutil
        return max(0, int(psutil.virtual_memory().available) // (1024 * 1024))
    except Exception:
        pass
    if os.name == "nt":
        try:
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong),
                            ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            st = _MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return max(0, int(st.ullAvailPhys) // (1024 * 1024))
        except Exception:
            pass
    else:
        try:
            with open("/proc/meminfo", "r") as fh:
                for line in fh:
                    if line.startswith("MemAvailable:"):
                        return max(0, int(line.split()[1]) // 1024)
        except Exception:
            pass
    return None


def total_memory_mb():
    """本机物理内存总量（MB）；探测不到返回 None。

    v1.31.0：内存预算上限改由本机物理内存决定（不再写死常数），需要的是「总量」而非
    「可用量」。探测顺序与 `available_memory_mb` 完全一致：① psutil →
    ② Windows kernel32.GlobalMemoryStatusEx.ullTotalPhys → ③ Linux /proc/meminfo
    MemTotal。只读探测，不加载额外依赖、不改动系统状态。
    """
    try:
        import psutil
        return max(0, int(psutil.virtual_memory().total) // (1024 * 1024))
    except Exception:
        pass
    if os.name == "nt":
        try:
            import ctypes

            class _MEMORYSTATUSEX(ctypes.Structure):
                _fields_ = [("dwLength", ctypes.c_ulong),
                            ("dwMemoryLoad", ctypes.c_ulong),
                            ("ullTotalPhys", ctypes.c_ulonglong),
                            ("ullAvailPhys", ctypes.c_ulonglong),
                            ("ullTotalPageFile", ctypes.c_ulonglong),
                            ("ullAvailPageFile", ctypes.c_ulonglong),
                            ("ullTotalVirtual", ctypes.c_ulonglong),
                            ("ullAvailVirtual", ctypes.c_ulonglong),
                            ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]

            st = _MEMORYSTATUSEX()
            st.dwLength = ctypes.sizeof(_MEMORYSTATUSEX)
            if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(st)):
                return max(0, int(st.ullTotalPhys) // (1024 * 1024))
        except Exception:
            pass
    else:
        try:
            with open("/proc/meminfo", "r") as fh:
                for line in fh:
                    if line.startswith("MemTotal:"):
                        return max(0, int(line.split()[1]) // 1024)
        except Exception:
            pass
    return None


def mem_ceiling_mb(log=None):
    """本机内存预算上限（MB，v1.31.0）：物理内存总量 − 预留 2GB。

    v1.31.0 起**不再写死常数**（原 `MEM_MAX_MB = 32768`）—— 每台机器的物理内存不同，
    上限跟着本机走：96GB 机器 ≈ 94GB、64GB 机器 ≈ 62GB、16GB 机器 ≈ 14GB。
    物理内存总量探测失败时回退保守值 `MEM_CEILING_FALLBACK_MB`（绝不放行到无穷大）。
    """
    total = total_memory_mb()
    if total is None or int(total) <= 0:
        if log:
            log("内存上限：探测物理内存总量失败，回退保守值 %dMB"
                % MEM_CEILING_FALLBACK_MB)
        return MEM_CEILING_FALLBACK_MB
    return max(64, int(total) - MEM_RESERVE_MB)


def auto_mem_budget_mb(log=None, avail_mb=None, frac=None):
    """按当前可用物理内存自动推算单带内存预算（v1.16；v1.27.0 起比例可指定）。

    口径：budget =（可用 - 预留 2GB）× frac，再夹到 `64 .. mem_ceiling_mb()`；可用内存
    不足预留量时走 64MB 下限（不会算出 0 / 负数）；探测失败回退 512MB 并如实写日志。

    v1.31.0：上限不再是写死的 32768MB，而是 `mem_ceiling_mb()`（本机物理内存总量 −
    预留 2GB）—— 每台机器按自己的物理内存封顶。

    frac=None 用默认 MEM_AUTO_FRAC(0.90，v1.31.0 起)；界面「全局设置 → 性能 → 内存
    预算」会传 0.40~0.90（见 MEM_AUTO_FRAC_MIN/MAX 夹幅）。比例只影响**自动档**——
    mem_budget_mb>0（手动填 MB）时不走本函数。
    """
    if frac is None:
        frac = MEM_AUTO_FRAC
    try:
        frac = float(frac)
    except (TypeError, ValueError):
        frac = MEM_AUTO_FRAC
    frac = max(MEM_AUTO_FRAC_MIN, min(MEM_AUTO_FRAC_MAX, frac))
    if avail_mb is None:
        avail_mb = available_memory_mb()
    ceiling = mem_ceiling_mb(log=log)
    if avail_mb is None or int(avail_mb) <= 0:
        if log:
            log("内存预算：探测可用物理内存失败，回退保守值 %dMB" % MEM_FALLBACK_MB)
        return MEM_FALLBACK_MB
    usable = max(0, int(avail_mb) - MEM_RESERVE_MB)
    budget = max(64, min(ceiling, int(round(usable * frac))))
    if log:
        _top = "" if budget < ceiling else "（已到本机上限 %dMB）" % ceiling
        log("内存预算：可用物理内存 %dMB，预留 %dMB 后取 %.0f%% → 自动预算 %dMB%s"
            % (int(avail_mb), MEM_RESERVE_MB, frac * 100.0, budget, _top))
    return budget


def resolve_parallel_workers(p, n_tasks=None, log=None):
    """按并行档位算进程数（v1.16）；返回 1 表示串行（不启进程池）。

    eco=1（单进程，占用最低）｜balanced=物理核-1（默认，留 1 核给系统与 GUI）｜
    aggressive=逻辑核-1（SMT 线程也吃上）｜custom=自定义（v1.27.0，配 parallel_workers
    使用；没给显式值时退化为物理核-1）。parallel_workers>0 时以显式值为准
    （GUI 滑块 / CLI 覆盖）；结果再按逻辑核上限与任务数收敛，parallel_enable=False
    时强制 1（串行对照实测用）。
    """
    lvl = str(p.get("parallel_level") or "balanced").lower()
    phys = physical_core_count()
    logical = logical_core_count()
    if lvl == "eco":
        want = 1
    elif lvl == "aggressive":
        want = max(1, logical - 1)
    else:
        want = max(1, phys - 1)
    explicit = int(p.get("parallel_workers", 0) or 0)
    if explicit > 0:
        want = explicit
    want = max(1, min(want, logical))
    if n_tasks is not None:
        want = min(want, max(1, int(n_tasks)))
    if not bool(p.get("parallel_enable", True)):
        want = 1
    if log:
        log("并行档位：%s → %d 进程（物理核 %d / 逻辑核 %d%s）"
            % (PARALLEL_LEVEL_TEXT.get(lvl, lvl), want, phys, logical,
               "，手动指定" if explicit > 0 else
               ("，已按要求关闭并行" if want == 1 else "")))
    return int(want)


def probe_gpu():
    """只读探测 GPU / OpenCL 加速环境（v1.16；不装 Toolkit、不改驱动、不改全局状态）。"""
    info = {"cuda_devices": 0, "cuda_name": "", "opencl": False, "opencl_name": "",
            "backend": "cpu", "detail": ""}
    try:
        info["cuda_devices"] = max(0, int(cv2.cuda.getCudaEnabledDeviceCount()))
        if info["cuda_devices"] > 0:
            try:
                info["cuda_name"] = str(cv2.cuda.getDevice())
            except Exception:
                info["cuda_name"] = ""
    except Exception as exc:
        info["detail"] = "cv2.cuda 探测不可用（%s）" % type(exc).__name__
    try:
        if hasattr(cv2, "ocl"):
            info["opencl"] = bool(cv2.ocl.haveOpenCL())
            if info["opencl"]:
                try:
                    info["opencl_name"] = str(cv2.ocl.Device_getDefault().name())
                except Exception:
                    info["opencl_name"] = ""
    except Exception:
        info["opencl"] = False
    return info


def resolve_gpu_backend(p, log=None):
    """决定本轮像素计算后端（v1.16），返回 (backend, info)。

    auto（默认）：只有探测到 CUDA 设备才走 CUDA，否则静默回退 CPU。OpenCL 在 auto
                 下不参与 —— OpenCL / CUDA 的插值与归一化实现可能与 CPU 有 ULP 级
                 差异，会破坏「与串行逐位一致」的红线，只在明确要求时才启用；
    force       ：有 CUDA 用 CUDA，否则 OpenCL 可用则用 OpenCL，再否则 CPU；
    off         ：只用 CPU。
    本机（GTX 650 Ti 1GB / 未装 CUDA Toolkit / cv2.cuda 设备数 0）预期静默回退 CPU。
    """
    info = probe_gpu()
    mode = str(p.get("gpu_accel") or "auto").lower()
    if mode == "off":
        backend = "cpu"
        info["detail"] = "gpu_accel=off：按要求只用 CPU"
    elif mode == "force":
        if info["cuda_devices"] > 0:
            backend = "cuda"
        elif info["opencl"]:
            backend = "opencl"
        else:
            backend = "cpu"
    else:
        backend = "cuda" if info["cuda_devices"] > 0 else "cpu"
    if backend == "opencl":
        try:
            cv2.ocl.setUseOpenCL(True)
        except Exception:
            backend = "cpu"       # 启用失败：静默回退 CPU，绝不因此中断任务
    info["backend"] = backend
    if log:
        log("GPU 旁路探测：CUDA 设备 %d 个%s ｜ OpenCL %s%s → 计算后端 %s"
            % (info["cuda_devices"],
               ("（%s）" % info["cuda_name"]) if info["cuda_name"] else "",
               "可用" if info["opencl"] else "不可用",
               ("（%s）" % info["opencl_name"]) if info["opencl_name"] else "",
               GPU_BACKEND_TEXT.get(backend, backend)))
    return backend, info


def compute_bands_in_flight(n_frames, band_h, band_w, channels, avail_mb=None,
                            total_bands=None, extra_mb=0.0, frac=None):
    """并发带数 L（v1.16）：由可用内存决定「同时驻留几份带缓冲」。

    单份带缓冲 = 参与帧数 × 带高 × 带宽 × 通道 × 4 字节（band_buf 本体）；合成期间
    combine_band 另需 2~3 份同量级临时数组（分块后每块封顶 `COMBINE_CHUNK_MB`），
    故按 ×3 估算。下限 1（= 与串行完全相同的内存口径），上限为总带数。
    返回 (L, 单份带缓冲字节数)。

    v1.31.6：新增 `extra_mb` —— 预算里**不属于带缓冲**的那笔（调用方传
    「进程数 × 单次去马赛克峰值」，见 `_debayer_extra_mb`）。worker 进程与主进程
    同时吃内存，不先把这笔扣掉，L 算出来照样把整机可用内存分光。

    v1.31.7：`frac` =「（可用内存 − 预留）× 这个比例」就是全部可用额度，与
    `auto_mem_budget_mb(frac=)`、`_shrink_band_h(frac=)` 同一口径；`None` 时用
    `MEM_AUTO_FRAC`（0.90）。此前这里写死 `* 0.5`（另一折半留给系统），用户在
    「全局设置 → 性能 → 内存预算」选 90% 也照样只并发一半，等于白放一半内存。
    """
    one = max(1, int(n_frames) * int(band_h) * int(band_w) * int(channels) * 4)
    if avail_mb is None:
        avail_mb = available_memory_mb()
    if avail_mb is None or int(avail_mb) <= 0:
        return 1, one
    f = MEM_AUTO_FRAC if frac is None else max(
        MEM_AUTO_FRAC_MIN, min(MEM_AUTO_FRAC_MAX, float(frac)))
    usable = max(0.0, float(int(avail_mb) - MEM_RESERVE_MB)
                 - float(extra_mb or 0.0))
    L = max(1, int((usable * 1024 * 1024 * f) // (one * 3)))
    if total_bands:
        L = min(L, max(1, int(total_bands)))
    return int(L), one


def _pool_init_worker(threads=1):
    """子进程初始化：OpenCV 限成单线程，防「进程数 × 线程数」超订（v1.16）。"""
    try:
        import cv2 as _cv2
        _cv2.setNumThreads(int(threads))
    except Exception:
        pass


def _detect_worker(task):
    """星点检测子进程单元（v1.16）：(path, params) ->
    (pts, flux, fwhm, small, shape, layout, bayer, error)

    子进程内完成「读整帧 → 亮度图 → 星点检测 → 高通小图」，只把星点与降采样小图回传
    （像素不回传），主进程内存占用与串行一致。任何异常都转成 error 字符串，交主进程按
    「首帧致命 / 其余帧计入读取失败」处置 —— 损坏 .fit（非 FITS 内容）因此走既有
    load_fail 容错路径，不再中断整批任务。
    """
    path, params = task[0], task[1]
    # v1.31.2：task 可带第 3、4 项 —— small_path（直接落盘，不回传）/ keep_small
    small_path = task[2] if len(task) > 2 else None
    keep_small = bool(task[3]) if len(task) > 3 else True
    try:
        src = FrameSource(path, params).probe(params)
        hwc = src.full(params)
        luma = frame_luma(hwc)
        pts, flux, _fac, fw = detect_align_stars(luma, params)
        small = highpass_small(luma)
        if small_path:
            # 小图暂存档：子进程自己写盘，只把星点回传 —— 主进程手上不攒小图
            try:
                save_small_file(small_path, small)
            except Exception:
                small_path = None
            small = None
        elif not keep_small:
            small = None
        return (pts, flux, float(fw or 0.0), small, (src.H, src.W, src.C),
                src.layout, src.bayer, None)
    except Exception as exc:
        return (None, None, 0.0, None, None, "", "",
                "%s: %s" % (type(exc).__name__, exc))


def _warp_band_worker(task):
    """行带 warp 子进程单元（v1.16）：(path, M, ox, oy, ow, oh, W, H, C, params)
    -> (sub, error)

    子进程按路径重建只读帧来源（常规 FITS 只读头 + 按行带 memmap，不整帧读），只回传
    本带 float32 结果 (hh, cw, C)，比回传整帧小得多；path 为 None（读取失败且保留
    原位）时返回全零带，与串行路径 warp_band(None, ...) 的行为一致。
    """
    (path, M, ox, oy, ow, oh, W, H, C, params) = task[:10]
    local = task[10] if len(task) > 10 else None      # v1.31.4：残差场（可缺省）
    try:
        if path is None:
            return np.zeros((oh, ow, C), np.float32), None
        src = FrameSource(path, params).probe(params)
        return warp_band(src, M, ox, oy, ow, oh, W, H, C, params, local), None
    except Exception as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)


# --------------------------------------------------------------------------- #
# 对齐全并行（v1.17）：帧级「独立对参考帧」解算的进程池单元
# --------------------------------------------------------------------------- #

_ALIGN_REF = {}      # 子进程内的参考帧星点 / 高通小图 / 参数（initializer 下发一次）


def _align_one(ref_pts, ref_small, pts, small, p):
    """单帧「独立对同一参考帧」解算（v1.17）：并行与串行共用同一口径。

    只做「本帧 ↔ 参考帧」的直接匹配（solve_pair），不做 prev 链式复合 —— 一步就是
    帧间零依赖，可安全全并行。返回 (info, err)：星点不足时 info=None（按对齐失败
    记账），异常统一转成 err 字符串，绝不中断整批任务。
    """
    try:
        if ref_pts is None or len(ref_pts) < 3 or pts is None or len(pts) < 3:
            return None, None
        return solve_pair(ref_pts, ref_small, pts, small, p), None
    except Exception as exc:
        return None, "%s: %s" % (type(exc).__name__, exc)


def _align_pool_init(ref_pts, ref_small, params, files=None):
    """对齐全并行子进程初始化（v1.17）：OpenCV 限单线程 + 缓存参考帧星点 / 小图。

    参考帧的星点与高通小图每个子进程只驻留一份（不随任务反复 pickle），任务里只带
    本帧的星点与高通小图 —— 与星点检测并行一样，只在小图量级上通信，不回传像素。
    v1.31.2：另下发帧路径表 —— 任务里给的是**小图暂存路径**（而不是小图本身）时，
    子进程自己读盘；实在没有（落盘失败 / 现算档）就在子进程里用源帧现算。
    """
    _pool_init_worker(1)
    _ALIGN_REF["pts"] = ref_pts
    _ALIGN_REF["small"] = ref_small
    _ALIGN_REF["params"] = dict(params or {})
    _ALIGN_REF["files"] = files


def _align_small_of(idx, small, params=None, files=None):
    """子进程（或串行兜底）侧取本帧小图（v1.31.2）：数组原样用 / 路径读回来 / 都没有就现算。

    现算与检测阶段是同一段代码、同一帧，结果逐位相同 —— 只是慢一点。
    """
    if isinstance(small, np.ndarray):
        return small
    v = load_small_ref(small)
    if v is not None:
        return v
    if params is None:
        params = _ALIGN_REF.get("params") or {}
    if files is None:
        files = _ALIGN_REF.get("files") or []
    try:
        src = FrameSource(files[idx], params).probe(params)
        return highpass_small(frame_luma(src.full(params)))
    except Exception:
        return None


def _align_worker(task):
    """对齐全并行子进程单元（v1.17）：(帧下标, 星点, 小图或暂存路径) -> (下标, info, err)。"""
    idx, pts, small = task
    small = _align_small_of(idx, small)
    ref_pts = _ALIGN_REF.get("pts")
    ref_small = _ALIGN_REF.get("small")
    params = _ALIGN_REF.get("params") or {}
    info, err = _align_one(ref_pts, ref_small, pts, small, params)
    return idx, info, err


def solve_align_parallel(sel, ref_i, star_pts, smalls, ref_pts, ref_small, p,
                         sources=None, files=None, log=None, step=None,
                         stop_flag=None):
    """对齐全并行（v1.17）：把「每帧独立对参考帧解算」提交既有进程池全并行。

    返回 (infos, workers)：
      infos    {帧下标: (info, small_i)}，info 与链式路径 ① 直接匹配的返回同构
               （M / pairs / rms / ncc / overlap / method / note）；解算不进星点或
               异常时为 None，由主进程按「对齐失败」记账；
      workers  实际并发进程数（1 = 主进程串行：档位为 eco / parallel_enable=False /
               任务数不足 2；此时解算口径与并行完全一致，与提交顺序无关）。
    被中止（stop_flag 返回 True）时返回 (None, workers)。

    与链式档位的唯一差别：本档位没有 prev 链式回退，因此不会出现「相对上一帧复合同
    参考帧」的解；大位移 / 星点稀少时，链式能救回的帧在此档位会判为对齐失败 —— 这也
    正是 GUI 悬停提示要说明的风险点。
    """
    tasks = []
    small_map = {}
    for i in sel:
        if i == ref_i:
            continue
        # v1.31.2：取「引用」而不是数组 —— 落盘档下是暂存路径，由子进程自己读回，
        # 主进程因此不会为整批小图各持一份数组（一次全提交时那才是真正的内存大头）
        si = _small_ref(smalls, i)
        if (si is None and sources is not None
                and getattr(smalls, "mode", "mem") == "mem"):
            # 极少见：检测阶段未产出高通小图时（如缓存只存了星点）在主进程补一份，
            # 保证与链式路径取到同一份小图，不让两档位出现无谓的像素差
            try:
                si = highpass_small(frame_luma(sources[i].full(p)))
            except Exception:
                si = None
        small_map[i] = si
        tasks.append((i, star_pts[i] if i < len(star_pts) else None, si))

    infos = {}
    if not tasks:
        return infos, 1
    workers = resolve_parallel_workers(p, n_tasks=len(tasks), log=log)
    workers = max(1, min(int(workers), len(tasks)))

    def _frame_name(idx):
        try:
            return os.path.basename(files[idx]) if files is not None else "#%d" % (idx + 1)
        except Exception:
            return "#%d" % (idx + 1)

    if log:
        log("对齐全并行：%d 帧各自独立对参考帧解算（%s；链式约束已解除，大位移 / 星点"
            "稀少时精度可能略降，追求与链式完全一致的像素结果请改用链式档位）"
            % (len(tasks),
               ("%d 进程" % workers) if workers > 1 else "单进程串行（口径与并行一致）"))

    n_done = 0
    if workers > 1:
        pool = ProcessPoolExecutor(max_workers=workers,
                                   initializer=_align_pool_init,
                                   initargs=(ref_pts, ref_small, dict(p), files))
        futs = {}
        try:
            for idx, pts, si in tasks:
                if stop_flag is not None and stop_flag():
                    return None, workers
                futs[pool.submit(_align_worker, (idx, pts, si))] = idx
            for fut in as_completed(list(futs.keys())):
                idx = futs[fut]
                try:
                    _i, info, err = fut.result()
                except Exception as exc:
                    _i, info, err = idx, None, "%s: %s" % (type(exc).__name__, exc)
                if stop_flag is not None and stop_flag():
                    return None, workers
                n_done += 1
                infos[idx] = (info, small_map.get(idx))
                if err is not None and log:
                    log("并行对齐解算异常：%s（%s；该帧按对齐失败处理）"
                        % (_frame_name(idx), err))
                if step:
                    step("align", n_done, len(tasks),
                         "并行对齐 %d/%d 帧" % (n_done, len(tasks)))
        finally:
            stopped = bool(stop_flag is not None and stop_flag())
            pool.shutdown(wait=not stopped, cancel_futures=stopped)
    else:
        for idx, pts, si in tasks:
            if stop_flag is not None and stop_flag():
                return None, workers
            info, err = _align_one(ref_pts, ref_small, pts,
                                   _align_small_of(idx, si, params=p, files=files),
                                   p)
            n_done += 1
            infos[idx] = (info, small_map.get(idx))
            if err is not None and log:
                log("并行对齐解算异常：%s（%s；该帧按对齐失败处理）"
                    % (_frame_name(idx), err))
            if step:
                step("align", n_done, len(tasks),
                     "并行对齐 %d/%d 帧" % (n_done, len(tasks)))
    return infos, workers


def _align_fail_info(note):
    """并行档位下「未解出 / 解算异常」帧的对齐信息（v1.17，字段与 solve_pair 同构）。"""
    return {"ok": False, "M": None, "pairs": 0, "rms": float("nan"), "ncc": 0.0,
            "overlap": 0, "method": "并行对齐", "note": note}


# --------------------------------------------------------------------------- #
# 帧读取
# --------------------------------------------------------------------------- #

RAW_EXTS = (".cr2", ".nef", ".arw", ".raf", ".dng", ".orf", ".rw2")


def read_frame_raw(path):
    """读取一帧为原始数值数组（float32）。

    FITS 保留原始维度与通道布局（用项目内快速解析器）；其它格式走
    OpenCV / rawpy。不做任何归一化——堆栈必须在线性原始数值域进行。
    """
    ext = os.path.splitext(path)[1].lower()
    if ext in (".fits", ".fit", ".fts"):
        if af is not None:
            data = af.read_fits_array(path)
        else:
            from astropy.io import fits
            with fits.open(path, memmap=False) as hdul:
                data = hdul[0].data
        return np.asarray(data, dtype=np.float32)

    if ext in RAW_EXTS:
        try:
            import rawpy
        except ImportError:
            raise RuntimeError("读取 RAW 需要安装 rawpy：pip install rawpy")
        with rawpy.imread(path) as raw:
            data = raw.raw_image_visible.astype(np.float32)
        return data

    img = cv2.imread(path, cv2.IMREAD_UNCHANGED)
    if img is None:
        raise IOError("无法读取图像：%s" % path)
    return np.asarray(img, dtype=np.float32)


def _to_hwc(data):
    """把帧统一成 (H, W, C) 形式，并返回：
    hwc 数组、(H, W, C)、原始布局标记（HW / CHW / HWC）。
    """
    if data.ndim == 2:
        return data[:, :, None], "HW"
    if data.ndim != 3:
        raise ValueError("不支持的数据维度：%s" % (data.shape,))
    h, w = data.shape[-2], data.shape[-1]
    if data.shape[0] in (3, 4) and data.shape[0] < min(h, w):
        return np.moveaxis(data, 0, -1), "CHW"      # Seestar 彩色 FITS: (3, H, W)
    if data.shape[-1] in (3, 4):
        return data, "HWC"
    raise ValueError("不支持的通道布局：%s" % (data.shape,))


def _from_hwc(hwc, layout):
    if layout == "HW":
        return hwc[:, :, 0]
    if layout == "CHW":
        return np.moveaxis(hwc, -1, 0)
    return hwc


def frame_luma(hwc):
    """由 (H,W,C) 取亮度图（通道最大值合成，避免暗弱星点被通道均值稀释）。

    v1.31.3：改「两次 `np.maximum` 串联」实现 —— 与 `np.max(..., axis=2)` 逐位一致
    （含 NaN 传播与非连续内存），但 2160×3840 实测从 185.9ms/帧降到 19.1ms/帧。检测
    阶段每帧都要取一次亮度，这一处是整条链上最大的单点浪费。第 4 通道（若有）同旧
    行为一样忽略。
    """
    if hwc.shape[2] == 1:
        return hwc[:, :, 0]
    m = np.maximum(hwc[:, :, 0], hwc[:, :, 1])
    return np.maximum(m, hwc[:, :, 2])


# --------------------------------------------------------------------------- #
# 彩色：Bayer 去马赛克（必须在 warp 之前完成）
# --------------------------------------------------------------------------- #

# FITS BAYERPAT 名 → OpenCV 转换常量（注意：不是同名对应，而是取「对面」常量）
#
# FITS 的 BAYERPAT 描述「2x2 单元里 R 的落位」，而 OpenCV 的 COLOR_Bayer<X>2BGR
# 里 <X> 描述的是输出 BGR 三通道与 2x2 像素的绑定，两套约定相差一格。以
# BAYERPAT='GRBG'（R 在 (row0,col1)，B 在 (row1,col0)）为例：正确常量是
# COLOR_BayerGB2BGR（该常量把 (0,1) 取作 R、(1,0) 取作 B）；若按字面同名写成
# COLOR_BayerGR2BGR，则把 (0,1) 当 B、(1,0) 当 R —— 恰好红蓝互换。
#
# v1.10.1 及更早版本按字面同名映射，使全部彩色产物整体偏蓝：LP 滤镜下本就偏红的
# 天光被染蓝、H-alpha 星云（NGC7000 / IC1805 / IC5070）也偏蓝。v1.11.0 修正为
# 「对面」映射，并用物理判据复核——星云区扣背景后 R/B 应明显 >1。
# BAYERPAT 读不到（灰度相机 / 非 FITS）时保持单通道。
BAYER2CV = {
    "GRBG": cv2.COLOR_BayerGB2BGR,
    "RGGB": cv2.COLOR_BayerBG2BGR,
    "BGGR": cv2.COLOR_BayerRG2BGR,
    "GBRG": cv2.COLOR_BayerGR2BGR,
}


# --------------------------------------------------------------------------- #
# 去马赛克：Malvar-He-Cutler 5x5 高质量线性插值（v1.31.5）
# --------------------------------------------------------------------------- #
# OpenCV 的 Bayer*2BGR 是**双线性**插值。实测（合成星场，真值 FWHM 2.75px）：
# 双线性把亮度撑到 3.23（+0.48px）、R/B 各 +0.56/+0.54px，而 G 只 +0.25px ——
# 这就是「三通道不一致、亮度被拖胖」的来源，也是本引擎成品比 Siril 胖 21%
# 的主因（Siril 走 librtprocess 的 RCD）。
# Malvar-He-Cutler（ICASSP 2004）用固定 5x5 核做「带 Laplacian 修正的线性插值」，
# 同一张合成星场只多 0.15px，且三通道基本齐平。核是常量、无参数、无过冲。
_MHC_CFA_INDEX = {
    "RGGB": ((0, 1), (1, 2)),
    "BGGR": ((2, 1), (1, 0)),
    "GBRG": ((1, 2), (0, 1)),
    "GRBG": ((1, 0), (2, 1)),
}
_MHC_G = np.array([[0, 0, -1, 0, 0],
                   [0, 0, 2, 0, 0],
                   [-1, 2, 4, 2, -1],
                   [0, 0, 2, 0, 0],
                   [0, 0, -1, 0, 0]], np.float32) / 8.0
_MHC_H = np.array([[0, 0, 0.5, 0, 0],
                   [0, -1, 0, -1, 0],
                   [-1, 4, 5, 4, -1],
                   [0, -1, 0, -1, 0],
                   [0, 0, 0.5, 0, 0]], np.float32) / 8.0
_MHC_D = np.array([[0, 0, -1.5, 0, 0],
                   [0, 2, 0, 2, 0],
                   [-1.5, 0, 6, 0, -1.5],
                   [0, 2, 0, 2, 0],
                   [0, 0, -1.5, 0, 0]], np.float32) / 8.0


def demosaic_mhc(gray, pat):
    """按 BAYERPAT 做 Malvar-He-Cutler 去马赛克，返回 (H, W, 3) float32（RGB 序）。

    pat 取 GRBG/RGGB/BGGR/GBRG，语义与 FITS 的 BAYERPAT 一致（首字符是 (0,0)）。
    需要 ±2 像素邻域，调用方须保证带外扩 ≥ 2（BAND_MARGIN=8 已满足）。
    """
    if pat not in _MHC_CFA_INDEX:
        return None
    r0, r1 = _MHC_CFA_INDEX[pat]
    f = np.asarray(gray, np.float32)
    h, w = f.shape
    idx = np.empty((h, w), np.uint8)
    idx[0::2, 0::2] = r0[0]
    idx[0::2, 1::2] = r0[1]
    idx[1::2, 0::2] = r1[0]
    idx[1::2, 1::2] = r1[1]
    isG = (idx == 1)

    def _conv(k):
        return cv2.filter2D(f, -1, k, borderType=cv2.BORDER_REFLECT)

    g_plane = np.where(isG, f, _conv(_MHC_G))
    kh = _conv(_MHC_H)
    kv = _conv(np.ascontiguousarray(np.rot90(_MHC_H)))
    kd = _conv(_MHC_D)

    def _plane(c):
        mask = (idx == c).astype(np.float32)
        pad = np.pad(mask, 1, mode="reflect")
        horiz = (pad[1:h + 1, 0:w] + pad[1:h + 1, 2:w + 2]) > 1.5
        at_g = np.where(horiz, kh, kv)
        return np.where(idx == c, f, np.where(isG, at_g, kd))

    return np.clip(np.stack([_plane(0), g_plane, _plane(2)], axis=2),
                   0.0, None).astype(np.float32)


def debayer_frame(gray, pat, p):
    """单通道 Bayer → (H, W, 3) float32 RGB。高质量走 MHC，关掉则用 OpenCV 双线性。"""
    if p.get("demosaic_quality", True):
        out = demosaic_mhc(gray, pat)
        if out is not None:
            return out
    bgr = cv2.cvtColor(gray, BAYER2CV[pat])
    return np.ascontiguousarray(bgr[:, :, ::-1]).astype(np.float32)


def read_fits_bayerpat(path):
    """只读 FITS 头块取 BAYERPAT（不读像素数据）。读不到或非 FITS 返回 ""。"""
    if os.path.splitext(path)[1].lower() not in (".fits", ".fit", ".fts"):
        return ""
    try:                                        # 首选轻量自解析：不依赖 astropy
        with open(path, "rb") as f:
            for _ in range(64):                 # 头最多扫 64 个 2880 字节块
                blk = f.read(2880)
                if not blk:
                    break
                for k in range(0, len(blk) - 79, 80):
                    card = blk[k:k + 80].decode("ascii", "ignore")
                    key = card[:8].strip().upper()
                    if key == "END":
                        return ""
                    if key == "BAYERPAT" and "=" in card:
                        val = card.split("=", 1)[1].split("/")[0]
                        val = val.strip().strip("'").strip().upper()
                        return val if val in BAYER2CV else ""
    except Exception:
        pass
    try:                                        # 兜底：astropy
        from astropy.io import fits
        with fits.open(path, memmap=False) as hdul:
            val = str(hdul[0].header.get("BAYERPAT", "") or "").strip().upper()
        return val if val in BAYER2CV else ""
    except Exception:
        return ""


def resolve_bayer_pattern(path, p):
    """决定该帧使用的拜耳图案；返回 "" 表示不做 debayer。"""
    if not p.get("debayer", True):
        return ""
    pat = str(p.get("bayer_pattern", "auto") or "auto").strip().upper()
    if pat == "NONE":
        return ""
    if pat == "AUTO":
        return read_fits_bayerpat(path)
    return pat if pat in BAYER2CV else ""


def read_frame_hwc(path, p):
    """读帧并统一成 (H, W, C)，返回 (hwc, layout)。

    单通道 Bayer 原始帧（SeeStar S30 的 2D uint16 + BAYERPAT）在此去马赛克成
    3 通道浮点数据——必须在 warp 之前完成：直接在 Bayer 域插值对齐会串色产生
    假彩。已是多通道 / 灰度相机 / 关闭 debayer 时与原来行为一致。
    """
    raw = read_frame_raw(path)
    hwc, layout = _to_hwc(raw)
    if hwc.shape[2] != 1:
        return hwc, layout                      # 原生彩色，无需处理
    pat = resolve_bayer_pattern(path, p)
    if not pat:
        return hwc, layout                      # 灰度相机 / 非 FITS / 已关闭
    gray = np.clip(hwc[:, :, 0], 0, 65535).astype(np.uint16)
    # v1.31.5：默认走 Malvar-He-Cutler（比 OpenCV 双线性锐），输出已是 RGB 序
    return debayer_frame(gray, pat, p), "HWC"


# --------------------------------------------------------------------------- #
# 帧像素来源：堆栈阶段按行带随机访问（零临时文件方案）
# --------------------------------------------------------------------------- #

FITS_DTYPE = {8: np.uint8, 16: np.int16, 32: np.int32, -32: np.float32, -64: np.float64}

# 源带外扩像素数：debayer 的 3x3 邻域与 warp 的双线性插值各需 ±1 像素，取 8 留足余量
BAND_MARGIN = 8


def parse_fits_geometry(path):
    """轻量解析 FITS 主头，返回 {offset, dtype, H, W, bscale, bzero}；不可直读返回 None。

    只读头块、不碰像素。NAXIS≠2（彩色立方 / 表扩展 / 压缩）一律返回 None，
    交给整帧读取兜底，避免误读数据段。
    """
    try:
        cards, nblk = {}, 0
        with open(path, "rb") as f:
            while nblk < 64:                       # 头最多扫 64 个 2880 字节块
                blk = f.read(2880)
                if len(blk) < 2880:
                    return None
                nblk += 1
                end = False
                for k in range(0, 2880, 80):
                    card = blk[k:k + 80].decode("ascii", "ignore")
                    key = card[:8].strip().upper()
                    if key == "END":
                        end = True
                        break
                    if "=" in card and key and key not in cards:
                        cards[key] = card.split("=", 1)[1].split("/")[0].strip()
                if end:
                    break
        bitpix = int(cards.get("BITPIX", "0"))
        naxis = int(cards.get("NAXIS", "0"))
        if bitpix not in FITS_DTYPE or naxis != 2:
            return None
        return {"offset": nblk * 2880, "dtype": FITS_DTYPE[bitpix],
                "H": int(cards["NAXIS2"]), "W": int(cards["NAXIS1"]),
                "bscale": float(cards.get("BSCALE", "1") or 1.0),
                "bzero": float(cards.get("BZERO", "0") or 0.0)}
    except Exception:
        return None


# --------------------------------------------------------------------------- #
# 天文头卡继承（v1.20.0）
# --------------------------------------------------------------------------- #
# 从源帧抄进成品的卡：分「照着抄」与「要换算」两类。
# 只抄源帧里真有值的，缺哪条就跳过哪条——不硬编、不造假值。
#
# 为什么需要：此前成品头是 fits.PrimaryHDU 从零新建的，除了 BZERO/BSCALE 与
# 软件自己的处理参数外一无所有。Siril 拿它做 plate solving 时找不到
# RA/DEC（天体坐标）与 FOCALLEN/XPIXSZ（像素尺度），解算直接失败。
_INHERIT_STR = (
    "OBJECT", "IMAGETYP", "FILTER", "TELESCOP", "INSTRUME", "CREATOR",
    "PRODUCER", "OBSERVER", "SITENAME",
)
_INHERIT_NUM = (
    "RA", "DEC", "FOCALLEN", "APERTURE", "XPIXSZ", "YPIXSZ", "XBINNING",
    "YBINNING", "CCDXBIN", "CCDYBIN", "GAIN", "CCD-TEMP", "SITELAT",
    "SITELONG", "FOCPOS", "FOCUSPOS",
)


def read_header_cards(path):
    """轻量读 FITS 主头全部卡片 → {KEY: 原始值字符串}；非 FITS / 读不到返回 {}。

    只读头块不碰像素，与 parse_fits_geometry 同一套解析方式，但**保留全部卡片**
    （含字符串卡与注释），供成品继承源帧的天文信息用。
    """
    cards = {}
    try:
        with open(path, "rb") as f:
            for _ in range(64):                    # 头最多扫 64 个 2880 字节块
                blk = f.read(2880)
                if len(blk) < 2880:
                    break
                end = False
                for k in range(0, 2880, 80):
                    card = blk[k:k + 80].decode("ascii", "ignore")
                    key = card[:8].strip().upper()
                    if key == "END":
                        end = True
                        break
                    if "=" in card and key and key not in cards:
                        # 取等号右侧、去掉行内注释（/ 之前）
                        cards[key] = card.split("=", 1)[1].split("/")[0].strip()
                if end:
                    break
    except Exception:
        return {}
    return cards


def _card_str(v):
    """FITS 字符串卡的字面值：去掉两侧引号与多余空格。"""
    return str(v or "").strip().strip("'").strip('"')


def _card_num(v):
    """FITS 数值卡：能转 float 就返回 float，否则 None（D 指数写法一并兼容）。"""
    s = _card_str(v)
    if not s:
        return None
    try:
        return float(s.replace("D", "E").replace("d", "e"))
    except (TypeError, ValueError):
        return None


def inherit_astro_header(files, ref_i, crop_xy=None, total_exptime=None,
                         stack_count=None, program=None, log=None):
    """从参考帧抄出天文头卡，供成品 FITS 继承（v1.20.0）。

    参数：
        files        : 全部源帧路径（取 files[ref_i] 作参考帧）
        ref_i        : 参考帧下标
        crop_xy      : (x0, y0) 画幅裁剪偏移；非 (0,0) 时修正子帧原点
                       （XORGSUBF/YORGSUBF），保证坐标仍对得上
        total_exptime: 总积分秒数 → 写 LIVETIME
        stack_count  : 参与叠加帧数 → 写 STACKCNT
        program      : 生成软件名 → 写 PROGRAM
    返回：{卡名: 值}，可直接交给 save_fits_stack 的 header_extra。
    参考帧读不到头时返回 {}（调用方原样继续，不影响出图）。
    """
    out = {}
    if not files or not (0 <= int(ref_i) < len(files)):
        return out
    src = files[int(ref_i)]
    cards = read_header_cards(src)
    if not cards:
        if log:
            log("源帧头读不到（%s），成品不继承天文信息" % os.path.basename(src))
        return out

    # ① 字符串卡：照抄
    for k in _INHERIT_STR:
        v = _card_str(cards.get(k))
        if v:
            out[k] = v
    # ② 数值卡：照抄（APERTURE 在上表已抄过就跳过）
    for k in _INHERIT_NUM:
        if k in out:
            continue
        n = _card_num(cards.get(k))
        if n is not None:
            out[k] = n
    # ③ 日期卡：照抄字符串
    for k in ("DATE-OBS", "DATE-EXP", "TIMESYS", "MJD-OBS"):
        v = _card_str(cards.get(k))
        if v:
            out[k] = v

    # ④ 单帧曝光：EXPTIME / EXPOSURE 都认
    exp = _card_num(cards.get("EXPTIME"))
    if exp is None:
        exp = _card_num(cards.get("EXPOSURE"))
    if exp is None:
        exp = _card_num(cards.get("TOTALEXP"))
    if exp is not None:
        out["EXPTIME"] = float(exp)

    # ⑤ 裁剪修正：源帧若记了子帧原点，按画幅偏移平移回去
    #    （max 画幅不裁时 crop_xy 恒为 (0,0)，此段自动跳过）
    try:
        x0, y0 = (int(crop_xy[0]), int(crop_xy[1])) if crop_xy else (0, 0)
    except (TypeError, ValueError):
        x0, y0 = 0, 0
    if x0 or y0:
        for key, add in (("XORGSUBF", x0), ("YORGSUBF", y0)):
            base = _card_num(cards.get(key))
            out[key] = int(base or 0) + int(add)

    # ⑥ 派生卡（值由本次堆栈给出，不是源帧的）
    if total_exptime is not None:
        try:
            out["LIVETIME"] = float(total_exptime)
        except (TypeError, ValueError):
            pass
    if stack_count is not None:
        try:
            out["STACKCNT"] = int(stack_count)
        except (TypeError, ValueError):
            pass
    if program:
        out["PROGRAM"] = str(program)
    if log:
        log("成品继承源帧天文头 %d 项（参考帧：%s）"
            % (len(out), os.path.basename(src)))
    return out


# --------------------------------------------------------------------------- #
# 成品名里的「主体 / 滤镜」（v3.0.96）
# --------------------------------------------------------------------------- #
# 用户口径（2026-10-08）：成品名 = stack[_g<N>][_seg<k>]_<主体>_<参与帧数>f_<滤镜>_<时间戳>。
# 主体从**源帧文件名**里掐（Seestar：Light_<主体>_<曝光>s_<滤镜>_<时间戳>.fit，空格保留）；
# 滤镜从参考帧 FILTER 头卡取，取不到兜底 "L"。命名规则与 `project_model` 的
# STACK_PRODUCT_RE（认成品）**必须成对修改**。
_TARGET_FROM_NAME_RE = re.compile(
    r"^(?:light|dark|flat|bias|flatdark|darkflat)_(.+?)_\d+(?:\.\d+)?s(?:_|$)",
    re.IGNORECASE)


def _safe_name_token(s):
    """文件名片段净化：Windows 非法字符换 '-'，多余空白压成一个。"""
    t = re.sub(r'[\\/:*?"<>|]+', "-", str(s or ""))
    t = re.sub(r"\s+", " ", t).strip()
    return t


def _target_from_frame_name(path):
    """从源帧文件名取拍摄主体；不符合 Seestar 命名习惯时返回 ""。"""
    stem = os.path.splitext(os.path.basename(str(path or "")))[0]
    m = _TARGET_FROM_NAME_RE.match(stem)
    return m.group(1).strip() if m else ""


def _stack_target_name(files, ref_i, fallback=""):
    """成品名的主体：参考帧文件名 → 全批任一帧 → 项目名（fallback）→ "stack"。"""
    files = list(files or [])
    order = []
    try:
        ri = int(ref_i)
    except (TypeError, ValueError):
        ri = -1
    if 0 <= ri < len(files):
        order.append(ri)
    order.extend(i for i in range(len(files)) if i not in order)
    for i in order:
        t = _target_from_frame_name(files[i])
        if t:
            return _safe_name_token(t)
    return _safe_name_token(fallback) or "stack"


def _stack_filter_name(files, ref_i, default="L"):
    """成品名的滤镜：参考帧 FILTER / FILT 头卡，取不到 → default。"""
    try:
        src = files[int(ref_i)]
    except (TypeError, ValueError, IndexError):
        return default
    if not src:
        return default
    cards = read_header_cards(src) or {}
    f = _safe_name_token(_card_str(cards.get("FILTER"))
                         or _card_str(cards.get("FILT")))
    if not f or f.lower() in ("none", "n/a", "clear", "-"):
        return default
    return f


def product_base_name(out_prefix, target, n_frames, filt, stamp,
                      seg_no=1, n_seg=1):
    """成品文件名 base —— 唯一出口（v3.0.96）：

        <前缀>[_seg<k>]_<主体>_<N>f_<滤镜>_<YYYYmmdd_HHMMSS>

    分段时插 `_seg<k>`；不含扩展名（.fits / .png / `_16bit.fits` 由调用方拼）。
    与 `project_model.STACK_PRODUCT_RE` 成对：改这里必须同步改正则。
    """
    seg = "_seg%d" % int(seg_no) if int(n_seg) > 1 else ""
    return "%s%s_%s_%df_%s_%s" % (str(out_prefix), seg, str(target),
                                  int(n_frames), str(filt), str(stamp))


class FrameSource(object):
    """一帧的像素来源：既能整帧读取（星点检测），也能按行带随机访问（分带堆栈）。

    v1.5.0 起堆栈阶段不再把全批帧预写成临时 memmap：未压缩 FITS 的数据段是连续
    字节流，某几行就是可用偏移直接定位的连续区间，配合 np.memmap(mode='r') 只读
    映射即可反复取像素——临时占用为 0，内存只驻留当前行带。

    非 FITS（RAW / PNG / TIFF）与非常规 FITS 没有可定位的行带，退回整帧读取后
    切片：这类帧体积小、也不是 SeeStar 主流程，代价可接受。
    """

    # 非 FITS 帧的整帧缓存额度（字节，类级）：由 _prepare 按 mem_budget_mb 重置。
    # 让「无法行带直读」的帧在一次堆栈内只读一遍，同时不让内存失控。
    _cache_left = 0

    def __init__(self, path, p=None):
        self.path = path
        self.geo = None            # FITS 头几何；None 表示只能整帧读取
        self.H = self.W = 0
        self.C = 1                 # 处理通道数（Bayer 帧开启 debayer 后为 3）
        self.layout = "HW"
        self.bayer = ""
        self.fast = False          # True = 可走 memmap 行带直读
        self._cache = None         # 非 fast 帧的整帧缓存（占用 _cache_left 额度）

    def probe(self, p):
        """确定几何与通道：FITS 只读头，其它格式读一帧。返回 self。"""
        ext = os.path.splitext(self.path)[1].lower()
        geo = parse_fits_geometry(self.path) if ext in (".fits", ".fit", ".fts") else None
        if geo is not None:
            pat = resolve_bayer_pattern(self.path, p)
            self.geo = geo
            self.H, self.W = geo["H"], geo["W"]
            self.bayer = pat
            self.C = 3 if pat else 1
            self.layout = "HWC" if pat else "HW"
            self.fast = True
            return self
        hwc, layout = read_frame_hwc(self.path, p)
        self.H, self.W, self.C = hwc.shape
        self.layout = layout
        self.bayer = resolve_bayer_pattern(self.path, p) if self.C == 1 else ""
        del hwc
        return self

    def full(self, p):
        """整帧读取，返回 (H, W, C) float32。"""
        hwc, _lay = read_frame_hwc(self.path, p)
        return hwc

    def region(self, y0, y1, x0, x1, p):
        """取源图 [y0:y1, x0:x1]，返回 (h, w, C) float32（Bayer 帧已在该带内 debayer）。

        debayer 只做在带上，因此调用方必须保证 y0 / x0 与整帧的 CFA 相位对齐
        （偶数行 / 列），否则 2x2 相位错位会出高频伪色。
        """
        if not self.fast:
            if self._cache is None:
                hwc = self.full(p)
                if hwc.nbytes <= FrameSource._cache_left:
                    self._cache = hwc            # 额度内才留一份，避免内存失控
                    FrameSource._cache_left -= hwc.nbytes
                return np.ascontiguousarray(hwc[y0:y1, x0:x1])
            return np.ascontiguousarray(self._cache[y0:y1, x0:x1])
        g = self.geo
        dt = np.dtype(g["dtype"]).newbyteorder(">")
        mm = np.memmap(self.path, dtype=dt, mode="r",
                       offset=g["offset"], shape=(self.H, self.W))
        try:
            sub = np.array(mm[y0:y1, x0:x1], dtype=np.float32, copy=True)
        finally:
            try:
                mm._mmap.close()
            except Exception:
                pass
            del mm
        if g["bscale"] != 1.0 or g["bzero"] != 0.0:
            sub = sub * np.float32(g["bscale"]) + np.float32(g["bzero"])
        if not self.bayer:
            return sub[:, :, None]
        gray = np.clip(sub, 0, 65535).astype(np.uint16)
        return debayer_frame(gray, self.bayer, p)


def warp_band(src, M, ox, oy, ow, oh, W, H, C, p, local=None):
    """把一帧按 M 变换后、只取全局画幅中 (ox, oy, ow, oh) 这一带。

    与「整幅 warp 再切片」数值等价，但只对需要的源行带做读取与插值：
    用 M 的逆把输出带四角反投影回源图求出源行带范围，外扩 BAND_MARGIN 像素
    （v1.31.5 起去马赛克默认走 Malvar-He-Cutler 5x5 核，需 ±2 邻域；BAND_MARGIN=8
    已足够。双线性路径 ±1 就够，但两者共用同一个外扩值）后取像素，再折算成带坐标系
    warp。
    src 为 None（对齐失败且未丢弃的帧）时按全 0 处理，与原 mm[i]=0 行为一致。

    v1.31.4：local 非 None（残差场局部修正开启且该帧解出了残差场）时改走 remap：
    采样位置 = M⁻¹p − L⁻¹@e(M⁻¹p)，其中 e 是内点星残差（参考系）、L 是 M 的线性
    部分（相似变换，逆有闭式）。残差上限 ±local_max_px（默认 3px）< BAND_MARGIN(8)，
    源行带范围无需扩大。
    """
    if src is None:
        return np.zeros((oh, ow, C), np.float32)
    # v1.31.5：默认 Lanczos4。双线性在「平移+旋转」下单次重采样就固定加宽
    # 0.19~0.21px（与旋转角无关，是插值核本身的损失），Lanczos4 只 +0.00~0.03px。
    interp = cv2.INTER_LANCZOS4 if str(p.get("warp_interp", "lanczos4")).lower() == "lanczos4" \
        else cv2.INTER_LINEAR
    Minv = cv2.invertAffineTransform(np.asarray(M, np.float64))
    # 四个角点都要反投影：旋转/缩放后矩形的像不是轴对齐矩形，
    # 只取对角两点会漏掉另外两角的极值，源行带取窄 → 输出边缘被填 0。
    cx = np.array([ox, ox + ow - 1, ox, ox + ow - 1], np.float64)
    cy = np.array([oy, oy, oy + oh - 1, oy + oh - 1], np.float64)
    xs = Minv[0, 0] * cx + Minv[0, 1] * cy + Minv[0, 2]
    ys = Minv[1, 0] * cx + Minv[1, 1] * cy + Minv[1, 2]
    x0s = int(np.floor(xs.min())) - BAND_MARGIN
    x1s = int(np.ceil(xs.max())) + BAND_MARGIN + 1
    y0s = int(np.floor(ys.min())) - BAND_MARGIN
    y1s = int(np.ceil(ys.max())) + BAND_MARGIN + 1
    if src.bayer:                      # CFA 相位对齐：源带起点必须是偶数行 / 列
        x0s -= x0s % 2
        y0s -= y0s % 2
    x0s, y0s = max(0, x0s), max(0, y0s)
    x1s, y1s = min(W, x1s), min(H, y1s)
    if x1s <= x0s or y1s <= y0s:
        return np.zeros((oh, ow, C), np.float32)
    band = src.region(y0s, y1s, x0s, x1s, p)
    if local is not None:
        # 残差场局部修正：逐像素采样位置 = M⁻¹p − L⁻¹@e(M⁻¹p)
        xx, yy = np.meshgrid(np.arange(ow, dtype=np.float64) + ox,
                             np.arange(oh, dtype=np.float64) + oy)
        Minv = cv2.invertAffineTransform(np.asarray(M, np.float64))
        su = Minv[0, 0] * xx + Minv[0, 1] * yy + Minv[0, 2]   # 全局源坐标
        sv = Minv[1, 0] * xx + Minv[1, 1] * yy + Minv[1, 2]
        du, dv = interp_local(local, su, sv)                  # 参考系残差
        a, b = float(M[0, 0]), float(M[1, 0])
        s2 = a * a + b * b
        if s2 > 1e-12:                                        # L⁻¹ @ e（转源系方向）
            ex = (a * du + b * dv) / s2
            ey = (-b * du + a * dv) / s2
        else:
            ex, ey = du, dv
        map_x = (su - ex - x0s).astype(np.float32)            # 转带内坐标
        map_y = (sv - ey - y0s).astype(np.float32)
        out = cv2.remap(band, map_x, map_y, interp,
                        borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)
    else:
        Mb = np.array(M, np.float64, copy=True)
        Mb[0, 2] += Mb[0, 0] * x0s + Mb[0, 1] * y0s - ox
        Mb[1, 2] += Mb[1, 0] * x0s + Mb[1, 1] * y0s - oy
        out = cv2.warpAffine(band, Mb, (ow, oh), flags=interp,
                             borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)
    if out.ndim == 2:
        out = out[:, :, None]
    return out


# --------------------------------------------------------------------------- #
# 星点检测（对齐用）
# --------------------------------------------------------------------------- #

DETECT_MAX_SIDE = 1600.0        # 星点检测的降采样目标最长边（大图自动降采样）


def detect_align_stars(gray, p):
    """检测用于对齐的星点。

    返回 (pts (N,2) float32 原图坐标, flux (N,), 降采样因子, 帧级 FWHM)。
    pts 按亮度（flux）降序，最多 max_stars 个。帧级 FWHM 取最亮若干颗星 FWHM 的
    中位数并换算回原图像素（口径与 astro_image_filter 一致：半高像素数 → 等效圆
    直径），供参考帧二级排序与对齐报告使用。注意它是「检测图上的粗估」，不用于
    科学测光，只用于「同星点数时挑更锐的那一帧」。
    """
    h, w = gray.shape
    factor = 1
    if max(h, w) > DETECT_MAX_SIDE:
        factor = int(round(max(h, w) / DETECT_MAX_SIDE))
        factor = max(1, factor)
    g = gray if factor == 1 else cv2.resize(
        gray, (max(1, w // factor), max(1, h // factor)), interpolation=cv2.INTER_AREA)

    g = g.astype(np.float32, copy=False)
    med = float(np.median(g))
    mad = float(np.median(np.abs(g - med)))
    sigma = 1.4826 * mad
    if not np.isfinite(sigma) or sigma <= 0:
        sigma = float(g.std()) or 1.0
    thr = med + float(p["star_sigma"]) * sigma

    mask = (g > thr).astype(np.uint8)
    if not mask.any():
        return (np.zeros((0, 2), np.float32), np.zeros(0, np.float32), factor, 0.0)

    num, labels, stats, _cents = cv2.connectedComponentsWithStats(mask, connectivity=8)
    min_area = int(p["star_min_area"])
    max_area = int(p["star_max_area"])

    cand = []
    for i in range(1, num):
        area = int(stats[i, cv2.CC_STAT_AREA])
        if area < min_area or area > max_area:
            continue
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        long_side, short_side = max(bw, bh), max(1, min(bw, bh))
        if long_side > 3 * short_side and long_side >= 6:
            continue                                   # 长条（轨迹 / 边缘）排除
        cand.append(i)

    # 亮度加权质心（亚像素）+ 单星 FWHM
    flux, cxs, cys, fwhms = [], [], [], []
    for i in cand:
        x0 = int(stats[i, cv2.CC_STAT_LEFT])
        y0 = int(stats[i, cv2.CC_STAT_TOP])
        bw = int(stats[i, cv2.CC_STAT_WIDTH])
        bh = int(stats[i, cv2.CC_STAT_HEIGHT])
        sub = g[y0:y0 + bh, x0:x0 + bw]
        m = labels[y0:y0 + bh, x0:x0 + bw] == i
        wgt = np.where(m, np.clip(sub - thr, 0.0, None), 0.0)
        s = float(wgt.sum())
        if s <= 0:
            continue
        yy, xx = np.mgrid[y0:y0 + bh, x0:x0 + bw]
        cxs.append(float((wgt * xx).sum() / s))
        cys.append(float((wgt * yy).sum() / s))
        flux.append(s)
        vals = sub[m]
        pk = float(vals.max()) if vals.size else 0.0
        n_half = int(np.count_nonzero(vals >= 0.5 * pk)) if pk > 0 else 0
        fwhms.append(2.0 * math.sqrt(n_half / math.pi) if n_half > 0 else 1.0)

    if not flux:
        return (np.zeros((0, 2), np.float32), np.zeros(0, np.float32), factor, 0.0)

    flux = np.asarray(flux, np.float32)
    pts = np.stack([np.asarray(cxs, np.float32), np.asarray(cys, np.float32)], axis=1)
    order = np.argsort(-flux)[: int(p["max_stars"])]
    pts, flux = pts[order], flux[order]
    fw = np.asarray(fwhms, np.float32)[order]
    n_top = int(min(20, fw.size))
    fwhm_med = float(np.median(fw[:n_top])) * float(factor) if n_top else 0.0
    if factor != 1:
        pts = pts * float(factor)                      # 回到原图坐标系
    return pts, flux, factor, fwhm_med


# --------------------------------------------------------------------------- #
# 三角形描述子匹配（对平移/旋转/缩放均不变）
# --------------------------------------------------------------------------- #

def _pairwise_dist(pts):
    diff = pts[:, None, :] - pts[None, :, :]
    return np.sqrt((diff * diff).sum(axis=-1))


def build_triangles(pts, p):
    """构建三角形描述子。

    返回 (tris (T,3) int32 顶点索引, desc (T,2) float32 形状描述子)。
    顶点顺序按「对角边由短到长」稳定排列，保证两帧间匹配时顶点一一对应。
    """
    n = len(pts)
    if n < 3:
        return np.zeros((0, 3), np.int32), np.zeros((0, 2), np.float32)

    dist = _pairwise_dist(pts)
    nb = int(p["neighbor_stars"])
    nb = max(2, min(nb, n - 1))
    near = np.argsort(dist, axis=1)[:, 1:nb + 1]

    tri_set = set()
    for i in range(n):
        js = near[i]
        for a in range(len(js)):
            for b in range(a + 1, len(js)):
                t = tuple(sorted((i, int(js[a]), int(js[b]))))
                tri_set.add(t)

    rows = []
    for (i, j, k) in tri_set:
        dij = float(dist[i, j])
        djk = float(dist[j, k])
        dik = float(dist[i, k])
        # 每个顶点的"对边"：i→djk, j→dik, k→dij
        opp = sorted(((djk, i), (dik, j), (dij, k)))
        long_side = opp[2][0]
        if long_side <= 0:
            continue
        # 对边最短的顶点在前；描述子 = (中边/长边, 短边/长边)
        order = (opp[0][1], opp[1][1], opp[2][1])
        rows.append((order[0], order[1], order[2],
                     opp[1][0] / long_side, opp[0][0] / long_side, long_side))

    if not rows:
        return np.zeros((0, 3), np.int32), np.zeros((0, 2), np.float32)

    rows.sort(key=lambda r: -r[5])                     # 大三角形优先（唯一性强）
    max_tris = int(p["max_tris"])
    rows = rows[:max(16, max_tris)]
    tris = np.asarray([r[:3] for r in rows], np.int32)
    desc = np.asarray([[r[3], r[4]] for r in rows], np.float32)
    return tris, desc


def match_by_triangles(ref_tris, ref_desc, img_tris, img_desc, tol):
    """按形状描述子匹配三角形并投票，返回候选点对 (ref_idx, img_idx, votes)。"""
    if len(ref_tris) == 0 or len(img_tris) == 0:
        return []
    d2 = ((ref_desc[:, None, :] - img_desc[None, :, :]) ** 2).sum(axis=-1)
    hit = np.argwhere(d2 <= float(tol) ** 2)
    if len(hit) == 0:
        return []
    votes = {}
    for ta, tb in hit:
        rt = ref_tris[ta]
        it = img_tris[tb]
        for c in range(3):
            key = (int(rt[c]), int(it[c]))
            votes[key] = votes.get(key, 0) + 1
    return [(k[0], k[1], v) for k, v in votes.items()]


VERIFY_FACTOR = 4                # 对齐校验所用降采样倍数


def highpass_small(gray, factor=VERIFY_FACTOR):
    """降采样 + 高通滤波：突出星点结构，供对齐结果校验使用。"""
    h, w = gray.shape[:2]
    small = cv2.resize(gray.astype(np.float32, copy=False),
                       (max(8, w // factor), max(8, h // factor)),
                       interpolation=cv2.INTER_AREA)
    return small - cv2.GaussianBlur(small, (0, 0), 2.0)


def ncc_small(M, ref_small, img_small, factor=VERIFY_FACTOR, min_overlap=1500):
    """把 img 小图按 M 变换到 ref 小图坐标系，返回 (NCC, 重叠像素数)。

    NCC 是判定「对齐是否真的正确」的客观依据：同一天区、对齐无误时通常 > 0.8；
    对错天区或错误变换时接近 0。
    """
    if ref_small is None or img_small is None:
        return 0.0, 0
    Ms = np.asarray(M, np.float64).copy()
    Ms[0, 2] /= float(factor)
    Ms[1, 2] /= float(factor)
    h, w = ref_small.shape[:2]
    warped = cv2.warpAffine(img_small, Ms, (w, h), flags=cv2.INTER_LINEAR,
                            borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)
    ones = cv2.warpAffine(np.ones_like(img_small), Ms, (w, h), flags=cv2.INTER_NEAREST,
                          borderMode=cv2.BORDER_CONSTANT, borderValue=0.0)
    mask = ones > 0.9
    n_ov = int(mask.sum())
    if n_ov < min_overlap:
        return 0.0, n_ov
    a = ref_small[mask]
    b = warped[mask]
    a = a - float(a.mean())
    b = b - float(b.mean())
    denom = float(np.sqrt(float((a * a).sum()) * float((b * b).sum())))
    if denom <= 0 or not np.isfinite(denom):
        return 0.0, n_ov
    return float((a * b).sum() / denom), n_ov


# --------------------------------------------------------------------------- #
# 残差场局部修正（v1.31.4）
# --------------------------------------------------------------------------- #

def build_local_field(src_in, dst_in, M, p):
    """用内点星残差构建网格位移场（v1.31.4）。

    全局相似变换（4 自由度）校不掉「场旋在天区不同位置偏移不同」——一个旋转角
    只能对准某一个半径，离参考半径越远残差越大（LBN 576 实测：2.5px 内仅 11%
    的星能匹配、12px 内才 68%，星点被抹开、FWHM 胖 18%）。本函数把内点星的
    残差向量按**源坐标系**分箱到 G×G 网格、每格取中位数，供 warp 阶段双线性
    插值做局部微调。

    残差定义（参考系）：e = r_actual - M @ s。warp 时采样位置 = M⁻¹p - L⁻¹@e，
    其中 L 是 M 的线性部分（相似变换，逆有闭式）。

    返回 dict 或 None（内点太少 / 残差全空时放弃，调用方回退纯全局变换）：
        grid   (G, G, 2) float32  每格残差中位数（参考系），已裁剪到 ±local_max_px
        x0/y0/dx/dy               网格几何（源系）
        n_valid                   有样本的格数
        max                       最大残差幅度（像素）
    """
    G = int(p.get("local_grid", 8) or 8)
    cap = float(p.get("local_max_px", 3.0) or 3.0)
    src_in = np.asarray(src_in, np.float64)
    dst_in = np.asarray(dst_in, np.float64)
    if len(src_in) < 16:
        return None
    proj = np.hstack([src_in, np.ones((len(src_in), 1))]) @ np.asarray(M, np.float64).T
    e = dst_in - proj                                   # 参考系残差
    x0, y0 = float(src_in[:, 0].min()), float(src_in[:, 1].min())
    x1, y1 = float(src_in[:, 0].max()), float(src_in[:, 1].max())
    w = max(x1 - x0, 1.0)
    h = max(y1 - y0, 1.0)
    gx = np.clip(((src_in[:, 0] - x0) / w * G).astype(np.int32), 0, G - 1)
    gy = np.clip(((src_in[:, 1] - y0) / h * G).astype(np.int32), 0, G - 1)
    grid = np.full((G, G, 2), np.nan, np.float64)
    for i in range(G):
        for j in range(G):
            m = (gx == j) & (gy == i)
            if int(m.sum()) >= 2:                       # 每格至少 2 颗星才认
                grid[i, j] = np.median(e[m], axis=0)
    valid = ~np.isnan(grid[..., 0])
    if int(valid.sum()) < 4:                            # 有效格太少：放弃
        return None
    fill = np.median(grid[valid], axis=0)
    grid = np.where(np.isnan(grid), fill, grid)
    grid = np.clip(grid, -cap, cap)                     # 防过拟合
    return {"grid": grid.astype(np.float32),
            "x0": x0, "y0": y0, "dx": float(w / G), "dy": float(h / G),
            "n_valid": int(valid.sum()), "max": float(np.abs(grid).max())}


def interp_local(local, u, v):
    """在残差场（源系坐标 u, v，可为数组）处双线性插值 → (du, dv)（参考系残差）。"""
    g = local["grid"]
    G = g.shape[0]
    fx = (np.asarray(u, np.float64) - local["x0"]) / max(local["dx"], 1e-6) - 0.5
    fy = (np.asarray(v, np.float64) - local["y0"]) / max(local["dy"], 1e-6) - 0.5
    fx = np.clip(fx, 0.0, G - 1.0)
    fy = np.clip(fy, 0.0, G - 1.0)
    x0 = np.floor(fx).astype(np.int32)
    y0 = np.floor(fy).astype(np.int32)
    x1 = np.minimum(x0 + 1, G - 1)
    y1 = np.minimum(y0 + 1, G - 1)
    tx = (fx - x0)[..., None]
    ty = (fy - y0)[..., None]
    v00 = g[y0, x0]
    v10 = g[y0, x1]
    v01 = g[y1, x0]
    v11 = g[y1, x1]
    out = ((v00 * (1.0 - tx) + v10 * tx) * (1.0 - ty)
           + (v01 * (1.0 - tx) + v11 * tx) * ty)
    return out[..., 0], out[..., 1]


def solve_pair(ref_pts, ref_small, img_pts, img_small, p):
    """求把 img 帧映射到 ref 帧坐标系的变换，并用 NCC 客观校验。

    候选来源（全部交给 NCC 挑选）：
      a) 星点三角形匹配 → RANSAC 相似变换（附 scale / 旋转合理性校验）
      b) 相位相关纯平移（正负两个方向各作一候选）
    只有 NCC 达到 min_ncc 才判定对齐成功——避免「凑够内点的错误变换」污染堆栈。

    返回 dict：{ok, M, pairs, rms, ncc, overlap, method, note}
    """
    cands = []
    notes = []
    mode = p["align_mode"]

    # a) 星点匹配 + RANSAC 相似变换
    if len(ref_pts) >= 4 and len(img_pts) >= 4:
        rt, rd = build_triangles(ref_pts, p)
        it, idd = build_triangles(img_pts, p)
        votes = match_by_triangles(rt, rd, it, idd, p["match_tol"])
        if votes:
            votes.sort(key=lambda x: -x[2])
            votes = votes[: int(p["ransac_cand_max"])]
            src = np.asarray([img_pts[ii] for _, ii, _ in votes], np.float64)
            dst = np.asarray([ref_pts[ri] for ri, _, _ in votes], np.float64)
            M, inl = cv2.estimateAffinePartial2D(
                src, dst, method=cv2.RANSAC, ransacReprojThreshold=float(p["ransac_px"]),
                maxIters=8000, confidence=0.999, refineIters=20)
            if M is None:
                notes.append("RANSAC 未收敛")
            else:
                inl = (np.asarray(inl).ravel().astype(bool) if inl is not None
                       else np.zeros(len(src), bool))
                n_in = int(inl.sum())
                a, b = float(M[0, 0]), float(M[1, 0])
                scale = float(np.hypot(a, b))
                rot = abs(float(np.degrees(np.arctan2(b, a))))
                if n_in < int(p["min_pairs"]):
                    notes.append("内点不足（%d）" % n_in)
                elif not (p["scale_min"] <= scale <= p["scale_max"]):
                    notes.append("缩放异常（%.3f）" % scale)
                elif rot > float(p["max_rot_deg"]):
                    notes.append("旋转异常（%.2f°）" % rot)
                else:
                    if mode == "translation":
                        disp = dst[inl] - src[inl]
                        M = np.array([[1.0, 0.0, float(np.median(disp[:, 0]))],
                                      [0.0, 1.0, float(np.median(disp[:, 1]))]], np.float64)
                    # v1.31.4 迭代精修（开关）：RANSAC 内部已有 LM 精修，这一轮用
                    # 上轮全部内点再拟合一次，取 RMS 更小者。每帧多一次拟合（毫秒级）。
                    if p.get("refine") and mode == "similarity" and n_in >= 8:
                        try:
                            M2, inl2 = cv2.estimateAffinePartial2D(
                                src[inl], dst[inl], method=cv2.RANSAC,
                                ransacReprojThreshold=float(p["ransac_px"]),
                                maxIters=4000, confidence=0.999, refineIters=20)
                            if M2 is not None:
                                inl2 = (np.asarray(inl2).ravel().astype(bool)
                                        if inl2 is not None else np.zeros(n_in, bool))
                                if int(inl2.sum()) >= int(p["min_pairs"]):
                                    pr2 = np.hstack([src[inl][inl2],
                                                     np.ones((int(inl2.sum()), 1))]) @ M2.T
                                    rms2 = float(np.sqrt(np.mean(np.sum(
                                        (pr2 - dst[inl][inl2]) ** 2, axis=1))))
                                    pr1 = np.hstack([src[inl],
                                                     np.ones((n_in, 1))]) @ M.T
                                    rms1 = float(np.sqrt(np.mean(np.sum(
                                        (pr1 - dst[inl]) ** 2, axis=1))))
                                    if rms2 < rms1:
                                        M, inl = M2, inl2
                                        n_in = int(inl2.sum())
                                        notes.append("迭代精修 RMS %.3f→%.3f"
                                                     % (rms1, rms2))
                        except Exception:
                            pass
                    proj = np.hstack([src[inl], np.ones((n_in, 1))]) @ M.T
                    rms = float(np.sqrt(np.mean(np.sum((proj - dst[inl]) ** 2, axis=1))))
                    # v1.31.4 残差场局部修正（开关）：内点残差建网格位移场，
                    # 供 warp 阶段逐帧局部微调（治位置相关残差）。纯平移模式不做。
                    local = None
                    if p.get("local_warp") and mode == "similarity":
                        try:
                            local = build_local_field(src[inl], dst[inl], M, p)
                        except Exception:
                            local = None
                    cands.append(("相似变换" if mode == "similarity" else "纯平移",
                                  M, n_in, rms, local))
        else:
            notes.append("三角形无匹配")

    # b) 相位相关（纯平移），两个符号方向都作为候选，由 NCC 定夺
    if ref_small is not None and img_small is not None:
        try:
            (dxs, dys), resp = cv2.phaseCorrelate(np.asarray(ref_small, np.float32),
                                                  np.asarray(img_small, np.float32))
            if np.isfinite(dxs) and np.isfinite(dys):
                sx, sy = float(dxs) * VERIFY_FACTOR, float(dys) * VERIFY_FACTOR
                cands.append(("相位相关(纯平移)",
                              np.array([[1.0, 0.0, -sx], [0.0, 1.0, -sy]], np.float64),
                              0, float("nan"), None))
                cands.append(("相位相关(纯平移)",
                              np.array([[1.0, 0.0, sx], [0.0, 1.0, sy]], np.float64),
                              0, float("nan"), None))
                notes.append("相位相关响应 %.3f" % float(resp))
        except Exception as exc:
            notes.append("相位相关失败(%s)" % exc)

    out = {"ok": False, "M": None, "pairs": 0, "rms": float("nan"), "ncc": 0.0,
           "overlap": 0, "method": "-", "note": "", "local": None}
    if not cands:
        out["note"] = "；".join(notes) or "无候选变换"
        return out

    best = None
    for method, M, n_in, rms, local in cands:
        ncc, ov = ncc_small(M, ref_small, img_small)
        if best is None or ncc > best[4]:
            best = (method, M, n_in, rms, ncc, ov, local)

    method, M, n_in, rms, ncc, ov, local = best
    out.update(M=M, pairs=n_in, rms=rms, ncc=ncc, overlap=ov, method=method,
               local=local)
    if ncc >= float(p["min_ncc"]):
        out["ok"] = True
        out["note"] = "NCC %.3f" % ncc
    else:
        out["note"] = "对齐校验未通过（NCC %.3f，重叠 %d）；%s" % (ncc, ov, "；".join(notes))
    return out


def _matrix_bbox(M, W, H):
    """把 W×H 画幅四角经 2x3 变换 M 投影后，返回轴对齐包围盒 (x0, y0, x1, y1)。"""
    M = np.asarray(M, np.float64)
    corners = np.array([[0.0, 0.0], [W, 0.0], [W, H], [0.0, H]], np.float64)
    dst = corners @ M[:, :2].T + M[:, 2]
    return (float(dst[:, 0].min()), float(dst[:, 1].min()),
            float(dst[:, 0].max()), float(dst[:, 1].max()))


def split_segments(star_pts, smalls, p, log=None, W=0, H=0, on_step=None,
                   recompute=None):
    """把帧序列切成若干「指向段」，返回按时间顺序排列的帧索引列表的列表。

    判据（两级）：
      ① 相邻两帧能通过 solve_pair（含 NCC 客观校验）判为对齐成功；
      ② 段内公共交集约束：把新帧按累积变换投到段首坐标系后，与该段已有的公共交集
         求交；若交集宽或高低于原图的 seg_min_frac（默认 0.5），即使相邻两帧能对齐
         也在此切开。
    只判 ① 会漏掉「单帧位移不大、但持续累积」的情况：例如某帧只跳 1200px、与上一帧
    仍有 956px 重叠（能通过 ①），可段内全体帧的公共交集已被压到 443px
    （443/2160 ≈ 20%），成品会变成细长条。段内所有帧共享同一片天区，可互相堆栈；
    段间视场不重叠，不能合并堆栈。seg_min_frac=0 时退化为只判 ①（旧行为）。

    v1.26.0：新增可选参数 `on_step`，每比较一对相邻帧前回调一次
    `on_step("seg", 第几对, 总对数, "")`（纯进度上报，不影响任何计算与日志）。
    v1.31.2：新增可选参数 `recompute`（帧下标 → 小图）。小图存放改成「内存 / 落盘 /
    现算」三档后，取不到小图的帧由它现算 —— 只保留最近两张，避免这里自己也变成一笔
    内存账。不传时行为与旧版完全一致（取不到就按「无法对齐」切开）。
    """
    n = len(star_pts)
    if n == 0:
        return []
    frac = float(p.get("seg_min_frac", 0.0) or 0.0)
    use_box = bool(frac > 0.0 and W > 0 and H > 0)
    _rcomp = {}

    def _small(i):
        """取第 i 帧的小图：容器里有就用，没有（落盘读失败 / 现算档）就用时现算。"""
        try:
            v = smalls[i] if 0 <= i < len(smalls) else None
        except Exception:
            v = None
        if v is not None or recompute is None:
            return v
        if i in _rcomp:
            return _rcomp[i]
        try:
            v = recompute(i)
        except Exception:
            v = None
        _rcomp[i] = v
        if len(_rcomp) > 2:                  # 只留最近两张（下一帧还要用 i+1）
            for k in sorted(_rcomp)[:-2]:
                _rcomp.pop(k, None)
        return v

    segs, cur = [], [0]
    acc = np.eye(3)                              # 段首 → 当前帧的累积变换
    box = (0.0, 0.0, float(W), float(H))         # 段内公共交集（段首坐标系）
    n_pairs = n - 1
    for i in range(n_pairs):
        # v1.26.0：分段进度上报 —— 与星点检测一样只喂进度回调（界面自行节流写日志）。
        # 这里一对相邻帧要跑一次完整的 solve_pair 星点匹配（实测约 0.1 s），570 对就是
        # 一分多钟；此前这段时间日志完全空白（用户 2026-10-12 截图点名）。
        # 始终传 4 个参数：进度回调的既有签名是 (kind, i, total, text)。
        if on_step:
            try:
                on_step("seg", i + 1, n_pairs, "")
            except Exception:
                pass
        ok = False
        M_rel = None
        si, sj = _small(i), _small(i + 1)
        if (si is not None and sj is not None
                and len(star_pts[i]) >= 4 and len(star_pts[i + 1]) >= 4):
            try:
                info = solve_pair(star_pts[i], si, star_pts[i + 1], sj, p)
                ok = bool(info["ok"])
                M_rel = info.get("M")
            except Exception:
                ok = False
        new_acc, new_box, why = None, None, "相邻帧无法对齐"
        if ok and use_box and M_rel is not None:
            try:
                new_acc = (acc @ np.vstack([np.asarray(M_rel, np.float64), [0, 0, 1]]))[:2]
                bx = _matrix_bbox(new_acc, W, H)
                nb = (max(box[0], bx[0]), max(box[1], bx[1]),
                      min(box[2], bx[2]), min(box[3], bx[3]))
                if (nb[2] - nb[0]) < frac * W or (nb[3] - nb[1]) < frac * H:
                    why = ("段内公共交集将缩到 %dx%d，低于原图 %.0f%%"
                           % (max(0, int(round(nb[2] - nb[0]))),
                              max(0, int(round(nb[3] - nb[1]))), frac * 100.0))
                    ok = False
                else:
                    new_box = nb
            except Exception:
                new_acc, new_box = None, None
        if ok:
            cur.append(i + 1)
            if new_acc is not None:
                acc, box = new_acc, new_box
        else:
            segs.append(cur)
            cur = [i + 1]
            acc, box = np.eye(3), (0.0, 0.0, float(W), float(H))
            if log:
                log("段边界：%d 帧之后（%s）" % (i + 1, why))
    segs.append(cur)
    return segs



# --------------------------------------------------------------------------- #
# 变换应用
# --------------------------------------------------------------------------- #


def valid_mask_for(M, out_hw):
    ones = np.ones((out_hw[0], out_hw[1], 1), np.float32)
    warped = cv2.warpAffine(ones, M, (out_hw[1], out_hw[0]),
                            flags=cv2.INTER_NEAREST, borderMode=cv2.BORDER_CONSTANT,
                            borderValue=0.0)
    if warped.ndim == 3:
        warped = warped[:, :, 0]
    return warped > 0.999


# --------------------------------------------------------------------------- #
# 堆栈合成
# --------------------------------------------------------------------------- #

def _axis_range(a, b, lo, hi):
    """求 {x | lo <= a*x + b <= hi} 的 x 区间（a 为标量或数组，b 同形状）。

    返回 (xl, xr)，空区间时 xl > xr。a == 0（该方向与 x 无关）时按 b 是否落在
    [lo, hi] 内取 (-inf, +inf) 或空区间。v1.18.0：max 画幅逐帧有效区的解析求解。
    """
    with np.errstate(divide="ignore", invalid="ignore"):
        t0 = (lo - b) / a
        t1 = (hi - b) / a
    xl = np.minimum(t0, t1)
    xr = np.maximum(t0, t1)
    if np.any(np.asarray(a) == 0.0):
        flat = (np.asarray(a) == 0.0)
        inside = (b >= lo) & (b <= hi)
        xl = np.where(flat, np.where(inside, -np.inf, np.inf), xl)
        xr = np.where(flat, np.where(inside, np.inf, -np.inf), xr)
    return xl, xr


def valid_cols_in_band(M, ox, oy, ow, oh, W, H, slack=0.25):
    """v1.18.0：max 画幅下求本带每一行内「被源帧真实覆盖」的 x 区间 [xl, xr]（闭区间）。

    与 valid_mask_for 同口径 —— 把输出像素反投影回源图，最近邻采样点落在源图内
    （0..W-1 / 0..H-1）即算覆盖 —— 但按行解析求解一维区间，成本 O(oh)，不必为每个
    内存分带都重复 warp 一整张掩码图（3840 行 × 964 帧全量 warp 约 15s，且掩码无法
    跨带复用：逐帧整幅掩码缓存需要 GB 级内存）。slack 给边界留 0.25px 余量，用于吸收
    warpAffine 内部定点运算的精度差：宁可多留一列越界 0（实测残留 0.01%），也绝不把
    真实覆盖列误判为无效（误判会把该帧在该像素整体剔除，极端情况下产生孤立黑点）。

    实测（与 valid_mask_for 整幅真值对照 13 个相似/纯平移变换）：漏判 0 像素，残留
    0.013%；slack=0 时残留可降至 4 像素。

    返回 (xl, xr) 两个长度 oh 的 float64 数组，单位为输出画幅列号；某行为空区间时
    xl > xr（该行在本带内没有任何源像素覆盖）。
    """
    Minv = cv2.invertAffineTransform(np.asarray(M, np.float64))
    yy = np.arange(oy, oy + oh, dtype=np.float64)
    # 输出像素 (x, y) 反投影到源图：u = Minv[0,0]*x + (Minv[0,1]*y + Minv[0,2])
    bx = Minv[0, 1] * yy + Minv[0, 2]
    by = Minv[1, 1] * yy + Minv[1, 2]
    xl_u, xr_u = _axis_range(Minv[0, 0], bx, -0.5 - slack, (W - 0.5) + slack)
    xl_v, xr_v = _axis_range(Minv[1, 0], by, -0.5 - slack, (H - 0.5) + slack)
    xl = np.maximum(xl_u, xl_v)
    xr = np.minimum(xr_u, xr_v)
    return np.maximum(xl, float(ox)), np.minimum(xr, float(ox + ow - 1))


def combine_band(data, mode, kappa, iters, kappa_low=None, kappa_high=None,
                 robust_sigma=False):
    """对一叠同尺寸切片做合成（data: (n, h, w) float32，无效像素为 NaN）。

    - mean   ：均值
    - median ：中位数
    - kappa  ：迭代 Kappa-Sigma 均值（默认），剔除离群像素后取均值
    全帧无效的像素返回 0。

    v1.21.0 两项改进（都只作用于 kappa 档）：
    ① 阈值**可分侧**（**需显式给值**）：kappa_low / kappa_high 留空则都沿用 kappa
       （即对称阈值，与旧口径同形，默认输出与 v1.20.2 逐位一致）；给了值就是
       μ − κ_low·σ ≤ x ≤ μ + κ_high·σ。
    ② **稳健 σ**（robust_sigma，**默认关**）：关闭时与 v1.20.2 逐位一致（均值起点 +
       普通 σ）；开启时起点改用中位数、首轮 σ 改用 1.4826×MAD（沿帧轴逐像素），
       用于压制固定图案热像素（旧口径下同一位点反复偏高会把均值与 σ 一起抬高，
       离群点反躲进 μ+κσ 里剔不掉）。⚠️ 实测：MAD 在星翼这种「带真实视宁度散布」的
       非高斯分布上系统性偏小，会把星翼当真离群裁掉（亮星测光暗约 3%），故**默认关闭**
       ——素材无孤立热点时不要开。
    """
    finite = np.isfinite(data)
    any_valid = finite.any(axis=0)
    if mode == "mean":
        out = np.nanmean(data, axis=0, dtype=np.float32)
    elif mode == "median":
        out = np.nanmedian(data, axis=0)
    else:
        import warnings
        with warnings.catch_warnings():
            warnings.simplefilter("ignore", RuntimeWarning)   # 全 NaN 切片属正常情形
            kl = float(kappa if kappa_low is None else kappa_low)
            kh = float(kappa if kappa_high is None else kappa_high)
            masked = np.where(finite, data, np.nan)
            if robust_sigma:
                # v1.21.0（显式开关）：起点用中位数（稳健），首轮 σ 用 1.4826×MAD
                # 均值会被固定图案的热像素抬偏，中位数不会；MAD 对离群点不敏感
                mu = np.asarray(np.nanmedian(masked, axis=0), np.float32)
                _mu0 = np.nanmean(masked, axis=0, dtype=np.float32)
                mu = np.where(np.isfinite(mu), mu, _mu0)
                sd = None
                for _ in range(int(iters)):
                    dev = np.where(finite, data - mu, np.nan)
                    if sd is None:
                        # 首轮 σ：稳健量 1.4826×MAD（沿帧轴逐像素）
                        _dev_abs = np.abs(dev)
                        sd = np.asarray(1.4826 * np.nanmedian(_dev_abs, axis=0), np.float32)
                    else:
                        # 起点已稳健、首轮已剔离群：之后用普通 σ 即可（快）
                        sd = np.sqrt(np.nanmean(np.where(keep, dev * dev, np.nan),
                                                axis=0, dtype=np.float32))
                    with np.errstate(invalid="ignore"):
                        keep = finite & (data >= mu - kl * sd) & (data <= mu + kh * sd)
                    # σ 为 0 或某像素全被剔除时，保留上一轮结果
                    cnt = keep.sum(axis=0)
                    good = cnt > 0
                    new_mu = np.nanmean(np.where(keep, data, np.nan), axis=0, dtype=np.float32)
                    mu = np.where(good & np.isfinite(new_mu), new_mu, mu)
            else:
                # 默认口径：与 v1.20.2 逐位一致（均值起点 + 普通 σ；阈值可分侧）
                mu = np.nanmean(masked, axis=0, dtype=np.float32)
                for _ in range(int(iters)):
                    dev = data - mu
                    var = np.nanmean(np.where(finite & np.isfinite(dev), dev * dev, np.nan),
                                     axis=0, dtype=np.float32)
                    sd = np.sqrt(var)
                    with np.errstate(invalid="ignore"):
                        keep = finite & (data >= mu - kl * sd) & (data <= mu + kh * sd)
                    # 标准差为 0 或某像素全被剔除时，保留上一轮结果
                    cnt = keep.sum(axis=0)
                    good = cnt > 0
                    new_mu = np.nanmean(np.where(keep, data, np.nan), axis=0, dtype=np.float32)
                    mu = np.where(good & np.isfinite(new_mu), new_mu, mu)
        out = mu
    out = np.asarray(out, np.float32)
    out = np.where(any_valid & np.isfinite(out), out, 0.0)
    return out


def _sky_robust_level(vals):
    """v1.19.0：sigma-clipped 中位数 —— 稳健估计一帧的天光背景水平（ADU）。

    先用中位数起步（对亮星 / 星云结构天然不敏感），再按 MAD 稳健 σ（1.4826×MAD）
    迭代裁掉两侧尾部，避免少量亮星或大尺度结构把背景估计抬上去。样本为空返回 None。
    """
    v = np.asarray(vals, np.float64).ravel()
    v = v[np.isfinite(v)]
    if v.size == 0:
        return None
    med = float(np.median(v))
    for _ in range(3):
        sd = _sigma_robust(v)
        if not np.isfinite(sd) or sd <= 0.0:
            break
        keep = (v >= med - 3.0 * sd) & (v <= med + 3.0 * sd)
        if keep.all() or int(keep.sum()) < min(1024, v.size):
            break
        v = v[keep]
        med = float(np.median(v))
    return med


SKY_NORM_WIN_ROWS = 256           # 天光估计窗口高度（取画幅中心，行）
# v1.21.0：乘性档的增益夹幅——天光极低的帧若按 base/est 放大，低信号区噪声会同步炸开
SKY_GAIN_MIN, SKY_GAIN_MAX = 0.5, 2.0


def _estimate_sky_shifts(sources, aligns, x0, y0, cw, ch, W, H, C, p, log=None,
                         planes=None, plane_order=0):
    """v1.19.0：为每帧估计天光水平，返回归一到统一基准的加性平移量 (n, C) float32。

    估计在画幅中心窗口（min(ch, SKY_NORM_WIN_ROWS) 行）内完成，只 warp 一次、常量在
    全画幅一致 —— 若改成「每个内存分带各估一次」，带间会因天光梯度（含光害梯度）出现
    亮度台阶。窗口内先用 valid_cols_in_band 掩掉源图边界外的像素（warp 越界填的 0 不
    参与统计），再逐通道做 sigma-clipped 中位数。

    基准取全体帧估计值的逐通道中位数（比取某一张参考帧稳健）；平移量 = 基准 - 本帧。
    某帧窗口内无有效像素（极端位移 / warp 失败）时其平移量记 0，不做无依据的平移。
    只做加法、不做乘性缩放：目标相对背景的通量不变。

    v1.29.0：新增可选参数 `planes` / `plane_order` —— 启用帧内背景压平时，本函数在
    「已减掉帧内曲面」的窗口上估天光水平，与 `_finish_band()` 的合成口径一致（两者
    都按「先帧内、后组」的顺序）。不传（None / 0）时行为与 v1.28.0 逐位一致。
    """
    wh = int(min(ch, SKY_NORM_WIN_ROWS))
    yc = int(max(0, (ch - wh) // 2))
    xx = np.arange(cw, dtype=np.float64)[None, :]
    est = np.full((len(aligns), C), np.nan, np.float64)
    for k, (i, M) in enumerate(aligns):
        try:
            sub = warp_band(sources[i], M, x0, y0 + yc, cw, wh, W, H, C, p)
        except Exception as exc:
            if log:
                log("天光估计：第 %d 帧中心窗口 warp 失败，该帧不做平移（%s）"
                    % (i + 1, exc))
            continue
        # v1.29.0：先减帧内曲面再统计天光（与合成口径一致）
        if planes is not None and plane_order > 0 and np.any(planes[k] != 0):
            sub = sub - _plane_band(planes[k], plane_order, x0, y0 + yc,
                                    cw, wh, cw, ch)
        xl, xr = valid_cols_in_band(M, x0, y0 + yc, cw, wh, W, H)
        m = (xx >= xl[:, None]) & (xx <= xr[:, None])
        sub = np.where(m[:, :, None], sub, np.nan)
        for c in range(C):
            lv = _sky_robust_level(sub[:, :, c])
            if lv is not None:
                est[k, c] = lv
    est = np.where(np.isfinite(est) & (est > 0.0), est, np.nan)
    base = np.nanmedian(est, axis=0)
    base = np.where(np.isfinite(base), base, 0.0)
    shift = np.where(np.isfinite(base[None, :] - est),
                     base[None, :] - est, 0.0).astype(np.float32)
    # v1.21.0：乘性档用的逐帧增益 = 基准 / 本帧（无效帧给 1.0 = 不动），并夹幅防
    # 天光极低的帧把整幅画面放大。add 档不使用它。
    with np.errstate(invalid="ignore", divide="ignore"):
        gain = np.where(np.isfinite(est) & (est > 0.0), base[None, :] / est, 1.0)
    gain = np.clip(np.asarray(gain, np.float64), SKY_GAIN_MIN, SKY_GAIN_MAX).astype(np.float32)
    if log:
        n_ok = int(np.isfinite(est[:, 0]).sum())
        log("天光归一化：%d/%d 帧完成估计 ｜ 基准 %s ADU ｜ 逐通道平移量 %s .. %s"
            % (n_ok, len(aligns),
               " / ".join("%.1f" % b for b in base),
               " / ".join("%+.1f" % s for s in shift.min(axis=0)),
               " / ".join("%+.1f" % s for s in shift.max(axis=0))))
        if str(p.get("sky_norm_mode") or "add") == "mul":
            log("天光归一化（乘性）：逐通道增益 %s .. %s（已夹在 %.2f~%.2f）"
                % (" / ".join("%.3f" % g for g in gain.min(axis=0)),
                   " / ".join("%.3f" % g for g in gain.max(axis=0)),
                   SKY_GAIN_MIN, SKY_GAIN_MAX))
    return shift, base, gain


# v1.29.0 帧内背景压平（sky_flat）—— 逐帧拟合低阶背景曲面，合成时减掉
SKY_PLANE_DECIM = 4            # 曲面估计的降采样倍数（估计图尺寸 = 画幅 / 本值）
SKY_PLANE_GRID = 5             # 网格块数（每轴），5×5 = 25 块参与拟合
SKY_PLANE_MAX_FACTOR = 3.0     # 曲面幅度上限 = 本批幅度中位数 × 本值（超限帧跳过）


def _plane_basis(x, y, order):
    """归一化坐标上的多项式基（顺序必须与 `_plane_band` 的系数下标一致）：
    order=1 → [1, x, y]；order=2 → [1, x, y, x², xy, y²]。"""
    x = np.asarray(x, np.float64)
    y = np.asarray(y, np.float64)
    b = [np.ones_like(x), x, y]
    if int(order) >= 2:
        b += [x * x, x * y, y * y]
    return b


def _fit_plane(vals, xs, ys, order):
    """最小二乘拟合背景曲面；返回 (coef (K,), 幅度) 或 (None, 0.0)。

    coef 已**零均值化**（在参与拟合的块上曲面均值 = 0）—— 只保留「不平的部分」，
    不改变该帧原本的亮度水平。幅度 = 曲面在参与块上的 max-min（ADU），用于异常帧闸门。
    """
    k = 3 if int(order) < 2 else 6
    v = np.asarray(vals, np.float64)
    if v.size < k + 2 or not np.all(np.isfinite(v)):
        return None, 0.0
    A = np.stack(_plane_basis(xs, ys, order), axis=1)          # (m, K)
    try:
        coef, *_ = np.linalg.lstsq(A, v, rcond=None)
    except Exception:
        return None, 0.0
    coef = np.asarray(coef, np.float64)
    coef[0] -= float(np.mean(A @ coef))                        # 零均值
    z = A @ coef
    return coef, float(np.max(z) - np.min(z))


def _plane_band(coef, order, ox, oy, ow, oh, cw, ch):
    """把帧内曲面在输出画幅的 (ox, oy, ow, oh) 一带上展开成 (oh, ow, C)。

    coef 形如 (C, K)；x / y 按**全画幅**（cw × ch）中心归一到 [-1, 1] —— 与拟合时的
    口径一致，故同一套系数在任意内存分带上取值都连续，带间不会出现台阶。
    """
    coef = np.asarray(coef, np.float64)
    C = int(coef.shape[0])
    x = (np.arange(ox, ox + ow, dtype=np.float64) - cw * 0.5) / max(1.0, cw * 0.5)
    y = (np.arange(oy, oy + oh, dtype=np.float64) - ch * 0.5) / max(1.0, ch * 0.5)
    X = x[None, :]
    Y = y[:, None]
    out = np.empty((oh, ow, C), np.float32)
    for c in range(C):
        co = coef[c]
        r = co[1] * X + co[2] * Y
        if int(order) >= 2:
            r = r + co[3] * X * X + co[4] * X * Y + co[5] * Y * Y
        out[:, :, c] = (r + co[0]).astype(np.float32)
    return out


def _estimate_sky_planes(sources, aligns, x0, y0, cw, ch, W, H, C, p, log=None):
    """v1.29.0：逐帧拟合帧内背景曲面（零均值），返回 (coef (n, C, K), order, skipped)。

    口径与识别引擎的「坡度 / 方向性」一致：先把该帧按 `SKY_PLANE_DECIM` 降采样 warp
    到输出画幅（复用 warp_band 的仿射，只缩输出尺寸），再在 `SKY_PLANE_GRID`×N 网格内
    逐块取 sigma-clipped 中位数（稳健 —— 亮星 / 星云块不会把背景估计拉偏），最后对块
    中位数做最小二乘拟合。`sky_flat_order=1` 拟合倾斜平面，=2 追加弯曲项。

    异常帧闸门：曲面幅度超「本批幅度中位数 × SKY_PLANE_MAX_FACTOR」的帧判为「大尺度
    星云被当成坡度」，**跳过**帧内修正（系数置 0）并记进 skipped —— 没有这道闸，含大
    面积星云的帧会被削薄，属不可逆的有损。

    某帧降采样 warp 失败 / 有效块不足时同样跳过（系数全 0，合成时等于没做）。
    """
    order = 1 if int(p.get("sky_flat_order") or 1) < 2 else 2
    K = 3 if order == 1 else 6
    S = int(max(1, SKY_PLANE_DECIM))
    ow = int(max(8, cw // S))
    oh = int(max(8, ch // S))
    ox = int(round(x0 / float(S)))
    oy = int(round(y0 / float(S)))
    grid = int(max(3, SKY_PLANE_GRID))
    # 块中心（全画幅坐标）→ 归一化 [-1, 1]：与 _plane_band 同一口径
    gx = (np.arange(grid) + 0.5) * (cw / float(grid))
    gy = (np.arange(grid) + 0.5) * (ch / float(grid))
    nx = (gx - cw * 0.5) / max(1.0, cw * 0.5)
    ny = (gy - ch * 0.5) / max(1.0, ch * 0.5)
    NX = np.broadcast_to(nx[None, :], (grid, grid))
    NY = np.broadcast_to(ny[:, None], (grid, grid))
    # 低分辨率图上各块的行 / 列边界（np.linspace 保证覆盖整幅、不重不漏）
    ix = np.linspace(0, ow, grid + 1).astype(int)
    iy = np.linspace(0, oh, grid + 1).astype(int)
    coef = np.zeros((len(aligns), C, K), np.float64)
    amp = np.zeros(len(aligns), np.float64)
    fitted = np.zeros(len(aligns), bool)
    for k, (i, M) in enumerate(aligns):
        # 输出坐标缩到 1/S：仿射矩阵是 2×3（cv2 口径）、每行对应一个输出分量，
        # 故整行除以 S 即等价于「输出坐标缩小 S 倍后取整点采样」—— 出来的就是
        # 同一画幅的降采样图，块中位数的位置口径与全分辨率完全一致。
        Ms = np.asarray(M, np.float64) / float(S)
        try:
            low = warp_band(sources[i], Ms, ox, oy, ow, oh, W, H, C, p)
        except Exception as exc:
            if log:
                log("帧内背景：第 %d 帧降采样 warp 失败，跳过帧内修正（%s）"
                    % (i + 1, exc))
            continue
        vals = np.full((C, grid, grid), np.nan, np.float64)
        for b in range(grid):
            r0, r1 = iy[b], max(iy[b] + 1, iy[b + 1])
            for a in range(grid):
                c0, c1 = ix[a], max(ix[a] + 1, ix[a + 1])
                blk = low[r0:r1, c0:c1, :].reshape(-1, C)
                if blk.shape[0] == 0:
                    continue
                for c in range(C):
                    lv = _sky_robust_level(blk[:, c])
                    if lv is not None:
                        vals[c, b, a] = lv
        amps = []
        for c in range(C):
            m = np.isfinite(vals[c])
            if int(m.sum()) < K + 2:
                continue
            co, a = _fit_plane(vals[c][m], NX[m], NY[m], order)
            if co is None:
                continue
            coef[k, c] = co
            amps.append(a)
        if amps:
            amp[k] = max(amps)
            fitted[k] = True
    # 异常帧闸门：幅度远超本批典型值的帧不做帧内修正（多为大面积星云被当成坡度）
    skipped = []
    pos = amp[fitted & (amp > 0)]
    med = float(np.median(pos)) if pos.size else 0.0
    if med > 0.0:
        limit = med * SKY_PLANE_MAX_FACTOR
        for k in range(len(aligns)):
            if amp[k] > limit:
                coef[k] = 0.0
                skipped.append(k)
    coef = coef.astype(np.float32)
    if log:
        log("帧内背景压平：%d/%d 帧拟合完成 ｜ 曲面幅度中位数 %.1f ADU ｜ 阶数 %d%s"
            % (int(fitted.sum()), len(aligns), med, order,
               (" ｜ 幅度超限跳过 %d 帧（多为大面积星云）" % len(skipped))
               if skipped else ""))
    return coef, order, skipped


def _band_height(n_frames, width, channels, budget_mb):
    """按内存预算推算分带高度（每带同时驻留 ~6 份临时数组）。"""
    bytes_per_row = max(1, n_frames * width * channels * 4)
    rows = int((budget_mb * 1024 * 1024) / (bytes_per_row * 6))
    return max(16, min(512, rows))


COMBINE_CHUNK_MB = 96      # v1.30.0：合成分块时「单块 float32 数组」的目标上限（MB）
# v1.30.0：单带缓冲占「（可用物理内存 − 预留）」的上限。v1.31.7 起**只是兜底**——
# 正常路径由调用方传 `frac=「全局设置 → 性能 → 内存预算」`（0.40~0.90，默认 0.90），
# 没传时才用这个 0.40（直接调 `_shrink_band_h` 的老脚本 / 单测）。
BAND_SAFE_FRAC = 0.40
BAND_MIN_H = 4             # v1.30.0：保险丝的带高下限（行）


def combine_chunk_cols(n_frames, band_h, chunk_mb=None):
    """合成按列分块的块宽（v1.30.0）。

    `combine_band` 内部会为整块数据开好几份同尺寸临时数组（finite / masked / 每轮
    迭代的 dev·keep 等，实测 4~6 份）。一次拿整带时，这几份就是「单带缓冲的 4~6 倍」
    —— 2026-10-16 实测：12219 帧不分段（参与 12196 帧）、画幅 2160x3840、每带 16 行
    时单带缓冲 4823.6MB，合成一上来就在 `np.isfinite` 的 (12196, 16, 2160) bool
    （402MB）上 MemoryError。输出像素在「帧轴」上各算各的、互不影响，故按列切块的
    结果与整带逐位一致，只是临时数组降为块大小。
    """
    per_col = max(1, int(n_frames) * max(1, int(band_h)) * 4)   # 每列 float32 字节数
    cols = int((chunk_mb or COMBINE_CHUNK_MB) * 1024 * 1024 // per_col)
    return max(1, min(2048, cols))


# v1.31.6 实测（2160x3840x3，GRBG，numpy 分配峰值）：Malvar-He-Cutler 去马赛克
# 379.7MB / OpenCV 双线性 189.8MB。单份 RGB float32 输出 = 95.3MB → MHC ≈ 4 份
# （输出 + clip 临时 + 三个平面中间量 + 核卷积结果），双线性 ≈ 2 份。
# 这里按 4 份估，偏保守：估多了只是带切得更碎，不影响任何像素数值。
DEBAYER_PEAK_COPIES = 4.0


def _mem_frac(p):
    """自动档的**内存使用比例**（0.10~0.95），与 `auto_mem_budget_mb(frac=)` 同一口径。

    v1.31.7：此前只有「单带预算」读这个比例，保险丝（`BAND_SAFE_FRAC=0.40`）和
    并发带数（写死 0.5）各按自己的常数来 —— 用户在「全局设置 → 性能 → 内存预算」
    选 90%，这两处照样只用 40% / 50%，物理内存白放着。现在三处统一读这里。

    `mem_auto_frac` 为 None（CLI 未给 / 老配置）→ 用 `MEM_AUTO_FRAC`（0.90），
    与 `auto_mem_budget_mb()` 的默认完全同一口径，避免「预算按 90% 算、切分按 40% 算」。
    """
    f = p.get("mem_auto_frac") if isinstance(p, dict) else None
    if f is None:
        return MEM_AUTO_FRAC
    try:
        f = float(f)
    except (TypeError, ValueError):
        return MEM_AUTO_FRAC
    return max(MEM_AUTO_FRAC_MIN, min(MEM_AUTO_FRAC_MAX, f))


def _debayer_extra_mb(width, height, channels, bayer_pat, p):
    """**一个**进程做一次去马赛克的瞬时峰值（MB）；不适用时返回 0。

    v1.31.6 新增。这笔钱原先谁都没算：`resolve_parallel_workers()` 只按核数定进程数、
    带高保险丝 `avail_mb` 用的是整机可用内存，于是「进程数 × 去马赛克峰值」这一项
    完全在预算之外（12 进程 × 380MB ≈ 4.6GB）。调用方乘进程数后传给
    `_shrink_band_h(extra_mb=...)`，让保险丝先把这笔让出来。

    非 Bayer 帧不经过这一步。**双线性路径（`demosaic_quality=False`）刻意返回 0**：
    它同样每次约 190MB，但那是 v1.31.5 之前就存在的固定开销，历来的预算口径也一直
    没算它；补进来会改变所有老项目的切分（越界），所以本次只给 v1.31.5 **新增**的
    这笔补账，不追溯旧账。
    """
    if not bayer_pat or not bool(p.get("demosaic_quality", True)):
        return 0.0
    one = float(int(width) * int(height) * max(1, int(channels)) * 4) / 1048576.0
    return one * DEBAYER_PEAK_COPIES


def _shrink_band_h(n_frames, width, channels, band_h, avail_mb=None, log=None,
                   copies=1, extra_mb=0.0, frac=None):
    """带高保险丝（v1.30.0）：单带缓冲超过额度就逐次减半（下限 4 行）。

    `_band_height` 的 16 行地板在「参与帧数 × 带宽」极大时会自己就吃光内存（本批
    12196 帧 × 2160 列 × 3 通道 = 每行 301MB → 16 行即 4.8GB）。带高只决定「画幅
    怎么切成竖条」，每条带各算各的输出像素、合成结果与带高无关，故减半不影响任何
    数值，代价只是带数变多（同样的活切成更多条）。

    v1.31.2：`avail_mb` 缺失时**不再原样返回**（那等于保险丝整个失效）—— 按 0 处理会
    被调用方先回退成物理内存总量，见 run_stack 里 avail_mb 的取值链。

    v1.31.1：`copies` = 同一时刻要同时驻留几份带量级的内存。并行路径下，一条带的
    全部 warp 任务会一次提交、取回前逐份结果都留在内存里，与 `band_buf` 同时存在
    → 按 2 份复核（串行路径不存在这份，仍是 1 份）。只改切分，成品逐位一致。

    v1.31.6：`extra_mb` = 保险丝之外还要**另外**让出来的字节数（调用方传
    「进程数 × 单次去马赛克峰值」，见 `_debayer_extra_mb`）。与 `copies` 分开是因为
    它不是带缓冲的倍数、却同样要在主进程过线前先让出来。limit 下限 1MB，避免
    「预留比整块还大」时算出负数。

    v1.31.7：`frac` 替换写死的 `BAND_SAFE_FRAC`（0.40）—— 额度改成
    「（可用内存 − 预留）× frac」，与 `auto_mem_budget_mb(frac=)` 同一口径；`None`
    时仍用 `BAND_SAFE_FRAC` 兜底（直接调用 / 老脚本）。用户在「全局设置 → 性能 →
    内存预算」选 90%，这里就按 90% 复核，不再卡在 40%。
    """
    h = max(BAND_MIN_H, int(band_h))
    if not avail_mb or int(avail_mb) <= 0 or int(n_frames) <= 0:
        return h
    copies = max(1, int(copies))
    if frac is None:
        f = BAND_SAFE_FRAC
    else:
        f = max(MEM_AUTO_FRAC_MIN, min(MEM_AUTO_FRAC_MAX, float(frac)))
    usable = max(0.0, float(avail_mb) - MEM_RESERVE_MB)
    limit = max(1.0, usable * f - float(extra_mb or 0.0))
    while h > BAND_MIN_H:
        mb = (int(n_frames) * h * int(width) * int(channels) * 4) / 1048576.0 * copies
        if mb <= limit:
            break
        h = max(BAND_MIN_H, h // 2)
    if log and h != int(band_h):
        extra_txt = ("，另给去马赛克峰值留出 %.0fMB" % float(extra_mb)
                     if float(extra_mb or 0.0) > 0 else "")
        if copies > 1:
            log("内存分带：单带缓冲 ×%d 份超可用内存的 %.0f%%%s，"
                "带高 %d → %d 行（只影响切分，不影响成品）"
                % (copies, f * 100, extra_txt, int(band_h), h))
        else:
            log("内存分带：单带缓冲超可用内存的 %.0f%%%s，带高 %d → %d 行"
                "（只影响切分，不影响成品）"
                % (f * 100, extra_txt, int(band_h), h))
    return h


# --------------------------------------------------------------------------- #
# 输出
# --------------------------------------------------------------------------- #

def _pct_sample(flat, cap=4_000_000):
    """算分位数前先抽样：大图直接 percentile 太慢。"""
    if flat.size > cap:
        step = flat.size // cap + 1
        flat = flat[::step]
    return flat


def _sigma_robust(v):
    """稳健噪声 σ：1.4826 × MAD。

    深空图的大尺度结构（星云 / 亮星 / 天光梯度）会把普通标准差抬得很高，直接用
    std 会把黑点压到负数、预览整体发灰。MAD（中位绝对偏差）只看像素相对中位的
    散布，对亮目标和梯度不敏感，能真实反映背景噪声水平。
    """
    v = np.asarray(v)
    med = float(np.median(v))
    mad = float(np.median(np.abs(v - med)))
    return 1.4826 * mad


def _channel_black(hwc, lo_pct, lo_mode="pct", lo_sigma=2.8):
    """各通道背景黑点。

    两种口径（v1.15）：
      pct        —— 低分位（历史口径，lo_pct 生效）；
      auto_sigma —— 通道中位数 - lo_sigma × 稳健噪声 σ（1.4826×MAD，方案 D）：
                    黑点跟着背景噪声自适应，背景不再发灰、对比更干净。用稳健 σ 而非
                    普通 std，避免亮星 / 星云 / 天光梯度把黑点压得过低。统计时保留
                    全部像素（含边缘压框暗区，按要求不剔除），逐通道各算各的，
                    只去色偏、不动色比。
    天光 / LP 滤镜造成的整幅色偏就体现在这里。
    """
    auto = str(lo_mode) == "auto_sigma"
    out = []
    for c in range(hwc.shape[2]):
        v = hwc[:, :, c]
        v = v[np.isfinite(v)]
        if not v.size:
            out.append(0.0)
            continue
        s = _pct_sample(v)
        if auto:
            out.append(float(np.median(s)
                             - float(lo_sigma) * _sigma_robust(s)))
        else:
            out.append(float(np.percentile(s, lo_pct)))
    return out


def stretch_to_8bit(hwc, lo_pct, hi_pct, asinh_k, neutralize=True, gain=1.0,
                    lo_mode="pct", lo_sigma=2.8):
    """百分位 + asinh 拉伸到 8bit。

    neutralize=True 且数据为彩色时：先按各通道自身的低分位黑点平移（背景中性化），
    再用统一白点拉伸——只去色偏，不逐通道单独拉伸，所以星云 / 星点的通道比例
    原样保留。天光被 LP 滤镜染成某色时，这一步把预览拉回中性，避免把「滤镜色偏」
    误读成「目标本身颜色」。灰度数据该参数无效。

    gain（v1.14）：线性域亮度增益，在黑点 / 白点归一化之后施加（乘在 0~1 的归一化
    结果上），1.0 = 不提亮。UI 的 EV 滑块按 gain = 2^EV 换算。

    lo_mode / lo_sigma（v1.15，方案 D）：黑点口径。"auto_sigma" 时黑点＝各通道
    中位数 - lo_sigma × 稳健噪声 σ（1.4826×MAD，lo_pct 不生效）；"pct" 为历史
    低分位口径。
    """
    d = np.asarray(hwc, np.float32)
    finite = np.isfinite(d)
    if not finite.any():
        return np.zeros(d.shape[:2], np.uint8)
    color = d.ndim == 3 and d.shape[2] > 1
    if color and neutralize:
        d = d.copy()                                   # 不改调用方的原数组
        his = []
        for c, lo_c in enumerate(_channel_black(d, lo_pct, lo_mode, lo_sigma)):
            d[:, :, c] -= lo_c
            v = d[:, :, c]
            v = v[np.isfinite(v)]
            his.append(float(np.percentile(_pct_sample(v), hi_pct)) if v.size else 1.0)
        lo = 0.0
        hi = max(his) if his else 1.0                  # 统一白点：亮体色比不被改动
    else:
        sample = _pct_sample(d[finite])
        if str(lo_mode) == "auto_sigma":
            lo = float(np.median(sample)
                       - float(lo_sigma) * _sigma_robust(sample))
        else:
            lo = float(np.percentile(sample, lo_pct))
        hi = float(np.percentile(sample, hi_pct))
    if hi <= lo:
        hi = lo + 1.0
    # 亮度增益在归一化之后、clip 之前施加：若提前乘到 d 上，百分位会跟着自适应，
    # 等于白调。gain>1 提亮、<1 压暗；只影响预览 / PNG，不动 FITS 里的像素。
    g = float(gain) if gain else 1.0
    x = np.clip((d - lo) / (hi - lo) * g, 0.0, 1.0)
    if asinh_k and asinh_k > 0:
        x = np.arcsinh(x * asinh_k) / np.arcsinh(asinh_k)
    x = np.where(finite, x, 0.0)
    if x.ndim == 3 and x.shape[2] > 1:
        return (x * 255.0 + 0.5).astype(np.uint8)      # RGB
    return (x[:, :, 0] * 255.0 + 0.5).astype(np.uint8)


def read_stack_hwc(path):
    """读回堆栈成品 FITS，返回 float32 (H, W, C)（纯读取，不写盘）。

    v1.14：GUI「成品预览」的直接数据源——预览改为对已写出的成品 FITS 现场拉伸，
    调预览参数（亮度 / 白点 / asinh）时不必重跑堆栈，也不需要任何 PNG 文件。
    BSCALE / BZERO 由 astropy 自动应用；2D 灰度补成单通道；少数「通道在最前」的
    写法（NAXIS1=C）自动挪到最后一维。
    """
    from astropy.io import fits
    with fits.open(path, memmap=False) as hdul:
        data = hdul[0].data
        data = None if data is None else np.asarray(data)
    if data is None:
        raise ValueError("FITS 无像素数据：%s" % path)
    if data.ndim == 2:
        data = data[:, :, None]
    elif data.ndim == 3:
        if data.shape[2] not in (1, 3, 4) and data.shape[0] in (1, 3, 4):
            data = np.moveaxis(data, 0, -1)
    elif data.ndim > 3:
        data = data.reshape(data.shape[0], data.shape[1], -1)
    return np.ascontiguousarray(data, np.float32)


def downsample_hwc(hwc, max_side):
    """预览用降采样：最长边压到 max_side 以内（整数步进切片，不插值、极快）。

    只用于屏幕显示；成品 FITS 与 PNG 落盘都走全分辨率，不受影响。
    """
    if not max_side or max_side <= 0:
        return hwc
    h, w = hwc.shape[:2]
    step = int(math.ceil(float(max(h, w)) / float(max_side)))
    if step <= 1:
        return hwc
    return np.ascontiguousarray(hwc[::step, ::step])


def save_fits_stack(path, data, header_extra=None):
    from astropy.io import fits
    hdu = fits.PrimaryHDU(np.asarray(data, np.float32))
    hdr = hdu.header
    hdr["BZERO"] = 0.0
    hdr["BSCALE"] = 1.0
    for k, v in (header_extra or {}).items():
        try:
            hdr[k[:8]] = v
        except Exception:
            continue
    hdu.writeto(path, overwrite=True)


def save_fits_stack16(path, data, header_extra=None, scale=None):
    """另存 16 位整数 FITS（BITPIX=16 + BZERO=32768，与 ZWO 相机原始帧同一约定）。

    给 Siril / ZWO ASIFitsView 这类对 16 位整数最友好的查看器用：无符号 16 位 +
    线性数据，直接可读、可继续在 Siril 里做背景提取 / 拉伸 / 测光。

    标度规则：scale=None 或 0 → 自动。默认不放大（scale=1），即像素值仍是源帧的
    ADU 标度（天文惯例，便于与单帧同尺度比较、测光结果可比）；只有峰值超过
    65535 时才按 65535/峰值 等比压缩。绝不引入非线性或逐通道拉伸。
    """
    from astropy.io import fits
    d = np.asarray(data, np.float32)
    peak = float(np.nanmax(d)) if d.size else 0.0
    if scale:
        s = float(scale)
    elif peak > 65535.0:
        s = 65535.0 / peak
    else:
        s = 1.0
    arr = np.clip(np.rint(d * s), 0, 65535).astype(np.uint16)
    hdu = fits.PrimaryHDU(arr)
    hdr = hdu.header
    hdr["BZERO"] = 32768.0
    hdr["BSCALE"] = 1.0
    hdr["BUNIT"] = "ADU"
    for k, v in (header_extra or {}).items():
        try:
            hdr[k[:8]] = v
        except Exception:
            continue
    hdr["BITDEP"] = 16          # 本文件位深
    hdr["LINEAR"] = 1           # 线性数据，未做拉伸
    hdr["ADUSCL"] = float(s)    # 写盘前的等比标度（1=与源帧同 ADU 标度）
    hdu.writeto(path, overwrite=True)


def save_png_preview(path, img8):
    ok, buf = cv2.imencode(".png", img8 if img8.ndim == 2 else cv2.cvtColor(img8, cv2.COLOR_RGB2BGR))
    if not ok:
        raise IOError("PNG 编码失败")
    with open(path, "wb") as f:
        f.write(buf.tobytes())


# --------------------------------------------------------------------------- #
# 星点缓存（v1.10）：命中帧跳过读盘与星点检测
# --------------------------------------------------------------------------- #

STAR_CACHE_VER = "v1"


def _star_cache_sig(p):
    """检测参数签名：任一检测相关参数变化即整体失效（宁可重算，不用错数据）。"""
    return "|".join([STAR_CACHE_VER, __version__,
                     "%.3f" % float(p["star_sigma"]), str(int(p["star_min_area"])),
                     str(int(p["star_max_area"])), str(int(p["max_stars"])),
                     "1" if p["debayer"] else "0", str(p["bayer_pattern"])])


def _frame_key(path):
    """帧指纹：文件名 + 字节数 + 修改时间；源帧被替换 / 重导过即不再命中。"""
    try:
        st = os.stat(path)
        return "%s|%d|%d" % (os.path.basename(path), int(st.st_size), int(st.st_mtime))
    except OSError:
        return os.path.basename(path)


PROCESS_SUBDIR = "process_files"      # 过程文件子目录名（v1.13：默认落在源帧文件夹下）


def process_dir(p, files):
    """过程文件（星点缓存 / 对齐数据 / 对齐报告）的落点。

    v1.13：默认落「源帧文件夹\\process_files」子目录（不再散落在源帧根目录，便于
    整目录打包 / 删除）；process_dir 参数填了就直接用该目录（不再套子目录）。
    一律不跟随 out_dir，二次运行就地命中（缓存复用 / 矩阵复用），不会散到别处。
    """
    d = str(p.get("process_dir") or "").strip()
    if d:
        return os.path.abspath(os.path.expanduser(d))
    if files:
        return os.path.join(os.path.dirname(os.path.abspath(files[0])), PROCESS_SUBDIR)
    base = os.path.abspath(p["out_dir"]) if p["out_dir"] else os.getcwd()
    return os.path.join(base, PROCESS_SUBDIR)


def process_file(p, files, name):
    """解析过程文件路径：只给文件名（不含目录部分）时落在过程文件目录。"""
    name = str(name or "").strip()
    if not name or os.path.isabs(name) or os.path.dirname(name):
        return name
    return os.path.join(process_dir(p, files), name)


# --------------------------------------------------------------------------- #
# 对齐小图的存放（v1.31.2）：内存 → 硬盘暂存 → 用时现算
# --------------------------------------------------------------------------- #
# 背景：小图（highpass_small）只在分段与对齐用得到，堆栈阶段一点用不到，但此前是
# 一整批常驻内存的普通 list（2160x3840 时 1.98MB/帧 → 20000 帧 38.6GB，没有任何
# 上限）。现在按「放不放得进内存」三档走：够放就全留（与旧行为完全一致）；超出就
# 整批改写硬盘暂存、用到哪帧读哪帧；硬盘也写不进去（空间不足 / 没权限）就什么都不
# 存，由调用方既有的「取不到就用时现算」兜底。三档算法完全一致 —— 小图始终由同一段
# 代码从同一帧算出来，故成品逐位不变，代价只是「多读一遍盘」。
SMALLS_SUBDIR = "smalls_cache"      # 小图暂存子目录名（落在过程文件目录下）
SMALLS_RAM_RESERVE_MB = 2048        # 判「装得下」时先给系统留的量（MB）
SMALLS_DISK_RESERVE_MB = 512        # 选硬盘暂存时要求的最低剩余空间（MB）


def smalls_dir(p, files):
    """本次运行的小图暂存目录（独占，跑完即删）。"""
    return os.path.join(process_dir(p, files), SMALLS_SUBDIR)


def small_bytes_of(H, W, factor=VERIFY_FACTOR):
    """一帧高通小图的字节数（与 highpass_small 的尺寸口径严格一致）。"""
    try:
        return max(8, int(W) // int(factor)) * max(8, int(H) // int(factor)) * 4
    except Exception:
        return 0


def save_small_file(path, arr):
    """把一帧小图**原样（float32）**写成单独文件：不压缩、不降精度，读回逐位一致。"""
    np.save(path, np.ascontiguousarray(arr, np.float32))


def load_small_ref(ref):
    """把「小图引用」变成数组：ndarray 原样返回，字符串按路径读回，失败返回 None。"""
    if ref is None or isinstance(ref, np.ndarray):
        return ref
    try:
        return np.ascontiguousarray(np.load(str(ref), allow_pickle=False),
                                    np.float32)
    except Exception:
        return None


def clear_smalls_dir(path, log=None):
    """清空小图暂存目录：只删本目录内自己写出的 .npy / .part，再尝试删空目录。"""
    if not path or not os.path.isdir(path):
        return 0
    n = 0
    try:
        for nm in os.listdir(path):
            if not (nm.endswith(".npy") or nm.endswith(".part")):
                continue
            try:
                os.remove(os.path.join(path, nm))
                n += 1
            except OSError:
                pass
        try:
            os.rmdir(path)
        except OSError:
            pass
    except OSError:
        pass
    return n


def _drop_smalls_temp(prep, log=None):
    """删掉本次运行写出的小图暂存目录（内存档 / 现算档没有目录 → 什么都不做）。

    成功、失败、中止三条路径都要走到 —— 小图暂存是纯中间产物，跑完一律清掉；
    `clean_process` 开不开都一样（它管的是星点缓存那类可复用的过程文件）。
    """
    try:
        st = (prep or {}).get("smalls")
        d = getattr(st, "dir", None)
        if d and getattr(st, "mode", "") == "disk":
            n = clear_smalls_dir(d)
            if log and n:
                log("对齐小图暂存：已清理 %d 个临时文件" % n)
    except Exception:
        pass


class SmallStore(object):
    """对齐小图容器：够放内存就全留、否则落盘按需读回、都不行就让调用方现算。

    对调用方保持「像 list 一样」的接口（`len()` / `smalls[i]` / `... is None`）：
    磁盘档下 `smalls[i]` 现场读回，读得到就给数组、读不到给 None —— 而两个取用处
    本来就有「取不到就用时现算」的写法，所以第三档不需要任何额外分支。
    内存档与磁盘档共用一个最多 3 张的小图缓存：分段阶段是「i 与 i+1 交替访问」，
    因此每帧只读一次盘，且磁盘档常驻内存不超过 3 张（≈6MB）。
    """

    LRU = 3

    def __init__(self, n, mode="mem", dir_path=None, log=None):
        self.n = int(n)
        self.mode = mode                 # mem（全留内存）/ disk（落盘）/ none（现算）
        self.dir = dir_path
        self.mem = [None] * self.n
        self.paths = [None] * self.n
        self.failed = 0
        self._lru = {}
        self._log = log

    # ---------------- 写入侧 ----------------
    def path_of(self, i):
        return os.path.join(self.dir or "", "s_%07d.npy" % int(i))

    def new_path(self, i):
        """给子进程预留一帧的落盘路径（内存档 / 现算档返回 None = 不写盘）。"""
        if self.mode != "disk":
            return None
        path = self.path_of(i)
        self.paths[i] = path
        return path

    def put_array(self, i, arr):
        """本进程算出来的小图（串行检测 / 星点缓存命中）。arr 为 None 时什么都不做。"""
        if arr is None or not (0 <= int(i) < self.n):
            return
        if self.mode == "mem":
            self.mem[i] = arr
            return
        if self.mode == "disk":
            path = self.path_of(i)
            try:
                save_small_file(path, arr)
                self.paths[i] = path
            except Exception as exc:
                self.paths[i] = None
                self._note("小图写盘失败（%s: %s）→ 该帧改用时现算"
                           % (type(exc).__name__, exc))
            return
        # mode == "none"：什么都不留，调用方用时现算

    # ---------------- 读取侧 ----------------
    def ref(self, i):
        """本帧的小图引用：内存档给数组、磁盘档给路径、没有给 None。

        并行对齐把引用原样交给子进程（磁盘档下子进程自己读盘），主进程因此不必为
        整批小图各持一份数组 —— 这正是「一次全提交」时内存被吃回去的那笔账。
        """
        if not (0 <= int(i) < self.n):
            return None
        if self.mode == "mem":
            return self.mem[i]
        if self.mode == "disk":
            path = self.paths[i]
            try:
                return path if (path and os.path.isfile(path)) else None
            except OSError:
                return None
        return None

    def __len__(self):
        return self.n

    def __getitem__(self, i):
        try:
            i = int(i)
        except Exception:
            return None
        if not (0 <= i < self.n):
            return None
        hit = self._lru.get(i)
        if hit is not None:
            return hit
        ref = self.ref(i)
        if isinstance(ref, np.ndarray):
            arr = ref
        elif isinstance(ref, str):
            arr = load_small_ref(ref)
            if arr is None:
                self._note("小图暂存读失败（%s）→ 该帧改用时现算"
                           % os.path.basename(ref))
        else:
            arr = None
        if arr is not None and self.LRU > 0:
            try:
                self._lru[i] = arr
                while len(self._lru) > self.LRU:
                    self._lru.pop(next(iter(self._lru)))
            except Exception:
                pass
        return arr

    def _note(self, msg):
        self.failed += 1
        if self.failed == 1 and self._log:
            self._log(msg + "（后续同类提示不再重复）")

    def release(self):
        """放掉内存里的小图（分带阶段完全用不到）—— 磁盘档只是清掉几张缓存。"""
        self.mem = [None] * self.n
        try:
            self._lru.clear()
        except Exception:
            pass


def plan_smalls_store(files, p, H, W, avail_mb, log=None):
    """决定这批小图怎么放：内存 → 硬盘暂存 → 用时现算（v1.31.2）。

    判据只看「放不放得进内存」：总量 ≤（当时可用内存 − 2GB）就全留内存（与旧行为
    一致）；超出就**整批**改写硬盘暂存（不做跑到一半再切换，行为好预测）；硬盘空间
    不够或写不进去，就什么都不存，由调用方「用时现算」兜底。可用内存探测不到时按
    「装不下」处理 —— 宁可慢一点，也不赌内存。
    """
    n = int(len(files or []))
    per = small_bytes_of(H, W)
    if n <= 0 or per <= 0:
        return SmallStore(n, "none", log=log)
    total_mb = n * per / 1048576.0
    avail = float(avail_mb or 0)
    if avail > 0 and total_mb <= max(0.0, avail - SMALLS_RAM_RESERVE_MB):
        if log:
            log("对齐小图：%d 帧共 %.2f GB，装得进本机可用内存（%dMB）→ 全部留在内存"
                % (n, total_mb / 1024.0, int(avail)))
        return SmallStore(n, "mem", log=log)

    d = smalls_dir(p, files)
    free_mb = 0.0
    try:
        clear_smalls_dir(d)                  # 清掉上次异常退出留下的残件
        os.makedirs(d, exist_ok=True)
        free_mb = shutil.disk_usage(d).free / 1048576.0
    except Exception as exc:
        if log:
            log("对齐小图：%d 帧共 %.2f GB，超出可用内存，但硬盘暂存目录不可用（%s: %s）"
                "→ 改为用到时重新计算（成品不变，慢一些）"
                % (n, total_mb / 1024.0, type(exc).__name__, exc))
        return SmallStore(n, "none", log=log)

    if free_mb >= total_mb + SMALLS_DISK_RESERVE_MB:
        if log:
            log("对齐小图：%d 帧共 %.2f GB，超出本机可用内存（%s）→ 改写硬盘暂存"
                "（%s，占 %.2f GB），用到时按需读回，跑完自动删除"
                % (n, total_mb / 1024.0,
                   ("%dMB" % int(avail)) if avail > 0 else "探测不到",
                   d, total_mb / 1024.0))
        return SmallStore(n, "disk", dir_path=d, log=log)

    if log:
        log("对齐小图：%d 帧共 %.2f GB，超出可用内存，而暂存目录所在盘只剩 %.2f GB"
            "（需 %.2f GB）→ 改为用到时重新计算（成品不变，慢一些）"
            % (n, total_mb / 1024.0, free_mb / 1024.0,
               (total_mb + SMALLS_DISK_RESERVE_MB) / 1024.0))
    try:
        os.rmdir(d)
    except OSError:
        pass
    return SmallStore(n, "none", log=log)


def _small_ref(store, i):
    """取第 i 帧的小图引用：SmallStore 给「数组或路径」，普通 list 给数组。"""
    if hasattr(store, "ref"):
        return store.ref(i)
    try:
        return store[i] if 0 <= int(i) < len(store) else None
    except Exception:
        return None


def _small_or_recompute(store, i, sources, p):
    """取第 i 帧的对齐小图：容器里有就直接用，没有就用时现算（第三档兜底）。"""
    v = None
    try:
        if 0 <= int(i) < len(store):
            v = store[i]
    except Exception:
        v = None
    if v is not None:
        return v
    try:
        src = sources[i] if (sources and 0 <= int(i) < len(sources)) else None
        if src is None:
            return None
        return highpass_small(frame_luma(src.full(p)))
    except Exception:
        return None


def clean_process_files(p, files, results=None, log=None):
    """删除本次运行写出的**纯中间产物**（星点缓存）。返回删除的文件数。

    clean_process=True 时由引擎在整批结束后调用：只逐条删已知路径（缺失即跳过），
    绝不做目录通配扫描，因此不会误伤用户的其它文件；删完后若过程目录已空，一并
    移除这个空目录（只删空目录）。成品 FITS / PNG 不在清理范围内。

    v1.20.2：**不再删对齐数据 / 对齐报告 CSV**（此前 `out_reg`、`out_report` 都在
    清理名单里）。理由：这份 CSV 一人兼两职 —— 既是给人看的「对齐报告」，又是下次
    复用对齐矩阵的**唯一输入**（`pipeline_runner._build_reg_hint` 的复用条件就是
    「它还在」）。把它当过程垃圾清掉，直接导致两件事：界面上勾了「报告」却跑完即
    消失（用户反馈「等于没有」），以及对齐数据复用永远命中不了。它只有几百 KB，
    留在过程目录里远比对不上账划算。星点缓存才是真·中间产物（大、可再生），照旧清。
    """
    def _log(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    targets = []
    if p.get("star_cache"):
        targets.append(star_cache_path(p, files))

    seen, n = set(), 0
    for path in targets:
        ap_ = os.path.abspath(path)
        if ap_ in seen:
            continue
        seen.add(ap_)
        try:
            if os.path.isfile(ap_):
                os.remove(ap_)
                n += 1
                _log("已清理过程文件：%s" % ap_)
        except OSError as exc:
            _log("过程文件清理失败（%s）：%s" % (os.path.basename(ap_), exc))
    for d in sorted({os.path.dirname(x) for x in seen}):
        try:
            if os.path.isdir(d) and not os.listdir(d):
                os.rmdir(d)
                _log("已移除空的过程文件目录：%s" % d)
        except OSError:
            pass
    if n == 0:
        _log("过程文件清理：本次没有可清理的过程文件（成品不受影响）")
    return n


def star_cache_path(p, files):
    pth = str(p.get("star_cache_path") or "").strip()
    if pth:
        return pth
    return os.path.join(process_dir(p, files), "%s_星点缓存.npz" % p["out_prefix"])


def load_star_cache(p, files, geom=None, log=None):
    """读星点缓存 → {帧指纹: (pts, flux, fwhm, small)}。

    文件缺失 / 参数签名不符 / 帧几何不符 → 返回 {}（调用方老老实实重算）。
    只取本次参与堆栈的帧，避免无关帧白占内存。
    """
    path = star_cache_path(p, files)
    if not os.path.isfile(path):
        return {}
    want = set(_frame_key(f) for f in files)
    try:
        with np.load(path, allow_pickle=False) as z:
            if str(z["sig"]) != _star_cache_sig(p):
                if log:
                    log("星点缓存：检测参数已改动，缓存作废并重算（%s）"
                        % os.path.basename(path))
                return {}
            if geom is not None:
                g = json.loads(str(z["geom"]))
                got = (int(g.get("H", 0)), int(g.get("W", 0)), int(g.get("C", 0)),
                       str(g.get("layout", "")), str(g.get("bayer", "")))
                if got != tuple(geom):
                    if log:
                        log("星点缓存：帧几何与本次不一致，缓存作废并重算")
                    return {}
            out = {}
            for i, k in enumerate(str(x) for x in z["keys"].tolist()):
                if k not in want:
                    continue
                out[k] = (z["pts_%d" % i], z["flux_%d" % i],
                          float(z["fwhm_%d" % i]), z["small_%d" % i])
        if log and out:
            log("星点缓存：命中 %d/%d 帧（跳过读盘与星点检测）" % (len(out), len(files)))
        return out
    except Exception as exc:
        if log:
            log("星点缓存不可用（%s），已忽略并重算" % exc)
        return {}


def save_star_cache(p, files, geom, entries, log=None):
    """把 entries（帧指纹 → 数据）并入缓存文件（同指纹项覆盖后整体重写）。

    用未压缩 npz：写入快、读取免解压（单帧约 0.5MB：星点 + 高通小图）。写盘经
    临时文件 + 原子替换，中途中断不会留下半个坏缓存。
    """
    if not entries:
        return ""
    path = star_cache_path(p, files)
    try:
        merged = load_star_cache(p, files, geom=geom)
        merged.update(entries)
        keys = sorted(merged.keys())
        arrs = {"sig": np.array(_star_cache_sig(p)),
                "geom": np.array(json.dumps({"H": geom[0], "W": geom[1], "C": geom[2],
                                             "layout": geom[3], "bayer": geom[4]})),
                "keys": np.array(keys)}
        for i, k in enumerate(keys):
            pts, flux, fw, small = merged[k]
            arrs["pts_%d" % i] = np.asarray(pts, np.float32)
            arrs["flux_%d" % i] = np.asarray(flux, np.float32)
            arrs["fwhm_%d" % i] = np.float32(fw)
            arrs["small_%d" % i] = np.asarray(small, np.float32)
        tmp = path + ".part.npz"
        os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
        np.savez(tmp, **arrs)
        os.replace(tmp, path)
        if log:
            log("星点缓存：已写入 %d 帧（%s，%.1f MB）"
                % (len(keys), os.path.basename(path),
                   os.path.getsize(path) / 1048576.0))
        return path
    except Exception as exc:
        if log:
            log("星点缓存写入失败（%s），已跳过（不影响本次堆栈）" % exc)
        return ""


# --------------------------------------------------------------------------- #
# 对齐数据（每帧变换矩阵）落盘 / 复用（v1.10）：与对齐报告共用一套 CSV
# --------------------------------------------------------------------------- #

REG_COLS = ["文件", "段号", "状态", "星点数", "FWHM", "匹配对数", "残差RMS", "NCC",
            "dx", "dy", "旋转deg", "缩放", "M00", "M01", "M02", "M10", "M11", "M12",
            "方法", "备注"]


def write_reg_csv(path, files, ref_i, rows, geom, seg_no=1, log=None):
    """把对齐数据（每帧 2x3 变换矩阵 + 统计）写成 CSV。

    首行是 "# meta=..." 注释（记参考帧、几何、段号），供 reg_in 复用；其余为
    REG_COLS 各列。矩阵列为空表示该帧对齐失败（无矩阵可复用）。
    """
    meta = {"ref": os.path.basename(files[ref_i]) if files else "",
            "ref_index": int(ref_i) + 1, "H": int(geom[0]), "W": int(geom[1]),
            "C": int(geom[2]), "layout": str(geom[3]), "bayer": str(geom[4] or ""),
            "seg_no": int(seg_no), "software": "AstroStack %s" % __version__}

    def _num(v, fmt, dflt=""):
        try:
            v = float(v)
        except (TypeError, ValueError):
            return dflt
        return fmt % v if np.isfinite(v) else dflt

    os.makedirs(os.path.dirname(os.path.abspath(path)) or ".", exist_ok=True)
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        f.write("# meta=%s\n" % json.dumps(meta, ensure_ascii=False))
        f.write(",".join(REG_COLS) + "\n")
        for r in rows:
            M = r.get("M")
            # 矩阵按 12 位有效数字落盘：8 位小数会让复用路径与首跑出现约
            # 1e-8 像素的矩阵差，warp 插值边界随之抖动、成品无法逐像素复现
            m6 = ["", "", "", "", "", ""] if M is None else [
                "%.12g" % float(M[a, b]) for a, b in
                ((0, 0), (0, 1), (0, 2), (1, 0), (1, 1), (1, 2))]
            vals = [str(r["file"]), str(int(r.get("seg", 1))), str(r.get("status", "")),
                    str(int(r.get("stars", 0))), _num(r.get("fwhm", 0.0), "%.2f"),
                    str(int(r.get("pairs", 0))), _num(r.get("rms"), "%.3f"),
                    _num(r.get("ncc", 0.0), "%.3f"),
                    _num(r.get("dx"), "%.2f"), _num(r.get("dy"), "%.2f"),
                    _num(r.get("rot"), "%.2f"), _num(r.get("scale"), "%.5f")] + m6 + \
                [str(r.get("method", "")), str(r.get("note", "")).replace(",", "；")]
            f.write(",".join(vals) + "\n")
    if log:
        log("已写出对齐数据：%s（%d 帧）" % (path, len(rows)))
    return path


def load_reg_csv(path):
    """读对齐数据 CSV → (rows_by_name, meta, err)；err 非空表示整体不可用。"""
    if not os.path.isfile(path):
        return {}, {}, "文件不存在：%s" % path
    meta, out = {}, {}
    try:
        with open(path, "r", encoding="utf-8-sig", newline="") as f:
            lines = f.readlines()
        body = []
        for ln in lines:
            if ln.startswith("#"):
                if "meta=" in ln:
                    try:
                        meta = json.loads(ln.split("meta=", 1)[1].strip())
                    except ValueError:
                        meta = {}
                continue
            body.append(ln)
        for row in csv.DictReader(body):
            nm = (row.get("文件") or "").strip()
            if not nm:
                continue

            def _f(key, dflt=0.0):
                try:
                    return float((row.get(key) or "").strip())
                except ValueError:
                    return dflt

            M = None
            try:
                if (row.get("M00") or "").strip():
                    M = np.array([[float(row["M00"]), float(row["M01"]), float(row["M02"])],
                                  [float(row["M10"]), float(row["M11"]), float(row["M12"])]],
                                 np.float64)
            except (KeyError, ValueError):
                M = None
            out[nm] = {"seg": int(_f("段号", 1)), "status": (row.get("状态") or "").strip(),
                       "stars": int(_f("星点数", 0)), "fwhm": _f("FWHM", 0.0),
                       "pairs": int(_f("匹配对数", 0)),
                       "rms": _f("残差RMS", float("nan")), "ncc": _f("NCC", 0.0),
                       "dx": _f("dx", float("nan")), "dy": _f("dy", float("nan")),
                       "rot": _f("旋转deg", float("nan")), "scale": _f("缩放", float("nan")),
                       "method": (row.get("方法") or "").strip(),
                       "note": (row.get("备注") or "").strip(), "M": M}
    except Exception as exc:
        return {}, {}, "%s: %s" % (type(exc).__name__, exc)
    if not out:
        return {}, {}, "没有可用的对齐数据行（%s）" % path
    return out, meta, ""


# --------------------------------------------------------------------------- #
# 主流程
# --------------------------------------------------------------------------- #


def _prepare(files, p, on_step=None, stop_flag=None, log=None):
    """探测几何 + 逐帧星点检测 + 指向分段（v1.5.0 起不缓存像素；除小图暂存外零临时文件）。

    逐帧只读一次用于星点检测，读完即丢；像素始终留在源文件里，堆栈阶段由
    FrameSource 按行带只读映射取用。run_stack 与 run_stack_all_segments 共用：
    逐段堆栈只准备一次，各段复用同一份 sources / star_pts / smalls / segs。
    返回 dict（ok=False 时 error 给出原因）。

    v1.31.2：对齐小图（1.98MB/帧）不再无条件整批常驻内存 —— `plan_smalls_store()`
    按「放不放得进内存」选三档：全留内存 / 落盘暂存（跑完即删）/ 到时现算。前两档
    对下游透明（`prep["smalls"]` 仍像 list 一样用）。
    """
    prep = {"ok": False, "error": "", "stopped": False, "elapsed": 0.0,
            "layout": "", "H": 0, "W": 0, "C": 0, "bayer": "",
            "star_pts": [], "star_flux": [], "smalls": [], "load_fail": [],
            "segs": [], "n_seg": 1, "sources": [],
            # v1.16 性能自适应：本轮实际生效的并行进程数 / 内存预算 / 可用内存 / GPU 后端
            "workers": 1, "mem_budget_mb": 0, "avail_mb": 0,
            "gpu_backend": "cpu", "gpu_info": {}}

    def _log(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    def _step(kind, i, total, text=""):
        if on_step:
            try:
                on_step(kind, i, total, text)
            except Exception:
                pass

    def _stopped():
        return bool(stop_flag and stop_flag())

    t0 = time.time()
    files = [f for f in (files or []) if os.path.isfile(f)]
    if not files:
        prep["error"] = "没有可堆栈的帧"
        _log(prep["error"])
        return prep

    # ---------------- ⓪ 性能自适应（v1.16）：内存预算 / GPU 旁路 ---------------- #
    # 只读探测本机可用物理内存 → 自动推算单带内存预算（不再写死 512MB）；比例由
    # mem_auto_frac 给（None=引擎默认，v1.31.0 起 90%；v1.27.0 起界面可调）。并行进程数在下列逐帧
    # 检测开工前按档位确定。结果都写回 params，run_stack 分带阶段复用同一口径。
    if int(p.get("mem_budget_mb", 0) or 0) <= 0:
        p["mem_budget_mb"] = auto_mem_budget_mb(log=_log,
                                                frac=p.get("mem_auto_frac"))
    avail_mb = available_memory_mb()
    prep["avail_mb"] = int(avail_mb) if avail_mb else 0
    prep["mem_budget_mb"] = int(p["mem_budget_mb"])
    gpu_backend, gpu_info = resolve_gpu_backend(p, log=_log)
    p["gpu_backend"] = gpu_backend          # 供 run_stack / 报告记录本轮实际计算后端
    prep["gpu_backend"], prep["gpu_info"] = gpu_backend, gpu_info

    try:
        # ---------------- ① 探测几何 + 逐帧星点检测（不落任何像素） ---------------- #
        FrameSource._cache_left = int(p["mem_budget_mb"]) * 1024 * 1024
        src0 = FrameSource(files[0], p).probe(p)
        H, W, C = src0.H, src0.W, src0.C
        layout, bayer = src0.layout, src0.bayer
        prep.update(H=H, W=W, C=C, layout=layout, bayer=bayer)
        if bayer:
            _log("彩色去马赛克：BAYERPAT=%s（warp 前完成）" % bayer)

        # 对齐小图怎么放（v1.31.2）：装得进内存就全留（旧行为）/ 超出就落盘 / 盘用不了
        # 就现算。放不住整批小图时，这一步同时决定了后面分段与对齐的取数方式。
        store = plan_smalls_store(files, p, H, W, prep.get("avail_mb"), log=_log)
        prep["smalls"] = store
        prep["smalls_mode"] = store.mode
        prep["smalls_dir"] = store.dir or ""

        # 星点缓存（可选，默认关）：命中帧直接复用星点 / 帧级 FWHM / 高通小图，
        # 连源文件都不用读 —— 同批数据反复调堆栈参数时省下来的就是读盘 + 检测时间
        geom = (H, W, C, str(layout), str(bayer or ""))
        reg_in = str(p.get("reg_in") or "").strip()
        cache_in = load_star_cache(p, files, geom=geom, log=_log) if p["star_cache"] else {}
        # 只有「拿现成矩阵重跑 warp」且缓存缺失时才彻底跳过检测；缓存齐全则照常检测
        skip_detect = bool(reg_in) and not cache_in
        if skip_detect:
            _log("复用对齐数据：本轮不做星点检测（段划分与参考帧由数据文件给出）")

        n_files = len(files)
        # v1.16：结果先按帧序落到槽位，收池后再统一展开 —— 并行也不打乱
        # sources / star_pts / star_flux / star_fwhm / smalls 与 files 的一一对齐
        src_slot = [None] * n_files
        pts_slot = [None] * n_files
        flux_slot = [None] * n_files
        fw_slot = [0.0] * n_files
        err_slot = [None] * n_files
        src_slot[0] = src0
        pending = {}

        def _slot(i, src, pts_, flux_, fw_, small_, err):
            """一帧的检测结果落槽 + 处理副作用（读取失败 / 星点缓存落盘）。"""
            src_slot[i], pts_slot[i] = src, pts_
            flux_slot[i] = flux_
            fw_slot[i] = float(fw_ or 0.0)
            err_slot[i] = err
            store.put_array(i, small_)      # v1.31.2：按档位落内存 / 落盘 / 直接丢弃
            if err is not None:
                if i == 0:
                    raise RuntimeError(err)      # 首帧读不了：致命，交外层报错
                _log("读取失败：%s（%s）" % (os.path.basename(files[i]), err))
                return
            if (p["star_cache"] and not skip_detect and pts_ is not None
                    and cache_in.get(_frame_key(files[i])) is None):
                # 星点缓存要把小图一并写进去（它自己也是一份可复用的过程文件）：
                # 落盘 / 现算档下小图不在手上，这里临时取一份，写完即弃
                if small_ is None:
                    small_ = store[i]
                if small_ is not None:          # 取不到小图就不写这条（宁缺勿错）
                    pending[_frame_key(files[i])] = (pts_, flux_slot[i],
                                                     fw_slot[i], small_)
                    if len(pending) >= 8:       # 边跑边落盘：长任务中断也不白干
                        save_star_cache(p, files, geom, pending, log=_log)
                        pending.clear()

        def _serial_one(i, f):
            """单帧检测（串行路径 / 并行不可用时）：(src, pts, flux, fw, small, err)。"""
            hit = cache_in.get(_frame_key(f))
            try:
                if i == 0:
                    src = src0
                else:
                    src = FrameSource(f, p).probe(p)
                    if (src.H, src.W, src.C) != (H, W, C):
                        raise ValueError("帧尺寸不一致：%s" % ((src.H, src.W, src.C),))
                if hit is not None:
                    return src, hit[0], hit[1], hit[2], hit[3], None
                if skip_detect:
                    return (src, np.zeros((0, 2), np.float32),
                            np.zeros(0, np.float32), 0.0, None, None)
                hwc = src.full(p)
                luma = frame_luma(hwc)
                pts_, flux_, _fac, fw_ = detect_align_stars(luma, p)
                small_ = highpass_small(luma)
                del luma, hwc
                return src, pts_, flux_, float(fw_ or 0.0), small_, None
            except Exception as exc:
                return None, None, None, 0.0, None, "%s: %s" % (type(exc).__name__, exc)

        # 并行档位（v1.16）：eco=1 / balanced=物理核-1 / aggressive=逻辑核-1（可被
        # parallel_workers 覆盖）；星点缓存开启 / 复用矩阵 / 强制串行时不启进程池。
        workers = resolve_parallel_workers(p, n_tasks=n_files, log=_log)
        use_pool = bool(workers > 1 and n_files > 1 and not skip_detect
                        and not p["star_cache"])
        if use_pool:
            _log("星点检测并行：%d 进程（子进程内 cv2 单线程，像素不回传）" % workers)
        prep["workers"] = int(workers if use_pool else 1)

        pool = (ProcessPoolExecutor(max_workers=workers,
                                    initializer=_pool_init_worker)
                if use_pool else None)
        futs = {}
        try:
            for i, f in enumerate(files):
                if _stopped():
                    prep["stopped"] = True
                    return prep
                _step("load", i + 1, n_files, os.path.basename(f))
                hit = cache_in.get(_frame_key(f))
                if hit is not None:
                    try:
                        s = src0 if i == 0 else FrameSource(f, p).probe(p)
                        _slot(i, s, hit[0], hit[1], hit[2], hit[3], None)
                    except Exception as exc:
                        _slot(i, None, None, None, 0.0, None,
                              "%s: %s" % (type(exc).__name__, exc))
                    continue
                if i == 0 or skip_detect or pool is None:
                    src, pts_, flux_, fw_, small_, err = _serial_one(i, f)
                    _slot(i, src, pts_, flux_, fw_, small_, err)
                    continue
                # 并行：主进程只探几何（常规 FITS 仅读头），像素读取 + 星点检测交子进程
                try:
                    src = FrameSource(f, p).probe(p)
                    if (src.H, src.W, src.C) != (H, W, C):
                        raise ValueError("帧尺寸不一致：%s" % ((src.H, src.W, src.C),))
                except Exception as exc:
                    _slot(i, None, None, None, 0.0, None,
                          "%s: %s" % (type(exc).__name__, exc))
                    continue
                src_slot[i] = src
                # v1.31.2：落盘档给子进程一条暂存路径，让它自己写、不回传小图；
                # 现算档干脆让它算完就丢（主进程本来就不留小图）
                futs[pool.submit(_detect_worker,
                                 (f, dict(p), store.new_path(i),
                                  store.mode == "mem"))] = i
            # 收池：按完成顺序报「已完成帧数 / 提交帧数」，异常帧统一走 load_fail 容错
            n_sent, n_done = len(futs), 0
            for fut in as_completed(list(futs.keys())):
                i = futs[fut]
                try:
                    pts_, flux_, fw_, small_, shape, _lay, _bay, err = fut.result()
                except Exception as exc:
                    pts_, flux_, fw_, small_, shape, err = (
                        None, None, 0.0, None, None,
                        "%s: %s" % (type(exc).__name__, exc))
                if err is None and shape and tuple(shape) != (H, W, C):
                    err = "帧尺寸不一致：%s" % ((tuple(shape),),)
                if err is None:
                    _slot(i, src_slot[i], pts_, flux_, fw_, small_, None)
                else:
                    _slot(i, None, None, None, 0.0, None, err)
                n_done += 1
                _step("load", n_done, n_sent, "并行检测 %d/%d 帧" % (n_done, n_sent))
        finally:
            if pool is not None:
                pool.shutdown(wait=not bool(prep.get("stopped")),
                              cancel_futures=bool(prep.get("stopped")))

        if pending:
            save_star_cache(p, files, geom, pending, log=_log)

        sources = [src_slot[i] for i in range(n_files)]
        star_pts = [pts_slot[i] for i in range(n_files)]
        star_flux = [flux_slot[i] for i in range(n_files)]
        star_fwhm = [fw_slot[i] for i in range(n_files)]
        smalls = store                        # 像 list 一样用（磁盘档按需读回）
        load_fail = [(files[i], err_slot[i]) for i in range(n_files) if err_slot[i]]
        n_fast = sum(1 for s in sources
                     if s is not None and getattr(s, "fast", False))
        prep.update(sources=sources, star_pts=star_pts, star_flux=star_flux,
                    star_fwhm=star_fwhm, smalls=smalls, load_fail=load_fail)
        if n_fast < len(files):
            _log("%d/%d 帧无行带直读（非常规 FITS / 非 FITS），堆栈阶段按整帧读取"
                 % (len(files) - n_fast, len(files)))

        # ---------------- ①b 指向分段 ---------------- #
        # 复用对齐数据时没有星点可比，段划分改由数据文件给出，这里先合成单段占位
        def _recompute_small(i):
            """第三档兜底：暂存读不到时按帧现算（与检测阶段同一段代码、同一帧）。"""
            try:
                s = sources[i] if 0 <= i < len(sources) else None
                if s is None:
                    return None
                return highpass_small(frame_luma(s.full(p)))
            except Exception:
                return None

        segs = ([list(range(len(files)))] if skip_detect
                else split_segments(star_pts, smalls, p, log=_log, W=W, H=H,
                                    on_step=_step, recompute=_recompute_small))
        prep["segs"] = segs
        prep["n_seg"] = max(1, len(segs))
        if prep["n_seg"] > 1:
            _log("指向分段：共 %d 段，各段帧数 %s"
                 % (prep["n_seg"], "/".join(str(len(s)) for s in segs)))
        prep["ok"] = True
        return prep
    except Exception as exc:
        prep["error"] = "%s: %s" % (type(exc).__name__, exc)
        # v3.0.69：预处理（读盘 / 星点检测 / 分段）失败也要进日志 —— 大批量跑
        # 「秒退且无产物」多半是栽在这一步，此前界面上完全看不到。
        _log("预处理失败：%s" % prep["error"])
        return prep
    finally:
        prep["elapsed"] = time.time() - t0


def _release(prep):
    """断开 _prepare() 持有的帧来源引用（v1.5.0 起无临时文件，多次调用安全）。

    v1.31.2：连带放掉对齐小图（内存档下这才是整批常驻的那笔账；磁盘档只是清几张缓存）。
    """
    if not prep:
        return
    prep["sources"] = []
    try:
        st = prep.get("smalls")
        if hasattr(st, "release"):
            st.release()
    except Exception:
        pass


REF_MODE_TEXT = {"best": "星点最多的帧", "cover": "覆盖优先（以帧数最多的段为准）",
                 "first": "首帧", "middle": "中间帧", "manual": "手动指定"}


def resolve_manual_ref(spec, files):
    """把 ref_frame 解析成帧下标（整批 1-based 序号，或文件名片段）。

    支持 "37" / "#37"（序号）与文件名（可只给片段、忽略大小写、可省扩展名）。
    越界或无匹配时返回 None —— 由调用方回退 best 并打印候选，绝不静默挑一帧。
    """
    s = str(spec or "").strip().strip('"').strip("'").strip()
    if not s:
        return None
    num = s.lstrip("#").strip()
    if num.isdigit():
        k = int(num) - 1
        return k if 0 <= k < len(files) else None
    low = s.lower()
    hit = [i for i, f in enumerate(files) if low in os.path.basename(f).lower()]
    return hit[0] if hit else None


def pick_ref_frame(p, files, sel, segs, star_pts, star_fwhm=None, log=None):
    """在当前批次候选集合 sel 内挑参考帧下标（挑不出返回 None）。

    二级排序（v1.10）：先比星点数，星点数相同再比帧级 FWHM（更小 = 更锐 = 更合适
    作参考）。只比星点数时，偏薄云 / 轻微失焦的那一帧可能因多检出一颗噪声星而当选，
    参考帧一虚，全体帧的对齐残差都被抬高；FWHM 作第二键即可挡掉这种偶然。

    ref_mode：
      best   —— sel 内星点最多（同数取更锐）的帧（默认）
      cover  —— 覆盖优先：先取「帧数最多的指向段」，再在该段与 sel 的交集里取星点
                最多的帧。不分段时 sel=全部帧，参考帧便落在最大段内 —— 可对齐帧数
                不再被「恰好星点最多的那个偶然帧」锁死在它所在的那一段。
      first / middle —— sel 首帧 / 中间帧
      manual —— ref_frame 指定的帧；允许落在 sel 之外（此时它仅作参考基准，
                自身不参与堆栈），以支持「用某一帧当锚点去对齐其它段」的用法。
    """
    def _say(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    def _score(j):
        """参考帧排序键：星点数多者优先；同数则 FWHM 更小者优先。"""
        fw = 0.0
        if star_fwhm and j < len(star_fwhm):
            try:
                fw = float(star_fwhm[j])
            except (TypeError, ValueError):
                fw = 0.0
        return (len(star_pts[j]), -fw if fw > 0 else -1e9)

    counts = [len(star_pts[i]) for i in sel]
    if not counts or max(counts) <= 0:
        return None
    mode = p["ref_mode"]

    if mode == "manual":
        i = resolve_manual_ref(p.get("ref_frame"), files)
        if i is None:
            _say("手动参考帧「%s」没匹配到任何帧，已回退为「星点最多」"
                 % (p.get("ref_frame") or ""))
            _say("候选（星点最多的前 10 帧，可填序号 #N 或文件名片段）：")
            for rank, k in enumerate(
                    sorted(range(len(files)), key=lambda j: -len(star_pts[j]))[:10], 1):
                # v1.19.1：这里的星点数同样受 max_stars 截断，撞上上限时如实标注，
                # 免得整列都显示成同一个数（选哪一帧都看不出差别）
                _nc = len(star_pts[k])
                _cap = "（已达上限 %d，实际更多）" % int(p["max_stars"]) \
                    if _nc >= int(p["max_stars"]) else ""
                _say("  %d) #%d %s（星点 %d%s，FWHM %.2f）"
                     % (rank, k + 1, os.path.basename(files[k]), _nc, _cap,
                        float(star_fwhm[k]) if star_fwhm and k < len(star_fwhm) else 0.0))
            p["ref_mode"] = "best"   # 实际生效的方式，供 FITS 头 / 日志如实标注
            return int(max(sel, key=_score))
        if i not in sel:
            _say("提示：手动参考帧不在本次参与叠加的帧内，仅作参考基准（它本身不进堆栈）")
        return int(i)

    if mode == "cover":
        pool = list(sel)
        if len(segs) > 1:
            k_big = max(range(len(segs)), key=lambda s: len(segs[s]))
            big = list(segs[k_big])
            inter = [i for i in big if i in set(sel)]
            if inter:
                pool = inter
                _say("覆盖优先：以帧数最多的第 %d 段（%d 帧）为参考基准"
                     % (k_big + 1, len(big)))
        return int(max(pool, key=_score))

    if mode == "first":
        return int(sel[0])
    if mode == "middle":
        return int(sel[len(sel) // 2])
    return int(max(sel, key=_score))


def _align_detail_line(r, k, total, drop_failed=False):
    """v1.25.0：逐帧对齐明细的单行文本（**只喂运行日志**，不参与任何计算）。

    输入是 run_stack 记进 rows 的一条记录（字段见该处 rows.append：
    status / stars / pairs / dx / dy / rot / ncc / rms / method / note）。
    缺字段或 NaN 一律显示「—」，且本函数自身绝不抛异常 —— 日志函数不能拖垮主流程。
    """
    def _n(v, fmt):
        try:
            f = float(v)
        except Exception:
            return "—"
        return fmt % f if math.isfinite(f) else "—"

    name = str(r.get("file") or "?")
    ok = (str(r.get("status")) == "OK")
    head = "[%d/%d] %s %s" % (k, total, name, "成功" if ok else "失败")
    if ok:
        # 逐项只在「有值」时才显示 —— 相位相关等路径没有匹配点数 / RMS，
        # 显示成「匹配 0」「RMS — px」反而误导
        parts = ["星点 %d" % int(r.get("stars") or 0)]
        if int(r.get("pairs") or 0) > 0:
            parts.append("匹配 %d" % int(r.get("pairs") or 0))
        _dx, _dy = _n(r.get("dx"), "%+.1f"), _n(r.get("dy"), "%+.1f")
        if _dx != "—" and _dy != "—":
            parts.append("位移 %s,%s px" % (_dx, _dy))
        _rot = _n(r.get("rot"), "%+.2f")
        if _rot != "—":
            parts.append("旋转 %s°" % _rot)
        _ncc = _n(r.get("ncc"), "%.3f")
        if _ncc != "—":
            parts.append("NCC %s" % _ncc)
        _rms = _n(r.get("rms"), "%.2f")
        if _rms != "—":
            parts.append("RMS %s px" % _rms)
        body = " · ".join(parts)
    else:
        body = ("星点 %d · 匹配 %d"
                % (int(r.get("stars") or 0), int(r.get("pairs") or 0)))
    tail = str(r.get("method") or "").strip()
    note = str(r.get("note") or "").strip()
    # note 与 method 重复、或只是把 NCC 再说一遍（前面已列）时不再重复显示
    if note and note != tail and not note.upper().startswith("NCC "):
        tail = ("%s ｜ %s" % (tail, note)) if tail else note
    if not ok:
        _why = "已丢弃，不参与叠加" if drop_failed else "对齐失败，按原始位置参与"
        tail = ("%s ｜ %s" % (tail, _why)) if tail else _why
    return "%s：%s%s" % (head, body, (" ｜ " + tail) if tail else "")


def run_stack(files, params=None, on_step=None, stop_flag=None, log=None,
              prepared=None):
    """对齐 + 堆栈主流程。

    参数：
        files      : 帧路径列表（通常来自筛选结果的 OK 帧）
        params     : 参数字典（见 DEFAULTS）
        on_step    : 进度回调 on_step(kind, i, total, text)
                     kind∈load(读盘·星点检测)/seg(分段，v1.26.0 起)/align/stack/out
        stop_flag  : 可调用对象，返回 True 时中止（返回 {"ok": False, "stopped": True}）
        log        : 文本日志回调 log(str)
        prepared   : 可选，_prepare() 的返回值。逐段堆栈时复用同一批加载/星点/分段结果，
                     避免每段重复读盘与重复检测；为 None 时本函数自行准备并负责清理。
    返回：结果字典（含 out_fits / out_png / rows / 统计信息）
    """
    t0 = time.time()
    p = normalize_params(params)
    files = [f for f in (files or []) if os.path.isfile(f)]
    res = {"ok": False, "stopped": False, "n": len(files), "rows": [],
           "out_fits": "", "out_fits16": "", "out_png": "", "out_report": "", "error": ""}

    def _log(msg):
        if log:
            try:
                log(msg)
            except Exception:
                pass

    def _step(kind, i, total, text=""):
        if on_step:
            try:
                on_step(kind, i, total, text)
            except Exception:
                pass

    def _stopped():
        return bool(stop_flag and stop_flag())

    if not files:
        res["error"] = "没有可堆栈的帧"
        return res

    own_prep = prepared is None
    if own_prep:
        # v1.25.0：运行日志分节 —— ① 读盘 · 星点检测 · 分段（复用外部 prep 时不重复打）
        _log("──────── 第一步：读盘 · 星点检测 · 分段 ────────")
    prep = prepared if prepared is not None else _prepare(
        files, p, on_step=on_step, stop_flag=stop_flag, log=log)
    if not prep.get("ok"):
        if own_prep:
            _release(prep)
            _drop_smalls_temp(prep, log=_log)     # v1.31.2：失败的批次也把暂存清掉
        if prep.get("stopped"):
            res["stopped"] = True
        else:
            res["error"] = prep.get("error") or "预处理失败"
        return res

    # v1.16：沿用 _prepare 的性能探测结果（单带内存预算 / 可用内存 / 计算后端），
    # 既避免分段复用路径上重复探测，也避免 mem_budget_mb=0（自动档）落到分带计算里
    if int(prep.get("mem_budget_mb") or 0) > 0:
        p["mem_budget_mb"] = int(prep["mem_budget_mb"])
    elif int(p.get("mem_budget_mb", 0) or 0) <= 0:
        p["mem_budget_mb"] = auto_mem_budget_mb(log=_log,
                                                frac=p.get("mem_auto_frac"))
    p["gpu_backend"] = prep.get("gpu_backend") or p.get("gpu_backend", "cpu")

    sources = prep["sources"]
    layout = prep["layout"]
    bayer = prep.get("bayer") or ""      # 供对齐数据 / 报告 CSV 的 meta 记录帧几何
    H, W, C = prep["H"], prep["W"], prep["C"]
    star_pts, star_flux = prep["star_pts"], prep["star_flux"]
    star_fwhm = prep.get("star_fwhm") or [0.0] * len(files)
    smalls, load_fail = prep["smalls"], prep["load_fail"]
    segs = prep["segs"]
    reg_in = str(p.get("reg_in") or "").strip()
    reg_rows, reg_meta = {}, {}
    if reg_in:
        if not os.path.isfile(reg_in):
            # 只给文件名时：先找过程文件目录（v1.13 起的默认落点），再回退源帧根目录
            # （v1.12 及更早把过程文件直接写在源帧文件夹里，兼容老数据的 --use-reg）
            cands = [process_file(p, files, reg_in)]
            if files and not os.path.isabs(reg_in) and not os.path.dirname(reg_in):
                cands.append(os.path.join(
                    os.path.dirname(os.path.abspath(files[0])), reg_in))
            for cand in cands:
                if cand and cand != reg_in and os.path.isfile(cand):
                    reg_in = cand
                    p["reg_in"] = cand
                    break
        reg_rows, reg_meta, reg_err = load_reg_csv(reg_in)
        if reg_err:
            res["error"] = "复用对齐数据失败：%s" % reg_err
            return res
        geom_in = (int(reg_meta.get("H", H)), int(reg_meta.get("W", W)),
                   int(reg_meta.get("C", C)))
        if geom_in != (H, W, C):
            res["error"] = ("复用对齐数据与本次源帧不一致：数据 %s，源帧 %s"
                            % (geom_in, (H, W, C)))
            return res
        _log("复用对齐数据：%s（%d 帧，参考帧 #%s）"
             % (os.path.basename(reg_in), len(reg_rows), reg_meta.get("ref_index", "?")))
    res["load_fail"] = load_fail
    res["prep_elapsed"] = prep.get("elapsed", 0.0)
    if own_prep:
        _log("──────── 第一步完成，耗时 %.1f s（%d 帧）────────"
             % (float(prep.get("elapsed") or 0.0), len(files)))
    try:
        # ---------------- ①b 目标段选择（段划分已在 _prepare 中完成） ---------------- #
        n_seg_auto = max(1, len(segs))          # 自动切段结果（不分段时仅作参考）
        no_seg = (p["segment_mode"] == "off")
        if no_seg:
            # 不分段：全部帧对同一参考帧一起叠加，忽略自动切段结果
            sel = list(range(len(files)))
            seg_no = 0                          # 0 = 不分段（报告 / FITS 头如实标注）
            if n_seg_auto > 1:
                _log("不分段模式：全部 %d 帧一起叠加（自动分段本会切出 %d 段，已忽略）"
                     % (len(files), n_seg_auto))
            else:
                _log("不分段模式：全部 %d 帧一起叠加" % len(files))
        elif n_seg_auto <= 1:
            sel = list(range(len(files)))
            seg_no = 1
        else:
            order = int(p["seg_index"])
            if not (1 <= order <= n_seg_auto):
                order = int(np.argmax([len(s) for s in segs])) + 1
                _log("未指定段号，自动选择帧数最多的第 %d 段" % order)
            sel = list(segs[order - 1])
            seg_no = order
            if len(sel) < len(files):
                _log("第 %d 段 %d 帧参与堆栈；其余 %d 帧属于其它指向段（视场不重叠），已跳过"
                     % (seg_no, len(sel), len(files) - len(sel)))
        n_seg = 1 if no_seg else n_seg_auto      # 本次实际输出批次数（决定文件名/头）
        res["n_seg"] = n_seg
        res["n_seg_auto"] = n_seg_auto
        res["seg_mode"] = p["segment_mode"]
        res["seg_no"] = seg_no
        res["segments"] = [len(s) for s in segs]

        # 复用对齐数据：段划分与参考帧一律以数据文件为准（源帧不变即可完全复现）
        if reg_in:
            groups = {}
            for i, f in enumerate(files):
                r = reg_rows.get(os.path.basename(f))
                if r:
                    groups.setdefault(int(r["seg"]), []).append(i)
            if len(groups) > 1:
                keys = sorted(groups)
                res["n_seg_auto"] = len(keys)
                if no_seg:
                    sel, seg_no = list(range(len(files))), 0
                else:
                    n_seg_auto = len(keys)
                    order = int(p["seg_index"])
                    if not (1 <= order <= len(keys)):
                        order = max(keys, key=lambda k: len(groups[k]))
                    sel, seg_no = list(groups[order]), order
                    n_seg = 1 if no_seg else n_seg_auto
                    res["n_seg"] = n_seg
            elif groups:
                if no_seg:
                    seg_no = 0
                else:
                    seg_no = sorted(groups)[0]
                    res["seg_no"] = seg_no
                res["n_seg_auto"] = 1
            if groups:
                res["segments"] = [len(groups[k]) for k in sorted(groups)]

        # v1.16.0：读取失败的帧（sources 为 None，含损坏 .fit 走 load_fail 的帧）无像素可用，
        # 不能参与对齐与叠加，从 sel 中剔除；统计块用 _sel_all 还原「剔除前」口径。
        _sel_all = list(sel)
        sel = [i for i in sel if i < len(sources) and sources[i] is not None]
        if not sel:
            res["error"] = "本次参与堆栈的帧全部读取失败，无法对齐"
            _log(res["error"])
            return res

        # v1.25.0：运行日志分节 —— ② 对齐（参考帧选择 + 逐帧变换），节末报耗时
        _t_align = time.time()
        _log("──────── 第二步：对齐（参考帧选择 + 逐帧变换）────────")

        # 参考帧选择（在当前批次内；cover=覆盖优先、manual=手动指定见 pick_ref_frame）
        counts = np.array([len(star_pts[i]) for i in sel], np.int32)
        if counts.max() <= 0 and not reg_in:
            res["error"] = "所有帧都未检出星点，无法对齐"
            return res
        if reg_in:
            ref_i = int(reg_meta.get("ref_index", 0)) - 1
            if not (0 <= ref_i < len(files)):
                ref_i = int(sel[0])
            res["ref_mode"] = p["ref_mode"]
            _log("参考帧（来自对齐数据）：#%d %s"
                 % (ref_i + 1, os.path.basename(files[ref_i])))
        else:
            ref_i = pick_ref_frame(p, files, sel, segs, star_pts,
                                   star_fwhm=star_fwhm, log=_log)
            if ref_i is None:
                res["error"] = "所有帧都未检出星点，无法对齐"
                return res
            res["ref_mode"] = p["ref_mode"]
            fw_txt = ("，FWHM %.2f" % star_fwhm[ref_i]
                      if ref_i < len(star_fwhm) and star_fwhm[ref_i] > 0 else "")
            # v1.19.1：star_pts 已被 max_stars 截断（默认 150），直接打印它的长度
            # 会让「星点最多的帧」永远显示 150。这里取真实检出数：未撞上上限时截断
            # 数就是真值；撞上上限时才对这一帧重检一次（临时放大 max_stars），
            # 只在选出的参考帧上多一次检测，不动星点缓存 / 进程池的数据通路。
            n_used = len(star_pts[ref_i]) if ref_i < len(star_pts) else 0
            n_found = n_used
            if n_used >= int(p["max_stars"]):
                try:
                    _p_all = dict(p)
                    _p_all["max_stars"] = 10 ** 7
                    _pts_all, _fx_all, _fac_all, _fw_all = detect_align_stars(
                        frame_luma(sources[ref_i].full(p)), _p_all)
                    n_found = int(len(_pts_all))
                except Exception:
                    n_found = n_used
            used_txt = ("，参与匹配 %d" % n_used) if n_found > n_used else ""
            _log("参考帧：%s（星点 %d 个%s%s ｜ %s）"
                 % (os.path.basename(files[ref_i]), n_found, fw_txt, used_txt,
                    REF_MODE_TEXT.get(p["ref_mode"], p["ref_mode"])))

        # ---------------- ② 逐帧估计变换 ---------------- #
        ref_pts = (star_pts[ref_i] if ref_i < len(star_pts)
                   else np.zeros((0, 2), np.float32))
        ref_small = None
        if not reg_in:
            ref_small = _small_or_recompute(smalls, ref_i, sources, p)
        # v1.17 对齐全并行档位：先把全段帧的「独立对参考帧」解算批量提交进程池，再走
        # 同一套记账循环。chain 档位不进入（par_infos 保持 None → 与 v1.16.1 完全一致）。
        par_infos = None
        if not reg_in and str(p.get("align_strategy")) == "parallel":
            par_infos, _par_workers = solve_align_parallel(
                sel, ref_i, star_pts, smalls, ref_pts, ref_small, p,
                sources=sources, files=files, log=_log, step=_step,
                stop_flag=_stopped)
            if par_infos is None:
                res["stopped"] = True
                return res
            res["align_strategy"] = "parallel"
            res["align_workers"] = int(_par_workers)
        aligns = []
        rows = []
        usable = []
        local_of = {}                    # v1.31.4：帧索引 → 残差场（局部修正用）
        rms_of = {}                      # v1.31.4：帧索引 → 对齐 RMS（质量筛选用）
        prev = None                      # 上一对齐成功帧：{pts, small, M}（仅链式档位用）
        for _k, i in enumerate(sel):
            if _stopped():
                res["stopped"] = True
                return res
            f = files[i]
            name = os.path.basename(f)
            if par_infos is None:        # 并行档位进度已在预解算阶段聚合上报
                _step("align", _k + 1, len(sel), name)
            if reg_in:
                # 复用对齐数据：直接取现成矩阵，不读像素、不重算匹配
                r = reg_rows.get(name)
                M = r["M"] if r else None
                ok = M is not None
                if r is None:
                    _log("对齐数据缺少该帧：%s" % name)
                rows.append({
                    "file": name, "path": f, "status": "OK" if ok else "FAIL",
                    "seg": int(r["seg"]) if r else seg_no,
                    "stars": int(r["stars"]) if r else 0,
                    "fwhm": float(r["fwhm"]) if r else 0.0,
                    "pairs": int(r["pairs"]) if r else 0,
                    "rms": (r["rms"] if r else float("nan")),
                    "ncc": float(r["ncc"]) if r else 0.0,
                    "dx": (r["dx"] if r else float("nan")),
                    "dy": (r["dy"] if r else float("nan")),
                    "rot": (r["rot"] if r else float("nan")),
                    "scale": (r["scale"] if r else float("nan")),
                    "method": ((r["method"] or "复用对齐数据") if r else "复用对齐数据"),
                    "note": (r["note"] if r else "对齐数据中无该帧（未参与堆栈）"),
                    "M": M,
                })
                _log(_align_detail_line(rows[-1], _k + 1, len(sel),
                                        bool(p["drop_failed"])))
                if ok:
                    aligns.append((i, M))
                    usable.append(i)
                    rms_of[i] = float(r["rms"]) if r.get("rms") is not None \
                        else float("nan")
                elif not p["drop_failed"]:
                    aligns.append((i, np.array([[1, 0, 0], [0, 1, 0]], np.float64)))
                    usable.append(i)
                else:
                    _log("丢弃帧：%s（对齐数据中无该帧）" % name)
                continue
            if i == ref_i:
                info = {"ok": True, "M": np.array([[1, 0, 0], [0, 1, 0]], np.float64),
                        "pairs": int(len(ref_pts)), "rms": 0.0, "ncc": 1.0,
                        "overlap": 0, "method": "参考帧", "note": "参考帧"}
                small_i = ref_small
            elif par_infos is not None:
                # 对齐全并行（v1.17）：取预解算结果 —— 每帧独立对参考帧，无 prev 链式回退
                info, small_i = par_infos.get(i, (None, None))
                if info is None:
                    info = _align_fail_info("未解出变换（星点不足或解算异常）")
            else:
                small_i = _small_or_recompute(smalls, i, sources, p)
                # ① 直接与全局参考帧匹配
                info = solve_pair(ref_pts, ref_small, star_pts[i], small_i, p)
                # ② 直接匹配失败 → 与上一成功帧链式匹配，再复合到参考帧坐标系
                if not info["ok"] and prev is not None:
                    rel = solve_pair(prev["pts"], prev["small"], star_pts[i], small_i, p)
                    if rel["M"] is not None:
                        M_acc = (np.vstack([prev["M"], [0, 0, 1]]) @
                                 np.vstack([rel["M"], [0, 0, 1]]))[:2]
                        ncc, ov = ncc_small(M_acc, ref_small, small_i)
                        chained = dict(rel, M=M_acc, ncc=ncc, overlap=ov,
                                       method=str(rel["method"]) + "(链式)")
                        if ncc >= float(p["min_ncc"]):
                            chained["ok"] = True
                            chained["note"] = "链式对齐，NCC %.3f" % ncc
                            info = chained
                        else:
                            chained["ok"] = False
                            chained["note"] = ("直接匹配失败；链式校验未通过（NCC %.3f，重叠 %d）"
                                               % (ncc, ov))
                            if ncc > float(info.get("ncc", 0.0)):
                                info = chained
            if i == ref_i:
                small_i = ref_small

            M = info["M"]
            dx = dy = rot = float("nan")
            scale = float("nan")
            if M is not None:
                a, b = float(M[0, 0]), float(M[1, 0])
                scale = float(np.hypot(a, b))
                rot = float(np.degrees(np.arctan2(b, a)))
                dx, dy = float(M[0, 2]), float(M[1, 2])
            status = "OK" if info["ok"] else "FAIL"
            if info["ok"]:
                aligns.append((i, M))
                usable.append(i)
                rms_of[i] = float(info["rms"]) if info.get("rms") is not None \
                    else float("nan")
                prev = {"pts": star_pts[i], "small": small_i, "M": M}
                # v1.31.4：残差场局部修正 —— 收集该帧的位移场（解不出为 None）
                _loc = info.get("local")
                if _loc is not None:
                    local_of[i] = _loc
            elif not p["drop_failed"]:
                aligns.append((i, M if M is not None else np.array(
                    [[1, 0, 0], [0, 1, 0]], np.float64)))
                usable.append(i)
            else:
                _log("丢弃帧：%s（%s）" % (name, info["note"]))
            rows.append({
                "file": name, "path": f, "status": status, "seg": seg_no,
                "stars": int(len(star_pts[i])),
                "fwhm": float(star_fwhm[i]) if i < len(star_fwhm) else 0.0,
                "pairs": int(info["pairs"]),
                "rms": info["rms"], "ncc": float(info.get("ncc", 0.0)),
                "dx": dx, "dy": dy, "rot": rot, "scale": scale,
                "method": info["method"], "note": info["note"],
                "M": M,           # 对齐失败时为 None，CSV 中矩阵列留空（不伪装成单位阵）
            })
            _log(_align_detail_line(rows[-1], _k + 1, len(sel),
                                    bool(p["drop_failed"])))
        del ref_small

        if not usable:
            res["error"] = "没有可用于堆栈的帧（全部对齐失败）"
            res["rows"] = rows
            return res

        # ---------------- ②b 对齐质量筛选（v1.31.4，开关） ---------------- #
        # 按 RMS 残差挑帧：残差明显大于中位水平的帧不进堆栈 —— 个别脏帧（云缝 /
        # 星点误匹配 / 场旋超限回退）会把星点拖花，LBN 576 实测星点胖有它的贡献。
        # 阈值 = max(中位 RMS x quality_rms_factor, 2.5px)，只剔明显异常的帧。
        if p.get("quality_filter") and len(usable) >= 8:
            _rv = np.array([rms_of.get(_i4, float("nan")) for _i4 in usable],
                           np.float64)
            _okm = np.isfinite(_rv)
            if int(_okm.sum()) >= 8:
                _med = float(np.median(_rv[_okm]))
                _thr = max(_med * float(p.get("quality_rms_factor", 2.5) or 2.5), 2.5)
                _bad = [usable[_k] for _k in range(len(usable))
                        if np.isfinite(_rv[_k]) and _rv[_k] > _thr]
                if _bad:
                    _badset = set(_bad)
                    aligns = [(_i5, _M5) for (_i5, _M5) in aligns
                              if _i5 not in _badset]
                    usable = [_i5 for _i5 in usable if _i5 not in _badset]
                    _log("对齐质量筛选：剔除 %d/%d 帧（RMS > %.2f px，中位 %.2f px）"
                         % (len(_bad), len(_bad) + len(usable), _thr, _med))
                    for _b in _bad[:5]:
                        _log("  剔除：%s（RMS %.2f px）"
                             % (os.path.basename(files[_b]), rms_of.get(_b, float("nan"))))
                    if len(_bad) > 5:
                        _log("  ……其余 %d 帧同理剔除" % (len(_bad) - 5))
                    res["n_drop_quality"] = len(_bad)

        if len(usable) < len(sel) and not p["drop_failed"]:
            _log("注意：%.0f%% 的帧对齐失败，已按原始位置参与堆栈" %
                 (100.0 * (len(sel) - len(usable)) / len(sel)))

        # ---------------- ②c 帧数口径统计（v1.15.1） ---------------- #
        # 把「参与帧数 / 剔除帧数 / 剔除原因」一次算清并回传：此前只有 used=len(aligns)，
        # GUI 拿不到剔除数，进度只能显示裸 x/y，240 个内存分带被误读成「只有 240 帧」。
        # 口径说明：
        #   n_sel      本批参与对齐的帧数（段内 / 全量，不剔除前）
        #   n_used     实际参与叠加的帧数（= 组成 aligns 的帧数，含按原位入栈的失败帧）
        #   n_dropped  被剔除、未参与叠加的帧数
        #   n_drop_align / n_drop_read  剔除原因分布（读取失败的帧单独归类，不再重复
        #              计入「对齐失败」；纯对齐失败＝图像读到了但星点匹配没通过）
        #   n_drop_kept drop_failed=False 时对齐失败但按原始位置入栈的帧数（未剔除）
        _fail_paths = set()
        for _fp, _fmsg in (load_fail or []):
            try:
                _fail_paths.add(os.path.abspath(_fp))
            except Exception:
                pass
        _n_sel = len(_sel_all)
        _n_used = len(aligns)
        _n_align_bad = _n_sel - len(usable)          # 未参与叠加的帧数（含读取失败帧）
        _n_drop_read = 0                             # v1.16.0：口径基于剔除前索引集 _sel_all
        for _i3 in _sel_all:
            try:
                if os.path.abspath(files[_i3]) in _fail_paths:
                    _n_drop_read += 1
            except Exception:
                pass
        if p["drop_failed"]:
            _n_dropped = _n_align_bad
            _n_drop_align = _n_dropped - _n_drop_read
            _n_drop_kept = 0
        else:
            # 读取失败的帧没有像素，无法按原位入栈 —— 单独计入剔除，不混进「原位参与」
            _n_dropped = _n_drop_read
            _n_drop_align = 0
            _n_drop_kept = _n_align_bad - _n_drop_read
        res.update(n_sel=_n_sel, n_used=_n_used, n_dropped=_n_dropped,
                   # v1.17：本批实际使用的对齐档位与并行解算进程数（1=串行口径）
                   align_strategy=str(p["align_strategy"]),
                   align_workers=int(res.get("align_workers", 1) or 1),
                   n_drop_align=_n_drop_align, n_drop_read=_n_drop_read,
                   n_drop_kept=_n_drop_kept,
                   n_aligned_ok=len(usable),
                   n_load_fail=len(load_fail or []),
                   drop_dist={"align_fail": _n_drop_align,
                              "read_fail": _n_drop_read,
                              "align_fail_kept": _n_drop_kept,
                              "read_fail_total": len(load_fail or [])})
        _log("──────── 第二步完成，耗时 %.1f s（参与 %d 帧，剔除 %d 帧）────────"
             % (time.time() - _t_align, _n_used, _n_dropped))

        # ---------------- ②b 对齐数据落盘 / 只算对齐 ---------------- #
        if p["reg_out"]:
            res["out_reg"] = write_reg_csv(process_file(p, files, p["reg_out"]),
                                           files, ref_i, rows,
                                           (H, W, C, layout, bayer or ""),
                                           seg_no=seg_no, log=_log)
        if p["compute_only"]:
            # v1.15.1：n_used 统一为「实际参与（名义参与）叠加帧数」= len(aligns)，
            # 对齐成功帧数另用 n_aligned_ok，避免两个口径在不同分支下含义漂移
            res.update(ok=True, rows=rows, ref=os.path.basename(files[ref_i]),
                       ref_index=ref_i, used=len(aligns), n_used=len(aligns),
                       n_aligned_ok=len(usable), bands=0, band_h=0,
                       shape=(H, W), layout=layout, elapsed=time.time() - t0,
                       load_fail=load_fail, compute_only=True, params=p)
            res["n_seg"] = n_seg
            res["segments"] = [len(s) for s in segs]
            res["seg_no"] = seg_no
            if not p["reg_out"]:
                _log("只算对齐但未指定输出 CSV，结果仅返回内存（本次不写任何文件）")
            _log("只算对齐：已跳过 warp 与堆栈，对齐数据共 %d 帧" % len(rows))
            return res

        # v1.25.0：运行日志分节 —— ③ 画幅 · 分带堆栈
        _t_canvas = time.time()
        _log("──────── 第三步：画幅 · 分带堆栈 ────────")

        # ---------------- ③ 有效区域（画幅策略） ---------------- #
        # cover[y, x] = 该像素被多少帧覆盖（对齐后落在画幅内的帧数）
        #   canvas_mode="min"：只留全体帧都覆盖到的像素（交集，每像素都用满全部帧）
        #   canvas_mode="max"：留至少 min_cover 帧覆盖到的像素（并集，画幅最大；
        #                      边缘只有部分帧覆盖，合成时逐像素只用有效帧
        #                      —— v1.18.0 起由 _finish_band 的逐帧有效掩码落实）
        canvas = p["canvas_mode"]
        min_cover = max(1, int(p["min_cover"]))
        keep_mask = None
        x0, y0, x1, y1 = 0, 0, W, H
        _t_canvas_calc = None
        if p["crop"]:
            cover = None
            _t_canvas_calc = time.time()
            _n_al = len(aligns)
            _cov_tick = max(1, _n_al // 10)
            _log("画幅计算：逐帧累加覆盖图（%d 帧，原图 %dx%d）" % (_n_al, W, H))
            for _k, (_fi, M) in enumerate(aligns):
                vm = valid_mask_for(M, (H, W))
                cover = vm.astype(np.int16) if cover is None else (cover + vm)
                if (_k + 1) % _cov_tick == 0 or (_k + 1) == _n_al:
                    _log("画幅计算：覆盖图 %d%%（%d/%d 帧，已用 %.1fs）"
                         % (int(round((_k + 1) * 100.0 / _n_al)), _k + 1, _n_al,
                            time.time() - _t_canvas_calc))
            if cover is not None:
                need = len(aligns) if canvas in ("min", "cog") else min_cover
                keep_mask = cover >= need
                if keep_mask.any():
                    ys, xs = np.where(keep_mask)
                    x0, x1 = int(xs.min()), int(xs.max()) + 1
                    y0, y1 = int(ys.min()), int(ys.max()) + 1
                    # v1.31.4：残差场局部修正开启时，覆盖图按全局 M 计算，而实际
                    # 采样位置带 ±3px 局部残差 —— 边缘可能「算作覆盖、实际没采到」。
                    # 四边内缩 2px 保守处理（残差上限 3px，留 1px 余量）。
                    if p.get("local_warp") and local_of:
                        _sh = 2
                        if (x1 - x0) > 2 * _sh + 16 and (y1 - y0) > 2 * _sh + 16:
                            x0 += _sh
                            x1 -= _sh
                            y0 += _sh
                            y1 -= _sh
                    if canvas == "cog":
                        # 重心策略：以「全体帧有效区重心」为锚点，取不超过公共交集、且每
                        # 个像素都被全部帧覆盖的**面积最大**矩形 —— 交集框（bbox）在帧间
                        # 存在旋转 / 边缘不齐时四角并未被全部帧覆盖（min 会在角上留未覆盖
                        # 像素），重心裁剪既避开这些未覆盖角，又把画幅对准数据重心。
                        cxs, cys = [], []
                        _t_cog = time.time()
                        _log("画幅计算：统计每帧有效区重心（%d 帧）" % _n_al)
                        for _j, (_i2, M2) in enumerate(aligns):
                            vm2 = valid_mask_for(M2, (H, W))
                            yy2, xx2 = np.nonzero(vm2)
                            if xx2.size:
                                cxs.append(float(xx2.mean()))
                                cys.append(float(yy2.mean()))
                            if (_j + 1) % _cov_tick == 0 or (_j + 1) == _n_al:
                                _log("画幅计算：重心 %d%%（%d/%d 帧，已用 %.1fs）"
                                     % (int(round((_j + 1) * 100.0 / _n_al)), _j + 1,
                                        _n_al, time.time() - _t_cog))
                        if cxs:
                            cx, cy = float(np.mean(cxs)), float(np.mean(cys))
                        else:
                            cx, cy = (x0 + x1) / 2.0, (y0 + y1) / 2.0

                        # 未覆盖像素的积分图：候选框是否全覆盖 O(1) 判定
                        _bad = np.zeros((H + 1, W + 1), np.int64)
                        _bad[1:, 1:] = (~keep_mask).astype(np.int64).cumsum(0).cumsum(1)

                        def _cog_unc(_bx, _by, _w, _h):
                            return int(_bad[_by + _h, _bx + _w] - _bad[_by, _bx + _w]
                                       - _bad[_by + _h, _bx] + _bad[_by, _bx])

                        def _cog_place(_w, _h):
                            """把 _w x _h 的框以重心为中心放置，并约束在交集框内。"""
                            _bx = max(x0, min(int(round(cx - _w / 2.0)), x1 - _w))
                            _by = max(y0, min(int(round(cy - _h / 2.0)), y1 - _h))
                            return _bx, _by

                        ok_cog = False
                        bx0, by0, bw, bh = x0, y0, x1 - x0, y1 - y0
                        _best = 0
                        for _w in range(max(16, int((x1 - x0) * 0.3)), (x1 - x0) + 1, 4):
                            _lo, _hi = 16, y1 - y0
                            while _lo < _hi:                 # 二分该宽度下可行最大高度
                                _mid = (_lo + _hi + 1) // 2
                                _mx, _my = _cog_place(_w, _mid)
                                if _cog_unc(_mx, _my, _w, _mid) == 0:
                                    _lo = _mid
                                else:
                                    _hi = _mid - 1
                            _bx, _by = _cog_place(_w, _lo)
                            if _cog_unc(_bx, _by, _w, _lo) == 0 and _w * _lo > _best:
                                _best = _w * _lo
                                ok_cog = True
                                bx0, by0, bw, bh = _bx, _by, _w, _lo
                        if ok_cog:
                            _log("画幅策略：重心（公共交集 %dx%d@%d,%d → 全覆盖 %dx%d@%d,%d，"
                                 "对准全体帧有效区重心 %.0f,%.0f，平移 %+d,%+d）"
                                 % (x1 - x0, y1 - y0, x0, y0, bw, bh, bx0, by0,
                                    cx, cy, bx0 - x0, by0 - y0))
                            x0, y0, x1, y1 = bx0, by0, bx0 + bw, by0 + bh
                        else:
                            _log("画幅策略：重心回退为公共交集（%dx%d，未找到更优全覆盖区域）"
                                 % (x1 - x0, y1 - y0))
                    else:
                        _log("画幅策略：%s（%s）"
                             % ("最小化 / 公共交集" if canvas == "min"
                                else "最大化 / 并集",
                                ("%d 帧全覆盖" % len(aligns)) if canvas == "min"
                                else ("最低覆盖 %d 帧" % min_cover)))
                else:
                    keep_mask = None
        if _t_canvas_calc is not None:
            _log("画幅计算完成：耗时 %.1fs" % (time.time() - _t_canvas_calc))
        cw, ch = x1 - x0, y1 - y0
        _log("输出画幅：%dx%d（原图 %dx%d，裁边 %s）"
             % (cw, ch, W, H, "开" if p["crop"] else "关"))

        # v1.31.2：对齐阶段到此结束，对齐小图就地放掉 —— 分带阶段一点用不到，留着只会
        # 和分带缓冲抢内存（内存档下这是整批常驻的那笔账；磁盘档只是清掉几张缓存）
        try:
            smalls.release()
        except Exception:
            pass

        # ---------------- ④ 分带堆栈（v1.16：逐帧 warp 走进程池） ---------------- #
        stack_out = np.zeros((ch, cw, C), np.float32)
        # v1.31.2：可用内存两次探测都失败时退到**物理内存总量** —— 此前会让下面的带高
        # 保险丝整个失效（原样返回 = 不限制），几万帧时会直接开出一条超大单带
        avail_mb = (prep.get("avail_mb") or available_memory_mb()
                    or total_memory_mb())
        # 并行进程数（与星点检测同口径：档位 / 显式覆盖 / 强制串行）
        # v1.31.1：提到保险丝之前 —— 并行时「一条带的全部回传结果」会在取回前一直驻留，
        # 与 band_buf 同时在内存里，故保险丝按 2 份复核（串行路径没有这份，仍是 1 份）。
        workers = resolve_parallel_workers(p, n_tasks=None, log=None)
        bh = _band_height(len(aligns), cw, C, p["mem_budget_mb"])
        # v1.30.0 保险丝：单带缓冲超过额度就减带高（只改切分，不改数值）
        # v1.31.1：并行时按 2 份算（band_buf + 整带回传结果）
        # v1.31.6：每个 worker 都要各自做一次去马赛克，瞬时峰值约 4 份画幅（实测
        # 2160x3840x3 → 380MB）。这笔钱原先不在任何预算里：进程数只看核数、保险丝
        # 看的是整机可用内存 → 12 进程等于凭空多出 4.6GB。乘进程数让保险丝先让出来。
        _deb = _debayer_extra_mb(cw, ch, C, prep.get("bayer"), p) * max(1, workers)
        if _deb > 0:
            _log("内存分带：为 %d 个进程各留 %.0fMB 去马赛克峰值（合计 %.0fMB）"
                 % (max(1, workers), _deb / max(1, workers), _deb))
        # v1.31.7：保险丝与并发带数统一读「内存预算」比例（设置页 40%~90%，默认 90%）
        # —— 此前这两处各按写死的 40% / 50% 算，用户把预算调高也吃不到那份内存。
        _frac = _mem_frac(p)
        bh = _shrink_band_h(len(aligns), cw, C, bh, avail_mb=avail_mb, log=_log,
                            copies=2 if workers > 1 else 1, extra_mb=_deb,
                            frac=_frac)
        total_bands = int(np.ceil(ch / float(bh)))
        # 并发带数由可用内存决定：每份带缓冲 ≈ 参与帧数 × 带高 × 带宽 × 通道 × 4B
        L, one_bytes = compute_bands_in_flight(
            len(aligns), bh, cw, C, avail_mb=avail_mb, total_bands=total_bands,
            extra_mb=_deb, frac=_frac)
        # v1.15.1：把「内存分带」显式写进日志与进度文案 —— 带数只反映内存预算切分，
        # 与参与帧数无关；此前 GUI 显示裸「堆栈 12/240」被误读成「只有 240 帧」。
        _log("内存分带：画幅 %dx%d 共 %d 带（每带 %d 行，参与叠加 %d 帧）"
             % (cw, ch, total_bands, bh, len(aligns)))
        _log("叠加并行：%d 进程 × 并发 %d 带（单带缓冲 %.1fMB，可用内存 %dMB，"
             "内存预算按 %.0f%% 分配）"
             % (workers, int(min(L, total_bands)), one_bytes / 1048576.0,
                int(avail_mb or 0), _frac * 100))
        # v1.19.0 天光背景归一化（可选，默认关）：合成前为每帧估计一个标量天光水平，
        # 统一加性平移到全体帧的中位基准 —— 消除大位移 / 多夜次 / 混滤镜时「不同区域
        # 实际参与合成的帧子集不同」造成的亮度台阶。只做加法，目标相对通量不变。
        # v1.29.0 帧内背景压平（可选，默认关）：合成前逐帧拟合低阶背景曲面（网格稳健
        # 中位数 + 最小二乘，零均值），warp 后减掉 —— 压平帧内光害坡度（成品边缘偏亮 /
        # 一边偏亮这类「帧内不平」，组归一化修不了）。**先帧内、后组**：天光估计与合成
        # 都基于已压平的图，口径一致。
        sky_planes, sky_plane_order, sky_plane_skip = None, 0, []
        if bool(p.get("sky_flat")):
            sky_planes, sky_plane_order, sky_plane_skip = _estimate_sky_planes(
                sources, aligns, x0, y0, cw, ch, W, H, C, p, log=_log)
        sky_shift, sky_base, sky_gain = None, None, None
        if bool(p.get("sky_norm")):
            sky_shift, sky_base, sky_gain = _estimate_sky_shifts(
                sources, aligns, x0, y0, cw, ch, W, H, C, p, log=_log,
                planes=sky_planes, plane_order=sky_plane_order)

        # v1.30.0：分带前把主进程的整帧缓存让出来。天光估计（sky_norm / sky_flat）会在
        # 主进程逐帧读图，而 FrameSource 的整帧缓存额度就是「内存预算」—— 它和分带缓冲
        # 是两笔独立开销，同时压着更容易把内存顶爆。缓存只是「不重复读盘」的加速，清掉
        # 只影响速度、不影响任何数值。
        FrameSource._cache_left = 0
        for _s in sources:
            try:
                _s._cache = None
            except Exception:
                pass

        # 分带任务只用帧路径（子进程按路径重建只读来源，像素不回传）；keep_bands 是各带
        # 在主进程侧的覆盖掩码切片，合成前应用，与串行路径同一套 NaN 口径
        paths = [getattr(s, "path", None) if s is not None else None for s in sources]
        keep_bands = []
        for bi in range(total_bands):
            if keep_mask is None:
                keep_bands.append(None)
            else:
                yy0 = bi * bh
                keep_bands.append(np.ascontiguousarray(
                    keep_mask[y0 + yy0:y0 + min(ch, yy0 + bh), x0:x1]))
        band_buf = np.empty((len(aligns), bh, cw, C), np.float32)
        # v1.24.0：进度改「真帧数」口径。原来「已完成 %d/%d 帧」的分子、分母都是
        # 「帧 × 带」（每处理完一条带就把全部参与帧再记一遍），226 帧 / 16 带时会显示
        # 「已完成 1356/3616 帧」—— 与同行的「参与叠加 226 帧」自相矛盾，且 1356/3616
        # 恒等于 6/16，与「内存分带 6/16」纯重复（用户 2026-10-12 截图反馈）。
        # 现在：i / total 走「帧次」口径（进度条逐帧平滑推进），文字给真帧数。
        n_frames = len(aligns)
        n_total_units = n_frames * total_bands

        def _report(bi, k):
            """本带第 k 帧 warp 完成 → 主进程统一上报（带内逐帧计数，多进程不乱序）。

            i / total 是「帧次」进度（进度条用，逐帧平滑）；文字给真帧口径 —— k 只在
            本带内计数，故**永不超过参与帧数**，不会与「参与叠加 N 帧」打架。
            """
            _step("stack", bi * n_frames + k, n_total_units,
                  "参与叠加 %d 帧 ｜ 内存分带 %d/%d ｜ 本带已完成 %d/%d 帧"
                  % (n_frames, bi + 1, total_bands, k, n_frames))

        _vm_xx = np.arange(cw, dtype=np.float64)[None, :] if canvas == "max" else None
        # v1.30.0：逐通道合成按列分块的块宽（见 combine_chunk_cols 的说明）
        _cc = combine_chunk_cols(len(aligns), bh)

        def _band_geom(bi):
            """本带的几何（yy0 / yy1 / 带高）与全局覆盖掩码切片，每带只解一次。"""
            yy0 = bi * bh
            yy1 = min(ch, yy0 + bh)
            return yy0, yy1, yy1 - yy0, keep_bands[bi]

        def _put_frame(k, sub, yy0, hh, km):
            """把第 k 帧本带的结果按掩码 / 天光修正后写进 band_buf。

            v1.30.0：由「先把整带的 subs 攒齐、再统一写」改为「收到一帧写一帧」——
            两者写的是互不重叠的第 k 行、掩码与天光系数输入完全相同，故叠加数值与
            v1.29.0 逐位一致；但主进程不再多留一份与 band_buf 等大的 subs 列表
            （本批 12196 帧 × 16 行 × 2160 列 × 3 通道 float32 ≈ 4.8GB）。
            """
            failed = sub is None            # 本帧本带 warp 失败：按零值参与
            if failed:
                sub = np.zeros((hh, cw, C), np.float32)
            # v1.18.0：max 画幅下每帧各自只有一片有效区，越界区被 warp 填 0。全局
            # keep_mask 只保证「该像素有 ≥min_cover 帧覆盖」，并不意味着每一帧都覆盖
            # 到它 —— 不按帧屏蔽就会把越界 0 计入逐像素平均的分母，低覆盖区被整体乘上
            # 覆盖率而变暗（实测左缘亮度比 ≈ 该列覆盖率，相关系数 0.978）。此处按每帧
            # 自身有效区（valid_cols_in_band 解析区间，与 valid_mask_for 同口径）再屏蔽
            # 一次。min/cog 画幅每个输出像素本就被全部帧覆盖，mask 恒等于 km，行为与
            # v1.17.0 完全一致。
            mask = km
            if _vm_xx is not None:
                _xl, _xr = valid_cols_in_band(aligns[k][1], x0, y0 + yy0, cw, hh, W, H)
                vm = (_vm_xx >= _xl[:, None]) & (_vm_xx <= _xr[:, None])
                mask = vm if km is None else (km & vm)
            if mask is not None:
                sub = np.where(mask[:, :, None], sub, np.nan)
            if sky_planes is not None and not failed and sky_plane_order > 0:
                # v1.29.0：帧内背景压平（先帧内、后组）。曲面按全画幅中心归一化，
                # 任意分带上取值连续 —— 带间不会出现台阶。NaN 减有限值仍为 NaN。
                sub = sub - _plane_band(sky_planes[k], sky_plane_order,
                                        x0, y0 + yy0, cw, hh, cw, ch)
            if sky_shift is not None and not failed:
                # v1.19.0：天光背景归一化（NaN 保持 NaN，不新增无效像素；
                # warp 失败帧仍按原语义以零值参与，不平移到基准）
                # v1.21.0：add=加性平移（默认）；mul=乘性缩放（拉平混滤镜透过率差）
                if str(p.get("sky_norm_mode") or "add") == "mul":
                    sub = sub * sky_gain[k]
                else:
                    sub = sub + sky_shift[k]
            band_buf[k, :hh, :, :] = sub

        def _finish_band(bi, yy0, yy1, hh):
            """本带全部帧写完 → 逐通道**分块**合成（进度已由各路径 warp 时逐帧上报）。"""
            for c in range(C):
                for _x0 in range(0, cw, _cc):
                    _x1 = min(cw, _x0 + _cc)
                    stack_out[yy0:yy1, _x0:_x1, c] = combine_band(
                        band_buf[:, :hh, _x0:_x1, c], p["stack_mode"], p["kappa"],
                        p["kappa_iters"],
                        p.get("kappa_low"), p.get("kappa_high"),      # v1.21：可分侧阈值
                        bool(p.get("robust_sigma")))                  # v1.21：稳健 σ（默认关）

        if workers <= 1:
            # 串行：调用序与 v1.15.1 完全相同（逐带逐帧 warp_band → combine_band），
            # v1.24.0 只在每帧 warp 完时补一次逐帧上报（不改变 warp / combine 的次序）
            for bi in range(total_bands):
                if _stopped():
                    res["stopped"] = True
                    return res
                yy0, yy1, hh, km = _band_geom(bi)
                for _k, (i, M) in enumerate(aligns, start=1):
                    _put_frame(_k - 1, warp_band(sources[i], M, x0, y0 + yy0,
                                                 cw, hh, W, H, C, p,
                                                 local_of.get(i)), yy0, hh, km)
                    _report(bi, _k)
                _finish_band(bi, yy0, yy1, hh)
        else:
            # 并行：滑动窗口按带提交（窗口 = 并发带数 L），收齐最小编号带即按序合成 ——
            # 分带切分、合成顺序与串行完全一致，故叠加数值逐位一致；进度只在主进程上报
            window = max(1, min(L, total_bands))
            pool = ProcessPoolExecutor(max_workers=workers,
                                       initializer=_pool_init_worker)
            try:
                inflight, next_band = {}, 0
                while next_band < total_bands or inflight:
                    if _stopped():
                        res["stopped"] = True
                        return res
                    while next_band < total_bands and len(inflight) < window:
                        bi = next_band
                        yy0 = bi * bh
                        hh = min(ch, yy0 + bh) - yy0
                        inflight[bi] = [
                            pool.submit(
                                _warp_band_worker,
                                (paths[i], M, x0, y0 + yy0, cw, hh, W, H, C, dict(p),
                                 local_of.get(i)))
                            for i, M in aligns]
                        next_band += 1
                    bi = min(inflight)
                    yy0, yy1, hh, km = _band_geom(bi)
                    # v1.24.0：取回一个 warp 结果就报一帧（此前整带收齐后才报一次，
                    # 且报的是「帧次」而非帧数）；收池顺序仍按最小编号带、逐帧取回，
                    # 与 v1.23.0 的 subs 排列完全一致
                    for _k, fut in enumerate(inflight.pop(bi), start=1):
                        sub, err = fut.result()
                        if err is not None:
                            _log("行带 warp 失败（该帧本带按零值参与）：%s" % err)
                            sub = None
                        _put_frame(_k - 1, sub, yy0, hh, km)
                        _report(bi, _k)
                    _finish_band(bi, yy0, yy1, hh)
            finally:
                pool.shutdown(wait=not bool(res.get("stopped")),
                              cancel_futures=bool(res.get("stopped")))
        del band_buf
        _log("──────── 第三步完成，耗时 %.1f s（输出画幅 %dx%d，%d 带）────────"
             % (time.time() - _t_canvas, cw, ch, total_bands))

        # ---------------- ⑤ 输出 ---------------- #
        # v1.25.0：运行日志分节 —— ④ 写出成品 / 对齐报告（节末另有总耗时行）
        _log("──────── 第四步：写出成品与对齐报告 ────────")
        _step("out", 1, 1, "写出结果")
        # FITS 轴序统一为标准 RGB 立方体（NAXIS1=W、NAXIS2=H、NAXIS3=3）：
        # 通用 FITS 查看器按「NAXIS1=宽 / NAXIS2=高」解析，若通道落在最内轴
        # （NAXIS1=3）会被渲染成 3 像素宽的细竖条；灰度帧仍写 2D。
        out_data = _from_hwc(stack_out, "CHW" if C > 1 else "HW")
        # 输出目录：默认直接写回源帧所在文件夹（不另建子目录，避免多占空间）
        out_dir = (p["out_dir"] or os.path.dirname(files[0]))
        os.makedirs(out_dir, exist_ok=True)
        stamp = time.strftime("%Y%m%d_%H%M%S")
        # v3.0.96：成品名带上「拍摄主体 + 参与帧数 + 滤镜」——
        #   <前缀>[_seg<k>]_<主体>_<N>f_<滤镜>_<YYYYmmdd_HHMMSS>.<ext>
        # 主体取自源帧文件名（Seestar: Light_<主体>_<曝光>s_...；**空格保留**），
        # 文件名里取不到用项目名兜底，再没有用 "stack"；滤镜取自参考帧 FILTER
        # 头卡，取不到用 "L"。这样 siril / 画布从文件名就能读到拍的是什么天体。
        tgt = _stack_target_name(files, ref_i, p.get("name_target"))
        filt = _stack_filter_name(files, ref_i)
        base = product_base_name(p["out_prefix"], tgt, len(aligns), filt,
                                 stamp, seg_no=seg_no, n_seg=n_seg)

        n_chan = int(stack_out.shape[-1])
        bayer_pat = resolve_bayer_pattern(files[0], p) if n_chan == 3 else ""
        header = {
            "COLORTYP": "RGB" if n_chan == 3 else "MONO",
            "OBJECT": tgt, "NCOMBINE": len(aligns), "STACKMOD": p["stack_mode"],
            "ALIGNMOD": p["align_mode"], "KAPPA": float(p["kappa"]),
            # v1.21.0：非对称剔除阈值实际生效值（未设时 = kappa，即对称）
            "KAPLO": float(p["kappa"] if p.get("kappa_low") is None else p["kappa_low"]),
            "KAPHI": float(p["kappa"] if p.get("kappa_high") is None else p["kappa_high"]),
            "ROBUST": int(bool(p.get("robust_sigma"))),   # v1.21.0：稳健 σ 是否启用
            # v1.17 对齐档位（chain=链式 / parallel=对齐全并行）与并行解算进程数
            "ALGNSTG": str(p["align_strategy"]),
            "ALGNWRK": int(res.get("align_workers", 1) or 1),
            # v1.31.4：对齐增强三项 + 两个旋钮的实际生效值
            "MAXROT": float(p["max_rot_deg"]), "MAXSTAR": int(p["max_stars"]),
            "LOCALWRP": int(bool(p.get("local_warp"))),
            "LOCALN": int(len(local_of)),      # 实际解出残差场的帧数
            "QUALFLT": int(bool(p.get("quality_filter"))),
            "REFINE": int(bool(p.get("refine"))),
            "REFFRAME": os.path.basename(files[ref_i])[:60],
            "REFMODE": p["ref_mode"], "REFIDX": int(ref_i + 1),
            "SEGMENT": int(seg_no), "NSEG": int(n_seg),
            "SEGMODE": "off" if no_seg else "largest",
            "ORIGW": W, "ORIGH": H, "CROPX": x0, "CROPY": y0,
            "CANVASM": p["canvas_mode"], "MINCOV": int(p["min_cover"]),
            "SEGMINF": 0.0 if no_seg else float(p["seg_min_frac"]),
            "NCHAN": n_chan, "DEBAYER": int(bool(bayer_pat)),
            "BAYPAT": bayer_pat or "NONE",
            "BAYMAP": "v1.11+",       # 去马赛克映射表版本（v1.10.1- 为错配，红蓝互换）
            # v1.31.5：去马赛克算法（MHC=Malvar-He-Cutler / BILINEAR=OpenCV / NONE=不转色）
            "DEBAYALG": ("MHC" if p.get("demosaic_quality", True) else "BILINEAR")
                        if bayer_pat else "NONE",
            "WARPINT": str(p.get("warp_interp", "lanczos4")).upper(),   # 对齐重采样插值
            "PREVNTRL": int(bool(p["png_neutralize"])),
            # v1.15：把本次预览口径写进头，便于事后复现同一张预览
            # （黑点=各通道中位-2.8σ 自动口径，边缘压框暗区保留不剔除）
            "PREVLOMD": str(p["png_lo_mode"]), "PREVSIG": float(p["png_lo_sigma"]),
            "PREVLO": float(p["png_lo_pct"]), "PREVHI": float(p["png_hi_pct"]),
            "PREVASIN": float(p["png_asinh"]), "PREVGAIN": float(p["png_gain"]),
            # v1.19.0 天光背景归一化：开关状态 + 本次采用的基准水平（ADU，逐通道）
            "SKYNORM": int(bool(p.get("sky_norm"))),
            "SKYNMODE": str(p.get("sky_norm_mode") or "add"),
            # v1.29.0 帧内背景压平：开关 + 曲面阶数（未启用时阶数记 0）
            "SKYFLAT": int(bool(p.get("sky_flat"))),
            "SKYFORD": int(sky_plane_order or 0),
            "SKYBASE": ("NONE" if sky_base is None else
                        "/".join("%.2f" % b for b in sky_base)),
            "SOFTWARE": "AstroImageFilter AstroStack %s" % __version__,
        }
        # v1.20.0：从参考帧继承天文头卡（RA/DEC、FOCALLEN、XPIXSZ、TELESCOP、
        # FILTER、DATE-OBS、SITELAT/LONG …）。此前成品头只有软件自己的处理参数，
        # Siril 做 plate solving 时找不到天体坐标与像素尺度，解算直接失败。
        # 放在软件参数之后更新：**源帧的真值优先**（例如 OBJECT 用 'V2119 Cygni'
        # 而不是上面按文件名推算出的主体名）。继承失败（源帧非 FITS / 读不到头）
        # 时原样继续——此时成品头里的 OBJECT 就是文件名推算出的那个主体。
        try:
            _n_comb = len(aligns)
            # 总积分 = 单帧曝光 × 参与帧数（单帧曝光从参考帧头取；取不到就不写）
            _astro = inherit_astro_header(
                files, ref_i, crop_xy=(x0, y0),
                total_exptime=None,
                stack_count=_n_comb,
                program="AstroImageFilter AstroStack %s" % __version__,
                log=_log)
            _astro = _astro or {}
            _exp1 = _card_num(_astro.get("EXPTIME"))
            if _exp1 and _n_comb > 0:
                _astro["LIVETIME"] = float(_exp1) * float(_n_comb)
            for _k, _v in _astro.items():
                try:
                    header[str(_k)[:8]] = _v
                except Exception:
                    continue
        except Exception as exc:
            _log("继承源帧天文头失败（不影响出图）：%s: %s" % (type(exc).__name__, exc))
        if p["save_fits"]:
            path = os.path.join(out_dir, base + ".fits")
            save_fits_stack(path, out_data, header)
            res["out_fits"] = path
            _log("已写出 FITS：%s" % path)
            # v1.14：顺手把成品回读一份（降采样到 1800px 内）交给 GUI 做「成品预览」
            # 的数据源——预览只依赖这份成品数据，改亮度 / 白点 / asinh 时不必重跑堆栈、
            # 也不写任何 PNG。文件刚落盘、还在系统缓存里，读取开销很小；失败不影响出图。
            try:
                res["preview_src"] = downsample_hwc(read_stack_hwc(path), 1800)
                res["preview_src_scale"] = int(max(1, round(
                    float(max(out_data.shape[0], out_data.shape[1])) /
                    float(max(res["preview_src"].shape[0], res["preview_src"].shape[1])))))
            except Exception as exc:
                _log("成品回读供预览失败（不影响出图）：%s: %s" % (type(exc).__name__, exc))
        if p["save_fits16"]:
            path = os.path.join(out_dir, base + "_16bit.fits")
            save_fits_stack16(path, out_data, header, p["fits16_scale"])
            res["out_fits16"] = path
            _log("已写出 16bit FITS：%s" % path)
        # 预览图始终在内存中生成（供 GUI 直接显示），仅 save_png 时才落盘
        img8 = stretch_to_8bit(stack_out, p["png_lo_pct"], p["png_hi_pct"],
                               p["png_asinh"], neutralize=p["png_neutralize"],
                               gain=p["png_gain"], lo_mode=p["png_lo_mode"],
                               lo_sigma=p["png_lo_sigma"])
        res["preview8"] = img8
        if p["save_png"]:
            path = os.path.join(out_dir, base + ".png")
            save_png_preview(path, img8)
            res["out_png"] = path
            _log("已写出 PNG 预览：%s" % path)
        if p["save_report"]:
            # v1.20.2：**已有对齐数据就不再写第二份副本**。两者本来就是同一套 CSV
            # （每帧变换矩阵 M00..M12 + 帧级 FWHM + 统计列，首行 # meta= 记参考帧 /
            # 几何 / 段号，可直接被 --use-reg 复用）。原来只在「路径恰好相同」时才
            # 复用，路径不同就白写一份内容一样的文件 —— 用户看到的「报告」与
            # 「对齐数据」于是各是一份，还容易被当成两件事。现在统一：有对齐数据，
            # 报告就指向它。
            if res.get("out_reg"):
                res["out_report"] = res["out_reg"]
                _log("对齐报告即对齐数据（同一份 CSV，不另写副本）：%s"
                     % res["out_reg"])
            else:
                # 没有对齐数据（例如堆栈页没给 reg_out）才单独写一份，落「目标帧
                # 所在文件夹」的过程目录，便于用户就地确认 / 清理
                path = os.path.join(process_dir(p, files), base + "_对齐报告.csv")
                write_reg_csv(path, files, ref_i, rows,
                              (H, W, C, layout, bayer or ""),
                              seg_no=seg_no, log=None)
                res["out_report"] = path
                _log("已写出对齐报告（目标帧文件夹）：%s" % path)

        _log("──────── 全部完成，总耗时 %.1f s ────────" % (time.time() - t0))
        res.update(ok=True, rows=rows, ref=os.path.basename(files[ref_i]),
                   ref_index=ref_i, used=len(aligns), n_used=len(aligns),
                   bands=total_bands, band_h=bh, src_shape=(H, W),
                   out_reg=res.get("out_reg", ""), compute_only=False,
                   canvas_mode=p["canvas_mode"], min_cover=int(p["min_cover"]),
                   seg_no=seg_no, n_seg=n_seg, segments=[len(s) for s in segs],
                   seg_used=len(sel),
                   shape=(ch, cw), crop=[x0, y0, x1, y1], layout=layout,
                   elapsed=time.time() - t0, load_fail=load_fail,
                   stack_mode=p["stack_mode"], params=p,
                   # v1.19.0：天光归一化开关与本段采用的基准水平（未启用时为 None）
                   sky_norm=bool(p.get("sky_norm")),
                   sky_norm_mode=str(p.get("sky_norm_mode") or "add"),
                   # v1.29.0：帧内背景压平开关 / 阶数 / 超限跳过的帧号（未启用时为空）
                   sky_flat=bool(p.get("sky_flat")),
                   sky_flat_order=int(sky_plane_order or 0),
                   sky_plane_skip=list(sky_plane_skip or []),
                   sky_base=(None if sky_base is None else
                             [float(b) for b in sky_base]),
                   process_dir=process_dir(p, files))
        return res
    except Exception as exc:
        import traceback
        res["error"] = "%s: %s" % (type(exc).__name__, exc)
        res["traceback"] = traceback.format_exc()
        # v3.0.69：失败原因**立刻进日志**。此前只塞进返回值，而调用方不看返回值，
        # 于是「跑完却没有成品」时界面上一个字都没有，只能靠猜（内存？磁盘？）。
        _log("堆栈失败：%s" % res["error"])
        return res
    finally:
        # 帧来源引用只在「本次自行准备」时释放；复用外部 prep 时由调用方统一收尾
        if own_prep:
            _release(prep)
            # v1.31.2：小图暂存是纯中间产物，成功 / 失败 / 中止一律删掉（与
            # clean_process 开关无关；逐段堆栈由 all_segments 在整批后统一删）
            _drop_smalls_temp(prep, log=_log)
        # v1.13：勾了「运行结束后自动清理」时，无论成功 / 失败 / 中止都清掉本次写出的
        # 过程文件（逐段堆栈由 run_stack_all_segments 在整批结束后统一清理，不重复删）
        if p.get("clean_process"):
            res["cleaned"] = clean_process_files(p, files, [res], log=_log)


def run_stack_all_segments(files, params=None, on_step=None, stop_flag=None, log=None):
    """对每个「指向段」分别堆栈，返回结果列表（按段号顺序，每段一个 dict）。

    段划分由 split_segments 自动判定（相邻帧能否对齐）。用于望远镜中途重新指向、
    数据被切成多片天区的情况：逐段堆栈，每段各得一张可用的叠加图。

    实现要点：
      · 加载 / 星点检测 / 分段只做一次（_prepare），各段复用同一份缓存，
        避免每段都重新读盘与重新检测；
      · 段号用 seg_index 显式下发，不依赖 segment_mode 的外部取值。历史上 GUI 把
        「逐段全部输出」映射成了 "off"（=不分段），循环里退化成「全量帧对同一参考帧」，
        段间帧全被丢弃、每段出的其实是同一段 —— 这里强制覆盖为 "largest" 兜底；
      · segment_mode="off"（不分段）与逐段输出互斥：此时全部帧对同一参考帧一起
        叠加，只返回一张结果（不分段本就没有「段」可逐段输出）。
    """
    p = normalize_params(params)
    files = [f for f in (files or []) if os.path.isfile(f)]
    if not files:
        return [{"ok": False, "stopped": False, "n": 0, "rows": [],
                 "out_fits": "", "out_png": "", "out_report": "",
                 "error": "没有可堆栈的帧"}]

    # 逐段过程中先关掉自动清理（否则第一段跑完就把后续段要复用的过程文件删了），
    # 勾选 clean_process 时改为整批结束后统一清理一次
    p_run = dict(p, clean_process=False)
    _all = []
    prep = _prepare(files, p, on_step=on_step, stop_flag=stop_flag, log=log)
    try:
        if not prep.get("ok"):
            _perr = prep.get("error") or "预处理失败"
            if log:
                log("预处理失败：%s" % _perr)
            return [{"ok": False, "stopped": bool(prep.get("stopped")),
                     "n": len(files), "rows": [], "out_fits": "", "out_png": "",
                     "out_report": "", "error": _perr}]

        if p["segment_mode"] == "off" or p["compute_only"]:
            # 不分段：全部帧一起叠加，只出一张成品（逐段输出对该模式无意义）；
            # 只算对齐（compute_only）同理：一次跑完写一份对齐数据，不逐段重复
            if log:
                log("只算对齐模式：按单批处理，只输出一份对齐数据" if p["compute_only"]
                    else "不分段模式：全部帧一起叠加，只输出一张")
            _all = [run_stack(files, p_run, on_step=on_step, stop_flag=stop_flag,
                              log=log, prepared=prep)]
            return _all

        n_seg = int(prep.get("n_seg", 1) or 1)
        if log:
            log("预处理完成：%d 帧，耗时 %.1fs" % (len(files), prep.get("elapsed", 0.0)))

        if n_seg <= 1:
            # 数据本就连续（只有一段）：按单段流程跑一遍即可
            _all = [run_stack(files, dict(p_run, segment_mode="largest", seg_index=1),
                              on_step=on_step, stop_flag=stop_flag, log=log,
                              prepared=prep)]
            return _all

        if log:
            log("共 %d 个指向段，逐段堆栈" % n_seg)
            if p["ref_mode"] in ("cover", "manual"):
                log("逐段输出：参考帧选择由「%s」回退为「段内星点最多」——各段视场不同，"
                    "跨段参考帧会把其它段整段判成对齐失败"
                    % REF_MODE_TEXT.get(p["ref_mode"], p["ref_mode"]))
        results = []
        for k in range(1, n_seg + 1):
            if stop_flag is not None and stop_flag():
                if log:
                    log("已中止：剩余 %d 段未处理" % (n_seg - k + 1))
                break
            if log:
                log("—— 第 %d/%d 段 ——" % (k, n_seg))
            results.append(run_stack(files,
                                     dict(p_run, segment_mode="largest", seg_index=k,
                                          ref_mode="best"),
                                     on_step=on_step, stop_flag=stop_flag,
                                     log=log, prepared=prep))
        _all = results
        return results
    finally:
        _release(prep)
        # v1.31.2：整批（含逐段复用同一份 prep）跑完再删小图暂存 —— 逐段过程中还要用
        _drop_smalls_temp(prep, log=log)
        # v1.13：整批结束后统一清理本次写出的过程文件（未勾选 clean_process 时为 no-op）
        if p.get("clean_process"):
            n_cleaned = clean_process_files(p, files, _all, log=log)
            for r in _all:
                r["cleaned"] = n_cleaned        # 整批一次清理，逐段结果只作提示


# --------------------------------------------------------------------------- #
# 命令行入口
# --------------------------------------------------------------------------- #

def _collect(input_path):
    if af is not None:
        return af.collect_files(input_path, af.SUPPORTED_EXTS)
    exts = tuple(DEFAULTS_EXT)
    out = []
    if os.path.isfile(input_path):
        return [input_path]
    for root, _dirs, names in os.walk(input_path):
        for nm in sorted(names):
            if nm.lower().endswith(exts):
                out.append(os.path.join(root, nm))
    return sorted(out)


DEFAULTS_EXT = (".fits", ".fit", ".fts", ".tif", ".tiff", ".png", ".jpg", ".jpeg",
                ".cr2", ".nef", ".arw", ".raf", ".dng")


def cli_main(argv=None):
    ap = argparse.ArgumentParser(
        description="AstroStack —— 星点对齐与堆栈（AstroImageFilter 组件 v%s）" % __version__)
    ap.add_argument("input", help="亮场目录或单帧路径")
    ap.add_argument("--out-dir", default="", help="输出目录（默认 源帧所在文件夹）")
    ap.add_argument("--prefix", default="stack", help="输出文件名前缀")
    ap.add_argument("--align", default="similarity", choices=["similarity", "translation"],
                    help="对齐模式：similarity=平移+旋转+缩放（默认），translation=纯平移")
    ap.add_argument("--align-strategy", default=DEFAULTS["align_strategy"],
                    dest="align_strategy", choices=["chain", "parallel"],
                    help="对齐档位（v1.17，默认 chain）：chain=链式（逐帧先直接匹配参考帧、"
                         "失败再链式匹配上一成功帧，逐位与历史结果一致，只能串行）；"
                         "parallel=对齐全并行（每帧独立对同一参考帧解算，帧间零依赖、可多进程；"
                         "解除链式约束，大位移 / 星点稀少时精度可能略降）")
    ap.add_argument("--ref", default="best",
                    choices=["best", "cover", "first", "middle", "manual"],
                    help="参考帧选择：best=星点最多（默认）；cover=覆盖优先（帧数最多的段内取）；"
                         "first=首帧；middle=中间帧；manual=手动指定（配 --ref-frame）")
    ap.add_argument("--ref-frame", default="", dest="ref_frame",
                    help="--ref manual 时的参考帧：整批 1-based 序号（如 37 或 #37）"
                         "或文件名片段（忽略大小写，可省扩展名）")
    ap.add_argument("--stack-mode", default="kappa", choices=["kappa", "mean", "median"],
                    help="堆栈模式，默认 kappa（Kappa-Sigma 均值）")
    ap.add_argument("--kappa", type=float, default=DEFAULTS["kappa"], help="Kappa 倍数（默认 3.0）")
    ap.add_argument("--kappa-iters", type=int, default=DEFAULTS["kappa_iters"],
                    help="Kappa-Sigma 迭代轮数（默认 2）")
    ap.add_argument("--kappa-low", type=float, default=None, dest="kappa_low",
                    help="Kappa-Sigma 低侧倍数（v1.21，默认空 = 沿用 --kappa）：放宽下侧，保住无平场时边缘的暗弱信号，建议 3.0")
    ap.add_argument("--kappa-high", type=float, default=None, dest="kappa_high",
                    help="Kappa-Sigma 高侧倍数（v1.21，默认空 = 沿用 --kappa）：收紧上侧，清掉热像素 / 坏点 / 卫星轨迹，建议 2.0")
    ap.add_argument("--robust-sigma", action="store_true", dest="robust_sigma",
                    help="稳健 σ（v1.21，默认关）：中位数起点 + 1.4826×MAD 估 σ，压制固定图案"
                         "热像素；关闭时与 v1.20.2 逐位一致。⚠️ 会把星翼当真离群裁掉"
                         "（亮星测光暗约 3 个百分点），素材无孤立热点时不要开")
    ap.add_argument("--sky-norm", action="store_true", dest="sky_norm",
                    help="天光背景归一化（v1.19，默认关）：合成前逐帧估计天光水平并归一化到"
                         "全体帧中位基准，消除大位移 / 多夜次 / 混滤镜造成的区域亮度台阶；"
                         "关闭时与 v1.18.0 逐位一致")
    ap.add_argument("--sky-norm-mode", default="add", choices=["add", "mul"],
                    dest="sky_norm_mode",
                    help="天光归一化方式（v1.21，默认 add）：add=加性平移（保目标相对通量）；"
                         "mul=乘性缩放（连混滤镜透过率差一起拉平，会改变目标绝对亮度、放大低信号噪声）")
    ap.add_argument("--sky-flat", action="store_true", dest="sky_flat",
                    help="帧内背景压平（v1.29，默认关）：合成前逐帧拟合低阶背景曲面并在"
                         "warp 后减掉，压平帧内光害坡度（成品一边偏亮 / 边缘偏亮）；"
                         "曲面零均值、不改整帧亮度水平，关闭时与 v1.28.0 逐位一致")
    ap.add_argument("--sky-flat-order", type=int, default=1, dest="sky_flat_order",
                    help="帧内曲面阶数（v1.29，默认 1）：1=倾斜平面；2=平面+弯曲"
                         "（能修拱形 / 碗形背景，更易贴到星云尺度）")
    ap.add_argument("--keep-failed", action="store_true", help="对齐失败的帧按原始位置参与堆栈")
    ap.add_argument("--no-crop", action="store_true", help="不自动裁掉无共同数据的边缘")
    ap.add_argument("--canvas", default="min", choices=["min", "max", "cog"],
                    help="画幅策略：min=全体帧公共交集（默认）；max=全体帧并集（画幅最大）；"
                         "cog=重心（尺寸取最大全覆盖矩形，位置对准全体帧有效区重心）")
    ap.add_argument("--min-cover", type=int, default=DEFAULTS["min_cover"],
                    help="--canvas max 时的最低覆盖帧数（默认 1=保留全部并集边缘）")
    ap.add_argument("--seg-min-frac", type=float, default=DEFAULTS["seg_min_frac"],
                    help="分段判据：段内公共交集低于原图的此比例即切段（默认 0.5，0=关闭；--no-seg 时不生效）")
    ap.add_argument("--no-png", action="store_true", help="不输出 PNG 预览")
    ap.add_argument("--no-fits16", action="store_true",
                    help="不另存 16 位整数 FITS（默认写出：Siril / ASIFitsView 通用）")
    ap.add_argument("--fits16-scale", type=float, default=DEFAULTS["fits16_scale"],
                    help="16bit FITS 标度：0=自动（保持源帧 ADU 标度；峰值超 65535 才等比压缩）")
    ap.add_argument("--no-neutral-png", action="store_true",
                    help="PNG 预览不做背景中性化（默认开启：按通道黑点去天光 / LP 色偏，色比不动）")
    ap.add_argument("--no-debayer", action="store_true",
                    help="单通道 Bayer 原始帧不转彩色（保持单通道堆栈，省内存）")
    ap.add_argument("--bayer", default="auto",
                    choices=["auto", "GRBG", "RGGB", "BGGR", "GBRG", "none"],
                    help="拜耳图案（默认 auto=读 FITS 头 BAYERPAT）")
    ap.add_argument("--mem-mb", type=int, default=DEFAULTS["mem_budget_mb"],
                    help="分带堆栈内存预算 MB（默认 0=自动：探测可用物理内存，"
                         "预留 2GB 后取 %.0f%%，夹到 64..本机物理内存-2GB；给正数则沿用原值）"
                         % (MEM_AUTO_FRAC * 100))
    ap.add_argument("--parallel-level", default=DEFAULTS["parallel_level"],
                    choices=["eco", "balanced", "aggressive", "custom"],
                    help="并行档位（默认 balanced）：eco=省电（单进程）/ "
                         "balanced=均衡（物理核-1）/ aggressive=激进（逻辑核-1）/ "
                         "custom=自定义（配 --parallel-workers）")
    ap.add_argument("--parallel-workers", type=int, default=DEFAULTS["parallel_workers"],
                    help="显式指定并行进程数（默认 0=按档位自动；>0 时优先于档位）")
    ap.add_argument("--no-parallel", action="store_true",
                    help="强制串行（关闭全部并行：星点检测与分带叠加；用于对照实测 / 排障）")
    ap.add_argument("--gpu", default=DEFAULTS["gpu_accel"],
                    choices=["auto", "force", "off"],
                    help="GPU 旁路（默认 auto）：auto=有 CUDA 设备才用、否则回退 CPU；"
                         "force=允许 OpenCL 旁路；off=只用 CPU")
    ap.add_argument("--no-seg", action="store_true",
                    help="不分段：全部帧对同一参考帧一起叠加（忽略自动切段；优先于 --all-segments）")
    ap.add_argument("--seg", type=int, default=0,
                    help="只堆第 N 段（1-based，按时间顺序）；默认自动选帧数最多的段")
    ap.add_argument("--all-segments", action="store_true",
                    help="数据集含多个指向段时，每段各堆一张")
    ap.add_argument("--star-cache", action="store_true",
                    help="复用 / 保存星点缓存（默认关闭）：同批数据二次运行免读盘、免星点检测")
    ap.add_argument("--star-cache-path", default="",
                    help="星点缓存文件（默认 过程文件目录/<前缀>_星点缓存.npz）")
    ap.add_argument("--save-reg", default="", dest="reg_out",
                    help="把本次对齐数据（每帧变换矩阵 + 统计）写入该 CSV"
                         "（只给文件名时写过程文件目录）")
    ap.add_argument("--use-reg", default="", dest="reg_in",
                    help="复用该 CSV 的对齐数据：跳过逐帧对齐，只重做 warp / 画幅 / 堆叠"
                         "（只给文件名时先在过程文件目录找，再回退源帧文件夹）")
    ap.add_argument("--compute-only", action="store_true",
                    help="只算对齐数据（配 --save-reg），不出成品图")
    ap.add_argument("--process-dir", default="", dest="process_dir",
                    help="过程文件目录（星点缓存 / 对齐数据 / 对齐报告）："
                         "默认 源帧文件夹\\process_files；填了就直接用该目录")
    ap.add_argument("--clean-process", action="store_true",
                    help="运行结束后删除本次生成的过程文件（星点缓存 / 对齐数据 / 对齐报告），"
                         "成品 FITS / PNG 不受影响")
    # v1.14 预览口径（只影响 PNG 预览，不动 FITS 里的像素）；v1.15 黑点改自动口径
    ap.add_argument("--png-lo-mode", default=DEFAULTS["png_lo_mode"], dest="png_lo_mode",
                    choices=["auto_sigma", "pct"],
                    help="预览黑点口径（默认 auto_sigma＝各通道中位-2.8×稳健σ，方案 D；"
                         "pct＝旧的低分位口径）")
    ap.add_argument("--png-lo-sigma", type=float, default=DEFAULTS["png_lo_sigma"],
                    dest="png_lo_sigma",
                    help="auto_sigma 口径的稳健 σ 倍数（默认 2.8；越小背景越黑）")
    ap.add_argument("--png-hi", type=float, default=DEFAULTS["png_hi_pct"], dest="png_hi",
                    help="PNG 预览白点分位（默认 99.0；越大背景越黑、亮核越通透）")
    ap.add_argument("--png-asinh", type=float, default=DEFAULTS["png_asinh"], dest="png_asinh",
                    help="PNG 预览 asinh 强度（默认 10；0 = 线性）")
    ap.add_argument("--png-gain", type=float, default=DEFAULTS["png_gain"], dest="png_gain",
                    help="PNG 预览亮度增益（默认 1.0；等于 2^EV，1.25 ≈ +0.32EV）")
    args = ap.parse_args(argv)

    files = _collect(args.input)
    if not files:
        print("未找到可处理的帧：%s" % args.input)
        return 2
    print("待堆栈帧数：%d" % len(files))
    params = {
        "align_mode": args.align, "ref_mode": args.ref, "stack_mode": args.stack_mode,
        "align_strategy": args.align_strategy,      # v1.17：chain / parallel
        "ref_frame": args.ref_frame,
        "kappa": args.kappa, "kappa_iters": args.kappa_iters,
        "kappa_low": args.kappa_low, "kappa_high": args.kappa_high,   # v1.21.0：非对称阈值
        "robust_sigma": args.robust_sigma,          # v1.21.0：稳健 σ（默认关）
        "sky_norm": args.sky_norm,                  # v1.19.0：天光背景归一化（默认关）
        "sky_norm_mode": args.sky_norm_mode,        # v1.21.0：add（默认）/ mul
        "sky_flat": args.sky_flat,                  # v1.29.0：帧内背景压平（默认关）
        "sky_flat_order": args.sky_flat_order,      # v1.29.0：1=倾斜平面（默认）/ 2
        "drop_failed": not args.keep_failed, "crop": not args.no_crop,
        "canvas_mode": args.canvas, "min_cover": args.min_cover,
        "seg_min_frac": args.seg_min_frac,
        "save_png": not args.no_png, "mem_budget_mb": args.mem_mb,
        # v1.16 性能自适应：并行档位 / 进程数 / 强制串行 / GPU 旁路
        "parallel_level": args.parallel_level,
        "parallel_workers": args.parallel_workers,
        "parallel_enable": not args.no_parallel,
        "gpu_accel": args.gpu,
        "save_fits16": not args.no_fits16, "fits16_scale": args.fits16_scale,
        "png_neutralize": not args.no_neutral_png,
        "png_hi_pct": args.png_hi, "png_asinh": args.png_asinh,
        "png_gain": args.png_gain,
        "png_lo_mode": args.png_lo_mode, "png_lo_sigma": args.png_lo_sigma,
        "out_dir": args.out_dir, "out_prefix": args.prefix,
        "seg_index": args.seg, "debayer": not args.no_debayer,
        "segment_mode": "off" if args.no_seg else "largest",
        "bayer_pattern": args.bayer,
        "star_cache": args.star_cache, "star_cache_path": args.star_cache_path,
        "reg_out": args.reg_out, "reg_in": args.reg_in,
        "compute_only": args.compute_only,
        "process_dir": args.process_dir, "clean_process": args.clean_process,
    }
    last = {"t": 0.0}

    def on_step(kind, i, total, text):
        now = time.time()
        if now - last["t"] < 0.2 and i != total:
            return
        last["t"] = now
        # v1.15.1：堆栈阶段的 text 已自带「参与叠加 N 帧 ｜ 内存分带 x/y」两个维度，
        # 再前置 kind 的裸 x/y 既重复、也会让带数再次被误读成帧位，故直接打印 text
        if kind == "stack" and text:
            sys.stdout.write("\r%s" % text[:70])
        else:
            sys.stdout.write("\r[%s] %d/%d %s" % (kind, i, total, text[:50]))
        sys.stdout.flush()

    if args.all_segments:
        results = run_stack_all_segments(files, params, on_step=on_step,
                                         log=lambda s: print("\n" + s))
        okr = [r for r in results if r.get("ok")]
        print("\n完成：共 %d 段，成功堆栈 %d 段" % (len(results), len(okr)))
        for r in okr:
            # v1.15.1：完成摘要补齐口径 —— 参与 / 剔除 / 分带 / 画幅一次给全
            _sh = tuple(r.get("shape") or (0, 0))
            print("  段 %s：参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 分带 %d ｜ 画幅 %dx%d → %s"
                  % (r.get("seg_no"), r.get("used", 0), r.get("n_dropped", 0),
                     r.get("bands", 0), int(_sh[1]), int(_sh[0]),
                     r.get("out_png") or r.get("out_reg") or ""))
            if r.get("n_dropped"):
                print("     剔除原因：对齐失败 %d 帧 ｜ 读取失败 %d 帧"
                      % (r.get("n_drop_align", 0), r.get("n_drop_read", 0)))
        if any(r.get("cleaned") for r in results):
            print("过程文件：已清理（clean_process 开启；成品 FITS / PNG 已保留）")
        return 0 if okr else 1
    res = run_stack(files, params, on_step=on_step, log=lambda s: print("\n" + s))
    print("")
    if res.get("stopped"):
        print("已中止")
        return 130
    if not res.get("ok"):
        print("失败：%s" % res.get("error"))
        if res.get("traceback"):
            print(res["traceback"])
        return 1
    if int(res.get("n_seg", 1)) > 1:
        print("指向分段：共 %d 段，各段帧数 %s；本次堆栈第 %d 段"
              % (res["n_seg"], "/".join(str(v) for v in res.get("segments", [])),
                 res.get("seg_no", 1)))
    if res.get("compute_only"):
        print("完成：只算对齐，%d 帧（%.1fs）" % (res["used"], res["elapsed"]))
        print("对齐数据：%s" % (res.get("out_reg") or "（未指定 --save-reg，未落盘）"))
        return 0
    # v1.15.1：完成摘要统一为「参与叠加 N 帧 ｜ 剔除 M 帧 ｜ 分带 T ｜ 画幅 WxH」，
    # 剔除原因分布单独一行给出（对齐失败 / 读取失败分开，读取失败不再重复计入对齐失败）
    _sh = tuple(res.get("shape") or (0, 0))
    print("完成：参与叠加 %d 帧 ｜ 剔除 %d 帧 ｜ 分带 %d（带高 %d 行）｜ 画幅 %dx%d（%.1fs）"
          % (res["used"], res.get("n_dropped", 0), res.get("bands", 0),
             res.get("band_h", 0), int(_sh[1]), int(_sh[0]), res["elapsed"]))
    if res.get("n_dropped"):
        print("剔除原因：对齐失败 %d 帧 ｜ 读取失败 %d 帧"
              % (res.get("n_drop_align", 0), res.get("n_drop_read", 0)))
    elif res.get("n_drop_kept"):
        print("对齐失败 %d 帧已按原位参与堆栈（未剔除）" % res.get("n_drop_kept", 0))
    print("FITS：%s" % res["out_fits"])
    if res.get("out_fits16"):
        print("FITS16：%s" % res["out_fits16"])
    print("PNG ：%s" % res["out_png"])
    if res.get("cleaned"):
        print("过程文件：已清理 %d 个（星点缓存 / 对齐数据 / 对齐报告；成品已保留）"
              % res["cleaned"])
    print("报告：%s" % ("（已随过程文件清理）" if res.get("cleaned") and res.get("out_report")
                        else (res["out_report"] or "（未写盘）")))
    if res.get("out_reg"):
        print("对齐数据：%s" % ("（已随过程文件清理）" if res.get("cleaned")
                                else res["out_reg"]))
    return 0


if __name__ == "__main__":
    sys.exit(cli_main())
