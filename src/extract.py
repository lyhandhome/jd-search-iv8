#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""从压缩（单行）JS bundle 中按模块 key 原样抽出 webpack 模块源码。

因为 webpack 模块是单行压缩代码，不能用逐行 / 朴素正则处理。这里用字符串 / 模板串 /
注释感知的括号配对，精确截取 ``key:function(...){...}`` 这一段。

用法:
    python extract_module.py <bundle.js> <outdir> <key1> [key2 ...]

示例:
    python extract_module.py subject.js js/mods fbeZ TPp2 YuTi s6vS

说明:
    - 命中 ``<key>:function`` 后，从该函数体左花括号开始，找到配对的右花括号为止，
      整段（含 ``key:`` 与函数体）写出到 ``<outdir>/<key>.js``。
    - 依赖关系（该模块 ``r("其它id")`` 引用的模块）需要自行按需一起抽取。
"""
import os
import re
import sys


def scan_paren(src, i):
    """i 指向 '('，返回配对 ')' 的下标。"""
    depth = 0
    n = len(src)
    j = i
    while j < n:
        c = src[j]
        if c in '"\'`':
            q = c
            j += 1
            while j < n:
                if src[j] == '\\':
                    j += 2
                    continue
                if src[j] == q:
                    break
                j += 1
        elif c == '/' and j + 1 < n and src[j + 1] == '/':
            j = src.find('\n', j)
            if j < 0:
                j = n
            continue
        elif c == '/' and j + 1 < n and src[j + 1] == '*':
            j = src.find('*/', j) + 2
            continue
        elif c == '(':
            depth += 1
        elif c == ')':
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise SystemExit("unbalanced parens")


def scan_brace(src, i):
    """i 指向 '{'，返回配对 '}' 的下标。"""
    depth = 0
    n = len(src)
    j = i
    while j < n:
        c = src[j]
        if c in '"\'`':
            q = c
            j += 1
            while j < n:
                if src[j] == '\\':
                    j += 2
                    continue
                if src[j] == q:
                    break
                j += 1
        elif c == '/' and j + 1 < n and src[j + 1] == '/':
            j = src.find('\n', j)
            if j < 0:
                j = n
            continue
        elif c == '/' and j + 1 < n and src[j + 1] == '*':
            j = src.find('*/', j) + 2
            continue
        elif c == '{':
            depth += 1
        elif c == '}':
            depth -= 1
            if depth == 0:
                return j
        j += 1
    raise SystemExit("unbalanced braces")


def extract_module(src, key):
    m = re.search(re.escape(key) + r':function\s*\(', src)
    if not m:
        raise SystemExit("module %r not found" % key)
    start = m.start()
    p = src.index('(', m.start())
    pend = scan_paren(src, p)
    b = src.index('{', pend)
    bend = scan_brace(src, b)
    return src[start:bend + 1]


def main():
    if len(sys.argv) < 4:
        print(__doc__)
        raise SystemExit(2)
    path, outdir = sys.argv[1], sys.argv[2]
    keys = sys.argv[3:]
    os.makedirs(outdir, exist_ok=True)
    src = open(path, encoding='utf-8', errors='replace').read()
    print("FILE %s len %d" % (path, len(src)))
    for key in keys:
        try:
            body = extract_module(src, key)
        except SystemExit as e:
            print("SKIP", key, e)
            continue
        out = os.path.join(outdir, key + ".js")
        with open(out, "w", encoding="utf-8") as f:
            f.write(body)
        print("OK  ", key, "len", len(body), "->", out)


if __name__ == '__main__':
    main()
