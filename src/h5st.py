# -*- coding: utf-8 -*-
"""
京东 PC 搜索 h5st 本地生成器（基于 iv8 框架）

核心结论（详见 分析报告.md）：
    h5st 由京东搜索页引入的 ParamsSign SDK 生成。SDK 是一个自包含的 JS 虚拟机
    （自定义字节码分发器 `_$sdnmd` + 字符串表 `_1xk8y`），入口为 IIFE 返回的
    构造函数 `_ $lR`（挂到 window.ParamsSign）。
    页面 bundle（main_search）中的 `mb()` 负责组装待签对象：
        {appid, functionId, client, clientVersion, t, body: SHA256(JSON.stringify(body))}
    然后 `await window.PSign.sign(l)` → 内部 `signSync` → `_$sdnmd(l)` → 返回 {h5st, ...}。

本文件只做三件事：
    1. 用 iv8 建一个带浏览器环境的上下文；
    2. 注入 JD2 里提取出的 tools.js（浏览器环境垫片）和 jdtools.js（ParamsSign SDK）；
    3. 初始化 ParamsSign（appId 取当前页面的 securityAppId = "f06cc"），调用 _$sdnmd 生成 h5st。

依赖：iv8
"""
import base64
import hashlib
import json
import os
import time
from pathlib import Path
from urllib.parse import quote

import iv8

BASE = Path(__file__).resolve().parent.parent
JS_DIR = BASE / "js"

DEFAULT_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/142.0.0.0 Safari/537.36")
LOCATION_HREF = "https://search.jd.com/Search?keyword=%E7%94%B5%E8%84%91&enc=utf-8"
SECURITY_APP_ID = "f06cc"   # 来自页面 window.PSign / page config: securityAppId:"f06cc"

# browserify 的 process 垫片会优先使用 MessageChannel 走 nextTick；
# iv8 自带环境的 MessageChannel.port1 为空对象，这里补一个最小可用的 MessageChannel。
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

GEN_JS = r"""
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
    """持有单个 iv8 上下文与 ParamsSign 单例，可连续生成多个 h5st。"""

    def __init__(self, user_agent: str = DEFAULT_UA, location_href: str = LOCATION_HREF,
                 app_id: str = SECURITY_APP_ID):
        self.user_agent = user_agent
        self.location_href = location_href
        self.app_id = app_id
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
        jd_js = _read(JS_DIR / "jdtools.js")
        # tools.js 顶部是 Node 风格的 require('./tools')，iv8 中没有 require，直接去掉
        if jd_js.startswith("require('./tools')"):
            jd_js = jd_js[len("require('./tools')"):]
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
        # 静音 tools.js 里通过 Proxy 打印的大量环境访问日志
        ctx.eval("console.log = function(){}; console.warn = function(){}; console.info = function(){};", name="quiet.js")
        ctx.eval(SHIM_JS, name="shim_messagechannel.js")
        ctx.eval(tools_js, name="tools.js")
        ctx.eval(jd_js, name="jdtools.js")
        t = ctx.eval("typeof window.ParamsSign", to_py=True)
        if t != "function":
            ctx.close()
            raise RuntimeError("ParamsSign SDK 注入失败: typeof window.ParamsSign = %r" % (t,))
        self.ctx = ctx
        return self

    def close(self):
        if self.ctx is not None:
            try:
                self.ctx.close()
            except Exception:
                pass
            self.ctx = None

    def sign(self, params: dict) -> dict:
        """输入待签对象，返回 _$sdnmd 的结果（含 appid/.../_stk/_ste/h5st）。"""
        if self.ctx is None:
            self.open()
        self.ctx.expose({"params": params, "appId": self.app_id}, "__cfg")
        self.ctx.eval(GEN_JS, name="gen_h5st.js")
        for _ in range(15):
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


def build_search_body(keyword: str, page: int = 1, page_size: int = 30, area: str = "19_1607_4773_62122") -> dict:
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
    body = build_search_body(kw)
    sp = build_sign_params("pc_search_searchWare", body)
    t0 = time.time()
    with H5stSigner() as signer:
        res1 = signer.sign(sp)
        time.sleep(0.2)
        sp2 = build_sign_params("pc_search_searchWare", body)
        res2 = signer.sign(sp2)
    print("耗时: %.2fs" % (time.time() - t0))
    print("sign_params:", json.dumps(sp, ensure_ascii=False))
    print("result keys:", list(res1.keys()))
    print("h5st#1:", res1["h5st"][:160], "...")
    print("h5st#2:", res2["h5st"][:160], "...")
    print("h5st 段数:", len(res1["h5st"].split(";")))
    print("前 7 段:", res1["h5st"].split(";")[:7])
