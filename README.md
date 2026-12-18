# JDNX · 京东 PC 搜索 h5st iv8 本地复现

用 **iv8**（Python 中带完整浏览器环境的 V8）本地执行京东 `ParamsSign` SDK，生成 PC 搜索接口所需的 **`h5st`** 加密参数，再用 `curl_cffi` 请求京东搜索接口并保存/解析数据；不依赖 Node、Express 或浏览器自动化。

完整定位与复现流程见：[`分析报告.md`](分析报告.md)

## 当前状态（2026-12-18）

- ✅ iv8 加载线上最新 SDK `js/live_sdk/js_security_v3_main_0.1.8.js`（`ParamsSignMain`）成功，生成 **h5st 5.3、10 段、securityAppId=f06cc**，与浏览器抓包结构一致（0.2–0.4s/次，同一实例 env 段稳定）；
- ✅ 同时保留 JD2 旧版 `tools.js` + `jdtools.js`（`ParamsSign` / `_$sdnmd`，h5st 5.2）为 `variant="legacy"`，验证 JD2 核心可用；
- ⚠️ 请求接口暂时返回 `HTTP 403 / x-api-code=1`：无头浏览器打开搜索页触发“访问频繁”风控后，**浏览器真实 5.3 请求、iv8 5.3 请求、换 functionId、匿名请求全部 403**，属于出口 IP 级风控，不是签名生成问题；等待风控解除或换干净网络后运行 `src/verify.py --yes` / `src/api.py` 即可返回数据并落地到 `data/`。
- ⚠️ 登录 `jd.com` 首页成功只说明 Cookie 有效，不代表搜索接口未被风控；用浏览器实际搜一个词才能确认。

## 快速开始

```powershell
cd C:\Users\HP\Desktop\WebNX\电商\JDNX
pip install -r requirements.txt

# 1. 生成 h5st（不联网，验证 iv8 环境）
python src\h5st.py 口红

# 2. 配置 Cookie（本地文件，不入库）
#    把已登录 https://www.jd.com 的 Cookie 头保存为 cookies\jd.txt
#    （格式参考 cookies\jd.example.txt）
python src\api.py "戴可思 面霜"

# 3. （风控解除后）无 / 伪造 / 真实 h5st 三组服务端校验对比
python src\verify.py --yes
```

## 文件说明

| 路径 | 说明 |
|---|---|
| `src/h5st.py` | iv8 上下文 + MessageChannel 垫片 + SDK 加载 + `H5stSigner`（默认 `variant="main"` 用线上最新 `ParamsSignMain` 生成 h5st 5.3；`legacy` 用 JD2 的 `ParamsSign` 生成 5.2） |
| `js/live_sdk/js_security_v3_main_0.1.8.js` | 线上最新核心 SDK（`ParamsSignMain`，h5st 5.3） |
| `js/live_sdk/js_security_v3_0.1.8.js` | 线上 SDK 加载器（动态加载上面的 main SDK） |
| `src/api.py` | 组装 `pc_search_searchWare` 请求（`body` 紧凑 JSON、SHA256、`x-api-eid-token`、`h5st`），保存响应并解析商品 |
| `src/verify.py` | 对比无 / 伪造 / 真实 h5st 三种请求（默认不发请求，加 `--yes`） |
| `js/jdtools.js` | 核心 ParamsSign 虚拟机 SDK（原样取自 JD2） |
| `js/tools.js` | 浏览器环境垫片（原样取自 JD2） |
| `js/main_search_index.d9614309.js` | 当前线上搜索页 bundle，用于定位 `mb()` → `window.PSign.sign()` |
| `cookies/jd.example.txt` | Cookie 文件格式示例；真实 `cookies/jd.txt` 已被 `.gitignore` 忽略 |
| `data/` | 接口返回数据、h5st 样例、风控观察记录 |

## 关键点

- 待签对象：`{appid:"search-pc-java", functionId:"pc_search_searchWare", client:"pc", clientVersion:"1.0.0", t:毫秒时间戳, body:SHA256(JSON.stringify(body))}`
- `appId` 用线上页面的 `securityAppId: "f06cc"`（JD2 旧代码里的 `fb5df` 已不是当前值）
- iv8 里必须补一个最小 `MessageChannel`：jdtools.js 内嵌的 browserify `process.nextTick` 会访问 `MessageChannel().port1.onmessage`，iv8 默认 `port1` 为 null
- 遇到 403 不要连续重试，避免加重风控；详见 `分析报告.md` 第 4、7 节
