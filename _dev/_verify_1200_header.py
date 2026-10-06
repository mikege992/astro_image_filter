# -*- coding: utf-8 -*-
"""v1.20.0 验证：成品 FITS 头继承源帧天文卡。

覆盖：
  基础
    C1 源帧头能读全（read_header_cards）
    C2 真源帧继承到 RA/DEC/FOCALLEN/XPIXSZ 等关键卡
    C3 OBJECT 用源帧真值（不再是占位的 'stack'）
    C4 缺值的卡不硬编（造一个只有坐标、没焦距的帧）
    C5 源帧非 FITS / 不存在 → 返回 {}，不崩
  裁剪修正
    C6 crop=(0,0) 时不写 XORGSUBF/YORGSUBF
    C7 crop 非 0 时按偏移平移子帧原点
  派生卡
    C8 LIVETIME = EXPTIME × STACKCNT（走 run_stack 同一算法）
    C9 PROGRAM / STACKCNT 写入
  端到端
    C10 真堆栈 5 帧 → 成品头带齐天文卡，且数据仍正常
    C11 成品头保留原有软件参数卡（COLORTYP/NCOMBINE/KAPPA…）
    C12 真机源帧的所有关键卡与 Siril 参照帧对齐
"""
import glob
import os
import sys
import tempfile
import traceback

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import numpy as np                      # noqa: E402
import astro_stack as ast               # noqa: E402
from astropy.io import fits             # noqa: E402

OKN = FAILN = 0
REAL_DIR = r"I:\蝴蝶星云 马赛克\V2119 Cygni_sub"


def chk(name, cond, extra=""):
    global OKN, FAILN
    if cond:
        OKN += 1
        print("  PASS  %s" % name)
    else:
        FAILN += 1
        print("  FAIL  %s  %s" % (name, extra))


def mkfits(path, cards=None, shape=(12, 16)):
    hdu = fits.PrimaryHDU(np.zeros(shape, np.uint16))
    for k, v in (cards or {}).items():
        hdu.header[k] = v
    hdu.writeto(path, overwrite=True)
    return path


def main():
    real_frames = sorted(glob.glob(os.path.join(REAL_DIR, "L_*.fit")))
    have_real = len(real_frames) >= 2

    tmp = tempfile.mkdtemp(prefix="v1200_")

    print("--- 基础 ---")
    # C1
    if have_real:
        cards = ast.read_header_cards(real_frames[0])
        chk("C1 真源帧头读全（>20 卡）", len(cards) > 20, len(cards))
    else:
        chk("C1 真源帧头读全", False, "找不到真源帧")

    # C2
    if have_real:
        h = ast.inherit_astro_header(real_frames, 0, crop_xy=(0, 0))
        need = ["RA", "DEC", "FOCALLEN", "XPIXSZ", "YPIXSZ", "TELESCOP",
                "FILTER", "EXPTIME", "DATE-OBS", "SITELAT", "SITELONG",
                "OBJECT", "IMAGETYP"]
        miss = [k for k in need if k not in h]
        chk("C2 关键天文卡全部继承", not miss, "缺: %s" % miss)
        chk("C2 RA/DEC 值正确",
            abs(float(h["RA"]) - 307.300005) < 1e-4
            and abs(float(h["DEC"]) - 37.126667) < 1e-4, (h.get("RA"), h.get("DEC")))
        chk("C2 焦距/像素尺寸正确",
            float(h["FOCALLEN"]) == 160.0 and abs(float(h["XPIXSZ"]) - 2.9) < 1e-6,
            (h.get("FOCALLEN"), h.get("XPIXSZ")))

        # C3
        chk("C3 OBJECT 用源帧真值（非 'stack'）",
            str(h["OBJECT"]).strip() == "V2119 Cygni", h.get("OBJECT"))
    else:
        for n in ("C2 关键天文卡全部继承", "C2 RA/DEC 值正确",
                  "C2 焦距/像素尺寸正确", "C3 OBJECT 用源帧真值"):
            chk(n, False, "找不到真源帧")

    # C4 缺值不硬编
    p4 = mkfits(os.path.join(tmp, "c4.fit"),
                {"RA": 100.5, "DEC": -20.25, "OBJECT": "TestObj"})
    h4 = ast.inherit_astro_header([p4], 0, crop_xy=(0, 0))
    chk("C4 有值才写：RA/DEC/OBJECT 在",
        h4.get("RA") == 100.5 and h4.get("DEC") == -20.25
        and str(h4.get("OBJECT")).strip() == "TestObj", h4)
    chk("C4 无值不硬编：FOCALLEN/XPIXSZ 不在",
        "FOCALLEN" not in h4 and "XPIXSZ" not in h4, list(h4))

    # C5 读不到头
    p5 = os.path.join(tmp, "c5.fit")
    with open(p5, "wb") as f:
        f.write(b"NOT A FITS FILE" * 100)
    h5 = ast.inherit_astro_header([p5], 0, crop_xy=(0, 0))
    chk("C5 非 FITS 源帧 → 空 dict，不崩", h5 == {}, h5)
    h5b = ast.inherit_astro_header([os.path.join(tmp, "nope.fit")], 0)
    chk("C5b 源帧不存在 → 空 dict，不崩", h5b == {}, h5b)
    h5c = ast.inherit_astro_header([], 0)
    chk("C5c files 为空 → 空 dict", h5c == {}, h5c)
    h5d = ast.inherit_astro_header([p4], 99)
    chk("C5d ref_i 越界 → 空 dict", h5d == {}, h5d)

    print("--- 裁剪修正 ---")
    p6 = mkfits(os.path.join(tmp, "c6.fit"),
                {"RA": 50.0, "DEC": 10.0, "XORGSUBF": 0, "YORGSUBF": 0})
    h6 = ast.inherit_astro_header([p6], 0, crop_xy=(0, 0))
    chk("C6 不裁剪时不写子帧原点",
        "XORGSUBF" not in h6 and "YORGSUBF" not in h6, list(h6))

    p7 = mkfits(os.path.join(tmp, "c7.fit"),
                {"RA": 50.0, "DEC": 10.0, "XORGSUBF": 100, "YORGSUBF": 200})
    h7 = ast.inherit_astro_header([p7], 0, crop_xy=(37, 71))
    chk("C7 裁剪时按偏移平移子帧原点",
        int(h7.get("XORGSUBF", -1)) == 137 and int(h7.get("YORGSUBF", -1)) == 271,
        (h7.get("XORGSUBF"), h7.get("YORGSUBF")))
    p7b = mkfits(os.path.join(tmp, "c7b.fit"), {"RA": 50.0, "DEC": 10.0})
    h7b = ast.inherit_astro_header([p7b], 0, crop_xy=(10, 20))
    chk("C7b 源帧没记原点时按裁剪量填",
        int(h7b.get("XORGSUBF", -1)) == 10 and int(h7b.get("YORGSUBF", -1)) == 20,
        (h7b.get("XORGSUBF"), h7b.get("YORGSUBF")))

    print("--- 派生卡 ---")
    if have_real:
        h8 = ast.inherit_astro_header(real_frames, 0, crop_xy=(0, 0),
                                      stack_count=365,
                                      program="AstroImageFilter AstroStack 1.20.0")
        exp1 = float(h8.get("EXPTIME") or 0)
        # run_stack 里的算法：LIVETIME = 单帧 × 参与帧数
        live = exp1 * 365
        chk("C8 单帧曝光取到（60s）", exp1 == 60.0, exp1)
        chk("C8 LIVETIME 算法 = 60×365", abs(live - 21900.0) < 1e-6, live)
        chk("C9 STACKCNT 写入", int(h8.get("STACKCNT", 0)) == 365, h8.get("STACKCNT"))
        chk("C9 PROGRAM 写入",
            str(h8.get("PROGRAM", "")).startswith("AstroImageFilter"),
            h8.get("PROGRAM"))

    print("--- 端到端真堆栈 ---")
    if have_real:
        out_dir = os.path.join(tmp, "stack_out")
        os.makedirs(out_dir, exist_ok=True)
        logs = []
        prm = ast.default_params()
        prm["out_dir"] = out_dir
        prm["process_dir"] = os.path.join(tmp, "proc")
        prm["out_prefix"] = "T"
        prm["save_fits"] = True
        prm["save_png"] = False
        prm["save_report"] = False
        res = ast.run_stack(real_frames, prm, log=logs.append)
        chk("C10 堆栈成功", bool(res.get("ok")), res.get("error"))
        fp = res.get("out_fits") or ""
        chk("C10 FITS 已产出", bool(fp) and os.path.isfile(fp), fp)
        if fp:
            hh = fits.getheader(fp)
            got = {k: hh.get(k) for k in
                   ("RA", "DEC", "OBJECT", "FOCALLEN", "XPIXSZ", "YPIXSZ",
                    "TELESCOP", "FILTER", "EXPTIME", "LIVETIME", "STACKCNT",
                    "DATE-OBS", "SITELAT", "SITELONG", "IMAGETYP", "PROGRAM")}
            miss = [k for k, v in got.items() if v in (None, "")]
            chk("C10 成品头天文卡齐全", not miss, "缺: %s" % miss)
            chk("C10 成品 RA/DEC 与源帧一致",
                abs(float(hh["RA"]) - 307.300005) < 1e-4
                and abs(float(hh["DEC"]) - 37.126667) < 1e-4)
            chk("C10 成品 OBJECT = 源帧对象名",
                str(hh["OBJECT"]).strip() == "V2119 Cygni", hh.get("OBJECT"))
            chk("C10 LIVETIME = 60 × 参与帧数",
                abs(float(hh["LIVETIME"]) - 60.0 * int(hh["NCOMBINE"])) < 1e-6,
                (hh.get("LIVETIME"), hh.get("NCOMBINE")))
            chk("C11 原有软件参数卡保留",
                str(hh.get("COLORTYP", "")).strip() == "RGB"
                and int(hh.get("NCOMBINE", 0)) > 0
                and float(hh.get("KAPPA", 0)) > 0,
                {k: hh.get(k) for k in ("COLORTYP", "NCOMBINE", "KAPPA")})
            _d = fits.getdata(fp)
            chk("C11 数据仍可读（未被头改动影响）",
                _d.ndim == 3 and _d.shape[0] == 3 and _d.shape[1] > 1000,
                _d.shape)
            # C12 与 Siril 参照帧逐卡对齐
            siril = os.path.join(REAL_DIR, "r_L_stacked.fit")
            if os.path.isfile(siril):
                sh = fits.getheader(siril)
                diff = []
                for k in ("OBJECT", "FOCALLEN", "XPIXSZ", "YPIXSZ", "TELESCOP",
                          "FILTER", "EXPTIME", "SITELAT", "SITELONG",
                          "RA", "DEC", "IMAGETYP"):
                    a, b = sh.get(k), hh.get(k)
                    if a is None or b is None:
                        diff.append((k, a, b))
                        continue
                    try:
                        if abs(float(a) - float(b)) > 1e-4:
                            diff.append((k, a, b))
                    except (TypeError, ValueError):
                        if str(a).strip() != str(b).strip():
                            diff.append((k, a, b))
                chk("C12 与 Siril 参照帧逐卡对齐", not diff, diff)
    else:
        chk("C10~C12 端到端", False, "找不到真源帧")

    print("\n== %d PASS / %d FAIL ==" % (OKN, FAILN))
    return 1 if FAILN else 0


if __name__ == "__main__":
    sys.exit(main())
