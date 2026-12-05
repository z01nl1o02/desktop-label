#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成桌面标签的应用图标（黄色便签纸，右下折角）。
纯标准库实现（zlib/struct 手写 PNG），不依赖 PIL，可在任何机器上运行。
用法: make_icon.py 输出.png
"""
import struct
import sys
import zlib

SIZE = 256


def _chunk(typ, data):
    return (struct.pack(">I", len(data)) + typ + data
            + struct.pack(">I", zlib.crc32(typ + data) & 0xFFFFFFFF))


def main(out_path):
    s, m, rad, f = SIZE, 14, 28, 52
    paper = (255, 238, 88, 255)        # 便签纸黄
    fold_c = (224, 190, 40, 255)       # 折角
    line_c = (120, 100, 40, 140)       # 模拟字迹的横线
    fold_diag = 2 * s - 2 * m - f      # 折角斜边: x+y >= 该值

    lines = [  # (y0, 高度, x0, x1)
        (88, 12, m + 22, s - m - 66),
        (128, 12, m + 22, s - m - 66),
        (168, 12, m + 22, s - m - 96),
    ]

    rows = bytearray()
    for y in range(s):
        rows.append(0)                 # PNG filter type 0
        for x in range(s):
            r = g = b = a = 0
            if m <= x < s - m and m <= y < s - m:
                # 圆角矩形：到“钳位后角点”的距离 <= rad
                cx = min(max(x, m + rad), s - m - rad)
                cy = min(max(y, m + rad), s - m - rad)
                if (x - cx) ** 2 + (y - cy) ** 2 <= rad * rad:
                    r, g, b, a = paper
                    if x + y >= fold_diag:
                        r, g, b, a = fold_c       # 右下折角
                    else:
                        for ly, lh, x0, x1 in lines:
                            if ly <= y < ly + lh and x0 <= x < x1:
                                r, g, b, a = line_c
            rows += bytes((r, g, b, a))

    png = (b"\x89PNG\r\n\x1a\n"
           + _chunk(b"IHDR", struct.pack(">IIBBBBB", s, s, 8, 6, 0, 0, 0))
           + _chunk(b"IDAT", zlib.compress(bytes(rows), 9))
           + _chunk(b"IEND", b""))
    with open(out_path, "wb") as fp:
        fp.write(png)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "icon.png")
