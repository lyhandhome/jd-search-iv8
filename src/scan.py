#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""打印关键字在（压缩）bundle 中的上下文，用于快速定位。

用法:
    python find_keyword.py <file.js> <keyword1> [keyword2 ...]

说明:
    压缩 JS 往往是单行，报出的 ``@下标`` 是字符偏移；配合编辑器按列定位，
    或配合 extract_module.py 抽模块。
"""
import sys


def main():
    if len(sys.argv) < 3:
        print(__doc__)
        raise SystemExit(2)
    path = sys.argv[1]
    kws = sys.argv[2:]
    src = open(path, encoding='utf-8', errors='replace').read()
    print("FILE", path, "len", len(src))
    for kw in kws:
        i = 0
        hits = 0
        while True:
            i = src.find(kw, i)
            if i < 0:
                break
            hits += 1
            a = max(0, i - 600)
            b = min(len(src), i + 900)
            print("\n===== %s @ %d =====" % (kw, i))
            print(src[a:b])
            i += len(kw)
        if hits == 0:
            print("\n===== %s (no match) =====" % kw)


if __name__ == '__main__':
    main()
