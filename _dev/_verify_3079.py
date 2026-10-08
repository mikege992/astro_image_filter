# -*- coding: utf-8 -*-
"""v3.0.79 自动封面更新 —— 数据层判定验证（自造目录，不碰真实项目库）。用完即弃。"""
import os
import shutil
import sys
import tempfile

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
import project_model as pm   # noqa: E402

OK = []
BAD = []


def chk(cond, name):
    (OK if cond else BAD).append(name)
    print(("  [OK] " if cond else "  [!!] ") + name)


def touch(path, mtime):
    with open(path, "wb") as f:
        f.write(b"x")
    os.utime(path, (mtime, mtime))


base = tempfile.mkdtemp(prefix="astro3079_")
out = os.path.join(base, "out")
other = os.path.join(base, "other")
os.makedirs(out)
os.makedirs(other)

old_png = os.path.join(out, "stack_M31_120f_LP_20261006_120000.png")
new_png = os.path.join(out, "stack_g1_NGC 7000_150f_LP_20261006_123000.png")
new_fits = os.path.join(out, "stack_g1_NGC 7000_150f_LP_20261006_123000.fits")
raw_fit = os.path.join(out, "Light_0001.fit")            # 素材原帧（同目录）
export = os.path.join(out, "final_edit.jpg")             # 用户后期导出（非引擎命名）
foreign = os.path.join(other, "my_cover.jpg")            # 别处的自定义封面

touch(old_png, 1000.0)
touch(new_fits, 1500.0)
touch(new_png, 1600.0)
touch(raw_fit, 1700.0)
touch(export, 1800.0)
touch(foreign, 1900.0)

print("== 1. 命名识别 ==")
chk(pm.is_stack_product_file("stack_M31_120f_LP_20261006_120000.png"), "普通成品名")
chk(pm.is_stack_product_file("stack_g1_seg2_NGC 7000_150f_LP_20261006_123000_16bit.fits"),
    "分区 + 分段 + 16bit + fits")
chk(pm.is_stack_product_file("stack_C 33_3f_IRCUT_20260101_010101.tif"), "主体带空格")
chk(not pm.is_stack_product_file("Light_NGC 7000_60.0s_LP_20260529-003135.fit"),
    "素材原帧不算成品")
chk(not pm.is_stack_product_file("STACK_120frames_20261006_120000.png"),
    "旧格式不再算成品（v3.0.96 只认新）")
chk(not pm.is_stack_product_file("final_edit.jpg"), "后期导出图不算引擎成品")

proj = {"id": "p1", "name": "测试", "cover": "",
        "output": {"dir": out}}

print("== 2. 无自定义封面 → 用最新引擎命名预览图 ==")
act, p, why = pm.auto_cover_plan(proj)
chk(act == pm.COVER_ACTION_UPDATE, "action=update（%s）" % act)
chk(os.path.normcase(os.path.basename(p)) == os.path.normcase(os.path.basename(new_png)),
    "选中最新那张预览图（不是原帧 / 不是最新 mtime 的后期导出图）：%s"
    % os.path.basename(p))

print("== 3. 自定义封面=本项目上一轮堆栈出的图 → 跟随更新 ==")
proj2 = dict(proj)
proj2["cover"] = old_png
act2, _p2, why2 = pm.auto_cover_plan(proj2)
chk(act2 == pm.COVER_ACTION_UPDATE, "action=update（%s / %s）" % (act2, why2))

print("== 4. 自定义封面=从别处挑的图 → 保留不动 ==")
proj3 = dict(proj)
proj3["cover"] = foreign
act3, _p3, why3 = pm.auto_cover_plan(proj3)
chk(act3 == pm.COVER_ACTION_KEEP, "action=keep（%s / %s）" % (act3, why3))

print("== 5. 自定义封面文件已被删 → 交给自动 ==")
gone = os.path.join(other, "deleted.jpg")
proj4 = dict(proj)
proj4["cover"] = gone
act4, _p4, _w4 = pm.auto_cover_plan(proj4)
chk(act4 == pm.COVER_ACTION_UPDATE, "action=update（%s）" % act4)

print("== 6. 目录里没有引擎成品 → 跳过 ==")
empty = os.path.join(base, "empty")
os.makedirs(empty)
proj5 = {"id": "p5", "cover": "", "output": {"dir": empty}}
act5, _p5, why5 = pm.auto_cover_plan(proj5)
chk(act5 == pm.COVER_ACTION_SKIP, "action=skip（%s）" % why5)

print("== 7. 未设输出目录 → 不更新（已知边界） ==")
proj6 = {"id": "p6", "cover": "", "output": {"dir": ""}, "raw_dir": base}
act6, _p6, why6 = pm.auto_cover_plan(proj6)
chk(act6 == pm.COVER_ACTION_SKIP, "action=skip（%s）" % why6)

print("== 8. 坏输入不抛异常 ==")
for bad in (None, {}, {"cover": "x", "output": None}):
    try:
        pm.auto_cover_plan(bad)
        r = True
    except Exception as e:
        r = False
        print("     抛出：%r" % (e,))
    chk(r, "坏输入 %r 未抛异常" % (bad,))

shutil.rmtree(base, ignore_errors=True)
print("\n结果：%d 通过 / %d 失败" % (len(OK), len(BAD)))
if BAD:
    for b in BAD:
        print("  失败：" + b)
sys.exit(1 if BAD else 0)
