#!/usr/bin/env python3
"""Clean, colour and crop a Cadence schematic SVG without stretching it.

Install: python3 -m pip install resvg-py pillow
Interactive: python3 Sch2PNG.py
Command line: python3 Sch2PNG.py input.svg --output circuit.svg --png circuit.png

Without an input file, prompts collect the file and export options.
Press Enter to accept defaults. Defaults: W/L enabled, black I/O, padding 32, PNG beside the input with
the same base name. Use --output for an SVG copy or --stdout for XML output.

Use --show-wl true or --show-wl false to select W/L visibility.
Instance number/name options retain visible labels using --instance-labels metadata.
Fonts are loaded explicitly; use --font-file /path/to/font.ttf to override detection.
This is the background renderer for the Sch2PNG menu in Virtuoso.
Transistor labels are vertical W-over-L fractions with no units displayed.
Values are converted to micrometres; instance multiplicity is not applied.
Original junction dots, including their outlines, are scaled to 90%; I/O pins and labels default to black.
Cropping measures the rendered transparent drawing, including text, rotated
labels and stroke edges; padding is in SVG coordinate units. The viewBox changes
but all circuit coordinates and relative proportions stay unchanged.
"""
import argparse
from functools import lru_cache
import os
import shutil
import subprocess
import io
import math
from pathlib import Path
import re
import sys
import tempfile
import xml.etree.ElementTree as ET

SVG = 'http://www.w3.org/2000/svg'
ET.register_namespace('', SVG)
GEOMETRY = {'circle', 'ellipse', 'line', 'path', 'polygon', 'polyline', 'rect'}
KEEP_GEOMETRY = {'device_drawing', 'instance_drawing', 'pin_drawing',
                 'wire_drawing', 'annotate_drawing9'}
KEEP_TEXT = {'wire_label', 'pin_label', 'transistor_wl'}
RATIO = re.compile(r'(?:config\s+)?\d+(?:\.\d+)?\s*:\s*\d+(?:\.\d+)?', re.I)


def add_style(element, declarations):
    original = element.get('style', '').rstrip(';')
    element.set('style', (original + ';' if original else '') + declarations)


FONT_REQUEST = None


@lru_cache(maxsize=8)
def resolve_font(requested=None):
    """Load an actual font file, independently of the renderer's font discovery."""
    from PIL import ImageFont
    candidates = []
    if requested:
        path = Path(requested).expanduser()
        if not path.is_file():
            raise RuntimeError(f'Font file does not exist: {path}')
        candidates.append(path)
    else:
        # Optional portable font next to this script, then common installed fonts.
        candidates.extend([
            Path(__file__).resolve().parent / 'DejaVuSans.ttf',
            Path(__file__).resolve().parent / 'fonts' / 'DejaVuSans.ttf',
            Path('/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf'),
            Path('/usr/share/fonts/dejavu-sans-fonts/DejaVuSans.ttf'),
            Path('/usr/share/fonts/dejavu/DejaVuSans.ttf'),
            Path('/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf'),
            Path('/System/Library/Fonts/Supplemental/Arial.ttf'),
            Path('/Library/Fonts/Arial.ttf'),
            Path('/System/Library/Fonts/Helvetica.ttc'),
            Path(os.environ.get('WINDIR', 'C:/Windows')) / 'Fonts' / 'arial.ttf',
        ])
        if shutil.which('fc-match'):
            try:
                result = subprocess.run(['fc-match', '-f', '%{file}', 'sans-serif'],
                                        capture_output=True, text=True, timeout=10)
                if result.returncode == 0 and result.stdout.strip():
                    candidates.append(Path(result.stdout.strip()))
            except (OSError, subprocess.TimeoutExpired):
                pass
        # Support user fonts when Fontconfig is absent.
        for directory in (Path.home() / '.local/share/fonts',
                          Path.home() / '.fonts', Path.home() / 'Library/Fonts'):
            if directory.is_dir():
                candidates.extend(sorted(directory.rglob('*.ttf')))
                candidates.extend(sorted(directory.rglob('*.otf')))
    for path in candidates:
        if not path.is_file():
            continue
        try:
            family, _ = ImageFont.truetype(str(path), 24).getname()
            return str(path.resolve()), family
        except (OSError, ValueError):
            continue
    raise RuntimeError(
        'No usable font was found. Install DejaVu Sans, place DejaVuSans.ttf next '
        'to Sch2PNG.py, or pass --font-file /path/to/font.ttf.')


def prepare_fonts(root):
    """Normalize Cadence's Helvetica requests to the explicit loaded font."""
    path, family = resolve_font(FONT_REQUEST)
    for element in root.iter():
        if element.tag.rsplit('}', 1)[-1] in ('text', 'tspan'):
            element.set('font-family', family)
            # Cadence exports weight=50; normalize this to a valid CSS weight.
            if element.get('font-weight') == '50':
                element.set('font-weight', 'normal')
            add_style(element, f'font-family:{family}')
    return path, family


@lru_cache(maxsize=8)
def verify_font_rendering(path, family):
    """Refuse to write a silent text-free export if loading the font fails."""
    import resvg_py
    from PIL import Image
    probe = ET.Element('{%s}svg' % SVG, {'width': '180', 'height': '50'})
    text = ET.SubElement(probe, '{%s}text' % SVG, {
        'x': '4', 'y': '36', 'font-family': family, 'font-size': '28'})
    text.text = 'W/L 0.56'
    data = resvg_py.svg_to_bytes(
        svg_string=ET.tostring(probe, encoding='unicode'),
        font_files=[path], skip_system_fonts=True,
        font_family=family, sans_serif_family=family)
    with Image.open(io.BytesIO(data)) as image:
        if image.convert('RGBA').getchannel('A').getbbox() is None:
            raise RuntimeError(f'The SVG renderer could not draw text with {path}. '
                               'Try another font using --font-file.')


def view_box(root):
    try:
        box = tuple(map(float, root.get('viewBox', '').replace(',', ' ').split()))
    except ValueError as exc:
        raise ValueError('Invalid SVG viewBox') from exc
    if len(box) != 4 or not all(map(math.isfinite, box)) or min(box[2:]) <= 0:
        raise ValueError('SVG needs a finite viewBox with positive width and height')
    return box


def temporary_viewport(root):
    """Share the drawing, but give the temporary SVG independent attributes."""
    page = ET.Element(root.tag, root.attrib)
    page.text = root.text
    page.extend(root)
    return page


def render(root, *, width=None, height=None, **options):
    """Render at the native pixel size of a temporary SVG viewport."""
    try:
        import resvg_py
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError('Install dependencies: python3 -m pip install resvg-py pillow') from exc
    path, family = resolve_font(FONT_REQUEST)
    verify_font_rendering(path, family)
    # Older resvg-py builds scale the artwork with width= but keep the original
    # bitmap size. Set both dimensions in the SVG and omit renderer overrides.
    # Only change the temporary root, so PNG resolution cannot alter the SVG.
    canvas = temporary_viewport(root)
    _, _, w, h = view_box(root)
    if width is None:
        width = max(1, round(w if height is None else height * w / h))
    if height is None:
        height = max(1, round(width * h / w))
    canvas.set('width', str(width))
    canvas.set('height', str(height))
    canvas.set('preserveAspectRatio', 'xMidYMid meet')
    data = resvg_py.svg_to_bytes(
        svg_string=ET.tostring(canvas, encoding='unicode'),
        font_files=[path], skip_system_fonts=True,
        font_family=family, sans_serif_family=family,
        serif_family=family, monospace_family=family, **options)
    with Image.open(io.BytesIO(data)) as image:
        if image.size != (width, height):
            raise RuntimeError(f'Renderer returned {image.size}, expected {(width, height)}')
    return data


def crop_to_drawing(root, padding):
    try:
        from PIL import Image
    except ImportError as exc:
        raise RuntimeError('Install dependencies: python3 -m pip install resvg-py pillow') from exc
    x, y, width, height = view_box(root)
    right, bottom = x + width, y + height
    # Generated labels can be completely outside the old viewport after
    # collision avoidance. Include their known extents before the first
    # raster probe; an edge-touch test cannot discover invisible content.
    root_matrix = parse_transform(root.get('transform', ''))
    for label in root:
        if 'transistor_wl' not in label.get('class', '').split():
            continue
        bounds = tuple(map(float, label.get('data-bounds', '').split()))
        if len(bounds) != 4 or not all(map(math.isfinite, bounds)):
            raise ValueError('Invalid generated W/L label bounds')
        corners = [transform_point(root_matrix, px, py)
                   for px in (bounds[0], bounds[2]) for py in (bounds[1], bounds[3])]
        x = min(x, min(p[0] for p in corners) - 2)
        y = min(y, min(p[1] for p in corners) - 2)
        right = max(right, max(p[0] for p in corners) + 2)
        bottom = max(bottom, max(p[1] for p in corners) + 2)
    width, height = right - x, bottom - y
    probe = temporary_viewport(root)
    add_style(probe, 'background:none;background-color:transparent')
    # If a stroke or label reaches the page edge, measure again on a larger
    # page. Never accept a bounding box that might already have been clipped.
    for border in (0, 0.1, 0.5, 1.0):
        extra = border * max(width, height)
        w, h = width + 2 * extra, height + 2 * extra
        scale = min(2.0, 6000 / max(w, h))
        pw, ph = math.ceil(w * scale), math.ceil(h * scale)
        # Round the viewport out to whole pixels at one uniform scale. The
        # viewBox then fits exactly, with no centring offsets to undo.
        origin_x, origin_y = x - extra, y - extra
        probe.set('viewBox', f'{origin_x} {origin_y} {pw / scale} {ph / scale}')
        data = render(probe, width=pw, height=ph)
        with Image.open(io.BytesIO(data)) as image:
            bounds = image.getchannel('A').getbbox()
        if bounds is None:
            raise ValueError('No visible circuit found')
        left, top, right, bottom = bounds
        if left > 0 and top > 0 and right < pw and bottom < ph:
            break
    else:
        raise ValueError('Drawing still touches the measurement boundary. Check the SVG viewBox.')
    # One measurement pixel of safety plus the requested white margin.
    margin = padding + 1 / scale
    new_x = origin_x + left / scale - margin
    new_y = origin_y + top / scale - margin
    new_width = (right - left) / scale + 2 * margin
    new_height = (bottom - top) / scale + 2 * margin
    root.set('viewBox', ' '.join(f'{v:.6f}' for v in
                              (new_x, new_y, new_width, new_height)))
    root.set('width', f'{new_width:.6f}')
    root.set('height', f'{new_height:.6f}')



NUMBER = r'[+-]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][+-]?\d+)?'
IDENTITY = (1., 0., 0., 1., 0., 0.)


def matrix_multiply(left, right):
    """Compose SVG affine matrices: the right matrix acts first."""
    a, b, c, d, e, f = left
    g, h, i, j, k, l = right
    result = (a*g + c*h, b*g + d*h, a*i + c*j, b*i + d*j,
              a*k + c*l + e, b*k + d*l + f)
    if not all(map(math.isfinite, result)):
        raise ValueError('SVG transform exceeds the supported numeric range')
    return result


def transform_point(matrix, x, y):
    a, b, c, d, e, f = matrix
    result = (a*x + c*y + e, b*x + d*y + f)
    if not all(map(math.isfinite, result)):
        raise ValueError('SVG coordinates must be finite')
    return result


def parse_transform(value):
    """Parse the SVG matrix/translate/scale/rotate/skew transform attribute."""
    result, position = IDENTITY, 0
    for match in re.finditer(r'([A-Za-z]+)\s*\(([^()]*)\)', value):
        if value[position:match.start()].strip(' ,\t\r\n'):
            raise ValueError(f'Invalid SVG transform: {value}')
        name, arguments = match.groups()
        if not re.fullmatch(rf'\s*{NUMBER}(?:[\s,]+{NUMBER})*\s*', arguments):
            raise ValueError(f'Invalid SVG transform: {value}')
        numbers = [float(number) for number in re.findall(NUMBER, arguments)]
        if not all(map(math.isfinite, numbers)):
            raise ValueError('SVG transform values must be finite')
        if name == 'matrix' and len(numbers) == 6:
            operation = tuple(numbers)
        elif name == 'translate' and len(numbers) in (1, 2):
            operation = (1., 0., 0., 1., numbers[0], numbers[1] if len(numbers) == 2 else 0.)
        elif name == 'scale' and len(numbers) in (1, 2):
            operation = (numbers[0], 0., 0., numbers[-1], 0., 0.)
        elif name == 'rotate' and len(numbers) in (1, 3):
            angle = math.radians(numbers[0] % 360)
            c, s = math.cos(angle), math.sin(angle)
            operation = (c, s, -s, c, 0., 0.)
            if len(numbers) == 3:
                cx, cy = numbers[1:]
                operation = matrix_multiply((1., 0., 0., 1., cx, cy),
                    matrix_multiply(operation, (1., 0., 0., 1., -cx, -cy)))
        elif name in ('skewX', 'skewY') and len(numbers) == 1:
            tangent = math.tan(math.radians(numbers[0] % 180))
            operation = ((1., 0., tangent, 1., 0., 0.) if name == 'skewX'
                         else (1., tangent, 0., 1., 0., 0.))
        else:
            raise ValueError(f'Unsupported SVG transform: {value}')
        result = matrix_multiply(result, operation)
        position = match.end()
    if value[position:].strip(' ,\t\r\n'):
        raise ValueError(f'Invalid SVG transform: {value}')
    return result


def annotation_contexts(root):
    """Map each element to its parent and transform into root-local units."""
    contexts = {}
    def visit(parent, matrix):
        for child in parent:
            combined = matrix_multiply(matrix, parse_transform(child.get('transform', '')))
            contexts[child] = (parent, combined)
            visit(child, combined)
    # Root transforms are inherited by generated root children too. Do not
    # apply them a second time when moving a label into the root container.
    visit(root, IDENTITY)
    return contexts


def effective_text_anchor(element, contexts):
    """Resolve the small inherited SVG property used by W/L placement.

    Inline text-anchor declarations override presentation attributes. This
    intentionally does not attempt to evaluate stylesheets or CSS selectors.
    """
    current = element
    while current is not None:
        value = current.get('text-anchor')
        inline, important = None, False
        for declaration in current.get('style', '').split(';'):
            property_name, separator, candidate = declaration.partition(':')
            if separator and property_name.strip().lower() == 'text-anchor':
                candidate = candidate.strip()
                is_important = bool(re.search(r'!\s*important\s*$', candidate, re.I))
                if inline is None or is_important or not important:
                    inline = re.sub(r'!\s*important\s*$', '', candidate, flags=re.I).strip()
                    important = is_important
        if inline is not None:
            value = inline
        if value is not None:
            value = value.strip().lower()
            if value in ('start', 'middle', 'end'):
                return value
            if value == 'initial':
                return 'start'
            if value not in ('inherit', 'unset'):
                raise ValueError(f'Unsupported W/L text-anchor: {value!r}')
        current = contexts.get(current, (None, None))[0]
    return 'start'


def transistor_labels(root):
    """Build W/L fractions without discarding source coordinate transforms.

    Only numeric MOS w=/l= annotations are supported. Pair within one parent
    and annotation column; never combine dimensions from unrelated groups.
    """
    from decimal import Decimal, DecimalException, localcontext
    pattern = re.compile(rf'^([wl])\s*=\s*({NUMBER})\s*([numµμp]?)\s*(?:m)?$', re.I)
    factors = {'': Decimal('1e6'), 'm': Decimal('1000'),
               'u': Decimal(1), 'µ': Decimal(1), 'μ': Decimal(1),
               'n': Decimal('0.001'), 'p': Decimal('0.000001')}
    contexts = annotation_contexts(root)
    params = []
    for element in root.iter('{%s}text' % SVG):
        if 'annotate_drawing' not in element.get('class', '').split():
            continue
        annotation = ''.join(element.itertext()).strip()
        if not re.match(r'^[wl]\s*=', annotation, re.I):
            continue
        match = pattern.fullmatch(annotation)
        if not match:
            raise ValueError(f'Unsupported or malformed MOS dimension: {annotation!r}. '
                             'Use numeric W/L values or disable W/L fractions.')
        axis, value, unit = match.groups()
        if len(value) > 64:
            raise ValueError('MOS dimension exceeds the supported numeric range')
        try:
            with localcontext() as context:
                context.prec = 80
                microns = Decimal(value) * factors[unit.lower()]
        except DecimalException as exc:
            raise ValueError(f'Invalid MOS dimension: {annotation!r}') from exc
        if not microns.is_finite() or microns <= 0:
            raise ValueError('MOS dimensions must be positive and finite')
        # Bound fixed-point output before formatting, rather than attempting
        # to allocate a label containing millions of zeros for hostile input.
        if abs(microns.adjusted()) > 100:
            raise ValueError('MOS dimension exceeds the supported numeric range')
        try:
            x, y = float(element.get('x', '0')), float(element.get('y', '0'))
        except ValueError as exc:
            raise ValueError('W/L annotations need numeric x/y positions') from exc
        if not math.isfinite(x) or not math.isfinite(y):
            raise ValueError('W/L annotation positions must be finite')
        parent, matrix = contexts[element]
        params.append((element, axis.lower(), microns, parent, matrix, x, y,
                       effective_text_anchor(element, contexts)))
    labels, used, placements = [], set(), []
    for width, axis, w, parent, matrix, x, y, anchor in params:
        if axis != 'w':
            continue
        candidates = [(length, l) for length, a, l, other_parent, other_matrix, lx, ly, other_anchor in params
                      if a == 'l' and parent is other_parent and matrix == other_matrix
                      and x == lx and anchor == other_anchor
                      and abs(y - ly) <= 30]
        if len(candidates) != 1 or id(candidates[0][0]) in used:
            raise ValueError('Ambiguous W/L annotations; cannot label safely')
        length, l = candidates[0]
        used.add(id(length))
        # Avoid Decimal.normalize()'s ambient precision rounding.
        def display(value):
            text = format(value, 'f')
            return text.rstrip('0').rstrip('.') if '.' in text else text
        numerator, denominator = display(w), display(l)
        font_size = 24
        fraction_width = max(len(numerator), len(denominator)) * font_size * 0.75 + 8
        direction = {'start': 1, 'middle': 0, 'end': -1}[anchor]
        center = x + direction * (fraction_width / 2 + 3)
        label_matrix = matrix_multiply(matrix, (1., 0., 0., 1., center, y))
        label = ET.Element('{%s}g' % SVG, {
            'class': 'transistor_wl', 'data-width': numerator, 'data-length': denominator,
            'data-box-width': str(fraction_width)})
        for value, baseline in ((numerator, -8), (denominator, 25)):
            text = ET.SubElement(label, '{%s}text' % SVG, {
                'x': '0', 'y': str(baseline), 'text-anchor': 'middle',
                'font-family': 'Helvetica', 'font-size': str(font_size),
                'style': 'fill:#222222;stroke:none;white-space:pre'})
            text.text = value
        ET.SubElement(label, '{%s}line' % SVG, {
            'x1': str(-fraction_width / 2), 'x2': str(fraction_width / 2),
            'y1': '0', 'y2': '0', 'style': 'stroke:#222222;stroke-width:1.8;fill:none'})
        labels.append(label)
        placements.append((label, label_matrix, fraction_width))
    if len(used) != sum(axis == 'l' for _, axis, *_ in params):
        raise ValueError('A transistor L has no matching W')
    if not labels:
        print('No W/L annotations found. Exporting without fractions.', file=sys.stderr)
        return []
    # Move collisions in root coordinates while retaining rotation/scale.
    occupied = []
    for label, matrix, width in sorted(placements, key=lambda entry: (entry[1][5], entry[1][4])):
        corners = [transform_point(matrix, x, y)
                   for x in (-width / 2 - 4, width / 2 + 4) for y in (-36, 34)]
        left, right = min(p[0] for p in corners), max(p[0] for p in corners)
        top, bottom = min(p[1] for p in corners), max(p[1] for p in corners)
        offset = 0.
        for _ in range(len(occupied) + 1):
            conflicts = [bounds for bounds in occupied
                         if left < bounds[2] + 6 and right + 6 > bounds[0]
                         and top + offset < bounds[3] + 4 and bottom + offset + 4 > bounds[1]]
            if not conflicts:
                break
            offset = min(bounds[1] for bounds in conflicts) - bottom - 8
        shifted = (*matrix[:5], matrix[5] + offset)
        label.set('transform', 'matrix(' + ' '.join(f'{v:.12g}' for v in shifted) + ')')
        label.set('data-x', f'{shifted[4]:.12g}')
        label.set('data-y', f'{shifted[5]:.12g}')
        bounds = (left, top + offset, right, bottom + offset)
        label.set('data-bounds', ' '.join(f'{v:.12g}' for v in bounds))
        occupied.append(bounds)
    return labels


def read_instance_labels(path):
    """Read explicit Virtuoso instance identities; never infer them from spelling.

    Each UTF-8 TSV record is ``number<TAB>M0`` or ``name<TAB>nmos4``.
    A blank file represents a schematic with no instances.
    """
    labels = {'number': set(), 'name': set()}
    for line_number, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), 1):
        parts = line.split('\t')
        if (len(parts) != 2 or parts[0] not in labels or not parts[1].strip()
                or any(ord(char) < 32 or ord(char) == 127 for char in parts[1])):
            raise ValueError(
                f'Invalid instance label record on line {line_number}: '
                'expected number<TAB>label or name<TAB>label')
        labels[parts[0]].add(parts[1].strip())
    return labels


def is_instance_annotation(classes):
    """Restrict optional labels to Cadence annotation/instance drawing layers."""
    return bool(classes & {'device_annotate', 'instance_label', 'instance_name',
                           'instance_drawing'}) or any(
        re.fullmatch(r'annotate_drawing\d*', name) for name in classes)


def clean(source, thickness=3.5, padding=32, io_color='#000000', show_wl=True,
          *, show_instance_number=False, show_instance_name=False, instance_labels=None):
    if not math.isfinite(thickness) or not math.isfinite(padding) or thickness <= 0 or padding < 0:
        raise ValueError('Line width must be positive and padding nonnegative')
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', io_color):
        raise ValueError('I/O colour must be a six-digit hex colour, e.g. #0066A6')
    if (show_instance_number or show_instance_name) and instance_labels is None:
        raise ValueError('Instance labels need --instance-labels metadata from Virtuoso '
                         'or a TSV file listing number/name values.')
    identities = instance_labels or {'number': set(), 'name': set()}
    selected_labels = set()
    if show_instance_number:
        selected_labels.update(identities['number'])
    if show_instance_name:
        selected_labels.update(identities['name'])
    tree = ET.parse(source)
    root = tree.getroot()
    if root.tag != '{%s}svg' % SVG:
        raise ValueError('Input must be an SVG document')
    labels = transistor_labels(root) if show_wl else []
    for parent in list(root.iter()):
        for element in list(parent):
            tag = element.tag.rsplit('}', 1)[-1]
            classes = set(element.get('class', '').split())
            if tag in GEOMETRY:
                keep = bool(classes & KEEP_GEOMETRY)
            elif tag == 'text':
                content = ''.join(element.itertext()).strip()
                keep = (bool(classes & KEEP_TEXT)
                        or (is_instance_annotation(classes) and content in selected_labels)
                        or ('text_drawing' in classes and bool(RATIO.fullmatch(content))))
            else:
                continue
            if not keep:
                parent.remove(element)
                continue
            if tag in GEOMETRY:
                add_style(element, f'stroke-width:{thickness};vector-effect:none')
            if tag == 'text' and 'pin_label' in classes:
                add_style(element, f'fill:{io_color};stroke:none')
            if tag == 'circle' and 'wire_drawing' in classes:
                element.set('r', f"{float(element.get('r')) * 0.9:g}")
                add_style(element, f'stroke-width:{thickness * 0.9:g};stroke:#000000;fill:#000000')
            if 'pin_drawing' in classes:
                add_style(element, f'stroke:{io_color};fill:{io_color};stroke-width:0.8')
                if tag == 'rect':
                    # Keep pin centres fixed while shrinking square markers.
                    cx = float(element.get('x')) + float(element.get('width')) / 2
                    cy = float(element.get('y')) + float(element.get('height')) / 2
                    element.set('x', f'{cx-2:g}')
                    element.set('y', f'{cy-2:g}')
                    element.set('width', '4')
                    element.set('height', '4')
                    add_style(element, 'stroke:#000000;fill:#000000')
            if 'annotate_drawing9' in classes:

                # Cadence's top-level I/O port arrows.
                add_style(element, f'stroke:{io_color};fill:{io_color}')
    root.extend(labels)
    # Use exactly the same text layout for measurement, SVG and PNG.
    prepare_fonts(root)
    root.set('preserveAspectRatio', 'xMidYMid meet')
    crop_to_drawing(root, padding)
    return tree


DEFAULTS = {
    'png_width': 4400, 'line_width': 3.5, 'padding': 32,
    'io_color': '#000000', 'show_wl': 'true',
    'show_instance_number': 'false', 'show_instance_name': 'false',
}


def ask(label, default=None, convert=str, valid=None, hint='Invalid value.'):
    """Prompt on stderr so extension/XML stdout stays clean; retry bad values."""
    while True:
        suffix = f' [{default}]' if default is not None else ''
        print(f'{label}{suffix}: ', end='', file=sys.stderr, flush=True)
        raw = input().strip()
        if not raw and default is not None:
            raw = str(default)
        try:
            value = convert(raw)
            if not raw or (valid is not None and not valid(value)):
                raise ValueError
            return value
        except (ValueError, TypeError, OverflowError):
            print(hint, file=sys.stderr)


def prompt_path(value):
    # Accept pasted paths wrapped in matching single or double quotes.
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ('"', "'"):
        value = value[1:-1]
    return Path(value).expanduser()


def yes_no(value):
    answers = {'y': 'true', 'yes': 'true', 'true': 'true',
               'n': 'false', 'no': 'false', 'false': 'false'}
    try:
        return answers[value.lower()]
    except KeyError as exc:
        raise ValueError from exc


def interactive_options(args):
    print('Schematic export tool — press Enter to accept a default.', file=sys.stderr)
    args.input = ask('Raw Cadence SVG file', convert=prompt_path,
                     valid=lambda p: p.is_file() and p.suffix.lower() == '.svg',
                     hint='Enter the path to an existing raw .svg file.')
    if args.show_wl is None:
        args.show_wl = ask('Show transistor W/L fractions? (y/n)', 'y', yes_no,
                           hint='Enter y or n.')
    if args.show_instance_number is None:
        args.show_instance_number = ask('Include instance numbers (M0/I3)? (y/n)', 'n', yes_no,
                                        hint='Enter y or n.')
    if args.show_instance_name is None:
        args.show_instance_name = ask('Include cell/model names (nmos4)? (y/n)', 'n', yes_no,
                                      hint='Enter y or n.')
    if (args.show_instance_number == 'true' or args.show_instance_name == 'true') and args.instance_labels is None:
        args.instance_labels = ask('Instance labels TSV file', convert=prompt_path,
                                   valid=lambda p: p.is_file(),
                                   hint='Enter an existing TSV with number/name and label columns.')
    if args.line_width is None:
        args.line_width = ask('Wire thickness (SVG units)', DEFAULTS['line_width'], float,
                              lambda v: math.isfinite(v) and v > 0,
                              'Enter a positive finite number.')
    if args.padding is None:
        args.padding = ask('Crop margin (SVG units)', DEFAULTS['padding'], float,
                           lambda v: math.isfinite(v) and v >= 0,
                           'Enter a nonnegative finite number.')
    if args.io_color is None:
        args.io_color = ask('I/O pin colour (#RRGGBB)', DEFAULTS['io_color'],
                            valid=lambda v: bool(re.fullmatch(r'#[0-9a-fA-F]{6}', v)),
                            hint='Enter a colour such as #91C9E8.')
    # Explicit output options supplied with the command take precedence.
    if args.output is None and args.png is None and not args.stdout and args.extension_mode != 'true':
        formats = ask('Output format (svg/png/both)', 'png', str.lower,
                      lambda v: v in ('svg', 'png', 'both'),
                      'Enter svg, png or both.')
        directory = ask('Output directory', str(args.input.parent), prompt_path,
                        lambda p: not p.exists() or p.is_dir(),
                        'Enter a directory path, not an existing file.')
        stem = ask('Output base name (without extension)', args.input.stem,
                   valid=lambda v: v not in ('.', '..') and '/' not in v and chr(92) not in v,
                   hint='Enter a filename without directory separators.')
        if formats in ('svg', 'both'):
            args.output = directory / (stem + '.svg')
        if formats in ('png', 'both'):
            args.png = directory / (stem + '.png')
    if args.png is not None and args.png_width is None:
        args.png_width = ask('PNG width (pixels)', DEFAULTS['png_width'], int,
                             lambda v: v > 0, 'Enter a positive whole number.')
    return args


def save_atomic(path, data):
    """Publish complete bytes while preserving the destination on write failure."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, prefix='.Sch2PNG-', delete=False) as fp:
        stage = Path(fp.name)
        try:
            fp.write(data)
            fp.close()
            os.replace(stage, path)
        finally:
            stage.unlink(missing_ok=True)


def save_png(path, data):
    save_atomic(path, data)


def save_svg(path, tree):
    save_atomic(path, ET.tostring(tree.getroot(), encoding='utf-8', xml_declaration=True))


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('input', type=Path, nargs='?',
                        help='Raw SVG input; omit to answer interactive prompts')
    parser.add_argument('--output', type=Path, help='Output SVG path')
    parser.add_argument('--png', type=Path, help='Output PNG path')
    parser.add_argument('--png-width', type=int, help='PNG width (default: 4400)')
    parser.add_argument('--line-width', type=float, help='Wire thickness (default: 3.5)')
    parser.add_argument('--padding', type=float, help='Crop margin (default: 32)')
    parser.add_argument('--io-color', help='I/O pin and label colour (default: #000000)')
    parser.add_argument('--font-file', type=Path,
                        help='Optional .ttf/.otf/.ttc font file; otherwise detect an installed font')
    parser.add_argument('--show-wl', choices=('true', 'false'),
                        help='Show transistor W/L fractions (default: true)')
    parser.add_argument('--show-instance-number', choices=('true', 'false'),
                        help='Retain instance identifiers such as M0/I3 (default: false)')
    parser.add_argument('--show-instance-name', choices=('true', 'false'),
                        help='Retain cell/model names such as nmos4 (default: false)')
    parser.add_argument('--instance-labels', type=Path,
                        help='UTF-8 TSV: number<TAB>M0 or name<TAB>nmos4; required for instance labels')
    parser.add_argument('--stdout', action='store_true',
                        help='Write SVG to stdout instead of default PNG export')
    parser.add_argument('--extension-mode', choices=('true', 'false'), default='false',
                        help=argparse.SUPPRESS)
    parser.add_argument('--id', action='append', default=[])
    parser.add_argument('--selected-nodes', action='append', default=[])
    parser.add_argument('--tab')
    args = parser.parse_args(argv)
    try:
        if args.input is None:
            args = interactive_options(args)
    except EOFError:
        parser.exit(1, '\nNo input received. Run in a terminal or provide an SVG filename and options.\n')
    except KeyboardInterrupt:
        parser.exit(130, '\nCancelled.\n')
    for name, value in DEFAULTS.items():
        if getattr(args, name) is None:
            setattr(args, name, value)
    for name in ('input', 'output', 'png', 'instance_labels'):
        if getattr(args, name) is not None:
            setattr(args, name, getattr(args, name).expanduser())
    if args.output is None and args.png is None and not args.stdout and args.extension_mode != 'true':
        args.png = args.input.with_suffix('.png')
    if not args.input.is_file():
        parser.error(f'Input file does not exist: {args.input}')
    if args.png_width <= 0:
        parser.error('--png-width must be positive')
    if not math.isfinite(args.line_width) or args.line_width <= 0:
        parser.error('--line-width must be a positive finite number')
    if not math.isfinite(args.padding) or args.padding < 0:
        parser.error('--padding must be a nonnegative finite number')
    if (args.show_instance_number == 'true' or args.show_instance_name == 'true') and args.instance_labels is None:
        parser.error('--instance-labels is required when including instance numbers or names')
    paths = [p.resolve() for p in (args.input, args.output, args.png, args.instance_labels) if p]
    if len(paths) != len(set(paths)):
        parser.error('Input, instance metadata, SVG output and PNG output must have different paths')
    global FONT_REQUEST
    FONT_REQUEST = str(args.font_file.expanduser()) if args.font_file else None
    try:
        identities = read_instance_labels(args.instance_labels) if args.instance_labels else None
        font_path, family = resolve_font(FONT_REQUEST)
        print(f'Font: {family} ({font_path})', file=sys.stderr)
        tree = clean(args.input, args.line_width, args.padding, args.io_color,
                     show_wl=args.show_wl == 'true',
                     show_instance_number=args.show_instance_number == 'true',
                     show_instance_name=args.show_instance_name == 'true',
                     instance_labels=identities)
        if args.png:
            data = render(tree.getroot(), background='#ffffff', width=args.png_width)
            save_png(args.png, data)
            print(f'Saved PNG: {args.png.resolve()}', file=sys.stderr)
        if args.output:
            save_svg(args.output, tree)
            print(f'Saved SVG: {args.output.resolve()}', file=sys.stderr)
        elif args.stdout or args.extension_mode == 'true':
            tree.write(sys.stdout.buffer, encoding='utf-8', xml_declaration=True)
    except ImportError as exc:
        parser.exit(1, f'Missing Python module ({exc}). Install dependencies with:\n'
                    f'  "{sys.executable}" -m pip install resvg-py pillow\n')
    except (RuntimeError, ValueError, OSError, ET.ParseError) as exc:
        parser.exit(1, f'Error: {exc}\n')


if __name__ == '__main__':
    main()
