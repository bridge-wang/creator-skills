"""Routing and offline visual regressions, independent of Apple Vision and user video."""
import json
from pathlib import Path
import subprocess
import sys
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from PIL import Image, ImageDraw

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'scripts'))
import cover
import cover_pipeline as p
import opinion
import practical
from render import digest


class OpinionTests(unittest.TestCase):
    def test_exactly_two_types_and_one_choice(self):
        self.assertEqual(set(cover.TYPES.values()), {'opinion', 'practical'})
        options = cover.CHOICE['questions'][0]['options']
        self.assertEqual(len(options), 2)
        self.assertIn('知识型', options[0])
        self.assertIn('观点输出型', options[0])
        self.assertIn('实操型', options[1])
        for name in ('知识型', '知识输出型', '观点型', '观点输出型', '纯口播', 'opinion'):
            self.assertEqual(cover.resolve(name, None), 'opinion')
        for args in (['--type', 'legacy'], ['--type', '知识型', '--type', '实操型']):
            result = subprocess.run([sys.executable, str(ROOT/'scripts/cover.py'), *args, 'doctor'],
                                    capture_output=True)
            self.assertNotEqual(result.returncode, 0)

    def test_documents_match_router(self):
        doc = (ROOT/'SKILL.md').read_text()
        self.assertIn('知识型就是观点输出型', doc)
        self.assertIn('bridge-paper-b/1', doc)
        self.assertIn('生成封面.py', doc)
        self.assertNotIn('白色宋体', doc)
        for label in cover.CHOICE['questions'][0]['options']:
            self.assertIn(label, doc)

    def test_knowledge_title_and_practical_punctuation(self):
        self.assertEqual(opinion.title_lines('视频点赞过万·但0个咨询！'), ['视频点赞过万', '但0个咨询'])
        self.assertEqual(practical.lines_of('总找不到？'), ['总找不到？'])
        with self.assertRaises(ValueError):
            opinion.title_lines('视频点赞过万·但0个咨询', ['视频点赞过万','但没人咨询'])
        with self.assertRaises(ValueError):
            opinion.title_lines('？！')
        with self.assertRaises(ValueError):
            opinion.title_lines('一·二·三·四')

    def test_symlink_and_repository_depth(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            assets = root/'视频制作/封面/资产'
            assets.mkdir(parents=True)
            for name in ('Tools', 'tools/creator-skills/skills'):
                folder = root/name/'bri-cover-generate/scripts'
                folder.mkdir(parents=True, exist_ok=True)
                link = root/'active'
                link.symlink_to(folder.parent, target_is_directory=True)
                self.assertEqual(opinion.locate_assets(link/'scripts/opinion.py'), assets)
                link.unlink()

    def test_missing_renderer_never_falls_back(self):
        opinion.renderer.cache_clear()
        self.addCleanup(opinion.renderer.cache_clear)
        with tempfile.TemporaryDirectory() as tmp, patch.object(opinion, 'ASSET_DIR', Path(tmp)):
            with self.assertRaisesRegex(ValueError, 'B 版生成器'):
                opinion.renderer()

    def test_old_job_cannot_finalize_or_deliver(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp).resolve()
            job = dict(schema='bri-cover-generate/1', state='finalized',
                       source_video=str(root.parent/'video.mp4'),
                       delivery_directory=str(root.parent/'12月31号-封面'),
                       style={'black_overlay_opacity': .65}, final_manifest='manifest.json', owned={})
            manifest = dict(variants=[dict(ratio=r, size=s) for r,s in p.DELIVERY_SIZES.items()],
                            covers=[dict(ratio=r, lines=[dict(ink_box=[250,550,640,680])])
                                    for r in p.DELIVERY_SIZES])
            p.write_json(root/'manifest.json', manifest)
            p.track(job, root, root/'manifest.json', 'evidence')
            p.save_job(root, job)
            args = SimpleNamespace(job=root/'job.json', out=None, pick='A', dry_run=True, replace=False)
            for action in (opinion.finalize, p.deliver):
                with self.assertRaisesRegex(ValueError, '撕纸模板'):
                    action(args)

    def test_dark_cover_is_rejected(self):
        g = opinion.renderer()
        with tempfile.TemporaryDirectory() as tmp:
            file = Path(tmp)/'wrong.png'
            img = Image.new('RGB', (1440,1920), '#252525')
            ImageDraw.Draw(img).rectangle((210,760,1230,950), fill='white')
            g.save(img, file)
            with self.assertRaisesRegex(ValueError, '米白'):
                opinion.inspect_cover(file, '3x4')

    def test_preview_and_four_layouts_without_video(self):
        # Only extraction and system segmentation are stubbed. Exercise the real
        # project renderer, preview proof, platform guards, delivery and cleanup.
        with tempfile.TemporaryDirectory() as tmp:
            parent = Path(tmp).resolve()
            root = parent / 'work'
            root.mkdir()
            video = parent/'source.mp4'
            video.touch()
            dest = parent/'12月31号-封面'
            job = dict(schema='bri-cover-generate/1', video=dict(duration=6,display_size=[720,960]),
                       source_video=str(video), source_signature=p.signature(video), owned={},
                       raw_title='视频点赞过万·但0个咨询', delivery_directory=str(dest))
            p.save_job(root, job)
            def frame(video, t, path, crop):
                Image.new('RGB',(720,960),(192+int(t),149,133)).save(path)
            def vision(cmd):
                self.assertEqual(cmd[0], 'swift')
                alpha = Image.new('L', (720,960))
                draw = ImageDraw.Draw(alpha)
                draw.ellipse((170,70,550,570), fill=255)
                draw.rectangle((70,500,650,959), fill=255)
                alpha.save(cmd[-1])
                return json.dumps([.28,.22,.44,.36])
            args = SimpleNamespace(job=root/'job.json', times=[1,2,3], lines_json=None, title=None,
                                   title_4x3='视频点赞·过万·但0个咨询', crop=None, motif='对话',
                                   pick='C', out=None, replace=False, dry_run=False)
            with patch.object(p,'extract',frame), patch.object(p,'run',vision):
                preview = opinion.candidates(args)
            self.assertEqual(preview['template'], 'bridge-paper-b/1')
            self.assertFalse(dest.exists())
            self.assertEqual(cover.resolve('知识型', args.job), 'opinion')
            ref = preview['candidates'][2]['render']['sha256']
            final = opinion.finalize(args)
            self.assertEqual(final['selected'], 'C')
            self.assertEqual(len(final['covers']), 4)
            p.deliver(args)
            self.assertFalse(root.exists())
            self.assertEqual({f.name for f in dest.iterdir()}, p.DELIVERY_NAMES)
            self.assertEqual(digest(dest/'封面-3x4.png'), ref)
            for ratio in p.DELIVERY_SIZES:
                with Image.open(dest/f'封面-{ratio}.png') as im:
                    self.assertEqual(im.size,p.DELIVERY_SIZES[ratio])
                    self.assertGreater(min(im.getpixel((im.width-12,im.height-12))), 210)
                    # Bright red at the approval reference's brush height.
                    y = {'3x4':1717, '9x16':1668}.get(ratio)
                    if y:
                        r,g,b = im.crop((0,y,im.width,y+54)).getpixel((im.width//2,20))
                        self.assertGreater(r,190)
                        self.assertLess(g,130)
