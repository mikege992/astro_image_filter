# -*- coding: utf-8 -*-
"""astro_gui.whatsnew —— 启动提示卡上那块「本版更新」的**唯一**内容出处。

v3.1.80 起**不再手写清单**（用户 2026-10-22：「版本更新卡片里的内容，没有实时更新吗？」
—— 那份手写清单最后一次改是 v3.1.66，之后 13 个版本一直显示旧内容）。
现在启动时直接读仓库根目录的 `CHANGELOG.md`，取**与 `__version__` 同一版**的那一节：

1. 节内有 `<!-- whatnew -->` 块 → 用它（**推荐**，写的都是用户能看懂的一句话）；
2. 没有 → 退而抓那一节的 `- ` 一级条目，去掉 markdown 记号、砍到 40 字；
3. 都没有 → 用节标题本身；
4. 连 CHANGELOG 都读不到（比如只拷了程序目录）→ 用底下 `_FALLBACK` 那份旧的。

**维护口径：发版时照旧只写 CHANGELOG**，顺手在那一节里加四行：

    <!-- whatnew -->
    - 一句人话，说用户能看见什么
    - 不要写函数名 / 不要写「重构」「优化」
    <!-- /whatnew -->

小窗最多摆 5 条（条数多了会顶到屏幕外，用户也不会看）。

⚠️ 本模块被 `app_splash._read_text()` **按文件路径单独 exec**（不能走包，包会拖进
PySide6，而启动卡的全部意义就是抢在那之前把画布摆上屏幕）。所以这里只许 import
标准库、不许 import 兄弟模块、不许有副作用。
"""

from i18n import t  # i18n
import os
import re

# 署名（显示为「作者：xxx」）。留空 → 退成 PRODUCT（不显示「作者：」三个字）
# v3.1.66：用户定 —— 姓名「葛」。
# v3.1.119：用户 2026-10-26 要求**去掉抖音号**，只留姓名（原值「葛 · 抖音号：ge_fpv_dy」）。
# 只写在这一个常量里；启动卡底栏左侧「开始使用」出现后显示，宽度不够会单行截断。
AUTHOR = t("葛")

PRODUCT = "AstroImageFilter"
SUBTITLE = t("天文摄影 · 图像筛选与对齐堆叠")

# 小标题（小窗上「本版更新」那一行的文字）
LATEST_TITLE = t("本版更新")

# ★★ v3.1.143：**跨版本主题摘要**（用户 2026-10-27 给的《更新记录.txt》样式）——
#   分主题、每条前面带版本号，比「本版 3 条」更能说明这个程序这几年做了什么。
#   v3.1.190 起**不再独占卡片**：卡面 = 「这一版」（自动读 CHANGELOG，最多 3 条）
#   + 「往期重点」（下面这份主题摘要）。原先这里一非空就顶掉本版条目，
#   结果摘要停在 v3.1.151、后面的版本全没出现在卡上（用户 2026-11-26 反馈）。
#
#   为什么写死在代码里而不是读文件：打包版只带了 `astro_gui/version.py` 与
#   `astro_gui/whatsnew.py` 两个文件（见 DEV_GUIDE §5.2 的 `--add-data`），
#   `CHANGELOG.md` 根本不在包里 —— 所以分发版以前一直显示 `_FALLBACK` 那份旧快照。
#
#   维护口径：**发版时按主题补一行**（不是每版都改，攒一段再补）。
#   每条控制在 ~26 个汉字以内（小窗宽 412px，超了会折行、卡片被撑高）。
HIGHLIGHTS = (
    (t("星图"), (
        t("v3.1.178~183　成品图直接贴到真实天区，随视角一起转"),
        t("v3.1.184~189　时间条 + 坐标网 / 地面 / 项目名 / 天体名"),
    )),
    (t("筛选判据"), (
        t("v3.1.145~151　新增重影、大星拉线、亮星 FWHM 三项判据"),
        t("v3.1.86　帧组右键「手动筛选」，结论直接写回项目"),
    )),
    (t("漂移图"), (
        t("v3.1.93　成品图铺进漂移图，拼起来什么样一眼看到"),
        t("v3.1.109~113　拼接模式：可以人工拼马赛克"),
    )),
    (t("叠加画质与速度"), (
        t("v3.1.67　找到星点发胖的真凶（两处插值）"),
        t("v3.1.85　合成改多线程，速度提升数倍"),
        t("v3.1.91~92　暗部不再死黑"),
    )),
    (t("画幅与输出"), (
        t("v3.1.75~90　画幅三档：最大 / 重心 / 最小"),
        t("v3.1.151　成品分进 32bit / 16bit / png 三个文件夹"),
    )),
    (t("素材整理"), (
        t("v3.1.138~142　按天区把素材整理成 g1 / g2 / g3"),
    )),
)


# CHANGELOG 都读不到时的兜底（2026-10-22 那次快照）—— 正常情况下用不上
_FALLBACK = [
    t("帧组卡的「素材目录」地址框宽了一倍多，长路径不再被截成「_sub」"),
    t("扫描进度条单独占一行，扫描时右边的按钮不再被挤着左右跳"),
    t("「建议 24~29.5%」那行小字收窄，省下的宽度全给了地址框"),
]

_MAX_ITEMS = 5         # 小窗最多摆几条（再多会顶到屏幕外）
_MAX_CURRENT = 3       # 「这一版」最多摆几条 —— 后面还要接往期摘要，不能全给它
_MAX_CHARS = 40        # 单条上限：一行放得下，超过就在标点处截断

_HERE = os.path.dirname(os.path.abspath(__file__))

# `### GUI v3.1.79 — 2026-10-22 标题…`（日期与标题之间用破折号或短横都认）
_SEC_RE = re.compile(r"^###\s+GUI\s+v([0-9][0-9A-Za-z._]*)\s*[—–-]\s*"
                     r"(\d{4}-\d{2}-\d{2})\s*(.*)$")
_VER_RE = re.compile(r"""__version__\s*=\s*["']([^"']+)["']""")
_MARK_RE = re.compile(r"<!--\s*whatnew\s*-->(.*?)<!--\s*/whatnew\s*-->", re.S)
_BULLET_RE = re.compile(r"^[-*]\s+(.*)$")
_LONGDASH_RE = re.compile(r"[—–]")
# 40 字以内优先在这些标点处断开（先从最靠后的试，都找不到才硬切）
_BREAKS = ("。", "；", "，", "、")


def _read_text(name):
    """读同目录（或仓库根）里的一个文本文件；读不到返回空串。"""
    for base in (_HERE, os.path.dirname(_HERE)):
        p = os.path.join(base, name)
        try:
            with open(p, "r", encoding="utf-8", errors="replace") as f:
                return f.read()
        except OSError:
            continue
    return ""


def _version():
    """`version.py` 里的版本号 —— 决定卡片显示哪一节 CHANGELOG。"""
    m = _VER_RE.search(_read_text("version.py"))
    return m.group(1) if m else ""


def _clean(s):
    """把一条 markdown 行洗成「一句人话」：去记号、压空白、超长在标点处截断。"""
    t = str(s or "").strip()
    t = t.lstrip("-*·").strip()
    t = t.replace("**", "").replace("`", "").strip()
    t = re.sub(r"\s+", " ", t)
    if len(t) <= _MAX_CHARS:
        return t
    head = t[:_MAX_CHARS]
    for sep in _BREAKS:                       # 从右往左找最靠后的标点
        cut = head.rfind(sep)
        if cut >= 12:                         # 太靠前就不切了，免得只剩半句
            if sep == "。":
                return head[:cut + 1]         # 句号收尾，本来就是完整一句
            return head[:cut].rstrip() + "…"  # 逗号/分号收尾会像话没说完，换成省略号
    return head.rstrip() + "…"


def _first_sentence(s):
    """长段落的头一句 —— 没有条目时的应急取法。"""
    t = str(s or "").strip()
    for sep in ("。", "；"):
        cut = t.find(sep)
        if 8 <= cut <= 80:
            return t[:cut]
    return t


def _sections(text):
    """把 CHANGELOG 拆成 `[{ver, date, title, body}]`，按文件顺序。"""
    out, cur = [], None
    for line in (text or "").splitlines():
        m = _SEC_RE.match(line.strip())
        if m:
            if cur:
                out.append(cur)
            cur = {"ver": m.group(1), "date": m.group(2),
                   "title": m.group(3).strip(), "lines": []}
            continue
        if line.startswith("## ") and cur:      # 章节结束
            out.append(cur)
            cur = None
            continue
        if cur is not None:
            cur["lines"].append(line)
    if cur:
        out.append(cur)
    return out


def _pick(secs, ver):
    """优先拿**和当前版本号同一版**的那节；没有就退最新的那节。"""
    if not secs:
        return None
    if ver:
        for s in secs:
            if s["ver"] == ver:
                return s
    return secs[0]


def _items_of(sec):
    """一节 CHANGELOG → 卡片上的几条。优先级见模块说明书。"""
    if not sec:
        return []
    body = "\n".join(sec["lines"])
    # ① 明确写好的 whatnew 块（最准）
    m = _MARK_RE.search(body)
    if m:
        got = [_clean(x) for x in m.group(1).splitlines()
               if _BULLET_RE.match(x.strip())]
        got = [x for x in got if x]
        if got:
            return got[:_MAX_ITEMS]
    # ② 一级 `- ` 条目（跳过表格行、缩进行，以及带代码记号的开发笔记）
    #    CHANGELOG 是给开发看的，条目里常有 `summary_head` / `frames.py` 这种名字，
    #    摆到启动卡上就是天书。带反引号或 .py 的一律不要 —— 宁可只剩标题。
    got = []
    for line in sec["lines"]:
        if "|" in line or line.startswith(" "):
            continue
        b = _BULLET_RE.match(line.strip())
        if not b:
            continue
        raw = b.group(1)
        if "`" in raw or ".py" in raw:
            continue
        t = _clean(raw)
        if t:
            got.append(t)
    if got:
        return got[:_MAX_ITEMS]
    # ③ 退成大标题本身（它本来就是一句话的概括）
    t = _clean(sec["title"])
    return [t] if t else []


def _build():
    # ★ v3.1.190：**本版在前、往期在后**。
    #   原来是「有 HIGHLIGHTS 就只显示 HIGHLIGHTS」，结果主题摘要在 v3.1.143 写死之后
    #   一直没动，卡上永远停在 v3.1.151（用户 2026-11-26：「启动卡片里内容没有更新」）。
    #   现在两段都放：先自动抓本版（读 CHANGELOG，未打包版永远是最新的），
    #   再补一行往期主题摘要 —— 发版只写 CHANGELOG，卡片自己跟上。
    out = []
    sec = _pick(_sections(_read_text("CHANGELOG.md")), _version())
    out.extend(_items_of(sec)[:_MAX_CURRENT])
    if HIGHLIGHTS:
        if out:
            out.append(t("# 往期重点"))     # 分隔，免得把往期当成这一版的一部分
        for _theme, _rows in HIGHLIGHTS:
            out.append("# " + str(_theme))
            out.extend(str(x) for x in (_rows or ()))
    return out or list(_FALLBACK)


LATEST = _build()
