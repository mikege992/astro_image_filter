# -*- coding: utf-8 -*-
"""astro_gui.config —— 配置目录/文件读写、几何串解析、错误日志落盘。

（自原单文件 `astro_filter_gui_qt.py` 拆分而来；对外接口由包 `__init__` 再导出。）
"""
import json
import os
import re
import sys

import applog


CONFIG_SCHEMA = 1
CONFIG_DIRNAME = "AstroImageFilter"
CONFIG_FILENAME = "config.json"


def config_dir():
    """配置目录：环境变量优先（自检隔离），其余跟随数据层（含用户自定义位置）。

    v3.1.66：用户可以把数据目录搬到别处（`project_model.config_dir()` 读指针）。
    本函数原先自己算一遍平台路径，搬运之后 `config.json` 会继续写 C 盘、与项目库
    分家 —— 所以改成问数据层。`project_model` 导入失败时才退回本地算法。
    """
    override = os.environ.get("ASTRO_FILTER_CONFIG_DIR")   # 自检用：隔离真实配置
    if override:
        return override
    try:
        import project_model as _pm
        return _pm.config_dir()
    except Exception:
        pass
    if sys.platform == "darwin":
        base = os.path.join(os.path.expanduser("~"), "Library", "Application Support")
    elif sys.platform == "win32":
        base = os.environ.get("APPDATA") or os.path.expanduser("~")
    else:
        base = os.environ.get("XDG_CONFIG_HOME") or os.path.join(
            os.path.expanduser("~"), ".config")
    if not base:
        base = os.path.expanduser("~")
    return os.path.join(base, CONFIG_DIRNAME)


def config_path():
    return os.path.join(config_dir(), CONFIG_FILENAME)


def load_config():
    """读取配置；文件不存在 / 损坏 / 类型不符时返回 {}（全走默认值）"""
    try:
        with open(config_path(), "r", encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_config(data):
    """原子写入配置（先写 .tmp 再替换）；失败仅记日志，绝不影响识别主流程"""
    try:
        os.makedirs(config_dir(), exist_ok=True)
        path = config_path()
        tmp = path + ".tmp"
        payload = dict(data)
        payload["schema_version"] = CONFIG_SCHEMA
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=2)
        os.replace(tmp, path)
        return True
    except Exception:
        _write_error_log("配置写入失败", sys.exc_info())
        return False


def _write_error_log(title, exc_info=None):
    """错误日志：v3.0.70 起**转发给 applog**（本文件不再自己拼路径与格式）。

    历史上这里是一份独立实现（路径、时间戳、traceback 拼接都写死在这），
    与 `astro_stack` / 数据层各自的写法互不相干。现在统一由 `applog.error()`
    负责：写用户目录下的 error.log + 同步到 stderr，失败也不抛异常。
    保留本函数只为不改动十来个既有调用点，签名与行为对外一致。
    """
    return applog.error(title, exc_info)


def parse_geometry(geo):
    """解析 'WxH+X+Y'（支持负坐标）-> (w, h, x, y)；解析失败返回 None"""
    if not isinstance(geo, str):
        return None
    m = re.match(r"^(\d+)x(\d+)", geo.strip())
    if not m:
        return None
    w, h = int(m.group(1)), int(m.group(2))
    nums = re.findall(r"-?\d+", geo[m.end():])
    if len(nums) >= 2:
        return w, h, int(nums[0]), int(nums[1])
    return w, h, None, None
