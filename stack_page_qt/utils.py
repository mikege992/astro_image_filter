# -*- coding: utf-8 -*-
"""stack_page_qt.utils —— 图像转换与小工具（pil_to_pixmap / 文件名折叠 / 入栏位）。

（自原单文件 `stack_page_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import os

from PySide6.QtGui import QImage, QPixmap


def pil_to_pixmap(pil_img):
    """PIL.Image -> QPixmap（RGB 统一转换，避免通道数不一致炸掉渲染）。"""
    img = pil_img
    if img.mode != "RGB":
        img = img.convert("RGB")
    data = img.tobytes("raw", "RGB")
    qimg = QImage(data, img.width, img.height, img.width * 3, QImage.Format_RGB888)
    return QPixmap.fromImage(qimg.copy())


def _add_to_splitter(parent, widget, stretch):
    """v3.0.2：把卡片加进 QSplitter（QSplitter.addWidget 不接受 stretch 参数），
    同时用 setStretchFactor 表达「预览大 / 帧列表小」的占比意图。"""
    parent.addWidget(widget)
    try:
        parent.setStretchFactor(parent.indexOf(widget), stretch)
    except Exception:
        pass


# v3.0.4：帧列表「文件名」列的折叠口径（超出 FOLD_MAX_LEN 才折叠）
FOLD_MAX_LEN = 34      # 折叠后显示的最大字符数（含「*」与扩展名）
FOLD_HEAD = 21         # 折叠时保留的开头字符数
FOLD_TAIL = 12         # 折叠时保留的结尾字符数（至少覆盖扩展名）


def fold_filename(name, max_len=FOLD_MAX_LEN, head=FOLD_HEAD, tail=FOLD_TAIL):
    """v3.0.4：过长文件名折叠成「前段*后段」，返回 (显示名, 是否折叠)。

    规则：
      1. 长度不超过 max_len 的名字原样返回（不折叠、不加「*」）；
      2. 超长时保留开头 head 个字符 +「*」+ 结尾 tail 个字符，总长不超过 max_len；
      3. 结尾段至少覆盖扩展名（tail 不小于扩展名长度），保证「.fits / .tif」等
         格式后缀仍可辨认；
      4. 纯函数、不依赖控件，便于回归验证；折叠后若并不比原名短则仍按原名显示。
    """
    name = str(name or "")
    if len(name) <= max_len:
        return name, False
    ext = os.path.splitext(name)[1]
    tail = max(int(tail), len(ext))
    tail = min(tail, max(1, max_len - 2))
    head = max(1, max_len - tail - 1)
    if head + tail + 1 >= len(name):
        return name, False
    return name[:head] + "*" + name[-tail:], True
