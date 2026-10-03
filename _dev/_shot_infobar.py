# -*- coding: utf-8 -*-
"""_shot_infobar.py —— v3.0.50 库首页信息行离屏渲染取证。

构造 3 个假项目（一个已堆栈且有新素材、两个未堆栈），渲染 ProjectLibraryPage
并抓取整页，用来肉眼确认：
  1. 信息行开头 = 项目名称 + 自动判断的天体分类；
  2. 「已堆栈 / 未堆栈」「素材累计时间 / 堆栈累计时间」「有新素材 N 帧」；
  3. 底部 GPU 状态条确实整条消失。

离屏运行：QT_QPA_PLATFORM=offscreen。
"""
import os as _os, sys as _sys
_sys.path.insert(0, _os.path.dirname(_os.path.dirname(_os.path.abspath(__file__))))  # noqa: E402
import os
import sys
import tempfile

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")

from PySide6.QtWidgets import QApplication, QWidget, QVBoxLayout   # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import project_lib_qt as pl   # noqa: E402
import project_model as pm    # noqa: E402

tmp = tempfile.mkdtemp(prefix="infobar_")


def mk(name, n_frames, exp, stacked=None, filters=("LP",)):
    """造一个项目；stacked=None 表示没堆栈过，否则为已堆栈的帧数。"""
    out = os.path.join(tmp, name.replace(" ", "_"))
    os.makedirs(out, exist_ok=True)
    paths = [os.path.join(out, "light_%03d.fits" % i) for i in range(n_frames)]
    p = pm.default_project(name)
    p["output"]["dir"] = out
    p["gear"]["telescope"] = "Seestar S50"
    p["modified"] = "2026-10-02 22:40"
    p["sessions"] = [{
        "id": "s1", "kind": "light", "filter": filters[0], "exposure": exp,
        "count": n_frames, "date": "2026-10-02", "dir": out, "note": "",
        "frames": [{"path": q, "name": os.path.basename(q), "kind": "light",
                    "filter": filters[0], "exposure": exp, "date": "2026-10-02"}
                   for q in paths],
    }]
    if stacked is not None:
        pm.save_stack_result(p, paths[:stacked],
                             [os.path.join(out, "%s_LP.fits" % name)])
    return p


projects = [
    mk("M42", 30, 10.0, stacked=28),          # 已堆栈 + 有新素材 2 帧
    mk("M31", 12, 20.0),                      # 未堆栈
    mk("我的自定义目标", 8, 15.0),              # 未堆栈 + 分类查不到 → 未分类
]

app = QApplication.instance() or QApplication([])
host = QWidget()
lay = QVBoxLayout(host)
lay.setContentsMargins(0, 0, 0, 0)
page = pl.ProjectLibraryPage(host)
lay.addWidget(page)
host.resize(1400, 820)
page.projects = projects
page.flow.set_projects(projects)
page.flow.set_current_index(0, animate=False)
page._update_info()
host.show()
for _ in range(40):
    app.processEvents()

print("信息行（当前项 M42）：")
print("   ", page.info_lb.text())
print("GPU 卡片可见：", page.gpu_card.isVisible())

img = page.grab()
out_png = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                       "_shot_infobar.png")
img.save(out_png)
print("已保存：", out_png, img.width(), "x", img.height())
