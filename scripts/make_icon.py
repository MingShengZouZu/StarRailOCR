#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""生成符合 StarRailHub Design System v1（CONTRACT.md v2.3 §8.5）的 StarRailOCR 专属图标。

视觉规范：
  - 底板：圆角矩形（半径 ~22%），深空黑曜石渐变底 (#171e32 -> #090d18) + 细香槟金描边 (#e4c378)
  - 前景：香槟星轨金 (#e4c378 / #f6e0a2) 扫描取景框与星芒核心 + 科技蓝 (#6ea8fe) 扫描光束
"""

from __future__ import annotations

import os
from PIL import Image, ImageDraw

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
ASSETS_DIR = os.path.join(ROOT, "web", "assets")

SVG_CONTENT = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 256 256">
  <defs>
    <linearGradient id="bg" x1="20" y1="12" x2="236" y2="244" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#171e32"/>
      <stop offset="100%" stop-color="#090d18"/>
    </linearGradient>
    <linearGradient id="beam" x1="44" y1="128" x2="212" y2="128" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#6ea8fe" stop-opacity="0.22"/>
      <stop offset="50%" stop-color="#6ea8fe" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#6ea8fe" stop-opacity="0.22"/>
    </linearGradient>
  </defs>
  <rect x="10" y="10" width="236" height="236" rx="56" fill="url(#bg)" stroke="#e4c378" stroke-width="6"/>
  <!-- 扫描取景四角 -->
  <path d="M52 88V62a10 10 0 0 1 10-10h26" fill="none" stroke="#e4c378" stroke-width="10" stroke-linecap="round"/>
  <path d="M168 52h26a10 10 0 0 1 10 10v26" fill="none" stroke="#e4c378" stroke-width="10" stroke-linecap="round"/>
  <path d="M204 168v26a10 10 0 0 1-10 10h-26" fill="none" stroke="#e4c378" stroke-width="10" stroke-linecap="round"/>
  <path d="M88 204H62a10 10 0 0 1-10-10v-26" fill="none" stroke="#e4c378" stroke-width="10" stroke-linecap="round"/>
  <!-- 中心星穹四角星 -->
  <polygon points="128,54 144,112 202,128 144,144 128,202 112,144 54,128 112,112" fill="#e4c378"/>
  <polygon points="128,86 137,119 170,128 137,137 128,170 119,137 86,128 119,119" fill="#f6e0a2"/>
  <!-- 科技蓝扫描光束 -->
  <rect x="44" y="124" width="168" height="8" rx="4" fill="url(#beam)"/>
</svg>
"""


def render_icon(size: int = 1024) -> Image.Image:
    """以 4x 超采样绘制黑曜石 + 香槟金 + 科技蓝高清晰抗锯齿图标。"""
    s = size / 256.0
    img = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)

    # 1. 黑曜石圆角底板 + 细香槟金描边（半径 ~22%）
    d.rounded_rectangle(
        [int(10 * s), int(10 * s), int(246 * s), int(246 * s)],
        radius=int(56 * s),
        fill=(14, 19, 32, 255),
        outline=(228, 195, 120, 255),
        width=max(3, int(6 * s)),
    )

    # 2. 四角扫描框
    lw = max(4, int(10 * s))
    gold = (228, 195, 120, 255)
    d.line([(52 * s, 88 * s), (52 * s, 52 * s), (88 * s, 52 * s)], fill=gold, width=lw, joint="curve")
    d.line([(168 * s, 52 * s), (204 * s, 52 * s), (204 * s, 88 * s)], fill=gold, width=lw, joint="curve")
    d.line([(204 * s, 168 * s), (204 * s, 204 * s), (168 * s, 204 * s)], fill=gold, width=lw, joint="curve")
    d.line([(88 * s, 204 * s), (52 * s, 204 * s), (52 * s, 168 * s)], fill=gold, width=lw, joint="curve")

    # 3. 中心星穹四角星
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
    d.polygon(outer_star, fill=(228, 195, 120, 255))
    d.polygon(inner_star, fill=(246, 224, 162, 255))

    # 4. 科技蓝扫描光束
    beam = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    bd = ImageDraw.Draw(beam)
    bd.rounded_rectangle(
        [int(44 * s), int(124 * s), int(212 * s), int(132 * s)],
        radius=int(4 * s),
        fill=(110, 168, 254, 215),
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
