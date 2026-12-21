"""Check real offline inference, using only a synthetic local test pattern."""

import sys
from pathlib import Path
from PIL import Image, ImageDraw, ImageChops
from ai_worker import generate

root = Path(sys.argv[2])
img = Image.new("RGB", (192, 128), "#ece2cf")
draw = ImageDraw.Draw(img)
for x in range(8, 180, 36):
    draw.rectangle((x, 26, x + 23, 111), fill="#8d7766", outline="#272220")
draw.polygon([(0, 0), (192, 0), (158, 19), (40, 19)], fill="white")
img.save(root / "in.png")
generate(root / "in.png", root / "out.png", "wood panels, warm daylight")
out = Image.open(root / "out.png")
if out.size != img.size or not ImageChops.difference(out, img).getbbox():
    raise SystemExit("Local AI did not produce a valid changed image")
print("PASS offline SDXL + Canny inference, 192x128", flush=True)
