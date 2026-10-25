# -*- coding: utf-8 -*-
"""曲线变换 —— Siril 的 Curves Transformation 对话框同款（VeraLux 曲线引擎）。

一句话原理
----------
在「输入亮度 → 输出亮度」坐标系里摆若干个锚点，锚点之间用插值连起来：
    线性      折线，最可预测，不会过冲；
    三次样条  自然样条（两端二阶导为 0），圆，但锚点挤在一起会过冲；
    Akima     按局部斜率自适应加权，过冲比自然样条小，VeraLux 的默认推荐。
彩色图可以**三个通道各画一条**（R/G/B 分开调色），单通道图只认 R 那条。

算法出处
--------
Siril master `src/filters/curve_transform.c`（2025 年从 VeraLux 移植，
命令 `curve` 系列；样条是 Burden & Faires 算法 3.4，Akima 见 C 内注释）。
不调 siril，本地 numpy 重写；连它的两个脾气一起搬：Akima 少于 3 个锚点
退化成三次样条；LUT 恒 65536 项、输出夹 [0,1]。

数据口径
--------
读入 0~1，写 32 位浮点 FITS（0~1）。曲线参数以 JSON 文本存盘
（`{"R": [[x,y],...], "G": [...], "B": [...]}`），由参数面板里的
曲线编辑器直接改；「插值方式」是独立下拉，改它不丢已画好的锚点。
"""

import json
import os

import numpy as np

from ...graphics.port_item import GENERIC
from ...widgets.param_widgets import ParamSpec
from ..base import BaseNode
from ..base_node import CAT_STRETCH
from . import curve_math
from .stretch_io import product_path, read_normalized, split_channels, write_f32

# 插值方式（curve_math 的 ALGO_* 同序，显示名只增不改）
_INTERPS = (("线性", curve_math.ALGO_LINEAR),
            ("三次样条", curve_math.ALGO_CUBIC),
            ("Akima", curve_math.ALGO_AKIMA))
_INTERP_VALUE = dict(_INTERPS)

# 默认曲线：三通道恒等线
_IDENTITY_JSON = json.dumps(
    {"R": [[0.0, 0.0], [1.0, 1.0]],
     "G": [[0.0, 0.0], [1.0, 1.0]],
     "B": [[0.0, 0.0], [1.0, 1.0]]},
    ensure_ascii=False, separators=(",", ":"))


def parse_curve(text):
    """把存盘的 JSON 文本解析成 `{"R": [...], "G": [...], "B": [...]}`。

    任何脏数据都退回恒等线——曲线工具拿到坏数据时"什么都不做"
    比"算出一片乱码"好（与 curve_math.sanitize_anchors 同一口径）。
    """
    out = {}
    try:
        data = json.loads(text) if isinstance(text, str) else {}
    except (TypeError, ValueError):
        data = {}
    if not isinstance(data, dict):
        data = {}
    for key in ("R", "G", "B"):
        v = data.get(key)
        pts = []
        if isinstance(v, (list, tuple)):
            for a in v:
                try:
                    pts.append([float(a[0]), float(a[1])])
                except (TypeError, ValueError, IndexError):
                    continue
        out[key] = curve_math.sanitize_anchors(pts)
    return out


class CurveStretchNode(BaseNode):
    """曲线变换：画锚点、选插值，彩色图三通道各一条。"""

    node_type = "stretch/curve"
    title = "曲线变换"
    category = CAT_STRETCH

    inputs = [
        ("图像", GENERIC, False, True),
    ]
    outputs = [
        ("图像", GENERIC),
    ]

    params = [
        ParamSpec("曲线", "curve", default=_IDENTITY_JSON),
        ParamSpec("插值方式", "combo", default="三次样条",
                  choices=[n for n, _ in _INTERPS]),
    ]

    description = ("在输入→输出坐标系里摆锚点画曲线；彩色图三通道各一条，"
                   "单通道图用 R 那条。Akima 过冲最小，线性最可预测")
    params_tight = True
    needs_siril = False
    # 曲线编辑器要够宽才摆得开（默认 220 太挤）
    resizable = True
    node_w = 300.0

    # ---------------------------------------------------------------- #
    def process(self, ctx):
        src = ctx.first_input()
        if not src or not os.path.exists(src):
            ctx.extra["note"] = "没有输入素材"
            return None

        arr, _header, how = read_normalized(src)
        if arr is None:
            ctx.extra["note"] = how
            return None

        chans = split_channels(arr)
        if chans is None:
            chans = [arr]

        curves = parse_curve(ctx.p("曲线", _IDENTITY_JSON))
        algo = _INTERP_VALUE.get(str(ctx.p("插值方式", "三次样条") or "三次样条"),
                                 curve_math.ALGO_CUBIC)

        # 单通道图只认 R 那条（编辑器里画的就是它）
        keys = ("R",) if len(chans) == 1 else ("R", "G", "B")
        try:
            outs = []
            for key, ch in zip(keys, chans):
                lut = curve_math.build_lut(curves[key], algo)
                outs.append(curve_math.apply_lut(np.clip(ch, 0.0, 1.0), lut))
        except Exception as e:                           # noqa: BLE001
            ctx.extra["note"] = "曲线计算失败：%s" % e
            return None

        out = outs[0] if len(outs) == 1 else np.stack(outs, axis=0)
        path = product_path(ctx, "curve")
        ok, err = write_f32(path, out, "curve interp=%s anchors=%s" % (
            algo, {k: len(v) for k, v in curves.items()}))
        if not ok:
            ctx.extra["note"] = err
            return None

        ctx.set_outputs([path])
        ctx.extra["note"] = "%s · %s · %d 通道 %d×%d" % (
            how, algo, len(outs), out.shape[-1], out.shape[-2])
        return path

    # ---------------------------------------------------------------- #
    def validate(self):
        v = str(self.default_params().get("曲线", "") or "")
        try:
            data = json.loads(v)
        except (TypeError, ValueError):
            return "曲线参数不是合法 JSON"
        if not isinstance(data, dict):
            return "曲线参数必须是 JSON 对象"
        return None
