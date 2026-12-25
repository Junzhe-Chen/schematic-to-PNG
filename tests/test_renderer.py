"""Synthetic SVG regression tests; no proprietary circuit data is included."""
import contextlib
import importlib.util
import io
from pathlib import Path
import tempfile
import unittest
from unittest import mock
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('sch2png_renderer_test', ROOT / 'Sch2PNG.py')
renderer = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(renderer)
FIXTURES = Path(__file__).parent / 'fixtures'
HAS_RENDERER = (importlib.util.find_spec('PIL') is not None and
                importlib.util.find_spec('resvg_py') is not None)


def schematic(content, box='0 0 500 500'):
    return ET.fromstring(f'<svg xmlns="{renderer.SVG}" viewBox="{box}">{content}</svg>')


def pair(width='1u', length='0.5u', x=10, transform=''):
    return (f'<text class="annotate_drawing" x="{x}" y="20" transform="{transform}">w={width}</text>'
            f'<text class="annotate_drawing" x="{x}" y="40" transform="{transform}">l={length}</text>')


class LabelTests(unittest.TestCase):
    def test_element_translation_survives(self):
        original = renderer.transistor_labels(schematic(pair()))[0]
        moved = renderer.transistor_labels(schematic(pair(transform='translate(100,200)')))[0]
        before = renderer.parse_transform(original.get('transform'))
        after = renderer.parse_transform(moved.get('transform'))
        self.assertAlmostEqual(after[4] - before[4], 100)
        self.assertAlmostEqual(after[5] - before[5], 200)

    def test_nested_transform_keeps_fraction_position_but_not_rotation(self):
        root = ET.parse(FIXTURES / 'transformed.svg').getroot()
        label = renderer.transistor_labels(root)[0]
        matrix = renderer.parse_transform(label.get('transform'))
        self.assertAlmostEqual(matrix[0], 1)
        self.assertAlmostEqual(matrix[1], 0)
        self.assertAlmostEqual(matrix[2], 0)
        self.assertAlmostEqual(matrix[3], 1)
        # (10 + half the generated fraction width + 3, 20) is transformed
        # first by translate(30,40), then rotate(90), then translate(100,200).
        center = 10 + float(label.get('data-box-width')) / 2 + 3
        self.assertAlmostEqual(matrix[4], 40)
        self.assertAlmostEqual(matrix[5], 230 + center)

    def test_identical_columns_in_separate_groups_are_not_ambiguous(self):
        root = schematic('<g>' + pair() + '</g><g>' + pair('2u') + '</g>')
        labels = renderer.transistor_labels(root)
        self.assertEqual([label.get('data-width') for label in labels], ['1', '2'])

    def test_unmatched_dimensions_in_separate_groups_are_not_paired(self):
        root = schematic('<g><text class="annotate_drawing" x="10" y="20">w=1u</text></g>'
                         '<g><text class="annotate_drawing" x="10" y="40">l=0.5u</text></g>')
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            renderer.transistor_labels(root)

    def test_inherited_and_inline_anchors_match_explicit_anchor(self):
        def placement(text_attributes='', group_attributes='', root_attributes=()):
            content = pair().replace('class="annotate_drawing"',
                                     'class="annotate_drawing" ' + text_attributes)
            root = schematic(f'<g {group_attributes}>{content}</g>')
            for name, value in root_attributes:
                root.set(name, value)
            return renderer.transistor_labels(root)[0].get('transform')

        explicit = placement('text-anchor="end"')
        for text_attributes, group_attributes, root_attributes in (
                ('', 'text-anchor="end"', []),
                ('', '', [('text-anchor', 'end')]),
                ('style="text-anchor:end"', '', []),
                ('text-anchor="start" style="text-anchor:end"', '', []),
                ('text-anchor="end" style="text-anchor:inherit"',
                 'style="text-anchor:end"', []),
                ('style="text-anchor:inherit"', 'text-anchor="end"', []),
                ('style="text-anchor:end !important;text-anchor:start"', '', []),
                ('style="text-anchor:start;text-anchor:end"', '', [])):
            with self.subTest(text=text_attributes, group=group_attributes, root=root_attributes):
                self.assertEqual(placement(text_attributes, group_attributes, root_attributes), explicit)
        self.assertEqual(placement('text-anchor="end" style="text-anchor:inherit"',
                                   'text-anchor="start"'), placement('text-anchor="start"'))

    def test_middle_anchor_keeps_fraction_centered(self):
        root = schematic('<g style="text-anchor:middle">' + pair() + '</g>')
        label = renderer.transistor_labels(root)[0]
        self.assertEqual(float(label.get('data-x')), 10)

    def test_unsupported_anchor_reports_value_error(self):
        root = schematic('<g style="text-anchor:sideways">' + pair() + '</g>')
        with self.assertRaisesRegex(ValueError, 'text-anchor'):
            renderer.transistor_labels(root)

    def test_unit_conversion(self):
        for raw, expected in [('1u', '1'), ('1000n', '1'), ('1e-6', '1'),
                              ('0.001m', '1'), ('1000000p', '1'), ('1µm', '1')]:
            with self.subTest(raw=raw):
                self.assertEqual(renderer.transistor_labels(schematic(pair(raw)))[0].get('data-width'), expected)

    def test_bad_dimensions_raise_friendly_value_error(self):
        for raw in ('1..2u', '1e+u', 'pPar("width")', 'NaN', 'inf', '0u', '-1u', '1e999999999'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    renderer.transistor_labels(schematic(pair(raw)))

    def test_ambiguous_dimensions_rejected(self):
        root = schematic(pair() + '<text class="annotate_drawing" x="10" y="30">l=1u</text>')
        with self.assertRaisesRegex(ValueError, 'Ambiguous'):
            renderer.transistor_labels(root)

    def test_passive_schematic_has_no_fractions(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(renderer.transistor_labels(ET.parse(FIXTURES / 'passive.svg').getroot()), [])

    def test_transform_composition(self):
        matrix = renderer.parse_transform('translate(100 200) rotate(90) scale(2 3)')
        x, y = renderer.transform_point(matrix, 10, 20)
        self.assertAlmostEqual(x, 40)
        self.assertAlmostEqual(y, 220)
        x, y = renderer.transform_point(renderer.parse_transform('rotate(90,10,20)'), 20, 20)
        self.assertAlmostEqual(x, 10)
        self.assertAlmostEqual(y, 30)

    def test_invalid_transform_rejected(self):
        for raw in ('translate(NaN,0)', 'matrix(1 0)', 'translate(1e999,0)', 'garbage', 'rotate(2,3)'):
            with self.subTest(raw=raw):
                with self.assertRaises(ValueError):
                    renderer.parse_transform(raw)


class AtomicSaveTests(unittest.TestCase):
    def test_svg_roundtrip(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / 'nested' / 'output.svg'
            renderer.save_svg(destination, ET.ElementTree(schematic(pair())))
            self.assertEqual(ET.parse(destination).getroot().tag, '{%s}svg' % renderer.SVG)
            self.assertEqual(list(destination.parent.glob('.Sch2PNG-*')), [])

    def test_failed_publish_preserves_existing_svg_and_png(self):
        with tempfile.TemporaryDirectory() as directory:
            for extension in ('svg', 'png'):
                destination = Path(directory) / f'output.{extension}'
                destination.write_bytes(b'previous successful export')
                with mock.patch.object(renderer.os, 'replace', side_effect=OSError('disk error')):
                    with self.assertRaises(OSError):
                        if extension == 'svg':
                            renderer.save_svg(destination, ET.ElementTree(schematic(pair())))
                        else:
                            renderer.save_png(destination, b'new image')
                self.assertEqual(destination.read_bytes(), b'previous successful export')
            self.assertEqual(list(Path(directory).glob('.Sch2PNG-*')), [])


@unittest.skipUnless(HAS_RENDERER, 'Install resvg-py and Pillow for raster tests')
class RasterTests(unittest.TestCase):
    def test_staggered_fraction_above_original_viewport_is_not_clipped(self):
        # Enlarged text still exercises collision displacement outside the
        # original viewport now that default fractions are more compact.
        root = renderer.clean(FIXTURES / 'staggered.svg', padding=0, text_scale=2,
                              optimize_positions=False).getroot()
        labels = [label for label in root if label.get('class') == 'transistor_wl']
        self.assertEqual(len(labels), 3)
        self.assertLess(min(float(label.get('data-y')) for label in labels), 0)
        # Independently measure each fraction on a generous reference canvas.
        from PIL import Image
        crop_x, crop_y, crop_w, crop_h = renderer.view_box(root)
        for label in labels:
            reference = schematic('', '-500 -500 1500 1500')
            reference.append(label)
            renderer.prepare_fonts(reference)
            with Image.open(io.BytesIO(renderer.render(reference, width=1500))) as image:
                left, top, right, bottom = image.getchannel('A').getbbox()
            self.assertLessEqual(crop_x, left - 500)
            self.assertLessEqual(crop_y, top - 500)
            self.assertGreaterEqual(crop_x + crop_w, right - 500)
            self.assertGreaterEqual(crop_y + crop_h, bottom - 500)

    def test_transformed_fixture_renders_at_requested_width(self):
        from PIL import Image
        root = renderer.clean(FIXTURES / 'transformed.svg').getroot()
        with Image.open(io.BytesIO(renderer.render(root, width=800))) as image:
            self.assertEqual(image.width, 800)
            self.assertIsNotNone(image.getchannel('A').getbbox())

    def test_no_wl_mode_bypasses_unsupported_expression(self):
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'expression.svg'
            root = schematic(pair('pPar(width)') +
                '<line class="wire_drawing" x1="100" y1="100" x2="200" y2="100" stroke="black"/>')
            ET.ElementTree(root).write(source)
            cleaned = renderer.clean(source, show_wl=False).getroot()
            self.assertFalse(any(element.get('class') == 'transistor_wl' for element in cleaned))

    def test_render_failure_preserves_previous_png(self):
        with tempfile.TemporaryDirectory() as directory:
            destination = Path(directory) / 'previous.png'
            destination.write_bytes(b'old PNG')
            with mock.patch.object(renderer, 'render', side_effect=RuntimeError('render failed')):
                with contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as raised:
                        renderer.main([str(FIXTURES / 'passive.svg'), '--png', str(destination)])
            self.assertEqual(raised.exception.code, 1)
            self.assertEqual(destination.read_bytes(), b'old PNG')


if __name__ == '__main__':
    unittest.main()
