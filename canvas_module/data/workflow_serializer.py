# -*- coding: utf-8 -*-
"""画布模块 · 工作流模板存盘 / 读盘（json）。

职责（只做一件事）
------------------
把「画布上这一套流程」变成一个可复用的**模板**：存盘时收下节点、连线、
各节点的参数值；读盘时在画布上原样铺出来。本文件不碰任何界面——
「按钮放哪、弹什么框」由 `ui/toolbox_panel.py` / `main.py` 决定。

为什么早先就规划了它、却一直没写
--------------------------------
`data/__init__.py` 的阶段七清单里列着 `workflow_serializer.py`，当时的用途是
「把画布状态存下来供引擎复现」。真正到用户要用的时候（v0.9.39）才发现
**引擎根本不需要它**：`WorkflowEngine` 是直接从 Qt 场景现建图的
（`Graph.from_scene()`），节点参数也是当场从节点对象上读的。所以这个文件的
定位收窄成一件纯粹的事——**给人用的模板库**，与引擎执行路径完全无关。

存什么、不存什么
----------------
存：节点类型、坐标、参数值、折叠态、用户拖宽过的宽度、连线的四元组
    （上游序号, 上游第几个输出口, 下游序号, 下游第几个输入口）。

**不存素材路径**（用户 2026-10-25 定）：所有 `ptype="file"` 的参数一律剔除。
理由是实践出来的——模板是跨天复用的，`D:/NGC7000/2026-10-20/` 这种路径
下次基本已经变了，存下来只会误导（节点上留着一个指向不存在文件的灰字，
比空框更难发现）。剔除后加载节点是空的，用户每次自己指，最不容易错。

为什么不存 key 而存序号
-----------------------
`Graph.from_scene()` 给节点起的 key 是 `类型@序号`，**运行时才生成**、
删一个节点就整体挪位，存下来没有任何意义。模板里用「节点在列表里的下标」
互相引用，读盘时按下标重建映射，稳定且与画布上发生过什么无关。

节点类型查不到怎么办
--------------------
跳过它、记下来，**不让整个模板加载失败**。模板比代码活得久：用户存了一个
含「星点去除」的模板，而那个节点还没实现（或将来被改名/下线），加载时应当
把能铺的都铺出来、把铺不出来的列个名单告诉用户，而不是整个模板打不开。

目录与命名
----------
放在配置目录下的 `workflow_templates/`，一个模板一个 json。**文件名只当定位器**，
真正的显示名存在 json 的 `name` 字段里——这样即使文件名因字符集问题被改写得
认不出来，列表里显示的依然是用户起的名。重命名会同时改文件和 json 里的名字。

与其它文件的关系
----------------
- 目录口径复用 `thumbnail_cache.config_dir()`（**不另写一份**）；
- 节点规格查询走 `nodes/node_registry.py::spec_for()`（注册表是唯一账本）；
- 界面在 `ui/toolbox_panel.py`，页面接线在 `main.py::CanvasPage`；
- 本文件**不 import Qt**（Qt 相关导入全部惰性放在函数内），与
  `thumbnail_cache.py` 同一纪律——`canvas_module.data` 可在无 QApplication
  环境下导入，自检脚本依赖这点。
"""

import io
import json
import os
import re
import time

from .thumbnail_cache import config_dir

# 存盘格式版本。**改结构就要 +1**，并在 `_load_template_data()` 里写明
# 旧版本怎么兼容——老模板打不开比报错更糟。
FORMAT_VERSION = 1

# 配置目录下的子目录名
TEMPLATES_DIRNAME = "workflow_templates"
# 模板文件扩展名（小写；比较时统一 tolower）
TEMPLATE_EXT = ".json"

# 套用模板时与画布上已有内容保持的间距（场景单位）。
# 取 96 的理由：比一个节点身位（约 220）的一半大，又远小于一屏，
# 视觉上"明显是两块"但不需要拖很远才能看见。
APPLY_GAP = 96.0

# 文件名里不许出现的字符（Windows 保留字符 + 路径分隔符 + 控制字符）
_BAD_NAME_CHARS = re.compile(r'[\\/:*?"<>|\x00-\x1f]')
# 名字最长多长（超了截断；Windows 路径上限 255，留足余量）
_NAME_MAX = 60


# --------------------------------------------------------------------------- #
# 目录
# --------------------------------------------------------------------------- #
def templates_dir():
    """模板目录路径（**不创建**，只给路径）。

    口径与 `thumbnail_cache.config_dir()` 完全一致：环境变量
    `ASTRO_FILTER_CONFIG_DIR` 优先，否则平台标准配置位置。直接 import 复用，
    不在这里再实现一份——两处逻辑对不上是最难查的一类问题。
    """
    return os.path.join(config_dir(), TEMPLATES_DIRNAME)


def _ensure_dir():
    """建模板目录（已存在则什么都不做）。返回 (目录, 错误串)。"""
    d = templates_dir()
    try:
        os.makedirs(d, exist_ok=True)
    except OSError as e:
        return d, "建不了模板目录：%s" % e
    return d, ""


def _safe_name(name):
    """把用户起的名字变成一个安全的文件名主干（不含扩展名）。

    **只用于定位文件**，显示名始终以 json 里的 `name` 字段为准。
    中文照原样留下（Windows 文件名支持，且用户看得懂）；只替换掉
    路径分隔符、保留字符和控制字符，并限制长度。名字洗完是空的
    （比如用户只打了一串空格）就退到「未命名模板」。
    """
    s = _BAD_NAME_CHARS.sub("_", str(name or "")).strip().strip(".")
    s = s[:_NAME_MAX].strip()
    return s or "未命名模板"


# --------------------------------------------------------------------------- #
# 场景 → 可存盘的数据
# --------------------------------------------------------------------------- #
def _node_items(scene):
    """场景里的全部节点，按 (y, x) 排序（与 `Graph.from_scene` 同一口径）。

    为什么不能直接用 `scene.items()`：那个顺序与 z 值有关，节点一多就会飘，
    存一次的模板和另一次存的节点顺序可能不同，连线四元组里的下标就对不上了。
    """
    from ..graphics.node_item import NodeItem
    items = [it for it in scene.items() if isinstance(it, NodeItem)]
    items.sort(key=lambda n: (round(n.pos().y(), 1), round(n.pos().x(), 1)))
    return items


def _connection_items(scene):
    """场景里的全部连线（顺序无所谓，只用来遍历）。"""
    from ..graphics.connection_item import ConnectionItem
    return [it for it in scene.items() if isinstance(it, ConnectionItem)]


def _jsonable(val):
    """把一个参数值转成肯定能写进 json 的东西。

    正常参数（数值 / 布尔 / 文本 / curve 的 JSON 文本）原样过；
    真出了个怪东西（比如某个节点塞了个元组进去）就退成字符串——
    **存盘不许因为一个参数把整个模板搞失败**。
    """
    if val is None or isinstance(val, (bool, int, float, str)):
        return val
    if isinstance(val, (list, tuple)):
        return [_jsonable(v) for v in val]
    if isinstance(val, dict):
        return {str(k): _jsonable(v) for k, v in val.items()}
    return str(val)


def _dump_params(node):
    """节点的参数值 → 可存盘字典。

    **`ptype="file"` 的参数一律不存**（用户定：模板不记素材路径）。
    存下来的路径下次基本已经变了，只会误导；空框让用户每次自己指最稳。
    """
    out = {}
    try:
        specs = {}
        for s in node.param_specs() or []:
            specs[getattr(s, "name", "")] = s
    except Exception:                                       # noqa: BLE001
        specs = {}
    try:
        values = node.params() or {}
    except Exception:                                       # noqa: BLE001
        values = {}
    for name, val in values.items():
        sp = specs.get(name)
        if sp is not None and str(getattr(sp, "ptype", "")) == "file":
            continue
        out[str(name)] = _jsonable(val)
    return out


def dump_graph(scene):
    """把场景收成一份可存盘的 dict（不含 name / note，那两项由界面给）。

    Returns:
        {"version": 1, "nodes": [...], "edges": [[上,上口,下,下口], ...]}
    """
    nodes = _node_items(scene)
    index = {}
    recs = []
    for i, nd in enumerate(nodes):
        index[id(nd)] = i
        try:
            x, y = float(nd.pos().x()), float(nd.pos().y())
        except (TypeError, ValueError):
            x = y = 0.0
        rec = {
            "type": str(getattr(nd, "node_type", "") or ""),
            # 标题只用于「这个节点没铺成」时的报错名单，加载时不看它
            # （显示名永远以注册表为准，否则改个标题就能让模板变样）。
            "title": str(getattr(nd, "node_name", "") or ""),
            "x": round(x, 2),
            "y": round(y, 2),
            "params": _dump_params(nd),
        }
        # 折叠态与拖宽过的宽度：都是"用户调好的样子的一部分"，一起存。
        # 宽度只在真被改过时才存（默认宽度各节点自己算，存了反而会在
        # 节点默认宽度日后变化时把旧值硬按回来）。
        try:
            rec["collapsed"] = bool(nd.is_collapsed())
        except Exception:                                   # noqa: BLE001
            pass
        try:
            w = float(nd.node_width())
            if w > 0:
                rec["width"] = round(w, 2)
        except (TypeError, ValueError):
            pass
        recs.append(rec)

    edges = []
    for it in _connection_items(scene):
        src = getattr(it, "src_port", None)
        dst = getattr(it, "dst_port", None)
        up = src.parentItem() if src is not None else None
        dn = dst.parentItem() if dst is not None else None
        if up is None or dn is None:
            continue
        ui = index.get(id(up))
        di = index.get(id(dn))
        if ui is None or di is None or ui == di:
            continue
        try:
            op = int(getattr(src, "index", 0))
            ip = int(getattr(dst, "index", 0))
        except (TypeError, ValueError):
            op = ip = 0
        edges.append([ui, op, di, ip])

    return {"version": FORMAT_VERSION, "nodes": recs, "edges": edges}


# --------------------------------------------------------------------------- #
# 存盘
# --------------------------------------------------------------------------- #
def find_template_by_name(name):
    """按**显示名**找一个模板；没有返回 None。

    为什么按 json 里的 `name` 而不是文件名：列表给用户看的就是 `name`，
    重名判断必须和用户看到的那一列一致。按文件名判会出现「列表里明明两条
    dd，程序却说没有重名」（名字被洗成文件名后可能与原字对不上）。

    ⚠️ 只认**完全一致**（去掉首尾空白后）：`dd` 与 `DD` 算两个名字，
    因为列表里它们也是两行不同的字，用户分得清。
    """
    nm = str(name or "").strip()
    if not nm:
        return None
    for info in list_templates():
        if str(info.get("name") or "").strip() == nm:
            return info
    return None


def save_template(scene, name, note="", replace_path=None):
    """把当前画布存成模板。

    Args:
        scene: 画布场景。
        name: 模板名（显示名，写进 json；文件名由它洗出来）。
        note: 可选的一句备注（比如「窄带 HOO 常用」）。
        replace_path: 要覆盖的那个模板文件路径 —— **界面问过用户、用户点了
            「覆盖」**才传。传了就原地重写这一个文件（文件名不变），
            json 里的 name / note / saved_at 一并更新。

    Returns:
        (模板文件路径, 错误串)。成功时错误串为空串；失败时路径为 None。

    重名规则（v0.9.45 用户拍板「问我要不要覆盖」）
    ------------------------------------------------
    没传 `replace_path` 却又**已有同名模板** → 直接返回错误，让界面去问。
    v0.9.44 及以前是「自动加序号、另存一份」：文件名变成 `dd_2.json`，
    但 json 里的 `name` 还是 `dd` → 列表里出现两条一模一样的 `dd`，
    用户根本分不清哪条是刚存的（2026-10-28 用户截图报的正是这个）。
    静默并存比覆盖更危险：覆盖至少用户点过确认，并存是"看起来成功了"。
    """
    nodes = _node_items(scene)
    if not nodes:
        return None, "画布上还没有节点，没什么可存成模板的"
    nm = str(name or "").strip()
    if not nm:
        return None, "给模板起个名字吧"

    d, err = _ensure_dir()
    if err:
        return None, err

    data = dump_graph(scene)
    data["name"] = nm
    data["note"] = str(note or "").strip()
    data["saved_at"] = time.strftime("%Y-%m-%d %H:%M:%S")

    if replace_path:
        rp = os.path.abspath(str(replace_path))
        # 只许覆盖**模板目录里**已有的文件：别让界面传进来的路径
        # 把 json 写到别的什么地方去（素材目录在本层一根手指都不许动）。
        if (os.path.normcase(os.path.dirname(rp))
                != os.path.normcase(os.path.abspath(d))
                or not os.path.isfile(rp)):
            return None, "这个模板已经不见了，刷新列表再存一次吧"
        path = rp
    else:
        if find_template_by_name(nm) is not None:
            return None, "已经有叫「%s」的模板了" % nm
        stem = _safe_name(nm)
        path = os.path.join(d, stem + TEMPLATE_EXT)
        # 文件名仍可能撞车（两个不同的名字洗出同一个文件名，比如 "a/b" 与
        # "a:b" 都变成 "a_b"）—— 这种时候加序号，但那是**名字不同**的并存，
        # 列表里看得出差別，不会像同名的两条。
        n = 2
        while os.path.exists(path):
            path = os.path.join(d, "%s_%d%s" % (stem, n, TEMPLATE_EXT))
            n += 1

    return _write_json(path, data)


def _write_json(path, data):
    """原子写 json（先 .tmp 再 os.replace，断电不会留半截文件）。"""
    tmp = path + ".tmp"
    try:
        with io.open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=1, default=str)
        os.replace(tmp, path)
    except OSError as e:
        try:
            if os.path.exists(tmp):
                os.remove(tmp)
        except OSError:
            pass
        return None, "写不进去：%s" % e
    return path, ""


# --------------------------------------------------------------------------- #
# 读盘
# --------------------------------------------------------------------------- #
def _read_json(path):
    """读一个模板文件；读不到或格式不对返回 None（不抛）。"""
    try:
        with io.open(path, "r", encoding="utf-8") as f:
            data = json.load(f)
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) else None


def load_template(path):
    """读一个模板文件，返回原始 dict（读不到返回 None）。"""
    if not path:
        return None
    return _read_json(path)


def list_templates():
    """列出全部模板，**新的在前**。

    Returns:
        [{"path","name","note","nodes","edges","saved_at","mtime"}, ...]
        读不出来 / 格式不对的文件直接跳过（不占一行、不报错）。
    """
    d = templates_dir()
    try:
        names = os.listdir(d)
    except OSError:
        return []
    out = []
    for fn in names:
        if not fn.lower().endswith(TEMPLATE_EXT):
            continue
        p = os.path.join(d, fn)
        if not os.path.isfile(p):
            continue
        info = _read_meta(p)
        if info is not None:
            out.append(info)
    out.sort(key=lambda r: (r.get("mtime") or 0.0, r.get("name") or ""))
    out.reverse()
    return out


def _read_meta(path):
    """读一个模板的摘要信息（给列表用）。读不出来返回 None。"""
    data = _read_json(path)
    if data is None:
        return None
    nodes = data.get("nodes")
    edges = data.get("edges")
    try:
        mt = os.path.getmtime(path)
    except OSError:
        mt = 0.0
    fallback = os.path.splitext(os.path.basename(path))[0]
    return {
        "path": path,
        # 显示名优先取 json 里的 name——文件名可能被字符集改写得好认不出来
        "name": str(data.get("name") or fallback),
        "note": str(data.get("note") or ""),
        "nodes": len(nodes) if isinstance(nodes, list) else 0,
        "edges": len(edges) if isinstance(edges, list) else 0,
        "saved_at": str(data.get("saved_at") or ""),
        "mtime": mt,
    }


def delete_template(path):
    """删掉一个模板文件。返回 (成没成, 错误串)。

    删的是**程序自己产的 json**（不是用户素材），按 `data/__init__.py`
    的约定可以直接 `os.remove`；用户的原始素材在本层任何路径下都不会被碰。
    """
    if not path or not os.path.isfile(path):
        return False, "这个模板已经不见了"
    try:
        os.remove(path)
    except OSError as e:
        return False, "删不掉：%s" % e
    return True, ""


def rename_template(path, new_name):
    """重命名模板：**文件与 json 里的 name 一起改**。

    为什么不只改显示名：文件名只当定位器，但用户如果在资源管理器里翻
    `workflow_templates/`，看到的还是旧名字——两处对不上更烦。

    Returns:
        (新路径, 错误串)。失败时新路径为 None。
    """
    nm = str(new_name or "").strip()
    if not nm:
        return None, "名字不能为空"
    if not path or not os.path.isfile(path):
        return None, "这个模板已经不见了"
    data = _read_json(path)
    if data is None:
        return None, "读不到这个模板，改不了名"

    d, err = _ensure_dir()
    if err:
        return None, err

    # 撞名规则与 `save_template` 同一口径（v0.9.45）：**不许造出两条同名模板**。
    # 列表只显示名字，两条一样的名字用户分不清哪条是哪条 —— 那正是
    # 2026-10-28 报的问题；改名又撞出两条，等于把洞从"存"挪到"改"。
    # 「改成自己当前的名字」不算撞（等于没改），放行。
    other = find_template_by_name(nm)
    if other is not None and (
            os.path.normcase(os.path.abspath(str(other.get("path"))))
            != os.path.normcase(os.path.abspath(str(path)))):
        return None, "已经有叫「%s」的模板了，换个名字吧" % nm

    stem = _safe_name(nm)
    newpath = os.path.join(d, stem + TEMPLATE_EXT)
    n = 2
    same = (os.path.abspath(newpath) == os.path.abspath(path))
    while os.path.exists(newpath) and not same:
        newpath = os.path.join(d, "%s_%d%s" % (stem, n, TEMPLATE_EXT))
        n += 1

    data["name"] = nm
    ok, werr = _write_json(newpath, data)
    if not ok:
        return None, werr
    # 名字没变（洗出来还是同一个文件）就不用删旧的；否则删掉旧文件，
    # 否则目录里会留下一个改了名就再也列不出来的僵尸 json。
    if not same:
        try:
            os.remove(path)
        except OSError:
            pass
    return newpath, ""


# --------------------------------------------------------------------------- #
# 套用
# --------------------------------------------------------------------------- #
def _spawn_record(scene, rec):
    """按存盘记录造一个节点；类型查不到返回 None（不抛）。

    查不到分两种：① 这个节点还没实现 / 已下线；② 文件被人手工改坏了。
    两种都按「跳过并记账」处理——见模块开头「节点类型查不到怎么办」。
    """
    from PySide6.QtCore import QPointF
    from ..nodes import node_registry as reg

    if not isinstance(rec, dict):
        return None
    ntype = str(rec.get("type") or "")
    spec = reg.spec_for(ntype)
    if spec is None or getattr(spec, "placeholder", False):
        return None

    try:
        x = float(rec.get("x", 0.0) or 0.0)
        y = float(rec.get("y", 0.0) or 0.0)
    except (TypeError, ValueError):
        x = y = 0.0

    nd = scene.spawn_node(spec, QPointF(x, y), select=False)
    if nd is None:
        return None

    # 参数：先填值、后折叠。顺序不能反——折叠会把参数控件销毁，
    # 虽然 `set_param` 对"控件不在"也照样写内部值，但先折叠再填值
    # 会让「展开后看到的是旧值」这种 bug 有机会发生。
    params = rec.get("params")
    if isinstance(params, dict):
        for name, val in params.items():
            try:
                nd.set_param(str(name), val)
            except Exception:                               # noqa: BLE001
                pass
    try:
        if bool(rec.get("collapsed")):
            nd.set_collapsed(True)
    except Exception:                                       # noqa: BLE001
        pass
    try:
        w = float(rec.get("width", 0) or 0)
        if w > 0 and abs(w - nd.node_width()) > 0.5:
            nd.set_node_width(w)
    except (TypeError, ValueError):
        pass
    return nd


def _node_rect(node):
    """节点在场景坐标里实际占的矩形。"""
    try:
        return node.boundingRect().translated(node.pos())
    except Exception:                                       # noqa: BLE001
        from PySide6.QtCore import QRectF
        return QRectF()


def _union_rect(nodes, ignore=()):
    """一批节点的包围盒（空的返回 null 矩形）。"""
    from PySide6.QtCore import QRectF
    box = QRectF()
    for nd in nodes:
        if id(nd) in ignore:
            continue
        box = box.united(_node_rect(nd))
    return box


def _content_rect(scene, ignore=()):
    """画布上**已有**节点的包围盒（排除 ignore 里的，通常是刚铺进来的模板节点）。"""
    return _union_rect(_node_items(scene), ignore)


def _hits_nodes(scene, rect, ignore=()):
    """这个矩形有没有压住已有节点（余量与 `CanvasScene._occupied` 同一口径：8px）。"""
    if rect.isNull() or rect.isEmpty():
        return False
    padded = rect.adjusted(-8.0, -8.0, 8.0, 8.0)
    for nd in _node_items(scene):
        if id(nd) in ignore:
            continue
        if _node_rect(nd).intersects(padded):
            return True
    return False


def _free_anchor(scene, box, ignore=()):
    """整块模板的**左上角**该落在哪。

    画布是空的 → 居中到原点（配合 `center_on_origin`，一加载就看见）。
    画布有东西 → 依次试「原有内容右边」「原有内容下面」「右下」，
    取第一个不压住的；都压住（画布挤爆了）就用第一个候选，硬摆下去
    也比点了没反应强。
    """
    from PySide6.QtCore import QPointF, QRectF, QSizeF

    w, h = float(box.width()), float(box.height())
    content = _content_rect(scene, ignore)
    if content.isNull() or w <= 0 or h <= 0:
        return QPointF(-w / 2.0, -h / 2.0)

    cands = (QPointF(content.right() + APPLY_GAP, content.top()),
             QPointF(content.left(), content.bottom() + APPLY_GAP),
             QPointF(content.right() + APPLY_GAP, content.bottom() + APPLY_GAP))
    for c in cands:
        if not _hits_nodes(scene, QRectF(c, QSizeF(w, h)), ignore):
            return c
    return cands[0]


def apply_template(scene, data):
    """把模板铺到画布上（**追加，不清空已有内容**——用户定的口径）。

    Args:
        scene: 画布场景。
        data: `load_template()` 读出来的 dict。

    Returns:
        {"added": 铺成的节点数, "edges": 连上的线数,
         "skipped": [没铺成的节点标题, ...], "error": 致命错误串（无则空串）}
        `skipped` 非空不等于失败——能铺的都铺了，只是有一两个节点类型查不到。
    """
    res = {"added": 0, "edges": 0, "skipped": [], "error": "", "rect": None}
    if not isinstance(data, dict):
        res["error"] = "模板文件格式不对"
        return res
    recs = data.get("nodes")
    if not isinstance(recs, list) or not recs:
        res["error"] = "这个模板里没有节点"
        return res

    # 1) 先按存盘坐标把节点造出来（查不到类型的跳过并记账）。
    #    此时它们可能压在用户已有节点上——没关系，第 2 步整块挪走。
    by_rec = {}
    for i, rec in enumerate(recs):
        nd = _spawn_record(scene, rec)
        by_rec[i] = nd
        if nd is None:
            title = ""
            if isinstance(rec, dict):
                title = str(rec.get("title") or rec.get("type") or "?")
            res["skipped"].append(title or "?")

    made = [nd for nd in by_rec.values() if nd is not None]
    if not made:
        res["error"] = "这个模板里的节点都用不上（类型都查不到）"
        return res

    # 2) 整块挪到不压住现有内容的位置（模板内部的相对摆布原样保留）。
    box = _union_rect(made)
    if box.isNull():
        res["error"] = "模板节点尺寸算不出来，铺好了但位置可能叠在一起"
        return res
    anchor = _free_anchor(scene, box, ignore=set(id(n) for n in made))
    dx = float(anchor.x()) - float(box.left())
    dy = float(anchor.y()) - float(box.top())
    if abs(dx) > 1e-6 or abs(dy) > 1e-6:
        for nd in made:
            nd.setPos(nd.pos().x() + dx, nd.pos().y() + dy)
    # 新铺进来的这块的最终包围盒——页面靠它把视角挪过来（保持缩放不跳）
    res["rect"] = box.translated(dx, dy)

    # 3) 连线。四元组里的下标指的是**存盘列表的下标**，不是铺成的下标，
    #    所以必须经过 by_rec 转一手；两头有一个没铺成，这根线就跳过。
    for e in data.get("edges") or []:
        if not isinstance(e, (list, tuple)) or len(e) < 4:
            continue
        try:
            ui, op, di, ip = (int(e[0]), int(e[1]), int(e[2]), int(e[3]))
        except (TypeError, ValueError):
            continue
        up, dn = by_rec.get(ui), by_rec.get(di)
        if up is None or dn is None or up is dn:
            continue
        try:
            sport = up.outputs[op]
            dport = dn.inputs[ip]
        except (IndexError, TypeError):
            continue
        if sport is None or dport is None:
            continue
        if scene.add_connection(sport, dport) is not None:
            res["edges"] += 1

    scene.refresh_connections()
    res["added"] = len(made)
    return res
