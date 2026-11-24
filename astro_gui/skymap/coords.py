# -*- coding: utf-8 -*-
"""赤经赤纬文本 → 十进制度（只给星图页用）。

项目里 `target["ra"] / target["dec"]` 存的是**给人看的文本**，`catalog.py` 的
`_fmt_ra()/_fmt_dec()` 就是按 `05h35m17s` / `-05°23′28″` 这个格式写进去的。
星图那边（Aladin）只认十进制度，所以这里补一个反方向的解析。

容忍手改过的写法：`5 35 17`、`5:35:17`、`83.633`。
解析不了返回 None —— 调用方跳过该项目，**不猜位置**。
"""

import re

_NUM = re.compile(r"[-+]?\d+(?:\.\d+)?")


def _nums(text):
    if text is None:
        return []
    s = str(text).strip().replace("−", "-").replace("º", "°")
    return _NUM.findall(s)


def _floats(items):
    try:
        return [float(x) for x in items]
    except (TypeError, ValueError):
        return []


def parse_ra(text):
    """赤经文本 → 0~360 度；认不出返回 None。"""
    vals = _floats(_nums(text)[:3])
    if not vals:
        return None
    raw = str(text).lower()
    if len(vals) == 1:
        # 单个数：写了 h 才当时，其余一律当度（手填十进制度更常见）
        return (vals[0] * 15.0 if "h" in raw else vals[0]) % 360.0
    h, m, s = (vals + [0.0, 0.0])[:3]
    # 有人把赤经填成「度分秒」：带 ° 又没写 h 的，按度算
    if "h" not in raw and "°" in raw:
        return (h + m / 60.0 + s / 3600.0) % 360.0
    return ((h + m / 60.0 + s / 3600.0) * 15.0) % 360.0


def parse_dec(text):
    """赤纬文本 → -90~90 度；认不出返回 None。"""
    vals = _floats(_nums(text)[:3])
    if not vals:
        return None
    raw = str(text).strip()
    neg = vals[0] < 0 or raw.startswith("-") or raw.startswith("−")
    d, m, s = (vals + [0.0, 0.0])[:3]
    val = abs(d) + m / 60.0 + s / 3600.0
    return -val if neg else val


def parse_pair(ra_text, dec_text):
    """两个文本一起解析；任一为空或越界就整对返回 None（不半猜）。"""
    ra, dec = parse_ra(ra_text), parse_dec(dec_text)
    if ra is None or dec is None:
        return None
    if not (-90.0 <= dec <= 90.0):
        return None
    return ra, dec
