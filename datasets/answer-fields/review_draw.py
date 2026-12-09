"""確認用の画像を作る。
  python -I review_draw.py <dataset dir> <labels file> <out dir> <image>...
欄に番号を振って色分けし、100px ごとの目盛り（細い灰色の線と数字）を描く。
"""
import sys, json, pathlib, pymupdf

d = pathlib.Path(sys.argv[1])
labels = {s["file"]: s for s in json.load(open(sys.argv[2], encoding="utf-8"))["samples"]}
out = pathlib.Path(sys.argv[3])
out.mkdir(parents=True, exist_ok=True)
color = {"box": (0.85, 0, 0), "paren": (0, 0.6, 0), "bracket": (0, 0.6, 0), "kagi": (0.8, 0, 0.8),
         "underline": (0, 0.3, 1), "sheet": (1, 0.55, 0), "shell": (0, 0.6, 0.6)}
for n in sys.argv[4:]:
    path = d / "images" / n
    data = path.read_bytes()  # 日本語のパスを pymupdf に渡すと開けないことがあるので、中身を渡す
    pm = pymupdf.Pixmap(data)
    W, H = pm.width, pm.height
    doc = pymupdf.open()
    page = doc.new_page(width=W, height=H)  # 1 point = 1 pixel
    page.insert_image(page.rect, stream=data)
    g = (0.75, 0.75, 0.75)
    for x in range(100, W, 100):
        page.draw_line((x, 0), (x, H), color=g, width=0.6)
        page.insert_text((x + 2, 12), str(x), fontsize=11, color=(0.45, 0.45, 0.45))
    for y in range(100, H, 100):
        page.draw_line((0, y), (W, y), color=g, width=0.6)
        page.insert_text((2, y + 12), str(y), fontsize=11, color=(0.45, 0.45, 0.45))
    for i, f in enumerate(labels.get(n, {"fields": []})["fields"]):
        x, y, w, h = f["rect"]
        c = color.get(f["kind"], (1, 0, 1))
        page.draw_rect(pymupdf.Rect(x, y, x + w, y + h), color=c, width=2.5)
        page.insert_text((x + 3, y + 17), str(i), fontsize=17, color=c, render_mode=0,
                         border_width=0.3)
    page.get_pixmap().save(out / (pathlib.Path(n).stem + ".png"))
print("ok")
