import os
from PIL import Image, ImageDraw, ImageFont

BG = (0, 200, 255, 255)      # dunkelgrün
FG = (0, 0, 0, 255)         # schwarz
TXT = (255, 255, 255, 255)  # weiß
FONT = "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf"


def _font(text, S, sizes):
    return ImageFont.truetype(FONT, int(S * sizes.get(len(text), sizes["else"])))


def _bar(d, S, cy):
    w, h = S * 0.40, S * 0.09
    d.rounded_rectangle([S/2 - w/2, cy - h/2, S/2 + w/2, cy + h/2], radius=h * 0.3, fill=TXT)


def on_street(label, path, size=192, scale=4):
    """Kreis-Icon. label=None -> Balken für 0 freie Plätze."""
    S = size * scale
    img = Image.new("RGBA", (S, S), BG)
    d = ImageDraw.Draw(img)
    m = int(S * 0.12)
    d.ellipse([m, m, S - m, S - m], fill=FG)
    if label is None:
        _bar(d, S, S / 2)
    else:
        d.text((S/2, S/2), label, font=_font(label, S, {1: 0.5, 2: 0.4, "else": 0.3}), fill=TXT, anchor="mm")
    img.resize((size, size), Image.LANCZOS).save(path)


def off_street(label, path, size=192, scale=4):
    """Haus-Icon (Parkhaus). label=None -> Balken für 0 freie Plätze."""
    S = size * scale
    img = Image.new("RGBA", (S, S), BG)
    d = ImageDraw.Draw(img)
    m = int(S * 0.08)
    roof_bottom = int(S * 0.40)
    d.polygon([(m, roof_bottom), (S/2, m), (S - m, roof_bottom)], fill=FG)
    d.rectangle([int(S * 0.16), roof_bottom - 1, int(S * 0.84), S - m], fill=FG)
    cy = (roof_bottom + S - m) / 2
    if label is None:
        _bar(d, S, cy)
    else:
        d.text((S/2, cy - S * 0.03), label, font=_font(label, S, {1: 0.42, 2: 0.34, "else": 0.26}), fill=TXT, anchor="mm")
    img.resize((size, size), Image.LANCZOS).save(path)


if __name__ == "__main__":
    out = "."
    labels = {"0": None, "1": "1", "2": "2", "3": "3", "4": "4", "5": "5",
              "5_plus": "5+", "10_plus": "10+", "20_plus": "20+", "50_plus": "50+",
              "99_plus": "99+"}
    for name, label in labels.items():
        on_street(label, f"{out}/on_street_{name}.png")
        off_street(label, f"{out}/off_street_{name}.png")
