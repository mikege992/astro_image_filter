# -*- coding: utf-8 -*-
"""v3.0.47 字节级编辑（project_lib_qt.py 是 CRLF，文本模式会吃掉 \\r\\n）。"""
import sys

P = r"H:\astro_image_filter\project_lib_qt.py"
b = open(P, "rb").read()
crlf = b.count(b"\r\n")
lf_only = b.count(b"\n") - crlf
print("before: size=%d crlf=%d lf_only=%d" % (len(b), crlf, lf_only))


def rep(old, new):
    global b
    o = old.encode("utf-8")
    n = new.encode("utf-8")
    c = b.count(o)
    if c != 1:
        print("FAIL count=%d for %r" % (c, o[:50]))
        sys.exit(1)
    b = b.replace(o, n)
    print("ok: %r -> %d bytes" % (o[:34], len(n)))


# ---------- 1. 版本号 ----------
rep('__version__ = "3.0.46"', '__version__ = "3.0.47"')

# ---------- 2. 修订记录 ----------
ANCHOR = "v3.0.46 2026-10-02  中卡高亮边改「悬停才显形 + 淡细边」（用户：「正中间最大的"
ENTRY = """v3.0.47 2026-10-02  新建项目：输出 / 过程目录默认取**原始素材目录**（用户：“项目详情页
  输出卡里的输出目录、过程目录都使用原始素材目录的位置”）：
  1. NewProjectDialog 收下素材目录后，new_project() 顺手把 output.dir 与
     output.process_dir 一并写成这个目录——新建完进详情页，两个框直接有值。
     此前二者留空，由引擎按「帧组首个亮帧所在文件夹」兜底，那个目录常常是素材
     目录下的 light 子目录，跟用户以为的素材目录并不是同一个。
  2. 只在**新建时**写一次：界面上仍然随便改、随便清空，打开详情页不回填，
     旧项目不受影响（留空的旧语义也照旧保留）。
"""
rep(ANCHOR, ENTRY.replace("\n", "\r\n") + ANCHOR)

# ---------- 3. new_project：两个目录取素材目录 ----------
OLD = ('        p["raw_dir"] = d["raw_dir"]                '
       '# 素材存放位置 → 帧组卡自动扫描\r\n')
NEW = OLD + (
    '        # v3.0.47：输出 / 过程目录默认取**原始素材目录**——用户要的是“成品就放\r\n'
    '        # 在素材目录里”，不是留空让引擎按帧组首个亮帧目录兜底。只在新建时写\r\n'
    '        # 一次；之后界面上改了或清空了都以界面为准，不再自动回填。\r\n'
    '        _raw = (d.get("raw_dir") or "").strip()\r\n'
    '        if _raw:\r\n'
    '            o = p.setdefault("output", {})\r\n'
    '            o["dir"] = _raw\r\n'
    '            o["process_dir"] = _raw\r\n'
)
rep(OLD, NEW)

open(P, "wb").write(b)
b2 = open(P, "rb").read()
print("after : size=%d crlf=%d lf_only=%d" % (len(b2), b2.count(b"\r\n"),
                                              b2.count(b"\n") - b2.count(b"\r\n")))
