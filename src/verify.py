# -*- coding: utf-8 -*-
"""
服务端校验验证：同一接口分别用 无 h5st / 伪造 h5st / iv8 真实生成 h5st 各请求一次。

注意：每个请求都会消耗一次京东搜索接口调用；若当前账号/IP 已触发风控（403），
三次都会是 403，不能说明参数是否通过校验。请只在风控正常时运行，且不要反复跑。

用法：python verify.py --yes [--keyword 口红]
"""
import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from api import request_search, DATA_DIR, log  # noqa: E402
from h5st import H5stSigner  # noqa: E402


def brief(res):
    status = res["status"]
    j = res["json"]
    if j is None:
        return {"http": status, "json": None, "text_head": res["text"][:120]}
    out = {"http": status}
    if isinstance(j, dict):
        out["code"] = j.get("code")
        out["msg"] = j.get("msg") or j.get("message") or j.get("echo")
        out["keys"] = list(j.keys())[:10]
    return out


def main():
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception:
        pass
    ap = argparse.ArgumentParser()
    ap.add_argument("--keyword", default="口红")
    ap.add_argument("--yes", action="store_true", help="确认发起 3 次真实请求")
    args = ap.parse_args()
    if not args.yes:
        print(__doc__)
        return 0

    results = {}
    # 1) 无 h5st
    results["none"] = brief(request_search(args.keyword, mode="none", verbose=False))
    print("无 h5st      :", json.dumps(results["none"], ensure_ascii=False))
    import time
    time.sleep(6)
    # 2) 伪造 h5st
    results["fake"] = brief(request_search(args.keyword, mode="fake", verbose=False))
    print("伪造 h5st    :", json.dumps(results["fake"], ensure_ascii=False))
    time.sleep(6)
    # 3) iv8 真实生成
    with H5stSigner() as signer:
        res = request_search(args.keyword, mode="real", signer=signer, verbose=False,
                             dump_path=DATA_DIR / "verify_real_response.json")
    results["real"] = brief(res)
    print("iv8 真实 h5st:", json.dumps(results["real"], ensure_ascii=False))

    DATA_DIR.mkdir(parents=True, exist_ok=True)
    out = DATA_DIR / "verify_result.json"
    out.write_text(json.dumps(results, ensure_ascii=False, indent=2), encoding="utf-8")
    print("已保存 ->", out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
