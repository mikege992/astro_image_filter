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
from i18n import t  # i18n
import io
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
MAX_UPLOAD = 60 * 1024 * 1024          # 60 MB：缩图之后实际只有 0.5 MB 上下
SMALL_FILE = 6 * 1024 * 1024           # 原图小于这个、长边也够小 → 原样送，不重编码
LONG_SIDE = 1600                       # 送解前缩到这个长边（像素）
JPEG_Q = 90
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
    """挑一张送去解析 → (路径, 中文来源)；都没有返回 ("", "")。

    ★★ 必须与星图贴图选**同一张**。贴图走 `tiles.source_of()` → `pm.auto_cover()`，
    解析给出的中心 / 视场 / 倾斜角 / 左右手性都是「这张图」自己的属性；两边不是
    同一张时，位置会偏，甚至整幅翻过去 —— M31 就是解析走参考帧（那张原始 FITS
    是倒的）、贴的却是成片导出的 jpg（v3.1.206 修）。
    """
    if not isinstance(proj, dict):
        return "", ""
    # ① 与贴图同一个出口：用户手选的封面，否则输出目录里最新的成片
    try:
        from .cover import auto_cover
        path, origin = auto_cover(proj)
    except Exception:
        path, origin = "", ""
    path = str(path or "").strip()
    if path and os.path.isfile(path) and os.path.splitext(path)[1].lower() in IMG_EXT + FIT_EXT:
        return path, str(origin or "") or t("项目原图")
    # ② 兜底：自定义封面（只认位图 / FITS，别把奇怪后缀送去）
    p = str(proj.get("cover") or "").strip()
    if p and os.path.isfile(p) and os.path.splitext(p)[1].lower() in IMG_EXT + FIT_EXT:
        return p, t("自定义封面")
    # ③ 成品堆栈的 PNG 预览图：取记录里还存在的、最新的那张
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
        return pngs[-1][1], t("成品预览")
    # ④ 参考帧
    ref = _ref_frame_path(proj)
    if ref and os.path.isfile(ref):
        return ref, t("参考帧")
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
    # ① sig 形如 `<路径>|<mtime>`：直接核文件，不重新扫输出目录（34 个项目也不卡）
    path, _, mt = sig.rpartition("|")
    try:
        if not (os.path.isfile(path) and int(mt) == int(os.path.getmtime(path))):
            return None
    except (OSError, TypeError, ValueError):
        return None
    # ② 而且它仍是「现在贴的那张」：换了自定义封面、出了新成品就作废。
    #    此前只核①（那张旧文件还在不在），换了封面照样按旧图的位置贴 —— 宇宙问号
    #    就这么偏了 3~6 角分（v3.1.206）。
    try:
        if signature(proj) != sig:
            return None
    except Exception:
        return None
    return res


def outdated(proj):
    """解过、但这张图已经换了 / 没了 → True。

    `solved()` 只答「现在能不能用」，界面上还要区分「从没解过」与「解过但作废了」：
    后者要提示用户重新解一次，而不是当成没解过悄悄退回帧头坐标。
    """
    if not isinstance(proj, dict):
        return False
    res = proj.get("sky_solve")
    if not isinstance(res, dict) or not res:
        return False
    return solved(proj) is None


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


# ---------------------------------------------------------------- 送解前缩图
def _prepare(path):
    """把图准备成能顺利上传的小 JPEG → (字节, 宽, 高, zoom)。

    **为什么必须缩**（v3.1.194）：实测这台机器上 0.5 MB 要传 11 秒。用户库里
    20/22 张待解图超过 8 MB，最大 80 MB —— 上传几分钟，服务器或中间层早就把
    连接切了，报 `SSL: UNEXPECTED_EOF_WHILE_READING`。缩到长边 1600 px 后
    0.5 MB 左右，11 秒传完、38 秒解出（已用 M 31 实帧跑通）。

    星点解析不需要原图分辨率：1500 px 的图足够认出 100 颗以上星点。
    `zoom` ＝ 原图长边 ÷ 缩图长边；原图的角秒/像素 = 缩图的角秒/像素 ÷ zoom，
    视场角则直接用「缩图像素数 × 缩图角秒/像素」，不要拿原图尺寸去乘缩图尺度。
    """
    ext = os.path.splitext(path)[1].lower()
    try:
        size = os.path.getsize(path)
    except OSError as e:
        raise RuntimeError(t("读不到要解析的图：%s") % (e,))

    # 本来就小：原样送，省一次重编码（FITS 直接送也能解）
    if size <= SMALL_FILE and ext in IMG_EXT + FIT_EXT:
        w, h = image_size(path)
        if w and h and max(w, h) <= LONG_SIDE:
            try:
                with open(path, "rb") as f:
                    return f.read(), int(w), int(h), 1.0
            except OSError as e:
                raise RuntimeError(t("读不到要解析的图：%s") % (e,))

    if ext in FIT_EXT:
        im, w0, h0 = _fits_to_image(path)
    else:
        im, w0, h0 = _bitmap_to_image(path)

    k = min(1.0, LONG_SIDE / float(max(w0, h0) or 1))
    if k < 1.0:
        im = im.resize((max(1, int(round(w0 * k))), max(1, int(round(h0 * k)))),
                       _lanczos())
    buf = io.BytesIO()
    try:
        im.save(buf, "JPEG", quality=JPEG_Q, optimize=True)
    except OSError as e:
        raise RuntimeError(t("生成上传用的缩图失败：%s") % (e,))
    return buf.getvalue(), im.width, im.height, w0 / float(max(1, im.width))


def _lanczos():
    from PIL import Image
    return Image.LANCZOS


def _fits_to_image(path):
    """FITS → 8 位 RGB 图。

    ★★ 先走**引擎的读帧链路**（`astro_stack.read_frame_hwc` + `stretch_to_8bit`），
    与星图贴图渲染 FITS 用的是同一份代码 —— 解析看到的朝向必须和画面上贴出去的
    朝向一字不差，否则左右手性 / 旋转角会整体错开（v3.1.206）。引擎不可用时才
    退回下面这套自己读数、自己拉伸的老办法。
    """
    try:
        import numpy as np
        from PIL import Image
    except ImportError as e:
        raise RuntimeError(t("这台机器缺 %s，读不了 FITS。改用封面或成品 PNG 再试")
                           % (getattr(e, "name", "") or t("图像库")))
    try:
        import astro_stack as astack
        hwc, _layout = astack.read_frame_hwc(path, {"debayer": True,
                                                    "bayer_pattern": "auto"})
        img8 = astack.stretch_to_8bit(hwc, 0.5, 99.6, 2.5)
        if img8.ndim == 2:
            img8 = np.repeat(img8[:, :, None], 3, axis=2)
        h0, w0 = int(img8.shape[0]), int(img8.shape[1])
        return Image.fromarray(np.ascontiguousarray(img8)).convert("RGB"), w0, h0
    except Exception:
        pass                                  # 引擎不在 / 读不了，走下面的老路
    try:
        from astropy.io import fits
    except ImportError as e:
        raise RuntimeError(t("这台机器缺 %s，读不了 FITS。改用封面或成品 PNG 再试")
                           % (getattr(e, "name", "") or t("图像库")))
    try:
        with fits.open(path, memmap=False) as hdus:
            data = None
            for hdu in hdus:
                d = getattr(hdu, "data", None)
                if d is not None and getattr(d, "ndim", 0) >= 2:
                    data = d
                    break
        if data is None:
            raise RuntimeError(t("这个 FITS 里没有图像数据"))
        a = np.asarray(data, dtype=np.float32)
        if a.ndim == 3:
            # 通道在前（3, H, W）还是 通道在后（H, W, 3），取第一个平面即可
            a = a[0] if a.shape[0] in (1, 3, 4) and a.shape[0] < a.shape[-1] else a[..., 0]
        h0, w0 = int(a.shape[0]), int(a.shape[1])
        good = a[np.isfinite(a)]
        if good.size == 0:
            raise RuntimeError(t("这个 FITS 里没有有效像素"))
        lo, hi = np.percentile(good, [1.0, 99.7])
        a = np.nan_to_num(a, nan=float(lo), posinf=float(hi), neginf=float(lo))
        a = np.clip((a - float(lo)) / max(float(hi - lo), 1e-6), 0.0, 1.0)
        a = np.arcsinh(a * 12.0) / float(np.arcsinh(12.0))
        im = Image.fromarray((a * 255.0).astype(np.uint8), "L").convert("RGB")
        return im, w0, h0
    except RuntimeError:
        raise
    except MemoryError:
        raise RuntimeError(t("这张 FITS 太大，内存装不下。换封面或成品 PNG 再试"))
    except Exception as e:
        raise RuntimeError(t("这个 FITS 读不了：%s") % (e,))


def _bitmap_to_image(path):
    """位图 → RGB 图（保留原尺寸信息，后续统一缩）。"""
    try:
        from PIL import Image
    except ImportError:
        raise RuntimeError(t("这台机器缺 Pillow，读不了图片"))
    try:
        im = Image.open(path)
        w0, h0 = int(im.width), int(im.height)
        try:
            im.draft("RGB", (LONG_SIDE * 2, LONG_SIDE * 2))   # JPEG 可少解一半像素
        except (AttributeError, ValueError):
            pass
        im.load()
        if im.mode in ("RGBA", "LA", "P"):
            im = im.convert("RGBA")
            bg = Image.new("RGB", im.size, (0, 0, 0))
            bg.paste(im, mask=im.split()[-1])
            im = bg
        elif im.mode != "RGB":
            im = im.convert("RGB")
        return im, w0, h0
    except Exception as e:
        raise RuntimeError(t("这张图打不开（格式不支持或文件已损坏）：%s")
                           % (os.path.basename(path) or e,))


# ---------------------------------------------------------------- HTTP
def _net_reason(e):
    """网络异常 → 一句人话。用户看不懂 `SSL: UNEXPECTED_EOF_WHILE_READING`。"""
    txt = str(getattr(e, "reason", e) or e)
    low = txt.lower()
    if "eof" in low or "ssl" in low or "reset" in low or "aborted" in low \
            or "broken pipe" in low:
        return t("连接被中途断开（网速慢或图太大），稍后重试")
    if "timed out" in low or "timeout" in low:
        return t("连接超时（网速慢或服务器忙）")
    if "getaddrinfo" in low or "name or service" in low or "nodename" in low:
        return t("域名解析失败，检查网络或代理设置")
    if "refused" in low:
        return t("服务器拒绝连接（端口不通，或代理软件没开）")
    return t("连不上解析服务器（%s）") % txt[:80]


def _read_json(req, timeout, tries=3):
    """发请求取 JSON。网络类错误自动重试（真机链路上传一张 0.5 MB 也要 11 秒，
    偶发断流很常见）；HTTP 业务错误与返回格式问题不重试，直接报出来。"""
    raw = None
    for i in range(max(1, int(tries))):
        try:
            with urllib.request.urlopen(req, timeout=timeout) as r:
                raw = r.read()
            break
        except urllib.error.HTTPError as e:
            # 5xx 多是「服务器忙」，等一会儿再来；其余（如 401/403）是业务错误，直接报
            if e.code in (500, 502, 503, 504):
                if i + 1 < max(1, int(tries)):
                    time.sleep(3.0 * (i + 1))
                    continue
                raise RuntimeError(t("解析服务现在太忙（服务器返回 %s），过一会儿再点一次")
                                   % e.code)
            detail = ""
            try:
                detail = e.read().decode("utf-8", "replace").strip()[:160]
            except Exception:
                pass
            raise RuntimeError(t("服务器返回 %s%s")
                               % (e.code, ("：" + detail) if detail else ""))
        except Exception as e:                    # URLError / SSLError / 断流 / 超时
            if i + 1 < max(1, int(tries)):
                time.sleep(2.0 * (i + 1))
                continue
            raise RuntimeError(_net_reason(e))
    if raw is None:
        raise RuntimeError(t("连不上解析服务器"))
    try:
        return json.loads(raw.decode("utf-8", "replace"))
    except ValueError:
        raise RuntimeError(t("解析服务器返回的不是正常数据"))


def _get_json(url, timeout=40, tries=3):
    return _read_json(urllib.request.Request(url), timeout, tries)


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
        raise RuntimeError(t("登录被拒：%s") % (msg or t("API key 可能不对")))
    return str(r.get("session") or "")


def _upload(url, sess, blob, filename="upload.jpg", mime="image/jpeg"):
    """把已经准备好的字节传上去 → subid。缩图在 `_prepare` 里做完了。"""
    size = len(blob or b"")
    if not size:
        raise RuntimeError(t("要传的图是空的"))
    if size > MAX_UPLOAD:
        raise RuntimeError(t("这张图有 %.0f MB，超过 %d MB 上限")
                           % (size / 1048576.0, MAX_UPLOAD >> 20))
    boundary = "----aifsky%s" % int(time.time() * 1000)
    payload = {"session": sess, "publicly_visible": "n",
               "allow_modifications": "n"}
    body = bytearray()
    body += ("--%s\r\nContent-Disposition: form-data; name=\"request-json\"\r\n\r\n%s\r\n"
             % (boundary, json.dumps(payload))).encode("utf-8")
    body += ("--%s\r\nContent-Disposition: form-data; name=\"file\";"
             " filename=\"%s\"\r\nContent-Type: %s\r\n\r\n"
             % (boundary, filename, mime)).encode("utf-8")
    body += blob
    body += ("\r\n--%s--\r\n" % boundary).encode("utf-8")
    req = urllib.request.Request(url + "/api/upload", data=bytes(body), headers={
        "Content-Type": "multipart/form-data; boundary=%s" % boundary})
    r = _read_json(req, 180)
    if not isinstance(r, dict) or r.get("status") != "success":
        msg = str((r or {}).get("errormessage") or "") if isinstance(r, dict) else ""
        raise RuntimeError(t("上传失败：%s") % (msg or t("服务器没接受这张图")))
    try:
        return int(r.get("subid"))
    except (TypeError, ValueError):
        raise RuntimeError(t("上传成功但没拿到任务号"))


def _wait_job(url, subid, deadline, should_stop):
    """等这一份提交排到、解完 → 返回 job id。失败 / 超时 / 被叫停都抛 RuntimeError。

    轮询期间允许偶发断流：连续 3 次拿不到才认为真断了。解析本身要几十秒到几分钟，
    期间网络抽一下就整单作废太可惜。
    """
    job_id = 0
    miss = 0
    while True:
        if should_stop and should_stop():
            raise RuntimeError(t("已停止"))
        if time.time() > deadline:
            raise RuntimeError(t("等太久了（超过 %d 分钟）。服务器排队慢，"
                               "可以稍后再点一次解析") % (JOB_TIMEOUT // 60))
        try:
            if not job_id:
                s = _get_json("%s/api/submissions/%d" % (url, subid), tries=2)
                jobs = s.get("jobs") if isinstance(s, dict) else None
                if jobs:
                    try:
                        job_id = int(jobs[0])
                    except (TypeError, ValueError):
                        job_id = 0
                if not job_id:
                    miss = 0
                    time.sleep(POLL_SEC)
                    continue
            j = _get_json("%s/api/jobs/%d" % (url, job_id), tries=2)
        except RuntimeError:
            miss += 1
            if miss >= 3:
                raise
            time.sleep(POLL_SEC * 2)
            continue
        miss = 0
        st = str((j or {}).get("status") or "")
        if st == "success":
            return job_id
        if st == "failure":
            raise RuntimeError(t("解析失败：这张图没能认出星点（换封面或换成参考帧再试）"))
        time.sleep(POLL_SEC)


def _calibration(url, job_id):
    c = _get_json("%s/api/jobs/%d/calibration" % (url, job_id))
    if not isinstance(c, dict):
        raise RuntimeError(t("解析完成但没取到定位结果"))
    try:
        ra = float(c.get("ra"))
        dec = float(c.get("dec"))
    except (TypeError, ValueError):
        raise RuntimeError(t("解析结果里没有天球坐标"))
    try:
        pix = float(c.get("pixscale") or 0.0)
    except (TypeError, ValueError):
        pix = 0.0
    return ra % 360.0, dec, pix, c


def _wcs_corners(url, job_id):
    """取回这次解析的标定文件，算出图像四角的天球坐标 → [[ra, dec] × 4]，失败给 None。

    为什么不用服务返回的 `orientation`：那是**参考点**处的倾角，参考点常常不在图像
    中心。高赤纬上子午线收敛，两点能差好几度 —— 宇宙问号这张参考点离中心 3.7°，
    倾角差 3.4°，照它摆图，底边就偏了 700 角秒。四角是标定文件直接算出来的，
    没有这层近似，也没有「赤经当平面加减」的误差。
    """
    try:
        import io
        import math
        import warnings
        import urllib.request
        from astropy.io import fits
        from astropy.wcs import WCS
    except ImportError:
        return None
    try:
        with urllib.request.urlopen("%s/wcs_file/%d" % (url, int(job_id)), timeout=30) as r:
            raw = r.read()
        with warnings.catch_warnings():
            warnings.simplefilter("ignore")
            hdr = fits.getheader(io.BytesIO(raw))
            wcs = WCS(hdr)
            iw = int(hdr.get("IMAGEW") or hdr.get("NAXIS1") or 0)
            ih = int(hdr.get("IMAGEH") or hdr.get("NAXIS2") or 0)
            if iw <= 0 or ih <= 0:
                return None
            out = []
            for x, y in ((0, 0), (iw - 1, 0), (0, ih - 1), (iw - 1, ih - 1)):
                ra, dec = wcs.all_pix2world(float(x), float(y), 0)
                ra, dec = float(ra), float(dec)
                if not (math.isfinite(ra) and math.isfinite(dec)):
                    return None
                if not (-360.0 <= dec <= 90.0):
                    return None
                out.append([round(ra % 360.0, 6), round(dec, 6)])
        return out
    except Exception:
        return None


def solve_file(path, key=None, url=None, timeout=JOB_TIMEOUT, should_stop=None):
    """把一张图送去解析 → (结果 dict, 错误串)。成功时错误串为空。"""
    key = api_key() if key is None else str(key or "").strip()
    if not key:
        return None, t("还没填解析网站的 API key（设置 → 星图 → 解析服务）")
    if not path or not os.path.isfile(path):
        return None, t("找不到要解析的图")
    url = (url or api_url()).rstrip("/")
    w, h = image_size(path)
    # 送解的是缩图（见 `_prepare`）；pix 是缩图的角秒/像素，要乘回去才是原图口径
    try:
        blob, pw, ph, scale = _prepare(path)
    except RuntimeError as e:
        return None, str(e)
    if w <= 0 or h <= 0:
        w, h = int(round(pw * scale)), int(round(ph * scale))
    deadline = time.time() + max(60, int(timeout))
    try:
        sess = _login(url, key)
        subid = _upload(url, sess, blob)
        job_id = _wait_job(url, subid, deadline, should_stop)
        ra, dec, pix, c = _calibration(url, job_id)
    except RuntimeError as e:
        return None, str(e)
    if pix <= 0:
        return None, t("解析结果里没有像素尺度，量不出贴图大小")
    try:
        orient = float(c.get("orientation") or 0.0)
    except (TypeError, ValueError):
        orient = 0.0
    # 左右手性：+1 = 正常（东在左），-1 = 镜像（处理过程中翻过面）。0 = 服务没给。
    try:
        parity = int(round(float(c.get("parity") or 0)))
    except (TypeError, ValueError):
        parity = 0
    # 视场用「缩图像素数 × 缩图像素尺度」算，等价于原图口径，且不受取整误差影响
    fw = (pw * pix / 3600.0) if pw > 0 else 0.0
    fh = (ph * pix / 3600.0) if ph > 0 else 0.0
    if not (fw > 0 and fh > 0):
        # 拿不到像素尺寸时，用服务给出的视场半径兜底（宁可略大，别把图贴小）
        try:
            r = float(c.get("radius") or 0.0)
        except (TypeError, ValueError):
            r = 0.0
        if r > 0:
            fw = fh = 2.0 * r
    res = {"ra": round(ra, 6), "dec": round(dec, 6),
           # pix 是缩图的角秒/像素；原图每像素对应更小的角度 → 除以放大倍数
           "pixscale": round(pix / max(scale, 1e-6), 5), "orient": round(orient, 3),
           "parity": parity,
           "w": int(w), "h": int(h), "up_side": int(max(pw, ph)),
           "fw": round(fw, 5), "fh": round(fh, 5),
           "file": path, "sig": signature_of(path),
           "at": time.strftime("%Y-%m-%d %H:%M:%S"), "job": int(job_id)}
    # 四角（左上 右上 左下 右下）：贴图直接照它摆，不再靠「中心+倾角」推。
    # 拿不到标定文件就算了 —— 网页会退回旧算法，只是位置会差一点（v3.1.207）。
    corners = _wcs_corners(url, job_id)
    if corners:
        res["corners"] = corners
    return res, ""


def solve_project(proj, key=None, url=None, timeout=JOB_TIMEOUT, should_stop=None):
    """按「封面 → 成品 PNG → 参考帧」挑一张解析整个项目 → (结果, 错误串)。"""
    path, kind = pick_image(proj)
    if not path:
        return None, t("这个项目还没有封面、成品预览图或参考帧")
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
