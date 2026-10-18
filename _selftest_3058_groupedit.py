# -*- coding: utf-8 -*-
"""v3.1.58 手动合并 / 拆分护栏（`pm.merge_sessions` / `pm.split_session_into`）。

用户 2026-10-18 定：「这个功能是给用户更自由的对原始帧组进行划分」—— 合并/拆分
直接改写 `proj["sessions"]`，是**分组结果**层面的操作，写错了会让一键执行少叠/
多叠帧，所以锁三条最要紧的不变量：

  ① **帧不丢不重**：合并前后、拆分前后，总帧数守恒；同一帧不会出现在两个组里；
  ② **合并的画幅/滤镜闸门**：画幅或滤镜不一致必须返回错误（界面据此置灰按钮）；
  ③ **拆分按坐标**：两片天区的帧拆 2 组要拆成「各自一片」，不能按帧数硬切；
  ④ **一键执行不许重算**（v3.1.60）：`proj["sessions_manual"]` 为真时
     `stackable_groups()` 必须照 `sessions` 现有划分出图 —— 组数、顺序都不许被
     坐标聚簇改掉（真实 bug：图上刚合并完，一键执行又按旧坐标聚了一圈）。

不依赖真 FITS：坐标用 `_FAKE` 伪造（monkeypatch `grouping.frame_pointing`），
尺寸写进帧 dict 的 `naxis1/naxis2`（`group_key_of_frame` 会零 IO 直接用）。
"""
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import project_model as pm                      # noqa: E402
import project_model.grouping as G              # noqa: E402

_ok = 0
_all = 0
_FAKE = {}


def chk(name, cond, detail=""):
    global _ok, _all
    _all += 1
    if cond:
        _ok += 1
        print("  ok %2d  %s" % (_all, name))
    else:
        print("  FAIL   %s   %s" % (name, detail))


def _fake_pointing(path):
    """假的帧头读取：只认 `_FAKE` 里的坐标，视场固定 1.6°。"""
    v = _FAKE.get(str(path))
    if v is None:
        return None, None, 0.0, 0.0
    return v[0], v[1], 1.6, 1.6


def _fr(path, ra, dec, w=2160, h=3840, filt="LP", date="2026-10-01"):
    _FAKE[path] = (ra, dec)
    return {"path": path, "date": date, "filter": filt, "kind": "light",
            "naxis1": w, "naxis2": h, "name": os.path.basename(path)}


def _sess(frames, **kw):
    s = {"id": kw.get("id", "s1"), "kind": "light", "filter": kw.get("filter", "LP"),
         "exposure": 60.0, "gain": 200.0, "temp": 20.0,
         "size_text": kw.get("size_text", "2160×3840"),
         "date": kw.get("date", "2026-10-01"),
         "dir": kw.get("dir", "X:/a"), "open_dir": kw.get("dir", "X:/a"),
         "frames": frames, "count": len(frames), "note": ""}
    s.update(kw)
    return s


def main():
    G.frame_pointing = _fake_pointing          # 全靠伪造，不读盘

    print("=" * 72)
    print("v3.1.58 手动合并 / 拆分护栏")
    print("=" * 72)

    # ---------------- A. 合并 ----------------
    print("\n-- A. 合并 --")
    a = _sess([_fr("X:/a/A1", 0.0, 0.0), _fr("X:/a/A2", 0.01, 0.0),
               _fr("X:/a/A3", 0.02, 0.0)],
              id="sA", date="2026-10-01", dir="X:/a")
    b = _sess([_fr("X:/b/B1", 0.03, 0.0, date="2026-10-05"),
               _fr("X:/b/B2", 0.04, 0.0, date="2026-10-05")],
              id="sB", date="2026-10-05", dir="X:/b")
    ss = [a, b]
    out, err = pm.merge_sessions(ss, [0, 1])
    chk("同画幅同滤镜 → 允许合并", err == "", "err=%r" % err)
    chk("合并后只剩 1 组", len(out) == 1, "实测 %d" % len(out))
    chk("帧数相加（3+2=5）", out and out[0]["count"] == 5,
        "实测 %r" % (out[0].get("count") if out else None))
    chk("帧不丢：路径集合 = 两组之和",
        out and {os.path.basename(f["path"]) for f in out[0]["frames"]}
        == {"A1", "A2", "A3", "B1", "B2"})
    chk("日期变成区间（10-01~10-05）", out and out[0].get("date") == "2026-10-01~2026-10-05",
        "实测 %r" % (out[0].get("date") if out else None))
    chk("跨目录写成「A 等 2 个文件夹」",
        out and str(out[0].get("dir") or "").endswith("等 2 个文件夹"),
        "实测 %r" % (out[0].get("dir") if out else None))
    chk("note 记了「手动合并」", out and "手动合并" in str(out[0].get("note") or ""))

    # 同一帧被算进两组 → 只留一份
    dup = _sess([_fr("A1", 0.0, 0.0), _fr("A2", 0.01, 0.0)], id="sD1")
    dup2 = _sess([_fr("A2", 0.01, 0.0), _fr("A3", 0.02, 0.0)], id="sD2")
    out2, err2 = pm.merge_sessions([dup, dup2], [0, 1])
    chk("重复帧只留一份（2+2 含 1 重复 → 3）",
        err2 == "" and out2 and out2[0]["count"] == 3,
        "err=%r n=%r" % (err2, out2[0].get("count") if out2 else None))

    # 画幅不同 → 拒绝
    c = _sess([_fr("C1", 0.0, 0.0, w=1080, h=1920)], id="sC", size_text="1080×1920")
    out3, err3 = pm.merge_sessions([a, c], [0, 1])
    chk("画幅不同 → 拒绝并给出原因", bool(err3) and "画幅" in err3, "err=%r" % err3)
    chk("被拒时原 sessions 原样返回", len(out3) == 2, "实测 %d" % len(out3))

    # 滤镜不同 → 拒绝
    d = _sess([_fr("D1", 0.0, 0.0, filt="IRCUT")], id="sE", filter="IRCUT")
    out4, err4 = pm.merge_sessions([a, d], [0, 1])
    chk("滤镜不同 → 拒绝并给出原因", bool(err4) and "滤镜" in err4, "err=%r" % err4)

    # 只选 1 组 → 拒绝
    _out5, err5 = pm.merge_sessions([a, b], [0])
    chk("只选 1 组 → 拒绝", bool(err5), "err=%r" % err5)

    # ---------------- B. 拆分 ----------------
    print("\n-- B. 拆分 --")
    two = _sess([_fr("P1", 0.0, 0.0), _fr("P2", 0.01, 0.0), _fr("P3", 0.02, 0.0),
                 _fr("Q1", 5.0, 5.0), _fr("Q2", 5.01, 5.0), _fr("Q3", 5.02, 5.0)],
                id="sT")
    out6, err6 = pm.split_session_into(two, 2, tol_pct=50)
    chk("两片天区的组拆 2 组 → 成功", err6 == "", "err=%r" % err6)
    chk("拆成 2 组", len(out6) == 2, "实测 %d" % len(out6))
    chk("帧数守恒（3+3=6）", sum(x["count"] for x in out6) == 6,
        "实测 %r" % [x["count"] for x in out6])
    chk("按坐标拆：两组各占一片（P / Q 不混）",
        {f["path"] for f in out6[0]["frames"]} in ({"P1", "P2", "P3"}, {"Q1", "Q2", "Q3"})
        and {f["path"] for f in out6[1]["frames"]} in ({"P1", "P2", "P3"},
                                                       {"Q1", "Q2", "Q3"}),
        "实测 %r" % [[f["path"] for f in x["frames"]] for x in out6])
    chk("每组的 note 写了「手动拆分」",
        all("手动拆分" in str(x.get("note") or "") for x in out6))
    chk("拆出来的 id 不重复", len({x.get("id") for x in out6}) == 2,
        "实测 %r" % [x.get("id") for x in out6])

    _out7, err7 = pm.split_session_into(two, 9, tol_pct=50)
    chk("要拆的组数多于帧数 → 拒绝", bool(err7), "err=%r" % err7)
    _out8, err8 = pm.split_session_into(two, 1, tol_pct=50)
    chk("拆 1 组 → 拒绝", bool(err8), "err=%r" % err8)

    # 一片天区硬要拆 2 组：允许（用户要自由划分），但必须帧数守恒
    one = _sess([_fr("R%d" % i, 0.0 + 0.001 * i, 0.0) for i in range(6)], id="sR")
    out9, err9 = pm.split_session_into(one, 2, tol_pct=50)
    chk("同一片天区也能拆（用户要自由划分）", err9 == "", "err=%r" % err9)
    chk("同片拆分帧数守恒", err9 or sum(x["count"] for x in out9) == 6,
        "实测 %r" % ([x["count"] for x in out9] if not err9 else err9))

    # ---------------- C. 合并后再拆回 ----------------
    print("\n-- C. 合并 → 拆回 --")
    m, e = pm.merge_sessions([a, b], [0, 1])
    back, e2 = pm.split_session_into(m[0], 2, tol_pct=50) if not e else ([], e)
    chk("合并 5 帧再拆 2 组 → 帧数守恒",
        e2 == "" and sum(x["count"] for x in back) == 5,
        "err=%r n=%r" % (e2, [x["count"] for x in back] if not e2 else None))

    # ---------------- D. 一键执行不得重算手动划分（v3.1.60） ----------------
    # 真实踩到的 bug：图上合并 / 拆完，一键执行又按坐标聚一遍，手动划分白改。
    # 判据＝`proj["sessions_manual"]` 为真时，`stackable_groups()` **不许**再调
    # `split_sessions_by_pointing()`，也不许按帧数重排。
    print("\n-- D. 一键执行尊重手动划分 --")
    import pipeline_runner as pr
    # 关键造数据：两组坐标**贴在一起**（自动算法必然把它们并成 1 片）、且第 2 组
    # 帧数更多（自动分支按帧数降序重排会把顺序颠倒）。于是「误走自动分支」时
    # 组数和顺序**双双**对不上，护栏不会假绿。
    d1 = _sess([_fr("X:/d/D1", 0.0, 0.0)], id="sD1",
               size_key=(2160, 3840))
    d2 = _sess([_fr("X:/d/D2", 0.001, 0.0), _fr("X:/d/D3", 0.002, 0.0),
                _fr("X:/d/D4", 0.003, 0.0)], id="sD2", size_key=(2160, 3840))
    dark = _sess([_fr("X:/d/K1", 0.0, 0.0)], id="sK", kind="dark",
                 size_key=(2160, 3840))
    g_manual = pr.stackable_groups({"sessions": [d1, d2, dark],
                                    "sessions_manual": True})
    chk("手动划分：按 2 组出图（暗场不参与）", len(g_manual) == 2,
        "实测 %d" % len(g_manual))
    chk("手动划分：顺序照帧组表（D1 那组在前）",
        bool(g_manual) and os.path.basename(g_manual[0]["frames"][0]) == "D1",
        "实测 %r" % ([os.path.basename(g["frames"][0]) for g in g_manual]
                     if g_manual else None))
    chk("手动划分：只剩 1 组也照样出（不退整目录）",
        len(pr.stackable_groups({"sessions": [d1],
                                 "sessions_manual": True})) == 1)
    chk("没手动过：单组仍退回整目录（老行为不变）",
        pr.stackable_groups({"sessions": [d1]}) == [])
    chk("手动划分：note 不瞎报 RA 0.000",
        bool(g_manual) and "RA 0.000" not in g_manual[0]["note"],
        "实测 %r" % (g_manual[0]["note"] if g_manual else None))

    print("\n" + "=" * 72)
    print("结果：%d / %d" % (_ok, _all))
    print("=" * 72)
    return 0 if _ok == _all else 1


if __name__ == "__main__":
    sys.exit(main())
