import os
import json
import math
import numpy as np
from PIL import Image, ImageOps, ImageFilter, ImageEnhance

try:
    import fitz  # PyMuPDF
except Exception:
    fitz = None

ROOT = os.path.dirname(__file__)
OUT = os.path.join(ROOT, 'generated')
os.makedirs(OUT, exist_ok=True)

BODY_DEFAULT = '/mnt/data/1Z4A2000.png'
LACE_DEFAULT = '/mnt/data/IMG_9352.jpg'
PDF_DEFAULT = '/mnt/data/郑晴愉painting.pdf'


def save(img, name):
    path = os.path.join(OUT, name)
    img.save(path)
    return path


def fit_square(img, size=1024, bg=(0, 0, 0, 0)):
    canvas = Image.new('RGBA', (size, size), bg)
    src = img.copy()
    src.thumbnail((size, size), Image.LANCZOS)
    ox = (size - src.width) // 2
    oy = (size - src.height) // 2
    canvas.paste(src, (ox, oy), src if src.mode == 'RGBA' else None)
    return canvas


def crop_nonzero_alpha(img):
    if img.mode != 'RGBA':
        img = img.convert('RGBA')
    alpha = img.getchannel('A')
    bbox = alpha.getbbox()
    if bbox:
        return img.crop(bbox)
    return img


def body_seed(body_path=BODY_DEFAULT):
    img = Image.open(body_path).convert('RGBA')
    img = crop_nonzero_alpha(img)
    img = fit_square(img, 1024)

    rgba = np.array(img).astype(np.float32) / 255.0
    rgb = rgba[..., :3]
    a = rgba[..., 3]

    luma = rgb[..., 0] * 0.299 + rgb[..., 1] * 0.587 + rgb[..., 2] * 0.114
    mask = np.where(a > 0.05, 1.0, 0.0)

    # 只取低频体量，不保留人体细节。
    low = Image.fromarray((mask * 255).astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(32))
    low_np = np.array(low).astype(np.float32) / 255.0
    low_np = np.clip(low_np ** 0.7, 0.0, 1.0)

    # 用明暗做轻微体积变化，但强烈模糊，避免保留性别/器官特征。
    luma_blur = Image.fromarray((luma * 255).astype(np.uint8), 'L').filter(ImageFilter.GaussianBlur(48))
    luma_np = np.array(luma_blur).astype(np.float32) / 255.0
    seed = np.clip(low_np * 0.8 + luma_np * 0.2, 0.0, 1.0)
    seed = (seed - seed.min()) / max(1e-6, seed.max() - seed.min())

    seed_img = Image.fromarray((seed * 255).astype(np.uint8), 'L')
    seed_img = ImageEnhance.Contrast(seed_img).enhance(1.4)
    seed_img = seed_img.filter(ImageFilter.GaussianBlur(10))

    mask_img = Image.fromarray((low_np * 255).astype(np.uint8), 'L')

    save(seed_img, 'body_seed.png')
    save(mask_img, 'body_mask.png')


def sobel_normal(height_arr, strength=2.2):
    h = height_arr.astype(np.float32) / 255.0
    dx = np.zeros_like(h)
    dy = np.zeros_like(h)
    dx[:, 1:-1] = h[:, 2:] - h[:, :-2]
    dy[1:-1, :] = h[2:, :] - h[:-2, :]
    nx = -dx * strength
    ny = -dy * strength
    nz = np.ones_like(h)
    norm = np.sqrt(nx * nx + ny * ny + nz * nz) + 1e-6
    nx /= norm
    ny /= norm
    nz /= norm
    normal = np.stack([(nx * 0.5 + 0.5), (ny * 0.5 + 0.5), (nz * 0.5 + 0.5)], axis=-1)
    return (normal * 255).clip(0, 255).astype(np.uint8)


def lace_maps(lace_path=LACE_DEFAULT):
    img = Image.open(lace_path).convert('RGB')
    w, h = img.size
    side = min(w, h)
    x0 = (w - side) // 2
    y0 = (h - side) // 2
    img = img.crop((x0, y0, x0 + side, y0 + side)).resize((1024, 1024), Image.LANCZOS)

    gray = ImageOps.grayscale(img)
    gray = ImageEnhance.Contrast(gray).enhance(2.1)
    blur = gray.filter(ImageFilter.GaussianBlur(6))

    g = np.array(gray).astype(np.float32)
    b = np.array(blur).astype(np.float32)

    # 高通 + 局部对比，得到蕾丝孔洞/纱线结构。
    high = np.clip((g - b) * 3.5 + 128, 0, 255)
    opacity = np.clip(255 - np.abs(high - 128) * 2.2, 0, 255)
    opacity = Image.fromarray(opacity.astype(np.uint8), 'L')
    opacity = ImageEnhance.Contrast(opacity).enhance(2.6)
    opacity = opacity.filter(ImageFilter.GaussianBlur(1.3))

    height = opacity.filter(ImageFilter.GaussianBlur(2))
    ao = ImageOps.autocontrast(height.filter(ImageFilter.GaussianBlur(8)))
    normal = Image.fromarray(sobel_normal(np.array(height), strength=3.5), 'RGB')

    save(opacity, 'lace_opacity.png')
    save(height, 'lace_height.png')
    save(ao, 'lace_ao.png')
    save(normal, 'lace_normal.png')


def pdf_style(pdf_path=PDF_DEFAULT, max_pages=10):
    palette = []
    flow_acc = None
    page_count = 0

    if fitz is None or not os.path.exists(pdf_path):
        style = {
            'palette': ['#f4c3b2', '#cc6a4a', '#a43d2f', '#f1d66a', '#5b8ac7', '#3a6f54', '#d86c96', '#efe6d5'],
            'page_count_used': 0,
            'note': 'PyMuPDF unavailable or PDF missing; using fallback palette.'
        }
        with open(os.path.join(OUT, 'style.json'), 'w', encoding='utf-8') as f:
            json.dump(style, f, ensure_ascii=False, indent=2)
        return

    doc = fitz.open(pdf_path)
    max_pages = min(max_pages, len(doc))

    for i in range(max_pages):
        page = doc[i]
        pix = page.get_pixmap(matrix=fitz.Matrix(0.6, 0.6), alpha=False)
        img = Image.frombytes('RGB', [pix.width, pix.height], pix.samples)
        img = img.resize((512, 512), Image.LANCZOS)
        q = img.quantize(colors=12, method=2)
        q_rgb = q.convert('RGB')
        arr = np.array(q_rgb)
        sample = arr.reshape(-1, 3)[::120]
        palette.extend(sample.tolist())

        edges = ImageOps.grayscale(img).filter(ImageFilter.FIND_EDGES)
        edges = ImageEnhance.Contrast(edges).enhance(2.0)
        edges = edges.filter(ImageFilter.GaussianBlur(1.0))
        e = np.array(edges).astype(np.float32) / 255.0
        if flow_acc is None:
            flow_acc = e
        else:
            flow_acc += e
        page_count += 1

    doc.close()

    palette_arr = np.array(palette, dtype=np.uint8)
    if len(palette_arr) == 0:
        palette_hex = ['#f4c3b2', '#cc6a4a', '#a43d2f', '#f1d66a', '#5b8ac7', '#3a6f54', '#d86c96', '#efe6d5']
    else:
        palette_img = Image.fromarray(palette_arr.reshape(1, -1, 3), 'RGB').resize((256, 32))
        palette_q = palette_img.quantize(colors=8, method=2).convert('RGB')
        pq = np.array(palette_q).reshape(-1, 3)
        uniq = []
        for c in pq:
            t = tuple(int(x) for x in c)
            if t not in uniq:
                uniq.append(t)
        palette_hex = ['#%02x%02x%02x' % c for c in uniq[:8]]

    if flow_acc is None:
        flow = np.zeros((1024, 1024), dtype=np.uint8)
    else:
        flow_acc /= max(1, page_count)
        flow_acc = (flow_acc / max(1e-6, flow_acc.max()) * 255.0).astype(np.uint8)
        flow = np.array(Image.fromarray(flow_acc, 'L').resize((1024, 1024), Image.LANCZOS))

    flow_img = Image.fromarray(flow, 'L')
    flow_img = ImageOps.colorize(flow_img, black='#0b0b0b', white='#ffffff')
    save(flow_img, 'paint_flow.png')

    style = {
        'palette': palette_hex,
        'page_count_used': page_count,
        'note': 'Palette + gestural edge texture extracted from uploaded PDF.'
    }
    with open(os.path.join(OUT, 'style.json'), 'w', encoding='utf-8') as f:
        json.dump(style, f, ensure_ascii=False, indent=2)


def main():
    body_seed()
    lace_maps()
    pdf_style()
    print('Assets written to:', OUT)


if __name__ == '__main__':
    main()
