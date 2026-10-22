# -*- coding: utf-8 -*-
"""project_lib_qt.style —— 项目库界面的尺寸/颜色常量与帧后缀表。

（自原单文件 `project_lib_qt.py` 拆分而来；对外接口由包 `__init__` 统一再导出，
调用方仍写 `import project_lib_qt as pl; pl.xxx`，无需改动。）
"""
from PySide6.QtGui import QColor

import project_model as pm
import ui_metrics as M

FRAME_EXTS = (".fits", ".fit", ".fts", ".cr2", ".nef", ".arw", ".raf", ".dng",
              ".orf", ".rw2", ".tif", ".tiff", ".png", ".jpg", ".jpeg")
FORM_LABEL_W = 116       # 标签列宽（右对齐，4pt 半格；按最长标签「素材存放位置 *」留足）
FORM_CTRL_H = M.CTRL_H   # 28  输入控件 / 按钮统一高度（= 4×7）
FORM_ROW_GAP = M.ROW_GAP     # 4   表单行距（行节距 = 28+4 = 32 = 8×4）
FORM_COL_GAP = M.LABEL_GAP   # 12  标签右缘 ↔ 控件左缘（同字段组，紧）
FORM_ICON_W = M.ICON_BTN  # 28  行内图标按钮（选目录 / 选文件）边长
                          #     v3.0.73：改引 M.ICON_BTN —— 与 qt_ui_kit.TTBtn
                          #     同源，全项目一个出处；此前写 M.CTRL_H（同值但各
                          #     自一份，改一处不会联动）。
FORM_PATH_W = 460        # 帧组卡「原始素材目录」路径框最大宽（不跟着整行拉长）
FORM_FIELD_MIN_W = 140   # 控件最小宽度（窄窗口下兜住可用性）
FORM_CELL_MIN_W = 96     # 数值参数格最小宽（保证 200.0 / 21.375 不被截断）
FORM_CELL_LABEL_W = 44   # 数值参数行小标签宽（v3.0.32 起 param 改用 FORM_LABEL_W，仅存档）
FORM_BTN_W_ADD = 76      # 「添加」（滤镜）
FORM_BTN_W_SCAN = 84     # 「扫描」
FORM_BTN_W_SUMMARY_DETAIL = 72   # 「详细」（帧组卡尾部，v3.1.77；8pt 栅格 9×8）
FORM_BTN_W_DEL = 108     # 「移除分组」（v3.0.58 前叫「删除选中」）
                         #     v3.0.95：104 → 108。四字 + 16px 图标实测需
                         #     106px（QFontMetrics），104 时右缘被切 2px。
FORM_BTN_W_RESPLIT = 108  # 「重新分组」（v3.0.95 新增）。此前借用写死的
                          #     100px —— 比实测所需 106px 少 6px，四字被裁。
# v3.1.74：底栏「只做有变化的」—— 六字 + 16px 图标。按上面两条的实测口径
# （四字 108px）推算六字需 ~136px，取 132（4 的倍数、留 4px 余量）。
FORM_BTN_W_RUN_CHANGED = 132
FORM_SECTION_H = M.CTRL_H    # 28  处理卡内「区块分割线」行高；+ 行距 4 = 32，
                             #     与普通行同一节距，纵向节奏不被分割线打断

# v3.0.30 深色主题固定色（本应用只保留深色主题，一律写死，不走 isDarkTheme 分支）
PANEL_BG = "#2b2b2b"     # 卡片 / 浮层底板
PANEL_BORDER = "#4a4a4a"  # 浮层描边
DIVIDER_COLOR = "#4a4a4a"  # 区块分割线
ERR_COLOR = "#ff7b72"    # 表单校验错误提示
HINT_COLOR = "#9a9a9a"   # 次级文字（页头设备名 / 弹框说明 / 齿轮图标）
WARN_COLOR = "#e3b341"   # 提醒色（v3.1.35）：不是错误、但和你当前的选择不一致
                         #     —— 例如门槛填的值落在「建议区间」之外。
                         #     深底上比 HINT_COLOR 醒目、比 ERR_COLOR 轻。
TOL_HINT_W = 240         # 门槛建议小字的**最大宽**（v3.1.35）：超宽省略 + 全文进
                         #     tooltip。定住上限是硬要求——v3.1.33 刚因为
                         #     「横排 + 不限宽」的控件把整页顶出视口。

# 平铺视图的选中态（v3.0.90 定稿：每格都有卡片底，选中只提亮一档）。
#   口径：**选中靠「表面」表达，绝不靠文字颜色** —— 封面与三行文字一个字不动
#   （Apple 深色界面的做法）。见 `TileItemDelegate`。
#   ⚠️ v3.0.87~89 只在选中那格画底板 → 选中时「凭空多出一圈亮框」套在封面四周
#   （封面内缩 4px，那圈提亮露在照片外面），用户读成「高亮把封面遮住了」。改成
#   常态有底之后，选中只是同一张卡变亮，不会生成新的一圈东西。
#   ⚠️ 色值一律**写死深色值**、不走 `accent_text_color()`：本页样式是一次性应用的，
#   而那个函数按 `isDarkTheme()` 分支取色 —— 若在主题设置之前调用会拿到浅色版，
#   在深底上几乎看不见。与本页其余写死值（底 #2b2b2b / 字 #e6e6e6）同一口径。
# 卡片文字令牌（v3.0.88）：平铺与封面流**共用同一套颜色**（字重也一致，字号按各自
#   卡片尺寸各取一档）。层级靠「字号 + 颜色」两个手段**一起**建立 —— 只动一个
#   （比如只把摘要调小、颜色不变）层级会弱到看不出来，这是用户反馈的原话。
CARD_NAME_COLOR = "#f5f5f7"   # 项目名（第一档：主色）
CARD_SUB_COLOR = "#a0a0a8"    # 目标名（第二档：次级）
CARD_META_COLOR = "#8e8e93"   # 摘要  （第三档：三级 —— 数据、计数、单位都归这档）
TILE_NAME_PX = 13             # 平铺项目名字号（px）
TILE_SMALL_PX = 11            # 平铺目标名 / 摘要字号（px）
TILE_TEXT = CARD_NAME_COLOR   # 旧名保留（底色选择器那边还在引用）
TILE_CARD_FILL = QColor(255, 255, 255, 10)   # 常态卡片底：4% 白（叠在页面底 #2b2b2b ≈ #333）
TILE_SEL_FILL = QColor(255, 255, 255, 32)    # 选中：在卡片底上再提亮一档（≈ #46）
TILE_SEL_EDGE = QColor(255, 255, 255, 30)    # 只给选中那道极淡高光边：12% 白
COVER_W = 240          # 中间封面宽（**透视焦距 / minHeight** 按它算）
FLOW_SEAM = 16.0       # v3.0.93：中卡两侧的**净空隙**，**定死**（窗宽再宽也不摊大）
FLOW_OVERLAP_MIN = 0.20   # v3.0.93：外侧卡被紧邻内侧那张压住的比例（第 1↔2 环起）
FLOW_OVERLAP_MAX = 0.50   # v3.0.93：遮盖比例上限（再往外到头就是压掉一半）
FLOW_OVERLAP_RAMP = 4     # v3.0.93：从第 2 环起再往外 4 环到达上限
# v3.0.94：遮盖**强度**（Ctrl+滚轮实时可调）。上面 MIN/MAX 是**基准值**
#   （强度 1.0 时的比例），实际遮盖 = 基准 × 强度。
#   0 = 完全不压（卡片排开）；1.5 = 30%→75%（外侧压成一片）。
FLOW_OVERLAP_SCALE = 1.0        # 默认强度（= 基准观感，一个字不变）
FLOW_OVERLAP_SCALE_LO = 0.0     # 可调下限
FLOW_OVERLAP_SCALE_HI = 1.5     # 可调上限（再往外侧卡就被吞没了）
FLOW_OVERLAP_SCALE_STEP = 0.05  # Ctrl+滚轮一格 = ±5%
OV_SCALE_KEY = "cover_overlap_scale"   # 存 settings.json（ui 段）的键名
OV_HUD_SEC = 1.5                       # 数值浮标停留秒数
FLOW_SC_DECAY = 0.13   # v3.0.92：侧卡宽度衰减（0.05 → 0.13）——外侧卡恢复「快速变小」。
                       #   v3.0.91 曾收到 0.05 把外侧卡加宽（57→85px）来填满窗宽，
                       #   代价是整排「一片片铺到窗边」（用户否掉）；现改为「多露几张」填满
FLOW_EDGE = 0.015      # v3.0.91：整排两侧各留的边距（占窗宽比例；越小越贴边越紧凑）
REFLECT_ALPHA = 0.22   # v3.0.91：倒影最浓处（贴着卡片底缘）的不透明度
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
