"""Offline checks for branch selection, font quality and the approved four layouts."""
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace

from PIL import Image

SCRIPTS = Path(__file__).resolve().parents[1] / 'scripts'
sys.path.insert(0, str(SCRIPTS))
import cover
import practical as pr


class BranchTests(unittest.TestCase):
    def test_unspecified_stops_before_opening_input(self):
        data = json.loads(subprocess.check_output(
            [sys.executable, str(SCRIPTS/'cover.py'), 'prepare', '--video', 'absent.mp4']))
        self.assertEqual(data['state'], 'needs_choice')
        self.assertEqual(len(data['questions']), 1)
        self.assertEqual(len(data['questions'][0]['options']), 2)

    def test_explicit_and_resume(self):
        self.assertEqual(cover.resolve('实操型', None), 'practical')
        self.assertEqual(cover.resolve('观点输出型', None), 'opinion')
        with tempfile.TemporaryDirectory() as temp:
            path = Path(temp)/'job.json'
            job = {'schema':'bri-cover-generate/1'}
            path.write_text(json.dumps(job))
            self.assertEqual(cover.resolve(None, path), 'opinion')
            job['branch'] = 'practical'
            path.write_text(json.dumps(job))
            self.assertEqual(cover.resolve(None, path), 'practical')
            with self.assertRaises(ValueError):
                cover.resolve('观点输出型', path)

    def test_title_and_folder(self):
        self.assertEqual(pr.lines_of('a·b\n总找不到？'), ['a','b','总找不到？'])
        self.assertEqual(pr.lines_of('a·b|c', literal=True), ['a·b|c'])
        with self.assertRaises(ValueError):
            pr.destination('input.mp4', '12月29号-封面')
        with self.assertRaises(ValueError):
            pr.lines_of('a\n\nb')


class PracticalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.exe = Path(cls.temp.name)/'type'
        pr.build(cls.exe)

    def test_reference_sizes_and_adaptation(self):
        sizes = {'9x16':[198,165,170], '3x4':[210,170,173],
                 '16x9':[169,140,143], '4x3':[158,131,132]}
        for ratio, expected in sizes.items():
            rows = ['Codex', '生成的文件', '总找不到？']
            layer, boxes, variant = pr.title_layer(self.exe, ratio, rows)
            self.assertEqual([b['font_size_px'] for b in boxes], expected)
            self.assertEqual([b['text'] for b in boxes], rows)
            image = Image.frombytes('RGBA', tuple(variant['size']), layer)
            for i, row in enumerate(boxes):
                colors = image.crop(row['ink_box']).getcolors(100000)
                self.assertIn((255,229,27,255) if not i else (255,255,255,255),
                              {c for _, c in colors})
            for title in (['测试'], ['标题比较长要按宽度缩小', '保留问号？'],
                          ['AI', '改文件', '原文在哪', '怎么找？']):
                _, fit, _ = pr.title_layer(self.exe, ratio, title)
                self.assertEqual(len(title), len(fit))
                if len(title) == 2:
                    self.assertLess(fit[0]['font_size_px'], expected[0])

    def test_frame_normalization_and_invalid_coordinates(self):
        raw = Path(self.temp.name)/'sample.png'
        Image.new('RGB', (720,1280), '#404040').save(raw)
        args = SimpleNamespace(split=850, demo_bottom=500, face_x=330)
        framing = pr.frame_layout(raw, args)
        for ratio, size in pr.p.DELIVERY_SIZES.items():
            path = raw.with_name(ratio+'.png')
            pr.compose(raw, path, ratio, self.exe, ['AI', '实操'], framing)
            with Image.open(path) as im:
                self.assertEqual(im.size, size)
        args.demo_bottom = 1000
        with self.assertRaises(ValueError):
            pr.frame_layout(raw, args)


if __name__ == '__main__':
    unittest.main()
