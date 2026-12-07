# 合成した紙面に正解の欄を色付きで重ねて保存する（目で確かめる用）
import sys
from PIL import ImageDraw
from synth import make_page
out = sys.argv[1]
for seed in range(int(sys.argv[2]), int(sys.argv[3])):
    p = make_page(seed)
    im = p.img.convert('RGB')
    d = ImageDraw.Draw(im)
    for f in p.fields:
        col = [(255, 0, 0), (0, 160, 0), (0, 0, 255)][f.kind]
        d.rectangle([f.x0, f.y0, f.x1, f.y1], outline=col, width=2)
        if f.vertical:
            d.line([(f.x0, f.y0), (f.x1, f.y1)], fill=col)
    im.save(f'{out}/p{seed}.png')
    print(seed, p.w, p.h, len(p.fields))
