# -*- coding: utf-8 -*-
"""
京东 PC 搜索 h5st 本地生成器（基于 iv8 框架）

核心结论（详见 分析报告.md）：
    线上搜索页通过 security SDK 生成 h5st：
      - 页面 main_search bundle 的 mb() 组装待签对象：
            {appid, functionId, client, clientVersion, t, body: SHA256(JSON.stringify(body))}
      - 调用 window.PSign.sign(l) → 返回 {h5st}
      - 线上 window.PSign 由 js_security_v3_0.1.8.js 加载器动态加载
        js_security_v3_main_0.1.8.js（核心类 ParamsSignMain，h5st 版本 5.3，自定义字节码 VM）
      - JD2 提供的 jdtools.js（window.ParamsSign / _$sdnmd）是较早版本（h5st 5.2），逻辑同源，
        作为 legacy 方式保留。

本文件：
    variant="main"（默认）：加载 js/live_sdk/js_security_v3_main_0.1.8.js 的 ParamsSignMain，
                            生成与线上页面一致的 5.3 版 h5st（appId=f06cc）
    variant="legacy"      ：加载 JD2 的 tools.js + jdtools.js（ParamsSign / _$sdnmd），生成 5.2 版

依赖：iv8
"""
import hashlib
import json
import time
from pathlib import Path

import iv8

BASE = Path(__file__).resolve().parent.parent
JS_DIR = BASE / "js"
MAIN_SDK = JS_DIR / "live_sdk" / "js_security_v3_main_0.1.8.js"

DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36")
LOCATION_HREF = "https://search.jd.com/Search?keyword=%E5%8F%A3%E7%BA%A2&enc=utf-8"
SECURITY_APP_ID = "f06cc"   # 线上页面配置：securityAppId:"f06cc"

# browserify 的 process 垫片会优先用 MessageChannel 走 nextTick；iv8 自带环境 port1 为空，
# 这里补一个最小可用的 MessageChannel（legacy SDK / tools.js 场景需要）。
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
        appId: cfg.appId || "f06cc",
        preRequest: false,
        onSign: function (t) { window.__PSignLogs__.push(["onSign", t && t.code, t && t.message]); },
        onRequestToken: function (t) { window.__PSignLogs__.push(["token", t && t.code, t && t.message]); },
        onRequestTokenRemotely: function (t) { window.__PSignLogs__.push(["remote", t && t.code, t && t.message]); }
      });
    }
    window.__sign_result__ = window.__PSignInst__._$sdnmd(cfg.params);
  } catch (e) {
    window.__sign_error__ = String(e) + "\n" + (e && e.stack);
  }
})();
"""


def _read(path: Path) -> str:
    return path.read_text(encoding="utf-8", errors="replace")


def sha256_hex(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def compact_json(obj) -> str:
    """等价于 JS 的 JSON.stringify(obj)（无空格、保留中文）。"""
    return json.dumps(obj, ensure_ascii=False, separators=(",", ":"))


class H5stSigner:
    """持有单个 iv8 上下文与签名 SDK 单例，可连续生成多个 h5st。"""

    def __init__(self, user_agent: str = DEFAULT_UA, location_href: str = LOCATION_HREF,
                 app_id: str = SECURITY_APP_ID, variant: str = "main"):
        self.user_agent = user_agent
        self.location_href = location_href
        self.app_id = app_id
        self.variant = variant
        self.ctx = None

    def __enter__(self):
        self.open()
        return self

    def __exit__(self, exc_type, exc, tb):
        self.close()

    def open(self):
        if self.ctx is not None:
            return self
        tools_js = _read(JS_DIR / "tools.js")
        ctx = iv8.JSContext(
            environment={
                "navigator": {
                    "userAgent": self.user_agent,
                    "platform": "Win32",
                    "language": "zh-CN",
                    "languages": ["zh-CN", "zh"],
                    "hardwareConcurrency": 8,
                    "deviceMemory": 8,
                },
                "screen": {"width": 1920, "height": 1080, "colorDepth": 24},
                "location": {"href": self.location_href},
            },
            time_mode="system",
        )
        ctx.eval("console.log = function(){}; console.warn = function(){}; console.info = function(){};", name="quiet.js")
        ctx.eval(SHIM_JS, name="shim_messagechannel.js")
        ctx.eval(tools_js, name="tools.js")

        if self.variant == "main":
            sdk_js = _read(MAIN_SDK)
            ctx.eval(sdk_js, name="js_security_v3_main_0.1.8.js")
            t = ctx.eval("typeof window.ParamsSignMain", to_py=True)
            if t != "function":
                ctx.close()
                raise RuntimeError("ParamsSignMain 注入失败: %r" % (t,))
        elif self.variant == "legacy":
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

    def sign(self, params: dict, app_id: str = None) -> dict:
        """输入待签对象，返回结果对象（含 h5st / _stk / _ste 等）。"""
        if self.ctx is None:
            self.open()
        self.ctx.expose({"params": params, "appId": app_id or self.app_id}, "__cfg")
        self.ctx.eval(GEN_JS_MAIN if self.variant == "main" else GEN_JS_LEGACY, name="gen_h5st.js")
        for _ in range(30):
            self.ctx.eval("window.__iv8__.eventLoop.drain(200)")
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


def build_search_body(keyword: str = "", page: int = 1, page_size: int = 30,
                      area: str = "19_1607_4773_62122") -> dict:
    """pc_search_searchWare 的 body 参数（与页面 mb() 调用时传入的 body 结构一致）。"""
    return {
        "enc": "utf-8",
        "area": area,
        "page": page,
        "mode": "",
        "concise": False,
        "hoverPictures": True,
        "newAdvRepeat": True,
        "mixerParam": True,
        "hoverPicWhiteType": False,
        "hoverPicBlackType": False,
        "second2Ad": False,
        "new_interval": True,
        "s": 1,
        "pageSize": page_size,
    }


def build_sign_params(function_id: str, body_obj: dict, t_ms: str = None,
                      appid: str = "search-pc-java", client: str = "pc",
                      client_version: str = "1.0.0") -> dict:
    """页面 mb() 里的待签对象：body 为 JSON.stringify(body) 的 SHA256。"""
    body_str = compact_json(body_obj)
    body_hash = sha256_hex(body_str)
    t_ms = t_ms or str(int(time.time() * 1000))
    return {
        "appid": appid,
        "functionId": function_id,
        "client": client,
        "clientVersion": client_version,
        "t": t_ms,
        "body": body_hash,
    }


def gen_h5st(sign_params: dict, signer: H5stSigner = None) -> str:
    """便捷函数：单次生成 h5st。"""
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
    t0 = time.time()
    with H5stSigner(variant=variant) as signer:
        res1 = signer.sign(sp)
        time.sleep(0.2)
        sp2 = build_sign_params("pc_search_searchWare", body)
        res2 = signer.sign(sp2)
    print("variant:", variant, " 耗时: %.2fs" % (time.time() - t0))
    print("sign_params:", json.dumps(sp, ensure_ascii=False))
    print("result keys:", list(res1.keys()))
    segs = res1["h5st"].split(";")
    print("h5st 段数:", len(segs), " 前 7 段:", segs[:7])
    print("h5st#1:", res1["h5st"][:160], "...")
    print("h5st#2:", res2["h5st"][:160], "...")
