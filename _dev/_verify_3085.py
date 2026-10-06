"""v3.0.87 验证：平铺选中高亮 = 「整格底板提亮」，封面与文字一个字不动。

（本文件前身是 v3.0.85 的「外圈描边」验证；v3.0.85 那版被用户否掉后，同一份用例
改成验新方案：选中只提亮底板，不再描蓝边、不再给文字上色。）

分四层验：
  ① 源码/接口：底板两色常量、强调蓝已删除、绘制顺序（底板在原生内容之下）；
  ② 样式表：格子底色放空、悬停那条一字未动、刻意不写 color；
  ③ 渲染像素：选中前后**封面区域一个被染色/被覆盖的像素都不该有**；文字不出现蓝；
     底板那一圈确实变亮了；
  ④ 布局不动：装/不装自绘器，格子的尺寸提示必须一模一样。

配置目录用临时目录隔离，绝不碰真实项目库。
"""
import inspect
import os
import re
import sys
import tempfile

os.environ["QT_QPA_PLATFORM"] = "offscreen"
os.environ["ASTRO_FILTER_CONFIG_DIR"] = tempfile.mkdtemp(prefix="st3087_")
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)

from PySide6.QtGui import QColor, QIcon, QPixmap
from PySide6.QtWidgets import QApplication, QListWidgetItem, QStyledItemDelegate

app = QApplication.instance() or QApplication(sys.argv)
from qfluentwidgets import Theme, setTheme

setTheme(Theme.DARK)

import project_lib_qt as pl

OK, ALL = 0, 0


def chk(name, cond, got=""):
    global OK, ALL
    ALL += 1
    if cond:
        OK += 1
        print("  [ok] %s" % name)
    else:
        print("  [FAIL] %s   <- %s" % (name, got))


def sample(img, x, y):
    c = img.pixelColor(int(x), int(y))
    return (c.red(), c.green(), c.blue())


def near(a, b, tol=12):
    return all(abs(x - y) <= tol for x, y in zip(a, b))


def bluish(img, x0, y0, x1, y1):
    """区域内明显偏蓝（蓝明显多于红）的像素数。"""
    n = 0
    for y in range(max(0, int(y0)), int(y1)):
        for x in range(max(0, int(x0)), int(x1)):
            c = img.pixelColor(x, y)
            if c.blue() - c.red() > 25:
                n += 1
    return n


ICON_RGB = (192, 96, 48)          # #c06030

print("== 1. 自绘出口 ==")
chk("TileItemDelegate 存在", hasattr(pl, "TileItemDelegate"))
chk("继承自原生绘制器", issubclass(pl.TileItemDelegate, QStyledItemDelegate))
chk("常态文字色写死 #e6e6e6（选中也不变）",
    pl.TILE_TEXT == "#e6e6e6", pl.TILE_TEXT)
chk("**强调蓝 TILE_ACCENT 已删除**（选中不再靠颜色）",
    not hasattr(pl, "TILE_ACCENT"))
chk("底板两色都是 QColor", isinstance(pl.TILE_SEL_FILL, QColor)
    and isinstance(pl.TILE_SEL_EDGE, QColor))
chk("底板填充 = 10% 白（alpha 26）", pl.TILE_SEL_FILL.alpha() == 26,
    pl.TILE_SEL_FILL.alpha())
chk("底板高光边 = 14% 白（alpha 36）", pl.TILE_SEL_EDGE.alpha() == 36,
    pl.TILE_SEL_EDGE.alpha())
D = pl.TileItemDelegate
chk("底板参数齐备（RADIUS / EDGE_W）",
    hasattr(D, "RADIUS") and hasattr(D, "EDGE_W"))
chk("描边粗细 = 1.0px", D.EDGE_W == 1.0, D.EDGE_W)
chk("有 initStyleOption（摘选中标志的落点）",
    "initStyleOption" in D.__dict__)
dsrc = inspect.getsource(D)
chk("摘掉「已选中」标志", "State_Selected" in dsrc and "&= ~" in dsrc)
chk("文字色只有一种（TILE_TEXT），不再按状态分色",
    "TILE_TEXT" in dsrc and "TILE_SEL_FILL" not in dsrc.split("def paint")[0])
psrc = dsrc.split("def paint")[1]
chk("**底板画在原生内容之前**（托着内容，不是盖着内容）",
    psrc.find("drawRoundedRect") < psrc.find("super().paint(painter"),
    (psrc.find("drawRoundedRect"), psrc.find("super().paint(painter")))

src_theme = inspect.getsource(pl.ProjectLibraryPage._apply_tiles_theme)
chk("平铺样式里不再有旧的半透明蓝填充",
    "rgba(96,205,255" not in src_theme)

print("== 2. 页面装配与样式表 ==")
lib = pl.ProjectLibraryPage(None)
ts = lib.tiles
chk("平铺网格已装上自绘器",
    isinstance(ts.itemDelegate(), pl.TileItemDelegate),
    type(ts.itemDelegate()).__name__)
ss = ts.styleSheet()
chk("保留 #tileList（#id 选择器，3015 的判据）", "#tileList" in ss)
chk("**格子底色放空**（否则样式表底色会盖掉自绘底板）",
    "#tileList::item{background-color:transparent;" in ss, ss)
chk("选中底色仍是 transparent", "::item:selected{background-color:transparent;}" in ss)
chk("样式表刻意不写 color（交调色板）",
    re.search(r"(?<![-\w])color:", ss) is None, ss)
chk("悬停样式一字未动（用户口径）",
    "::item:hover{background-color:rgba(255,255,255,0.07);}" in ss, ss)
chk(":selected 只剩一条（无重复设色）", ss.count(":selected") == 1,
    ss.count(":selected"))

print("== 3. 渲染像素：封面不被盖 / 不被染，文字不染色 ==")
ts.resize(420, 420)
ts.blockSignals(True)                       # 隔离：不惊动封面流
ts.clear()
pm_ = QPixmap(150, 200)
pm_.fill(QColor("#c06030"))
it = QListWidgetItem(QIcon(pm_), "M42 Nebula\nTARGET\n12 frames")
ts.addItem(it)
ts.show()
for _ in range(8):
    app.processEvents()

r = ts.visualItemRect(it)
cx = r.center().x()
iy0, iy1 = r.top() + 8, r.top() + 8 + 190          # 图标带（避开上下 padding）
ty0, ty1 = r.top() + 206, r.bottom()               # 文字带（图标下方）
px, py = r.left() + 2, r.center().y()              # 格子左侧留白带 = 底板列
chk("格子几何有效", r.width() > 100 and r.height() > 150, str(r))

ts.clearSelection()
ts.setCurrentRow(-1)
for _ in range(4):
    app.processEvents()
img0 = ts.viewport().grab().toImage()
c0 = sample(img0, cx, r.top() + 108)
plate0 = sample(img0, px, py)
blue_icon0 = bluish(img0, cx - 70, iy0, cx + 70, iy1)
blue_txt0 = bluish(img0, r.left() + 4, ty0, r.right() - 4, ty1)
chk("未选中：封面是原色", near(c0, ICON_RGB), str(c0))
chk("未选中：封面区无任何覆盖", blue_icon0 == 0, blue_icon0)
chk("未选中：项目名不是强调蓝", blue_txt0 == 0, blue_txt0)

ts.setCurrentRow(0)
for _ in range(6):
    app.processEvents()
img1 = ts.viewport().grab().toImage()
c1 = sample(img1, cx, r.top() + 108)
plate1 = sample(img1, px, py)
blue_icon1 = bluish(img1, cx - 70, iy0, cx + 70, iy1)
blue_txt1 = bluish(img1, r.left() + 4, ty0, r.right() - 4, ty1)
chk("**选中后：封面仍是原色（既没铺色也没被染灰）**",
    near(c1, ICON_RGB), "%s vs %s" % (c1, ICON_RGB))
chk("**选中后：封面区一个被污染像素都没有**", blue_icon1 == 0, blue_icon1)
chk("**选中后：项目名 / 摘要不再变蓝**", blue_txt1 == 0, blue_txt1)
chk("**选中后：格子底色被提亮（底板生效）**",
    plate1[0] > plate0[0] + 10 and plate1[1] > plate0[1] + 10,
    "%s -> %s" % (plate0, plate1))
chk("底板提亮是「淡淡一层」，不是刷白",
    plate1[0] - plate0[0] < 60, "%s -> %s" % (plate0, plate1))
chk("底板是中性灰（不偏色）",
    max(plate1) - min(plate1) <= 4, str(plate1))

print("== 4. 布局不动 ==")
h_new = ts.sizeHintForIndex(ts.model().index(0, 0))
ts.setItemDelegate(QStyledItemDelegate(ts))
h_old = ts.sizeHintForIndex(ts.model().index(0, 0))
ts.setItemDelegate(pl.TileItemDelegate(ts))
chk("装/不装自绘器，格子尺寸提示完全一致",
    (h_new.width(), h_new.height()) == (h_old.width(), h_old.height()),
    "%s vs %s" % (h_new, h_old))

print("\n==== 3087 汇总：%d/%d 通过 ====" % (OK, ALL))
sys.stdout.flush()
