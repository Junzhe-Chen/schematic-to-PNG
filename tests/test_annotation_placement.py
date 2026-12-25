"""Placement is judged against rendered ink, independently of search scores."""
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
VISUAL = renderer.GEOMETRY | {'text'}
ANNOTATIONS = (
    '<text class="annotate_drawing" x="100" y="120">w=0.4u</text>'
    '<text class="annotate_drawing" x="100" y="140">l=60n</text>'
    '<text id="nf" class="annotate_drawing" x="100" y="170" font-size="12">fingers:4</text>'
    '<text id="m" class="annotate_drawing" x="100" y="190" font-size="12">totalM:8</text>')
OBSTACLES = (
    '<rect id="symbol" class="device_drawing" x="94" y="91" width="94" height="115" fill="black"/>'
    '<line id="wire" class="wire_drawing" x1="140" y1="60" x2="140" y2="260" stroke="black"/>'
    '<text id="existing-name" class="wire_label" x="90" y="90" font-size="20">bias_reference</text>'
    '<text id="pin" class="pin_label" x="240" y="120" font-size="12">gate</text>')


def schematic(content, box='0 0 500 400'):
    return ET.fromstring(f'<svg xmlns="{renderer.SVG}" viewBox="{box}">{content}</svg>')


def clean(root, **options):
    return renderer.clean(io.StringIO(ET.tostring(root, encoding='unicode')),
                          show_fingers=True, show_multiplier=True, **options).getroot()


def is_annotation(element):
    if 'transistor_wl' in element.get('class', '').split():
        return True
    return (element.tag == SVG + 'text'
            and 'annotate_drawing' in element.get('class', '').split()
            and ''.join(element.itertext()).startswith(('nf=', 'm=')))


def mask(root, annotations=True, identifier=None, binary=True):
    """Rasterize a selected drawing layer on a common fixed coordinate grid."""
    from PIL import Image
    tree = copy.deepcopy(root)
    candidates = [element for element in tree.iter() if is_annotation(element)]
    chosen = [element for element in candidates
              if identifier is None or element.get('id') == identifier]
    descendants = {child for element in chosen for child in element.iter()}
    all_descendants = {child for element in candidates for child in element.iter()}
    for parent in list(tree.iter()):
        for element in list(parent):
            tag = element.tag.rsplit('}', 1)[-1]
            if tag in VISUAL:
                keep = element in descendants if annotations else element not in all_descendants
                if not keep:
                    parent.remove(element)
    tree.set('viewBox', '-200 -200 800 800')
    renderer.add_style(tree, 'background:none;background-color:transparent')
    with Image.open(io.BytesIO(renderer.render(tree, width=1600))) as image:
        alpha = image.convert('RGBA').getchannel('A')
        return alpha.point(lambda value: 255 if value > 8 else 0) if binary else alpha


def intersection(first, second):
    from PIL import ImageChops
    return ImageChops.multiply(first, second).histogram()[255]


def annotation_positions(root):
    contexts = renderer.annotation_contexts(root)
    result = {}
    fraction_index = 0
    for element in (element for element in root.iter() if is_annotation(element)):
        matrix = contexts[element][1]
        key = element.get('id')
        if element.tag == SVG + 'text':
            x, y, _ = renderer.annotation_text_origin(element, contexts)
        else:
            key = f'fraction-{fraction_index}'
            fraction_index += 1
            x = y = 0.
        result[key] = (renderer.transform_point(matrix, x, y), matrix)
    return result


@unittest.skipUnless(HAS_RENDERER, 'Install rendering requirements first')
class AnnotationPlacementTests(unittest.TestCase):
    def test_placement_reduces_overlap_with_symbol_wires_and_existing_text(self):
        original = schematic(OBSTACLES + ANNOTATIONS)
        before = clean(original, optimize_positions=False, bold_annotations=True)
        after = clean(original, bold_annotations=True)
        obstacles = mask(before, annotations=False)
        old_overlap = intersection(mask(before), obstacles)
        new_overlap = intersection(mask(after), obstacles)
        self.assertGreater(old_overlap, 100)
        self.assertLess(new_overlap, old_overlap * .3)
        # A source annotation cannot migrate to an unrelated far-away device.
        old_positions, new_positions = annotation_positions(before), annotation_positions(after)
        self.assertEqual(set(old_positions), set(new_positions))
        for key in old_positions:
            old, _ = old_positions[key]
            new, matrix = new_positions[key]
            # A count can also move slightly within its compact device block.
            self.assertLessEqual(math.dist(old, new), 120 if key.startswith('fraction-') else 200)
            self.assertAlmostEqual(matrix[1], 0, places=7)
            self.assertAlmostEqual(matrix[2], 0, places=7)
            self.assertGreater(matrix[0], 0)
            self.assertGreater(matrix[3], 0)
        for key in ('symbol', 'wire', 'existing-name', 'pin'):
            old = next(element for element in before.iter() if element.get('id') == key)
            new = next(element for element in after.iter() if element.get('id') == key)
            self.assertEqual(ET.tostring(old), ET.tostring(new))

    def test_count_only_collisions_are_resolved_without_hiding_labels(self):
        original = schematic(
            '<g><text id="a" class="annotate_drawing" x="150" y="150" font-size="16">nf=4</text></g>'
            '<g><text id="b" class="annotate_drawing" x="150" y="150" font-size="16">nf=8</text></g>')
        before = clean(original, show_wl=False, optimize_positions=False)
        after = clean(original, show_wl=False)
        before_overlap = intersection(mask(before, identifier='a'), mask(before, identifier='b'))
        after_overlap = intersection(mask(after, identifier='a'), mask(after, identifier='b'))
        self.assertGreater(before_overlap, 100)
        self.assertEqual(after_overlap, 0)
        self.assertEqual(sorted(''.join(element.itertext()) for element in after.iter()
                                if is_annotation(element)), ['nf=4', 'nf=8'])

    def test_placement_is_deterministic_and_independent_of_canvas_background(self):
        original = schematic(OBSTACLES + ANNOTATIONS)
        original.set('style', 'background-color:white')
        first = clean(original, annotation_color='#1255B0', annotation_background=False)
        repeat = clean(original, annotation_color='#1255B0', annotation_background=False)
        transparent = clean(original, annotation_color='#1255B0', annotation_background=False,
                            transparent_background=True)
        self.assertEqual(ET.tostring(first), ET.tostring(repeat))
        self.assertEqual(annotation_positions(first), annotation_positions(transparent))

    def test_grouping_follows_reversed_source_column_inside_rotated_parent(self):
        original = schematic(
            '<g transform="translate(250 150) rotate(90)">'
            '<text class="annotate_drawing" x="0" y="80">w=0.4u</text>'
            '<text class="annotate_drawing" x="0" y="60">l=60n</text>'
            '<text id="nf" class="annotate_drawing" x="0" y="40">fingers:4</text>'
            '<text id="m" class="annotate_drawing" x="0" y="20">totalM:8</text>'
            '<text id="other" class="annotate_drawing" x="20" y="40">fingers:2</text>'
            '</g>')
        after = clean(original)
        fraction = next(element for element in after.iter()
                        if element.get('class') == 'transistor_wl')
        counts = {element.get('id'): element for element in after.iter()
                  if element.get('id') in ('nf', 'm', 'other')}
        # The source column has decreasing y and becomes horizontal after the
        # parent rotation. Proximity after making labels upright is not ownership.
        group = fraction.get('data-annotation-group')
        self.assertIsNotNone(group)
        self.assertEqual(counts['nf'].get('data-annotation-group'), group)
        self.assertEqual(counts['m'].get('data-annotation-group'), group)
        self.assertNotEqual(counts['other'].get('data-annotation-group'), group)
        self.assertEqual(sorted(''.join(element.itertext()) for element in counts.values()),
                         ['m=8', 'nf=2', 'nf=4'])

    def test_nested_count_moves_in_drawing_coordinates_and_preserves_appearance(self):
        original = schematic(
            '<g transform="translate(160 140) rotate(270)" opacity="0.7" font-size="12">'
            '<text id="nf" class="annotate_drawing" text-anchor="end">'
            '<tspan dy="1em">fingers:4</tspan></text>'
            '<line class="wire_drawing" x1="-80" y1="-120" x2="-40" y2="-120" stroke="black"/></g>'
            '<rect id="obstacle" class="device_drawing" x="130" y="110" width="90" height="60" fill="black"/>')
        before = clean(original, show_wl=False, optimize_positions=False, annotation_color='#1255B0',
                       bold_annotations=True)
        after = clean(original, show_wl=False, annotation_color='#1255B0', bold_annotations=True)
        obstacles = mask(before, annotations=False)
        self.assertGreater(intersection(mask(before), obstacles), 0)
        self.assertLess(intersection(mask(after), obstacles), intersection(mask(before), obstacles))
        for tree in (before, after):
            count = next(element for element in tree.iter() if element.get('id') == 'nf')
            self.assertEqual(''.join(count.itertext()), 'nf=4')
            self.assertIn('#1255B0', count.get('style'))
            self.assertEqual(count.get('text-anchor'), 'end')
            peak_alpha = mask(tree, binary=False).getextrema()[1]
            self.assertAlmostEqual(peak_alpha, .7 * 255, delta=1)
        self.assertEqual(mask(before, annotations=False).tobytes(), mask(after, annotations=False).tobytes())

    def test_displaced_annotations_remain_inside_the_measured_crop(self):
        original = schematic(
            '<rect class="device_drawing" x="0" y="0" width="200" height="100" fill="black"/>'
            '<text class="annotate_drawing" x="70" y="5">w=0.4u</text>'
            '<text class="annotate_drawing" x="70" y="25">l=60n</text>'
            '<text id="nf" class="annotate_drawing" x="70" y="45" font-size="12">fingers:4</text>',
            box='0 0 200 200')
        after = clean(original, padding=0)
        drawing = mask(after)
        left, top, right, bottom = drawing.getbbox()
        # mask() uses a two-pixels-per-unit reference canvas beginning at -200.
        cx, cy, cw, ch = renderer.view_box(after)
        self.assertLessEqual(cx, left / 2 - 200 + .5)
        self.assertLessEqual(cy, top / 2 - 200 + .5)
        self.assertGreaterEqual(cx + cw, right / 2 - 200 - .5)
        self.assertGreaterEqual(cy + ch, bottom / 2 - 200 - .5)


if __name__ == '__main__':
    unittest.main()
