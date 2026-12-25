"""Instance-label behavior using synthetic SVGs, with real rasterisation."""

import contextlib
import importlib.util
import io
from pathlib import Path
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import Sch2PNG as sch2png

FIXTURES = Path(__file__).with_name('fixtures')
SOURCE = FIXTURES / 'instance_labels.svg'
MANIFEST = FIXTURES / 'instance_labels.tsv'
HAS_RENDERER = all(importlib.util.find_spec(name) is not None
                   for name in ('resvg_py', 'PIL'))


class ManifestTests(unittest.TestCase):
    def test_metadata_roles_and_exact_values(self):
        self.assertEqual(sch2png.read_instance_labels(MANIFEST),
                         {'number': {'M0'}, 'name': {'nmos4'}})

    def test_malformed_records_report_value_error(self):
        malformed = (
            'unknown\tM0\n',
            'number M0\n',
            'number\t\n',
            '\tM0\n',
            'number\tM0\textra\n',
            'number\tM0\nI3\n',
        )
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'labels.tsv'
            for content in malformed:
                with self.subTest(content=content):
                    path.write_text(content, encoding='utf-8')
                    with self.assertRaises(ValueError):
                        sch2png.read_instance_labels(path)

    def test_enabled_options_require_metadata(self):
        for options in ({'show_instance_number': True},
                        {'show_instance_name': True}):
            with self.subTest(options=options):
                with self.assertRaisesRegex(ValueError, '--instance-labels'):
                    sch2png.clean(SOURCE, show_wl=False, **options)


@unittest.skipUnless(HAS_RENDERER, 'Install the rendering requirements first')
class LabelRenderingTests(unittest.TestCase):
    def test_all_toggle_combinations_render_and_keep_only_matching_labels(self):
        from PIL import Image, ImageChops

        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            for show_number in (False, True):
                for show_name in (False, True):
                    with self.subTest(number=show_number, name=show_name):
                        base = directory / f'labels-{show_number}-{show_name}'
                        svg_path = base.with_suffix('.svg')
                        png_path = base.with_suffix('.png')
                        with contextlib.redirect_stderr(io.StringIO()):
                            sch2png.main([
                                str(SOURCE), '--output', str(svg_path),
                                '--png', str(png_path), '--png-width', '360',
                                '--show-wl', 'false',
                                '--show-instance-number', str(show_number).lower(),
                                '--show-instance-name', str(show_name).lower(),
                                '--instance-labels', str(MANIFEST),
                            ])
                        root = ET.parse(svg_path).getroot()
                        elements = {element.get('id'): element for element in root.iter()
                                    if element.get('id')}
                        self.assertEqual('instance-number' in elements, show_number)
                        self.assertEqual('instance-name' in elements, show_name)
                        for removed in ('unmatched-number', 'unmatched-name',
                                        'multiplicity', 'unrelated-note'):
                            self.assertNotIn(removed, elements)
                        self.assertIn('pin-label', elements)
                        self.assertIn('wire-label', elements)
                        for identifier, visible, transform, text in (
                                ('instance-number', show_number, 'translate(12,8)', 'M0'),
                                ('instance-name', show_name, 'rotate(5 100 90)', 'nmos4')):
                            if visible:
                                element = elements[identifier]
                                self.assertEqual(element.get('transform'), transform)
                                self.assertEqual(''.join(element.itertext()), text)
                                self.assertEqual(len(element.findall(
                                    '{http://www.w3.org/2000/svg}tspan')), 2)
                        with Image.open(png_path) as image:
                            self.assertEqual(image.width, 360)
                            self.assertGreater(image.height, 0)
                            rgb = image.convert('RGB')
                            blank = Image.new('RGB', rgb.size, 'white')
                            self.assertIsNotNone(ImageChops.difference(rgb, blank).getbbox())

    def test_wl_and_both_instance_options_work_together(self):
        from PIL import Image

        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            root = ET.parse(SOURCE).getroot()
            for y, value in ((100, 'w=2u'), (120, 'l=0.5u')):
                text = ET.SubElement(root, '{http://www.w3.org/2000/svg}text',
                                     {'class': 'annotate_drawing', 'x': '280', 'y': str(y)})
                text.text = value
            source = directory / 'combined.svg'
            ET.ElementTree(root).write(source)
            output = directory / 'combined-cleaned.svg'
            png = directory / 'combined.png'
            with contextlib.redirect_stderr(io.StringIO()):
                sch2png.main([str(source), '--output', str(output), '--png', str(png),
                              '--png-width', '360', '--show-wl', 'true',
                              '--show-instance-number', 'true', '--show-instance-name', 'true',
                              '--instance-labels', str(MANIFEST)])
            cleaned = ET.parse(output).getroot()
            identities = {element.get('id') for element in cleaned.iter()}
            self.assertIn('instance-number', identities)
            self.assertIn('instance-name', identities)
            fractions = [element for element in cleaned.iter()
                         if element.get('class') == 'transistor_wl']
            self.assertEqual(len(fractions), 1)
            self.assertEqual((fractions[0].get('data-width'), fractions[0].get('data-length')),
                             ('2', '0.5'))
            with Image.open(png) as image:
                self.assertEqual(image.width, 360)

    def test_bad_manifest_cli_has_a_friendly_error(self):
        with tempfile.TemporaryDirectory() as temporary:
            directory = Path(temporary)
            manifest = directory / 'bad.tsv'
            manifest.write_text('number\tM0\textra\n', encoding='utf-8')
            output = directory / 'output.png'
            errors = io.StringIO()
            with contextlib.redirect_stderr(errors), self.assertRaises(SystemExit) as failure:
                sch2png.main([str(SOURCE), '--png', str(output),
                              '--show-wl', 'false', '--show-instance-number', 'true',
                              '--instance-labels', str(manifest)])
            self.assertEqual(failure.exception.code, 1)
            self.assertIn('Error:', errors.getvalue())
            self.assertNotIn('Traceback', errors.getvalue())
            self.assertFalse(output.exists())


if __name__ == '__main__':
    unittest.main()
