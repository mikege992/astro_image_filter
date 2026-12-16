# -*- coding: utf-8 -*-
"""i18n —— 界面语言（中文 / English）最小翻译层（v3.1.245）。

用法::

    from i18n import t, set_lang, get_lang

    t("正在扫描")          # 中文模式原样返回；英文模式查 i18n_en.EN，查不到原样兜底

设计要点：
  · **中文原文就是键**：源码里写成 `t("正在扫描")`，翻译表 `{"正在扫描": "Scanning…"}`。
    中文模式下 `t()` 直接返回原文（零成本、零变化）；英文模式下查表。
  · **语言在模块导入时就读配置**（`config.json` 的 `"language"`）—— 界面常量
    （如 `FRAME_KINDS`）在模块 import 时求值，如果等 main() 再设就晚了。
  · 只负责「显示文字」，不碰数据（项目 JSON、缓存文件里的字符串保持中文）。
"""
import json
import os

LANG = "zh"
_EN = None


def _config_candidates():
    """配置文件的候选路径（与 astro_gui.config.config_path 同口径，但不反向 import）。"""
    d = os.environ.get("ASTRO_FILTER_CONFIG_DIR")
    if d:
        yield os.path.join(d, "config.json")
    if os.name == "nt":
        ap = os.environ.get("APPDATA") or ""
        if ap:
            yield os.path.join(ap, "AstroImageFilter", "config.json")
    else:
        yield os.path.expanduser("~/.config/AstroImageFilter/config.json")


def _detect_lang():
    for p in _config_candidates():
        try:
            with open(p, "r", encoding="utf-8-sig") as f:
                d = json.load(f)
        except Exception:
            continue
        if isinstance(d, dict):
            return "en" if str(d.get("language") or "").lower().startswith("en") else "zh"
    return "zh"


def set_lang(lang):
    """设置当前界面语言：`"en"` 或 `"zh"`（其它值一律当 zh）。"""
    global LANG
    LANG = "en" if str(lang or "").strip().lower().startswith("en") else "zh"


def get_lang():
    return LANG


def _en_map():
    global _EN
    if _EN is None:
        try:
            from i18n_en import EN as _m
            _EN = _m if isinstance(_m, dict) else {}
        except Exception:
            _EN = {}
    return _EN


def t(s):
    """把一段界面文字翻成当前语言；非字符串 / 查不到 → 原样返回。"""
    if LANG != "en" or not isinstance(s, str):
        return s
    return _en_map().get(s, s)


LANG = _detect_lang()
