"""Opinion / knowledge covers use the creator project's approved torn-paper renderer."""
from functools import lru_cache
import importlib.util
import json
from pathlib import Path
import re
import shutil
import tempfile

from PIL import Image
from render import check_title_boxes, contact_sheet, digest, platform_ui_preview, verify_assets

TEMPLATE = 'bridge-paper-b/1'

def locate_assets(entry):
    # Follow the active skill symlink. Repository moves may change its depth.
    for parent in entry.resolve().parents:
        assets = parent / '视频制作' / '封面' / '资产'
        if assets.is_dir():
            return assets
    return None


# Code is always loaded from the installed skill, never from a parent folder.
ASSET_DIR = Path(__file__).resolve().parents[1] / 'assets' / 'paper'
PROJECT_ASSETS = locate_assets(Path(__file__))
DEFAULT_OUTPUT = PROJECT_ASSETS.parent / '成品' if PROJECT_ASSETS else None


@lru_cache(maxsize=1)
def renderer():
    """One source of layout and artwork. Never substitute the old dark renderer."""
    path = ASSET_DIR / '生成封面.py'
    if not path.is_file() or not (ASSET_DIR / 'portrait.swift').is_file():
        raise ValueError(f'缺少 B 版生成器或人像分割脚本，请检查 {ASSET_DIR}')
    spec = importlib.util.spec_from_file_location('bridge_paper', path)
    module = importlib.util.module_from_spec(spec)
    try:
        spec.loader.exec_module(module)
    except ImportError as exc:
        raise ValueError(f'B 版依赖加载失败，请检查 NumPy 和 Pillow。{exc}') from exc
    if (module.PAPER, module.INK, module.RED) != ('#F8F8F3', '#121113', '#FC3324'):
        raise ValueError('项目模板配色与已确认的 B 版不一致，请先检查。')
    return module


def doctor():
    import cover_pipeline as p
    report = p.doctor()
    g = renderer()
    if not shutil.which('swift'):
        raise ValueError('B 版抠图需要本机 Swift 与 Apple Vision。')
    return dict(report, branch='opinion', template=TEMPLATE, generator=str(g.__file__))


def title_lines(raw, supplied=None):
    g = renderer()
    text = g.cover_text(raw.replace('·', '\n'))
    if supplied is not None:
        if not isinstance(supplied, list) or not all(isinstance(s, str) for s in supplied):
            raise ValueError('请提供标题行数组。')
        adjusted = g.cover_text('\n'.join(supplied))
        # A new line may replace a word space, but may not silently join English words.
        pattern = ' ?'.join(re.escape(s) for s in adjusted.splitlines())
        if not any(re.fullmatch(pattern, sep.join(text.splitlines())) for sep in ('', ' ')):
            raise ValueError('换行必须保留原文字词。')
        text = adjusted
    lines = text.splitlines()
    if not 1 <= len(lines) <= 3 or len(''.join(lines)) > 120:
        raise ValueError('请将观点型标题排成一至三行。')
    verify_assets(g.STYLE, lines)
    g.title_layout(text)
    return lines


def require_current(job):
    if job.get('branch') != 'opinion' or job.get('template') != TEMPLATE:
        raise ValueError('该任务未使用当前撕纸模板。请用原时间点和标题重新生成候选，禁止直接交付旧图。')


def inspect_cover(path, ratio):
    """Measure actual black ink on the paper panel and ensure the red underline exists."""
    import numpy as np
    g = renderer()
    w, h = g.SIZES[ratio]
    variant = dict(ratio=ratio, size=[w, h], title_safe_box_ratio=[.08, .18, .92, .82])
    if ratio == '9x16':
        variant['title_safe_box_ratio'] = [.08, .18, .92, 1508 / h]
    x = {'16x9': 864, '4x3': 680}.get(ratio, 0)
    y = 1150 if not x else 0
    with Image.open(path) as image:
        if image.size != (w, h) or not image.info.get('icc_profile'):
            raise ValueError('封面尺寸或色彩配置错误。')
        panel = np.asarray(image.convert('RGB').crop((x, y, w, h)))
    paper = np.all(panel > 200, axis=2)
    red = (panel[:,:,0] > 200) & (panel[:,:,1] < 110) & (panel[:,:,2] < 100)
    dark = np.all(panel < 110, axis=2)
    if paper.mean() < .55 or red.mean() < .002 or dark.mean() < .002:
        raise ValueError('未检测到 B 版米白纸面、黑色标题和红笔触。')
    ys, xs = np.nonzero(dark)
    if np.nonzero(red)[0].min() <= ys.max():
        raise ValueError('红笔触应在标题下方。')
    box = [int(xs.min())+x, int(ys.min())+y, int(xs.max())+1+x, int(ys.max())+1+y]
    bounds = [{'ink_box': box}]
    check_title_boxes(bounds, variant)
    return variant, dict(ratio=ratio, size=[w, h], lines=bounds, sha256=digest(path))


def candidates(args):
    import cover_pipeline as p
    root, job = p.load_job(args.job)
    if job.get('branch', 'opinion') != 'opinion':
        raise ValueError('请选择相符的任务类型。')
    p.check_times(args.times, job['video']['duration'])
    if len(args.times) != 3:
        raise ValueError('Exactly three candidate times are required')
    g = renderer()
    raw_title = args.title if args.title is not None else job['raw_title']
    supplied = json.loads(args.lines_json) if args.lines_json else None
    if not args.lines_json and args.title is None and job.get('template') == TEMPLATE:
        supplied = job['title_lines']
    lines = title_lines(raw_title, supplied)
    text = '\n'.join(lines)
    column = args.title_4x3
    if column is None and args.title is None:
        column = job.get('column_title')
    if column is not None:
        column = g.cover_text(column.replace('·', '\n'))
        verify_assets(g.STYLE, column.splitlines())
    g.column_masks(text, column)
    kind = args.motif or job.get('motif') or '对话'
    if kind not in (*g.SYMBOLS, '爱心', '奖杯'):
        kind = str(Path(kind).expanduser().resolve(strict=True))
        g.custom_symbol(Path(kind))
    width, height = job['video']['display_size']
    crop = args.crop or [0, 0, width, height]
    x, y, cw, ch = crop
    if min(x, y) < 0 or min(cw, ch) <= 0 or x + cw > width or y + ch > height or any(v % 2 for v in crop):
        raise ValueError('Crop must be an even, positive rectangle inside the display frame')
    video = p.source(job)
    directory = p.new_revision(root, 'candidates')
    records, items = [], []
    try:
        with tempfile.TemporaryDirectory(prefix='bri-vision-') as cache:
            for label, time in zip('ABC', args.times):
                raw = directory / f'{label}-{time:.3f}s-raw.png'
                alpha = directory / f'{label}-mask.png'
                path = directory / f'{label}-3x4.png'
                p.extract(video, time, raw, crop=args.crop)
                face = json.loads(p.run(['swift', '-module-cache-path', cache,
                                         str(ASSET_DIR/'portrait.swift'), str(raw), str(alpha)]))
                with Image.open(raw) as frame, Image.open(alpha) as mask:
                    g.save(g.compose(frame, mask, face, kind, text), path)
                _, meta = inspect_cover(path, '3x4')
                records.append(dict(label=label, timestamp=time, crop_xywh=crop,
                                    raw=p.track(job, root, raw, 'raw'), face=face,
                                    mask=p.track(job, root, alpha, 'mask'),
                                    preview=p.track(job, root, path, 'draft'), render=meta))
                items.append((path, f'{label}  {time:.3f}s'))
        sheet = directory / '候选总览.jpg'
        contact_sheet(items, sheet)
        p.track(job, root, sheet, 'evidence')
    except BaseException:
        shutil.rmtree(directory)
        raise
    job.pop('style', None)
    job.update(branch='opinion', template=TEMPLATE, candidates=records, state='candidates_ready',
               selected=None, raw_title=raw_title, title_lines=lines, column_title=column, motif=kind)
    p.save_job(root, job)
    return dict(state=job['state'], job=str(root/'job.json'), overview=str(sheet), candidates=records,
                branch='opinion', template=TEMPLATE, title_lines=lines, motif=kind,
                next='Show candidates and wait for the user to choose A, B, or C.')


def finalize(args):
    import cover_pipeline as p
    root, job = p.load_job(args.job)
    require_current(job)
    if job['state'] not in ('candidates_ready', 'finalized'):
        raise ValueError('请先生成候选。')
    record = next((r for r in job['candidates'] if r['label'] == args.pick.upper()), None)
    if not record:
        raise ValueError('请选择本批次的 A、B 或 C。')
    for key in ('raw', 'mask', 'preview'):
        rel = record[key]
        if digest(p.safe_path(root, rel)) != job['owned'][rel]['sha256']:
            raise ValueError('候选素材已变更，请重新生成候选。')
    g = renderer()
    directory = p.new_revision(root, 'final')
    output = directory/'images'
    manifest = dict(branch='opinion', template=TEMPLATE, source_frame=record, motif=job['motif'],
                    title_lines=job['title_lines'], column_title=job.get('column_title'),
                    variants=[], covers=[])
    try:
        with Image.open(root/record['raw']) as frame, Image.open(root/record['mask']) as mask:
            g.package(frame, mask, record['face'], job['motif'], '\n'.join(job['title_lines']),
                      output, proof=root/record['preview'], column_title=job.get('column_title'))
        files = {}
        for ratio in p.DELIVERY_SIZES:
            path = output / f'封面-{ratio}.png'
            variant, meta = inspect_cover(path, ratio)
            meta['file'] = p.track(job, root, path, 'final')
            manifest['variants'].append(variant)
            manifest['covers'].append(meta)
            files[ratio] = path
        sheet, ui = output/'总预览图.jpg', directory/'平台遮挡验收.jpg'
        platform_ui_preview(files, ui)
        path = directory/'manifest.json'
        p.write_json(path, manifest)
        job.update(state='finalized', selected=record['label'],
                   final_manifest=p.track(job, root, path, 'evidence'),
                   final_overview=p.track(job, root, sheet, 'final'),
                   final_ui_preview=p.track(job, root, ui, 'evidence'))
    except BaseException:
        shutil.rmtree(directory)
        raise
    p.save_job(root, job)
    return dict(state=job['state'], branch='opinion', template=TEMPLATE, selected=job['selected'],
                review_directory=str(directory), overview=str(sheet), ui_preview=str(ui),
                covers=manifest['covers'])
