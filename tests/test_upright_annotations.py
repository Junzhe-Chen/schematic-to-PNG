"""Annotation orientation stays readable independently of circuit transforms."""
import copy
import importlib.util
import io
import math
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import Sch2PNG as renderer

SVG = '{%s}' % renderer.SVG
HAS_RENDERER = all(importlib.util.find_spec(name) is not None for name in ('PIL', 'resvg_py'))
PAIR = ('<text id="w" class="annotate_drawing" x="10" y="20">w=0.4u</text>'
        '<text class="annotate_drawing" x="10" y="40">l=60n</text>')


def schematic(content, root_transform=''):
    root = ET.fromstring(f'<svg xmlns="{renderer.SVG}" viewBox="-500 -500 1500 1500">'
                         f'{content}</svg>')
    if root_transform:
        root.set('transform', root_transform)
    return root


def world_matrices(root):
    """Include the root transform as well as nested element transforms."""
    result = {}

    def visit(element, inherited):
        matrix = renderer.matrix_multiply(inherited,
                                          renderer.parse_transform(element.get('transform', '')))
        result[element] = matrix
        for child in element:
            visit(child, matrix)

    visit(root, renderer.IDENTITY)
    return result


def clean(root, **options):
    return renderer.clean(io.StringIO(ET.tostring(root, encoding='unicode')), **options).getroot()


def elements_by_id(root):
    return {element.get('id'): element for element in root.iter() if element.get('id')}


@unittest.skipUnless(HAS_RENDERER, 'Install rendering requirements first')
class UprightAnnotationTests(unittest.TestCase):
    def test_root_normalization_preserves_native_pixels_and_transform_origin(self):
        import resvg_py
        from PIL import Image, ImageChops
        for aspect in ('xMidYMid meet', 'xMinYMax slice', 'none'):
            for origin in (None, '0 0', '50% 50%', '20px 30px', 'right bottom'):
                with self.subTest(aspect=aspect, origin=origin):
                    root = ET.fromstring(
                        f'<svg xmlns="{renderer.SVG}" width="600" height="400" '
                        'viewBox="-20 -30 200 100" transform="translate(80 25) rotate(15)">'
                        '<rect x="10" y="0" width="50" height="30" fill="black"/></svg>')
                    root.set('preserveAspectRatio', aspect)
                    if origin is not None:
                        root.set('transform-origin', origin)
                    normalized = copy.deepcopy(root)
                    renderer.normalize_root_transform(normalized)
                    images = []
                    for tree in (root, normalized):
                        data = resvg_py.svg_to_bytes(svg_string=ET.tostring(tree, encoding='unicode'))
                        with Image.open(io.BytesIO(data)) as image:
                            images.append(image.convert('RGBA'))
                    self.assertIsNone(ImageChops.difference(*images).getbbox(alpha_only=False))

    def assert_upright(self, matrix):
        self.assertGreater(matrix[0], 0)
        self.assertGreater(matrix[3], 0)
        self.assertAlmostEqual(matrix[1], 0, places=8)
        self.assertAlmostEqual(matrix[2], 0, places=8)

    def test_fraction_is_upright_at_its_mapped_position(self):
        for transform in ('rotate(90)', 'rotate(180)', 'rotate(270)',
                          'scale(-1 1)', 'scale(1 -1)',
                          'rotate(90) scale(-2 3)', 'skewX(15) rotate(270)'):
            with self.subTest(transform=transform):
                root = schematic('<g transform="translate(130 160)"><g transform="' +
                                 transform + '">' + PAIR + '</g></g>')
                original = elements_by_id(root)['w']
                old_matrix = world_matrices(root)[original]
                fraction = renderer.transistor_labels(root)[0]
                root.append(fraction)
                new_matrix = world_matrices(root)[fraction]
                self.assert_upright(new_matrix)
                self.assertAlmostEqual(new_matrix[0], math.hypot(*old_matrix[:2]))
                self.assertAlmostEqual(new_matrix[3], math.hypot(*old_matrix[2:4]))
                center = 10 + float(fraction.get('data-box-width')) / 2 + 3
                expected = renderer.transform_point(old_matrix, center, 20)
                actual = renderer.transform_point(new_matrix, 0, 0)
                self.assertAlmostEqual(actual[0], expected[0], places=7)
                self.assertAlmostEqual(actual[1], expected[1], places=7)
                numerator, denominator = fraction.findall(SVG + 'text')
                upper = renderer.transform_point(new_matrix, float(numerator.get('x')),
                                                  float(numerator.get('y')))
                lower = renderer.transform_point(new_matrix, float(denominator.get('x')),
                                                  float(denominator.get('y')))
                self.assertAlmostEqual(upper[0], lower[0], places=7)
                self.assertLess(upper[1], lower[1])

    def test_root_rotation_and_reflection_do_not_rotate_fraction(self):
        for transform in ('translate(300 400) rotate(90)',
                          'translate(300 400) rotate(180) scale(-1 2)'):
            with self.subTest(transform=transform):
                root = schematic('<g transform="rotate(270)">' + PAIR + '</g>', transform)
                fraction = renderer.transistor_labels(root)[0]
                root.append(fraction)
                self.assert_upright(world_matrices(root)[fraction])

    def test_counts_keep_world_baselines_and_resolved_font_sizes(self):
        content = ('<g transform="translate(100 160) rotate(270) scale(-2 3)" '
                   'font-size="12" text-anchor="end">'
                   '<text id="nf" class="annotate_drawing" x="50" y="90">'
                   '<tspan font-size="0.75em"><tspan dx="0.5em" dy="1em">'
                   'fingers:4</tspan></tspan></text>'
                   '<text id="m" class="annotate_drawing" x="50" y="130">totalM:8</text>'
                   '</g>')
        original = schematic(content, 'translate(200 100) rotate(90)')
        # Use identity viewport mapping and an explicit origin so these
        # expected baselines use plain affine multiplication. Native root
        # defaults and viewport mappings are tested independently above.
        original.set('viewBox', '0 0 1500 1500')
        original.set('transform-origin', '0 0')
        old_contexts, old_world = renderer.annotation_contexts(original), world_matrices(original)
        old_ids = elements_by_id(original)
        expected = {}
        for key in ('nf', 'm'):
            x, y, anchor = renderer.annotation_text_origin(old_ids[key], old_contexts)
            expected[key] = (renderer.transform_point(old_world[old_ids[key]], x, y), anchor)
        for scale in (.25, 1.5, 4.):
            with self.subTest(scale=scale):
                root = clean(original, show_wl=False, show_fingers=True, show_multiplier=True,
                             text_scale=scale, annotation_color='#1255B0', bold_annotations=True,
                             optimize_positions=False)
                ids, matrices = elements_by_id(root), world_matrices(root)
                contexts = renderer.annotation_contexts(root)
                for key, base_size in (('nf', 9.), ('m', 12.)):
                    element = ids[key]
                    self.assert_upright(matrices[element])
                    x, y, anchor = renderer.annotation_text_origin(element, contexts)
                    position = renderer.transform_point(matrices[element], x, y)
                    self.assertAlmostEqual(position[0], expected[key][0][0], places=7)
                    self.assertAlmostEqual(position[1], expected[key][0][1], places=7)
                    self.assertEqual(anchor, expected[key][1])
                    self.assertAlmostEqual(renderer.effective_font_size(element, contexts),
                                           base_size * scale)
                    self.assertEqual(''.join(element.itertext()), 'nf=4' if key == 'nf' else 'm=8')
                    self.assertIn('#1255B0', element.get('style'))

    def test_pin_wire_and_instance_labels_keep_their_rotation(self):
        content = ('<g transform="translate(300 250) rotate(90)">' + PAIR +
                   '<text id="nf" class="annotate_drawing" x="70" y="90">nf=2</text>'
                   '<text id="m" class="annotate_drawing" x="70" y="130">totalM=6</text>'
                   '<text id="pin" class="pin_label" x="150" y="90">gate</text>'
                   '<text id="net" class="wire_label" x="150" y="130">bias</text>'
                   '<text id="model" class="device_label" x="150" y="170">nmos4</text>'
                   '</g>')
        original = schematic(content)
        old_ids, old_matrices = elements_by_id(original), world_matrices(original)
        root = clean(original, show_fingers=True, show_multiplier=True, show_instance_name=True,
                     instance_labels={'number': set(), 'name': {'nmos4'}})
        ids, matrices = elements_by_id(root), world_matrices(root)
        for key in ('pin', 'net', 'model'):
            self.assertEqual(matrices[ids[key]], old_matrices[old_ids[key]])
            self.assertNotEqual(matrices[ids[key]][1], 0)
        for key in ('nf', 'm'):
            self.assert_upright(matrices[ids[key]])
        fraction = next(element for element in root if element.get('class') == 'transistor_wl')
        self.assert_upright(matrices[fraction])

    def test_rotated_root_backdrop_and_ink_fit_the_crop(self):
        from PIL import Image
        original = schematic('<g transform="translate(140 190) rotate(270)">' + PAIR + '</g>',
                             'translate(160 220) rotate(90)')
        root = clean(original, text_scale=3, bold_annotations=True, padding=0)
        fraction = next(element for element in root if element.get('class') == 'transistor_wl')
        matrix = world_matrices(root)[fraction]
        self.assert_upright(matrix)
        cx, cy, cw, ch = renderer.view_box(root)
        backdrop = fraction[0]
        x, y, width, height = (float(backdrop.get(key)) for key in ('x', 'y', 'width', 'height'))
        corners = [renderer.transform_point(matrix, px, py)
                   for px in (x, x + width) for py in (y, y + height)]
        rx = math.floor(min(point[0] for point in corners)) - 200
        ry = math.floor(min(point[1] for point in corners)) - 200
        rw = math.ceil(max(point[0] for point in corners)) - rx + 200
        rh = math.ceil(max(point[1] for point in corners)) - ry + 200
        # Independently render the same fraction on a large fixed viewport.
        reference = schematic('', root.get('transform', ''))
        reference.set('viewBox', f'{rx} {ry} {rw} {rh}')
        reference.append(copy.deepcopy(fraction))
        renderer.prepare_fonts(reference)
        with Image.open(io.BytesIO(renderer.render(reference, width=rw))) as image:
            left, top, right, bottom = image.getchannel('A').getbbox()
        self.assertLessEqual(cx, left + rx + 1)
        self.assertLessEqual(cy, top + ry + 1)
        self.assertGreaterEqual(cx + cw, right + rx - 1)
        self.assertGreaterEqual(cy + ch, bottom + ry - 1)
        for px in (x, x + width):
            for py in (y, y + height):
                gx, gy = renderer.transform_point(matrix, px, py)
                self.assertGreaterEqual(gx + 1, cx)
                self.assertLessEqual(gx - 1, cx + cw)
                self.assertGreaterEqual(gy + 1, cy)
                self.assertLessEqual(gy - 1, cy + ch)

    def test_count_moved_entirely_outside_original_viewport_is_not_clipped(self):
        from PIL import Image
        original = schematic(
            '<text id="nf" class="annotate_drawing" transform="translate(0 100) rotate(90)" '
            'text-anchor="end" font-size="12">fingers:3</text>'
            '<line class="wire_drawing" x1="50" y1="50" x2="150" y2="50" stroke="black"/>')
        original.set('viewBox', '0 0 200 200')
        root = clean(original, show_wl=False, show_fingers=True, padding=0)
        cx, cy, cw, ch = renderer.view_box(root)
        count = elements_by_id(root)['nf']
        self.assert_upright(world_matrices(root)[count])
        reference = schematic('')
        reference.set('viewBox', '-100 -100 400 400')
        reference.append(copy.deepcopy(count))
        renderer.prepare_fonts(reference)
        with Image.open(io.BytesIO(renderer.render(reference, width=800))) as image:
            left, top, right, bottom = image.getchannel('A').getbbox()
        self.assertLess(cx, 0)
        self.assertLessEqual(cx, left / 2 - 100 + .5)
        self.assertLessEqual(cy, top / 2 - 100 + .5)
        self.assertGreaterEqual(cx + cw, right / 2 - 100 - .5)
        self.assertGreaterEqual(cy + ch, bottom / 2 - 100 - .5)


if __name__ == '__main__':
    unittest.main()
