#!/usr/bin/env python3
"""Regenerate the entire src-tauri/icons/ tree from the brand mark
(public/logo.png) using the bundled Pillow, no system-wide deps.

Reproduces the layout conventions of `tauri icon`'s output (verified
against the existing set: window icons full-bleed, Store/Square logos
full-bleed, android ic_launcher padded to ~83.3% content, round
variant ~91.7%, adaptive foreground full-bleed, iOS AppIcons
full-bleed).

Two rendering modes:
- public/logo.png (raw transparency): in-app brand mark + favicon,
  where a square field would be wrong.
- everything else: the mark scaled to the output size, transparent background.
"""

from __future__ import annotations

import shutil
from pathlib import Path

from PIL import Image

ROOT = Path(__file__).resolve().parent.parent
SOURCE = ROOT / "public" / "logo.png"
ICONS = ROOT / "src-tauri" / "icons"
PUBLIC = ROOT / "public"

# (relative path, size, full-bleed)
FLAT_OUTPUTS: list[tuple[str, int, bool]] = [
    ("32x32.png", 32, True),
    ("128x128.png", 128, True),
    ("128x128@2x.png", 256, True),
    ("256x256.png", 256, True),
    ("icon.png", 512, True),
    ("Square30x30Logo.png", 30, True),
    ("Square44x44Logo.png", 44, True),
    ("Square71x71Logo.png", 71, True),
    ("Square89x89Logo.png", 89, True),
    ("Square107x107Logo.png", 107, True),
    ("Square142x142Logo.png", 142, True),
    ("Square150x150Logo.png", 150, True),
    ("Square284x284Logo.png", 284, True),
    ("Square310x310Logo.png", 310, True),
    ("StoreLogo.png", 50, True),
]

# (relative path, size, content fraction)
ANDROID_BASE = [
    ("mipmap-mdpi/ic_launcher.png", 48, 0.8333),
    ("mipmap-hdpi/ic_launcher.png", 72, 0.8333),
    ("mipmap-xhdpi/ic_launcher.png", 96, 0.8333),
    ("mipmap-xxhdpi/ic_launcher.png", 144, 0.8333),
    ("mipmap-xxxhdpi/ic_launcher.png", 192, 0.8333),
]
ANDROID_ROUND = [
    ("mipmap-mdpi/ic_launcher_round.png", 48, 0.9166),
    ("mipmap-hdpi/ic_launcher_round.png", 72, 0.9166),
    ("mipmap-xhdpi/ic_launcher_round.png", 96, 0.9166),
    ("mipmap-xxhdpi/ic_launcher_round.png", 144, 0.9166),
    ("mipmap-xxxhdpi/ic_launcher_round.png", 192, 0.9166),
]
ANDROID_FOREGROUND = [
    ("mipmap-mdpi/ic_launcher_foreground.png", 108),
    ("mipmap-hdpi/ic_launcher_foreground.png", 162),
    ("mipmap-xhdpi/ic_launcher_foreground.png", 216),
    ("mipmap-xxhdpi/ic_launcher_foreground.png", 324),
    ("mipmap-xxxhdpi/ic_launcher_foreground.png", 432),
]

IOS = [
    ("AppIcon-20x20@1x.png", 20),
    ("AppIcon-20x20@2x.png", 40),
    ("AppIcon-20x20@2x-1.png", 40),
    ("AppIcon-20x20@3x.png", 60),
    ("AppIcon-29x29@1x.png", 29),
    ("AppIcon-29x29@2x.png", 58),
    ("AppIcon-29x29@2x-1.png", 58),
    ("AppIcon-29x29@3x.png", 87),
    ("AppIcon-40x40@1x.png", 40),
    ("AppIcon-40x40@2x.png", 80),
    ("AppIcon-40x40@2x-1.png", 80),
    ("AppIcon-40x40@3x.png", 120),
    ("AppIcon-60x60@2x.png", 120),
    ("AppIcon-60x60@3x.png", 180),
    ("AppIcon-76x76@1x.png", 76),
    ("AppIcon-76x76@2x.png", 152),
    ("AppIcon-83.5x83.5@2x.png", 167),
    ("AppIcon-512@2x.png", 1024),
]

ICO_SIZES = [16, 24, 32, 48, 64, 128, 256]
ICO_SAVE_SIZES = [(s, s) for s in ICO_SIZES]
ICNS_SIZES = [16, 32, 64, 128, 256, 512, 1024]


def render(source: Image.Image, size: int, full_bleed: bool, rounded_mask: bool = False) -> Image.Image:
    """Scale the mark to `size` and compose it on the brand field.

    full_bleed=True scales the mark to fill the whole canvas (the
    source's own margins become the icon's); False applies `tauri
    icon`'s ~10% safe-area inset for android launchers.
    """
    if full_bleed:
        scaled = source.resize((size, size), Image.Resampling.LANCZOS)
    else:
        inner = round(size * 0.8333)
        scaled = source.resize((inner, inner), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        offset = (size - inner) // 2
        canvas.paste(scaled, (offset, offset), scaled)
        scaled = canvas

    icon = Image.new("RGBA", (size, size), (0, 0, 0, 0))
    icon.alpha_composite(scaled)

    if rounded_mask:
        # Windows visual-style rounded-rect field (~11% corner radius).
        mask = Image.new("L", (size, size), 0)
        from PIL import ImageDraw

        ImageDraw.Draw(mask).rounded_rectangle(
            (0, 0, size - 1, size - 1), radius=round(size * 0.11), fill=255
        )
        icon.putalpha(mask)
    return icon


def write_variant(source: Image.Image, path: Path, size: int, full_bleed: bool, rounded: bool) -> None:
    icon = render(source, size, full_bleed, rounded_mask=rounded)
    path.parent.mkdir(parents=True, exist_ok=True)
    icon.save(path)
    print(f"  {path.relative_to(ROOT)} ({size}x{size})")


def main() -> int:
    source = Image.open(SOURCE).convert("RGBA")
    if source.size[0] != source.size[1]:
        print(f"error: {SOURCE.name} is not square: {source.size}")
        return 1

    print(f"generating icons from {SOURCE.name} ({source.size[0]}x{source.size[1]})")

    desktop_icons = ICONS / "android"
    ios_icons = ICONS / "ios"

    # --- window / store flat icons (transparent kept as-is) ---
    print("desktop + store:")
    for rel, size, full in FLAT_OUTPUTS:
        write_variant(source, ICONS / rel, size, full, rounded=False)

    # --- ico / icns ---
    print("ico + icns:")
    ico_frames = [render(source, s, True) for s in ICO_SIZES]
    ico_frames[-1].save(ICONS / "icon.ico", sizes=ICO_SAVE_SIZES)
    print(f"  icon.ico ({', '.join(str(s) for s in ICO_SIZES)})")

    icns_image = render(source, 1024, True)
    icns_image.save(ICONS / "icon.icns", format="ICNS")
    print("  icon.icns (1024 base)")

    # --- android (transparent kept as-is) ---
    print("android:")
    for rel, size, frac in ANDROID_BASE + ANDROID_ROUND:
        inner = round(size * frac)
        scaled = source.resize((inner, inner), Image.Resampling.LANCZOS)
        canvas = Image.new("RGBA", (size, size), (0, 0, 0, 0))
        offset = (size - inner) // 2
        canvas.paste(scaled, (offset, offset), scaled)
        canvas.save(ICONS / "android" / rel)
        print(f"  android/{rel} ({size}x{size}, content {frac:.2%})")

    for rel, size in ANDROID_FOREGROUND:
        fg = render(source, size, True)
        fg.save(ICONS / "android" / rel)
        print(f"  android/{rel} ({size}x{size})")

    # --- ios (opaque legacy set, transparent kept as-is) ---
    print("ios:")
    for rel, size in IOS:
        write_variant(source, ios_icons / rel, size, True, rounded=False)

    # --- public/ for the web layer (raw transparency) ---
    print("public:")
    PUBLIC.mkdir(exist_ok=True)
    mark = Image.open(SOURCE).convert("RGBA")
    mark.resize((512, 512), Image.Resampling.LANCZOS).save(PUBLIC / "logo.png")
    mark.resize((32, 32), Image.Resampling.LANCZOS).save(PUBLIC / "favicon.png")
    print("  public/logo.png (512)")
    print("  public/favicon.png (32)")

    print("done")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
