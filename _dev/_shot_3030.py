# -*- coding: utf-8 -*-
"""v3.0.30 结构重构截图（真机平台，不设 offscreen）。

用法：python _shot_3030.py
产出：v3.0.30_项目库.png / _新建项目卡片.png（遮罩 + 卡片居中合成）/
      _新建项目卡片_本体.png / _详情页.png / _页头特写.png / _处理卡三段.png

※ 故意走真机：离屏字体偏矮，看不出「中文折行后装不装得下」（v3.0.28 的教训）。
※ 特写一律从**主窗口** grab 后裁剪（单独 grab 子控件会丢掉页面底色，得到白底）。
※ 悬浮卡片不能用 grabWindow(0)（依赖窗口前台，自动化下会被别的窗口挡住）——
  改为主窗口截图 + 遮罩压暗 + 卡片居中合成，见 GOTCHAS G21。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

from PySide6.QtCore import Qt, QTimer             # noqa: E402
from PySide6.QtGui import QColor, QImage, QPainter, QPixmap  # noqa: E402
from PySide6.QtWidgets import QApplication        # noqa: E402

app = QApplication([])
import astro_filter_gui_qt as gui                 # noqa: E402
import project_lib_qt as pl                       # noqa: E402
import project_model as pm                        # noqa: E402

W, H = 1600, 940
win = gui.MainWindow()
win.resize(W, H)
win.show()
for _ in range(4):
    app.processEvents()

lib = win.library_page
print("platform:", app.platformName(), "| win", win.width(), "x", win.height())


def crop(src_pix, widget, pad=8, scale=1):
    """从整窗截图里裁出某个控件的区域（保留页面底色）。"""
    p = widget.mapTo(win, widget.rect().topLeft())
    x0, y0 = max(0, p.x() - pad), max(0, p.y() - pad)
    x1 = min(src_pix.width(), p.x() + widget.width() + pad)
    y1 = min(src_pix.height(), p.y() + widget.height() + pad)
    out = src_pix.copy(x0, y0, x1 - x0, y1 - y0)
    if scale != 1:
        out = out.scaled(out.width() * scale, out.height() * scale,
                         Qt.KeepAspectRatio, Qt.SmoothTransformation)
    return out


# ---- 1) 项目库页 ----
win._switch_page("library")
for _ in range(3):
    app.processEvents()
win.grab().save("v3.0.30_项目库.png")
print("saved 项目库")

# ---- 2) 新建项目悬浮卡片 ----
# MaskDialogBase 是 WA_TranslucentBackground 的顶层窗口，widget.grab() 抓不到它；
# 而 grabWindow(0) 抓整屏依赖「本窗口处于前台」，自动化场景下会被别的窗口挡住（不可靠）。
# 这里走确定性合成：主窗口截图 → 按 mask 的 rgba(0,0,0,0.6) 压暗 → 卡片居中贴回。
# 注意：背景底图必须在 new_project 对话框**弹出来之前**抓——win.grab() 会连带渲染
# 作为子窗口的 dlg，且位置与合成位置有偏移，会留下一条残影（G21）。
try:
    base_img = win.grab().toImage().convertToFormat(QImage.Format_ARGB32)
    p0 = QPainter(base_img)
    p0.fillRect(base_img.rect(), QColor(0, 0, 0, 153))   # 0.6 * 255
    p0.end()

    dlg = pl.NewProjectDialog(lib)
    dlg.e_name.setText("M42 窄带 SHO")
    dlg.e_dev.setText("ZWO Seestar S30 Pro")
    dlg.e_dir.setText("H:/astro_image_filter/demo_frames")

    def _shoot_dlg():
        # 卡片装了 QGraphicsDropShadowEffect，带效果 grab() 会二次绘制；抓图前临时禁用。
        eff = dlg.widget.graphicsEffect()
        if eff is not None:
            eff.setEnabled(False)
        card = dlg.widget.grab().toImage().convertToFormat(QImage.Format_ARGB32)
        if eff is not None:
            eff.setEnabled(True)
        p1 = QPainter(card)
        p1.setCompositionMode(QPainter.CompositionMode_DestinationOver)
        p1.fillRect(card.rect(), QColor(43, 43, 43))     # PANEL_BG #2b2b2b
        p1.end()

        base = base_img.copy()
        x = (base.width() - card.width()) // 2
        y = (base.height() - card.height()) // 2
        p2 = QPainter(base)
        p2.drawImage(x, y, card)
        p2.end()
        QPixmap.fromImage(base).save("v3.0.30_新建项目卡片.png")
        print("saved 新建项目卡片(遮罩+居中合成)",
              base.width(), "x", base.height(), "| card", card.width(), "x", card.height(),
              "at", x, y)
        QPixmap.fromImage(card).save("v3.0.30_新建项目卡片_本体.png")
        print("saved 卡片本体", card.width(), "x", card.height())
        QTimer.singleShot(200, lambda: (dlg.reject(), app.quit()))

    QTimer.singleShot(500, _shoot_dlg)      # > showEvent 的 200ms 淡入，避免抓到半透明帧
    dlg.exec()
    for _ in range(3):
        app.processEvents()
except Exception as e:
    print("新建卡片失败:", e)

# ---- 3) 详情页（用临时 project，不碰用户数据）----
proj = pm.default_project("结构重构演示")
proj["gear"]["telescope"] = "ZWO Seestar S30 Pro"
proj["raw_dir"] = "H:/astro_image_filter/demo_frames"
lib.detail.load_project(proj)
lib.stack.setCurrentWidget(lib.detail)
try:
    lib.bar.hide()
except Exception:
    pass
for _ in range(5):
    app.processEvents()
shot = win.grab()
shot.save("v3.0.30_详情页.png")
print("saved 详情页")

# ---- 4) 页头特写（2 倍放大，核对「项目名大一号 / 设备名次级色 / 封面图标」）----
try:
    d = lib.detail
    head = d.head_name.parent()
    crop(shot, head, pad=6, scale=2).save("v3.0.30_页头特写.png")
    print("saved 页头特写")
except Exception as e:
    print("页头特写失败:", e)

# ---- 5) 处理卡特写（三段分割线）----
try:
    d = lib.detail
    card = None
    for c in d.findChildren(gui.CardWidget):
        for lb in c.findChildren(gui.StrongBodyLabel):
            if lb.text() == "处理":
                card = c
                break
        if card is not None:
            break
    if card is None:
        raise RuntimeError("找不到处理卡")
    crop(shot, card, pad=6).save("v3.0.30_处理卡三段.png")
    print("saved 处理卡三段", card.width(), "x", card.height())
except Exception as e:
    print("处理卡特写失败:", e)

win.close()
print("done")
# 真机 GUI 进程不主动退出会被 timeout 杀掉，看着像卡死。
os._exit(0)
