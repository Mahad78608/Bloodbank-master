from PIL import Image
import sys

src = 'static/images/blood-link-logo.png'
dst = 'static/favicon.ico'
try:
    img = Image.open(src).convert('RGBA')
    img.save(dst, sizes=[(16,16),(32,32),(48,48),(64,64)])
    print('favicon created:', dst)
except Exception as e:
    print('ERROR', e)
    sys.exit(1)
