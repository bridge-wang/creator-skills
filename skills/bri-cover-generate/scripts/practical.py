"""Practical video covers: screen above presenter, one real frame, four layouts."""
import argparse
from datetime import datetime
import json
from pathlib import Path
import re
import shlex
import shutil
import subprocess
import tempfile

from PIL import Image
import cover_pipeline as p
from render import ASSETS, check_title_boxes, digest, platform_ui_preview

FONT = ASSETS / 'fonts/NotoSansSC-Variable.ttf'
FONT_HASH = 'a3041811a78c361b1de50f953c805e0244951c21c5bd412f7232ef0d899af0da'
LICENSE_HASH = '1c05c68c34f9708415aada51f17e1b0092d2cea709bf4a94cd38114f9e73d7d9'
LAYOUTS = json.loads((ASSETS / 'practical.json').read_text())


def build(target):
    if digest(FONT) != FONT_HASH or digest(FONT.with_name('NotoSansSC-OFL.txt')) != LICENSE_HASH:
        raise ValueError('Noto Sans SC font or OFL changed. No font fallback.')
    cc = shutil.which('clang++') or shutil.which('c++')
    if not cc or not shutil.which('pkg-config'):
        raise ValueError('Practical covers require C++17, pkg-config and FreeType')
    flags = p.run(['pkg-config', '--cflags', '--libs', 'freetype2'])
    p.run([cc, '-std=c++17', str(Path(__file__).with_name('practical_title.cpp')),
           '-o', str(target), *shlex.split(flags)])


def lines_of(title, literal=False):
    rows = [s.strip() for s in (title if literal else title.replace('·', '\n')).strip().splitlines()]
    if not 1 <= len(rows) <= 4 or not all(rows) or len(''.join(rows)) > 120:
        raise ValueError('Supply 1–4 nonempty title lines, at most 120 characters')
    return rows


def destination(video, supplied=None):
    now = datetime.now().astimezone()
    dest = (Path(supplied).expanduser().absolute() if supplied else
            Path(video).parent / f'{now.month}月{now.day}号-实操封面')
    if (dest.is_symlink() or
            not re.fullmatch(r'(?:[1-9]|1[0-2])月(?:[1-9]|[12][0-9]|3[01])号-实操封面', dest.name)):
        raise ValueError('Use a non-symlink M月D号-实操封面 directory')
    return dest.resolve()


def prepare(args):
    p.doctor()
    video = Path(args.video).expanduser().resolve(strict=True)
    info = p.probe(video)
    lines = lines_of(args.title, args.literal_middle_dot)
    out = destination(video, args.out)
    if out.exists() and not args.replace:
        raise ValueError('Destination exists. Only use --replace for an authorized revision.')
    if not 3 <= args.samples <= 60:
        raise ValueError('Sample count must be 3–60')
    times = [round(info['duration'] * (.03 + .94 * i / (args.samples - 1)), 3)
             for i in range(args.samples)]
    root = Path(tempfile.mkdtemp(prefix='bri-practical-')).resolve()
    job = dict(schema='bri-cover-generate/1', branch='practical', state='prepared',
               source_video=str(video), source_signature=p.signature(video), video=info,
               title_lines=lines, delivery_directory=str(out), replace_delivery=args.replace,
               owned={})
    try:
        result = p.sample(job, root, times)
    except BaseException:
        shutil.rmtree(root)
        raise
    return dict(result, job=str(root/'job.json'), branch='practical', title_lines=lines, video=info)


def row_slots(layout, count):
    # Approved three-line design: font size, optical center y, outside stroke.
    if count == 3:
        return layout['rows']
    top, _, height, _ = layout['band']
    step = height * .90 / count
    result = []
    for i in range(count):
        size = round(min(height * .52, step * (.84 if i == 0 else .76)))
        result.append([size, round(top + .046 * height + (i + .5) * step), round(.045 * size)])
    return result


def title_layer(exe, ratio, lines):
    width, height = p.DELIVERY_SIZES[ratio]
    layout = LAYOUTS[ratio]
    top, span, band, _ = layout['band']
    slots = row_slots(layout, len(lines))
    spec = [f'{width} {height}']
    for (size, y, stroke), line in zip(slots, lines):
        values = [span // 2, y, int(.90 * span), int(band * .97 / len(lines)),
                  size, stroke, len(line), *map(ord, line)]
        spec.append(' '.join(map(str, values)))
    proc = subprocess.run([str(exe), str(FONT)], input=('\n'.join(spec)+'\n').encode(),
                          capture_output=True)
    if proc.returncode or len(proc.stdout) != width * height * 4:
        raise ValueError('Title rendering failed: ' + proc.stderr.decode())
    records = []
    for line, data in zip(lines, proc.stderr.decode().splitlines(), strict=True):
        size, *box = map(int, data.split())
        if records and box[1] - records[-1]['ink_box'][3] < 3:
            raise ValueError('Title rows overlap')
        records.append(dict(text=line, font_size_px=size, ink_box=box))
    variant = dict(ratio=ratio, size=[width, height],
                   title_safe_box_ratio=[.045*span/width, (top+5)/height,
                                         .955*span/width, (top+band-5)/height])
    check_title_boxes(records, variant)
    return proc.stdout, records, variant


def frame_layout(raw, args):
    # Normalize the two panels independently. The intervening area is only
    # a blurred backing for the text. Keep the original pixels on the standard frame.
    with Image.open(raw) as frame:
        w, h = frame.size
        paper = '0x%02x%02x%02x' % frame.convert('RGB').getpixel((0, 0))
    split = args.split if args.split is not None else round(h * 2/3)
    bottom = args.demo_bottom if args.demo_bottom is not None else round(split * 746/1280)
    face = args.face_x if args.face_x is not None else round(w * 455/1080)
    if not (0 < bottom <= split < h and 0 <= face < w):
        raise ValueError('Check --demo-bottom, --split and --face-x in display pixels')
    prefix = 'format=rgb24,'
    if (w, h, bottom, split) != (1080, 1920, 746, 1280):
        # Fit demo fully. Fit presenter height and center the crop on the face.
        ph = h - split
        pw = round(w * 640 / ph)
        crop_x = min(max(0, round(face * pw/w) - 455), max(0, pw-1080))
        pad_x = max(0, (1080-pw)//2)
        prefix += (f'split=3[D][M][P];[D]crop={w}:{bottom}:0:0,'
                   f'scale=1080:746:force_original_aspect_ratio=decrease:flags=lanczos,'
                   f'pad=1080:746:(ow-iw)/2:(oh-ih)/2:{paper},setsar=1[demo];'
                   f'[M]crop={w}:{max(1,split-bottom)}:0:{min(bottom,split-1)},'
                   'scale=1080:534,setsar=1[back];'
                   f'[P]crop={w}:{ph}:0:{split},scale={pw}:640:flags=lanczos,'
                   f'crop={min(pw,1080)}:640:{crop_x}:0,pad=1080:640:{pad_x}:0:{paper},'
                   'setsar=1[person];[demo][back][person]vstack=inputs=3,')
        face = round(face * pw/w) - crop_x + pad_x
    return prefix, dict(wide_x=max(0, min(582, face-249)), card_x=max(0, min(370, face-356)),
                        paper=paper)


def compose(raw, path, ratio, exe, lines, framing):
    prefix, anchors = framing
    layout = LAYOUTS[ratio]
    top, span, band, opacity = layout['band']
    w, h = p.DELIVERY_SIZES[ratio]
    graph = (f'[0:v]{prefix}' + layout['filter'].format(**anchors) +
             f',drawbox=y={top}:w={span}:h={band}:c=black@{opacity}:t=fill[base];'
             '[base][1:v]overlay=format=rgb,format=rgb24')
    layer, boxes, variant = title_layer(exe, ratio, lines)
    result = subprocess.run(['ffmpeg', '-v', 'error', '-n', '-i', str(raw), '-f', 'rawvideo',
                             '-pixel_format', 'rgba', '-video_size', f'{w}x{h}', '-i', 'pipe:0',
                             '-filter_complex', graph, '-frames:v', '1', str(path)],
                            input=layer, capture_output=True)
    if result.returncode:
        raise ValueError(result.stderr.decode()[-2000:])
    return variant, dict(ratio=ratio, lines=boxes, sha256=digest(path))

def overview(files, path):
    cmd = ['ffmpeg', '-v', 'error', '-n']
    for ratio in ('9x16', '3x4', '16x9', '4x3'):
        cmd += ['-i', str(files[ratio])]
    graph = ('[0:v]scale=486:864:flags=lanczos,setsar=1[a];'
             '[1:v]scale=648:864:flags=lanczos,setsar=1[b];'
             '[2:v]scale=596:336:flags=lanczos,setsar=1[c];'
             '[3:v]scale=596:448:flags=lanczos,setsar=1[d];'
             '[a][b][c][d]xstack=inputs=4:layout=0_0|506_0|1174_30|1174_386:fill=0xe3e6eb,pad=1830:924:30:30:0xe3e6eb,format=yuvj444p')
    p.run(cmd + ['-filter_complex', graph, '-q:v', '2', '-frames:v', '1', str(path)])


def render(root, job, args):
    lines = (job['title_lines'] if args.title is None
             else lines_of(args.title, args.literal_middle_dot))
    seconds = args.time if args.time is not None else job.get('timestamp')
    if seconds is None:
        raise ValueError('Inspect the contact sheet and provide --time in seconds')
    p.check_times([seconds], job['video']['duration'])
    for key in ('split', 'demo_bottom', 'face_x'):
        if getattr(args, key) is None:
            setattr(args, key, job.get('framing', {}).get(key))
    directory = p.new_revision(root, 'practical')
    manifest = dict(branch='practical', timestamp=seconds, title_lines=lines,
                    variants=[], covers=[], font_sha256=FONT_HASH)
    files = {}
    try:
        raw = directory/'raw.png'
        if args.time is None and job.get('raw'):
            prev = p.safe_path(root, job['raw'])
            if digest(prev) != job['owned'][job['raw']]['sha256']:
                raise ValueError('Selected frame changed')
            shutil.copyfile(prev, raw)
        else:
            p.extract(p.source(job), seconds, raw)
        framing = frame_layout(raw, args)
        with tempfile.TemporaryDirectory(prefix='bri-type-') as tmp:
            exe = Path(tmp)/'typeset'
            build(exe)
            for ratio in LAYOUTS:
                path = directory/f'封面-{ratio}.png'
                variant, record = compose(raw, path, ratio, exe, lines, framing)
                files[ratio] = path
                record['file'] = str(path.relative_to(root))
                manifest['variants'].append(variant)
                manifest['covers'].append(record)
        sheet, ui = directory/'总预览图.jpg', directory/'平台遮挡验收.jpg'
        overview(files, sheet)
        platform_ui_preview(files, ui)
        meta = directory/'manifest.json'
        p.write_json(meta, manifest)
    except BaseException:
        shutil.rmtree(directory)
        raise
    for path in files.values():
        p.track(job, root, path, 'final')
    job.update(state='finalized', timestamp=seconds, title_lines=lines,
               framing=dict(split=args.split, demo_bottom=args.demo_bottom, face_x=args.face_x),
               raw=p.track(job, root, raw, 'raw'), final_overview=p.track(job, root, sheet, 'final'),
               final_ui_preview=p.track(job, root, ui, 'evidence'),
               final_manifest=p.track(job, root, meta, 'evidence'))
    p.save_job(root, job)
    return dict(job=str(root/'job.json'), overview=str(sheet), ui_preview=str(ui),
                title_lines=lines, timestamp=seconds, covers=manifest['covers'])


def main(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    commands = parser.add_subparsers(dest='command', required=True)
    commands.add_parser('doctor')
    prep = commands.add_parser('prepare')
    prep.add_argument('--video', required=True)
    prep.add_argument('--title', required=True)
    prep.add_argument('--out')
    prep.add_argument('--samples', type=int, default=24)
    prep.add_argument('--replace', action='store_true')
    prep.add_argument('--literal-middle-dot', action='store_true')
    sample = commands.add_parser('sample')
    sample.add_argument('--times', type=float, nargs='+', required=True)
    frame = commands.add_parser('render')
    frame.add_argument('--time', type=float)
    frame.add_argument('--title')
    frame.add_argument('--literal-middle-dot', action='store_true')
    for arg in ('split', 'demo-bottom', 'face-x'):
        frame.add_argument('--' + arg, type=int, help='Pixel coordinate on the displayed source frame')
    delivery = commands.add_parser('deliver')
    delivery.add_argument('--out')
    delivery.add_argument('--replace', action='store_true')
    delivery.add_argument('--dry-run', action='store_true')
    for sub in (frame, sample, delivery, commands.add_parser('status')):
        sub.add_argument('--job', required=True)
    args = parser.parse_args(argv)
    if args.command == 'doctor':
        report = p.doctor()
        with tempfile.TemporaryDirectory() as tmp:
            exe = Path(tmp)/'typeset'
            build(exe)
            title_layer(exe, '9x16', ['Aa', '文件', '测试？'])
        p.emit(dict(report, branch='practical', freetype='verified', weight=900))
        return
    if args.command == 'prepare':
        p.emit(prepare(args))
        return
    root, job = p.load_job(args.job)
    if job.get('branch') != 'practical':
        raise ValueError('Not a practical cover job')
    if args.command == 'render':
        p.emit(render(root, job, args))
    elif args.command == 'sample':
        p.emit(p.sample(job, root, args.times))
    elif args.command == 'deliver':
        p.emit(p.deliver(args, resolve_delivery=destination))
    else:
        p.emit(job)
