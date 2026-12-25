"""Regression coverage for independent export visibility and port colours."""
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
import Sch2PNG as renderer

FIXTURE = Path(__file__).parent / 'fixtures' / 'export_options.svg'
HAS_RENDERER = all(importlib.util.find_spec(name) is not None for name in ('PIL', 'resvg_py'))


def styles(element):
    return dict(part.split(':', 1) for part in element.get('style', '').split(';') if ':' in part)


class FilteringProvenanceTests(unittest.TestCase):
    def test_filter_provenance_record_is_accepted(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'metadata.tsv'
            path.write_text('number\tM0\nname\tnmos4\nfiltered\tnlAction=ignore\n', encoding='utf-8')
            self.assertEqual(renderer.read_instance_labels(path),
                             {'number': {'M0'}, 'name': {'nmos4'},
                              'filtered': {'nlAction=ignore'}})

    def test_unknown_filter_provenance_is_rejected(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'metadata.tsv'
            path.write_text('filtered\tnlAction=anything\n', encoding='utf-8')
            with self.assertRaisesRegex(ValueError, 'provenance'):
                renderer.read_instance_labels(path)

    def test_ignore_disabled_requires_database_filtered_input(self):
        for metadata in (None, {'number': set(), 'name': set()}, {'filtered': {'other'}}):
            with self.subTest(metadata=metadata):
                with self.assertRaisesRegex(ValueError, 'filtered export'):
                    renderer.clean(FIXTURE, show_wl=False, ignore_disabled=True,
                                   instance_labels=metadata)


@unittest.skipUnless(HAS_RENDERER, 'Install rendering requirements first')
class ExportOptionRenderingTests(unittest.TestCase):
    def test_finger_and_multiplier_switches_are_independent(self):
        fingers = {'finger-colon', 'finger-equal'}
        multipliers = {'multiplier-m', 'multiplier-total', 'multiplier-sim'}
        # Nearby m is superseded by totalM; simM is not a total multiplier.
        selected_multipliers = {'multiplier-total'}
        for show_fingers in (False, True):
            for show_multiplier in (False, True):
                with self.subTest(fingers=show_fingers, multiplier=show_multiplier):
                    root = renderer.clean(FIXTURE, show_wl=False,
                                          show_fingers=show_fingers,
                                          show_multiplier=show_multiplier).getroot()
                    ids = {element.get('id') for element in root.iter()}
                    self.assertEqual(ids & fingers, fingers if show_fingers else set())
                    self.assertEqual(ids & multipliers, selected_multipliers if show_multiplier else set())
                    self.assertNotIn('unrelated', ids)
                    kept = {element.get('id'): ''.join(element.itertext()) for element in root.iter()
                            if element.get('id') in fingers | multipliers}
                    if show_fingers:
                        self.assertEqual(kept['finger-colon'], 'nf=1')
                        self.assertEqual(kept['finger-equal'], 'nf=2')
                    if show_multiplier:
                        self.assertEqual(kept['multiplier-total'], 'm=8')

    def test_port_colours_are_independent_for_all_anchor_directions(self):
        instance_color, io_color = '#1155CC', '#CC5511'
        root = renderer.clean(FIXTURE, show_wl=False, io_color=io_color,
                              instance_port_color=instance_color).getroot()
        by_id = {element.get('id'): element for element in root.iter() if element.get('id')}
        for name in ('io-end-label', 'io-start-label', 'io-rotated-label'):
            self.assertEqual(styles(by_id[name])['fill'], io_color, name)
        for name in ('io-end-arrow', 'io-start-arrow', 'io-rotated-arrow'):
            self.assertEqual(styles(by_id[name])['fill'], io_color)
            self.assertEqual(styles(by_id[name])['stroke'], io_color)
        self.assertEqual(styles(by_id['instance-label'])['fill'], instance_color)
        self.assertEqual(styles(by_id['instance-pin'])['fill'], instance_color)
        self.assertEqual(styles(by_id['instance-pin'])['stroke'], instance_color)
        self.assertEqual(by_id['instance-pin'].get('width'), '4')
        self.assertEqual(styles(by_id['wire-label'])['fill'], '#135713')
        self.assertEqual(styles(by_id['junction'])['fill'], '#000000')
        self.assertEqual(styles(by_id['junction'])['stroke'], '#000000')
        self.assertEqual(styles(by_id['wire'])['stroke'], '#000000')

    def test_io_symbol_name_and_instance_colours_are_independent(self):
        instance_color, label_color = '#1155CC', '#228833'
        # The second case exercises classification when arrow and instance
        # colours match but I/O names need a different colour.
        for symbol_color in ('#CC5511', instance_color):
            with self.subTest(symbol_color=symbol_color):
                root = renderer.clean(FIXTURE, show_wl=False, io_color=symbol_color,
                                      io_label_color=label_color,
                                      instance_port_color=instance_color).getroot()
                by_id = {element.get('id'): element for element in root.iter() if element.get('id')}
                for name in ('io-end-label', 'io-start-label', 'io-rotated-label'):
                    self.assertEqual(styles(by_id[name])['fill'], label_color, name)
                for name in ('io-end-arrow', 'io-start-arrow', 'io-rotated-arrow'):
                    self.assertEqual(styles(by_id[name])['fill'], symbol_color, name)
                    self.assertEqual(styles(by_id[name])['stroke'], symbol_color, name)
                self.assertEqual(styles(by_id['instance-label'])['fill'], instance_color)
                self.assertEqual(styles(by_id['instance-pin'])['fill'], instance_color)
                self.assertEqual(styles(by_id['wire-label'])['fill'], '#135713')

    def test_none_io_name_colour_keeps_legacy_symbol_colour(self):
        root = renderer.clean(FIXTURE, show_wl=False, io_color='#CC5511',
                              io_label_color=None, instance_port_color='#1155CC').getroot()
        by_id = {element.get('id'): element for element in root.iter() if element.get('id')}
        for name in ('io-end-label', 'io-start-label', 'io-rotated-label'):
            self.assertEqual(styles(by_id[name])['fill'], '#CC5511')

    def test_invalid_io_name_colour_is_rejected(self):
        with self.assertRaisesRegex(ValueError, '[Cc]olou?r'):
            renderer.clean(FIXTURE, show_wl=False, io_label_color='green')

    def test_provenance_allows_already_filtered_input(self):
        tree = renderer.clean(FIXTURE, show_wl=False, ignore_disabled=True,
                              instance_labels={'filtered': {'nlAction=ignore'}})
        self.assertEqual(tree.getroot().tag, '{%s}svg' % renderer.SVG)

    def test_device_label_is_supported_for_model_name(self):
        metadata = {'number': set(), 'name': {'example_model'}}
        tree = renderer.clean(FIXTURE, show_wl=False, show_instance_name=True,
                              instance_labels=metadata)
        self.assertIn('model', {element.get('id') for element in tree.getroot().iter()})

    def test_cli_options_render_a_png(self):
        from PIL import Image
        with tempfile.TemporaryDirectory() as directory:
            output = Path(directory) / 'options.png'
            svg_output = Path(directory) / 'options.svg'
            with contextlib.redirect_stderr(io.StringIO()):
                renderer.main([str(FIXTURE), '--png', str(output), '--output', str(svg_output),
                               '--png-width', '600',
                               '--show-wl', 'false', '--show-fingers', 'true',
                               '--show-multiplier', 'true', '--instance-port-color', '#1155CC',
                               '--io-color', '#CC5511', '--io-label-color', '#228833',
                               '--text-scale', '0.8'])
            with Image.open(output) as image:
                self.assertEqual(image.width, 600)
                self.assertGreater(image.height, 0)
            by_id = {element.get('id'): element for element in ET.parse(svg_output).getroot().iter()
                     if element.get('id')}
            self.assertEqual(styles(by_id['io-end-label'])['fill'], '#228833')
            self.assertEqual(styles(by_id['io-end-arrow'])['fill'], '#CC5511')


if __name__ == '__main__':
    unittest.main()
