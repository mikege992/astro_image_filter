# -*- coding: utf-8 -*-
"""project_model.__main__ —— 包自检入口（原 project_model.py 末尾的 __main__ 块）。

用法：`python -m project_model`
"""
from i18n import t  # i18n
from . import *  # noqa: F401,F403  （包已把各子模块名字全部再导出）

# v3.0.34：本自检必须与「用户真实配置」隔离——三档筛选参数自本期起可由用户
# 自定义落盘，不隔离的话用户一改值这里的默认值断言就会变红（假失败）。
import tempfile as _tf
os.environ.setdefault("ASTRO_FILTER_CONFIG_DIR",
                      _tf.mkdtemp(prefix="aif_selftest_cfg_"))
p = default_project(t("测试项目"))
p["sessions"].append(default_session("light", "Ha", 300, 40, r"H:\data\Ha"))
project_stats(p)
assert p["stats"]["light_frames"] == 40
assert abs(p["stats"]["light_hours"] - round(40 * 300 / 3600.0, 2)) < 1e-9
bad = {"name": t("缺字段项目")}
n = normalize_project(bad)
assert n["gear"]["camera_type"] == "osc"
assert n["process"]["canvas"] == CANVAS_VALUES["max"]   # v3.0.15：画幅默认最大化
assert n["process"]["min_cover"] == "1"                 # v3.0.15：最小覆盖帧数(整数)
# v3.0.14：缺省 screen / sky_norm / session.frames
assert n["process"]["screen"] == "balanced"
assert n["process"]["sky_norm"] is True
# v3.1.26：天光档位补缺 / 迁移 —— 缺键 → auto（全自动）；主动关过的 → off
assert n["process"]["sky_norm_level"] == "auto"
assert n["process"]["sky_flat_order"] == 1
assert normalize_project(
    {"process": {"sky_norm": False}})["process"]["sky_norm_level"] == "off"
# 带帧组的项目 normalize 后 frames 缺省补齐为 []
p2 = default_project()
p2["sessions"].append(default_session("light", "L", 120, 10, "d:/x"))
n2 = normalize_project(p2)
assert n2["sessions"][0]["frames"] == []
assert n2["sessions"][0]["kind"] == "light"
assert set(SCREEN_LEVELS.values()) == {t("严格"), t("适中"), t("粗略")}
# v3.0.34：改对「内置默认」比较——用户可能在配置目录里存了自定义值，
# 拿字面量 80 断言会随用户配置变红（护栏同口径，见 _selftest_3034）。
assert SCREEN_PRESETS_DEFAULT["strict"]["min_stars"] == 80
# v3.0.34：自定义覆盖的「存 → 读 → 合并」往返
assert screen_params("strict")["min_stars"] == 80          # 无自定义 = 内置
_eff = screen_presets_effective()
_eff["strict"]["min_stars"] = 123
assert save_screen_presets(_eff)
assert screen_params("strict")["min_stars"] == 123          # 覆盖生效
assert screen_params("balanced")["min_stars"] == 50         # 未动的档不受影响
assert reset_screen_presets()
assert screen_params("strict")["min_stars"] == 80           # 恢复默认
# 坏文件不该炸：只丢弃非法项
assert clean_screen_overrides({"strict": {"min_stars": -5, "nope": 1},
                               "bogus": {"min_stars": 9}}) == {}
assert clean_screen_overrides({"coarse": {"fwhm_max": None}}) \
    == {"coarse": {"fwhm_max": None}}
# v3.0.36：拉线三项进三档，并一路透传到引擎参数（填进预设但 filter_params
# 不覆盖 = 白改，这里守住整条链）
_fp = filter_params_for_project({"screen": "strict"})
assert _fp["elongated_ratio"] == 1.8 and _fp["small_elongated_ratio"] == 1.4
assert _fp["max_elongated_ratio"] == 0.02 and _fp["enable_elong"] is True
assert filter_params_for_project({"screen": "coarse"})["enable_elong"] is False
_eff = screen_presets_effective()
_eff["strict"]["max_elongated_ratio"] = None      # 留空 = 不判占比
assert save_screen_presets(_eff)
assert filter_params_for_project(
    {"screen": "strict"})["max_elongated_ratio"] == 1.0
assert reset_screen_presets()
# v3.0.76：三档扩到引擎全集。两条护栏——
# ① 新增项必须**一路透传到引擎**（填进预设但 filter_params 不覆盖 = 白改）；
# ② 新增项的内置默认必须与引擎基准一致（扩表本身不改任何档位的行为）。
assert len(SCREEN_PARAM_SPECS) == 27      # v3.0.77 补「FWHM 上限」开关后 27
_base = base_filter_params()
for _lv in SCREEN_LEVELS:
    _pp = filter_params_for_project({"screen": _lv})
    for _k in ("star_percentile", "min_star_area", "max_star_area",
               "trail_pix_sigma", "trail_min_line_frac", "trail_sig_mean",
               "trail_downsample", "trail_votes", "trail_max_gap",
               "max_sky_bg", "enable_min_stars", "enable_fwhm_min",
               "enable_sat", "enable_sky"):
        assert _pp[_k] == _base[_k], (_lv, _k)
_eff = screen_presets_effective()
_eff["balanced"]["max_sky_bg"] = 0.55
_eff["balanced"]["enable_sky"] = False
_eff["balanced"]["trail_votes"] = 42
assert save_screen_presets(_eff)
_bp = filter_params_for_project({"screen": "balanced"})
assert _bp["max_sky_bg"] == 0.55 and _bp["enable_sky"] is False
assert _bp["trail_votes"] == 42 and isinstance(_bp["trail_votes"], int)
assert reset_screen_presets()
# v3.0.77：三档参数与手动筛选页打通（用户：「手动筛选页是否应当直接调用这三挡
# 参数……调整应作为微调而不覆盖全局」）。护栏四条——
# ① 参数表补上「FWHM 上限 · 启用」开关，两边开关一一对应；
# ② 三层叠加：微调能盖过该档全局值，且**不落盘**（不污染一键执行）；
# ③ 一键执行与手动页走同一条合成链（filter_params_for_screen）；
# ④ 写回全局只在显式调用时发生，且只写登记过的键。
assert len(SCREEN_PARAM_SPECS) == 27
assert "enable_fwhm_max" in SCREEN_PARAM_KEYS
assert SCREEN_BLANK_KEYS == {"fwhm_max", "max_elongated_ratio"}
_ov = {"min_stars": 7, "max_sky_bg": 0.42, "enable_sky": False}
_fp = filter_params_for_screen("balanced", _ov)
assert _fp["min_stars"] == 7 and _fp["max_sky_bg"] == 0.42
assert _fp["enable_sky"] is False
assert _fp["fwhm_max"] == 5.0                     # 没动的项仍取该档值
assert _fp["enable_fwhm_max"] is True             # 「适中」档上限默认开着
assert screen_params("balanced")["min_stars"] == 50    # 微调不落盘
assert filter_params_for_project(
    {"screen": "balanced", "screen_overlay": _ov})["min_stars"] == 7
assert filter_params_for_project({"screen": "balanced"})["min_stars"] == 50
# 「粗略」档 FWHM 上限内置就是关的（值为 None）；填上值 + 打开开关就应生效
assert filter_params_for_project({"screen": "coarse"})["enable_fwhm_max"] is False
_fc = filter_params_for_screen("coarse",
                               {"fwhm_max": 4.0, "enable_fwhm_max": True})
assert _fc["enable_fwhm_max"] is True and _fc["fwhm_max"] == 4.0
# 留空时开关一律视为关：不许出现「开着开关但没有值」
_fk = filter_params_for_screen("balanced",
                               {"fwhm_max": None, "enable_fwhm_max": True})
assert _fk["enable_fwhm_max"] is False
# 写回全局：只写登记过的键，未知键直接判失败
_ok, _msg = merge_screen_overlay_into_preset("coarse", {"min_stars": 11})
assert _ok and screen_params("coarse")["min_stars"] == 11
assert merge_screen_overlay_into_preset("coarse", {"nope": 1})[0] is False
assert merge_screen_overlay_into_preset("bogus", {"min_stars": 1})[0] is False
assert reset_screen_presets()
# v3.0.14：scan_frames 扫描 + 识别 + 分组（忽略已堆栈）
import tempfile, shutil
tmp = tempfile.mkdtemp(prefix="aif_scan_")
try:
    def _mk_card(key, value):
        return ("%-8s= %s" % (key, value)).ljust(80)[:80]
    def _write_fit(path, **cards):
        blk = ""
        for k, v in cards.items():
            blk += _mk_card(k, v)
        blk += "END".ljust(80)
        blk = blk.ljust(2880)
        with open(path, "wb") as f:
            f.write(blk.encode("ascii"))
    _write_fit(os.path.join(tmp, "m31_ha_01.fit"),
               **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                  "DATE-OBS": "2026-09-20T22:00:00"})
    _write_fit(os.path.join(tmp, "m31_ha_02.fit"),
               **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                  "DATE-OBS": "2026-09-20T22:30:00"})
    _write_fit(os.path.join(tmp, "m31_ha_21.fit"),
               **{"IMAGETYP": "'LIGHT'", "FILTER": "'Ha'", "EXPTIME": 300.0,
                  "DATE-OBS": "2026-09-21T21:00:00"})
    _write_fit(os.path.join(tmp, "dark_300.fit"),
               **{"IMAGETYP": "'DARK'", "EXPTIME": 300.0,
                  "DATE-OBS": "2026-09-20T20:00:00"})
    _write_fit(os.path.join(tmp, "flat.fit"),
               **{"IMAGETYP": "'FLAT'", "DATE-OBS": "2026-09-20T20:10:00"})
    _write_fit(os.path.join(tmp, "master_ha.fit"), OBJECT="'M31_stack'",
               NCOMBINE=10, IMAGETYP="'LIGHT'")
    with open(os.path.join(tmp, "m31_Ha_300s.png"), "wb") as f:
        f.write(b"\x89PNG\r\n\x1a\n")   # 非 FITS，靠文件名推断
    sess = scan_frames(tmp)
    total = sum(s["count"] for s in sess)
    assert total == 6, t("应识别 6 帧原始帧（2亮Ha夜1 + 1亮Ha夜2 + 1暗 + 1平 + 1png），实际 %d") % total
    assert all(s["kind"] in FRAME_KINDS for s in sess)
    # 夜1 的亮帧 Ha 300s 应合为一组，count==2
    g = [s for s in sess if s["kind"] == "light" and s["filter"] == "Ha"
         and s["date"] == "2026-09-20" and s["exposure"] == 300.0]
    assert len(g) == 1 and g[0]["count"] == 2, t("夜1亮Ha300s 应合并为一组 count=2")
    # 已堆栈的 master_ha.fit 必须被忽略（无 session 含该文件名）
    all_names = [fr["name"] for s in sess for fr in s["frames"]]
    assert "master_ha.fit" not in all_names, t("已堆栈帧不应被扫描进列表")
    assert "m31_Ha_300s.png" in all_names, t("非FITS应按文件名识别并收入")
finally:
    shutil.rmtree(tmp, ignore_errors=True)
print("project_model selftest ok")
