"""Deterministic cover composition with one audited, bundled font."""
from functools import lru_cache
from pathlib import Path
import hashlib
import json
import math
from PIL import Image, ImageDraw, ImageFont

ASSETS = Path(__file__).resolve().parents[1] / 'assets'


def digest(path):
    h = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            h.update(chunk)
    return h.hexdigest()


def load_style():
    return json.loads((ASSETS / 'style.json').read_text())


@lru_cache(maxsize=8)
def font(size):
    return ImageFont.truetype(str(ASSETS / 'fonts/SourceHanSerifSC-Bold.otf'), size,
                              layout_engine=ImageFont.Layout.BASIC)


def verify_assets(style, lines=()):
    for asset, check in [('font_file', 'font_sha256'), ('license_file', 'license_sha256'),
                         ('icc_file', 'icc_sha256')]:
        if digest(ASSETS / style[asset]) != style[check]:
            raise ValueError(f'Asset fingerprint mismatch: {style[asset]}; no font fallback allowed')
    if font(100).getname() != (style['font_family'], style['font_style']):
        raise ValueError('Unexpected font identity')
    missing = font(100).getmask('\U0010ffff')
    for char in set(''.join(lines)):
        glyph = font(100).getmask(char)
        if glyph.size == missing.size and bytes(glyph) == bytes(missing):
            raise ValueError(f'Unsupported title glyph: {char!r}; do not replace the font silently')
    alpha = style['black_overlay_opacity']
    if not math.isfinite(alpha) or not 0 <= alpha <= 1:
        raise ValueError('Black overlay opacity must be between 0 and 1')


def line_mask(text, face, style):
    size = face.size
    mask = Image.new('L', (round((len(text) + 2) * size * 1.6), size * 3), 0)
    draw = ImageDraw.Draw(mask)
    x = size / 2
    for i, char in enumerate(text):
        draw.text((x, size / 2), char, fill=255, font=face)
        x += face.getlength(char)
        if i < len(text) - 1:
            x += size * style['letter_spacing_em']
            if (ord(char) > 127) != (ord(text[i + 1]) > 127):
                x += size * style['cjk_latin_extra_spacing_em']
    bounds = mask.getbbox()
    if not bounds:
        raise ValueError('Empty title line')
    return mask.crop(bounds)


def title_height_limit(lines, variant, style):
    # This is a composition preference; the independent UI safe box still applies.
    explicit = variant.get('max_title_height_ratio')
    if explicit is not None:
        return explicit
    return style['max_title_height_ratio_by_line_count'][str(len(lines))]


def title_safe_box(variant):
    """Integer bounds for actual title ink, including old job snapshots.

    Missing safety data uses the installed defaults, never the full canvas.
    The ratios are a local screenshot-derived policy, not an official UI spec.
    """
    ratios = variant.get('title_safe_box_ratio')
    if ratios is None:
        default = next((v for v in load_style()['variants']
                        if v['ratio'] == variant['ratio']), None)
        if default is None:
            raise ValueError('Unknown ratio requires an explicit title safe box')
        ratios = default['title_safe_box_ratio']
    if (len(ratios) != 4 or any(not math.isfinite(v) or not 0 <= v <= 1 for v in ratios)
            or ratios[0] >= ratios[2] or ratios[1] >= ratios[3]):
        raise ValueError('Title safe box must be [left, top, right, bottom] ratios inside the canvas')
    width, height = variant['size']
    box = [math.ceil(width * ratios[0]), math.ceil(height * ratios[1]),
           math.floor(width * ratios[2]), math.floor(height * ratios[3])]
    if box[0] >= box[2] or box[1] >= box[3]:
        raise ValueError('Title safe box is empty at this image size')
    return box


def check_title_boxes(boxes, variant):
    safe = title_safe_box(variant)
    if not boxes:
        raise ValueError('Missing title ink boxes; regenerate before delivery')
    for line in boxes:
        box = line.get('ink_box', [])
        if (len(box) != 4 or any(not math.isfinite(v) for v in box)
                or not (safe[0] <= box[0] < box[2] <= safe[2]
                        and safe[1] <= box[1] < box[3] <= safe[3])):
            raise ValueError('Title ink enters the platform UI reserve; resize and regenerate')
    return safe


def fit_title(lines, variant, style):
    width, height = variant['size']
    height_limit = title_height_limit(lines, variant, style)
    safe = title_safe_box(variant)
    center = style['title_center']
    if len(center) != 2 or any(not math.isfinite(v) for v in center):
        raise ValueError('Title center must contain two finite ratios')
    cx, cy = width * center[0], height * center[1]
    if not (safe[0] < cx < safe[2] and safe[1] < cy < safe[3]):
        raise ValueError('Title center must lie inside the platform UI safe box')
    available_width = min(width * variant['max_title_width_ratio'],
                          2 * min(cx - safe[0], safe[2] - cx))
    available_height = min(height * height_limit, 2 * min(cy - safe[1], safe[3] - cy))
    best = None
    pinned = variant.get('font_size_px')
    # Keep legacy snapshots reproducible; new profiles allow short titles above 400 px.
    maximum = 400 if style.get('schema_version', 1) < 2 else math.ceil(max(width, height))
    for size in ([pinned] if pinned else range(48, maximum + 1)):
        masks = [line_mask(text, font(size), style) for text in lines]
        gap = round(max(m.height for m in masks) * style['ink_line_gap_ratio'])
        ink_height = sum(m.height for m in masks) + gap * (len(masks) - 1)
        if (max(m.width for m in masks) > available_width or
                ink_height > available_height):
            if pinned:
                raise ValueError('Pinned font size does not fit the title constraints and UI safe box')
            break
        best = size, masks, gap, ink_height
    if best is None:
        raise ValueError('Title too long for readable layout; review semantic line breaks or shorten with user')
    return best


def cover_fit(frame, size, anchor):
    if len(anchor) != 2 or any(not math.isfinite(v) or not 0 <= v <= 1 for v in anchor):
        raise ValueError('Crop anchor must contain two values between 0 and 1')
    width, height = size
    ratio = width / height
    if frame.width / frame.height > ratio:
        crop_height, crop_width = frame.height, frame.height * ratio
    else:
        crop_width, crop_height = frame.width, frame.width / ratio
    left = (frame.width - crop_width) * anchor[0]
    top = (frame.height - crop_height) * anchor[1]
    box = (left, top, left + crop_width, top + crop_height)
    return frame.resize(tuple(size), Image.Resampling.LANCZOS, box=box), list(box)


def render(frame, lines, style, variant, path):
    width, height = variant['size']
    mode = variant['background']
    if mode == 'auto_landscape':
        mode = 'duplicate_side_by_side' if frame.width < frame.height else 'single'
    if mode == 'duplicate_side_by_side':
        panel, box = cover_fit(frame, (width // 2, height), variant['crop_anchor'])
        background = Image.new('RGB', (width, height))
        background.paste(panel, (0, 0))
        background.paste(panel, (width // 2, 0))
        crops = [{'source_xyxy': box, 'destination_xywh': [x, 0, width // 2, height]}
                 for x in (0, width // 2)]
    elif mode == 'single':
        background, box = cover_fit(frame, (width, height), variant['crop_anchor'])
        crops = [{'source_xyxy': box, 'destination_xywh': [0, 0, width, height]}]
    else:
        raise ValueError(f'Unknown background mode: {mode}')
    canvas = Image.blend(background, Image.new('RGB', background.size, 'black'),
                         style['black_overlay_opacity'])
    size, masks, gap, total_height = fit_title(lines, variant, style)
    y = round(height * style['title_center'][1] - total_height / 2)
    boxes = []
    for text, mask in zip(lines, masks):
        x = round(width * style['title_center'][0] - mask.width / 2)
        bounds = [x, y, x + mask.width, y + mask.height]
        if not (0 <= x < bounds[2] <= width and 0 <= y < bounds[3] <= height):
            raise ValueError('Clipped title')
        check_title_boxes([{'ink_box': bounds}], variant)
        canvas.paste(style['text_color'], tuple(bounds), mask)
        boxes.append({'text': text, 'ink_box': bounds})
        y += mask.height + gap
    safe = check_title_boxes(boxes, variant)
    ink_box = [min(b['ink_box'][0] for b in boxes), boxes[0]['ink_box'][1],
               max(b['ink_box'][2] for b in boxes), boxes[-1]['ink_box'][3]]
    canvas.save(path, icc_profile=(ASSETS / style['icc_file']).read_bytes())
    return {'ratio': variant['ratio'], 'size': [width, height], 'sha256': digest(path),
            'font_size_px': size, 'letter_spacing_px': size * style['letter_spacing_em'],
            'letter_spacing_em': style['letter_spacing_em'],
            'ink_line_gap_ratio': style['ink_line_gap_ratio'],
            'title_block_height_px': total_height,
            'title_max_width_px': max(m.width for m in masks),
            'max_title_width_ratio': variant['max_title_width_ratio'],
            'max_title_height_ratio': title_height_limit(lines, variant, style),
            'title_safe_box_px': safe,
            'title_ink_box_px': ink_box,
            'title_top_margin_px': ink_box[1],
            'title_bottom_margin_px': height - ink_box[3],
            'title_top_margin_ratio': ink_box[1] / height,
            'title_bottom_margin_ratio': (height - ink_box[3]) / height,
            'line_gap_px': gap, 'lines': boxes, 'background': mode,
            'background_crops': crops, 'black_overlay_opacity': style['black_overlay_opacity']}


def contact_sheet(items, path, columns=3, cell=(360, 480)):
    """items: pairs of readable file path and label; aspect ratios are preserved."""
    from PIL import ImageOps
    width, height = cell
    rows = math.ceil(len(items) / columns)
    sheet = Image.new('RGB', (columns * (width + 24) + 24, rows * (height + 66) + 24), '#efeeeb')
    draw = ImageDraw.Draw(sheet)
    for i, (file, label) in enumerate(items):
        x, y = 24 + (i % columns) * (width + 24), 24 + (i // columns) * (height + 66)
        with Image.open(file) as source:
            thumb = ImageOps.contain(source.convert('RGB'), cell, Image.Resampling.LANCZOS)
        sheet.paste(thumb, (x + (width - thumb.width) // 2, y + (height - thumb.height) // 2))
        draw.text((x, y + height + 10), label, font=font(22), fill='#252525')
    sheet.save(path, quality=93, subsampling=0, icc_profile=(ASSETS / 'sRGB.icc').read_bytes())


def platform_ui_preview(covers, path):
    """Temporary visual review only; never paste these overlays into final covers.

    covers maps ratio names to clean images. 9:16 is center-cropped to 3:4
    before adding the same screenshot-derived overlays used on the 3:4 cover.
    """
    card_size = (360, 480)
    sheet = Image.new('RGB', (792, 1162), '#efeeeb')
    draw = ImageDraw.Draw(sheet)
    draw.text((24, 14), '平台提示模拟 · 仅供验收，非平台截图', font=font(24), fill='#252525')
    for row, ratio in enumerate(('3x4', '9x16')):
        with Image.open(covers[ratio]) as source:
            source = source.convert('RGB')
            if ratio == '9x16':
                crop_height = source.width * 4 / 3
                top = (source.height - crop_height) / 2
                source = source.crop((0, round(top), source.width, round(top + crop_height)))
            card = source.resize(card_size, Image.Resampling.LANCZOS)
        for col, mode in enumerate(('play', 'like')):
            panel = card.convert('RGBA')
            overlay = Image.new('RGBA', card_size)
            ui = ImageDraw.Draw(overlay)
            # Envelope follows the observed notification and count positions.
            ui.rounded_rectangle((20, 16, 198, 67), radius=4, fill=(25, 25, 25, 190))
            ui.text((28, 20), '26个新点赞', font=font(27), fill='white')
            for y in range(408, 480):
                alpha = round((y - 408) / 71 * 135)
                ui.line((0, y, 359, y), fill=(0, 0, 0, alpha))
            if mode == 'play':
                ui.line([(25, 432), (25, 461), (48, 446), (25, 432)],
                        fill='white', width=3, joint='curve')
            else:
                points = [(36, 461), (23, 449), (21, 442), (24, 436), (30, 435),
                          (36, 441), (42, 435), (48, 436), (51, 442), (49, 449), (36, 461)]
                ui.line(points, fill='white', width=3, joint='curve')
            ui.text((68, 426), '2.7万', font=font(30), fill='white')
            panel = Image.alpha_composite(panel, overlay).convert('RGB')
            x, y = 24 + col * 384, 60 + row * 546
            sheet.paste(panel, (x, y))
            label = ('3:4 原图' if ratio == '3x4' else '9:16 中心裁为 3:4')
            label += ' · ' + ('播放量' if mode == 'play' else '点赞量')
            draw.text((x, y + 490), label, font=font(20), fill='#252525')
    sheet.save(path, quality=93, subsampling=0, icc_profile=(ASSETS / 'sRGB.icc').read_bytes())
