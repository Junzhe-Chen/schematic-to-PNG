"""Annotation contrast and styling without changing circuit/port appearance."""
import contextlib
import copy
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

SVG = '{%s}' % renderer.SVG
FIXTURES = Path(__file__).parent / 'fixtures'
HAS_RENDERER = all(importlib.util.find_spec(name) is not None for name in ('PIL', 'resvg_py'))
BLUE = '#1255B0'
CONTENT = (
    '<text class="annotate_drawing" x="80" y="80">w=0.4u</text>'
    '<text class="annotate_drawing" x="80" y="100">l=60n</text>'
    '<text id="nf" class="annotate_drawing" x="80" y="140" font-size="12">fingers:4</text>'
    '<text id="m" class="annotate_drawing" x="80" y="160" font-size="12">totalM:8</text>')


def schematic(content=''):
    return ET.fromstring(f'<svg xmlns="{renderer.SVG}" viewBox="0 0 300 240">{content}</svg>')


def clean(content=CONTENT, **options):
    return renderer.clean(io.StringIO(ET.tostring(schematic(content), encoding='unicode')),
                          show_fingers=True, show_multiplier=True, **options).getroot()


def property_value(element, name):
    value = element.get(name)
    for declaration in element.get('style', '').split(';'):
        key, separator, candidate = declaration.partition(':')
        if separator and key.strip() == name:
            value = re.sub(r'!\s*important\s*$', '', candidate).strip()
    return value


def raster(elements):
    """Render on a fixed canvas so cropping cannot hide a styling difference."""
    from PIL import Image
    root = schematic()
    root.extend(copy.deepcopy(elements))
    renderer.prepare_fonts(root)
    with Image.open(io.BytesIO(renderer.render(root, width=900, background='#ffffff'))) as image:
        return image.convert('RGB')


def pixels(image):
    data = image.tobytes()
    return zip(data[0::3], data[1::3], data[2::3])


class AnnotationValidationTests(unittest.TestCase):
    def test_invalid_annotation_colour_is_rejected(self):
        for value in ('red', '#123', '#12345G', '#123456;fill:red'):
            with self.subTest(value=value), self.assertRaisesRegex(ValueError, '[Cc]olou?r'):
                renderer.clean(FIXTURES / 'export_options.svg', annotation_color=value)

    def test_bad_cli_colour_preserves_existing_output(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory) / 'previous.png'
            target.write_bytes(b'previous export')
            with contextlib.redirect_stderr(io.StringIO()), self.assertRaises(SystemExit) as result:
                renderer.main([str(FIXTURES / 'export_options.svg'), '--png', str(target),
                               '--annotation-color', 'not-a-colour'])
            self.assertNotEqual(result.exception.code, 0)
            self.assertEqual(target.read_bytes(), b'previous export')


@unittest.skipUnless(HAS_RENDERER, 'Install rendering requirements first')
class AnnotationRenderingTests(unittest.TestCase):
    def test_style_applies_to_annotations_only(self):
        fixture = ET.parse(FIXTURES / 'export_options.svg').getroot()
        fixture.extend(schematic(CONTENT))
        root = renderer.clean(io.StringIO(ET.tostring(fixture, encoding='unicode')),
                              show_fingers=True, show_multiplier=True,
                              show_instance_name=True,
                              instance_labels={'number': set(), 'name': {'example_model'}},
                              annotation_color=BLUE, bold_annotations=True,
                              io_color='#CC5511', instance_port_color='#1155CC').getroot()
        by_id = {element.get('id'): element for element in root.iter() if element.get('id')}
        fraction = next(element for element in root if element.get('class') == 'transistor_wl')
        for element in list(fraction.iter(SVG + 'text')) + [by_id['nf'], by_id['m']]:
            self.assertEqual(property_value(element, 'fill'), BLUE)
            self.assertEqual(property_value(element, 'stroke'), BLUE)
        self.assertEqual(property_value(fraction.find(SVG + 'line'), 'stroke'), BLUE)
        self.assertEqual(property_value(by_id['instance-label'], 'fill'), '#1155CC')
        self.assertEqual(property_value(by_id['io-end-label'], 'fill'), '#CC5511')
        self.assertEqual(property_value(by_id['wire-label'], 'fill'), '#135713')
        self.assertEqual(property_value(by_id['wire'], 'stroke'), '#000000')
        self.assertNotEqual(property_value(by_id['model'], 'fill'), BLUE)
        self.assertNotEqual(property_value(by_id['model'], 'stroke'), BLUE)

    def test_backdrop_is_under_fraction_and_covers_rotated_scaled_bounds(self):
        content = '<g transform="translate(140 190) rotate(270)">' + CONTENT + '</g>'
        for scale in (.25, 1., 4.):
            with self.subTest(scale=scale):
                root = clean(content, text_scale=scale, bold_annotations=True)
                fraction = next(element for element in root if element.get('class') == 'transistor_wl')
                backdrop = fraction[0]
                self.assertEqual(backdrop.tag, SVG + 'rect')
                self.assertIn(property_value(backdrop, 'fill').lower(), ('white', '#fff', '#ffffff'))
                opacity = float(property_value(backdrop, 'fill-opacity') or
                                property_value(backdrop, 'opacity') or '1')
                self.assertGreater(opacity, .5)
                self.assertLess(opacity, 1.)
                x, y, width, height = (float(backdrop.get(key)) for key in ('x', 'y', 'width', 'height'))
                self.assertGreater(width, 0)
                self.assertGreater(height, 0)
                self.assertGreater(float(backdrop.get('rx', '0')), 0)
                matrix = renderer.parse_transform(fraction.get('transform'))
                left, top, right, bottom = map(float, fraction.get('data-bounds').split())
                for px in (x, x + width):
                    for py in (y, y + height):
                        gx, gy = renderer.transform_point(matrix, px, py)
                        self.assertGreaterEqual(gx + 1e-8, left)
                        self.assertLessEqual(gx - 1e-8, right)
                        self.assertGreaterEqual(gy + 1e-8, top)
                        self.assertLessEqual(gy - 1e-8, bottom)
                cx, cy, cw, ch = renderer.view_box(root)
                self.assertLessEqual(cx, left)
                self.assertLessEqual(cy, top)
                self.assertGreaterEqual(cx + cw, right)
                self.assertGreaterEqual(cy + ch, bottom)

    def test_backdrop_visibly_lightens_overlapping_content(self):
        fraction = renderer.transistor_labels(schematic(CONTENT), annotation_color=BLUE)[0]
        backdrop = fraction[0]
        underlay = copy.deepcopy(backdrop)
        underlay.set('style', 'fill:#000000;stroke:none;opacity:1;fill-opacity:1')
        group = ET.Element(SVG + 'g', {'transform': fraction.get('transform')})
        group.append(underlay)
        without = copy.deepcopy(fraction)
        without.remove(without[0])
        before, after = raster([group, without]), raster([group, fraction])
        lightened = sum(r2 > r1 + 80 and g2 > g1 + 80 and b2 > b1 + 80
                        for (r1, g1, b1), (r2, g2, b2) in zip(pixels(before), pixels(after)))
        self.assertGreater(lightened, 100)

    def test_backdrop_switch_changes_only_the_white_patch(self):
        roots = [clean(annotation_background=enabled, annotation_color=BLUE,
                       bold_annotations=True, text_scale=1.5) for enabled in (True, False)]
        fractions = [next(element for element in root if element.get('class') == 'transistor_wl')
                     for root in roots]
        self.assertEqual(len(fractions[0].findall(SVG + 'rect')), 1)
        self.assertEqual(len(fractions[1].findall(SVG + 'rect')), 0)
        self.assertEqual(fractions[0].attrib, fractions[1].attrib)
        self.assertEqual([ET.tostring(element) for element in fractions[0] if element.tag != SVG + 'rect'],
                         [ET.tostring(element) for element in fractions[1]])

    def test_bold_adds_visible_ink_to_each_annotation_and_keeps_baselines(self):
        # Hold placement fixed to isolate font-weight coverage from layout.
        normal = clean(annotation_color=BLUE, optimize_positions=False)
        bold = clean(annotation_color=BLUE, bold_annotations=True, optimize_positions=False)
        for key in ('transistor_wl', 'nf', 'm'):
            with self.subTest(annotation=key):
                def select(root):
                    return next(element for element in root.iter()
                                if element.get('class') == key or element.get('id') == key)
                plain, heavy = select(normal), select(bold)
                if key != 'transistor_wl':
                    self.assertEqual((plain.get('x'), plain.get('y'), plain.get('transform')),
                                     (heavy.get('x'), heavy.get('y'), heavy.get('transform')))
                images = [raster([element]) for element in (plain, heavy)]
                # Saturated blue coverage excludes the white backdrop and page.
                ink = [sum(b - r for r, g, b in pixels(image) if b > r + 20)
                       for image in images]
                self.assertGreater(ink[1], ink[0] * 1.05)

    def test_cli_styles_are_saved_in_cleaned_svg(self):
        with tempfile.TemporaryDirectory() as directory:
            source, target = Path(directory) / 'input.svg', Path(directory) / 'styled.svg'
            source.write_text(ET.tostring(schematic(CONTENT), encoding='unicode'))
            with contextlib.redirect_stderr(io.StringIO()):
                renderer.main([str(source), '--output', str(target), '--annotation-color', BLUE,
                               '--bold-annotations', 'true', '--show-fingers', 'true',
                               '--show-multiplier', 'true', '--annotation-background', 'false'])
            root = ET.parse(target).getroot()
            texts = list(root.iter(SVG + 'text'))
            self.assertTrue(any(''.join(element.itertext()) == 'nf=4' for element in texts))
            self.assertTrue(any(''.join(element.itertext()) == 'm=8' for element in texts))
            self.assertTrue(all(property_value(element, 'fill') == BLUE for element in texts))
            self.assertTrue(all(property_value(element, 'stroke') == BLUE for element in texts))
            self.assertFalse(any(element.get('class') == 'wl_backdrop' for element in root.iter()))

    def test_cli_transparent_page_has_alpha_and_keeps_visible_drawing(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            source = Path(directory) / 'input.svg'
            original = schematic(CONTENT)
            original.set('style', 'background:white;background-color:white')
            source.write_text(ET.tostring(original, encoding='unicode'))
            images = []
            for transparent in (False, True):
                output = Path(directory) / ('transparent.png' if transparent else 'white.png')
                arguments = [str(source), '--png', str(output), '--png-width', '600',
                             '--annotation-background', 'false', '--show-fingers', 'true',
                             '--show-multiplier', 'true']
                if transparent:
                    arguments += ['--transparent-background', 'true']
                with contextlib.redirect_stderr(io.StringIO()):
                    renderer.main(arguments)
                with Image.open(output) as image:
                    images.append(image.convert('RGBA'))
            white, transparent = images
            self.assertEqual(white.size, transparent.size)
            self.assertEqual(white.getchannel('A').getextrema(), (255, 255))
            self.assertEqual(transparent.getchannel('A').getextrema(), (0, 255))
            self.assertEqual(transparent.getpixel((0, 0))[3], 0)
            self.assertIsNotNone(transparent.getchannel('A').getbbox())
            self.assertTrue(any(min(red, green, blue) < 100
                                for red, green, blue in pixels(white.convert('RGB'))))

    def test_transparent_page_does_not_disable_fraction_backdrop(self):
        root = clean(transparent_background=True, annotation_background=True)
        fraction = next(element for element in root if element.get('class') == 'transistor_wl')
        self.assertEqual(len(fraction.findall(SVG + 'rect')), 1)


if __name__ == '__main__':
    unittest.main()
