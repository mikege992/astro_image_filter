#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""AstroImageFilter · 器材预设库（v3.0.13 新增）

存放市面主流**智能望远镜**与常用天文相机的出厂规格，供项目详情页「器材」分组的
相机型号下拉直接选用：选中即把像素尺寸 / 光圈 / 焦距 / 焦比 / 传感器 / 滤镜 /
赤道仪等参数自动填进项目配置。

数据来源（2026-09-30 采集，均为厂商官网或权威评测）
----------------------------------------------------
- ZWO Seestar S30 Pro / S50 Pro / S50 / S30：us.seestar.com、eu.seestar.com 官方
  Product Specifications 表；S50/S30 补充自 High Point Scientific 对比表。
- DwarfLab DWARF 3：dwarflab.com 中文产品页规格、astroprices.com。
- DwarfLab DWARF II：astroshop.eu / Amazon 官方规格表（IMX415、24mm f/4.2、100mm）。
- Unistellar eVscope 2 / eQuinox 2：unistellar.com 官方规格；Odyssey Pro /
  Celestron Origin / Vaonis Vespera II 分辨率与光学参数取自 tech.yahoo 对比表与
  telescopeadvisor.com。
- ZWO ASI 系列相机：ZWO 官方参数（像素尺寸 / 分辨率 / 传感器型号）。

字段说明
--------
每个预设是一份 dict，键与 `project_model.default_project()["gear"]` 对齐：

- `key`           唯一标识
- `name`          下拉显示名（存进 gear.camera_model）
- `kind`          "smart" 智能望远镜 / "camera" 独立相机
- `camera_type`   "osc" 彩色 / "mono" 黑白 / "dslr" / "other"
- `sensor`        传感器型号（新增键 gear.sensor）
- `pixel_size`    像素尺寸 μm（None = 不覆盖该字段）
- `resolution`    分辨率文本（仅展示，不存）
- `aperture`      口径 mm（智能望远镜填主镜口径；独立相机填 0 = 不覆盖）
- `focal`         焦距 mm（同上，0 = 不覆盖）
- `f_ratio`       焦比（0 = 不覆盖）
- `filters`       内置滤镜列表（写入 gear.filters）
- `mount`         赤道仪 / 经纬仪描述
- `guiding`       导星描述
- `fov`           视场（仅展示）
- `formats`      输出格式（仅展示）
- `note`          备注（界面悬停提示用）
- `source`        规格来源 URL

`apply_preset(gear, key)` 把预设写进项目 gear 字典：只覆盖预设里给了值的字段，
其余保持原样（R4：不破坏已有配置）。

修订记录
--------
v3.0.13 2026-09-30  首次加入：智能望远镜 + 常用天文相机预设；默认 Seestar S30 Pro。
"""

from i18n import t  # i18n
DEFAULT_PRESET_KEY = "seestar_s30pro"

# --------------------------------------------------------------------------- #
# 智能望远镜
# --------------------------------------------------------------------------- #
SMART_SCOPES = [
    {
        "key": "seestar_s30pro",
        "name": "ZWO Seestar S30 Pro",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": t("Sony IMX585（长焦）/ IMX586（广角）"),
        "pixel_size": 2.9,
        "resolution": "3840×2160（8.3MP）",
        "aperture": 30,
        "focal": 160,
        "f_ratio": 5.3,
        "filters": ["UV/IR Cut", "Ha", "OIII"],
        "mount": t("经纬仪（支持赤道仪模式）"),
        "guiding": t("内置自动寻星跟踪"),
        "fov": t("4.6°（长焦）"),
        "formats": "JPEG / FITS",
        "note": t("4 片式 APO（含 ED 玻璃）；内置 UV/IR-Cut + 双窄带滤镜"
                "（OIII 30nm / Hα 20nm）+ 暗场滤镜；60s 长曝光需赤道仪模式"),
        "source": "https://us.seestar.com/products/seestar-s30-pro",
    },
    {
        "key": "seestar_s50pro",
        "name": "ZWO Seestar S50 Pro",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": t("OmniVision OS08B10（长焦）/ Sony IMX586（广角）"),
        "pixel_size": 2.9,
        "resolution": "3840×2160（8.3MP）",
        "aperture": 50,
        "focal": 260,
        "f_ratio": 5.2,
        "filters": ["UV/IR Cut", "Ha", "OIII"],
        "mount": t("经纬仪（支持赤道仪模式）"),
        "guiding": t("内置自动寻星跟踪"),
        "fov": t("2.8°（长焦）"),
        "formats": "JPEG / FITS",
        "note": t("4 片式 APO（含 ED 玻璃）；50mm 口径、10000mAh、128GB；"
                "35mm 等效 880mm；支持 8K 马赛克拼接"),
        "source": "https://us.seestar.com/products/seestar-s50-pro-smart-telescope",
    },
    {
        "key": "seestar_s50",
        "name": "ZWO Seestar S50",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony IMX462",
        "pixel_size": 2.9,
        "resolution": "1920×1080（2.1MP）",
        "aperture": 50,
        "focal": 250,
        "f_ratio": 5.0,
        "filters": ["UV/IR Cut", "Ha", "OIII"],
        "mount": t("经纬仪（支持赤道仪模式）"),
        "guiding": t("内置自动寻星跟踪"),
        "fov": "1.29°×0.73°",
        "formats": "JPEG / FITS",
        "note": t("3 片式 APO（含 ED 玻璃）；内置 UV/IR-Cut + 双窄带滤镜"),
        "source": "https://eu.seestar.com/collections/all-products/products/seestar-s50",
    },
    {
        "key": "seestar_s30",
        "name": "ZWO Seestar S30",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony IMX662",
        "pixel_size": 2.9,
        "resolution": "1920×1080（2.1MP）",
        "aperture": 30,
        "focal": 150,
        "f_ratio": 5.0,
        "filters": ["UV/IR Cut", "Ha", "OIII"],
        "mount": t("经纬仪（支持赤道仪模式）"),
        "guiding": t("内置自动寻星跟踪"),
        "fov": "2.46°×1.38°",
        "formats": "JPEG / FITS",
        "note": t("3 片式 APO；带 1080p 广角辅助相机（23.2°）"),
        "source": "https://www.highpointscientific.com/zwo-seestar-s30-all-in-one-smart-telescope",
    },
    {
        "key": "dwarf3",
        "name": "DwarfLab DWARF 3",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony IMX678（STARVIS 2）",
        "pixel_size": 2.0,
        "resolution": "3840×2160（8.3MP）",
        "aperture": 35,
        "focal": 150,
        "f_ratio": 4.3,
        "filters": [t("无（黑白）"), "Ha", "OIII"],
        "mount": t("经纬仪（支持赤道仪模式）"),
        "guiding": t("内置自动寻星跟踪"),
        "fov": t("2.9°（长焦）"),
        "formats": "JPEG / PNG / FITS / TIFF",
        "note": t("内置 VIS / Astro / 双窄带（OIII+Hα+Hβ）三档滤镜；"
                "EQ 模式最长 60s 曝光；35mm 等效 737mm"),
        "source": "https://www.dwarflab.com/cn/products/dwarf-3-smart-telescope",
    },
    {
        "key": "dwarf2",
        "name": "DwarfLab DWARF II",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony IMX415（STARVIS）",
        "pixel_size": 1.45,
        "resolution": "3840×2160（8MP）",
        "aperture": 24,
        "focal": 100,
        "f_ratio": 4.2,
        "filters": [t("无（黑白）")],
        "mount": t("经纬仪"),
        "guiding": t("内置自动寻星跟踪"),
        "fov": t("3°（长焦）"),
        "formats": "JPEG / FITS / TIFF",
        "note": t("4 片式 f/4.2 潜望结构；35mm 等效 675mm；像素尺寸按 1/2.8\" 幅面推算"),
        "source": "https://www.astroshop.eu/telescopes/dwarflab-smart-telescope-ap-24-100-dwarf-ii-deluxe-edition/p,77491",
    },
    {
        "key": "unistellar_evscope2",
        "name": "Unistellar eVscope 2",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony IMX347",
        "pixel_size": None,
        "resolution": "3200×2400（7.7MP）",
        "aperture": 114,
        "focal": 450,
        "f_ratio": 4.0,
        "filters": [t("无（黑白）")],
        "mount": t("经纬仪（电动）"),
        "guiding": t("自动天体跟踪（Automated Celestial Tracking）"),
        "fov": "0.57°×0.76°",
        "formats": "JPEG / FITS",
        "note": t("带 Nikon 电子目镜；像素尺寸官方未公开（未填）"),
        "source": "https://www.unistellar.com",
    },
    {
        "key": "unistellar_equinox2",
        "name": "Unistellar eQuinox 2",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony（6.2MP）",
        "pixel_size": None,
        "resolution": "6.2MP",
        "aperture": 114,
        "focal": 450,
        "f_ratio": 4.0,
        "filters": [t("无（黑白）")],
        "mount": t("经纬仪（电动）"),
        "guiding": t("自动天体跟踪"),
        "fov": "0.54°×0.76°",
        "formats": "JPEG / FITS",
        "note": t("eVscope 2 的无目镜版本，11h 续航；像素尺寸官方未公开（未填）"),
        "source": "https://www.unistellar.com/fr/expert/",
    },
    {
        "key": "unistellar_odyssey_pro",
        "name": "Unistellar Odyssey Pro",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony（4.1MP）",
        "pixel_size": None,
        "resolution": "4.1MP",
        "aperture": 85,
        "focal": 320,
        "f_ratio": 4.0,
        "filters": [t("无（黑白）")],
        "mount": t("经纬仪（电动）"),
        "guiding": t("自动天体跟踪"),
        "fov": "0.56°×0.75°",
        "formats": "JPEG / FITS",
        "note": t("轻量款（4kg）；像素尺寸官方未公开（未填）"),
        "source": "https://www.telescopeadvisor.com/top-10-smart-telescopes.php",
    },
    {
        "key": "celestron_origin",
        "name": "Celestron Origin",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony（6.4MP）",
        "pixel_size": None,
        "resolution": "6.4MP",
        "aperture": 152,
        "focal": 335,
        "f_ratio": 2.2,
        "filters": [t("无（黑白）")],
        "mount": t("经纬仪（支持赤道仪模式）"),
        "guiding": t("StarSense 自动导星（Mark II）"),
        "fov": "1.27°×0.85°",
        "formats": "JPEG / FITS",
        "note": t("6\" RASA f/2.2，同级最大口径最快的焦比；像素尺寸官方未公开（未填）"),
        "source": "https://www.telescopeadvisor.com/top-10-smart-telescopes.php",
    },
    {
        "key": "vaonis_vespera2",
        "name": "Vaonis Vespera II",
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony IMX585",
        "pixel_size": 2.9,
        "resolution": "8.3MP",
        "aperture": 50,
        "focal": 250,
        "f_ratio": 5.0,
        "filters": [t("无（黑白）"), "Ha", "OIII"],
        "mount": t("经纬仪"),
        "guiding": t("内置自动寻星跟踪"),
        "fov": "2.5°×1.4°",
        "formats": "JPEG / PNG / FITS / TIFF",
        "note": t("同级最广视场；1.25\" 滤镜槽（可选双窄带 / 太阳滤镜）"),
        "source": "https://www.telescopeadvisor.com/top-10-smart-telescopes.php",
    },
    {
        "key": "vaonis_vespera",
        "name": t("Vaonis Vespera（一代）"),
        "kind": "smart",
        "camera_type": "osc",
        "sensor": "Sony IMX462",
        "pixel_size": 2.9,
        "resolution": "2MP",
        "aperture": 50,
        "focal": 200,
        "f_ratio": 4.0,
        "filters": [t("无（黑白）")],
        "mount": t("经纬仪"),
        "guiding": t("内置自动寻星跟踪"),
        "fov": "1.6°×0.9°",
        "formats": "JPEG / PNG / FITS / TIFF",
        "note": t("一代机型（2MP）；二代为 Vespera II"),
        "source": "https://www.telescopeadvisor.com/top-10-smart-telescopes.php",
    },
]

# --------------------------------------------------------------------------- #
# 常用天文相机（独立相机 + 传统望远镜的玩法）
# --------------------------------------------------------------------------- #
CAMERAS = [
    {
        "key": "asi2600mm",
        "name": "ZWO ASI2600MM Pro",
        "kind": "camera",
        "camera_type": "mono",
        "sensor": "Sony IMX571",
        "pixel_size": 3.76,
        "resolution": "6248×4176（26MP，APS-C）",
        "aperture": 0, "focal": 0, "f_ratio": 0.0,
        "filters": ["L", "R", "G", "B", "Ha", "OIII", "SII"],
        "mount": "", "guiding": "",
        "fov": "",
        "formats": "FITS / RAW",
        "note": t("黑白制冷相机，双级 TEC（ΔT≈-35℃）；口径/焦距请按实际镜头填"),
        "source": "https://www.zwoastro.com/product/asi2600mm-pro/",
    },
    {
        "key": "asi2600mc",
        "name": "ZWO ASI2600MC Pro",
        "kind": "camera",
        "camera_type": "osc",
        "sensor": t("Sony IMX571（彩色）"),
        "pixel_size": 3.76,
        "resolution": "6248×4176（26MP，APS-C）",
        "aperture": 0, "focal": 0, "f_ratio": 0.0,
        "filters": ["UV/IR Cut", "L-eXtreme", "L-Ultimate"],
        "mount": "", "guiding": "",
        "fov": "",
        "formats": "FITS / RAW",
        "note": t("彩色制冷相机（同 IMX571）；口径/焦距请按实际镜头填"),
        "source": "https://www.zwoastro.com/product/asi2600mc-pro/",
    },
    {
        "key": "asi533mm",
        "name": "ZWO ASI533MM Pro",
        "kind": "camera",
        "camera_type": "mono",
        "sensor": "Sony IMX533",
        "pixel_size": 3.76,
        "resolution": t("3008×3008（9MP，1\" 方帧）"),
        "aperture": 0, "focal": 0, "f_ratio": 0.0,
        "filters": ["L", "R", "G", "B", "Ha", "OIII", "SII"],
        "mount": "", "guiding": "",
        "fov": "",
        "formats": "FITS / RAW",
        "note": t("方形传感器，无辉光（no amp glow）；口径/焦距请按实际镜头填"),
        "source": "https://www.zwoastro.com/product/asi533mm-pro/",
    },
    {
        "key": "asi533mc",
        "name": "ZWO ASI533MC Pro",
        "kind": "camera",
        "camera_type": "osc",
        "sensor": t("Sony IMX533（彩色）"),
        "pixel_size": 3.76,
        "resolution": t("3008×3008（9MP，1\" 方帧）"),
        "aperture": 0, "focal": 0, "f_ratio": 0.0,
        "filters": ["UV/IR Cut", "L-eXtreme"],
        "mount": "", "guiding": "",
        "fov": "",
        "formats": "FITS / RAW",
        "note": t("彩色方帧；口径/焦距请按实际镜头填"),
        "source": "https://www.zwoastro.com/product/asi533mc-pro/",
    },
    {
        "key": "asi294mc",
        "name": "ZWO ASI294MC Pro",
        "kind": "camera",
        "camera_type": "osc",
        "sensor": "Sony IMX294",
        "pixel_size": 4.63,
        "resolution": "4144×2822（11.7MP，4/3\"）",
        "aperture": 0, "focal": 0, "f_ratio": 0.0,
        "filters": ["UV/IR Cut", "L-eXtreme"],
        "mount": "", "guiding": "",
        "fov": "",
        "formats": "FITS / RAW",
        "note": t("大像素高灵敏；口径/焦距请按实际镜头填"),
        "source": "https://www.zwoastro.com/product/asi294mc-pro/",
    },
    {
        "key": "asi183mm",
        "name": "ZWO ASI183MM Pro",
        "kind": "camera",
        "camera_type": "mono",
        "sensor": "Sony IMX183",
        "pixel_size": 2.4,
        "resolution": "5496×3672（20MP，1\"）",
        "aperture": 0, "focal": 0, "f_ratio": 0.0,
        "filters": ["L", "R", "G", "B", "Ha", "OIII", "SII"],
        "mount": "", "guiding": "",
        "fov": "",
        "formats": "FITS / RAW",
        "note": t("小像素高分辨率，适合短焦；口径/焦距请按实际镜头填"),
        "source": "https://www.zwoastro.com/product/asi183mm-pro/",
    },
    {
        "key": "asi6200mm",
        "name": "ZWO ASI6200MM Pro",
        "kind": "camera",
        "camera_type": "mono",
        "sensor": "Sony IMX455",
        "pixel_size": 3.76,
        "resolution": t("9576×6388（61MP，全画幅）"),
        "aperture": 0, "focal": 0, "f_ratio": 0.0,
        "filters": ["L", "R", "G", "B", "Ha", "OIII", "SII"],
        "mount": "", "guiding": "",
        "fov": "",
        "formats": "FITS / RAW",
        "note": t("全画幅黑白；口径/焦距请按实际镜头填"),
        "source": "https://www.zwoastro.com/product/asi6200mm-pro/",
    },
    {
        "key": "asi1600mm",
        "name": "ZWO ASI1600MM Pro",
        "kind": "camera",
        "camera_type": "mono",
        "sensor": "Panasonic MN34230",
        "pixel_size": 3.8,
        "resolution": "4656×3520（16MP，4/3\"）",
        "aperture": 0, "focal": 0, "f_ratio": 0.0,
        "filters": ["L", "R", "G", "B", "Ha", "OIII", "SII"],
        "mount": "", "guiding": "",
        "fov": "",
        "formats": "FITS / RAW",
        "note": t("经典 4/3\" 黑白机型；口径/焦距请按实际镜头填"),
        "source": "https://www.zwoastro.com/product/asi1600mm-pro/",
    },
]


# --------------------------------------------------------------------------- #
# 查询与应用
# --------------------------------------------------------------------------- #
def all_presets():
    """返回全部预设（智能望远镜在前，独立相机在后）。"""
    return list(SMART_SCOPES) + list(CAMERAS)


def preset_names():
    """下拉项文本列表（顺序同 all_presets）。"""
    return [p["name"] for p in all_presets()]


def find_by_name(name):
    """按显示名查预设；找不到返回 None（用户手填的型号本就应放行）。"""
    s = (name or "").strip()
    for p in all_presets():
        if p["name"] == s:
            return p
    return None


def find_by_key(key):
    for p in all_presets():
        if p["key"] == key:
            return p
    return None


def default_preset():
    """默认预设：ZWO Seestar S30 Pro。"""
    return find_by_key(DEFAULT_PRESET_KEY)


def apply_preset(gear, preset):
    """把预设写进项目 gear 字典（原地修改并返回）。

    只覆盖预设里「给了值」的字段：口径 / 焦距 / 焦比为 0 或像素尺寸为 None 时
    保持原值不动，避免把用户已填好的镜头参数清成 0。

    Args:
        gear: 项目 gear 字典（会被原地修改）
        preset: 预设 dict（find_by_name / find_by_key 的返回值）

    Returns:
        修改后的 gear 字典
    """
    if not isinstance(gear, dict) or not isinstance(preset, dict):
        return gear
    gear["camera_model"] = preset["name"]
    gear["sensor"] = preset.get("sensor") or ""
    ct = preset.get("camera_type")
    if ct:
        gear["camera_type"] = ct
    if preset.get("pixel_size"):
        gear["pixel_size"] = float(preset["pixel_size"])
    if preset.get("aperture"):
        gear["aperture"] = int(preset["aperture"])
    if preset.get("focal"):
        gear["focal"] = int(preset["focal"])
    if preset.get("f_ratio"):
        gear["f_ratio"] = float(preset["f_ratio"])
    if preset.get("filters"):
        gear["filters"] = list(preset["filters"])
    if preset.get("mount"):
        gear["mount"] = preset["mount"]
    if preset.get("guiding"):
        gear["guiding"] = preset["guiding"]
    # 智能望远镜：机身即望远镜
    if preset.get("kind") == "smart":
        gear["telescope"] = preset["name"]
    return gear


def preset_tip(preset):
    """悬停提示文本：分辨率 / 视场 / 输出格式 / 备注 / 来源。"""
    if not preset:
        return ""
    bits = []
    for label, key in ((t("分辨率"), "resolution"), (t("传感器"), "sensor"),
                       (t("视场"), "fov"), (t("输出"), "formats")):
        v = preset.get(key)
        if v:
            bits.append("%s：%s" % (label, v))
    if preset.get("note"):
        bits.append(preset["note"])
    if preset.get("source"):
        bits.append(t("规格来源：%s") % preset["source"])
    return "\n".join(bits)


if __name__ == "__main__":      # 自检：默认存在、字段完整、应用后参数正确
    d = default_preset()
    assert d is not None and d["name"] == "ZWO Seestar S30 Pro"
    assert d["pixel_size"] == 2.9 and d["aperture"] == 30
    assert d["focal"] == 160 and abs(d["f_ratio"] - 5.3) < 1e-9
    names = preset_names()
    assert len(names) == len(set(names)), t("预设名重复")
    g = {"pixel_size": 0.0, "aperture": 0, "focal": 0, "f_ratio": 0.0,
         "camera_type": "osc", "camera_model": "", "filters": [],
         "telescope": "", "mount": "", "guiding": "", "sensor": ""}
    apply_preset(g, d)
    assert g["camera_model"] == "ZWO Seestar S30 Pro"
    assert g["pixel_size"] == 2.9 and g["aperture"] == 30 and g["focal"] == 160
    assert g["telescope"] == "ZWO Seestar S30 Pro"
    # 独立相机不应改写望远镜名
    g2 = dict(g)
    apply_preset(g2, find_by_key("asi2600mm"))
    assert g2["telescope"] == "ZWO Seestar S30 Pro"
    assert g2["pixel_size"] == 3.76 and g2["aperture"] == 30   # 口径 0 = 不覆盖
    print(t("gear_presets selftest ok（%d 款预设，默认 %s）")
          % (len(all_presets()), d["name"]))
