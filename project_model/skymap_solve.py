# -*- coding: utf-8 -*-
"""project_model.skymap_solve —— 星图贴图的在线星点解析（板解）。

**为什么需要**：星图页原先靠帧头坐标摆贴图。Seestar 这类设备写进去的是「我要拍的
目标」这个计划坐标，不是画面真实中心 —— 实测 M 31 偏 0.4°、NGC 6960 偏 2° 以上。
于是贴图跟星空底图对不上，大小也只是按「单帧视场 × 帧数」估的。

**怎么做**：把一个项目的一张图送到 astrometry.net 解一次，拿回真实中心、像素尺度
（角秒/像素）和位置角，存进项目的 `sky_solve` 字段。星图页优先读它，读不到或已过期
就退回原来的帧头坐标算法 —— 原来的算法永远在，不因为没联网、没填 key 就画不出来。

**送哪张图**（用户 2026-11-26 定的顺序）：
  1. 自定义封面（`proj["cover"]`，用户自己挑的那张）；
  2. 成品堆栈的 PNG 预览图（`stack_result.json` 里还真实存在的 .png）；
  3. 参考帧（处理卡选的那帧；选「自动」时取组内第一帧）。

**落盘**：解析结果跟着项目走，`sig` 记「哪张图、什么时候」，图换了 / 删了自动作废。

⚠️ 全部走标准库 urllib，不引第三方依赖；上传的是本机文件，公开性设为 n。
"""
import json
import os
import struct
import time
import urllib.error
import urllib.parse
import urllib.request

from . import paths as P

# ---------------------------------------------------------------- 配置项出口
DEFAULT_URL = "https://nova.astrometry.net"
KEY_KEY = "skymap_solve_apikey"        # settings.json → ui 段
URL_KEY = "skymap_solve_url"
MAX_UPLOAD = 60 * 1024 * 1024          # 60 MB：单帧 FITS / 成品 PNG 都远小于此
POLL_SEC = 2.0                          # 轮询间隔
JOB_TIMEOUT = 420                       # 一次解析最多等 7 分钟（排队慢时留足）

IMG_EXT = (".png", ".jpg", ".jpeg", ".tif", ".tiff", ".bmp", ".webp")
FIT_EXT = (".fits", ".fit", ".fts")


def api_key():
    """解析网站的 API key（空 = 还没配）。"""
    return str(P.get_ui_state(KEY_KEY, "") or "").strip()


def set_api_key(value):
    """写 API key；传空 / None 表示清掉。返回是否写盘成功。"""
    v = str(value or "").strip()
    return P.set_ui_state(KEY_KEY, v or None)


def api_url():
    """解析服务地址（默认 astrometry.net 官方，也可指向自建 nova）。"""
    u = str(P.get_ui_state(URL_KEY, "") or "").strip().rstrip("/")
    if not u:
        return DEFAULT_URL
    if not u.startswith(("http://", "https://")):
        u = "https://" + u
    return u.rstrip("/")


def set_api_url(value):
    """写服务地址；填官方默认值就等于恢复默认（不留垃圾键）。"""
    u = str(value or "").strip().rstrip("/")
    if u and not u.startswith(("http://", "https://")):
        u = "https://" + u
    if u.rstrip("/") == DEFAULT_URL:
        u = ""
    return P.set_ui_state(URL_KEY, u or None)


# ---------------------------------------------------------------- 选图
def _ref_frame_path(proj):
    """处理卡选定的参考帧 → 完整路径；选「自动」或没记录时退回组内第一帧。"""
    pr = proj.get("process") or {}
    want = str(pr.get("ref_frame") or "").strip()
    want_base = os.path.basename(want).lower() if want else ""
    first = ""
    for g in proj.get("sessions") or []:
        if not isinstance(g, dict):
            continue
        for f in g.get("frames") or []:
            if not isinstance(f, dict):
                continue
            p = str(f.get("path") or "").strip()
            if not p:
                continue
            if not first:
                first = p
            if want_base and os.path.basename(p).lower() == want_base:
                return p
    if want and os.path.isfile(want):
        return want
    return first


def pick_image(proj):
    """按用户定的顺序挑一张送去解析 → (路径, 中文来源)；都没有返回 ("", "")。"""
    if not isinstance(proj, dict):
        return "", ""
    # ① 自定义封面（只认位图 / FITS，别把奇怪后缀送去）
    p = str(proj.get("cover") or "").strip()
    if p and os.path.isfile(p) and os.path.splitext(p)[1].lower() in IMG_EXT + FIT_EXT:
        return p, "自定义封面"
    # ② 成品堆栈的 PNG 预览图：取记录里还存在的、最新的那张
    try:
        from .stackresult import live_stack_outputs
        alive, _miss = live_stack_outputs(proj)
    except Exception:
        alive = []
    pngs = []
    for o in alive:
        if os.path.splitext(o)[1].lower() != ".png":
            continue
        try:
            pngs.append((os.path.getmtime(o), o))
        except OSError:
            continue
    if pngs:
        pngs.sort()
        return pngs[-1][1], "成品预览"
    # ③ 参考帧
    ref = _ref_frame_path(proj)
    if ref and os.path.isfile(ref):
        return ref, "参考帧"
    return "", ""


def signature_of(path):
    """图的身份 = 路径 + 修改时间。换图 / 重新导出后自动对不上。"""
    try:
        return "%s|%d" % (os.path.normcase(os.path.abspath(path)),
                          int(os.path.getmtime(path)))
    except (OSError, TypeError, ValueError):
        return ""


def signature(proj):
    path, _kind = pick_image(proj)
    return signature_of(path) if path else ""


def solved(proj):
    """项目当前的解析结果；没有 / 已过期（图换了或删了）返回 None。"""
    if not isinstance(proj, dict):
        return None
    res = proj.get("sky_solve")
    if not isinstance(res, dict) or not res:
        return None
    try:
        float(res["ra"]), float(res["dec"])
        fw, fh = float(res["fw"]), float(res["fh"])
    except (KeyError, TypeError, ValueError):
        return None
    if not (fw > 0 and fh > 0):
        return None
    sig = str(res.get("sig") or "")
    if not sig:
        return None
    # sig 形如 `<路径>|<mtime>`：直接核文件，不重新扫输出目录（34 个项目也不卡）
    path, _, mt = sig.rpartition("|")
    try:
        if os.path.isfile(path) and int(mt) == int(os.path.getmtime(path)):
            return res
    except (OSError, TypeError, ValueError):
        return None
    return None


def clear(proj):
    """清掉一个项目的解析结果（改回兜底）。"""
    if isinstance(proj, dict):
        proj.pop("sky_solve", None)


# ---------------------------------------------------------------- 图片尺寸
def _jpeg_size(path):
    """JPEG 的 SOF 段里拿宽高（不依赖 PIL）。认不出返回 (0, 0)。"""
    try:
        with open(path, "rb") as f:
            if f.read(2) != b"\xff\xd8":
                return 0, 0
            while True:
                b = f.read(1)
                if not b:
                    return 0, 0
                if b != b"\xff":
                    continue
                m = f.read(1)
                while m == b"\xff":
                    m = f.read(1)
                if not m:
                    return 0, 0
                code = m[0]
                if code in (0xD8, 0xD9) or 0xD0 <= code <= 0xD7 or code == 0x01:
                    continue
                ln = struct.unpack(">H", f.read(2))[0]
                if code in (0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7,
                            0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF):
                    data = f.read(5)
                    if len(data) < 5:
                        return 0, 0
                    h, w = struct.unpack(">HH", data[1:5])
                    return int(w), int(h)
                f.seek(max(0, ln - 2), 1)
    except OSError:
        return 0, 0


def image_size(path):
    """图片 / FITS 的像素宽高 → (w, h)；认不出返回 (0, 0)。"""
    ext = os.path.splitext(path)[1].lower()
    if ext in FIT_EXT:
        try:
            from astropy.io import fits
            h = fits.getheader(path)
            return int(h.get("NAXIS1") or 0), int(h.get("NAXIS2") or 0)
        except Exception:
            return 0, 0
    if ext == ".png":
        try:
            with open(path, "rb") as f:
                head = f.read(33)
            if head[:8] == b"\x89PNG\r\n\x1a\n":
                w, h = struct.unpack(">II", head[16:24])
                return int(w), int(h)
        except (OSError, struct.error):
            return 0, 0
        return 0, 0
    if ext in (".jpg", ".jpeg"):
        return _jpeg_size(path)
    return 0, 0


# ---------------------------------------------------------------- HTTP
def _read_json(req, timeout):
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
    except urllib.error.HTTPError as e:
        detail = ""
        try:
            detail = e.read().decode("utf-8", "replace").strip()[:160]
        except Exception:
            pass
        raise RuntimeError("服务器返回 %s%s" % (e.code, ("：" + detail) if detail else ""))
    except urllib.error.URLError as e:
        raise RuntimeError("连不上解析服务器（%s）" % (getattr(e, "reason", e),))
    except OSError as e:
        raise RuntimeError("网络出错：%s" % (e,))
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise RuntimeError("解析服务器返回的不是正常数据")


def _get_json(url, timeout=40):
    return _read_json(urllib.request.Request(url), timeout)


def _post_form(url, payload, timeout=40):
    body = urllib.parse.urlencode({"request-json": json.dumps(payload)}).encode("utf-8")
    req = urllib.request.Request(url, data=body, headers={
        "Content-Type": "application/x-www-form-urlencoded"})
    return _read_json(req, timeout)


def _login(url, key):
    r = _post_form(url + "/api/login", {"apikey": key})
    if not isinstance(r, dict) or r.get("status") != "success":
        msg = ""
        if isinstance(r, dict):
            msg = str(r.get("errormessage") or r.get("message") or "")
        raise RuntimeError("登录被拒：%s" % (msg or "API key 可能不对"))
    return str(r.get("session") or "")


def _upload(url, sess, path):
    ext = os.path.splitext(path)[1].lower()
    try:
        size = os.path.getsize(path)
    except OSError:
        raise RuntimeError("读不到要解析的图")
    if size > MAX_UPLOAD:
        raise RuntimeError("这张图有 %.0f MB，超过 %d MB 上限"
                           % (size / 1048576.0, MAX_UPLOAD >> 20))
    try:
        with open(path, "rb") as f:
            blob = f.read()
    except OSError as e:
        raise RuntimeError("读不到要解析的图：%s" % (e,))
    boundary = "----aifsky%s" % int(time.time() * 1000)
    payload = {"session": sess, "publicly_visible": "n",
               "allow_modifications": "n"}
    body = bytearray()
    body += ("--%s\r\nContent-Disposition: form-data; name=\"request-json\"\r\n\r\n%s\r\n"
             % (boundary, json.dumps(payload))).encode("utf-8")
    body += ("--%s\r\nContent-Disposition: form-data; name=\"file\";"
             " filename=\"upload%s\"\r\nContent-Type: application/octet-stream\r\n\r\n"
             % (boundary, ext or ".bin")).encode("utf-8")
    body += blob
    body += ("\r\n--%s--\r\n" % boundary).encode("utf-8")
    req = urllib.request.Request(url + "/api/upload", data=bytes(body), headers={
        "Content-Type": "multipart/form-data; boundary=%s" % boundary})
    r = _read_json(req, 180)
    if not isinstance(r, dict) or r.get("status") != "success":
        msg = str((r or {}).get("errormessage") or "") if isinstance(r, dict) else ""
        raise RuntimeError("上传失败：%s" % (msg or "服务器没接受这张图"))
    try:
        return int(r.get("subid"))
    except (TypeError, ValueError):
        raise RuntimeError("上传成功但没拿到任务号")


def _wait_job(url, subid, deadline, should_stop):
    """等这一份提交排到、解完 → 返回 job id。失败 / 超时 / 被叫停都抛 RuntimeError。"""
    job_id = 0
    while True:
        if should_stop and should_stop():
            raise RuntimeError("已停止")
        if time.time() > deadline:
            raise RuntimeError("等太久了（超过 %d 分钟）。服务器排队慢，"
                               "可以稍后再点一次解析" % (JOB_TIMEOUT // 60))
        if not job_id:
            s = _get_json("%s/api/submissions/%d" % (url, subid))
            jobs = s.get("jobs") if isinstance(s, dict) else None
            if jobs:
                try:
                    job_id = int(jobs[0])
                except (TypeError, ValueError):
                    job_id = 0
            if not job_id:
                time.sleep(POLL_SEC)
                continue
        j = _get_json("%s/api/jobs/%d" % (url, job_id))
        st = str((j or {}).get("status") or "")
        if st == "success":
            return job_id
        if st == "failure":
            raise RuntimeError("解析失败：这张图没能认出星点（换封面或换成参考帧再试）")
        time.sleep(POLL_SEC)


def _calibration(url, job_id):
    c = _get_json("%s/api/jobs/%d/calibration" % (url, job_id))
    if not isinstance(c, dict):
        raise RuntimeError("解析完成但没取到定位结果")
    try:
        ra = float(c.get("ra"))
        dec = float(c.get("dec"))
    except (TypeError, ValueError):
        raise RuntimeError("解析结果里没有天球坐标")
    try:
        pix = float(c.get("pixscale") or 0.0)
    except (TypeError, ValueError):
        pix = 0.0
    return ra % 360.0, dec, pix, c


def solve_file(path, key=None, url=None, timeout=JOB_TIMEOUT, should_stop=None):
    """把一张图送去解析 → (结果 dict, 错误串)。成功时错误串为空。"""
    key = api_key() if key is None else str(key or "").strip()
    if not key:
        return None, "还没填解析网站的 API key（设置 → 星图 → 解析服务）"
    if not path or not os.path.isfile(path):
        return None, "找不到要解析的图"
    url = (url or api_url()).rstrip("/")
    w, h = image_size(path)
    deadline = time.time() + max(60, int(timeout))
    try:
        sess = _login(url, key)
        subid = _upload(url, sess, path)
        job_id = _wait_job(url, subid, deadline, should_stop)
        ra, dec, pix, c = _calibration(url, job_id)
    except RuntimeError as e:
        return None, str(e)
    if pix <= 0:
        return None, "解析结果里没有像素尺度，量不出贴图大小"
    try:
        orient = float(c.get("orientation") or 0.0)
    except (TypeError, ValueError):
        orient = 0.0
    fw = (w * pix / 3600.0) if w > 0 else 0.0
    fh = (h * pix / 3600.0) if h > 0 else 0.0
    if not (fw > 0 and fh > 0):
        # 拿不到像素尺寸时，用服务给出的视场半径兜底（宁可略大，别把图贴小）
        try:
            r = float(c.get("radius") or 0.0)
        except (TypeError, ValueError):
            r = 0.0
        if r > 0:
            fw = fh = 2.0 * r
    res = {"ra": round(ra, 6), "dec": round(dec, 6),
           "pixscale": round(pix, 5), "orient": round(orient, 3),
           "w": int(w), "h": int(h),
           "fw": round(fw, 5), "fh": round(fh, 5),
           "file": path, "sig": signature_of(path),
           "at": time.strftime("%Y-%m-%d %H:%M:%S"), "job": int(job_id)}
    return res, ""


def solve_project(proj, key=None, url=None, timeout=JOB_TIMEOUT, should_stop=None):
    """按「封面 → 成品 PNG → 参考帧」挑一张解析整个项目 → (结果, 错误串)。"""
    path, kind = pick_image(proj)
    if not path:
        return None, "这个项目还没有封面、成品预览图或参考帧"
    res, err = solve_file(path, key=key, url=url, timeout=timeout,
                          should_stop=should_stop)
    if res is None:
        return None, err
    res["src"] = kind
    res["sig"] = signature_of(path)
    return res, ""


def store(proj, res):
    """把解析结果写进项目 dict（调用方负责 save_library）。"""
    if isinstance(proj, dict) and isinstance(res, dict) and res.get("ra") is not None:
        proj["sky_solve"] = dict(res)
        return True
    return False


def store_to_library(pid, res):
    """按项目 id 写回项目库（解析是后台线程，库可能已被别处改过，重新读一遍再改）。"""
    if not pid or not isinstance(res, dict):
        return False
    try:
        from .model import load_library, save_library
        lib = load_library()
        hit = False
        for p in lib:
            if str(p.get("id") or "") == str(pid):
                p["sky_solve"] = dict(res)
                hit = True
                break
        if not hit:
            return False
        return bool(save_library(lib))
    except Exception:
        return False
