# -*- coding: utf-8 -*-
"""project_model.groupruns —— 按「天区分组」记运行台账（v3.1.74）。

（自原单文件 `project_model.py` 拆分后新增的模块，对外接口由包 `__init__` 再导出。）

要解决的问题
------------
`stack_result.json` 是**项目级**的：它把「所有天区跑过的帧」并成一个集合。
于是「这一组上次跑过没有 / 用的是哪些帧」根本分不出来 —— 马赛克项目有 5 片天区、
只有 2 片进了新素材时，程序没法只重做那 2 片（用户 2026-10-22 报的就是这个）。
本模块给每一组单独记一笔，落在过程文件目录的 `group_runs.json`。

记录长什么样
------------
`{"version": 1, "groups": {组键: {"frames": [...], "filter_key": "...",
  "stack_key": "...", "outs": [...], "reg_csv": "...", "ts": "..."}}}`

组键怎么来的（★ 别改成「用第几片当键」）
------------------------------------------
天区分组是每次按坐标现聚的，**组号会变**（加几帧就可能重排），拿「第2片」当身份
必然错位 —— 这一片被记成那一片的履历，判断「有没有新素材」就全乱。所以：
  · 认组靠**内容匹配**：当前组的帧集合与台账里某组交集占较小一方的 ≥ `MATCH_MIN`
    就算同一组（`match_entries`）；
  · 组键只是个稳定的抽屉号（`g001`、`g002`…），第一次见到这组时分配，此后不变。
"""
from i18n import t  # i18n
import json
import os

from .paths import process_dir_of

GROUP_RUNS_NAME = "group_runs.json"
GROUP_RUNS_VERSION = 1
# 内容匹配的判定线：两组帧集合的交集 ≥ 较小一方的 50% 就算同一组。
# 为什么不是「完全相同」：加了新帧之后，坐标聚簇的边界可能微调（个别帧换了组），
# 要求完全一致会认不出「就是上一组 + 10 帧」，那就等于每组都变、全量重跑。
MATCH_MIN = 0.5


def group_runs_path(proj):
    """台账文件路径 = {过程文件目录}/group_runs.json；没有过程目录 → ""。"""
    d = process_dir_of(proj)
    return os.path.join(d, GROUP_RUNS_NAME) if d else ""


def _frame_key(p):
    """帧路径规范化键（大小写 / 分隔符无关），与 `stackresult._frame_key` 同口径。"""
    try:
        return os.path.normcase(os.path.abspath(str(p)))
    except Exception:
        return os.path.normcase(str(p))


def load_group_runs(proj):
    """读台账 → `{"version": 1, "groups": {}}`。文件不存在 / 坏了 → 空台账。

    坏了不抛：它只是「省时间的备忘」，读不出来就当没跑过（全量重做一遍），
    不能让一个坏 JSON 把一键执行挡死。
    """
    out = {"version": GROUP_RUNS_VERSION, "groups": {}}
    path = group_runs_path(proj)
    if not path or not os.path.isfile(path):
        return out
    try:
        with open(path, "r", encoding="utf-8-sig") as f:
            data = json.load(f)
    except Exception:
        return out
    if not isinstance(data, dict):
        return out
    got = data.get("groups")
    if isinstance(got, dict):
        out["groups"] = {str(k): v for k, v in got.items() if isinstance(v, dict)}
    return out


def save_group_runs(proj, data):
    """原子写台账（先 .tmp 再 replace）→ True/False。无过程目录 → False。"""
    path = group_runs_path(proj)
    if not path:
        return False
    try:
        os.makedirs(os.path.dirname(path), exist_ok=True)
        tmp = path + ".tmp"
        with open(tmp, "w", encoding="utf-8") as f:
            json.dump({"version": GROUP_RUNS_VERSION,
                       "groups": (data or {}).get("groups") or {}},
                      f, ensure_ascii=False, indent=1)
        os.replace(tmp, path)
        return True
    except Exception:
        return False


def match_entries(runs, groups):
    """当前分组 → 台账记录（按内容匹配），返回与 `groups` 等长、元素 rec 或 None。

    rec 是台账记录**副本**并带 `_key`（写回时用）。匹配是贪心的：
    先配重叠率最高的一对，配过的组和记录都不再参与。
    """
    recs = (runs or {}).get("groups") or {}
    if not recs or not groups:
        return [None] * len(groups or [])
    keysets = {}
    for k, v in recs.items():
        keysets[k] = {_frame_key(p) for p in (v.get("frames") or []) if p}
    pairs = []
    for gi, g in enumerate(groups):
        gk = {_frame_key(p) for p in (g.get("frames") or []) if p}
        if not gk:
            continue
        for k, rk in keysets.items():
            if not rk:
                continue
            inter = len(gk & rk)
            if inter <= 0:
                continue
            frac = inter / float(min(len(gk), len(rk)))
            if frac >= MATCH_MIN:
                pairs.append((frac, gi, k))
    pairs.sort(key=lambda t: (-t[0], t[1], t[2]))
    out = [None] * len(groups)
    used_g, used_k = set(), set()
    for _frac, gi, k in pairs:
        if gi in used_g or k in used_k:
            continue
        rec = dict(recs[k])
        rec["_key"] = k
        out[gi] = rec
        used_g.add(gi)
        used_k.add(k)
    return out


def group_changed(rec, frames, filter_key, stack_key, check_outs=True,
                  screened_at=""):
    """这一组要不要重做 → (True/False, 给人看的原因)。

    判据（用户 2026-10-22 定：素材变 **或** 参数变都要重做）：
      ① 没有台账记录 → 要（第一次 / 上次跑完之前的老项目）；
      ② 帧集合变了（加帧 / 减帧）→ 要；
      ③ 筛选参数或堆叠参数的指纹变了 → 要（参数改了还跳过，出的是按老参数做的图）；
      ④ 台账记的成品全都不在了（被手工删 / 挪走）→ 要，否则界面上会一直没有图；
      ⑤ **手动筛选改过结论**（v3.1.201）→ 要：同一个帧集合，但你把人手改掉的那批
         BAD 帧重新算进去了，用的根本不是同一批素材，跳过就等于忽略你刚做的筛选。

    ⚠️ ⑤ 的兜底（用户最怕的那件事）：**老记录没有 `screened_at` 键时一律当没变**。
       否则升级后第一次打开，整个项目每组都被判「有变化」→ 全量重跑一遍。
       老记录会在下一次跑完后由 `update_entry()` 补上这个键，从那时起 ⑤ 才生效。

    Args:
        check_outs: False 时跳过 ④。给「由项目级台账反推出来的伪记录」用 ——
            那种记录没有按组的成品清单（`outs`），一查必然报「成品不在了」。
        screened_at: 项目里这一组当前的手动筛选时间（`pm.manual_screened_at()`）。
    """
    if not rec:
        return True, t("没有运行记录")
    old = {_frame_key(p) for p in (rec.get("frames") or []) if p}
    new = {_frame_key(p) for p in (frames or []) if p}
    added, removed = new - old, old - new
    if added:
        return True, t("新增 %d 帧") % len(added)
    if removed:
        return True, t("减少 %d 帧") % len(removed)
    if str(rec.get("filter_key") or "") != str(filter_key or ""):
        return True, t("筛选参数改了")
    if str(rec.get("stack_key") or "") != str(stack_key or ""):
        return True, t("堆叠参数改了")
    if "screened_at" in rec and str(rec.get("screened_at") or "") \
            != str(screened_at or ""):
        return True, t("手动筛选改过结论")
    if not check_outs:
        return False, t("已是最新")
    outs = [p for p in (rec.get("outs") or []) if p]
    if not outs or not any(os.path.isfile(p) for p in outs):
        return True, t("成品不在了")
    return False, t("已是最新")


def new_key(runs):
    """分配一个没被占用过的抽屉号（`g001` 起）。"""
    recs = (runs or {}).get("groups") or {}
    n = 0
    for k in recs:
        s = str(k)
        if s.startswith("g") and s[1:].isdigit():
            n = max(n, int(s[1:]))
    return "g%03d" % (n + 1)


def update_entry(runs, key, frames, filter_key, stack_key, outs=None,
                 reg_csv="", ts="", screened_at=""):
    """把「这组刚跑完」写进台账（原地改 `runs`，调用方负责 `save_group_runs`）。

    v3.1.201 新增两项：
      · `screened_at`：跑的时候这组的手动筛选时间（`pm.manual_screened_at()`）。
        之后项目里这个时间变了 → `group_changed()` 判「手动筛选改过结论」。
      · `last` = `"ok"`：覆盖掉上一次可能的失败记录（`last_why` / `last_ts` 一并清掉），
        帧组表的备注才会从「堆栈失败」改回「已堆栈」。
    """
    if not isinstance(runs, dict):
        return
    g = runs.setdefault("groups", {})
    g[str(key)] = {
        "frames": [str(p) for p in (frames or []) if p],
        "filter_key": str(filter_key or ""),
        "stack_key": str(stack_key or ""),
        "outs": [str(p) for p in (outs or []) if p],
        "reg_csv": str(reg_csv or ""),
        "ts": ts or "",
        "screened_at": str(screened_at or ""),
        "last": "ok",
    }


def mark_group_failed(runs, key, frames, filter_key, stack_key, why, ts=""):
    """记下「这组这次跑挂了」 → 帧组表备注显示「堆栈失败」（v3.1.201）。

    **保留**上一次成功的 `outs` 与 `ts`：图还在成品目录里，用户随时能打开；
    这次只是没出新的。整条记录重写会把这些抹掉，等于骗用户「什么都没跑过」。

    判失败的口径（用户 2026-12-02 定）：**一张成品都没出**才算；出了图但有帧被
    丢弃算成功；自己点停止不算失败（调用方不调本函数）。

    键不存在时（从没成功过）也照样建一条 —— 否则第一次就失败的组在表里永远
    显示「未堆栈」，看不出是「跑失败了」还是「压根没跑」。
    """
    if not isinstance(runs, dict):
        return
    g = runs.setdefault("groups", {})
    k = str(key)
    old = g.get(k)
    if not isinstance(old, dict):
        old = {}
    rec = dict(old)
    rec["frames"] = [str(p) for p in (frames or []) if p]
    rec["filter_key"] = str(filter_key or "")
    rec["stack_key"] = str(stack_key or "")
    rec.setdefault("outs", [])
    rec.setdefault("reg_csv", "")
    rec.setdefault("ts", "")
    rec.setdefault("screened_at", "")
    rec["last"] = "failed"
    rec["last_why"] = str(why or "")
    rec["last_ts"] = str(ts or "")
    g[k] = rec


def archive_old_outputs(proj, rec, keep=()):
    """把这一组上一次的成品挪进「旧成品」文件夹（用户 2026-10-22 定：不删、能找回）。

    Args:
        rec: 台账记录（用它记的 `outs`，不靠扫描成品目录 —— 目录里可能躺着别的组的图）。
        keep: 本次新出的成品路径（绝不挪）。

    Returns:
        实际挪走的文件名列表。

    落在 `{过程文件目录}/旧成品/`：成品目录只留最新那版，成品卡条不再越积越多；
    又在过程目录里留着，随时能翻回去对比。**只挪不删**，挪失败就留着不动。
    """
    outs = [p for p in (rec or {}).get("outs") or [] if p]
    if not outs:
        return []
    d = process_dir_of(proj)
    if not d:
        return []
    dst_dir = os.path.join(d, t("旧成品"))
    keep_keys = {_frame_key(p) for p in (keep or []) if p}
    moved = []
    try:
        os.makedirs(dst_dir, exist_ok=True)
    except Exception:
        return []
    for p in outs:
        if _frame_key(p) in keep_keys:
            continue
        if not os.path.isfile(p):
            continue
        name = os.path.basename(p)
        dst = os.path.join(dst_dir, name)
        # 重名（同一秒跑过两次 / 手工拷过）→ 加序号，绝不覆盖既有旧图
        base, ext = os.path.splitext(name)
        i = 1
        while os.path.exists(dst):
            dst = os.path.join(dst_dir, "%s_%d%s" % (base, i, ext))
            i += 1
        try:
            os.replace(p, dst)
            moved.append(name)
        except OSError:
            try:
                import shutil
                shutil.move(p, dst)
                moved.append(name)
            except Exception:
                pass                      # 跨盘 / 占用：留着不挪，不影响出图
    return moved
