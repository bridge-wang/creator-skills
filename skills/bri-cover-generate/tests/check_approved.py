"""Opt-in real-video check against the approved 31 Dec C exports. No media is bundled."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ENTRY = Path(__file__).resolve().parents[1] / 'scripts' / 'cover.py'
APPROVED = {
    '封面-3x4.png': '9d626cd8e48ba1976556470162c7301e75729ed069b1f2fb10ea5ebe28720462',
    '封面-9x16.png': '28d9a8b1ac5da85fd9e37264596247a4272d3cd3d84ad79f4e1dff34fa670a9a',
    '封面-16x9.png': 'cb297a8af4c88ee640e4a6a2f9627f5c1a0fac5f7660fb5d9bb7b40539e1e007',
    '封面-4x3.png': '6f28ef83ba4f9a6409a5e635d44241b9d93e8a49c95d949246b7358539ff6eac',
    '总预览图.jpg': '3d7bd32eb3b0d0eb438d1857d9efeec3e85e0322ab3d1c101e9614860c90685c',
}


def check(video, root):
    def call(*args):
        out = subprocess.check_output([sys.executable, '-B', str(ENTRY), *args],
                                      env=dict(os.environ, TMPDIR=str(root)))
        return json.loads(out)

    dest = root / '12月31号-封面'
    task = call('--type', '知识型', 'prepare', '--samples', '3', '--title',
                '视频点赞过万·但0个咨询', '--video', str(video), '--out', str(dest))
    job = task['job']
    draft = call('candidates', '--job', job, '--times', '2.78', '36.28', '131.487', '--motif', '对话')
    chosen = draft['candidates'][2]
    if chosen['label'] != 'C' or chosen['render']['sha256'] != APPROVED['封面-3x4.png']:
        raise ValueError('Selected C preview differs from the approved cover')
    final = call('--type', '观点输出型', 'finalize', '--job', job, '--pick', 'C')
    if final['selected'] != 'C' or final['template'] != 'bridge-paper-b/1':
        raise ValueError('Wrong template or selection')
    call('deliver', '--job', job)
    if Path(job).parent.exists():
        raise ValueError('Job left temporary files')
    actual = {f.name: hashlib.sha256(f.read_bytes()).hexdigest() for f in dest.iterdir()}
    if actual != APPROVED:
        raise ValueError(f'Unexpected files or output changes: {actual}')
    print('PASS: knowledge → opinion, C preview, 4 covers + overview, job cleanup')


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--video', required=True, type=Path)
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='bridge-approved-') as folder:
        check(args.video.resolve(strict=True), Path(folder).resolve())
