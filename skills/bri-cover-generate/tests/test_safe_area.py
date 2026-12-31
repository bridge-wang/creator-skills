"""Regression tests for actual title ink and screenshot-derived UI reserves."""
import copy
import json
from pathlib import Path
import sys
import tempfile
import unittest
from types import SimpleNamespace

from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / 'scripts'))
from render import (check_title_boxes, digest, fit_title, load_style, platform_ui_preview,
                    render, title_safe_box)
from cover_pipeline import deliver


class SafeAreaTests(unittest.TestCase):
    def setUp(self):
        self.style = load_style()
        self.lines = ['AI', '模型', '强度', '怎么选']

    def test_actual_pixels_for_one_to_four_lines_and_all_ratios(self):
        titles = [['AI'], ['模型强度', '怎么选'], ['AI模型', '强度', '怎么选'], self.lines]
        with tempfile.TemporaryDirectory() as temp:
            for lines in titles:
                for variant in self.style['variants']:
                    with self.subTest(lines=lines, ratio=variant['ratio']):
                        path = Path(temp) / 'cover.png'
                        meta = render(Image.new('RGB', (180, 240)), lines, self.style, variant, path)
                        with Image.open(path) as image:
                            # A black frame leaves only rendered title pixels in this box.
                            actual = image.convert('L').getbbox()
                        self.assertEqual(list(actual), meta['title_ink_box_px'])
                        check_title_boxes([{'ink_box': actual}], variant)
                        if variant['ratio'] == '9x16':
                            crop_height = variant['size'][0] * 4 / 3
                            crop_top = (variant['size'][1] - crop_height) / 2
                            self.assertGreaterEqual((actual[1] - crop_top) / crop_height, 0.18)
                            self.assertGreaterEqual((crop_top + crop_height - actual[3]) / crop_height, 0.18)

    def test_height_override_cannot_bypass_safe_box(self):
        variant = copy.deepcopy(self.style['variants'][0])
        variant['max_title_height_ratio'] = 0.99
        _, _, _, height = fit_title(self.lines, variant, self.style)
        safe = title_safe_box(variant)
        self.assertLessEqual(height, safe[3] - safe[1])

    def test_oversized_pinned_font_is_rejected(self):
        variant = copy.deepcopy(self.style['variants'][0])
        variant.update(font_size_px=310, max_title_height_ratio=0.99)
        with self.assertRaisesRegex(ValueError, 'UI safe box'):
            fit_title(self.lines, variant, self.style)

    def test_old_snapshot_inherits_current_safety(self):
        old = copy.deepcopy(self.style)
        old['schema_version'] = 2
        old['max_title_height_ratio_by_line_count']['4'] = 0.82
        for variant in old['variants']:
            del variant['title_safe_box_ratio']
            _, _, _, height = fit_title(self.lines, variant, old)
            safe = title_safe_box(variant)
            self.assertLessEqual(height, safe[3] - safe[1])

    def test_invalid_center_is_rejected(self):
        self.style['title_center'] = [0.5, 0.1]
        with self.assertRaisesRegex(ValueError, 'center'):
            fit_title(self.lines, self.style['variants'][0], self.style)

    def test_delivery_blocks_unsafe_legacy_manifest(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp)
            variants = copy.deepcopy(self.style['variants'])
            for variant in variants:
                del variant['title_safe_box_ratio']
            manifest = {'variants': variants, 'covers': [
                {'ratio': variant['ratio'], 'lines': [{'ink_box': [200, 20, 400, 100]}]}
                for variant in variants]}
            path = root / 'manifest.json'
            path.write_text(json.dumps(manifest))
            job = {'schema': 'bri-cover-generate/1', 'state': 'finalized',
                   'source_video': str(root.parent / 'source-outside-job.mp4'),
                   'delivery_directory': str(root.parent / '10月19号-封面'),
                   'final_manifest': 'manifest.json',
                   'owned': {'manifest.json': {'sha256': digest(path)}}}
            (root / 'job.json').write_text(json.dumps(job))
            args = SimpleNamespace(job=str(root / 'job.json'), out=None, replace=False, dry_run=True)
            with self.assertRaisesRegex(ValueError, 'platform UI reserve'):
                deliver(args)

    def test_ui_preview_does_not_modify_clean_covers(self):
        with tempfile.TemporaryDirectory() as temp:
            paths = {}
            for ratio, size in [('3x4', (1440, 1920)), ('9x16', (1080, 1920))]:
                paths[ratio] = Path(temp) / f'{ratio}.png'
                Image.new('RGB', size, '#333333').save(paths[ratio])
            before = {ratio: digest(path) for ratio, path in paths.items()}
            preview = Path(temp) / 'ui.jpg'
            platform_ui_preview(paths, preview)
            self.assertTrue(preview.is_file())
            self.assertEqual(before, {ratio: digest(path) for ratio, path in paths.items()})


if __name__ == '__main__':
    unittest.main()
