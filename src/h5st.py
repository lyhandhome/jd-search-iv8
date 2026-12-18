# -*- coding: utf-8 -*-
"""
京东 PC 搜索 h5st 本地生成器（基于 iv8 框架）

完整链路（详见 分析报告.md）：
  1. 线上搜索页 main_search bundle 的 mb() 组装待签对象：
         {appid, functionId, client, clientVersion, t, body: SHA256(JSON.stringify(body))}
  2. 调用 window.PSign.sign(l) → SDK 返回 {h5st}
  3. 线上 SDK = js_security_v3_0.1.8.js 加载器 + 核心 js_security_v3_main_0.1.8.js
     （类 ParamsSignMain，h5st 版本 5.3，自定义字节码 VM `_$sdnmd`）
  4. ParamsSignMain 签名时会向 https://cactus.jd.com/request_algo POST 申请远程 token；
     本地用 iv8 运行时没有真实网络，必须把这次 XHR 桥接到 Python 发真实请求，
     再把返回的 tk 写入实例 _token，否则只能用默认 token（tk06w...）被服务端 403。
  5. SDK 还会采集浏览器环境做反自动化指纹，其中会检查 document.head.childElementCount 等；
     iv8 默认 head 为空，需要补几个子节点（见 DOM_PATCH_JS），否则服务端拒绝。

依赖：iv8、curl_cffi（或 requests）
"""
import json
import os
import time
import urllib.request
from pathlib import Path

import iv8

BASE = Path(__file__).resolve().parent.parent
JS_DIR = BASE / "js"
MAIN_SDK = JS_DIR / "live_sdk" / "js_security_v3_main_0.1.8.js"

DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/123.0.0.0 Safari/537.36")
LOCATION_HREF = "https://search.jd.com/Search?keyword=%E5%8F%A3%E7%BA%A2&enc=utf-8"
SECURITY_APP_ID = "f06cc"   # 线上页面配置 securityAppId:"f06cc"
CACTUS_URL = "https://cactus.jd.com/request_algo"

# browserify 的 process 垫片会优先使用 MessageChannel；iv8 原生 MessageChannel.port1 为 null，补一个最小实现
SHIM_JS = r"""
(function () {
  function MessageChannel() {
    var p1 = { onmessage: null };
    var p2 = {};
    p2.postMessage = function (data) {
      setTimeout(function () { if (p1.onmessage) p1.onmessage({ data: data }); }, 0);
    };
    p2.onmessage = null;
    this.port1 = p1;
    this.port2 = p2;
  }
  try {
    Object.defineProperty(window, 'MessageChannel', { value: MessageChannel, configurable: true, writable: true });
  } catch (e) { window.MessageChannel = MessageChannel; }
  globalThis.MessageChannel = MessageChannel;
})();
"""

# XHR 桥：SDK 发往 cactus.jd.com/request_algo 的 XHR 走 Python 真实网络，取回远程 tk
XHR_BRIDGE_JS = r"""
(function () {
  window.__lastCactusTk__ = "";
  window.__lastCactusText__ = "";
  var XO = XMLHttpRequest.prototype.open, XS = XMLHttpRequest.prototype.send;
  XMLHttpRequest.prototype.open = function (m, u) {
    this.__m = m; this.__u = String(u);
    return XO.apply(this, arguments);
  };
  XMLHttpRequest.prototype.send = function (body) {
    var self = this;
    if (String(this.__u || '').indexOf('cactus.jd.com/request_algo') >= 0) {
      var respText = "";
      try {
        respText = window.__iv8__.data.__net.post_json(String(this.__u), String(body || ''), String(this.__m || 'POST'));
      } catch (e) {}
      window.__lastCactusText__ = respText;
      try {
        var o = JSON.parse(respText);
        if (o && o.data && o.data.result && o.data.result.tk) window.__lastCactusTk__ = o.data.result.tk;
        window.__lastCactusFp__ = o && o.data && o.data.result ? o.data.result.fp : "";
      } catch (e) {}
      var setv = function (k, v) { try { Object.defineProperty(self, k, { value: v, configurable: true }); } catch (e) {} };
      setv('readyState', 4); setv('status', 200); setv('statusText', 'OK');
      setv('responseText', respText); setv('response', respText);
      setTimeout(function () {
        try { if (typeof self.onreadystatechange === 'function') self.onreadystatechange.call(self, { type: 'readystatechange', target: self }); } catch (e) {}
      }, 0);
      return;
    }
    return XS.apply(this, arguments);
  };
})();
"""

DOM_PATCH_JS = r"""
(function () {
  // 1) 让 document.cookie 返回当前真实 Cookie
  try {
    var ck = window.__iv8__.data.__cfg.cookie || "";
    if (ck) {
      try { Object.defineProperty(document, 'cookie', { get: function () { return ck; }, set: function (v) {}, configurable: true }); }
      catch (e) { document.cookie = ck; }
    }
  } catch (e) { window.__cookiePatchErr__ = String(e); }
  // 2) 补真实页面 DOM 特征：head/body 子节点数量（SDK 反自动化指纹会检查 head.childElementCount）
  try {
    for (var i = 0; i < 6; i++) {
      var m = document.createElement('meta'); m.setAttribute('charset', 'utf-8'); document.head.appendChild(m);
    }
    for (var j = 0; j < 4; j++) document.body.appendChild(document.createElement('div'));
  } catch (e) { window.__domPatchErr__ = String(e); }
})();
"""

GEN_JS_MAIN = r"""
(function () {
  var cfg = window.__iv8__.data.__cfg;
  window.__sign_result__ = null;
  window.__sign_error__ = null;
  try {
    if (!window.__PSignInst__) {
      window.__PSignLogs__ = [];
      window.__PSignInst__ = new ParamsSignMain({
        appId: cfg.appId || "f06cc",
        debug: false,
        onSign: function (t) { window.__PSignLogs__.push(["onSign", t && t.code, t && t.message]); },
        onRequestToken: function (t) { window.__PSignLogs__.push(["token", t && t.code, t && t.message]); },
        onRequestTokenRemotely: function (t) { window.__PSignLogs__.push(["remote", t && t.code, t && t.message]); }
      });
    }
    var p = window.__PSignInst__.sign(cfg.params);
    if (p && p.then) {
      p.then(function (v) { window.__sign_result__ = v; },
             function (e) { window.__sign_error__ = String((e && e.stack) || e); });
    } else {
      window.__sign_result__ = p;
    }
  } catch (e) {
    window.__sign_error__ = String(e) + "\n" + (e && e.stack);
  }
})();
"""

GEN_JS_LEGACY = r"""
(function () {
  var cfg = window.__iv8__.data.__cfg;
  window.__sign_result__ = null;
  window.__sign_error__ = null;
  try {
    if (!window.__PSignInst__) {
      window.__PSignLogs__ = [];
      window.__PSignInst__ = new ParamsSign({
        appId: cfg.appId || "f06cc", preRequest: false,
        onSign: function (t) { window.__PSignLogs__.push(["onSign", t && t.code, t && t.message]); },
        onRequestToken: function (t) { window.__PSignLogs__.push(["token", t && t.code, t && t.message]); },
        onRequestTokenRemotely: function (t) { window.__PSignLogs__.push(["remote", t && t.code, t && t.message]); }
      });
    }
    window.__sign_result__ = window.__PSignInst__._$sdnmd(cfg.params);
  } catch (e) { window.__sign_error__ = String(e) + "\n" + (e && e.stack); }
})();
"""


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def sha256_hex(text: str) -> str:
    return hashlib_sha256(text)


def hashlib_sha256(text: str) -> str:
    import hashlib
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compact_json(obj) -> str:
    """等价于 JS 的 JSON.stringify(obj)（无空格、保留中文）。"""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


class H5stSigner:
    """单个 iv8 上下文 + ParamsSignMain 单例，自动完成 cactus 远程 token 初始化。"""

    def __init__(self, user_agent: str = DEFAULT_UA, location_href: str = LOCATION_HREF,
                 app_id: str = SECURITY_APP_ID, variant: str = "main",
                 cookie_header: str = "", proxy: str = None):
        self.user_agent = user_agent
        self.location_href = location_href
        self.app_id = app_id
        self.variant = variant
        self.cookie_header = cookie_header
        self.proxy = proxy if proxy is not None else os.environ.get("JD_PROXY", "")
        self.ctx = None
        self.remote_token = ""
        self._remote_ready = False

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    # ---- 真实网络：代替 iv8 里的 XHR 发 cactus 请求 ----
    def _py_post_json(self, url: str, body: str, method: str = "POST") -> str:
        headers = {
            "content-type": "application/json",
            "accept": "application/json",
            "accept-language": "zh-CN,zh;q=0.9",
            "origin": "https://search.jd.com",
            "referer": "https://search.jd.com/",
            "user-agent": self.user_agent,
        }
        if self.cookie_header:
            headers["cookie"] = self.cookie_header
        data = (body or "").encode("utf-8")
        proxies = {"http": self.proxy, "https": self.proxy} if self.proxy else None
        try:
            from curl_cffi import requests as creq
            kw = {"impersonate": "chrome123", "timeout": 25}
            if proxies:
                kw["proxies"] = proxies
            r = creq.request(method or "POST", url, data=data, headers=headers, **kw)
            return r.text
        except Exception:
            import requests
            s = requests.Session()
            s.trust_env = False
            r = s.request(method or "POST", url, data=data, headers=headers,
                          timeout=25, proxies=proxies or {})
            return r.text

    def open(self):
        if self.ctx is not None:
            return self
        ctx = iv8.JSContext(
            environment={
                "navigator": {
                    "userAgent": self.user_agent, "platform": "Win32",
                    "language": "zh-CN", "languages": ["zh-CN", "zh"],
                    "hardwareConcurrency": 8, "deviceMemory": 8,
                },
                "screen": {"width": 1920, "height": 1080, "colorDepth": 24},
                "location": {"href": self.location_href},
            },
            time_mode="system",
        )
        ctx.eval("console.log = function(){}; console.warn = function(){}; console.info = function(){};", name="quiet.js")
        ctx.eval(SHIM_JS, name="shim_messagechannel.js")

        if self.variant == "main":
            ctx.expose({"cookie": self.cookie_header, "appId": self.app_id}, "__cfg_init")
            ctx.eval(DOM_PATCH_JS.replace("window.__iv8__.data.__cfg.cookie", "window.__iv8__.data.__cfg_init.cookie"),
                     name="dom_patch.js")
            def _post_json(url, body, method="POST"):
                return self._py_post_json(url, body, method)
            ctx.expose({"post_json": _post_json}, "__net")
            ctx.eval(XHR_BRIDGE_JS, name="xhr_bridge.js")
            ctx.eval(_read(MAIN_SDK), name="js_security_v3_main_0.1.8.js")
            t = ctx.eval("typeof window.ParamsSignMain", to_py=True)
            if t != "function":
                ctx.close()
                raise RuntimeError("ParamsSignMain 注入失败: %r" % (t,))
        elif self.variant == "legacy":
            tools_js = _read(JS_DIR / "tools.js")
            ctx.eval(tools_js, name="tools.js")
            jd_js = _read(JS_DIR / "jdtools.js")
            if jd_js.startswith("require('./tools')"):
                jd_js = jd_js[len("require('./tools')"):]
            ctx.eval(jd_js, name="jdtools.js")
            t = ctx.eval("typeof window.ParamsSign", to_py=True)
            if t != "function":
                ctx.close()
                raise RuntimeError("ParamsSign 注入失败: %r" % (t,))
        else:
            ctx.close()
            raise ValueError("variant 只能是 main 或 legacy")

        self.ctx = ctx
        return self

    def close(self):
        if self.ctx is not None:
            try:
                self.ctx.close()
            except Exception:
                pass
            self.ctx = None

    def _run_sign(self, params: dict, app_id: str = None) -> dict:
        self.ctx.expose({"params": params, "appId": app_id or self.app_id}, "__cfg")
        self.ctx.eval(GEN_JS_MAIN if self.variant == "main" else GEN_JS_LEGACY, name="gen_h5st.js")
        for _ in range(80):
            self.ctx.eval("window.__iv8__.eventLoop.drain(300)")
            done = self.ctx.eval("window.__sign_result__ !== null || window.__sign_error__ !== null", to_py=True)
            if done:
                break
        err = self.ctx.eval("window.__sign_error__", to_py=True)
        if err:
            raise RuntimeError("h5st 生成失败: " + err)
        res = self.ctx.eval("window.__sign_result__", to_py=True)
        if not res or not res.get("h5st"):
            raise RuntimeError("h5st 为空: %r" % (res,))
        return res

    def sign(self, params: dict, app_id: str = None) -> dict:
        """生成 h5st。main 变体首次调用会先触发 cactus 远程 token 初始化，再正式签名。"""
        if self.ctx is None:
            self.open()
        if self.variant == "main" and not self._remote_ready:
            # 第一次 sign 触发 SDK 向 cactus.jd.com/request_algo 发 XHR（由桥接函数真实请求）
            self._run_sign(params, app_id=app_id)
            tk = self.ctx.eval("window.__lastCactusTk__ || ''", to_py=True)
            if not tk:
                raw = self.ctx.eval("window.__lastCactusText__ || ''", to_py=True)
                raise RuntimeError("未拿到 cactus 远程 token（request_algo 响应异常）: %r" % (raw[:200],))
            self.remote_token = tk
            # 把远程 tk 写入 SDK 实例的 _token，后续签名即使用 tk03w...（与浏览器一致）
            self.ctx.eval("window.__PSignInst__._token = " + json.dumps(tk) + ";")
            self._remote_ready = True
        return self._run_sign(params, app_id=app_id)


def build_search_body(keyword: str = "", page: int = 1, page_size: int = 30,
                      area: str = "19_1607_4773_62122", pvid: str = "") -> dict:
    """pc_search_searchWare 的 body 参数（与页面 mb() 传入的 body 结构一致）。"""
    body = {
        "enc": "utf-8", "area": area, "page": page, "mode": "", "concise": False,
        "hoverPictures": True, "newAdvRepeat": True, "mixerParam": True,
        "hoverPicWhiteType": False, "hoverPicBlackType": False, "second2Ad": False,
        "new_interval": True, "s": 1, "pageSize": page_size,
    }
    if pvid:
        body = {"enc": body["enc"], "pvid": pvid, "area": area, "page": page, "mode": "",
                "concise": False, "hoverPictures": True, "newAdvRepeat": True, "mixerParam": True,
                "hoverPicWhiteType": False, "hoverPicBlackType": False, "second2Ad": False,
                "new_interval": True, "s": 1, "pageSize": page_size}
    return body


def build_sign_params(function_id: str, body_obj: dict, t_ms: str = None,
                      appid: str = "search-pc-java", client: str = "pc",
                      client_version: str = "1.0.0") -> dict:
    """页面 mb() 的待签对象：body 为 JSON.stringify(body) 的 SHA256。"""
    body_hash = hashlib_sha256(compact_json(body_obj))
    t_ms = t_ms or str(int(time.time() * 1000))
    return {"appid": appid, "functionId": function_id, "client": client,
            "clientVersion": client_version, "t": t_ms, "body": body_hash}


def gen_h5st(sign_params: dict, signer: H5stSigner = None) -> str:
    if signer is not None:
        return signer.sign(sign_params)["h5st"]
    with H5stSigner() as s:
        return s.sign(sign_params)["h5st"]


if __name__ == "__main__":
    import sys
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    kw = sys.argv[1] if len(sys.argv) > 1 else "口红"
    variant = sys.argv[2] if len(sys.argv) > 2 else "main"
    body = build_search_body(kw)
    sp = build_sign_params("pc_search_searchWare", body)
    cookie_header = ""
    ck = BASE / "cookies" / "jd.txt"
    if variant == "main" and ck.exists():
        raw = ck.read_text(encoding="utf-8-sig").strip().replace("\r", "").replace("\n", "")
        if raw.lower().startswith("cookie:"):
            raw = raw.split(":", 1)[1].strip()
        cookie_header = raw
    t0 = time.time()
    with H5stSigner(variant=variant, cookie_header=cookie_header) as signer:
        res1 = signer.sign(sp)
        time.sleep(0.2)
        sp2 = build_sign_params("pc_search_searchWare", body)
        res2 = signer.sign(sp2)
        print("variant:", variant, " 耗时: %.2fs" % (time.time() - t0))
        print("remote_token:", (signer.remote_token or "")[:40], "len", len(signer.remote_token or ""))
    segs = res1["h5st"].split(";")
    print("sign_params:", json.dumps(sp, ensure_ascii=False))
    print("result keys:", list(res1.keys()))
    print("h5st 段数:", len(segs), " 各段长度:", [len(x) for x in segs])
    print("前 7 段:", segs[:7])
    print("h5st#1:", res1["h5st"][:160], "...")
    print("h5st#2:", res2["h5st"][:160], "...")
