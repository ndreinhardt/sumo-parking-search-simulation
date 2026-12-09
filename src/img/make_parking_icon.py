import os
from PIL import Image, ImageDraw, ImageFont

BG = (0, 200, 255, 255)      # blau (On-Street)
BG_OFF = (0, 200, 100, 255)  # grün (Parkhäuser)
FG = (0, 0, 0, 255)         # schwarz
TXT = (255, 255, 255, 255)  # weiß
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _font(text, S, sizes):
    return ImageFont.truetype(FONT, int(S * sizes.get(len(text), sizes["else"])))


def _bar(d, S, cy, width=0.40):
    w, h = S * width, S * 0.09
    d.rounded_rectangle([S/2 - w/2, cy - h/2, S/2 + w/2, cy + h/2], radius=h * 0.3, fill=TXT)


def _round_bg(S, color):
    """Transparentes Bild mit rundem, farbigem Hintergrund."""
    img = Image.new("RGBA", (S, S), (0, 0, 0, 0))
    ImageDraw.Draw(img).ellipse([0, 0, S - 1, S - 1], fill=color)
    return img


def on_street(label, path, size=192, scale=4):
    """Kreis-Icon. label=None -> Balken für 0 freie Plätze."""
    S = size * scale
    img = _round_bg(S, BG)
    d = ImageDraw.Draw(img)
    m = int(S * 0.12)
    d.ellipse([m, m, S - m, S - m], fill=FG)
    if label is None:
        _bar(d, S, S / 2)
    else:
        d.text((S/2, S/2), label, font=_font(label, S, {1: 0.5, 2: 0.4, "else": 0.3}), fill=TXT, anchor="mm")
    img.resize((size, size), Image.LANCZOS).save(path)


def off_street(label, path, size=256, scale=4, k=0.86, up=0.04):
    """Haus-Icon (Parkhaus). label=None -> Balken für 0 freie Plätze.
    k  = Größe des Hauses relativ zum ursprünglichen eckigen Icon
    up = Verschiebung nach oben (Anteil der Bildgröße)"""
    S = size * scale
    img = _round_bg(S, BG_OFF)
    d = ImageDraw.Draw(img)
    x = lambda v: S/2 + (v - 0.5) * S * k            # Originalmaße skalieren
    y = lambda v: S/2 + (v - 0.5) * S * k - S * up   # ... und nach oben schieben
    roof_bottom, bottom = y(0.40), y(0.92)
    d.polygon([(x(0.08), roof_bottom), (S/2, y(0.08)), (x(0.92), roof_bottom)], fill=FG)
    d.rectangle([x(0.16), roof_bottom - 1, x(0.84), bottom], fill=FG)
    cy = (roof_bottom + bottom) / 2
    if label is None:
        _bar(d, S, cy, width=0.40 * k)
    else:
        sizes = {1: 0.42 * k, 2: 0.34 * k, "else": 0.26 * k}
        d.text((S/2, cy - S * 0.03 * k), label, font=_font(label, S, sizes), fill=TXT, anchor="mm")
    img.resize((size, size), Image.LANCZOS).save(path)


if __name__ == "__main__":
    out = "."
    labels = {"0": None, "1": "1", "2": "2", "3": "3", "4": "4", "5": "5",
              "5_plus": "5+", "10_plus": "10+", "20_plus": "20+", "50_plus": "50+",
              "99_plus": "99+"}
    for name, label in labels.items():
        on_street(label, f"{out}/on_street_{name}.png")
        off_street(label, f"{out}/off_street_{name}.png")