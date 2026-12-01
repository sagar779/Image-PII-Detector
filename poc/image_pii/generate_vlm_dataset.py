"""Generate degraded images that defeat Tesseract (< vlm.min_ocr_chars alphanumerics) so the scan
falls back to the local VLM. Sources are existing synthetic samples; output goes to vlm_samples/.
Run: py poc/image_pii/generate_vlm_dataset.py  (prints Tesseract's alphanumeric count per image)
"""

import random
from pathlib import Path

import pytesseract
from PIL import Image, ImageEnhance, ImageFilter, ImageOps

HERE = Path(__file__).resolve().parent
SRC, OUT = HERE / "sample_data", HERE / "vlm_samples"
pytesseract.pytesseract.tesseract_cmd = r"C:\Program Files\Tesseract-OCR\tesseract.exe"


def blur(img, r):
    return img.filter(ImageFilter.GaussianBlur(r))


def faded(img, contrast):
    return ImageEnhance.Contrast(img).enhance(contrast)


def pixelate(img, factor):
    w, h = img.size
    return img.resize((w // factor, h // factor), Image.BILINEAR).resize((w, h), Image.NEAREST)


def tilt(img, deg):
    return img.rotate(deg, expand=True, fillcolor=(255, 255, 255), resample=Image.BICUBIC)


def dark_noisy(img, brightness, noise):
    img = ImageEnhance.Brightness(img).enhance(brightness)
    rnd = random.Random(7)  # fixed seed: reproducible dataset
    px = img.load()
    for y in range(img.height):
        for x in range(img.width):
            n = rnd.randint(-noise, noise)
            px[x, y] = tuple(max(0, min(255, c + n)) for c in px[x, y])
    return img


# (output name, source, degradation, real-world situation it imitates)
RECIPES = [
    ("VLM-001_aadhaar_out_of_focus.png", "IMG-001_aadhaar_card.png", lambda i: blur(i, 3.2), "out-of-focus phone photo"),
    ("VLM-002_pan_faded_photocopy.jpg", "IMG-002_pan_form.jpg", lambda i: blur(faded(i, 0.25), 3.4), "faded photocopy"),
    ("VLM-003_contact_tiny_thumbnail.png", "IMG-003_mobile_contact.webp", lambda i: pixelate(i, 4), "enlarged chat thumbnail"),
    ("VLM-004_email_tilted_photo.jpg", "IMG-015_signature_with_pan.png", lambda i: blur(tilt(i, 32), 1.6), "screen photographed at an angle"),
    ("VLM-005_rotated_low_light.jpg", "IMG-007_rotated_exif.jpg", lambda i: blur(dark_noisy(blur(i, 1.5), 0.3, 80), 1.2), "low-light photo with sensor noise"),
]


def main():
    OUT.mkdir(exist_ok=True)
    for name, src, degrade, why in RECIPES:
        img = ImageOps.exif_transpose(Image.open(SRC / src)).convert("RGB")
        out = degrade(img)
        out.save(OUT / name, quality=85) if name.endswith(".jpg") else out.save(OUT / name)
        text = pytesseract.image_to_string(out, lang="eng+hin")
        print(f"{name:40} tesseract_alnum={sum(c.isalnum() for c in text):4}  ({why})")


if __name__ == "__main__":
    main()
