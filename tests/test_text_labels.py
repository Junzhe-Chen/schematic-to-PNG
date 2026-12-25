"""Compact fractions, font scaling and canonical device-count labels."""
import contextlib
import importlib.util
import io
from pathlib import Path
import re
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import Sch2PNG as renderer

HAS_RENDERER = all(importlib.util.find_spec(name) is not None for name in ('PIL', 'resvg_py'))
FIXTURES = Path(__file__).parent / 'fixtures'


def schematic(content):
    return ET.fromstring(f'<svg xmlns="{renderer.SVG}" viewBox="0 0 500 500">{content}</svg>')


def clean_text(content, **options):
    source = io.StringIO(ET.tostring(schematic(content), encoding='unicode'))
    return renderer.clean(source, show_wl=False, **options).getroot()


def by_id(root):
    return {element.get('id'): element for element in root.iter() if element.get('id')}


def declarations(element):
    return dict(part.split(':', 1) for part in element.get('style', '').split(';') if ':' in part)


def font_sizes(root):
    """Evaluate the small CSS subset independently of the renderer's helpers."""
    sizes = {}

    def visit(element, inherited=16.):
        value = declarations(element).get('font-size', element.get('font-size'))
        if value is None or value in ('inherit', 'unset'):
            size = inherited
        else:
            value = re.sub(r'!\s*important\s*$', '', value, flags=re.I).strip()
            match = re.fullmatch(r'([0-9.]+)(px|em)?', value)
            if match is None:
                raise AssertionError(f'Unexpected font-size: {value}')
            size = float(match[1]) * (inherited if match[2] == 'em' else 1.)
        if element.get('id'):
            sizes[element.get('id')] = size
        for child in element:
            visit(child, size)

    visit(root)
    return sizes


class TextScaleValidationTests(unittest.TestCase):
    def test_invalid_scale_rejected_by_api(self):
        for scale in (0, -1, .24, 4.01, float('nan'), float('inf')):
            with self.subTest(scale=scale):
                with self.assertRaisesRegex(ValueError, '[Ss]cale|[Tt]ext'):
                    renderer.clean(FIXTURES / 'export_options.svg', text_scale=scale)

    def test_invalid_cli_scale_does_not_publish_output(self):
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'invalid.png'
            for value in ('0', 'nan', 'inf', '4.1'):
                with self.subTest(value=value), contextlib.redirect_stderr(io.StringIO()):
                    with self.assertRaises(SystemExit) as raised:
                        renderer.main([str(FIXTURES / 'export_options.svg'), '--png', str(output),
                                       '--text-scale', value])
                    self.assertNotEqual(raised.exception.code, 0)
                    self.assertFalse(output.exists())


@unittest.skipUnless(HAS_RENDERER, 'Install rendering requirements first')
class TextScaleRenderingTests(unittest.TestCase):
    def test_inherited_and_relative_sizes_scale_once(self):
        content = ('<g font-size="20px">'
                   '<text id="text" class="wire_label" x="50" y="50" '
                   'style="font-size:0.5em"><tspan id="inherited">A</tspan>'
                   '<tspan id="relative" font-size="1.5em">B</tspan>'
                   '<tspan id="absolute" font-size="8px">C</tspan></text></g>')
        sizes = font_sizes(clean_text(content, text_scale=2))
        self.assertEqual({key: sizes[key] for key in ('text', 'inherited', 'relative', 'absolute')},
                         {'text': 20., 'inherited': 20., 'relative': 30., 'absolute': 16.})

    def test_em_offsets_keep_original_annotation_origin(self):
        content = ('<g transform="translate(100 120) rotate(270)" font-size="12">'
                   '<text id="count" class="annotate_drawing" x="30" y="50">'
                   '<tspan dx="1em" dy="1em">fingers:3</tspan></text></g>')
        original = schematic(content)
        original_contexts = renderer.annotation_contexts(original)
        old = by_id(original)['count']
        ox, oy, oa = renderer.annotation_text_origin(old, original_contexts)
        original_origin = renderer.transform_point(original_contexts[old][1], ox, oy)
        for scale in (.25, 2., 4.):
            with self.subTest(scale=scale):
                root = clean_text(content, show_fingers=True, text_scale=scale,
                                  optimize_positions=False)
                count = by_id(root)['count']
                self.assertEqual(''.join(count.itertext()), 'nf=3')
                contexts = renderer.annotation_contexts(root)
                x, y, anchor = renderer.annotation_text_origin(count, contexts)
                result_origin = renderer.transform_point(contexts[count][1], x, y)
                self.assertAlmostEqual(result_origin[0], original_origin[0])
                self.assertAlmostEqual(result_origin[1], original_origin[1])
                self.assertEqual(anchor, oa)

    def test_port_identity_does_not_change_with_text_size(self):
        for scale in (.25, 4.):
            with self.subTest(scale=scale):
                root = renderer.clean(FIXTURES / 'export_options.svg', show_wl=False,
                                      text_scale=scale, instance_port_color='#1155CC',
                                      io_color='#CC5511').getroot()
                elements = by_id(root)
                for key in ('io-end-label', 'io-start-label', 'io-rotated-label'):
                    self.assertEqual(declarations(elements[key])['fill'], '#CC5511')
                self.assertEqual(declarations(elements['instance-label'])['fill'], '#1155CC')

    def test_default_fraction_is_more_compact(self):
        root = schematic('<text class="annotate_drawing" x="100" y="100">w=0.125u</text>'
                         '<text class="annotate_drawing" x="100" y="120">l=60n</text>')
        label = renderer.transistor_labels(root)[0]
        left, top, right, bottom = map(float, label.get('data-bounds').split())
        old_width = 5 * 24 * .75 + 8
        self.assertLess(float(label.get('data-box-width')), old_width)
        self.assertLess(bottom - top, 70)
        self.assertEqual((label.get('data-width'), label.get('data-length')), ('0.125', '0.06'))

    def test_scaled_rotated_fractions_fit_measured_crop(self):
        from PIL import Image
        for scale in (.25, 4.):
            with self.subTest(scale=scale):
                root = renderer.clean(FIXTURES / 'wl_cadence_annotations.svg', padding=0,
                                      text_scale=scale).getroot()
                crop_x, crop_y, crop_w, crop_h = renderer.view_box(root)
                labels = [element for element in root if element.get('class') == 'transistor_wl']
                self.assertEqual(len(labels), 3)
                for label in labels:
                    # Independently rasterize each label on a large canvas,
                    # then check its actual ink against the calculated crop.
                    reference = schematic('')
                    reference.set('viewBox', '-1000 -1000 3000 3000')
                    reference.append(label)
                    renderer.prepare_fonts(reference)
                    with Image.open(io.BytesIO(renderer.render(reference, width=3000))) as image:
                        left, top, right, bottom = image.getchannel('A').getbbox()
                    # The independent raster has one SVG unit per pixel;
                    # fractional viewport origins can change edge coverage
                    # by one pixel without clipping the underlying drawing.
                    self.assertLessEqual(crop_x, left - 1000 + 1)
                    self.assertLessEqual(crop_y, top - 1000 + 1)
                    self.assertGreaterEqual(crop_x + crop_w, right - 1000 - 1)
                    self.assertGreaterEqual(crop_y + crop_h, bottom - 1000 - 1)

    def test_total_multiplier_takes_priority_over_local_alias(self):
        content = ('<text id="total" class="annotate_drawing" x="100" y="100">totalM:8</text>'
                   '<text id="local" class="annotate_drawing" x="100" y="112">m=2</text>'
                   '<text id="sim" class="annotate_drawing" x="100" y="124">simM=2</text>'
                   '<text id="other" class="annotate_drawing" x="100" y="250">m=3</text>'
                   '<text id="finger" class="annotate_drawing" x="100" y="136">fingers:4</text>')
        elements = by_id(clean_text(content, show_multiplier=True, show_fingers=True))
        self.assertEqual(''.join(elements['total'].itertext()), 'm=8')
        self.assertEqual(''.join(elements['other'].itertext()), 'm=3')
        self.assertEqual(''.join(elements['finger'].itertext()), 'nf=4')
        self.assertNotIn('local', elements)
        self.assertNotIn('sim', elements)

    def test_count_expression_is_rewritten_without_evaluation(self):
        root = clean_text('<text id="count" class="annotate_drawing" x="100" y="100">'
                          'fingers:pPar("nf")</text>', show_fingers=True)
        self.assertEqual(''.join(by_id(root)['count'].itertext()), 'nf=pPar("nf")')

    def test_ambiguous_total_multiplier_association_is_rejected(self):
        content = ('<text class="annotate_drawing" x="100" y="100">totalM:8</text>'
                   '<text class="annotate_drawing" x="100" y="112">m=2</text>'
                   '<text class="annotate_drawing" x="100" y="124">totalM:4</text>')
        with self.assertRaisesRegex(ValueError, '[Aa]mbiguous|[Mm]ultiplier'):
            clean_text(content, show_multiplier=True)


if __name__ == '__main__':
    unittest.main()
