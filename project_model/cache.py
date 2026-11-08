# -*- coding: utf-8 -*-
"""project_model.cache —— 扫描结果缓存（按素材目录签名复用）。

（自原单文件 `project_model.py` 拆分而来；对外接口由包 `__init__` 统一再导出。）
"""
import hashlib
import json
import os
import time

from . import jsonfile
from .paths import process_dir_of
from .stackresult import _frame_key

SCREEN_CACHE_NAME = "screen_cache.json"
SCREEN_CACHE_VERSION = 1

# v3.1.109：漂移图「拼接模式」的手动偏移（每片挪了多少，单位度）。
# 为什么不进 projects.json：偏移是**随拖随存**的，而 projects.json 全文几 MB、
# 只在离开详情页时才问保存；手拼数据必须崩了不丢，所以学 screen_cache 落
# 过程文件目录的小 JSON（先 .tmp 再 os.replace）。
MOSAIC_MANUAL_NAME = "mosaic_manual.json"
MOSAIC_MANUAL_VERSION = 1

# v3.1.166：漂移图「贴图 / 线框」开关按**项目**各记一份（用户：「成品预览贴图
# 模式不应该跟着分组走的吗」）。为什么不进 projects.json：项目库全文几 MB、
# 只在离开详情页时才问保存，点一下开关必须立刻记住；所以跟手拼偏移一样落
# 过程目录的小 JSON，先 .tmp 再 os.replace。文件里只放少量布尔，将来拼接
# 开关也要按项目记时可直接加键，不必另起一个文件。
GROUPMAP_UI_NAME = "groupmap_ui.json"
GROUPMAP_UI_VERSION = 1


def groupmap_ui_path(proj):
    """项目界面状态文件路径 = {过程文件目录}/groupmap_ui.json。

    无过程目录返回 ""（与 `mosaic_manual_path` 同一口径）。
    """
    d = process_dir_of(proj)
    return os.path.join(d, GROUPMAP_UI_NAME) if d else ""


def load_groupmap_ui(proj):
    """读这个项目的界面状态 → dict；没有 / 坏 / 版本不符都返回 `{}`。

    返回的是**干净的一层 dict**（不带 version / saved），调用方直接按名字取值；
    缺的键由调用方自己给默认值，别在这里补 —— 否则「没记过」与「记了 False」
    会分不清。
    """
    path = groupmap_ui_path(proj)
    data = jsonfile.read_dict(path, GROUPMAP_UI_VERSION)
    raw = data.get("ui")
    if not isinstance(raw, dict):
        return {}
    return {str(k): v for k, v in raw.items()}


def save_groupmap_ui(proj, ui):
    """写这个项目的界面状态（原子替换）。返回写入路径；失败返回 ""。

    `ui` 是 `load_groupmap_ui()` 同形状的 dict —— 调用方应先读后改再写回，
    免得把将来新增的键抹掉。
    """
    path = groupmap_ui_path(proj)
    if not path:
        return ""
    data = {"version": GROUPMAP_UI_VERSION,
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "ui": {str(k): v for k, v in (ui or {}).items()}}
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    return path


def mosaic_manual_path(proj):
    """手拼偏移文件路径 = {过程文件目录}/mosaic_manual.json。

    无过程目录返回 ""（与 `screen_cache_path` 同一口径）。
    """
    d = process_dir_of(proj)
    return os.path.join(d, MOSAIC_MANUAL_NAME) if d else ""


def load_mosaic_manual(proj):
    """读手拼偏移 → {成品 base: {"dx", "dy", "ref"}}（度）；无 / 坏 / 版本不符 → {}。

    `ref` 是那一片的参考帧名 —— 重跑堆栈后成品文件名可能变（重新分组会改
    `_g<N>` 序号），界面据此把老偏移**继承**到新文件名上。
    """
    path = mosaic_manual_path(proj)
    data = jsonfile.read_dict(path, MOSAIC_MANUAL_VERSION)
    if not data:
        return {}
    items = data.get("items")
    if not isinstance(items, dict):
        return {}
    out = {}
    for k, v in items.items():
        if not isinstance(v, dict):
            continue
        try:
            out[str(k)] = {"dx": float(v.get("dx") or 0.0),
                           "dy": float(v.get("dy") or 0.0),
                           "ref": str(v.get("ref") or "")}
        except (TypeError, ValueError):
            continue
    return out


def save_mosaic_manual(proj, items):
    """写手拼偏移（先写 .tmp 再 os.replace，跟堆栈结果同一套做法）。

    items：`load_mosaic_manual()` 返回的同形状 dict。返回写入路径；失败返回 ""。
    """
    path = mosaic_manual_path(proj)
    if not path:
        return ""
    data = {"version": MOSAIC_MANUAL_VERSION,
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "items": {str(k): dict(v) for k, v in (items or {}).items()
                      if isinstance(v, dict)}}
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    return path


def screen_cache_path(proj):
    """筛选缓存路径 = {过程文件目录}/screen_cache.json（v3.0.81 前在输出目录）。

    无过程目录返回 ""（与 `stack_result_path` 同一口径）。
    """
    d = process_dir_of(proj)
    return os.path.join(d, SCREEN_CACHE_NAME) if d else ""


def _stat_sig(path):
    """帧文件的「指纹」：(字节数, 修改时间)。取不到返回 None（该帧不缓存）。"""
    try:
        st = os.stat(str(path))
        return [int(st.st_size), int(st.st_mtime_ns)]
    except OSError:
        return None


def load_screen_cache(proj):
    """读筛选缓存 → dict；无 / 损坏 / 版本不符一律返回 {}（当作没缓存）。

    结构：
        {"version": 1, "params_key": "<筛选参数字符串>",
         "frames": {路径键: {"size":…, "mtime":…, "row": {筛选结论}}}}
    **参数指纹不一致时直接返回空**——筛选阈值变了，旧结论一个都不能信。
    （注：本函数只校版本与结构；`params_key` 的比对由调用方做。）
    """
    return jsonfile.read_dict(screen_cache_path(proj), SCREEN_CACHE_VERSION,
                              "frames")


def save_screen_cache(proj, params_key, rows, path_of=None):
    """把本次筛选结论落盘（先写 .tmp 再 os.replace，跟堆栈结果同一套做法）。

    rows  ：analyze_batch 的返回行（含 path 与各项结论）。
    path_of：可选，把路径转成缓存键的函数（默认 _frame_key）。
    返回写入路径；无输出目录 / 写失败返回 ""。
    """
    path = screen_cache_path(proj)
    if not path:
        return ""
    key_of = path_of or _frame_key
    frames = {}
    for r in (rows or []):
        if not isinstance(r, dict):
            continue
        p = r.get("path")
        if not p:
            continue
        sig = _stat_sig(p)
        if sig is None:
            continue
        frames[key_of(p)] = {"size": sig[0], "mtime": sig[1], "row": r}
    data = {"version": SCREEN_CACHE_VERSION,
            "params_key": str(params_key or ""),
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "frames": frames}
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    return path


# --------------------------------------------------------------------------- #
# v3.1.86：手动筛选「只改这一组、别的组原样保留」
# --------------------------------------------------------------------------- #
def screen_params_key(params):
    """把一份筛选参数折成「参数指纹」短串（缓存靠它判新旧）。

    与 `save_screen_cache(params_key=…)` 写入的那个键同一口径。原先这段逻辑
    是 `pipeline_runner._params_key()` 的私有实现，v3.1.86 提到数据层 ——
    「一键执行」和「手动筛选写回」必须用同一个算法，否则两边算出的键对不上，
    写回的结论会被下次一键执行当成「参数变了」整份作废。
    """
    try:
        blob = json.dumps(params or {}, sort_keys=True, ensure_ascii=False,
                          default=str)
    except (TypeError, ValueError):
        blob = repr(params)
    return hashlib.sha1(blob.encode("utf-8", "replace")).hexdigest()[:16]


def _read_screen_cache_raw(proj):
    """读缓存原始 dict，**不按 params_key 过滤**（合并写要保住别的帧）。

    与 `load_screen_cache()` 的区别：后者参数指纹不符就返回 `{}`，那是给「读来
    复用」用的；合并写需要先拿到盘上现有的全部条目，所以这里只校验版本与结构。
    （v3.1.129：`load_screen_cache()` 实际也只校版本与结构，两者实现相同；
    本函数保留为语义别名，调用方不必改。）
    """
    return load_screen_cache(proj)


def merge_screen_cache(proj, params_key, rows, path_of=None):
    """把一批筛选结论**合并**进缓存：只覆盖这批帧，其余帧原样保留（v3.1.86）。

    为什么需要它：手动筛选页一次只跑一个帧组（几十帧），而缓存里躺着整个项目
    （这次 NGC 7000 是 1382 帧）。若照 `save_screen_cache()` 那样整份重写，
    没参与本次筛选的 1300 多帧结论会全部丢失，下次一键执行就得从头重算。

    合并规则：
      · 盘上参数指纹与 `params_key` **一致** → 按键合并（本次的帧覆盖旧的，
        别的帧原样留着）；
      · 盘上指纹**不一致**（含没有缓存文件）→ 退回整份写入。此时旧结论本来就
        不可信（筛选阈值变了），留着只会串味。

    返回写入路径；无过程目录 / 写失败返回 ""。
    """
    key_of = path_of or _frame_key
    path = screen_cache_path(proj)
    if not path:
        return ""
    old = _read_screen_cache_raw(proj)
    frames = {}
    if old and str(old.get("params_key") or "") == str(params_key or ""):
        frames = dict(old.get("frames") or {})
    added = 0
    for r in (rows or []):
        if not isinstance(r, dict):
            continue
        p = r.get("path")
        if not p:
            continue
        sig = _stat_sig(p)
        if sig is None:
            continue
        frames[key_of(p)] = {"size": sig[0], "mtime": sig[1], "row": r}
        added += 1
    if not added:
        return ""
    data = {"version": SCREEN_CACHE_VERSION,
            "params_key": str(params_key or ""),
            "saved": time.strftime("%Y-%m-%d %H:%M:%S"),
            "frames": frames}
    try:
        d = os.path.dirname(path)
        if d:
            os.makedirs(d, exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False)
        os.replace(tmp, path)
    except (OSError, TypeError, ValueError):
        return ""
    return path

