# -*- coding: utf-8 -*-
"""project_lib_qt.detail.groupmap —— 详情页「天区门槛漂移图」。

用户 2026-10-15 定案、2026-10-16 改位置：这张图**并在成品预览卡里**，是预览卡的
三个视图之一（原始帧 / 漂移图 / 成品图）。

它回答的问题是「**门槛切在哪、切完各片成品的画幅有多大**」：

  · **底层 = 分组范围**：每个分组画**一个带编号的小框**（＝该组所有帧指向的包围范围，
    只算跨度、不加视场），半透明填充 + 1px 描边 —— 框越大说明这一组内部漂得越开，
    框与框错开多少就是组间距离。
  · **上层 = 成品画幅**：**每个分组都画**（v3.1.41 起不再等悬停），边长按**处理卡里的
    画幅档**折算（最小化＝交集外接 / 重心＝以数据重心居中、无黑边的最大内接，≈一整帧 /
    最大化＝并集）—— 用户切一档就能直接看到「这一片最终出片的画幅多大」。
  · **颜色 = 滤镜**（v3.1.41，用户 2026-10-17 定）：同一滤镜的所有框用**同一种荧光色**
    （主色荧光紫），不同滤镜换色 —— 于是「哪些片是同一个滤镜」一眼可辨，画幅框也不再
    是一律亮蓝。组框用同色淡版、画幅框用同色浓版，靠深浅区分两层语义。
  · **尺子 = 门槛圆**：灰白虚线，**直径 ＝ 短边视场 × 门槛%**，以质心为锚；门槛数字
    一动它就变（纯内存重画，不等「重新分组」；真分组仍要点按钮）。
    v3.1.83 起判据是「组内任意两帧中心距离 < 直径」，所以画圆；原来画矩形
    （边长＝视场×门槛%，X/Y 各判一次）会跟新规则打架。

⚠️ 口径沿革：v3.1.37 首版画的是「每帧一个小散点」，6109 个点挤成一团、看不出取景
范围；用户 2026-10-17 指出「按夜画的框不对，要按原始帧分布画，分组结果统一亮蓝」，
v3.1.39 改成「每帧一个取景框」；随即用户反馈**眼花缭乱**（5888 帧 × 4 条边 ≈ 2.3 万
条线）。v3.1.40 按《分组预览优化》提示词的思路整层重做：线数压到「组数」量级、
低饱和 4 色循环、只填色不画满边、默认安静 + 悬停聚焦。v3.1.41：用户要求**成品画幅框
全部显示**、且**颜色按滤镜分**（主色荧光紫）—— 于是颜色语义从「组号」换成「滤镜」。

v3.1.109 起多一层「拼接模式」（用户 2026-10-25 定，放弃算法定位后改为人工拼接）：
成品图按**成品文件头里的坐标**平铺（不再与跨度中点同心），打开拼接开关后半透明、
可拖动、方向键微调、右键重置 —— 用户直接拿画面内容把马赛克拼齐。手动偏移落
`process_files/mosaic_manual.json`（数据层 `pm.load/save_mosaic_manual`），
随拖随存、重扫不碰；**不进可视范围计算**，否则一拖全图缩放就抖。

★ v3.1.112：**画布 x 轴方向掉过来了**（屏幕左 = 东，原来右 = 东）。原因是坐标 x 是
东向、而图像内容是「东在左」，两者对着干 → 贴图铺上去一直左右镜像（用户 2026-10-25
第一轮就报了「贴图和线框镜像了」，当时只改了 dx 符号，没找到这一层）。
细节见 `rect_of()` 的 docstring。副作用是整幅图（含散点 / 组框 / 门槛圆）左右镜像，
但方向从此与天图一致；用户已存的手拼偏移不用改，整体镜像一次正好翻正。

数据来源与成本：每帧的中心坐标只能**读帧头**得到（`pm.frame_pointing`）。NGC 1499
马赛克 6109 帧实测约 2.9s（J 盘）→ 必须**后台线程**读，读完**落盘缓存**
（`<过程文件目录>/group_map.json`，只存坐标，约 250KB）；素材与分组没变就直接用缓存，
进页面秒开。缓存失效判据＝帧清单指纹（路径 + 夜标签 + 组号 的 md5）。

（本模块是 `project_lib_qt/detail/` 的第五个 mixin，由 `page.ProjectDetailView` 组装。）
"""

# ---------------------------------------------------------------------------
# 门面（v3.1.132）：本文件原 2718 行，按职责拆成三个模块 ——
#   · `groupmap_base`  常量 + 纯数据函数（无 Qt 依赖）
#   · `groupmap_view`  自绘控件 `GroupMapView`
#   · `groupmap_data`  后台读帧头 + `_GroupMapMixin`（表格联动 / 缓存）
# 这里把三者的名字**全部**再导出，`from .groupmap import X` 的老写法一字不用改。
# ---------------------------------------------------------------------------
from .groupmap_base import (                      # noqa: F401
    GROUPMAP_H, _CACHE_NAME, _CACHE_V, _FILTER_COLORS, _FILTER_FALLBACK,
                        _NO_GROUP_COLOR, _FILL_ALPHA, _STROKE_ALPHA, _CANVAS_ALPHA, _CANVAS_W,
                        _CANVAS_W_HOT, _CANVAS_ALPHA_PROD, _FILL_ALPHA_PROD, _STROKE_ALPHA_PROD,
                        _DIM_IDLE, _DIM_OTHER, _FILL_ALPHA_HOT, _STROKE_W, _STROKE_W_HOT, _TOL_COLOR,
                        _MOSAIC_UI_KEY, _MOSAIC_OP_IDLE, _MOSAIC_OP_HOT, _MOSAIC_OP_OTHER,
                        _MOSAIC_OP_DRAG, _MOSAIC_HOT_W, _MOSAIC_DRAG_PX, _TEXT_DIM,
                        _filter_color_map, _canvas_label, _canvas_extent, _PROD_UI_KEY,
                        _product_bitmap_index, groupmap_products, groupmap_items, _project_points,
                        _mode_fov,)

from .groupmap_view import GroupMapView           # noqa: F401

from .groupmap_data import (_MapReader, _AlignWorker,   # noqa: F401
                            _GroupMapMixin)
