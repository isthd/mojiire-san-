import json, sys
from PIL import Image, ImageDraw
d = sys.argv[1]
for line in open(sys.argv[2], encoding='utf-8'):
    r = json.loads(line)
    if r['id'] not in [int(x) for x in sys.argv[3:]]: continue
    im = Image.open(f"{d}/{r['id']}.jpg").convert('RGB'); dr = ImageDraw.Draw(im)
    for x0,y0,x1,y1,k,v,ig in r['fields']:
        dr.rectangle([x0,y0,x1,y1], outline=(128,128,128) if ig else [(255,0,0),(0,160,0),(0,0,255)][k], width=2)
    im.save(f"{d}/view_{r['id']}.png"); print(r['id'], r['mode'], len(r['fields']))
