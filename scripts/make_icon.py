#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成与 StarRailHub 家族视觉统一的 StarRail-OCR 专属图标（web/assets/app.ico + app.svg）。

视觉语言对齐 StarRail-MagicData / StarRail-Toolbox：
  - 深紫夜空圆角方底 (#1c1840) + 紫曜外边框 (#5a4c9c) + 细星穹金内框 (#f2e0a8)
  - 四角扫描取景框 + 中心标志性星穹四角星 (#ecc86c / #fff2cc) + 扫描光束 (#8b7bff)
"""

from __future__ import annotations

import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(ROOT, "web", "assets")

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <rect x="10" y="10" width="236" height="236" rx="54" fill="#1c1840" stroke="#5a4c9c" stroke-width="12"/>
  <rect x="20" y="20" width="216" height="216" rx="45" fill="none" stroke="#f2e0a8" stroke-width="3"/>
  <!-- 扫描取景四角 -->
  <path d="M52 88V62a10 10 0 0 1 10-10h26" fill="none" stroke="#f2c97d" stroke-width="10" stroke-linecap="round"/>
  <path d="M168 52h26a10 10 0 0 1 10 10v26" fill="none" stroke="#f2c97d" stroke-width="10" stroke-linecap="round"/>
  <path d="M204 168v26a10 10 0 0 1-10 10h-26" fill="none" stroke="#f2c97d" stroke-width="10" stroke-linecap="round"/>
  <path d="M88 204H62a10 10 0 0 1-10-10v-26" fill="none" stroke="#f2c97d" stroke-width="10" stroke-linecap="round"/>
  <!-- 中心星穹四角星 -->
  <polygon points="128,54 144,112 202,128 144,144 128,202 112,144 54,128 112,112" fill="#ecc86c"/>
  <polygon points="128,86 137,119 170,128 137,137 128,170 119,137 86,128 119,119" fill="#fff2cc"/>
  <!-- 紫曜扫描光束 -->
  <rect x="44" y="124" width="168" height="8" rx="4" fill="#8b7bff" fill-opacity="0.82"/>
</svg>
"""


def render_icon(size: int = 1024) -> Image.Image:
    """以 4x 超采样绘制高清晰抗锯齿图标。"""
    s = size / 256.0
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # 1. 外圈紫曜圆角底框
    d.rounded_rectangle(
        [int(6 * s), int(6 * s), int(250 * s), int(250 * s)],
        radius=int(58 * s),
        fill=(90, 76, 156, 255),
    )
    # 2. 深紫夜空内底
    d.rounded_rectangle(
        [int(16 * s), int(16 * s), int(240 * s), int(240 * s)],
        radius=int(48 * s),
        fill=(28, 24, 64, 255),
    )
    # 3. 细星穹金内框
    d.rounded_rectangle(
        [int(20 * s), int(20 * s), int(236 * s), int(236 * s)],
        radius=int(44 * s),
        outline=(242, 224, 168, 255),
        width=max(2, int(3.2 * s)),
    )

    # 4. 四角扫描框
    lw = max(4, int(10 * s))
    gold = (242, 201, 125, 255)
    # 左上
    d.line([(52 * s, 88 * s), (52 * s, 52 * s), (88 * s, 52 * s)], fill=gold, width=lw, joint="curve")
    # 右上
    d.line([(168 * s, 52 * s), (204 * s, 52 * s), (204 * s, 88 * s)], fill=gold, width=lw, joint="curve")
    # 右下
    d.line([(204 * s, 168 * s), (204 * s, 204 * s), (168 * s, 204 * s)], fill=gold, width=lw, joint="curve")
    # 左下
    d.line([(88 * s, 204 * s), (52 * s, 204 * s), (52 * s, 168 * s)], fill=gold, width=lw, joint="curve")

    # 5. 中心星穹四角星
    outer_star = [
        (128 * s, 54 * s),
        (144 * s, 112 * s),
        (202 * s, 128 * s),
        (144 * s, 144 * s),
        (128 * s, 202 * s),
        (112 * s, 144 * s),
        (54 * s, 128 * s),
        (112 * s, 112 * s),
    ]
    inner_star = [
        (128 * s, 86 * s),
        (137 * s, 119 * s),
        (170 * s, 128 * s),
        (137 * s, 137 * s),
        (128 * s, 170 * s),
        (119 * s, 137 * s),
        (86 * s, 128 * s),
        (119 * s, 119 * s),
    ]
    d.polygon(outer_star, fill=(236, 200, 108, 255))
    d.polygon(inner_star, fill=(255, 242, 204, 255))

    # 6. 半透明紫曜扫描光束
    beam = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beam)
    bd.rounded_rectangle(
        [int(44 * s), int(124 * s), int(212 * s), int(132 * s)],
        radius=int(4 * s),
        fill=(139, 123, 255, 210),
    )
    img = Image.alpha_composite(img, beam)
    return img


def main() -> int:
    os.makedirs(ASSETS_DIR, exist_ok=True)
    svg_path = os.path.join(ASSETS_DIR, "app.svg")
    with open(svg_path, "w", encoding="utf-8") as f:
        f.write(SVG_CONTENT)

    ico_path = os.path.join(ASSETS_DIR, "app.ico")
    base = render_icon(1024)
    sizes = [(16, 16), (24, 24), (32, 32), (48, 48), (64, 64), (128, 128), (256, 256)]
    base.save(ico_path, format="ICO", sizes=sizes)
    print(f"已生成图标：{ico_path} & {svg_path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
