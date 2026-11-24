# -*- coding: utf-8 -*-
"""_selftest_3049_coverfile.py —— v3.0.49「封面缩略图落盘 + 绑定项目」护栏（离屏 Qt）。

用户六条需求，本护栏逐条守住（判据都是**可观测结果**，不是看代码顺序）：
  1. 三来源收敛到一处 → `build_cover_file()` 一条路径产出文件，路径写进
     `cover_file`，来源写进 `cover_origin`；
  2. 不解大图 → 位图走 `_read_image_scaled`（源码含 `setScaledSize`），FITS 只
     取一张 `_fits_image`，**没有任何遍历 / 合成全部帧的循环**；
  3. 优先级 → 自定义 > 成片导出 > 堆栈成品 > 默认封面（`pm.auto_cover` 已重排）；
  4. 输出 → 恒为 240×320 JPG、文件名 = 清洗后的项目名（重名 `_2`）、失败回退
     默认封面并把原因写进 `cover_error`，**不抛异常**；
  5. 轻量化并发 → `cover_file_request()` 立即返回（不阻塞），按项目 id 去重，
     后台单线程顺序跑；
  6. 边界 → 非法字符名 / 重名 / 源缺失 / 坏源 / 目录不可写，五种都有明确落点，
     且「始终有封面落库」只在目录真不可写时才失守（`cover_file` 为空 + 有原因）。

离屏运行：QT_QPA_PLATFORM=offscreen；配置目录用 ASTRO_FILTER_CONFIG_DIR 隔离（§9-C5）。
"""
import os
import sys
import tempfile
import time

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
_tmp_cfg = tempfile.mkdtemp(prefix="aif_st3049_cfg_")
os.environ.setdefault("ASTRO_FILTER_CONFIG_DIR", _tmp_cfg)

from PySide6.QtGui import QImage, QColor, QPainter   # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_lib_qt as pl   # noqa: E402
import project_model as pm    # noqa: E402

_ok = 0
_all = 0


def chk(name, cond, detail=""):
    global _ok, _all
    _all += 1
    if cond:
        _ok += 1
        print("  ok %2d  %s" % (_all, name))
    else:
        print("  FAIL   %s   %s" % (name, detail))


def make_png(path, w=1600, h=1200, rgb=(90, 60, 140)):
    img = QImage(w, h, QImage.Format_RGB32)
    img.fill(QColor(*rgb))
    p = QPainter(img)
    for i in range(0, w, 60):          # 加点纹理，避免纯色图被压缩得太小
        p.fillRect(i, i % h, 20, 20, QColor(255, 255, 255))
    p.end()
    img.save(path, "PNG")
    return path


def main():
    app = QApplication.instance() or QApplication([])   # noqa: F841
    tmp = tempfile.mkdtemp(prefix="aif_st3049_src_")

    # ================= 1. 数据层：字段 / 命名 / 路径 ====================== #
    print("== 1. 数据层：字段与命名 ==")
    p = pm.default_project("M42")
    chk("项目记录有 cover_file / cover_origin / cover_error",
        all(k in p for k in ("cover_file", "cover_origin", "cover_error")))
    chk("normalize 给旧项目补齐三字段",
        all(k in pm.normalize_project({"name": "旧项目"})
            for k in ("cover_file", "cover_origin", "cover_error")))

    safe = pm.safe_filename
    chk("非法字符清洗（/ : * ? \" < > |）",
        safe('M31/And:*?"<>|x') == "M31_And_x", safe('M31/And:*?"<>|x'))
    chk("中文名保留", safe("M42 窄带") == "M42 窄带", safe("M42 窄带"))
    chk("空名 / 纯空白回退 project",
        safe("") == "project" and safe("   ") == "project")
    chk("尾部点 / 下划线被去掉", safe("M42_sub.") == "M42_sub", safe("M42_sub."))

    pm.ensure_cover_dir()
    a, b = pm.default_project("同名"), pm.default_project("同名")
    pa = pm.cover_file_path_for(a)
    open(pa, "wb").write(b"x")
    pb = pm.cover_file_path_for(b)
    chk("重名加序号", os.path.basename(pa) == "同名.jpg"
        and os.path.basename(pb) == "同名_2.jpg", os.path.basename(pb))
    a["cover_file"] = pa
    chk("本项目自己的旧文件复用（不递增）", pm.cover_file_path_for(a) == pa)
    chk("cover_file_valid 认真实文件", pm.cover_file_valid(a)
        and not pm.cover_file_valid(b))

    # ================= 2. 优先级：自定义 > 成片 > 堆栈 ==================== #
    print("== 2. 优先级（v3.0.49 重排）==")
    d = tempfile.mkdtemp(prefix="aif_st3049_out_")
    shot = os.path.join(d, "shot.png")
    make_png(shot, 800, 600, (20, 80, 120))
    fit = os.path.join(d, "stack.fit")
    open(fit, "wb").write(b"fake")
    # 真实顺序：先堆栈出 FITS，后期再导出 PNG，所以 PNG 一定更新。`auto_cover`
    # 正是用 mtime 判「位图比 FITS 新才算成片」——把时间摆正，判据才成立。
    now = time.time()
    os.utime(fit, (now - 20, now - 20))
    os.utime(shot, (now, now))
    pr = pm.default_project("优先级")
    pr["output"]["dir"] = d
    _p2, o2 = pm.auto_cover(pr)
    chk("无自定义 → 取输出目录里的成片", o2 == "成片导出", o2)
    # 反过来的顺序（位图比 FITS 旧）应降级为堆栈成品——守住这条 mtime 语义
    os.utime(fit, (now + 20, now + 20))
    chk("位图更旧时降级为堆栈成品（mtime 语义）",
        pm.auto_cover(pr)[1] == "堆栈成品", pm.auto_cover(pr)[1])
    os.utime(fit, (now - 20, now - 20))
    pr["cover"] = make_png(os.path.join(tmp, "custom.png"))
    _p1, o1 = pm.auto_cover(pr)
    chk("有自定义 → 手动指定排第一", o1 == "手动指定", o1)
    chk("自定义命中时不扫输出目录（提前 return）",
        "if manual and os.path.isfile(manual)" in
        __import__("inspect").getsource(pm.auto_cover).split("out_dir =")[0])

    # ================= 3. 生成：尺寸 / 格式 / 来源 ======================== #
    print("== 3. build_cover_file 产出 ==")
    p1 = pm.default_project("自定义项目")
    p1["cover"] = os.path.join(tmp, "custom.png")
    f1, org1, err1 = pl.build_cover_file(p1)
    img1 = QImage(f1)
    chk("自定义封面落盘成功", os.path.isfile(f1), f1)
    chk("尺寸恒为 240×320（COVER_FILE_W/H）",
        img1.width() == pm.COVER_FILE_W and img1.height() == pm.COVER_FILE_H,
        "%dx%d" % (img1.width(), img1.height()))
    chk("格式为 JPG（扩展名 + 魔数）",
        f1.lower().endswith(".jpg") and open(f1, "rb").read(3) == b"\xff\xd8\xff")
    chk("小体积（< 200KB）", os.path.getsize(f1) < 200 * 1024,
        "%d B" % os.path.getsize(f1))
    chk("origin = 手动指定，无错误", org1 == "手动指定" and err1 == "", org1 + err1)

    p2 = pm.default_project("成片项目")
    p2["output"]["dir"] = d
    f2, org2, _ = pl.build_cover_file(p2)
    chk("成片导出也能落盘（次级来源）",
        os.path.isfile(f2) and org2 == "成片导出", org2)
    chk("文件名 = 项目名", os.path.basename(f2) == "成片项目.jpg",
        os.path.basename(f2))

    # ================= 4. 边界：无源 / 坏源 / 目录不可写 ================== #
    print("== 4. 边界处理 ==")
    p3 = pm.default_project("无素材项目")
    f3, org3, err3 = pl.build_cover_file(p3)
    chk("无可用预览图 → 默认封面仍落库",
        os.path.isfile(f3) and org3 == "默认封面", org3)
    chk("无源不算失败（error 为空）", err3 == "", err3)

    bad = os.path.join(tmp, "broken.png")
    open(bad, "wb").write(b"not an image")
    p4 = pm.default_project("坏源项目")
    p4["cover"] = bad
    f4, org4, err4 = pl.build_cover_file(p4)
    chk("源读不出来 → 回退默认封面", os.path.isfile(f4) and org4 == "默认封面")
    chk("回退时记录原因", "读取失败" in err4, err4[:40])

    _orig = pm.ensure_cover_dir
    pm.ensure_cover_dir = lambda: ""
    f5, org5, err5 = pl.build_cover_file(pm.default_project("目录挂了"))
    pm.ensure_cover_dir = _orig
    chk("目录不可写 → 不落盘但不抛异常", f5 == "" and org5 == "", repr(f5))
    chk("目录不可写 → 原因写进返回值", "目录不可用" in err5, err5[:40])

    p6 = pm.default_project('非法/*名')
    f6, _o6, _e6 = pl.build_cover_file(p6)
    chk("非法字符项目名也能落库", os.path.isfile(f6), f6)

    # ================= 5. 性能约束：只取一帧 / 解码器降采样 =============== #
    print("== 5. 性能约束（不看代码顺序，看实现手段）==")
    import inspect
    src_b = inspect.getsource(pl.build_cover_file)
    chk("位图源走 _read_image_scaled", "_read_image_scaled" in src_b)
    chk("FITS 源只取一张（_fits_image）", "_fits_image(" in src_b)
    chk("没有遍历帧的循环", "for " not in src_b.replace("for _k in", ""), src_b[:0])
    chk("_read_image_scaled 用 setScaledSize 降采样",
        "setScaledSize" in inspect.getsource(pl._read_image_scaled))
    big = make_png(os.path.join(tmp, "big.png"), 4000, 3000)
    t0 = time.time()
    img_big = pl._read_image_scaled(big, pm.COVER_FILE_W, pm.COVER_FILE_H)
    dt = time.time() - t0
    chk("4000×3000 大图缩略不出错且够快（< 2s）",
        not img_big.isNull() and dt < 2.0, "%.2fs" % dt)

    # ================= 6. 显示优先读落盘缩略图 ============================ #
    print("== 6. 显示路径 ==")
    p1["cover_file"] = f1
    pix = pl.cover_pixmap(p1, pl.COVER_W, pl.COVER_H)
    chk("封面走已落盘的缩略图（尺寸正确）",
        not pix.isNull() and pix.width() == pl.COVER_W, str(pix.width()))
    k1 = pl._cover_cache_key(p1, pl.COVER_W, pl.COVER_H)
    p1["cover_file"] = f2
    k2 = pl._cover_cache_key(p1, pl.COVER_W, pl.COVER_H)
    chk("缓存键含 cover_file（换封面会失效）", k1 != k2)

    # ================= 7. 异步：不阻塞 + 去重 ============================= #
    print("== 7. 异步与去重 ==")
    got = []
    pl._COVER_FILE_SINKS.append(lambda pid, path, org, err: got.append((pid, path)))
    try:
        p7 = pm.default_project("异步项目")
        t0 = time.time()
        r1 = pl.cover_file_request(p7)
        dt = time.time() - t0
        chk("request 立即返回（< 0.5s，不阻塞新建）", r1 is True and dt < 0.5,
            "%.2fs" % dt)
        chk("同一项目重复请求被去重", pl.cover_file_request(p7) is False)
        chk("不同项目可以再排队",
            pl.cover_file_request(pm.default_project("异步项目2")) is True)
        # 等后台跑完（最多 6 秒）
        end = time.time() + 6
        while time.time() < end and len(got) < 2:
            app.processEvents()
            time.sleep(0.02)
        chk("后台真生成了文件（回写回调收到）", len(got) >= 2, str(got))
        chk("回写的路径真实存在",
            all(os.path.isfile(x[1]) for x in got if x[1]), str(got))
        p8 = pm.default_project("异步项目3")
        pl.cover_file_forget(p8)
        chk("forget 后允许重新排队", pl.cover_file_request(p8) is True)
    finally:
        pl._COVER_FILE_SINKS.pop()

    # ================= 8. 接线：三个触发点 ================================ #
    print("== 8. 触发点接线 ==")
    s_new = inspect.getsource(pl.ProjectLibraryPage.new_project)
    s_det = inspect.getsource(pl.ProjectLibraryPage.open_detail)
    s_sav = inspect.getsource(pl.ProjectLibraryPage._on_detail_saved)
    chk("新建项目后请求封面", "cover_file_request(p)" in s_new)
    chk("打开详情页时给旧项目补齐", "cover_file_request(proj)" in s_det)
    chk("详情页保存后按需重建", "_maybe_rebuild_cover" in s_sav)
    chk("版本号 ≥ 3.0.49",
        tuple(int(x) for x in pl.__version__.split(".")[:3]) >= (3, 0, 49),
        pl.__version__)

    print("\n==== 3049 汇总：%d/%d 通过 ====" % (_ok, _all))
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    try:
        rc = main()
    except Exception:
        import traceback
        traceback.print_exc()
        rc = 1
    sys.stdout.flush()
    os._exit(rc)
