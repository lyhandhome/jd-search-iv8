# JDNX · 京东 PC 搜索 h5st iv8 本地复现

用 **iv8**（Python 中带完整浏览器环境的 V8）本地执行京东最新 `ParamsSignMain` SDK，生成 PC 搜索接口所需的 **`h5st`（5.3 版）**，再用 `curl_cffi` 请求京东搜索接口、解析并保存数据；不依赖 Node / Express / 浏览器自动化。

完整定位、复现流程与服务端校验证据见 **[`分析报告.md`](分析报告.md)**。

## 实测结果（2026-12-18）

| 场景 | HTTP | 结果 |
|---|---|---|
| 无 `h5st` | 403 | 空响应 |
| 伪造 `h5st` | 403 | 空响应 |
| **iv8 真实生成 `h5st`** | **200** | `{"code":0,"msg":"Success","data":{"wareList":[30 条商品]}}` |

- 成功数据：`data/jd_search_戴可思_面霜.json`（约 258 KB）、`data/jd_search_戴可思_面霜.csv`（30 条商品，价格 ¥6.90–¥129.00）
- 校验记录：`data/verify_result.json`
- `h5st`：10 段、5.3 版、`securityAppId=f06cc`、远程 token `tk03w...`（cactus.jd.com 下发）

## 快速开始

```powershell
cd C:\Users\HP\Desktop\WebNX\电商\JDNX
pip install -r requirements.txt

# 1. 本地验证 iv8 生成 h5st（不请求搜索接口；会请求一次 cactus 获取远程 token）
python src\h5st.py 口红

# 2. 配置 Cookie（本地文件，不入库）
#    把已登录 https://www.jd.com 的 Cookie 头保存为 cookies\jd.txt
#    （格式参考 cookies\jd.example.txt）

# 3. 拉取京东搜索数据（本机若走系统代理 127.0.0.1:7890，建议加上 --proxy）
python src\api.py "戴可思 面霜" --proxy http://127.0.0.1:7890
# 输出 data\jd_search_戴可思_面霜.json 与 .csv

# 4. 服务端校验对比：无 / 伪造 / 真实 h5st（3 次请求）
$env:JD_PROXY="http://127.0.0.1:7890"
python src\verify.py --yes
```

## 关键点（踩坑记录）

1. **线上最新 SDK**：加载器 `js_security_v3_0.1.8.js` 动态加载 `js_security_v3_main_0.1.8.js`（`ParamsSignMain`，h5st **5.3**）。JD2 里的 `jdtools.js` 是旧版 `ParamsSign`（h5st 5.2，appId 写死 `fb5df`），仅保留作 `legacy` 对照。
2. **cactus 远程 token**：`ParamsSignMain.sign()` 会 `POST https://cactus.jd.com/request_algo` 申请远程 token（`tk03w...`）。iv8 没有真实网络，必须用 JS XHR 桥接 + `ctx.expose` 的 Python 函数发真实请求，再把 `tk` 写入实例 `_token`；否则只能用本地 `tk06w...` 默认 token，接口直接 403。
3. **DOM 反自动化指纹**：SDK 的指纹采集会检查 `document.head.childElementCount`、`navigator.webdriver/plugins` 等；iv8 默认空 head 会被识别，需先给 `head` 追加几个 `meta`、给 `body` 追加几个 `div`，并让 `document.cookie` 返回当前真实 Cookie。
4. **UA/TLS 一致**：UA、`sec-ch-ua`、`curl_cffi impersonate` 统一用 Chrome/123（与抓包浏览器一致），请求头带 `x-referer-page`、`x-rp-client: h5_2.1.0`。
5. **MessageChannel 垫片**：SDK 内嵌 browserify `process.nextTick` 会访问 `MessageChannel().port1.onmessage`，iv8 默认 `port1` 为 null，需先注入最小实现。

## 文件说明

| 路径 | 说明 |
|---|---|
| `src/h5st.py` | iv8 上下文 + MessageChannel 垫片 + document.cookie/DOM 补丁 + cactus XHR 桥 + `H5stSigner`（默认 main，5.3；可选 legacy，5.2） |
| `src/api.py` | 组装 `pc_search_searchWare` 请求、保存响应、解析 `data.wareList` 并导出 CSV |
| `src/verify.py` | 无 / 伪造 / 真实 h5st 三组服务端校验对比（默认不发请求，需 `--yes`） |
| `js/live_sdk/` | 线上加载器 `js_security_v3_0.1.8.js`、核心 SDK `js_security_v3_main_0.1.8.js`、`preload-search.js`、`js-security-v3-rac-beta.js` |
| `js/main_search_index.d9614309.js` | 线上搜索页 bundle（`mb()` → `window.PSign.sign()` 调用点） |
| `js/jdtools.js`、`js/tools.js` | JD2 旧版 SDK 与环境垫片（legacy 用） |
| `cookies/jd.example.txt` | Cookie 文件格式示例；真实 `cookies/jd.txt` 已被 `.gitignore` 忽略 |
| `data/` | 接口返回数据（json/csv）、cactus 响应样例、校验结果、风控观察、SDK 字符串表 |

## 注意

- `cookies/jd.txt` 是登录凭证，只放本机，不要提交/外传；换小号更稳。
- 请求带上真实浏览器一致的代理（本机 `127.0.0.1:7890`）更容易通过；直连可试，但若 403 请加 `--proxy`。
- 如果京东日后升级 SDK/DOM 检测，按 `分析报告.md` 第 2 节重新定位并替换 `js/live_sdk/` 即可。
