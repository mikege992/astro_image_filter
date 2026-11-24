# -*- coding: utf-8 -*-
"""一致性护栏（v3.0.67 新增，v3.0.68 扩项）：防止「同一个东西出现两种做法」再次发生。

背景：用户实测「项目页滚动条样式和筛选页/堆栈页不一样」——根因是项目详情页
用 Qt 原生 QScrollArea，另两页用 Fluent ScrollArea。这类问题的防法不是「小心」，
而是**静态把关**：把「只许有一个做法」的东西列成清单，每次改完自动检查，
一旦源代码里又冒出被禁写法就报红。

v3.0.68 扩项：用户又发现「项目库平铺视图的滚动条还是系统粗条」——滚动框统一了，
但 QListWidget / QTreeWidget 这类**自带滚动条的视图**不归滚动框管，漏了。补上 L 组。

本脚本扫 3 个 GUI 源文件（project_lib_qt（包）/ astro_gui（包） /
stack_page_qt.py），检查下列「唯一入口」约定：

  S 滚动框  : 禁止直接 QScrollArea(...) / ScrollArea(...)；须走 qt_ui_kit.make_scroll_area
  D 弹窗    : 禁止直接 MessageBox(...)；须走 qt_ui_kit.ask/warn/err/info
  W 滚轮    : 禁止再自带 WheelRelay 类 / install_wheel_relay 定义
  L 视图    : 建了原生 QListWidget / QTreeWidget / QTableWidget 就必须调
              qt_ui_kit.install_fluent_scrollbars（否则滚动条是系统粗条）

白名单：qt_ui_kit.py 自身是实现处，不参与；出现次数为注解/字符串的不算（按
AST 只认真正的 Call 节点与 ClassDef/FunctionDef 定义）。
用法：python _selftest_3067_consistency.py
"""
import ast
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# v3.0.76：加入 settings_page_qt.py（新增的全局设置页）——它是第四个界面模块，
# 同一套「唯一入口」约定照样管它。
# 巨石模块拆分后，`project_lib_qt` 已是**包**：下面的读取器兼容「单文件 / 包目录」，
# 包时把包内各 .py 一起扫（等价于拆分前的那一个文件）。
import _srcio  # noqa: E402  （在 ROOT 下，紧随 sys.path.insert）
TARGETS = ["project_lib_qt", "astro_gui", "stack_page_qt",
           "settings_page_qt.py"]

R = []


def ck(cond, msg):
    R.append((bool(cond), msg))


def banned_calls(fn):
    """→ [(行号, 被调名字)]，只认真正的函数调用（注解里的不算）。"""
    hits = []
    for path in _srcio.source_files(fn):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in ast.walk(tree):
            if isinstance(node, ast.Call):
                f_ = node.func
                name = None
                if isinstance(f_, ast.Name):
                    name = f_.id
                elif isinstance(f_, ast.Attribute):
                    name = f_.attr
                if name:
                    hits.append((node.lineno, name))
    return hits


def banned_defs(fn):
    """→ [(行号, 定义名)]，类/函数定义。"""
    hits = []
    for path in _srcio.source_files(fn):
        with open(path, encoding="utf-8") as f:
            tree = ast.parse(f.read())
        for node in tree.body:
            if isinstance(node, (ast.ClassDef, ast.FunctionDef)):
                hits.append((node.lineno, node.name))
            elif isinstance(node, ast.ClassDef):
                for sub in node.body:
                    if isinstance(sub, (ast.FunctionDef, ast.ClassDef)):
                        hits.append((sub.lineno, sub.name))
    return hits


print("== S 滚动框：只许走统一入口 ==")
for fn in TARGETS:
    bad = [(ln, n) for ln, n in banned_calls(fn) if n in ("QScrollArea", "ScrollArea")]
    ck(not bad, "%s 无直接构造滚动框（%s）"
       % (fn, bad if bad else "干净"))
    okcall = any(n == "make_scroll_area" for _ln, n in banned_calls(fn))
    if fn == "project_lib_qt":
        ck(okcall, "%s 有 make_scroll_area 调用点（旧 QScrollArea 已换）" % fn)

print("== D 弹窗：只许走统一入口 ==")
for fn in TARGETS:
    bad = [(ln, n) for ln, n in banned_calls(fn) if n == "MessageBox"]
    ck(not bad, "%s 无直接构造 MessageBox（%s）" % (fn, bad if bad else "干净"))

print("== W 滚轮：只许有一处实现 ==")
for fn in TARGETS:
    bad = [(ln, n) for ln, n in banned_defs(fn)
           if n in ("WheelRelay", "_WheelRelay", "install_wheel_relay")]
    ck(not bad, "%s 无重复滚轮实现（%s）" % (fn, bad if bad else "干净"))

print("== L 列表/树视图：原生视图必须换 Fluent 滚动条 ==")
NATIVE_VIEWS = ("QListWidget", "QTreeWidget", "QTableWidget")
for fn in TARGETS:
    calls = banned_calls(fn)
    made = [n for _ln, n in calls if n in NATIVE_VIEWS]
    fixed = any(n == "install_fluent_scrollbars" for _ln, n in calls)
    if made:
        ck(fixed, "%s 建了原生视图 %s 且已调 install_fluent_scrollbars"
           % (fn, made))
    else:
        ck(True, "%s 无原生列表/树视图（不需换）" % fn)

print("== E 唯一入口本身可用 ==")
import qt_ui_kit as K
ck(hasattr(K, "make_scroll_area"), "qt_ui_kit.make_scroll_area 存在")
from PySide6.QtWidgets import QApplication, QListWidget
from qfluentwidgets import ScrollArea as FSC
app = QApplication.instance() or QApplication(sys.argv)
sa = K.make_scroll_area()
ck(isinstance(sa, FSC), "make_scroll_area 返回 Fluent ScrollArea（%s）"
   % type(sa).__name__)
ck(sa.widgetResizable() is True, "make_scroll_area 默认 widgetResizable")
ck(sa.horizontalScrollBarPolicy().name == "ScrollBarAlwaysOff",
   "make_scroll_area 默认关横向条（%s）" % sa.horizontalScrollBarPolicy().name)

ck(hasattr(K, "install_fluent_scrollbars"), "qt_ui_kit.install_fluent_scrollbars 存在")
_lw = QListWidget()
_bars = K.install_fluent_scrollbars(_lw)
ck(len(_bars) == 2 and all(type(b).__name__ == "SmoothScrollBar" for b in _bars),
   "install_fluent_scrollbars 装上横竖两根 Fluent 细条（%s）"
   % [type(b).__name__ for b in _bars])
ck(_lw.verticalScrollBarPolicy().name == "ScrollBarAlwaysOff",
   "装完后原生竖直条已隐藏（%s）" % _lw.verticalScrollBarPolicy().name)
# v3.1.56：横向也一起换 —— 只换竖直会留一根带箭头的系统粗条，和细条摆在一起不统一
ck(_lw.horizontalScrollBarPolicy().name == "ScrollBarAlwaysOff",
   "装完后原生横向条也隐藏（%s）" % _lw.horizontalScrollBarPolicy().name)
_lw2 = QListWidget()
_bars2 = K.install_fluent_scrollbars(_lw2, horizontal=False)
ck(len(_bars2) == 1 and _lw2.horizontalScrollBarPolicy().name == "ScrollBarAsNeeded",
   "horizontal=False 时仍只换竖直（%s）" % _lw2.horizontalScrollBarPolicy().name)

ok = all(c for c, _ in R)
for c, m in R:
    print(("  ok   " if c else "  FAIL ") + m)
print("一致性护栏：%d/%d" % (sum(1 for c, _ in R if c), len(R)))
sys.stdout.flush()
os._exit(0 if ok else 1)
