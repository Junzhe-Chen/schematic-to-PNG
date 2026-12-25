"""W/L regression cases based on Cadence export syntax, with synthetic data."""
import importlib.util
import io
from pathlib import Path
import sys
import unittest
import xml.etree.ElementTree as ET

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
import Sch2PNG as renderer

FIXTURE = Path(__file__).parent / 'fixtures' / 'wl_cadence_annotations.svg'
HAS_RENDERER = all(importlib.util.find_spec(name) is not None for name in ('PIL', 'resvg_py'))


def svg(content):
    return ET.fromstring(f'<svg xmlns="{renderer.SVG}" viewBox="0 0 500 500">{content}</svg>')


class CadenceAnnotationTests(unittest.TestCase):
    def test_unpaired_capacitor_width_expression_is_ignored(self):
        root = svg('<text class="annotate_drawing" x="100" y="100">w:pPar(cap_width)</text>'
                   '<text class="annotate_drawing" x="10" y="20">w=1u</text>'
                   '<text class="annotate_drawing" x="10" y="32">l:60n</text>')
        labels = renderer.transistor_labels(root)
        self.assertEqual(len(labels), 1)
        self.assertEqual(labels[0].get('data-length'), '0.06')

    def test_colon_dimensions_and_individual_rotations_pair(self):
        labels = renderer.transistor_labels(ET.parse(FIXTURE).getroot())
        self.assertEqual([(label.get('data-width'), label.get('data-length')) for label in labels],
                         [('1', '0.06'), ('1', '0.06'), ('0.2', '0.06')])
        # The capacitor's lone w: must not generate a transistor fraction.
        self.assertEqual(len(labels), 3)

    def test_tspan_baseline_is_preserved(self):
        root = ET.parse(FIXTURE).getroot()
        first = renderer.transistor_labels(root)[0]
        # rotate(270) maps the first tspan's dy=1em onto +12 in root x.
        self.assertAlmostEqual(float(first.get('data-x')), 135)
        matrix = renderer.parse_transform(first.get('transform'))
        self.assertAlmostEqual(matrix[0], 1)
        self.assertAlmostEqual(matrix[1], 0)
        self.assertAlmostEqual(matrix[2], 0)
        self.assertAlmostEqual(matrix[3], 1)

    def test_different_serializations_of_same_column_match(self):
        root = svg('<text class="annotate_drawing" x="10" y="20" transform="translate(100 200)">w=1u</text>'
                   '<text class="annotate_drawing" transform="translate(110 243)">l:60n</text>')
        labels = renderer.transistor_labels(root)
        self.assertEqual(len(labels), 1)
        self.assertEqual(labels[0].get('data-length'), '0.06')

    def test_scaled_column_uses_local_spacing(self):
        root = svg('<text class="annotate_drawing" transform="translate(100 100) scale(2)">w=1u</text>'
                   '<text class="annotate_drawing" transform="translate(100 146) scale(2)">l:60n</text>')
        self.assertEqual(len(renderer.transistor_labels(root)), 1)

    def test_multiple_compatible_lengths_remain_an_error(self):
        root = svg('<text class="annotate_drawing" transform="translate(100 100) rotate(270)">w=1u</text>'
                   '<text class="annotate_drawing" transform="translate(123 100) rotate(270)">l:60n</text>'
                   '<text class="annotate_drawing" transform="translate(77 100) rotate(270)">l:80n</text>')
        with self.assertRaisesRegex(ValueError, '2 compatible L'):
            renderer.transistor_labels(root)

    def test_different_orientation_is_not_paired(self):
        root = svg('<text class="annotate_drawing" transform="translate(100 100) rotate(270)">w=1u</text>'
                   '<text class="annotate_drawing" transform="translate(123 100)">l:60n</text>')
        with self.assertRaisesRegex(ValueError, '0 compatible L'):
            renderer.transistor_labels(root)

    @unittest.skipUnless(HAS_RENDERER, 'Install rendering requirements first')
    def test_mixed_annotations_render(self):
        from PIL import Image
        tree = renderer.clean(FIXTURE)
        with Image.open(io.BytesIO(renderer.render(tree.getroot(), width=900))) as image:
            self.assertEqual(image.width, 900)
            self.assertIsNotNone(image.getchannel('A').getbbox())


if __name__ == '__main__':
    unittest.main()
