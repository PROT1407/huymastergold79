"""Tìm ảnh minh họa theo chủ đề có giấy phép tự do từ Openverse và Wikimedia Commons."""
from __future__ import annotations

import base64
import datetime as dt
import hashlib
import html
import io
import ipaddress
import json
import os
import re
import urllib.parse
import urllib.request
import warnings

from PIL import Image, ImageStat

UA = "H79Gold/1.0 (https://h79gold.com; news illustration)"
ALLOWED = {"cc0", "pdm", "by", "by-sa"}
MAX_BYTES = 9_500_000
VN_TZ = dt.timezone(dt.timedelta(hours=7))

# (chủ đề, từ khóa nhận diện, các cụm tìm kiếm ảnh)
TOPICS = [
    (r"\bfed\b|federal reserve|fomc|powell|cục dự trữ liên bang", ["Federal Reserve building", "Eccles Building"]),
    (r"\becb\b|european central bank|ngân hàng trung ương châu âu", ["European Central Bank", "euro banknotes"]),
    (r"\boil\b|crude|brent|opec|petroleum|hormuz|dầu mỏ|dầu thô|giá dầu", ["oil refinery", "oil tanker", "oil rig"]),
    (r"\bsilver\b|bạc", ["silver bullion", "gold bars"]),
    (r"treasur(?:y|ies)|bond yields?|\bbonds\b|trái phiếu|lợi suất", ["US Treasury Building", "Wall Street"]),
    (r"tariffs?|trade war|exports?|imports?|thuế quan|xuất khẩu", ["container ship", "shipping containers port"]),
    (r"\bdollar\b|\busd\b|greenback|đồng usd|đô la", ["US dollar bills", "dollar banknotes"]),
    (r"\bgold\b|bullion|\bvàng\b", ["gold bars", "gold bullion"]),
    (r"\bchina\b|chinese|beijing|trung quốc|bắc kinh", ["Beijing skyline", "Shanghai skyline"]),
    (r"\bindia\b|indian|ấn độ", ["Mumbai skyline", "New Delhi"]),
    (r"\bjapan\b|tokyo|nhật bản", ["Tokyo skyline", "Bank of Japan"]),
    (r"\bwar\b|missile|military|attack|strike|warship|chiến tranh|chiến sự|tấn công|quân sự", ["naval destroyer", "military aircraft"]),
    (r"stocks?|wall street|nasdaq|s&p|chứng khoán", ["stock exchange", "Wall Street"]),
    (r"inflation|interest rates?|central bank|lạm phát|lãi suất|ngân hàng trung ương", ["bank building", "coins banknotes"]),
]

BAD = re.compile(
    r"\b(?:logos?|map|maps|chart|charts|diagram|diagrams|graph|infographic|screenshot|poster|sign|signboard|"
    r"placeholder|icon|favicon|watermark|drawing|painting|illustration|cartoon|portrait|portraits|selfie|"
    r"people|person|man|men|woman|women|child|children|girl|boy|crowd|president|minister|senator|"
    r"politician|politicians|trump|biden|putin|xi jinping|soldiers?|war crimes?|dead|death|blood|"
    r"nude|naked|sexual|wedding|face|faces)\b",
    re.I,
)

STOP = {"the", "of", "and", "us", "a", "an", "in", "at", "on"}


def topic_queries(draft: dict) -> list[str]:
    custom_list = draft.get("image_queries")
    if isinstance(custom_list, list) and custom_list:
        return [str(q) for q in custom_list if str(q).strip()][:4]
    title = str(draft.get("source_title") or "") + " " + str(draft.get("card_headline") or "")
    body = str(draft.get("post_text") or "").split("\n\nNguồn:")[0]
    ranked = []
    for order, (pattern, queries) in enumerate(TOPICS):
        score = 3 * len(re.findall(pattern, title, re.I)) + len(re.findall(pattern, body, re.I))
        if score:
            ranked.append((-score, order, queries))
    ranked.sort(key=lambda x: (x[0], x[1]))
    out: list[str] = []
    custom = str(draft.get("image_query") or "").strip()
    if re.fullmatch(r"[A-Za-z][A-Za-z -]{2,50}", custom):
        out.append(custom)
    # Ưu tiên tìm cụm đầu của hai chủ đề chính, rồi tới các cụm dự phòng.
    for _, _, queries in ranked[:2]:
        out.append(queries[0])
    for _, _, queries in ranked[:1]:
        out.extend(queries[1:])
    out.append("gold bars")
    return list(dict.fromkeys(out))[:4]


def _clean(value) -> str:
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", " ", str(value or "")))).strip()


def check_public_url(url: str) -> None:
    p = urllib.parse.urlsplit(url)
    if p.scheme not in ("http", "https") or not p.hostname or p.username or p.password:
        raise ValueError("URL không hợp lệ")
    host = p.hostname.lower().rstrip(".")
    if host == "localhost" or host.endswith((".localhost", ".local")) or "." not in host:
        raise ValueError("URL không công khai")
    try:
        addr = ipaddress.ip_address(host)
    except ValueError:
        return
    if not addr.is_global:
        raise ValueError("URL không công khai")


class _Redirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        check_public_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def _encode_url(url: str) -> str:
    p = urllib.parse.urlsplit(url)
    host = p.netloc if p.netloc.isascii() else p.netloc.encode("idna").decode("ascii")
    return urllib.parse.urlunsplit((
        p.scheme, host,
        urllib.parse.quote(p.path, safe="/%:@!$&'()*+,;=-._~"),
        urllib.parse.quote(p.query, safe="%:@!$&'()*+,;=/?-._~"),
        "",
    ))


def _get_json(base: str, params: dict) -> dict:
    url = base + "?" + urllib.parse.urlencode(params)
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "application/json"})
    with urllib.request.urlopen(req, timeout=15) as resp:
        return json.loads(resp.read(3_000_000).decode("utf-8"))


def license_label(code: str, version: str = "") -> str:
    if code == "cc0":
        return "CC0"
    if code == "pdm":
        return "Public domain"
    return ("CC " + code.upper() + (" " + version if version else "")).strip()


SOURCE_NAMES = {
    "flickr": "Flickr", "wikimedia": "Wikimedia Commons", "wikimedia commons": "Wikimedia Commons",
    "rawpixel": "rawpixel", "stocksnap": "StockSnap", "nappy": "nappy",
    "smithsonian": "Smithsonian", "met": "The Met", "rijksmuseum": "Rijksmuseum",
    "nasa": "NASA", "inaturalist": "iNaturalist",
}


def search_openverse(query: str) -> list[dict]:
    d = _get_json("https://api.openverse.org/v1/images/", {
        "q": query,
        "license_type": "commercial",
        "license": "cc0,pdm,by,by-sa",
        "aspect_ratio": "wide",
        "category": "photograph",
        "mature": "false",
        "page_size": 20,
    })
    out = []
    for x in d.get("results") or []:
        if not isinstance(x, dict) or x.get("mature"):
            continue
        lic = str(x.get("license") or "").lower()
        if lic not in ALLOWED or not x.get("url"):
            continue
        source = str(x.get("source") or x.get("provider") or "Openverse")
        title = _clean(x.get("title"))
        tags = " ".join(_clean(t.get("name")) for t in (x.get("tags") or []) if isinstance(t, dict))
        out.append({
            "id": "openverse:" + str(x.get("id") or ""),
            "url": str(x["url"]),
            "page": str(x.get("foreign_landing_url") or x.get("detail_url") or ""),
            "title": title[:200],
            "description": (title + " " + tags)[:1200],
            "author": _clean(x.get("creator"))[:100],
            "source": SOURCE_NAMES.get(source.lower(), source),
            "license": lic,
            "license_label": license_label(lic, str(x.get("license_version") or "")),
            "width": x.get("width") or 0,
            "height": x.get("height") or 0,
        })
    return out


def wikimedia_license(meta: dict) -> tuple[str, str]:
    def val(k):
        v = meta.get(k) or {}
        return _clean(v.get("value") if isinstance(v, dict) else v)

    short = val("LicenseShortName")
    low = short.lower().strip()
    if val("Restrictions"):
        return "", ""
    m = re.fullmatch(r"cc[ -]by(-sa)?(?:[ -](\d(?:\.\d)?))?(?:\s+[a-z]{2,3})?", low)
    if m:
        code = "by-sa" if m.group(1) else "by"
        return code, license_label(code, m.group(2) or "")
    if re.fullmatch(r"cc0(?:[ -].*)?|cc zero.*", low):
        return "cc0", "CC0"
    if low in ("public domain", "pd", "pdm") or low.startswith("pd-"):
        return "pdm", "Public domain"
    return "", ""


def search_wikimedia(query: str) -> list[dict]:
    d = _get_json("https://commons.wikimedia.org/w/api.php", {
        "action": "query", "format": "json", "generator": "search",
        "gsrnamespace": 6, "gsrsearch": query + " filetype:bitmap", "gsrlimit": 20,
        "prop": "imageinfo", "iiprop": "url|size|mime|extmetadata", "iiurlwidth": 1280,
    })
    pages = list(((d.get("query") or {}).get("pages") or {}).values())
    pages.sort(key=lambda p: p.get("index", 0))
    out = []
    for p in pages:
        info = (p.get("imageinfo") or [{}])[0]
        meta = info.get("extmetadata") or {}
        lic, label = wikimedia_license(meta)
        if lic not in ALLOWED or info.get("mime") not in ("image/jpeg", "image/png", "image/webp"):
            continue
        def val(k):
            v = meta.get(k) or {}
            return _clean(v.get("value") if isinstance(v, dict) else v)
        title = _clean(str(p.get("title") or "").removeprefix("File:"))
        url = info.get("thumburl") or info.get("url") or ""
        if not url:
            continue
        out.append({
            "id": "wikimedia:" + str(p.get("pageid") or p.get("title") or ""),
            "url": url,
            "page": str(info.get("descriptionurl") or ""),
            "title": title[:200],
            "description": (title + " " + val("ImageDescription") + " " + val("Categories"))[:1200],
            "author": val("Artist")[:100],
            "source": "Wikimedia Commons",
            "license": lic,
            "license_label": label,
            "width": info.get("width") or 0,
            "height": info.get("height") or 0,
        })
    return out


def attribution(photo: dict) -> str:
    if photo.get("license") not in ("by", "by-sa"):
        return ""
    return f"Ảnh: {photo.get('author')} / {photo.get('source')}, {photo.get('license_label')}"


def _norm_url(url: str) -> str:
    p = urllib.parse.urlsplit(str(url or ""))
    return urllib.parse.urlunsplit(("", p.netloc.lower(), urllib.parse.unquote(p.path), "", "")) if p.netloc else ""


def recent_photos(state: dict, now: dt.datetime | None = None) -> list[dict]:
    ref = now or dt.datetime.now(VN_TZ)
    out = []
    for x in state.get("recent_images") or []:
        if not isinstance(x, dict):
            continue
        try:
            used = dt.datetime.fromisoformat(str(x.get("used_at") or ""))
            if used.tzinfo is None:
                used = used.replace(tzinfo=VN_TZ)
        except ValueError:
            continue
        if (ref - used).total_seconds() < 7 * 86400:
            out.append(x)
    for d in state.get("pending") or []:
        p = d.get("photo") if isinstance(d, dict) else None
        if isinstance(p, dict):
            out.append(p)
    return out


def _dhash(data: bytes) -> str:
    with Image.open(io.BytesIO(data)) as im:
        small = im.convert("L").resize((9, 8))
        px = list(small.tobytes())
    bits = 0
    for y in range(8):
        for x in range(8):
            bits = (bits << 1) | int(px[y * 9 + x] > px[y * 9 + x + 1])
    return f"{bits:016x}"


def is_duplicate(photo: dict, recent: list[dict]) -> bool:
    urls = {_norm_url(photo.get("url")), _norm_url(photo.get("page"))} - {""}
    for old in recent:
        if photo.get("id") and photo.get("id") == old.get("id"):
            return True
        old_urls = {_norm_url(old.get("url")), _norm_url(old.get("page"))} - {""}
        if urls & old_urls:
            return True
        if photo.get("sha256") and photo.get("sha256") == old.get("sha256"):
            return True
        if photo.get("dhash") and old.get("dhash"):
            try:
                if bin(int(photo["dhash"], 16) ^ int(old["dhash"], 16)).count("1") <= 4:
                    return True
            except ValueError:
                pass
    return False


def validate_image(data: bytes, content_type: str) -> tuple[bytes, str, tuple[int, int]]:
    ctype = (content_type or "").split(";")[0].strip().lower()
    types = {"image/jpeg": "JPEG", "image/jpg": "JPEG", "image/png": "PNG", "image/webp": "WEBP"}
    if ctype not in types:
        raise ValueError("không phải định dạng ảnh được hỗ trợ")
    if not 5_000 <= len(data) <= MAX_BYTES:
        raise ValueError("dung lượng ảnh không phù hợp")
    with warnings.catch_warnings():
        warnings.simplefilter("error", Image.DecompressionBombWarning)
        with Image.open(io.BytesIO(data)) as im:
            fmt, size = im.format, im.size
            if size[0] * size[1] > 50_000_000:
                raise ValueError("ảnh quá lớn")
            im.verify()
        with Image.open(io.BytesIO(data)) as im:
            im.load()
            thumb = im.convert("RGB")
            thumb.thumbnail((100, 100))
            std = max(ImageStat.Stat(thumb).stddev)
    if fmt != types[ctype]:
        raise ValueError("nội dung ảnh không khớp content-type")
    w, h = size
    if w < 800 or h < 300:
        raise ValueError("ảnh nhỏ hơn 800px")
    if w < h * 1.15 or w + h > 10000:
        raise ValueError("ảnh không phải ảnh ngang phù hợp")
    if std < 3:
        raise ValueError("ảnh trống")
    if fmt == "WEBP":
        with Image.open(io.BytesIO(data)) as im:
            rgba = im.convert("RGBA")
            bg = Image.new("RGB", rgba.size, (255, 255, 255))
            bg.paste(rgba, mask=rgba.getchannel("A"))
            out = io.BytesIO()
            bg.save(out, "JPEG", quality=92)
        data = out.getvalue()
        if len(data) > MAX_BYTES:
            raise ValueError("ảnh quá lớn")
        return data, "image/jpeg", size
    return data, "image/png" if fmt == "PNG" else "image/jpeg", size


def download_image(url: str) -> tuple[bytes, str, tuple[int, int]]:
    check_public_url(url)
    req = urllib.request.Request(_encode_url(url), headers={
        "User-Agent": UA, "Accept": "image/jpeg,image/png,image/webp;q=0.8",
    })
    with urllib.request.build_opener(_Redirect()).open(req, timeout=15) as resp:
        data = resp.read(MAX_BYTES + 1)
        ctype = resp.headers.get("Content-Type", "")
    return validate_image(data, ctype)


def visual_check(data: bytes, query: str) -> bool:
    """Dùng Gemini miễn phí để loại ảnh lệch chủ đề, ảnh có người, logo hoặc bản đồ."""
    key = (os.environ.get("GEMINI_API_KEY") or "").strip()
    if not key:
        return False
    with Image.open(io.BytesIO(data)) as im:
        preview = im.convert("RGB")
        preview.thumbnail((768, 768))
        buf = io.BytesIO()
        preview.save(buf, "JPEG", quality=82)
    prompt = (
        f"Kiểm tra ảnh minh họa cho chủ đề: {query}. "
        "Chỉ chấp nhận nếu đây là ảnh chụp thật, có liên quan rõ ràng đến chủ đề, "
        "không có người nhận diện được (đặc biệt là chính trị gia hoặc người riêng tư), "
        "không phải logo, bản đồ, biểu đồ, ảnh chủ yếu là chữ, không có watermark, "
        "không có nội dung bạo lực hoặc phản cảm. "
        'Trả về JSON: {"suitable": true} hoặc {"suitable": false}.'
    )
    body = json.dumps({
        "contents": [{"role": "user", "parts": [
            {"text": prompt},
            {"inline_data": {"mime_type": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode("ascii")}},
        ]}],
        "generationConfig": {"temperature": 0, "maxOutputTokens": 300, "responseMimeType": "application/json"},
    }).encode()
    models = list(dict.fromkeys([
        (os.environ.get("GEMINI_MODEL") or "gemini-3.5-flash-lite").strip(),
        "gemini-3.1-flash-lite",
    ]))
    for model in models:
        req = urllib.request.Request(
            f"https://generativelanguage.googleapis.com/v1beta/models/{urllib.parse.quote(model)}:generateContent",
            data=body, method="POST",
            headers={"Content-Type": "application/json", "x-goog-api-key": key},
        )
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                d = json.loads(resp.read().decode())
            parts = ((d.get("candidates") or [{}])[0].get("content") or {}).get("parts") or []
            text = "".join(p.get("text", "") for p in parts if isinstance(p, dict))
            obj = json.loads(text.strip())
            return isinstance(obj, dict) and obj.get("suitable") is True
        except Exception as ex:
            print(f"Không kiểm tra được ảnh ({model}: {type(ex).__name__})")
    return False


def _stem(w: str) -> str:
    if len(w) > 4 and w.endswith("s"):
        return w[:-1]
    return w


def rank_candidates(items: list[dict], query: str) -> list[dict]:
    words = [_stem(w) for w in re.findall(r"[a-z0-9]+", query.lower()) if len(w) > 2 and w not in STOP]
    ranked = []
    for i, x in enumerate(items):
        desc = (str(x.get("description") or "") + " " + str(x.get("title") or "")).lower()
        if BAD.search(desc):
            continue
        if x.get("license") not in ALLOWED:
            continue
        if x.get("license") in ("by", "by-sa") and (
            not x.get("author") or str(x.get("author")).lower() in ("unknown", "unknown author", "anonymous")
        ):
            continue
        try:
            w, h = int(x.get("width") or 0), int(x.get("height") or 0)
        except (ValueError, TypeError):
            w, h = 0, 0
        if w and (w < 800 or (h and w < h * 1.15)):
            continue
        tokens = {_stem(t) for t in re.findall(r"[a-z0-9]+", desc)}
        title_tokens = {_stem(t) for t in re.findall(r"[a-z0-9]+", str(x.get("title") or "").lower())}
        matches = sum(1 for word in words if word in tokens)
        if words and matches < min(2, len(words)):
            continue
        score = matches * 2 + sum(2 for word in words if word in title_tokens)
        if x.get("license") in ("cc0", "pdm"):
            score += 1
        if not w:
            score -= 1
        ranked.append((-score, i, x))
    ranked.sort(key=lambda r: (r[0], r[1]))
    return [r[2] for r in ranked]


def find_photo(draft: dict, state: dict):
    """Trả về (metadata, bytes, mime) hoặc None."""
    recent = recent_photos(state)
    tried: set[str] = set()
    attempts = 0
    checks = 0
    deadline_queries = topic_queries(draft)
    for qi, query in enumerate(deadline_queries):
        providers = (search_openverse, search_wikimedia)
        for provider in providers:
            try:
                items = provider(query)
            except Exception as ex:
                print(f"{getattr(provider, 'provider_name', 'image search')} lỗi ({type(ex).__name__})")
                continue
            ranked = rank_candidates(items, query)
            per_search = 0
            for item in ranked:
                if item["id"] in tried or is_duplicate(item, recent):
                    continue
                tried.add(item["id"])
                if attempts >= 12 or checks >= 6:
                    return None
                attempts += 1
                per_search += 1
                try:
                    data, mime, _ = download_image(item["url"])
                    photo = {k: item[k] for k in (
                        "id", "url", "page", "title", "author", "source", "license", "license_label"
                    )}
                    photo.update({
                        "query": query,
                        "sha256": hashlib.sha256(data).hexdigest(),
                        "dhash": _dhash(data),
                        "used_at": dt.datetime.now(VN_TZ).isoformat(),
                    })
                    if not is_duplicate(photo, recent):
                        checks += 1
                        if visual_check(data, query):
                            return photo, data, mime
                except Exception as ex:
                    print(f"Bỏ qua ảnh ({type(ex).__name__}: {str(ex)[:100]})")
                if per_search >= 3:
                    break
    return None


def redownload(photo: dict) -> tuple[bytes, str]:
    if not isinstance(photo, dict) or photo.get("license") not in ALLOWED:
        raise ValueError("không có giấy phép ảnh hợp lệ")
    data, mime, _ = download_image(str(photo.get("url") or ""))
    if hashlib.sha256(data).hexdigest() != photo.get("sha256"):
        raise ValueError("ảnh đã thay đổi so với bản xem trước")
    return data, mime


def record_photo(state: dict, draft: dict, now: dt.datetime | None = None) -> None:
    ref = now or dt.datetime.now(VN_TZ)
    kept = []
    for x in state.get("recent_images") or []:
        try:
            used = dt.datetime.fromisoformat(str(x["used_at"]))
            if used.tzinfo is None:
                used = used.replace(tzinfo=VN_TZ)
            if (ref - used).total_seconds() < 7 * 86400:
                kept.append(x)
        except (KeyError, TypeError, ValueError):
            continue
    photo = draft.get("photo")
    if isinstance(photo, dict):
        kept = [x for x in kept if x.get("id") != photo.get("id")]
        kept.append({k: photo.get(k) for k in ("id", "url", "page", "sha256", "dhash")} | {"used_at": ref.isoformat()})
    if kept or "recent_images" in state:
        state["recent_images"] = kept[-100:]
