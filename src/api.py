# -*- coding: utf-8 -*-
"""
京东 PC 搜索接口（api.m.jd.com/api, functionId=pc_search_searchWare）请求示例

加密参数 h5st 由 src/h5st.py 里的 iv8 上下文本地生成，见 分析报告.md。

用法：
    python api.py 口红
    python api.py "戴可思 面霜" --page 1
    python api.py 口红 --mode none     # 验证用：不带 h5st
    python api.py 口红 --mode fake     # 验证用：伪造 h5st

Cookie 读取顺序：
    1) --cookie 参数
    2) 环境变量 JD_COOKIE_FILE
    3) 项目目录 cookies/jd.txt（已 .gitignore，不会上传 GitHub）
"""
import argparse
import json
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path
from urllib.parse import quote

try:
    from curl_cffi import requests as http_requests
    _IMPERSONATE = "chrome123"   # 与抓包环境 UA / sec-ch-ua (Chrome/123) 保持一致
except Exception:  # 没装 curl_cffi 时退回 requests
    import requests as http_requests
    _IMPERSONATE = None

sys.path.insert(0, str(Path(__file__).resolve().parent))
from h5st import (  # noqa: E402
    BASE, H5stSigner, build_search_body, build_sign_params, compact_json,
)

DATA_DIR = BASE / "data"
DEFAULT_COOKIE = BASE / "cookies" / "jd.txt"
API_URL = "https://api.m.jd.com/api"
FUNCTION_ID = "pc_search_searchWare"
APPID = "search-pc-java"
DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36")


def log(msg):
    print("[%s] %s" % (datetime.now().strftime("%H:%M:%S"), msg), flush=True)


def load_cookies(path: Path = None) -> dict:
    path = Path(path or os.environ.get("JD_COOKIE_FILE") or DEFAULT_COOKIE)
    if not path.exists():
        raise FileNotFoundError(
            "找不到 Cookie 文件: %s\n请把已登录京东网页版的 Cookie 头保存到该文件（或通过 --cookie / JD_COOKIE_FILE 指定）。" % path)
    raw = path.read_text(encoding="utf-8-sig").strip().replace("\r", "").replace("\n", "")
    if raw.lower().startswith("cookie:"):
        raw = raw.split(":", 1)[1].strip()
    cookies = {}
    for part in raw.split(";"):
        part = part.strip()
        if part and "=" in part:
            k, v = part.split("=", 1)
            cookies[k.strip()] = v.strip()
    return cookies


def area_from_cookie(cookies: dict) -> str:
    """按页面 preload-search.js 的逻辑处理 ipLoc-djd：
    '19-1607-4773-62122.8375300881' -> ['19','1607','4773','62122.8375300881']
    -> 最后一段去掉小数点后的部分 -> '19_1607_4773_62122'。"""
    raw = (cookies.get("ipLoc-djd") or "19-1607-4773-62122").strip()
    parts = raw.replace("-", "_").split("_")
    last = parts[-1]
    if "." in last:
        parts[-1] = last.split(".")[0]
    return "_".join(parts)


def make_headers(keyword: str, ua: str = DEFAULT_UA) -> dict:
    return {
        "accept": "application/json, text/plain, */*",
        "accept-language": "zh-CN,zh;q=0.9",
        "cache-control": "no-cache",
        "origin": "https://search.jd.com",
        "pragma": "no-cache",
        "referer": "https://search.jd.com/Search?keyword=%s&enc=utf-8" % quote(keyword),
        "sec-ch-ua": '"Google Chrome";v="123", "Not:A-Brand";v="8", "Chromium";v="123"',
        "sec-ch-ua-mobile": "?0",
        "sec-ch-ua-platform": '"Windows"',
        "sec-fetch-dest": "empty",
        "sec-fetch-mode": "cors",
        "sec-fetch-site": "same-site",
        "user-agent": ua,
        "x-referer-page": "https://search.jd.com/Search",
        "x-rp-client": "h5_2.1.0",
    }


def build_query(cookies: dict, keyword: str, body_str: str, t_ms: str, h5st: str = None) -> dict:
    uuid = ""
    jda = cookies.get("__jda", "")
    if "." in jda:
        uuid = jda.split(".")[1]
    uuid = uuid or cookies.get("__jdu", "")
    params = {
        "appid": APPID,
        "t": t_ms,
        "client": "pc",
        "clientVersion": "1.0.0",
        "cthr": "1",
        "uuid": uuid,
        "loginType": "3",
        "keyword": keyword,
        "functionId": FUNCTION_ID,
        "body": body_str,
        "x-api-eid-token": cookies.get("3AB9D23F7A4B3CSS", ""),
    }
    if h5st is not None:
        params["h5st"] = h5st
    return params


def fake_h5st(t_ms: str) -> str:
    """伪造一个结构相似但签名错误的 h5st，用于验证服务端校验。"""
    return "20260101000000000;fakefakefakefake;f06cc;tk00fakefake;%s;5.3;%s;fakesignature" % (
        "0" * 32, t_ms)


def request_search(keyword: str, page: int = 1, page_size: int = 30, cookie_path: Path = None,
                   mode: str = "real", area: str = None, signer: H5stSigner = None,
                   timeout: int = 25, dump_path: Path = None, verbose: bool = True,
                   proxy: str = None) -> dict:
    """
    调用 pc_search_searchWare。
    mode: real（iv8 生成 h5st）/ none（不带 h5st）/ fake（伪造 h5st）
    返回: {"status": int, "text": str, "json": dict|None, "h5st": str|None, "keyword": ...}
    """
    cookies = load_cookies(cookie_path)
    area = area or area_from_cookie(cookies)
    body_obj = build_search_body(keyword, page=page, page_size=page_size, area=area)
    body_str = compact_json_safe(body_obj)
    t_ms = str(int(time.time() * 1000))

    proxy = proxy or os.environ.get("JD_PROXY") or ""
    h5st = None
    if mode == "real":
        sign_params = build_sign_params(FUNCTION_ID, body_obj, t_ms=t_ms)
        cookie_header = "; ".join("%s=%s" % (k, v) for k, v in cookies.items())
        if signer is not None:
            if not signer.cookie_header:
                signer.cookie_header = cookie_header
            if proxy and not signer.proxy:
                signer.proxy = proxy
            res = signer.sign(sign_params)
        else:
            with H5stSigner(cookie_header=cookie_header, proxy=proxy) as s:
                res = s.sign(sign_params)
        h5st = res["h5st"]
        if verbose:
            log("h5st = %s..." % h5st[:90])
    elif mode == "fake":
        h5st = fake_h5st(t_ms)
    elif mode == "none":
        h5st = None
    else:
        raise ValueError("未知 mode: %r" % (mode,))

    params = build_query(cookies, keyword, body_str, t_ms, h5st)
    headers = make_headers(keyword)

    proxies = {"http": proxy, "https": proxy} if proxy else {}
    if _IMPERSONATE:
        r = http_requests.get(API_URL, params=params, headers=headers, cookies=cookies,
                              impersonate=_IMPERSONATE, timeout=timeout, proxies=proxies)
    else:
        import requests
        s = requests.Session()
        s.trust_env = False
        r = s.get(API_URL, params=params, headers=headers, cookies=cookies, timeout=timeout, proxies=proxies)

    status, text = r.status_code, r.text
    if verbose:
        log("HTTP %s  len=%s  body=%r" % (status, len(text), text[:200]))

    data = None
    try:
        data = r.json()
    except Exception:
        data = None

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    if dump_path is not None:
        dump_path = Path(dump_path)
        dump_path.parent.mkdir(parents=True, exist_ok=True)
        dump_path.write_text(text, encoding="utf-8")
        if verbose:
            log("已保存原始响应 -> %s" % dump_path)
    return {"status": status, "text": text, "json": data, "h5st": h5st,
            "keyword": keyword, "page": page, "mode": mode,
            "headers": dict(r.headers)}


def compact_json_safe(obj) -> str:
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


def safe_name(s: str) -> str:
    return re.sub(r"[^\w\u4e00-\u9fa5-]+", "_", s)[:40]


def _walk_find_products(obj, out):
    """通用递归：找出看起来像商品的字典（含 wareId/skuId 且有标题字段）。"""
    if isinstance(obj, dict):
        id_key = None
        for k in ("wareId", "skuId", "itemId", "wareid", "sku"):
            if obj.get(k) not in (None, ""):
                id_key = k
                break
        title_key = None
        for k in ("wareName", "title", "name", "skuName", "wname"):
            if isinstance(obj.get(k), str) and len(obj.get(k).strip()) > 2:
                title_key = k
                break
        if id_key and title_key:
            wid = str(obj.get(id_key))
            item = {
                "wareId": wid,
                "title": re.sub(r"<[^>]+>", "", obj.get(title_key)).strip(),
                "price": obj.get("jdPrice") or obj.get("price") or obj.get("p") or obj.get("salePrice") or "",
                "shopName": obj.get("shopName") or obj.get("storeName") or obj.get("venderName") or "",
                "comments": obj.get("commentCount") or obj.get("comments") or obj.get("commentNum") or "",
                "url": "https://item.jd.com/%s.html" % wid,
            }
            # 只保留看起来有价格或销量的，避免把楼层配置当商品
            if item["price"] not in ("", None) or "shopName" in obj or "commentCount" in obj:
                out.append(item)
        for v in obj.values():
            _walk_find_products(v, out)
    elif isinstance(obj, list):
        for v in obj:
            _walk_find_products(v, out)


def extract_products(data) -> list:
    out = []
    _walk_find_products(data, out)
    seen, uniq = set(), []
    for it in out:
        if it["wareId"] in seen:
            continue
        seen.add(it["wareId"])
        uniq.append(it)
    return uniq


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser(description="京东 PC 搜索接口（iv8 生成 h5st）")
    ap.add_argument("keyword", nargs="?", default="口红")
    ap.add_argument("--page", type=int, default=1)
    ap.add_argument("--page-size", type=int, default=30)
    ap.add_argument("--mode", choices=["real", "none", "fake"], default="real")
    ap.add_argument("--cookie", default=None)
    ap.add_argument("--out", default=None, help="原始响应保存路径（默认 data/jd_search_<keyword>.json）")
    ap.add_argument("--area", default=None)
    ap.add_argument("--proxy", default=None, help="HTTP 代理，如 http://127.0.0.1:7890（不传则直连）")
    args = ap.parse_args()

    out = Path(args.out) if args.out else DATA_DIR / ("jd_search_%s.json" % safe_name(args.keyword))
    res = request_search(args.keyword, page=args.page, page_size=args.page_size,
                         cookie_path=Path(args.cookie) if args.cookie else None,
                         mode=args.mode, area=args.area, dump_path=out, proxy=args.proxy)
    status, data = res["status"], res["json"]
    log("HTTP %s  mode=%s  keyword=%s" % (status, args.mode, args.keyword))
    if status != 200 or not data:
        log("未拿到业务数据（HTTP %s）。常见原因：h5st 校验失败或京东风控（403 / x-api-code=1）。" % status)
        log("响应头 x-api-code=%s x-api-wl-message=%s" % (res["headers"].get("x-api-code"), res["headers"].get("x-api-wl-message")))
        return 1
    products = extract_products(data)
    log("响应顶层字段: %s" % (list(data.keys()) if isinstance(data, dict) else type(data).__name__))
    log("解析到商品 %d 个" % len(products))
    # 同时导出标准化 CSV
    import csv
    csv_path = out.with_suffix(".csv")
    with open(csv_path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=["wareId", "title", "price", "shopName", "comments", "url"])
        w.writeheader()
        for p in products:
            w.writerow(p)
    log("商品列表已导出 -> %s" % csv_path)
    for p in products[:5]:
        log("  ¥%s | %s | %s" % (p["price"], p["shopName"], p["title"][:40]))
    return 0


if __name__ == "__main__":
    sys.exit(main())
