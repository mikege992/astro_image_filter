"""GHT（广义双曲拉伸）数学层 —— 逐行移植 Siril master ``src/filters/ght.c``。

覆盖范围（括号内为 C 源码位置）：
* ``GHTsetup()`` 五个拉伸类型的全部分支系数（ght.c:60-277）：
  PAYNE_NORMAL 四族（B=-1 对数 / B<0 广义幂 / B=0 指数 / B>0 幂律）、
  PAYNE_INVERSE 同样四族、ASINH、INVASINH、LINEAR；
* ``GHT()`` 标量求值（ght.c:279-346，供自检与 LUT）；
* ``apply_linked_ght_to_fits()`` 的路由（ght.c:909-923）：
  单通道 / LINEAR / COL_INDEP 走逐通道路径，COL_HUMANLUM、COL_EVENLUM 走亮度
  路径（带四种裁剪），COL_SAT 走 HSL 饱和度路径；
* 亮度路径的 CLIP / RGBBLEND / RESCALE / RESCALEGLOBAL 四种裁剪
  （ght.c:492-598）；
* ``rgbblend()``（arithm.h:66-114）与 HSL 往返（colors.c:294-343，SAT 用）。

与 C 的差异（均为有意为之，逐条说明）：
1. **D 用用户值（0~10）传入**，内部按 Siril 的 ``params->D = expm1(D)`` 换算
   （command.c:3534 与 g4_histogram.c:1951 双重确认）。节点滑杆显示的就是用户值。
2. **输出统一夹到 [0,1]**。C 的 indep 路径与 lum 路径的 RGBBLEND/RESCALEGLOBAL
   都不夹；本模块产物契约是 0~1 浮点 FITS（见 stretch_io），故在出口统一夹。
3. master 的 ``GHT_DISPATCH`` 宏没有 LINEAR 分支（colour 路径会掉进 inversinh
   求值），但 ``apply_linked_ght_to_fits`` 的路由保证 LINEAR 永远走 indep 路径，
   该 bug 不可达。本模块同样显式处理 LINEAR，不复刻这个坑。
4. C 的 ``do_channel``（只拉伸 R/G/B 某几个通道）是 GUI 特性，本模块不做——
   四节点一律拉伸全部通道。
5. **除法一律走 ``_cdiv()``**：C 的 ``1.f/0.f`` 得 inf、``0.f/0.f`` 得 nan，
   都不抛；Python 的 float 除法会抛 ``ZeroDivisionError`` 直接把节点炸掉
   （v0.9.38 自检踩到：invght + D=8 + B=0 时 ``exp(-D*(HP-SP))`` 下溢成 0）。
   有限除数下两者逐位相同（都是 IEEE 双精度除法）。
6. **出口把 NaN/inf 收尾**（``_sanitize``）：极端参数下 siril 自己会吐 NaN
   （实测 x=1.0 的像素存回 FITS 就是 NaN），我们不跟着吐——NaN 会污染下游
   节点。有限值区间与 siril 逐元素一致。
7. **亮度路径按浮点算，不复刻 siril 的 16 位量化**：siril 对 16 位彩图 +
   COL_HUMANLUM 走 ``apply_linked_ght_to_Wbuf_lum``（ght_single_image_hook →
   apply_linked_ght_to_fits 的路由确认）：先把加权亮度 ``fbar`` 四舍五入到
   16 位整数、查 WORD LUT、再 ``stretch_factor=(float)sfbar/(float)fbar``。
   SP 拐点附近曲线斜率 ≈17，±0.5/65535 的量化误差被这个除法放大——实测
   与 siril 最大偏差 10.5 LSB（D=3 B=6 human）、D=5 时最坏 38 LSB。本模块
   对应 siril 的浮点路径 ``apply_linked_ght_to_fbuf_lum``（DATA_FLOAT 才走，
   不量化）逐行实现；自检里 WORD 路径仿真与 siril 输出逐像素一致（diff=0），
   证明差异全部来自 siril 的量化而非移植错误。32 位浮点输入下 siril 自己也
   走浮点路径，与本模块完全一致。
"""

import math

import numpy as np

# ── 枚举（ght.h） ──────────────────────────────────────────────────────────
STRETCH_PAYNE_NORMAL = 0
STRETCH_PAYNE_INVERSE = 1
STRETCH_ASINH = 2
STRETCH_INVASINH = 3
STRETCH_LINEAR = 4

COL_INDEP = 0
COL_HUMANLUM = 1
COL_EVENLUM = 2
COL_SAT = 3

CLIP = 0
RESCALE = 1
RESCALEGLOBAL = 2
RGBBLEND = 3

#: ght_compute_params 的全部系数（ght.h:31-33）。未用到的分支保持 0。
_FIELDS = ("qlp", "q0", "qwp", "q1", "q", "b1", "a1",
           "a2", "b2", "c2", "d2", "e2",
           "a3", "b3", "c3", "d3", "e3",
           "a4", "b4", "LPT", "SPT", "HPT")

#: 分块处理的像素数（45M 像素的大图也不会一次性铺满内存）
CHUNK = 1 << 21

_FLT_MIN = float(np.finfo(np.float32).tiny)


def _cdiv(a, b):
    """``a / b``，照 C 的口径：除数为 0 时给 inf/nan，不像 Python 抛异常。

    Siril 用 C float 算，``1.f / 0.f`` 得 inf、``0.f / 0.f`` 得 nan，都不抛。
    Python 的 float 除法会抛 ``ZeroDivisionError`` 直接把节点炸掉——v0.9.38
    自检踩到：invght（PAYNE 逆）+ D=8 + B=0 时 ``exp(-D*(HP-SP))`` 下溢成 0，
    ``a4``/``b4`` 两行就抛了。有限除数下两者逐位相同（都是 IEEE 双精度除法），
    所以全模块的除法统一走这里，行为与 C 一致。

    标量进、标量出（Python float）；数组进、数组出（ndarray）。向量化求值
    （``_ght_core``）里 ``x`` 是整段像素，也走这条，同样不抛。
    """
    a = np.asarray(a, dtype=np.float64)
    b = np.asarray(b, dtype=np.float64)
    with np.errstate(divide="ignore", invalid="ignore"):
        r = a / b
    return float(r) if r.ndim == 0 else r


# ── GHTsetup ───────────────────────────────────────────────────────────────
def ght_setup(B, D_user, LP, SP, HP, stretchtype):
    """按用户参数算变换系数。

    Args:
        B: 用户值（-15~15；|B|<1e-3 时 Siril 归零，这里原样传，调用方负责）。
        D_user: 用户值（0~10）。内部 ``D = expm1(D_user)``。
        LP/SP/HP: 用户值（0~1，约束 0<=LP<=SP<=HP<=1）。
        stretchtype: 五个 STRETCH_* 之一。

    Returns:
        dict：``_FIELDS`` 里的每个系数（未用到的为 0.0）。
    """
    D = math.expm1(D_user)  # command.c:3534 / g4_histogram.c:1951
    c = dict.fromkeys(_FIELDS, 0.0)
    if D == 0.0 or stretchtype == STRETCH_LINEAR:
        # ght.c:61-64 —— D=0 或线性：全部系数清零，求值侧走恒等/线性分支
        return c

    if stretchtype == STRETCH_PAYNE_NORMAL:
        if B == -1.0:
            # ght.c:66-83（B=-1 对数族，公式不出现 B）
            c["qlp"] = -1.0 * math.log1p(D * (SP - LP))
            c["q0"] = c["qlp"] - _cdiv(D * LP, 1.0 + D * (SP - LP))
            c["qwp"] = math.log1p(D * (HP - SP))
            c["q1"] = c["qwp"] + _cdiv(D * (1.0 - HP), 1.0 + D * (HP - SP))
            c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
            c["b1"] = _cdiv(1.0 + D * (SP - LP), D * c["q"])
            c["a2"] = (-c["q0"]) * c["q"]
            c["b2"] = -c["q"]
            c["c2"] = 1.0 + D * SP
            c["d2"] = -D
            c["a3"] = (-c["q0"]) * c["q"]
            c["b3"] = c["q"]
            c["c3"] = 1.0 - D * SP
            c["d3"] = D
            c["a4"] = (c["qwp"] - c["q0"] - D * HP / (1.0 + D * (HP - SP))) * c["q"]
            c["b4"] = c["q"] * D / (1.0 + D * (HP - SP))
        elif B < 0.0:
            # ght.c:84-103（B<0 广义幂族；C 在这里把 B 取负后使用）
            B = -B
            c["qlp"] = _cdiv(1.0 - pow(1.0 + D * B * (SP - LP), _cdiv(B - 1.0, B)), B - 1.0)
            c["q0"] = c["qlp"] - D * LP * pow(1.0 + D * B * (SP - LP), _cdiv(-1.0, B))
            c["qwp"] = _cdiv(pow(1.0 + D * B * (HP - SP), _cdiv(B - 1.0, B)) - 1.0, B - 1.0)
            c["q1"] = c["qwp"] + D * (1.0 - HP) * pow(1.0 + D * B * (HP - SP), _cdiv(-1.0, B))
            c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
            c["b1"] = D * pow(1.0 + D * B * (SP - LP), _cdiv(-1.0, B)) * c["q"]
            c["a2"] = (_cdiv(1.0, B - 1.0) - c["q0"]) * c["q"]
            c["b2"] = _cdiv(-c["q"], B - 1.0)
            c["c2"] = 1.0 + D * B * SP
            c["d2"] = -D * B
            c["e2"] = _cdiv(B - 1.0, B)
            c["a3"] = (_cdiv(-1.0, B - 1.0) - c["q0"]) * c["q"]
            c["b3"] = _cdiv(c["q"], B - 1.0)
            c["c3"] = 1.0 - D * B * SP
            c["d3"] = D * B
            c["e3"] = _cdiv(B - 1.0, B)
            c["a4"] = (c["qwp"] - c["q0"]
                       - D * HP * pow(1.0 + D * B * (HP - SP), _cdiv(-1.0, B))) * c["q"]
            c["b4"] = D * pow(1.0 + D * B * (HP - SP), _cdiv(-1.0, B)) * c["q"]
        elif B == 0.0:
            # ght.c:104-121（B=0 指数族）
            c["qlp"] = math.exp(-D * (SP - LP))
            c["q0"] = c["qlp"] - D * LP * math.exp(-D * (SP - LP))
            c["qwp"] = 2.0 - math.exp(-D * (HP - SP))
            c["q1"] = c["qwp"] + D * (1.0 - HP) * math.exp(-D * (HP - SP))
            c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
            c["a1"] = 0.0
            c["b1"] = D * math.exp(-D * (SP - LP)) * c["q"]
            c["a2"] = -c["q0"] * c["q"]
            c["b2"] = c["q"]
            c["c2"] = -D * SP
            c["d2"] = D
            c["a3"] = (2.0 - c["q0"]) * c["q"]
            c["b3"] = -c["q"]
            c["c3"] = D * SP
            c["d3"] = -D
            c["a4"] = (c["qwp"] - c["q0"] - D * HP * math.exp(-D * (HP - SP))) * c["q"]
            c["b4"] = D * math.exp(-D * (HP - SP)) * c["q"]
        else:
            # ght.c:122-140（B>0 幂律族）
            c["qlp"] = pow(1.0 + D * B * (SP - LP), _cdiv(-1.0, B))
            c["q0"] = c["qlp"] - D * LP * pow(1.0 + D * B * (SP - LP), _cdiv(-(1.0 + B), B))
            c["qwp"] = 2.0 - pow(1.0 + D * B * (HP - SP), _cdiv(-1.0, B))
            c["q1"] = c["qwp"] + D * (1.0 - HP) * pow(1.0 + D * B * (HP - SP), _cdiv(-(1.0 + B), B))
            c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
            c["b1"] = D * pow(1.0 + D * B * (SP - LP), _cdiv(-(1.0 + B), B)) * c["q"]
            c["a2"] = -c["q0"] * c["q"]
            c["b2"] = c["q"]
            c["c2"] = 1.0 + D * B * SP
            c["d2"] = -D * B
            c["e2"] = _cdiv(-1.0, B)
            c["a3"] = (2.0 - c["q0"]) * c["q"]
            c["b3"] = -c["q"]
            c["c3"] = 1.0 - D * B * SP
            c["d3"] = D * B
            c["e3"] = _cdiv(-1.0, B)
            c["a4"] = (c["qwp"] - c["q0"]
                       - D * HP * pow(1.0 + D * B * (HP - SP), _cdiv(-(B + 1.0), B))) * c["q"]
            c["b4"] = D * pow(1.0 + D * B * (HP - SP), _cdiv(-(B + 1.0), B)) * c["q"]
    elif stretchtype == STRETCH_PAYNE_INVERSE:
        if B == -1.0:
            # ght.c:143-163（B=-1 对数族；分段界 LPT/SPT/HPT 由 qlp/q0/qwp 导出）
            c["qlp"] = -1.0 * math.log1p(D * (SP - LP))
            c["q0"] = c["qlp"] - _cdiv(D * LP, 1.0 + D * (SP - LP))
            c["qwp"] = math.log1p(D * (HP - SP))
            c["q1"] = c["qwp"] + _cdiv(D * (1.0 - HP), 1.0 + D * (HP - SP))
            c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
            c["LPT"] = (c["qlp"] - c["q0"]) * c["q"]
            c["SPT"] = c["q0"] * c["q"]
            c["HPT"] = (c["qwp"] - c["q0"]) * c["q"]
            c["b1"] = _cdiv(1.0 + D * (SP - LP), D * c["q"])
            c["a2"] = (1.0 + D * SP) / D
            c["b2"] = _cdiv(-1.0, D)
            c["c2"] = -c["q0"]
            c["d2"] = _cdiv(-1.0, c["q"])
            c["a3"] = -(1.0 - D * SP) / D
            c["b3"] = _cdiv(1.0, D)
            c["c3"] = c["q0"]
            c["d3"] = _cdiv(1.0, c["q"])
            c["a4"] = HP + (c["q0"] - c["qwp"]) * (1.0 + D * (HP - SP)) / D
            c["b4"] = _cdiv(1.0 + D * (HP - SP), c["q"] * D)
        elif B < 0.0:
            # ght.c:164-186
            B = -B
            c["qlp"] = _cdiv(1.0 - pow(1.0 + D * B * (SP - LP), _cdiv(B - 1.0, B)), B - 1.0)
            c["q0"] = c["qlp"] - D * LP * pow(1.0 + D * B * (SP - LP), _cdiv(-1.0, B))
            c["qwp"] = _cdiv(pow(1.0 + D * B * (HP - SP), _cdiv(B - 1.0, B)) - 1.0, B - 1.0)
            c["q1"] = c["qwp"] + D * (1.0 - HP) * pow(1.0 + D * B * (HP - SP), _cdiv(-1.0, B))
            c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
            c["LPT"] = (c["qlp"] - c["q0"]) * c["q"]
            c["SPT"] = -c["q0"] * c["q"]
            c["HPT"] = (c["qwp"] - c["q0"]) * c["q"]
            c["b1"] = _cdiv(pow(1.0 + D * B * (SP - LP), _cdiv(1.0, B)), c["q"] * D)
            c["a2"] = _cdiv(1.0 + D * B * SP, D * B)
            c["b2"] = _cdiv(-1.0, D * B)
            c["c2"] = -c["q0"] * (B - 1.0) + 1.0
            c["d2"] = _cdiv(1.0 - B, c["q"])
            c["e2"] = _cdiv(B, B - 1.0)
            c["a3"] = _cdiv(D * B * SP - 1.0, D * B)
            c["b3"] = _cdiv(1.0, D * B)
            c["c3"] = 1.0 + c["q0"] * (B - 1.0)
            c["d3"] = _cdiv(B - 1.0, c["q"])
            c["e3"] = _cdiv(B, B - 1.0)
            c["a4"] = _cdiv(c["q0"] - c["qwp"], D * pow(1.0 + D * B * (HP - SP), _cdiv(-1.0, B))) + HP
            c["b4"] = _cdiv(1.0, D * pow(1.0 + D * B * (HP - SP), _cdiv(-1.0, B)) * c["q"])
        elif B == 0.0:
            # ght.c:187-207
            c["qlp"] = math.exp(-D * (SP - LP))
            c["q0"] = c["qlp"] - D * LP * math.exp(-D * (SP - LP))
            c["qwp"] = 2.0 - math.exp(-D * (HP - SP))
            c["q1"] = c["qwp"] + D * (1.0 - HP) * math.exp(-D * (HP - SP))
            c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
            c["LPT"] = (c["qlp"] - c["q0"]) * c["q"]
            c["SPT"] = (1.0 - c["q0"]) * c["q"]
            c["HPT"] = (c["qwp"] - c["q0"]) * c["q"]
            c["a1"] = 0.0
            c["b1"] = _cdiv(1.0, D * math.exp(-D * (SP - LP)) * c["q"])
            c["a2"] = SP
            c["b2"] = _cdiv(1.0, D)
            c["c2"] = c["q0"]
            c["d2"] = _cdiv(1.0, c["q"])
            c["a3"] = SP
            c["b3"] = _cdiv(-1.0, D)
            c["c3"] = 2.0 - c["q0"]
            c["d3"] = _cdiv(-1.0, c["q"])
            c["a4"] = _cdiv(c["q0"] - c["qwp"], D * math.exp(-D * (HP - SP))) + HP
            c["b4"] = _cdiv(1.0, D * math.exp(-D * (HP - SP)) * c["q"])
        else:
            # ght.c:208-229
            c["qlp"] = pow(1.0 + D * B * (SP - LP), _cdiv(-1.0, B))
            c["q0"] = c["qlp"] - D * LP * pow(1.0 + D * B * (SP - LP), _cdiv(-(1.0 + B), B))
            c["qwp"] = 2.0 - pow(1.0 + D * B * (HP - SP), _cdiv(-1.0, B))
            c["q1"] = c["qwp"] + D * (1.0 - HP) * pow(1.0 + D * B * (HP - SP), _cdiv(-(1.0 + B), B))
            c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
            c["LPT"] = (c["qlp"] - c["q0"]) * c["q"]
            c["SPT"] = (1.0 - c["q0"]) * c["q"]
            c["HPT"] = (c["qwp"] - c["q0"]) * c["q"]
            c["b1"] = _cdiv(1.0, D * pow(1.0 + D * B * (SP - LP), _cdiv(-(1.0 + B), B)) * c["q"])
            c["a2"] = _cdiv(1.0, D * B) + SP
            c["b2"] = _cdiv(-1.0, D * B)
            c["c2"] = c["q0"]
            c["d2"] = _cdiv(1.0, c["q"])
            c["e2"] = -B
            c["a3"] = _cdiv(-1.0, D * B) + SP
            c["b3"] = _cdiv(1.0, D * B)
            c["c3"] = 2.0 - c["q0"]
            c["d3"] = _cdiv(-1.0, c["q"])
            c["e3"] = -B
            c["a4"] = _cdiv(c["q0"] - c["qwp"], D * pow(1.0 + D * B * (HP - SP), _cdiv(-(B + 1.0), B))) + HP
            c["b4"] = _cdiv(1.0, D * pow(1.0 + D * B * (HP - SP), _cdiv(-(B + 1.0), B)) * c["q"])
    elif stretchtype == STRETCH_ASINH:
        # ght.c:231-251（asinh 族不用 B；分段界就是 LP/SP/HP）
        root_sp = math.sqrt(D * D * (SP - LP) * (SP - LP) + 1.0)
        root_hp = math.sqrt(D * D * (HP - SP) * (HP - SP) + 1.0)
        c["qlp"] = -math.log(D * (SP - LP) + root_sp)
        c["q0"] = c["qlp"] - _cdiv(LP * D, root_sp)
        c["qwp"] = math.log(D * (HP - SP) + root_hp)
        c["q1"] = c["qwp"] + _cdiv((1.0 - HP) * D, root_hp)
        c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
        c["a1"] = 0.0
        c["b1"] = _cdiv(D, root_sp) * c["q"]
        c["a2"] = -c["q0"] * c["q"]
        c["b2"] = -c["q"]
        c["c2"] = -D
        c["d2"] = D * D
        c["e2"] = SP
        c["a3"] = -c["q0"] * c["q"]
        c["b3"] = c["q"]
        c["c3"] = D
        c["d3"] = D * D
        c["e3"] = SP
        c["a4"] = (c["qwp"] - _cdiv(HP * D, root_hp) - c["q0"]) * c["q"]
        c["b4"] = _cdiv(D, root_hp) * c["q"]
    elif stretchtype == STRETCH_INVASINH:
        # ght.c:252-275（系数同 ASINH，另加 LPT/SPT/HPT 作分段界）
        root_sp = math.sqrt(D * D * (SP - LP) * (SP - LP) + 1.0)
        root_hp = math.sqrt(D * D * (HP - SP) * (HP - SP) + 1.0)
        c["qlp"] = -math.log(D * (SP - LP) + root_sp)
        c["q0"] = c["qlp"] - _cdiv(LP * D, root_sp)
        c["qwp"] = math.log(D * (HP - SP) + root_hp)
        c["q1"] = c["qwp"] + _cdiv((1.0 - HP) * D, root_hp)
        c["q"] = _cdiv(1.0, c["q1"] - c["q0"])
        c["a1"] = 0.0
        c["b1"] = _cdiv(D, root_sp) * c["q"]
        c["a2"] = -c["q0"] * c["q"]
        c["b2"] = -c["q"]
        c["c2"] = -D
        c["d2"] = D * D
        c["e2"] = SP
        c["a3"] = -c["q0"] * c["q"]
        c["b3"] = c["q"]
        c["c3"] = D
        c["d3"] = D * D
        c["e3"] = SP
        c["a4"] = (c["qwp"] - _cdiv(HP * D, root_hp) - c["q0"]) * c["q"]
        c["b4"] = _cdiv(D, root_hp) * c["q"]
        c["LPT"] = c["a1"] + c["b1"] * LP
        c["SPT"] = c["a2"] + c["b2"] * math.log(
            c["c2"] * (SP - c["e2"]) + math.sqrt(c["d2"] * (SP - c["e2"]) ** 2 + 1.0))
        c["HPT"] = c["a4"] + c["b4"] * HP
    return c


# ── GHT 标量求值（ght.c:279-346） ─────────────────────────────────────────
def ght_eval(x, B, D_user, LP, SP, HP, BP, stretchtype, c):
    """标量版 GHT()，供自检与 LUT。``c`` 由 :func:`ght_setup` 产出（同参数）。

    用 numpy 标量运算而不是 ``math``：C 的 ``expf``/``logf`` 越界时返回
    inf/nan 而不抛异常，numpy 同口径；``math.exp`` 在大 D 下会直接抛
    OverflowError（实测 D=10、B=0 时踩到）。
    """
    with np.errstate(all="ignore"):
        return _ght_eval_raw(x, B, D_user, LP, SP, HP, BP, stretchtype, c)


def _ght_eval_raw(x, B, D_user, LP, SP, HP, BP, stretchtype, c):
    BP = BP if stretchtype == STRETCH_LINEAR else 0.0
    if stretchtype in (STRETCH_PAYNE_NORMAL, STRETCH_PAYNE_INVERSE):
        x = max(0.0, _cdiv(x - BP, 1.0 - BP))
        if D_user == 0.0:
            return x
        if stretchtype == STRETCH_PAYNE_NORMAL:
            if B == -1.0:
                res1 = c["a2"] + c["b2"] * np.log(c["c2"] + c["d2"] * x)
                res2 = c["a3"] + c["b3"] * np.log(c["c3"] + c["d3"] * x)
            elif B < 0.0 or B > 0.0:
                res1 = c["a2"] + c["b2"] * np.power(c["c2"] + c["d2"] * x, c["e2"])
                res2 = c["a3"] + c["b3"] * np.power(c["c3"] + c["d3"] * x, c["e3"])
            else:
                res1 = c["a2"] + c["b2"] * np.exp(c["c2"] + c["d2"] * x)
                res2 = c["a3"] + c["b3"] * np.exp(c["c3"] + c["d3"] * x)
            if x < LP:
                return c["b1"] * x
            if x < SP:
                return res1
            if x < HP:
                return res2
            return c["a4"] + c["b4"] * x
        # PAYNE_INVERSE：exp/log 与 normal 互换（ght.c:305-314）
        if B == -1.0:
            res1 = c["a2"] + c["b2"] * np.exp(c["c2"] + c["d2"] * x)
            res2 = c["a3"] + c["b3"] * np.exp(c["c3"] + c["d3"] * x)
        elif B < 0.0 or B > 0.0:
            res1 = c["a2"] + c["b2"] * np.power(c["c2"] + c["d2"] * x, c["e2"])
            res2 = c["a3"] + c["b3"] * np.power(c["c3"] + c["d3"] * x, c["e3"])
        else:
            res1 = c["a2"] + c["b2"] * np.log(c["c2"] + c["d2"] * x)
            res2 = c["a3"] + c["b3"] * np.log(c["c3"] + c["d3"] * x)
        if x < c["LPT"]:
            return c["b1"] * x
        if x < c["SPT"]:
            return res1
        if x < c["HPT"]:
            return res2
        return c["a4"] + c["b4"] * x
    if stretchtype == STRETCH_LINEAR:
        return max(0.0, _cdiv(x - BP, 1.0 - BP))
    if stretchtype == STRETCH_ASINH:
        x = max(0.0, _cdiv(x - BP, 1.0 - BP))
        if D_user == 0.0:
            return x
        dx2 = x - c["e2"]
        res1 = c["a2"] + c["b2"] * np.log(c["c2"] * dx2 + np.sqrt(c["d2"] * dx2 * dx2 + 1.0))
        dx3 = x - c["e3"]
        res2 = c["a3"] + c["b3"] * np.log(c["c3"] * dx3 + np.sqrt(c["d3"] * dx3 * dx3 + 1.0))
        if x < LP:
            return c["a1"] + c["b1"] * x
        if x < SP:
            return res1
        if x < HP:
            return res2
        return c["a4"] + c["b4"] * x
    # STRETCH_INVASINH（ght.c:332-343）
    if D_user == 0.0:
        return max(0.0, x)
    ex = np.exp(_cdiv(c["a2"] - x, c["b2"]))
    res1 = c["e2"] - _cdiv(ex - _cdiv(1.0, ex), 2.0 * c["c2"])
    ex = np.exp(_cdiv(c["a3"] - x, c["b3"]))
    res2 = c["e3"] - _cdiv(ex - _cdiv(1.0, ex), 2.0 * c["c3"])
    if x < c["LPT"]:
        return _cdiv(x - c["a1"], c["b1"])
    if x < c["SPT"]:
        return res1
    if x < c["HPT"]:
        return res2
    return _cdiv(x - c["a4"], c["b4"])


# ── 向量化求值（对应 ght.c:366-420 的 inline evaluators） ──────────────────
def _ght_core(x, B, LP, SP, HP, stretchtype, c):
    """x 为已夹到 [0,1] 的 ndarray。不做 BP 归一（C 的 inline 版也不做，
    BP 在非 LINEAR 时恒 0；LINEAR 在调用方已单独处理）。"""
    with np.errstate(all="ignore"):
        if stretchtype == STRETCH_PAYNE_NORMAL:
            if B == -1.0:
                res1 = c["a2"] + c["b2"] * np.log(c["c2"] + c["d2"] * x)
                res2 = c["a3"] + c["b3"] * np.log(c["c3"] + c["d3"] * x)
            elif B < 0.0 or B > 0.0:
                res1 = c["a2"] + c["b2"] * np.power(c["c2"] + c["d2"] * x, c["e2"])
                res2 = c["a3"] + c["b3"] * np.power(c["c3"] + c["d3"] * x, c["e3"])
            else:
                res1 = c["a2"] + c["b2"] * np.exp(c["c2"] + c["d2"] * x)
                res2 = c["a3"] + c["b3"] * np.exp(c["c3"] + c["d3"] * x)
            return np.where(x < LP, c["b1"] * x,
                            np.where(x < SP, res1,
                                     np.where(x < HP, res2, c["a4"] + c["b4"] * x)))
        if stretchtype == STRETCH_PAYNE_INVERSE:
            if B == -1.0:
                res1 = c["a2"] + c["b2"] * np.exp(c["c2"] + c["d2"] * x)
                res2 = c["a3"] + c["b3"] * np.exp(c["c3"] + c["d3"] * x)
            elif B < 0.0 or B > 0.0:
                res1 = c["a2"] + c["b2"] * np.power(c["c2"] + c["d2"] * x, c["e2"])
                res2 = c["a3"] + c["b3"] * np.power(c["c3"] + c["d3"] * x, c["e3"])
            else:
                res1 = c["a2"] + c["b2"] * np.log(c["c2"] + c["d2"] * x)
                res2 = c["a3"] + c["b3"] * np.log(c["c3"] + c["d3"] * x)
            return np.where(x < c["LPT"], c["b1"] * x,
                            np.where(x < c["SPT"], res1,
                                     np.where(x < c["HPT"], res2, c["a4"] + c["b4"] * x)))
        if stretchtype == STRETCH_ASINH:
            dx2 = x - c["e2"]
            res1 = c["a2"] + c["b2"] * np.log(c["c2"] * dx2 + np.sqrt(c["d2"] * dx2 * dx2 + 1.0))
            dx3 = x - c["e3"]
            res2 = c["a3"] + c["b3"] * np.log(c["c3"] * dx3 + np.sqrt(c["d3"] * dx3 * dx3 + 1.0))
            return np.where(x < LP, c["a1"] + c["b1"] * x,
                            np.where(x < SP, res1,
                                     np.where(x < HP, res2, c["a4"] + c["b4"] * x)))
        # STRETCH_INVASINH
        ex = np.exp(_cdiv(c["a2"] - x, c["b2"]))
        res1 = c["e2"] - _cdiv(ex - _cdiv(1.0, ex), 2.0 * c["c2"])
        ex = np.exp(_cdiv(c["a3"] - x, c["b3"]))
        res2 = c["e3"] - _cdiv(ex - _cdiv(1.0, ex), 2.0 * c["c3"])
        return np.where(x < c["LPT"], (x - c["a1"]) / c["b1"],
                        np.where(x < c["SPT"], res1,
                                 np.where(x < c["HPT"], res2, (x - c["a4"]) / c["b4"])))


def _linear_core(x, BP):
    """indep 路径的 LINEAR（ght.c:721-728）。"""
    invscale = _cdiv(1.0, 1.0 - BP)
    offset = BP * invscale
    return np.maximum(0.0, x * invscale - offset)


def ght_lut(B, D_user, LP, SP, HP, BP, stretchtype, size=4096):
    """等间距 LUT（供自检/预览参考）。size 个点，x = i/(size-1)。

    走向量化求值（与 :func:`apply_ght` 同一条代码路径）；自检里再拿
    :func:`ght_eval` 标量版逐点比对，两条路互相验证。
    """
    c = ght_setup(B, D_user, LP, SP, HP, stretchtype)
    grid = np.arange(size, dtype=np.float64) / float(size - 1)
    if stretchtype == STRETCH_LINEAR:
        return np.clip(_linear_core(grid, BP), 0.0, 1.0).astype(np.float32)
    out = _ght_core(grid, B, LP, SP, HP, stretchtype, c)
    return np.clip(out, 0.0, 1.0).astype(np.float32)


# ── 亮度权重（ght.c:462-464） ──────────────────────────────────────────────
def luminance_factors(colour_model, active_channels=3):
    """返回 (r, g, b) 三通道权重。COL_INDEP/COL_SAT 不会走到亮度路径。"""
    if colour_model == COL_EVENLUM:
        inv = 1.0 / active_channels
        return (inv, inv, inv)
    return (0.2126, 0.7152, 0.0722)  # COL_HUMANLUM


# ── rgbblend（arithm.h:66-114） ────────────────────────────────────────────
def rgbblend(sf, tf, m_CB=1.0):
    """sf：亮度拉伸后的三通道；tf：独立拉伸后的三通道。返回混合后的三通道。"""
    sfmax = np.maximum(np.maximum(sf[0], sf[1]), sf[2])
    tfmax = np.maximum(np.maximum(tf[0], tf[1]), tf[2])
    d = sfmax - tfmax
    mask_cond = (tfmax + m_CB * d) > 1.0
    mask_dnz = d != 0.0
    full = mask_cond & mask_dnz
    safe_d = np.where(mask_dnz, d, 1.0)
    candidate = (1.0 - tfmax) / safe_d
    limited = np.minimum(m_CB, candidate)
    k = np.where(full, limited, m_CB)
    one_minus_k = 1.0 - k
    return [one_minus_k * tf[i] + k * sf[i] for i in range(3)]


# ── HSL 往返（colors.c:294-343，COL_SAT 用） ──────────────────────────────
def rgb_to_hsl(r, g, b):
    """返回 (h, s, l)，均为 ndarray，值域 [0,1]。"""
    v = np.maximum(np.maximum(r, g), b)
    m = np.minimum(np.minimum(r, g), b)
    vm = v - m
    l = (m + v) / 2.0
    h = np.zeros_like(v)
    s = np.zeros_like(v)
    nz = vm != 0.0
    if np.any(nz):
        vmn = vm[nz]
        ln = l[nz]
        s_n = np.where(ln <= 0.5, vmn / (v[nz] + m[nz]), vmn / (2.0 - v[nz] - m[nz]))
        s[nz] = s_n
        r2 = (v[nz] - r[nz]) / vmn
        g2 = (v[nz] - g[nz]) / vmn
        b2 = (v[nz] - b[nz]) / vmn
        rn, gn, bn = r[nz], g[nz], b[nz]
        hr = np.where(rn == v[nz], np.where(gn == m[nz], 5.0 + b2, 1.0 - g2), 0.0)
        hg = np.where(gn == v[nz], np.where(bn == m[nz], 1.0 + r2, 3.0 - b2), 0.0)
        hb = np.where(bn == v[nz], np.where(rn == m[nz], 3.0 + g2, 5.0 - r2), 0.0)
        h[nz] = (hr + hg + hb) / 6.0
    return h, s, l


def hsl_to_rgb(h, s, l):
    """返回 (r, g, b)。h 会被 fmod 到 [0,1)。"""
    h = np.mod(h, 1.0)
    v = np.where(l <= 0.5, l * (1.0 + s), l + s - l * s)
    r = np.zeros_like(v)
    g = np.zeros_like(v)
    b = np.zeros_like(v)
    ok = v > 0.0
    if np.any(ok):
        vv = v[ok]
        mm = 2.0 * l[ok] - vv
        sv = (vv - mm) / vv
        h6 = h[ok] * 6.0
        sextant = h6.astype(np.int64)
        fract = h6 - sextant
        vsf = vv * sv * fract
        mid1 = mm + vsf
        mid2 = vv - vsf
        r[ok] = np.where((sextant == 0) | (sextant == 5), vv,
                         np.where((sextant == 2) | (sextant == 3), mm,
                                  np.where(sextant == 4, mid1, mid2)))
        g[ok] = np.where((sextant == 1) | (sextant == 2), vv,
                         np.where((sextant == 4) | (sextant == 5), mm,
                                  np.where(sextant == 0, mid1, mid2)))
        b[ok] = np.where((sextant == 3) | (sextant == 4), vv,
                         np.where((sextant == 0) | (sextant == 1), mm,
                                  np.where(sextant == 2, mid1, mid2)))
    return r, g, b


# ── 主入口 ────────────────────────────────────────────────────────────────
def apply_ght(chans, stretchtype, D_user, B=0.0, LP=0.0, SP=0.0, HP=1.0, BP=0.0,
              colour_model=COL_INDEP, clip_mode=CLIP):
    """对图像施加 GHT。

    Args:
        chans: 通道列表，每项是 2D float32 ndarray（值域任意，内部先夹 [0,1]）。
            长度 1 为单通道，3 为 RGB。
        stretchtype: 五个 STRETCH_* 之一。
        D_user: 用户值（0~10；LINEAR 忽略）。
        B: 用户值（仅 PAYNE 两型有效）。
        LP/SP/HP: 用户值（约束见 ght_setup）。
        BP: 用户值（仅 LINEAR 有效）。
        colour_model: 四个 COL_* 之一。
        clip_mode: 四个裁剪模式之一（仅 RGB 的亮度路径有效）。

    Returns:
        与 ``chans`` 同形状的 list，值域 [0,1]（NaN/inf 已收尾，见下）。
    """
    nchans = len(chans)
    is_rgb = (nchans == 3)
    shape = chans[0].shape
    flat = [np.ascontiguousarray(ch, dtype=np.float32).ravel() for ch in chans]
    npx = flat[0].size

    # 路由（ght.c:909-923 + 1078-1081）
    if is_rgb and stretchtype != STRETCH_LINEAR and colour_model == COL_SAT:
        core = _apply_sat(flat, shape, stretchtype, D_user, B, LP, SP, HP, BP)
    elif (is_rgb and stretchtype != STRETCH_LINEAR
          and colour_model in (COL_HUMANLUM, COL_EVENLUM)):
        core = _apply_lum(flat, shape, stretchtype, D_user, B, LP, SP, HP,
                          colour_model, clip_mode)
    else:
        core = _apply_indep(flat, shape, stretchtype, D_user, B, LP, SP, HP, BP)
    # 出口收尾：极端参数（如 invght + D=8 + B=0，exp 下溢把系数除成 inf）
    # 下 siril 自己会吐出 NaN（实测 x=1.0 的像素存回 FITS 就是 NaN）。
    # 我们不跟着吐——NaN 流进下游节点会污染整幅图，也写不进干净的 FITS。
    # 这里把 NaN 当 0、inf 夹到边界，与 siril 在有限值区间逐元素一致。
    return [_sanitize(o) for o in core]


def _sanitize(arr):
    """夹到 [0,1]；NaN→0、+inf→1、-inf→0（C 的 fmaxf/fminf 对 NaN 也归一）。"""
    a = np.nan_to_num(np.asarray(arr, dtype=np.float32),
                      nan=0.0, posinf=1.0, neginf=0.0)
    return np.clip(a, 0.0, 1.0).reshape(arr.shape)


def _identity_or_none(flat, stretchtype, D_user):
    """D=0 的非线性拉伸在 C 里是恒等（只夹 [0,1]）。"""
    return D_user == 0.0 and stretchtype != STRETCH_LINEAR


def _apply_indep(flat, shape, stretchtype, D_user, B, LP, SP, HP, BP):
    """逐通道路径（ght.c:601-730）。不含裁剪模式；输出统一夹 [0,1]。"""
    identity = _identity_or_none(flat, stretchtype, D_user)
    c = None if identity else ght_setup(B, D_user, LP, SP, HP, stretchtype)
    outs = []
    for src in flat:
        dst = np.empty_like(src)
        for lo in range(0, src.size, CHUNK):
            hi = min(lo + CHUNK, src.size)
            x = np.clip(src[lo:hi], 0.0, 1.0)  # C: fmaxf(0,fminf(1,src))
            if identity:
                dst[lo:hi] = x
            elif stretchtype == STRETCH_LINEAR:
                dst[lo:hi] = _linear_core(x, BP)
            else:
                dst[lo:hi] = _ght_core(x, B, LP, SP, HP, stretchtype, c)
        outs.append(np.clip(dst, 0.0, 1.0).reshape(shape))
    return outs


def _apply_sat(flat, shape, stretchtype, D_user, B, LP, SP, HP, BP):
    """饱和度路径（ght.c:946-1008）：RGB→HSL，只拉伸 S，再转回。"""
    h, s, l = rgb_to_hsl(flat[0], flat[1], flat[2])
    s = np.clip(s, 0.0, 1.0)
    identity = _identity_or_none(flat, stretchtype, D_user)
    c = None if identity else ght_setup(B, D_user, LP, SP, HP, stretchtype)
    sd = np.empty_like(s)
    for lo in range(0, s.size, CHUNK):
        hi = min(lo + CHUNK, s.size)
        x = np.clip(s[lo:hi], 0.0, 1.0)
        if identity:
            sd[lo:hi] = x
        else:
            sd[lo:hi] = _ght_core(x, B, LP, SP, HP, stretchtype, c)
    r, g, b = hsl_to_rgb(h, np.clip(sd, 0.0, 1.0), l)
    return [np.clip(v, 0.0, 1.0).reshape(shape) for v in (r, g, b)]


def _apply_lum(flat, shape, stretchtype, D_user, B, LP, SP, HP,
               colour_model, clip_mode):
    """亮度路径（ght.c:437-598）：按权重取亮度 → 拉伸 → 四种裁剪。"""
    identity = _identity_or_none(flat, stretchtype, D_user)
    if identity:
        # ght.c:477-488：D=0 时亮度路径也只夹 [0,1]，完全不走裁剪模式
        return [np.clip(src, 0.0, 1.0).reshape(shape) for src in flat]
    c = ght_setup(B, D_user, LP, SP, HP, stretchtype)
    fr, fg, fb = luminance_factors(colour_model, 3)
    npx = flat[0].size

    def _stretched(lo, hi, want_tf):
        """算出一段的亮度拉伸值与（可选的）独立拉伸值。"""
        f0 = np.clip(flat[0][lo:hi], 0.0, 1.0)
        f1 = np.clip(flat[1][lo:hi], 0.0, 1.0)
        f2 = np.clip(flat[2][lo:hi], 0.0, 1.0)
        fbar = fr * f0 + fg * f1 + fb * f2
        sfbar = _ght_core(fbar, B, LP, SP, HP, stretchtype, c)
        factor = sfbar / np.maximum(fbar, _FLT_MIN)
        sf = (f0 * factor, f1 * factor, f2 * factor)
        tf = None
        if want_tf:
            tf = (_ght_core(f0, B, LP, SP, HP, stretchtype, c),
                  _ght_core(f1, B, LP, SP, HP, stretchtype, c),
                  _ght_core(f2, B, LP, SP, HP, stretchtype, c))
        return sf, tf

    outs = [np.empty(npx, dtype=np.float32) for _ in range(3)]

    if clip_mode == RESCALEGLOBAL:
        # 第一遍找全局最大（ght.c:562-578）
        gmax = 0.0
        for lo in range(0, npx, CHUNK):
            hi = min(lo + CHUNK, npx)
            sf, _ = _stretched(lo, hi, want_tf=False)
            gmax = max(gmax, float(np.max(np.maximum(sf[0], np.maximum(sf[1], sf[2])))))
        inv_gmax = 1.0 / gmax if gmax > 0.0 else 1.0
        for lo in range(0, npx, CHUNK):
            hi = min(lo + CHUNK, npx)
            sf, _ = _stretched(lo, hi, want_tf=False)
            for i in range(3):
                outs[i][lo:hi] = sf[i] * inv_gmax
    else:
        for lo in range(0, npx, CHUNK):
            hi = min(lo + CHUNK, npx)
            sf, tf = _stretched(lo, hi, want_tf=(clip_mode == RGBBLEND))
            if clip_mode == CLIP:
                for i in range(3):
                    outs[i][lo:hi] = np.clip(sf[i], 0.0, 1.0)
            elif clip_mode == RGBBLEND:
                blended = rgbblend(sf, tf)
                for i in range(3):
                    outs[i][lo:hi] = blended[i]
            else:  # RESCALE：逐像素把超界的三通道按最大值缩回（ght.c:535-560）
                mx = np.maximum(np.maximum(sf[0], sf[1]), sf[2])
                over = mx > 1.0
                scale = np.where(over, 1.0 / np.where(over, mx, 1.0), 1.0)
                for i in range(3):
                    outs[i][lo:hi] = sf[i] * scale
    return [np.clip(o, 0.0, 1.0).reshape(shape) for o in outs]
