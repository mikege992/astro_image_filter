# -*- coding: utf-8 -*-
"""v3.0.17 Cover Flow 翻转动画 离屏自检：验证 3D 透视压缩 + 带动画的循环翻页。"""
import os, sys, math
os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
os.environ["ASTRO_FILTER_CONFIG_DIR"] = os.path.join(
    os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "_selftest_cfg_3017")

from PySide6.QtWidgets import QApplication
app = QApplication(sys.argv)

import project_lib_qt as pl

ok = []
def check(cond, msg):
    assert cond, msg
    ok.append(msg)

cf = pl.CoverFlowView()
projs = [{"id": "a", "name": "A"}, {"id": "b", "name": "B"},
         {"id": "c", "name": "C"}, {"id": "d", "name": "D"},
         {"id": "e", "name": "E"}]
cf.set_projects(projs)
cf.resize(900, 520)
cf.set_current_index(2, animate=False)

# 1) 中间封面满宽（v3.0.36 起 quad 为矩形），相邻侧封明显收窄（真 3D 透视梯形）
rects = {i: (x, cy, quad, H, ad, d)
         for (i, x, cy, quad, W, H, ad, d) in cf._layout_rects()}
mid_w = rects[2][2].boundingRect().width()
left_w = rects[1][2].boundingRect().width()
right_w = rects[3][2].boundingRect().width()
check(abs(mid_w - pl.COVER_W * 1.0) < 1.0, "中间封面满宽（未被压缩）")
check(left_w < mid_w * 0.8, "左侧相邻封面明显收窄（透视梯形外接宽 < 0.8 满宽）")
check(right_w < mid_w * 0.8, "右侧相邻封面明显收窄（透视梯形外接宽 < 0.8 满宽）")
# 越远收窄越明显；v3.0.40 起倾角 60°→68°（经典 Cover Flow 更侧立），侧卡投影
# 变成「窄薄片」，外接宽度比例由 (0.4,1.0) 收敛到 (0.2,0.5)
check(0.2 < (left_w / (pl.COVER_W)) < 0.5, "侧封外接宽度比例落在 (0.2,0.5)")

# 2) _x_for_delta：相邻中心间距有界（v3.0.42 起铺满优先：项目少时 gap 可超
#    COVER_W，但受 1.2×COVER_W 防夸张上限约束，不会散到不成排）
gap = abs(rects[3][0] - rects[2][0])
check(gap <= pl.COVER_W * 1.2 + 0.01, "相邻封面中心距 ≤ 1.2×满宽（防夸张上限）")

# 3) 动画：set_current_index(animate=True) 会启动定时器并朝目标插值
cf.set_current_index(0, animate=True)
check(cf._timer.isActive(), "切换带 animate=True → 动画定时器已启动")
check(abs(cf._target - cf._nearest(0)) < 1e-9, "target 取最近等价索引（最短路径）")
# 同步推进动画到结束
import time as _t
_start = _t.perf_counter()
while cf._timer.isActive() and _t.perf_counter() - _start < 2.0:
    cf._tick()
check(not cf._timer.isActive(), "动画可正常结束并停表")
check(cf.current_index() == 0 % 5, "动画结束后落在新索引")

# 4) 循环翻页只转一步（offset 连续、按 n 环绕），不再长扫
cf.set_current_index(0, animate=False)
cf._step_cyclic(-1)
cf._offset = cf._target
check(cf.current_index() == 4, "循环：首→末（落最后一帧）")
cf.set_current_index(4, animate=False)
cf._step_cyclic(1)
cf._offset = cf._target
check(cf.current_index() == 0, "循环：末→首（落第一帧）")

print("v3.0.17 coverflow selftest: %d/%d ok" % (len(ok), len(ok)))
