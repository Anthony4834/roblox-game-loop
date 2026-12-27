"""Draws the three textures of the kit. Run it from this folder: python textures.py"""
import math
from PIL import Image, ImageChops, ImageDraw

S = 4  # Drawn larger, then reduced for smooth edges

def studs():
    n = 56*S
    im = Image.new("RGBA", (n, n), (255, 255, 255, 0))
    d = ImageDraw.Draw(im)
    a, b, r = int(n*.25), int(n*.75), int(n*.06)
    d.rounded_rectangle((a, a+3*S, b, b+3*S), r, fill=(20, 10, 60, 235))
    d.rounded_rectangle((a, a-2*S, b, b-2*S), r, fill=(255, 255, 255, 255))
    d.rounded_rectangle((a+S, a+S, b-S, b-S), r, fill=(150, 145, 175, 120))
    im.resize((56, 56), Image.LANCZOS).save("studs.png")

def rays(count=14):
    n = 512*2
    im = Image.new("L", (n, n), 0)
    d = ImageDraw.Draw(im)
    for i in range(count):
        a, w = i*math.tau/count, math.tau/count*.27
        d.polygon([(n/2, n/2)]+[(n/2+n*math.cos(a+k*w), n/2+n*math.sin(a+k*w)) for k in (-1, 1)], fill=255)
    px = Image.radial_gradient("L").resize((n, n))
    fade = px.point(lambda v: max(0, min(255, int((165-v)*2.1))))
    alpha = ImageChops.multiply(im, fade).resize((512, 512), Image.LANCZOS)
    out = Image.new("RGBA", (512, 512), (255, 255, 255, 0))
    out.putalpha(alpha)
    out.save("rays.png")

def cross():
    n = 128*S
    im = Image.new("RGBA", (n, n), (38, 24, 74, 0))
    for wide, colour in ((44*S, (38, 24, 74, 255)), (24*S, (255, 255, 255, 255))):
        bar = Image.new("RGBA", (n, n), colour[:3]+(0,))
        half, long = wide//2, 38*S+wide//2-6*S
        ImageDraw.Draw(bar).rounded_rectangle((n//2-long, n//2-half, n//2+long, n//2+half), 7*S, fill=colour)
        for angle in (45, -45):
            im.alpha_composite(bar.rotate(angle, Image.BICUBIC))
    im.resize((128, 128), Image.LANCZOS).save("close.png")

studs(); rays(); cross()
