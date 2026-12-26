#!/usr/bin/env python3
"""Clean, colour and crop a Cadence schematic SVG without stretching it.

Install: python3 -m pip install resvg-py pillow
Interactive: python3 Sch2PNG.py
Command line: python3 Sch2PNG.py input.svg --output circuit.svg --png circuit.png

Without an input file, prompts collect the file and export options.
Press Enter to accept defaults. Defaults: W/L enabled, blue annotations, vermilion I/O arrows,
dark port names, padding 32, PNG beside the input with
the same base name. Use --output for an SVG copy or --stdout for XML output.

Use --show-wl true or --show-wl false to select W/L visibility.
Instance number/name options retain visible labels using --instance-labels metadata.
Fonts are loaded explicitly; use --font-file /path/to/font.ttf to override detection.
This is the background renderer for the Sch2PNG menu in Virtuoso.
Transistor labels are upright vertical W-over-L fractions; units are optional.
W/L, nf and m stay upright when components are rotated or mirrored.
Values are converted to micrometres; instance multiplicity is not applied.
Use --show-wl-units true to append units, with nm for each value below 1 micrometre.
Finger and total multiplier annotations become nf= and m= without changing W/L values.
Use --show-component-values true to retain displayed resistor/capacitor values.
Use --hide-body true to hide recognized MOSFET body connections in the drawing.
Use --show-ports-on-node true to attach I/O symbols to matching named wire ends.
Power names containing vdd/vss are skipped unless --ignore-power-port false.
Annotations move locally to reduce overlap with the drawing and each other.
Use --optimize-annotations false to retain the previous annotation placement.
Use --text-scale 0.25..4 to resize labels (default: 1).
W/L fractions have an optional white backdrop (--annotation-background false hides it).
Use --transparent-background true for a transparent PNG/cleaned SVG.
Use --annotation-color and
--bold-annotations to style W/L, nf, m and component values together.
Original junction dots are scaled to 90%; instance ports, I/O symbols and I/O names
have separate colours.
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
# Okabe–Ito accents on white; neutral text remains legible in greyscale.
ANNOTATION_COLOR = '#0072B2'
IO_COLOR = '#D55E00'
PORT_COLOR = '#222222'
GEOMETRY = {'circle', 'ellipse', 'line', 'path', 'polygon', 'polyline', 'rect'}
KEEP_GEOMETRY = {'device_drawing', 'instance_drawing', 'pin_drawing',
                 'wire_drawing', 'annotate_drawing9'}
KEEP_TEXT = {'wire_label', 'pin_label', 'transistor_wl'}
RATIO = re.compile(r'(?:config\s+)?\d+(?:\.\d+)?\s*:\s*\d+(?:\.\d+)?', re.I)


def normalize_cadence_classes(root):
    """Accept both Cadence layer-naming conventions without breaking CSS.

    Keep the original class tokens so filled device shapes and other source
    styles still apply. Canonical tokens let every subsequent feature use the
    same layer names. Presentation layers such as border/notChg stay excluded.
    """
    aliases = {
        'device': 'device_drawing', 'device1': 'device_drawing',
        'deviceAnt': 'device_annotate', 'deviceLbl': 'device_label',
        'instance': 'instance_drawing', 'instanceLbl': 'instance_label',
        'wire': 'wire_drawing', 'wireLbl': 'wire_label',
        'pin': 'pin_drawing', 'pinLbl': 'pin_label',
    }
    for element in root.iter():
        original = element.get('class', '').split()
        classes = list(original)
        for name in original:
            match = re.fullmatch(r'annotate(\d*)', name)
            canonical = 'annotate_drawing' + match[1] if match else aliases.get(name)
            if canonical and canonical not in classes:
                classes.append(canonical)
        if classes != original:
            element.set('class', ' '.join(classes))

    # Some exports draw each top-level I/O arrow again on the pin layer.
    # That later copy would paint over the I/O colour with the instance-pin
    # colour. Remove only exact coincident polygon outlines, in world units.
    contexts = annotation_contexts(root)
    key = lambda p: (round(p[0], 6), round(p[1], 6))
    polygons = {}
    for element, (_, matrix) in contexts.items():
        if (element.tag == '{%s}polygon' % SVG and
                set(element.get('class', '').split()) & {'pin_drawing', 'annotate_drawing9'}):
            pieces = body_line_segments(element, matrix)
            if pieces:
                polygons[element] = frozenset(frozenset((key(a), key(b))) for a, b in pieces)
    io_outlines = {outline for element, outline in polygons.items()
                   if 'annotate_drawing9' in element.get('class', '').split()}
    for element, outline in polygons.items():
        classes = set(element.get('class', '').split())
        if 'pin_drawing' in classes and 'annotate_drawing9' not in classes and outline in io_outlines:
            contexts[element][0].remove(element)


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


def crop_to_drawing(root, padding, annotation_bounds=()):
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
    generated_bounds = list(annotation_bounds)
    for label in root:
        if 'transistor_wl' not in label.get('class', '').split():
            continue
        bounds = tuple(map(float, label.get('data-bounds', '').split()))
        if len(bounds) != 4 or not all(map(math.isfinite, bounds)):
            raise ValueError('Invalid generated W/L label bounds')
        generated_bounds.append(bounds)
    for bounds in generated_bounds:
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
            raise ValueError('No visible circuit found after layer filtering. '
                             'Check the SVG layer names, element visibility and viewBox.')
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


def inverse_matrix(matrix):
    a, b, c, d, e, f = matrix
    determinant = a*d - b*c
    if determinant == 0 or not math.isfinite(determinant):
        raise ValueError('Upright annotations need nonsingular SVG transforms')
    return (d / determinant, -b / determinant, -c / determinant, a / determinant,
            (c*f - d*e) / determinant, (b*e - a*f) / determinant)


def upright_annotation_matrix(root, matrix, x, y, parent_matrix=IDENTITY):
    """Keep the mapped anchor and scale while removing glyph rotation/mirroring."""
    root_matrix = parse_transform(root.get('transform', ''))
    full = matrix_multiply(root_matrix, matrix)
    sx, sy = math.hypot(full[0], full[1]), math.hypot(full[2], full[3])
    if not all(math.isfinite(v) and v > 0 for v in (sx, sy)):
        raise ValueError('Upright annotation scales must be positive and finite')
    px, py = transform_point(full, x, y)
    parent_inverse = inverse_matrix(matrix_multiply(root_matrix, parent_matrix))
    return matrix_multiply(parent_inverse, (sx, 0., 0., sy, px, py))


def normalize_root_transform(root):
    """Move an outer SVG transform into drawing coordinates before cropping."""
    if not root.get('transform'):
        return
    x, y, w, h = view_box(root)
    def dimension(name, default):
        match = re.fullmatch(rf'({NUMBER})(?:px)?', root.get(name, str(default)).strip())
        if not match or not math.isfinite(float(match[1])) or float(match[1]) <= 0:
            raise ValueError('A transformed SVG root needs positive pixel width and height')
        return float(match[1])
    width, height = dimension('width', w), dimension('height', h)
    sx, sy = width / w, height / h
    align = root.get('preserveAspectRatio', 'xMidYMid meet').split()
    if align and align[0] == 'defer':
        align = align[1:]
    ox = oy = 0.
    if align != ['none']:
        if (not align or not re.fullmatch(r'x(Min|Mid|Max)Y(Min|Mid|Max)', align[0])
                or len(align) > 2 or (len(align) == 2 and align[1] not in ('meet', 'slice'))):
            raise ValueError('Unsupported root preserveAspectRatio')
        sx = sy = max(sx, sy) if len(align) == 2 and align[1] == 'slice' else min(sx, sy)
        fractions = {'Min': 0., 'Mid': .5, 'Max': 1.}
        ox = fractions[align[0][1:4]] * (width - w*sx)
        oy = fractions[align[0][5:8]] * (height - h*sy)
    viewport = (sx, 0., 0., sy, ox - x*sx, oy - y*sy)
    # An outer SVG rotates about its viewport centre by default. Explicit
    # transform origins are also expressed in viewport pixels, not user units.
    origin = root.get('transform-origin', '50% 50%')
    for declaration in root.get('style', '').split(';'):
        name, separator, value = declaration.partition(':')
        if separator and name.strip() == 'transform-origin':
            origin = re.sub(r'!\s*important\s*$', '', value, flags=re.I).strip()
    parts = origin.split()
    if len(parts) == 1:
        parts = ['center', parts[0]] if parts[0] in ('top', 'bottom') else [parts[0], 'center']
    if len(parts) == 2 and parts[0] in ('top', 'bottom'):
        parts.reverse()
    if len(parts) != 2:
        raise ValueError('Root transform-origin needs one or two coordinates')
    def origin_coordinate(value, extent, low, high):
        if value in (low, 'center', high):
            return {low: 0., 'center': .5, high: 1.}[value] * extent
        match = re.fullmatch(rf'({NUMBER})(px|%)?', value)
        if not match or not math.isfinite(float(match[1])):
            raise ValueError('Unsupported root transform-origin coordinate')
        return float(match[1]) * (extent / 100 if match[2] == '%' else 1)
    px = origin_coordinate(parts[0], width, 'left', 'right')
    py = origin_coordinate(parts[1], height, 'top', 'bottom')
    native = matrix_multiply((1., 0., 0., 1., px, py), matrix_multiply(
        parse_transform(root.attrib.pop('transform')), (1., 0., 0., 1., -px, -py)))
    # Root transforms act outside the viewBox: G = inverse(V) * R * V.
    matrix = matrix_multiply(inverse_matrix(viewport), matrix_multiply(native, viewport))
    group = ET.Element('{%s}g' % SVG, {
        'transform': 'matrix(' + ' '.join(f'{v:.12g}' for v in matrix) + ')'})
    group.extend(list(root))
    root[:] = [group]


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


def effective_font_size(element, contexts):
    """Resolve the numeric font units used in Cadence text and nested tspans."""
    if element is None:
        return 16.
    parent = contexts.get(element, (None, None))[0]
    value = element.get('font-size')
    important = False
    for declaration in element.get('style', '').split(';'):
        name, separator, candidate = declaration.partition(':')
        if separator and name.strip().lower() == 'font-size':
            is_important = bool(re.search(r'!\s*important\s*$', candidate, re.I))
            if is_important or not important:
                value = re.sub(r'!\s*important\s*$', '', candidate, flags=re.I).strip()
                important = is_important
    if value is None or value.strip() in ('inherit', 'unset'):
        return effective_font_size(parent, contexts)
    match = re.fullmatch(rf'({NUMBER})(px|em|%|pt)?', value.strip())
    if not match:
        raise ValueError('Annotations need a numeric font size')
    size = float(match[1])
    if match[2] in ('em', '%'):
        size *= effective_font_size(parent, contexts) / (100 if match[2] == '%' else 1)
    elif match[2] == 'pt':
        size *= 4 / 3
    if not math.isfinite(size) or size <= 0:
        raise ValueError('Annotation font size must be positive and finite')
    return size


def scale_text(root, scale):
    """Resize text once, keeping original baselines and em-based offsets fixed."""
    if scale == 1:
        return
    contexts = annotation_contexts(root)
    sizes = {element: effective_font_size(element, contexts) for element in root.iter()
             if element.tag.rsplit('}', 1)[-1] in ('text', 'tspan')}
    for element, size in sizes.items():
        for name in ('x', 'y', 'dx', 'dy'):
            value = element.get(name)
            if value and 'em' in value:
                def absolute(match):
                    return f'{float(match[1]) * size:.12g}'
                element.set(name, re.sub(rf'({NUMBER})em\b', absolute, value))
        element.set('font-size', f'{size * scale:.12g}')
        add_style(element, f'font-size:{size * scale:.12g}px !important')


@lru_cache(maxsize=512)
def fraction_text_metrics(content, font_path):
    """Measure at a large reference size to retain fractional SVG precision."""
    from PIL import ImageFont
    font = ImageFont.truetype(font_path, 1024)
    return tuple(value / 1024 for value in font.getbbox(content, anchor='ls'))


@lru_cache(maxsize=512)
def annotation_text_metrics(content, font_path):
    from PIL import ImageFont
    font = ImageFont.truetype(font_path, 1024)
    return (tuple(value / 1024 for value in font.getbbox(content, anchor='ls')),
            font.getlength(content) / 1024)


def parameter_bounds(root, parameters, bold):
    """Include annotation text even when entirely outside the old SVG viewport."""
    if not parameters:
        return []
    contexts = annotation_contexts(root)
    font_path, _ = resolve_font(FONT_REQUEST)
    bounds = []
    for element in parameters:
        box, advance = annotation_text_metrics(''.join(element.itertext()), font_path)
        size = effective_font_size(element, contexts)
        x, y, anchor = annotation_text_origin(element, contexts)
        x -= {'start': 0., 'middle': .5, 'end': 1.}[anchor] * advance * size
        margin = 1 + (size * .035 / 2 if bold else 0)
        corners = [transform_point(contexts[element][1], px, py)
                   for px in (x + box[0]*size - margin, x + box[2]*size + margin)
                   for py in (y + box[1]*size - margin, y + box[3]*size + margin)]
        bounds.append((min(p[0] for p in corners), min(p[1] for p in corners),
                       max(p[0] for p in corners), max(p[1] for p in corners)))
    return bounds


def style_annotation(element, color, bold, font_size):
    """Embolden with a small outline, including fonts without a bold face.

    Keep the measured font weight unchanged so glyph metrics and fraction
    bounds stay consistent in both resvg and external SVG viewers.
    """
    stroke = color if bold else 'none'
    width = font_size * .035 if bold else 0.
    element.set('font-weight', 'normal')
    add_style(element, f'fill:{color} !important;stroke:{stroke} !important;'
              f'stroke-width:{width:.12g};stroke-linejoin:round;paint-order:stroke fill;'
              'font-weight:normal !important')


def annotation_text_origin(element, contexts):
    """Return the first glyph's local origin, including Cadence's tspan offsets.

    Cadence places rotated annotations using per-text translations rather than
    x/y attributes, and sometimes adds a single tspan with dy="1em". Keep that
    actual baseline when comparing columns and positioning a replacement.
    """
    def coordinate(node, name, fallback):
        value = node.get(name)
        if value is None:
            return fallback
        match = re.fullmatch(rf'({NUMBER})(px|em)?', value.strip())
        if not match:
            raise ValueError('W/L annotations need single numeric text positions')
        result = float(match[1])
        if match[2] == 'em':
            result *= effective_font_size(node, contexts)
        if not math.isfinite(result):
            raise ValueError('W/L annotation positions must be finite')
        return result

    x = coordinate(element, 'x', 0.) + coordinate(element, 'dx', 0.)
    y = coordinate(element, 'y', 0.) + coordinate(element, 'dy', 0.)
    node = element
    # The first visible content may be inside nested tspans. Later spans do
    # not move the first glyph, so they must not shift the replacement label.
    while not (node.text or '').strip():
        span = next((child for child in node
                     if child.tag == '{%s}tspan' % SVG and ''.join(child.itertext()).strip()), None)
        if span is None:
            break
        x = coordinate(span, 'x', x) + coordinate(span, 'dx', 0.)
        y = coordinate(span, 'y', y) + coordinate(span, 'dy', 0.)
        node = span
    return x, y, effective_text_anchor(node, contexts)


def same_annotation_column(matrix, x, y, other_matrix, other_x, other_y):
    """Compare text baselines in a shared local orientation, not XML syntax."""
    if not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
               for a, b in zip(matrix[:4], other_matrix[:4])):
        return False
    a, b, c, d = matrix[:4]
    determinant = a*d - b*c
    if determinant == 0 or not math.isfinite(determinant):
        raise ValueError('W/L annotations need a nonsingular text transform')
    origin = transform_point(matrix, x, y)
    other = transform_point(other_matrix, other_x, other_y)
    dx, dy = other[0] - origin[0], other[1] - origin[1]
    along = (d*dx - c*dy) / determinant
    across = (-b*dx + a*dy) / determinant
    return math.isclose(along, 0., abs_tol=1e-6) and abs(across) <= 30 + 1e-6


def transistor_labels(root, text_scale=1.0, *, annotation_color=ANNOTATION_COLOR,
                      bold_annotations=False, annotation_background=True,
                      avoid_collisions=True, source_pairs=None, show_units=False):
    """Build upright W/L fractions at their transformed source positions.

    Accept Cadence's numeric w=/l= and w:/l: forms. Pair within one parent,
    orientation and annotation column; never guess between several lengths.
    Unpaired colon parameters (for example a capacitor w:) are not MOS pairs.
    """
    from decimal import Decimal, DecimalException, localcontext
    if not math.isfinite(text_scale) or not 0.25 <= text_scale <= 4:
        raise ValueError('Text scale must be between 0.25 and 4')
    if not re.fullmatch(r'#[0-9a-fA-F]{6}', annotation_color):
        raise ValueError('Annotation colour must be a six-digit hex colour, e.g. #0066A6')
    pattern = re.compile(rf'^([wl])\s*([=:])\s*({NUMBER})\s*([numµμp]?)\s*(?:m)?$', re.I)
    factors = {'': Decimal('1e6'), 'm': Decimal('1000'),
               'u': Decimal(1), 'µ': Decimal(1), 'μ': Decimal(1),
               'n': Decimal('0.001'), 'p': Decimal('0.000001')}
    contexts = annotation_contexts(root)
    candidates = [element for element in root.iter('{%s}text' % SVG)
                  if 'annotate_drawing' in element.get('class', '').split()
                  and re.match(r'^[wl]\s*[=:]', ''.join(element.itertext()).strip(), re.I)]
    params = []
    for element in candidates:
        annotation = ''.join(element.itertext()).strip()
        prefix = re.match(r'^([wl])\s*([=:])', annotation, re.I)
        if prefix[2] == ':':
            # A standalone capacitor width is not a MOS dimension, even if
            # its displayed value is an expression. Establish a possible
            # pair before parsing colon-only parameter values.
            parent, matrix = contexts[element]
            x, y, anchor = annotation_text_origin(element, contexts)
            opposite = 'l' if prefix[1].lower() == 'w' else 'w'
            possible_pair = False
            for other in candidates:
                if not re.match(rf'^{opposite}\s*[=:]', ''.join(other.itertext()).strip(), re.I):
                    continue
                other_parent, other_matrix = contexts[other]
                ox, oy, other_anchor = annotation_text_origin(other, contexts)
                if (parent is other_parent and anchor == other_anchor
                        and same_annotation_column(matrix, x, y, other_matrix, ox, oy)):
                    possible_pair = True
                    break
            if not possible_pair:
                continue
        match = pattern.fullmatch(annotation)
        if not match:
            raise ValueError(f'Unsupported or malformed MOS dimension: {annotation!r}. '
                             'Use numeric W/L values or disable W/L fractions.')
        axis, separator, value, unit = match.groups()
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
        x, y, anchor = annotation_text_origin(element, contexts)
        parent, matrix = contexts[element]
        params.append((element, axis.lower(), microns, parent, matrix, x, y, anchor, separator))
    labels, used, placements = [], set(), []
    for width, axis, w, parent, matrix, x, y, anchor, separator in params:
        if axis != 'w':
            continue
        candidates = [(length, l) for length, a, l, other_parent, other_matrix, lx, ly, other_anchor, _ in params
                      if a == 'l' and parent is other_parent and anchor == other_anchor
                      and same_annotation_column(matrix, x, y, other_matrix, lx, ly)]
        if not candidates and separator == ':':
            # Capacitor/process annotations can contain a standalone w:.
            continue
        if len(candidates) != 1 or id(candidates[0][0]) in used:
            origin = transform_point(matrix, x, y)
            raise ValueError('Ambiguous W/L annotations; cannot label safely: '
                             f'{"".join(width.itertext()).strip()!r} at '
                             f'({origin[0]:g}, {origin[1]:g}) has '
                             f'{len(candidates)} compatible L annotations')
        length, l = candidates[0]
        used.add(id(length))
        # Avoid Decimal.normalize()'s ambient precision rounding.
        def display(value):
            suffix = ''
            if show_units:
                suffix = ' µm'
                if value < 1:
                    with localcontext() as context:
                        context.prec = 80
                        value *= 1000
                    suffix = ' nm'
            text = format(value, 'f')
            return (text.rstrip('0').rstrip('.') if '.' in text else text) + suffix
        numerator, denominator = display(w), display(l)
        font_size = 18 * text_scale
        font_path, _ = resolve_font(FONT_REQUEST)
        metrics = [tuple(v * font_size for v in fraction_text_metrics(text, font_path))
                   for text in (numerator, denominator)]
        fraction_width = max(box[2] - box[0] for box in metrics) + 4 * text_scale
        gap = 2 * text_scale
        baselines = (-gap - metrics[0][3], gap - metrics[1][1])
        local_top = baselines[0] + metrics[0][1] - text_scale
        local_bottom = baselines[1] + metrics[1][3] + text_scale
        direction = {'start': 1, 'middle': 0, 'end': -1}[anchor]
        center = x + direction * (fraction_width / 2 + 3)
        label_matrix = upright_annotation_matrix(root, matrix, center, y)
        label = ET.Element('{%s}g' % SVG, {
            'class': 'transistor_wl', 'data-width': numerator, 'data-length': denominator,
            'data-box-width': str(fraction_width)})
        # Draw beneath the fraction but above existing schematic text. The
        # tight, translucent white patch reduces collisions without a box border.
        if annotation_background:
            ET.SubElement(label, '{%s}rect' % SVG, {
                'class': 'wl_backdrop',
                'x': f'{-fraction_width / 2 - text_scale:.12g}',
                'y': f'{local_top:.12g}',
                'width': f'{fraction_width + 2 * text_scale:.12g}',
                'height': f'{local_bottom - local_top:.12g}',
                'rx': f'{text_scale:.12g}',
                'style': 'fill:#ffffff;fill-opacity:0.88;stroke:none'})
        for value, baseline in zip((numerator, denominator), baselines):
            text = ET.SubElement(label, '{%s}text' % SVG, {
                'x': '0', 'y': str(baseline), 'text-anchor': 'middle',
                'font-family': 'Helvetica', 'font-size': str(font_size),
                'style': 'white-space:pre'})
            text.text = value
            style_annotation(text, annotation_color, bold_annotations, font_size)
        ET.SubElement(label, '{%s}line' % SVG, {
            'x1': str(-fraction_width / 2), 'x2': str(fraction_width / 2),
            'y1': '0', 'y2': '0',
            'style': f'stroke:{annotation_color};'
                     f'stroke-width:{(1.6 if bold_annotations else 1.2) * text_scale:g};'
                     'stroke-linecap:round;fill:none'})
        labels.append(label)
        if source_pairs is not None:
            source_pairs[label] = (width, length)
        placements.append((label, label_matrix, fraction_width, local_top, local_bottom))
    if any(axis == 'l' and separator == '=' and id(element) not in used
           for element, axis, _, _, _, _, _, _, separator in params):
        raise ValueError('A transistor L has no matching W')
    if not labels:
        print('No W/L annotations found. Exporting without fractions.', file=sys.stderr)
        return []
    # Move collisions in root coordinates without changing upright orientation.
    occupied = []
    for label, matrix, width, local_top, local_bottom in sorted(
            placements, key=lambda entry: (entry[1][5], entry[1][4])):
        corners = [transform_point(matrix, x, y)
                   for x in (-width / 2 - text_scale, width / 2 + text_scale)
                   for y in (local_top, local_bottom)]
        left, right = min(p[0] for p in corners), max(p[0] for p in corners)
        top, bottom = min(p[1] for p in corners), max(p[1] for p in corners)
        offset = 0.
        for _ in range(len(occupied) + 1 if avoid_collisions else 0):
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
    A blank file represents a schematic with no instances. Cadence may add
    ``filtered<TAB>nlAction=ignore`` after exporting an independent filtered copy.
    """
    labels = {'number': set(), 'name': set()}
    for line_number, line in enumerate(Path(path).read_text(encoding='utf-8').splitlines(), 1):
        parts = line.split('\t')
        if (len(parts) != 2 or parts[0] not in ('number', 'name', 'filtered') or not parts[1].strip()
                or any(ord(char) < 32 or ord(char) == 127 for char in parts[1])):
            raise ValueError(
                f'Invalid instance label record on line {line_number}: '
                'expected number/name<TAB>label or filtered<TAB>nlAction=ignore')
        if parts[0] == 'filtered' and parts[1] != 'nlAction=ignore':
            raise ValueError(f'Invalid filtering provenance on line {line_number}')
        labels.setdefault(parts[0], set()).add(parts[1].strip())
    return labels


def is_instance_annotation(classes):
    """Restrict optional labels to Cadence annotation/instance drawing layers."""
    return bool(classes & {'device_annotate', 'device_label', 'instance_label', 'instance_name',
                           'instance_drawing'}) or any(
        re.fullmatch(r'annotate_drawing\d*', name) for name in classes)


def io_port_labels(root, *, with_symbols=False):
    """Associate pin-label text with nearby top-level I/O arrow geometry.

    Cadence uses pin_label for both instance and I/O ports. Work in each
    label's own orientation and measure its text edge, not just its anchor:
    output labels may be start-anchored well to the left of an arrow.
    """
    from PIL import ImageFont
    contexts = annotation_contexts(root)
    polygons = []
    for element in root.iter():
        if ('annotate_drawing9' not in element.get('class', '').split()
                or 'data-node-port' in element.attrib):
            continue
        tag = element.tag.rsplit('}', 1)[-1]
        points = []
        if tag in ('polygon', 'polyline'):
            values = [float(value) for value in re.findall(NUMBER, element.get('points', ''))]
            if len(values) >= 4 and len(values) % 2 == 0:
                points = list(zip(values[::2], values[1::2]))
        elif tag == 'line':
            points = [(float(element.get('x1', '0')), float(element.get('y1', '0'))),
                      (float(element.get('x2', '0')), float(element.get('y2', '0')))]
        if points:
            matrix = contexts[element][1]
            polygons.append((element, [transform_point(matrix, *point) for point in points]))
    if not polygons:
        return {} if with_symbols else set()
    font_path, _ = resolve_font(FONT_REQUEST)
    fonts = {}

    def font_size(element):
        parent = contexts.get(element, (None, None))[0]
        inherited = font_size(parent) if parent is not None else 16.
        value = element.get('font-size')
        for declaration in element.get('style', '').split(';'):
            name, separator, candidate = declaration.partition(':')
            if separator and name.strip().lower() == 'font-size':
                value = candidate.strip()
        if value is None or value in ('inherit', 'unset'):
            return inherited
        match = re.fullmatch(rf'({NUMBER})(px|em)?', value.strip())
        if not match:
            raise ValueError('Port labels need a numeric font size')
        size = float(match[1]) * (inherited if match[2] == 'em' else 1)
        if not math.isfinite(size) or size <= 0:
            raise ValueError('Port label font size must be positive and finite')
        return size

    result, symbols = set(), {}
    for element in root.iter('{%s}text' % SVG):
        if 'pin_label' not in element.get('class', '').split():
            continue
        x, y, anchor = annotation_text_origin(element, contexts)
        matrix = contexts[element][1]
        a, b, c, d = matrix[:4]
        determinant = a*d - b*c
        if abs(determinant) < 1e-12:
            continue
        ox, oy = transform_point(matrix, x, y)
        size = font_size(element)
        pixels = max(1, round(size * 4))
        if pixels not in fonts:
            fonts[pixels] = ImageFont.truetype(font_path, pixels)
        width = fonts[pixels].getlength(''.join(element.itertext()).strip()) * size / pixels
        left = {'start': 0., 'middle': -width / 2, 'end': -width}[anchor]
        right = left + width
        candidates = []
        for symbol, polygon in polygons:
            local = [((d*(px-ox) - c*(py-oy)) / determinant,
                      (-b*(px-ox) + a*(py-oy)) / determinant) for px, py in polygon]
            px0, px1 = min(p[0] for p in local), max(p[0] for p in local)
            py0, py1 = min(p[1] for p in local), max(p[1] for p in local)
            gap = max(px0 - right, left - px1, 0.)
            if py0 <= size * .3 and py1 >= -size * .3 and gap <= size * 2:
                result.add(element)
                candidates.append((math.hypot(gap, (py0 + py1) / 2), symbol))
        candidates.sort(key=lambda item: item[0])
        if candidates and (len(candidates) == 1 or candidates[1][0] - candidates[0][0] > 1e-6):
            symbols[element] = candidates[0][1]
    return symbols if with_symbols else result


def parameter_annotation(content, show_fingers, show_multiplier):
    """Canonicalise displayed counts without evaluating PDK expressions.

    simM is a simulator count, not necessarily the total multiplier. nfin is
    a fin count, not a finger count. Neither is relabelled as nf or m.
    """
    match = re.fullmatch(r'(nf|fingers?|m|mult|multiplier|totalM)\s*[:=]\s*(.+)',
                         content.strip(), re.I)
    if match:
        name, value = match.groups()
        finger = name.lower() in ('nf', 'finger', 'fingers')
        if (finger and show_fingers) or (not finger and show_multiplier):
            return ('nf=' if finger else 'm=') + value.strip()
    return None


def parameter_labels(root, show_fingers, show_multiplier):
    """Prefer a nearby totalM over its local multiplier in the same column."""
    selected, totals = {}, []
    contexts = annotation_contexts(root)
    for element in root.iter('{%s}text' % SVG):
        if 'annotate_drawing' not in element.get('class', '').split():
            continue
        content = ''.join(element.itertext()).strip()
        canonical = parameter_annotation(content, show_fingers, show_multiplier)
        if canonical is not None:
            selected[element] = canonical
            if re.match(r'^totalM\s*[:=]', content, re.I):
                totals.append(element)
    for element, canonical in list(selected.items()):
        if not canonical.startswith('m=') or element in totals:
            continue
        parent, matrix = contexts[element]
        x, y, anchor = annotation_text_origin(element, contexts)
        matches = []
        for total in totals:
            other_parent, other_matrix = contexts[total]
            tx, ty, total_anchor = annotation_text_origin(total, contexts)
            if (parent is other_parent and anchor == total_anchor
                    and same_annotation_column(matrix, x, y, other_matrix, tx, ty)):
                matches.append(total)
        if len(matches) > 1:
            raise ValueError('Ambiguous total multiplier annotations in the same column')
        if matches:
            del selected[element]
    return selected


def component_value_labels(root):
    """Select explicit R/C values without guessing units or evaluating expressions.

    Keep these separate from MOS counts: their original placement and rotation
    belong to the passive component, not a nearby W/L annotation column.
    """
    selected = {}
    for element in root.iter('{%s}text' % SVG):
        if 'annotate_drawing' not in element.get('class', '').split():
            continue
        content = ''.join(element.itertext()).strip()
        if re.fullmatch(r'(?:r|res|resistance|c|cap|capacitance)\s*[:=]\s*\S.*',
                        content, re.I | re.S):
            selected[element] = content
    return selected


def rewrite_parameter(element, content, contexts):
    """Replace annotation text while retaining its first glyph's baseline and style."""
    x, y, anchor = annotation_text_origin(element, contexts)
    node = element
    while not (node.text or '').strip():
        span = next((child for child in node
                     if child.tag == '{%s}tspan' % SVG and ''.join(child.itertext()).strip()), None)
        if span is None:
            break
        node = span
    size = effective_font_size(node, contexts)
    for child in list(element):
        element.remove(child)
    element.text = content
    element.set('x', f'{x:.12g}')
    element.set('y', f'{y:.12g}')
    for name in ('dx', 'dy'):
        element.attrib.pop(name, None)
    element.set('font-size', f'{size:.12g}')
    element.set('text-anchor', anchor)
    add_style(element, f'font-size:{size:.12g}px !important;text-anchor:{anchor} !important')


def make_parameter_upright(root, element, contexts):
    """Cancel the parent rotation while preserving inherited text styling."""
    parent, matrix = contexts[element]
    parent_matrix = contexts.get(parent, (None, IDENTITY))[1]
    x, y, _ = annotation_text_origin(element, contexts)
    upright = upright_annotation_matrix(root, matrix, x, y, parent_matrix)
    element.set('x', '0')
    element.set('y', '0')
    element.attrib.pop('rotate', None)
    element.set('transform', 'matrix(' + ' '.join(f'{v:.12g}' for v in upright) + ')')


def group_device_annotations(pairs, parameters, contexts):
    """Follow each original W-to-L column; never guess from nearest text alone."""
    groups = {label: [] for label in pairs}
    owners = {element: [] for element in parameters}
    candidates = {}
    for label, (width, length) in pairs.items():
        parent, matrix = contexts[width]
        x, y, anchor = annotation_text_origin(width, contexts)
        inverse = inverse_matrix(matrix)
        def column_position(element):
            other_parent, other_matrix = contexts[element]
            px, py, other_anchor = annotation_text_origin(element, contexts)
            if (other_parent is not parent or other_anchor != anchor
                    or not all(math.isclose(a, b, rel_tol=1e-9, abs_tol=1e-9)
                               for a, b in zip(matrix[:4], other_matrix[:4]))):
                return None
            px, py = transform_point(inverse, *transform_point(other_matrix, px, py))
            return py - y if math.isclose(px, x, abs_tol=1e-6) else None
        span = column_position(length)
        if span is None or abs(span) < 1e-6:
            continue
        direction = 1 if span > 0 else -1
        limit = abs(span) + max(4 * effective_font_size(width, contexts), 2 * abs(span))
        for other_width, _ in pairs.values():
            if other_width is width:
                continue
            distance = column_position(other_width)
            if distance is not None and distance * direction > abs(span):
                limit = min(limit, distance * direction)
        roles = {'nf': [], 'm': []}
        for element, content in parameters.items():
            distance = column_position(element)
            if distance is not None and abs(span) < distance * direction < limit - 1e-6:
                roles['nf' if content.startswith('nf=') else 'm'].append(element)
        candidates[label] = roles
        for elements in roles.values():
            if len(elements) == 1:
                owners[elements[0]].append(label)
    for label, roles in candidates.items():
        for role in ('nf', 'm'):
            elements = roles[role]
            if len(elements) == 1 and len(owners[elements[0]]) == 1:
                groups[label].append(elements[0])
    return groups


def move_annotation(element, dx, dy, contexts):
    """Translate in drawing coordinates without moving a count's parent group."""
    parent = contexts[element][0]
    inverse = inverse_matrix(contexts.get(parent, (None, IDENTITY))[1])
    px = inverse[0]*dx + inverse[2]*dy
    py = inverse[1]*dx + inverse[3]*dy
    a, b, c, d, e, f = parse_transform(element.get('transform', ''))
    element.set('transform', 'matrix(' + ' '.join(f'{v:.12g}' for v in
                (a, b, c, d, e + px, f + py)) + ')')
    if element.get('class') == 'transistor_wl':
        bounds = tuple(map(float, element.get('data-bounds').split()))
        element.set('data-bounds', ' '.join(f'{v:.12g}' for v in
                    (bounds[0] + dx, bounds[1] + dy, bounds[2] + dx, bounds[3] + dy)))
        element.set('data-x', f'{float(element.get("data-x")) + dx:.12g}')
        element.set('data-y', f'{float(element.get("data-y")) + dy:.12g}')


def shifted_box(box, dx, dy):
    return box[0] + dx, box[1] + dy, box[2] + dx, box[3] + dy


def enclosing_box(boxes):
    return (min(b[0] for b in boxes), min(b[1] for b in boxes),
            max(b[2] for b in boxes), max(b[3] for b in boxes))


def box_overlap(first, second, gap=0.):
    return (max(0., min(first[2], second[2]) - max(first[0], second[0]) + gap)
            * max(0., min(first[3], second[3]) - max(first[1], second[1]) + gap))


def circuit_ink_map(root, annotations, bounds):
    """Measure actual circuit ink once, then answer overlap queries in O(1)."""
    from array import array
    from PIL import Image, ImageFilter
    x, y, right, bottom = bounds
    scale = min(1., 2400 / max(right - x, bottom - y))
    width = max(1, math.ceil((right - x) * scale))
    height = max(1, math.ceil((bottom - y) * scale))
    styles = {element: element.get('style') for element in annotations}
    try:
        for element in annotations:
            add_style(element, 'display:none !important')
        probe = temporary_viewport(root)
        add_style(probe, 'background:none !important;background-color:transparent !important')
        probe.set('viewBox', f'{x} {y} {width / scale} {height / scale}')
        data = render(probe, width=width, height=height)
    finally:
        for element, style in styles.items():
            if style is None:
                element.attrib.pop('style', None)
            else:
                element.set('style', style)
    with Image.open(io.BytesIO(data)) as image:
        # One measurement pixel of clearance around text, strokes and symbols.
        mask = image.convert('RGBA').getchannel('A').point([0]*8 + [1]*248)
        pixels = mask.filter(ImageFilter.MaxFilter(3)).tobytes()
    stride = width + 1
    sums = array('I', [0]) * (stride * (height + 1))
    for row in range(height):
        running = 0
        previous, current, start = row * stride, (row + 1) * stride, row * width
        for col in range(width):
            running += pixels[start + col]
            sums[current + col + 1] = sums[previous + col + 1] + running
    def overlap(box):
        left = max(0, min(width, math.floor((box[0] - x) * scale)))
        top = max(0, min(height, math.floor((box[1] - y) * scale)))
        right = max(left, min(width, math.ceil((box[2] - x) * scale)))
        bottom = max(top, min(height, math.ceil((box[3] - y) * scale)))
        return (sums[bottom*stride + right] - sums[top*stride + right]
                - sums[bottom*stride + left] + sums[top*stride + left]) / (scale * scale)
    return overlap


def annotation_blocks(labels, parameters, groups, bounds, text_scale):
    """Keep device counts together; compare original, below and side layouts."""
    blocks, assigned = [], set()
    elements = [(label, *groups.get(label, [])) for label in labels]
    assigned.update(element for members in elements for element in members)
    elements.extend((element,) for element in parameters if element not in assigned)
    gap = 3 * text_scale
    for members in elements:
        original = [bounds[element] for element in members]
        variants = [([(0., 0.)] * len(members), original)]
        if len(members) > 1:
            fraction, counts = original[0], original[1:]
            cx = (fraction[0] + fraction[2]) / 2
            height = sum(b[3] - b[1] for b in counts) + gap * (len(counts) - 1)
            for layout in ('below', 'right', 'left'):
                top = fraction[3] + gap if layout == 'below' else (fraction[1] + fraction[3] - height) / 2
                offsets, boxes = [(0., 0.)], [fraction]
                for box in counts:
                    if layout == 'below':
                        left = cx - (box[2] - box[0]) / 2
                    elif layout == 'right':
                        left = fraction[2] + gap
                    else:
                        left = fraction[0] - gap - (box[2] - box[0])
                    dx, dy = left - box[0], top - box[1]
                    offsets.append((dx, dy))
                    boxes.append(shifted_box(box, dx, dy))
                    top += box[3] - box[1] + gap
                variants.append((offsets, boxes))
        variants = [dict(offsets=offsets, boxes=boxes, bounds=enclosing_box(boxes))
                    for offsets, boxes in variants]
        anchor = ((original[0][0] + original[0][2]) / 2,
                  (original[0][1] + original[0][3]) / 2)
        blocks.append(dict(elements=members, original=original, variants=variants,
                           anchor=anchor, variant=0, offset=(0., 0.), boxes=original,
                           bounds=enclosing_box(original)))
    return blocks


def optimize_annotation_positions(root, labels, parameters, groups, text_scale, bold):
    """Reduce nearby circuit/text collisions without moving circuit contents.

    Use the final font/style geometry, a raster ink map and two deterministic
    coordinate-descent passes. Movement and ownership constraints keep labels
    near their source device; dense layouts may still have unavoidable overlap.
    """
    annotations = list(labels) + list(parameters)
    if not annotations:
        return
    contexts = annotation_contexts(root)
    bounds = {label: tuple(map(float, label.get('data-bounds').split())) for label in labels}
    bounds.update(zip(parameters, parameter_bounds(root, parameters, bold)))
    blocks = annotation_blocks(labels, parameters, groups, bounds, text_scale)
    radius, step, clearance = 120 * text_scale, 8 * text_scale, 2 * text_scale
    x, y, width, height = view_box(root)
    all_bounds = [(x, y, x + width, y + height)]
    for block in blocks:
        for variant in block['variants']:
            box = variant['bounds']
            all_bounds.append((box[0] - radius - 4, box[1] - radius - 4,
                               box[2] + radius + 4, box[3] + radius + 4))
        ax, ay = block['anchor']
        block['extent'] = max(math.hypot(px - ax, py - ay)
            for variant in block['variants'] for box in variant['boxes']
            for px in (box[0], box[2]) for py in (box[1], box[3]))
    ink = circuit_ink_map(root, annotations, enclosing_box(all_bounds))
    grid = [(ix * step, iy * step) for iy in range(-15, 16) for ix in range(-15, 16)
            if ix*ix + iy*iy <= 225]
    grid.sort(key=lambda p: (p[0]*p[0] + p[1]*p[1], abs(p[1]), p[1], p[0]))
    for block in blocks:
        ax, ay = block['anchor']
        block['neighbors'], block['ownership'] = [], []
        for other in blocks:
            if other is block:
                continue
            vx, vy = other['anchor'][0] - ax, other['anchor'][1] - ay
            distance = math.hypot(vx, vy)
            if distance <= 2*radius + block['extent'] + other['extent'] + clearance:
                block['neighbors'].append(other)
            if 1e-6 < distance <= 2*radius + 20*text_scale:
                # Permit a small margin beyond the midpoint, not migration
                # into the next device's annotation area.
                block['ownership'].append((vx, vy, distance*distance / 2 + 10*text_scale*distance))

    def admissible(block, dx, dy):
        return (dx*dx + dy*dy <= radius*radius + 1e-6 and
                all(dx*vx + dy*vy <= limit + 1e-6 for vx, vy, limit in block['ownership']))

    def evaluate(block, variant_index, dx, dy):
        variant = block['variants'][variant_index]
        offsets = [(ox + dx, oy + dy) for ox, oy in variant['offsets']]
        if any(ox*ox + oy*oy > (200*text_scale)**2 for ox, oy in offsets):
            return math.inf, None, None
        boxes = [shifted_box(box, dx, dy) for box in variant['boxes']]
        outer = shifted_box(variant['bounds'], dx, dy)
        covered = sum(ink(box) for box in boxes)
        collisions = sum(box_overlap(box, other, clearance)
                         for i, box in enumerate(boxes) for other in boxes[i + 1:])
        for other in block['neighbors']:
            if box_overlap(outer, other['bounds'], clearance):
                collisions += sum(box_overlap(box, obstacle, clearance)
                                  for box in boxes for obstacle in other['boxes'])
        distance = sum(ox*ox + oy*oy for ox, oy in offsets) / len(offsets)
        return covered + 2.5*collisions + .003*distance, boxes, outer

    order = sorted(range(len(blocks)), key=lambda i: (
        -sum(ink(box) for box in blocks[i]['boxes']), blocks[i]['anchor'][1],
        blocks[i]['anchor'][0], i))
    for pass_number in range(2):
        for index in order if pass_number == 0 else reversed(order):
            block = blocks[index]
            dx, dy = block['offset']
            best = (block['variant'], dx, dy)
            best_score, best_boxes, best_outer = evaluate(block, *best)
            candidates = [point for point in grid if admissible(block, *point)]
            for variant_index in range(len(block['variants'])):
                for dx, dy in candidates:
                    score, boxes, outer = evaluate(block, variant_index, dx, dy)
                    if score < best_score - 1e-9:
                        best_score, best_boxes, best_outer = score, boxes, outer
                        best = variant_index, dx, dy
            # Refine the coarse winner while retaining the original candidate.
            for fine_step in (4 * text_scale, 2 * text_scale, text_scale):
                _, bx, by = best
                for variant_index in range(len(block['variants'])):
                    for ox in (-fine_step, 0., fine_step):
                        for oy in (-fine_step, 0., fine_step):
                            dx, dy = bx + ox, by + oy
                            if admissible(block, dx, dy):
                                score, boxes, outer = evaluate(block, variant_index, dx, dy)
                                if score < best_score - 1e-9:
                                    best_score, best_boxes, best_outer = score, boxes, outer
                                    best = variant_index, dx, dy
            block['variant'], dx, dy = best
            block['offset'], block['boxes'], block['bounds'] = (dx, dy), best_boxes, best_outer
    for index, block in enumerate(blocks):
        dx, dy = block['offset']
        for element, (ox, oy) in zip(block['elements'], block['variants'][block['variant']]['offsets']):
            move_annotation(element, dx + ox, dy + oy, contexts)
            element.set('data-placement-dx', f'{dx + ox:.12g}')
            element.set('data-placement-dy', f'{dy + oy:.12g}')
            element.set('data-annotation-group', str(index))


def body_line_segments(element, matrix):
    """Read straight SVG segments; leave curves and unsupported syntax alone."""
    tag = element.tag.rsplit('}', 1)[-1]
    segments = []
    if tag == 'line':
        values = [float(element.get(name, '0')) for name in ('x1', 'y1', 'x2', 'y2')]
        segments = [(values[:2], values[2:])]
    elif tag in ('polyline', 'polygon'):
        value = element.get('points', '')
        values = re.findall(NUMBER, value)
        if re.sub(NUMBER, '', value).strip(' ,\t\r\n') or len(values) % 2:
            return []
        points = list(zip(map(float, values[::2]), map(float, values[1::2])))
        segments = list(zip(points, points[1:]))
        if tag == 'polygon' and len(points) > 2:
            segments.append((points[-1], points[0]))
    elif tag == 'path':
        value = element.get('d', '')
        token_pattern = rf'[MmLlHhVvZz]|{NUMBER}'
        if re.sub(token_pattern, '', value).strip(' ,\t\r\n'):
            return []
        tokens = re.findall(token_pattern, value)
        if not tokens or tokens[0] not in ('M', 'm'):
            return []
        index, command, current, start = 0, None, (0., 0.), None
        try:
            while index < len(tokens):
                if tokens[index].isalpha():
                    command = tokens[index]; index += 1
                    if command.upper() == 'Z':
                        if start is None:
                            return []
                        segments.append((current, start)); current = start; command = None
                        continue
                if command is None:
                    return []
                count = 1 if command.upper() in ('H', 'V') else 2
                values = list(map(float, tokens[index:index + count]))
                if len(values) != count:
                    return []
                index += count
                relative = command.islower()
                if command.upper() == 'H':
                    point = (values[0] + (current[0] if relative else 0), current[1])
                elif command.upper() == 'V':
                    point = (current[0], values[0] + (current[1] if relative else 0))
                else:
                    point = tuple(values[i] + (current[i] if relative else 0) for i in (0, 1))
                if command.upper() == 'M':
                    start = point; command = 'l' if relative else 'L'
                else:
                    segments.append((current, point))
                current = point
        except (ValueError, IndexError):
            return []
    return [(transform_point(matrix, *a), transform_point(matrix, *b))
            for a, b in segments if a != b]


def body_point_on_segment(point, a, b):
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx*dx + dy*dy
    if length < 1e-18:
        return None
    fraction = ((point[0] - a[0])*dx + (point[1] - a[1])*dy) / length
    if (-1e-7 <= fraction <= 1 + 1e-7 and
            math.hypot(point[0] - a[0] - fraction*dx,
                       point[1] - a[1] - fraction*dy) <= 1e-5):
        return max(0., min(1., fraction))
    return None


def body_segment_box_distance(a, b, box):
    """Distance from a physical wire segment to a measured text box."""
    low, high = 0., 1.
    for index in (0, 1):
        delta = b[index] - a[index]
        if abs(delta) < 1e-12:
            if not box[index] <= a[index] <= box[index + 2]:
                low = 2.; break
        else:
            limits = sorted(((box[index] - a[index])/delta, (box[index + 2] - a[index])/delta))
            low, high = max(low, limits[0]), min(high, limits[1])
    if low <= high:
        return 0.
    def point_box(p):
        return math.hypot(max(box[0] - p[0], p[0] - box[2], 0.),
                          max(box[1] - p[1], p[1] - box[3], 0.))
    distances = [point_box(a), point_box(b)]
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx*dx + dy*dy
    for x in (box[0], box[2]):
        for y in (box[1], box[3]):
            t = max(0., min(1., ((x-a[0])*dx + (y-a[1])*dy) / length)) if length else 0.
            distances.append(math.hypot(x-a[0]-t*dx, y-a[1]-t*dy))
    return min(distances)


def hide_mos_body_connections(root):
    """Hide recognized four-pin MOS body branches without guessing net names.

    The canonical Cadence MOS skeleton is matched in affine drawing coordinates.
    Curved/custom symbols and ambiguous connections remain unchanged.
    """
    contexts = annotation_contexts(root)
    key = lambda p: (round(p[0], 6), round(p[1], 6))
    add = lambda a, b, factor=1.: (a[0] + b[0]*factor, a[1] + b[1]*factor)
    edge_key = lambda a, b: frozenset((key(a), key(b)))
    drawings, wire_segments, pin_records, junctions = [], [], [], []
    unknown_wires = False
    lookup, endpoints, pins = {}, {}, {}
    for element, (_, matrix) in contexts.items():
        classes = set(element.get('class', '').split())
        tag = element.tag.rsplit('}', 1)[-1]
        if classes & {'device_drawing', 'wire_drawing'}:
            segments = body_line_segments(element, matrix)
            if 'wire_drawing' in classes and tag in ('path', 'polyline', 'polygon') and not segments:
                unknown_wires = True
            for index, (a, b) in enumerate(segments):
                record = (element, index, key(a), key(b))
                if 'device_drawing' in classes:
                    drawings.append(record)
                    lookup.setdefault(edge_key(a, b), []).append(record)
                    endpoints.setdefault(key(a), []).append(record)
                    endpoints.setdefault(key(b), []).append(record)
                else:
                    wire_segments.append(record)
        if 'pin_drawing' in classes:
            point, extra = None, []
            if tag == 'rect':
                point = (float(element.get('x', '0')) + float(element.get('width', '0'))/2,
                         float(element.get('y', '0')) + float(element.get('height', '0'))/2)
            elif tag == 'circle':
                point = (float(element.get('cx', '0')), float(element.get('cy', '0')))
            elif tag == 'polygon':
                points = body_line_segments(element, IDENTITY)
                extra = [p for pair in points for p in pair]
                if extra:
                    point = ((min(p[0] for p in extra) + max(p[0] for p in extra))/2,
                             (min(p[1] for p in extra) + max(p[1] for p in extra))/2)
            if point is not None:
                center = key(transform_point(matrix, *point))
                pin_records.append((element, center, [key(transform_point(matrix, *p)) for p in extra]))
                pins.setdefault(center, []).append(element)
        if 'wire_drawing' in classes and tag == 'circle':
            junctions.append((element, key(transform_point(matrix, float(element.get('cx', '0')),
                                                           float(element.get('cy', '0'))))))
    bodies = {}
    for channel in drawings:
        _, _, p, q = channel
        center = ((p[0] + q[0])/2, (p[1] + q[1])/2)
        vertical = (q[0] - p[0], q[1] - p[1])
        for body in endpoints.get(key(center), []):
            tip = body[3] if body[2] == key(center) else body[2]
            outward = (tip[0] - center[0], tip[1] - center[1])
            if abs(outward[0]*vertical[1] - outward[1]*vertical[0]) < 1e-8:
                continue
            pattern = [(p, add(p, outward)), (q, add(q, outward)),
                       (add(p, outward), add(add(p, outward), vertical, -.5)),
                       (add(q, outward), add(add(q, outward), vertical, .5)),
                       (add(p, outward, -.25), add(q, outward, -.25))]
            terminals = [tip, add(tip, vertical, -1), add(tip, vertical), add(center, outward, -1)]
            if (all(len(lookup.get(edge_key(a, b), [])) == 1 for a, b in pattern)
                    and all(key(point) in pins for point in terminals)
                    and len(lookup[edge_key(body[2], body[3])]) == 1):
                bodies[(body[0], body[1])] = tip
    if not bodies:
        return 0
    body_points = set(bodies.values())
    # Coincident pin markers may belong to another instance; preserve them.
    removed_pins = {element for point in body_points if len(pins[point]) == 1
                    for element in pins[point]}
    protected = {point for element, center, extra in pin_records if element not in removed_pins
                 for point in [center, *extra]}
    split_points = protected | body_points | {point for _, point in junctions}
    split_points.update(point for _, _, a, b in wire_segments for point in (a, b))
    edges, adjacency = [], {}
    for element, index, a, b in wire_segments:
        points = sorted((t, point) for point in split_points
                        if (t := body_point_on_segment(point, a, b)) is not None)
        for (_, start), (_, end) in zip(points, points[1:]):
            if start == end:
                continue
            edge = len(edges); edges.append((element, index, start, end))
            adjacency.setdefault(start, []).append(edge)
            adjacency.setdefault(end, []).append(edge)
    removed_edges = set()
    # An unsupported curved wire may create an otherwise invisible junction.
    for seed in (() if unknown_wires else body_points):
        if seed in protected or len(adjacency.get(seed, [])) != 1:
            continue
        node, previous = seed, None
        while True:
            choices = [edge for edge in adjacency.get(node, []) if edge != previous]
            if len(choices) != 1 or choices[0] in removed_edges:
                break
            edge = choices[0]; removed_edges.add(edge)
            _, _, a, b = edges[edge]; node = b if node == a else a
            if node in protected or len(adjacency[node]) != 2:
                break
            previous = edge
    remove = set(removed_pins)
    labels = [element for element in contexts
              if element.tag.rsplit('}', 1)[-1] == 'text'
              and 'wire_label' in element.get('class', '').split()]
    if removed_edges and labels:
        boxes = parameter_bounds(root, labels, False)
        for element, box in zip(labels, boxes):
            distances = [(body_segment_box_distance(a, b, box), index in removed_edges)
                         for index, (_, _, a, b) in enumerate(edges)]
            hidden = min((distance for distance, removed in distances if removed), default=math.inf)
            visible = min((distance for distance, removed in distances if not removed), default=math.inf)
            matrix = contexts[element][1]
            size = effective_font_size(element, contexts) * max(math.hypot(*matrix[:2]), math.hypot(*matrix[2:4]))
            if hidden <= size and hidden + 1e-6 < visible:
                remove.add(element)
    pin_labels = [element for element in contexts
                  if element.tag.rsplit('}', 1)[-1] == 'text'
                  and 'pin_label' in element.get('class', '').split()]
    for element, box in zip(pin_labels, parameter_bounds(root, pin_labels, False)):
        hidden = min(body_segment_box_distance(point, point, box) for point in body_points)
        visible = min((body_segment_box_distance(point, point, box) for point in protected), default=math.inf)
        matrix = contexts[element][1]
        size = effective_font_size(element, contexts) * max(math.hypot(*matrix[:2]), math.hypot(*matrix[2:4]))
        if hidden <= size*.75 and hidden + 1e-6 < visible:
            remove.add(element)
    for element, point in junctions:
        attached = adjacency.get(point, [])
        if (point not in protected and
                (point in body_points or any(edge in removed_edges for edge in attached))
                and sum(edge not in removed_edges for edge in attached) <= 2):
            remove.add(element)
    changed = {element for element, _ in bodies}
    changed.update(edges[index][0] for index in removed_edges)
    for element in changed:
        matrix = contexts[element][1]
        if any(record[0] is element for record in wire_segments):
            remaining = [(a, b) for index, (owner, _, a, b) in enumerate(edges)
                         if owner is element and index not in removed_edges]
        else:
            remaining = [(a, b) for owner, index, a, b in drawings
                         if owner is element and (owner, index) not in bodies]
        if not remaining:
            remove.add(element); continue
        inverse = inverse_matrix(matrix)
        values = [(transform_point(inverse, *a), transform_point(inverse, *b)) for a, b in remaining]
        if element.tag.rsplit('}', 1)[-1] == 'line' and len(values) == 1:
            a, b = values[0]
            for name, value in zip(('x1', 'y1', 'x2', 'y2'), (*a, *b)):
                element.set(name, f'{value:.12g}')
            continue
        element.tag = '{%s}path' % SVG
        for attribute in ('x1', 'y1', 'x2', 'y2', 'points'):
            element.attrib.pop(attribute, None)
        element.set('d', ' '.join(f'M {a[0]:.12g} {a[1]:.12g} L {b[0]:.12g} {b[1]:.12g}' for a, b in values))
    for element in remove:
        contexts[element][0].remove(element)
    return len(bodies)


def remove_wire_artifacts(root):
    """Clean physical wire remnants in a database-filtered SVG snapshot.

    Pinless wire islands are removed even when a net label survives. Direct
    pin-to-open-end connections remain; unlabelled branch tails are pruned
    only when they reach a junction before any surviving pin or named anchor.
    Crossing interiors only join at a dot/pin. Unknown wire geometry is kept.
    """
    from collections import defaultdict

    contexts = annotation_contexts(root)
    key = lambda point: (round(point[0], 6), round(point[1], 6))
    segments, dots, labels, terminals = [], [], [], set()
    for element, (_, matrix) in contexts.items():
        classes = set(element.get('class', '').split())
        tag = element.tag.rsplit('}', 1)[-1]
        if 'wire_drawing' in classes and tag in GEOMETRY:
            if tag == 'circle':
                point = transform_point(matrix, float(element.get('cx', '0')),
                                        float(element.get('cy', '0')))
                dots.append((element, key(point)))
            else:
                pieces = body_line_segments(element, matrix)
                if not pieces:
                    # A curve may connect to another parent group's wires.
                    # Without its topology, even component isolation is unsafe.
                    return 0
                segments.extend((element, index, key(a), key(b))
                                for index, (a, b) in enumerate(pieces))
        if tag == 'text' and 'wire_label' in classes:
            labels.append(element)
        if classes & {'pin_drawing', 'annotate_drawing9'} and tag in GEOMETRY:
            points = []
            if tag == 'rect':
                points = [(float(element.get('x', '0')) + float(element.get('width', '0')) / 2,
                           float(element.get('y', '0')) + float(element.get('height', '0')) / 2)]
            elif tag in ('circle', 'ellipse'):
                points = [(float(element.get('cx', '0')), float(element.get('cy', '0')))]
            else:
                pieces = body_line_segments(element, IDENTITY)
                points = [point for pair in pieces for point in pair]
                points.extend(((a[0] + b[0]) / 2, (a[1] + b[1]) / 2) for a, b in pieces)
                if points:
                    points.append(((min(p[0] for p in points) + max(p[0] for p in points)) / 2,
                                   (min(p[1] for p in points) + max(p[1] for p in points)) / 2))
            if not points:
                return 0
            terminals.update(key(transform_point(matrix, *point)) for point in points)

    # Font boxes account for inherited size, text anchors and transforms.
    # Labels protect named pin-connected stubs, not isolated wire islands.
    label_matches, named_points = {}, set()
    boxes = parameter_bounds(root, labels, False) if labels else []
    for element, box in zip(labels, boxes):
        if not segments:
            break
        distances = [body_segment_box_distance(a, b, box) for _, _, a, b in segments]
        nearest = min(distances)
        matrix = contexts[element][1]
        size = effective_font_size(element, contexts) * max(math.hypot(*matrix[:2]),
                                                            math.hypot(*matrix[2:4]))
        if nearest > size:
            continue
        x, y, _ = annotation_text_origin(element, contexts)
        origin = transform_point(matrix, x, y)
        matches = []
        for index, distance in enumerate(distances):
            if distance > nearest + 1e-6:
                continue
            _, _, a, b = segments[index]
            dx, dy = b[0] - a[0], b[1] - a[1]
            length = dx*dx + dy*dy
            if not length:
                continue
            fraction = max(0., min(1., ((origin[0]-a[0])*dx + (origin[1]-a[1])*dy) / length))
            point = key((a[0] + fraction*dx, a[1] + fraction*dy))
            matches.append((index, point))
            named_points.add(point)
        label_matches[element] = matches

    split_points = terminals | named_points | {point for _, point in dots}
    split_points.update(point for _, _, a, b in segments for point in (a, b))
    edges, adjacency, source_edges = [], defaultdict(list), defaultdict(list)
    for source, (element, index, a, b) in enumerate(segments):
        points = sorted((fraction, point) for point in split_points
                        if (fraction := body_point_on_segment(point, a, b)) is not None)
        for (_, start), (_, finish) in zip(points, points[1:]):
            if start == finish:
                continue
            edge = len(edges)
            edges.append((element, source, start, finish))
            adjacency[start].append(edge)
            adjacency[finish].append(edge)
            source_edges[source].append(edge)

    removed, visited = set(), set()
    for start in adjacency:
        if start in visited:
            continue
        pending, nodes, component = [start], set(), set()
        while pending:
            node = pending.pop()
            if node in nodes:
                continue
            nodes.add(node)
            for edge in adjacency[node]:
                component.add(edge)
                _, _, a, b = edges[edge]
                pending.append(b if a == node else a)
        visited.update(nodes)
        if not nodes & terminals:
            removed.update(component)

    protected = terminals | named_points
    while True:
        # Work in synchronous waves: removing short orphan branches can expose
        # a longer tail on the next wave. Parallel duplicate segments count as
        # one physical branch, but all their SVG edges are removed together.
        live = {}
        for node, attached in adjacency.items():
            neighbors = defaultdict(list)
            for edge in attached:
                if edge not in removed:
                    _, _, a, b = edges[edge]
                    neighbors[b if node == a else a].append(edge)
            live[node] = neighbors
        wave = set()
        for start, neighbors in live.items():
            if start in protected or len(neighbors) != 1:
                continue
            node, previous, candidate = start, None, []
            while True:
                options = [(point, attached) for point, attached in live[node].items()
                           if point != previous]
                if len(options) != 1:
                    break
                next_node, attached = options[0]
                candidate.extend(attached)
                previous, node = node, next_node
                # A named stub is intentional. At an active pin, two wire
                # directions plus the pin form a real branch junction; an
                # otherwise open wire ending directly at that pin stays.
                if node in named_points:
                    break
                branches = len(live[node]) + (1 if node in terminals else 0)
                if branches >= 3:
                    wave.update(candidate)
                    break
                if node in terminals or len(live[node]) != 2:
                    break
        if not wave:
            break
        removed.update(wave)

    remove = set()
    for element, matches in label_matches.items():
        attached = [edge for source, _ in matches for edge in source_edges[source]]
        if attached and all(edge in removed for edge in attached):
            remove.add(element)
    for element, point in dots:
        directions = set()
        for edge in adjacency.get(point, []):
            if edge in removed:
                continue
            _, _, a, b = edges[edge]
            endpoint = b if a == point else a
            dx, dy = endpoint[0] - point[0], endpoint[1] - point[1]
            length = math.hypot(dx, dy)
            if length:
                directions.add((round(dx / length, 6), round(dy / length, 6)))
        # A surviving symbol pin is an additional terminal at a wire midpoint.
        branches = len(directions) + (1 if point in terminals else 0)
        if branches < 3:
            remove.add(element)

    changed = {edges[edge][0] for edge in removed}
    rewritten = 0
    for element in changed:
        remaining = [(a, b) for edge, (owner, _, a, b) in enumerate(edges)
                     if owner is element and edge not in removed]
        if not remaining:
            remove.add(element)
            continue
        inverse = inverse_matrix(contexts[element][1])
        pieces = [(transform_point(inverse, *a), transform_point(inverse, *b))
                  for a, b in remaining]
        element.tag = '{%s}path' % SVG
        for attribute in ('x1', 'y1', 'x2', 'y2', 'points'):
            element.attrib.pop(attribute, None)
        element.set('d', ' '.join(f'M {a[0]:.12g} {a[1]:.12g} L {b[0]:.12g} {b[1]:.12g}'
                                 for a, b in pieces))
        rewritten += 1
    for element in remove:
        contexts[element][0].remove(element)
    return len(remove) + rewritten


def add_node_ports(root, ignore_power_port=True):
    """Copy existing I/O symbols onto unoccupied endpoints of matching nets.

    Infer connectivity from straight wire geometry and visible net labels.
    Crossing interiors only join at a junction dot; ambiguous net names or
    unsupported geometry are left alone. No source wire or symbol is moved.
    """
    from collections import defaultdict

    contexts = annotation_contexts(root)
    symbols = io_port_labels(root, with_symbols=True)
    if not symbols:
        return 0
    templates, conflicting = {}, set()
    label_boxes = parameter_bounds(root, list(symbols), False)
    for (label, symbol), box in zip(symbols.items(), label_boxes):
        name = ''.join(label.itertext()).strip()
        if not name or (ignore_power_port and re.search(r'vdd|vss', name, re.I)):
            continue
        if symbol.tag.rsplit('}', 1)[-1] != 'polygon':
            continue
        segments = body_line_segments(symbol, contexts[symbol][1])
        if len(segments) < 3:
            continue
        inverse = inverse_matrix(contexts[label][1])
        points = [transform_point(inverse, *a) for a, _ in segments]
        left, right = min(p[0] for p in points), max(p[0] for p in points)
        bottom, top = min(p[1] for p in points), max(p[1] for p in points)
        label_x, _ = transform_point(inverse, (box[0]+box[2])/2, (box[1]+box[3])/2)
        # The connection is opposite the name: an input's tip or an output's
        # flat edge. Merely pointing every arrow inward would reverse outputs.
        sign = -1 if label_x < (left + right) / 2 else 1
        contact = (right if sign < 0 else left, (bottom + top) / 2)
        if not any(body_point_on_segment(contact, a, b) is not None
                   for a, b in zip(points, points[1:] + points[:1])):
            continue
        matrix = contexts[label][1]
        sx, sy = math.hypot(*matrix[:2]), math.hypot(*matrix[2:4])
        shape = [(sign * (x-contact[0]) * sx, (y-contact[1]) * sy) for x, y in points]
        signature = frozenset((round(x, 6), round(y, 6)) for x, y in shape)
        if name in templates and templates[name][1] != signature:
            conflicting.add(name)
        templates[name] = shape, signature
    for name in conflicting:
        templates.pop(name, None)
    if not templates:
        return 0

    key = lambda p: (round(p[0], 6), round(p[1], 6))
    segments, dots, labels, occupied = [], set(), [], []
    for element, (_, matrix) in contexts.items():
        classes = set(element.get('class', '').split())
        tag = element.tag.rsplit('}', 1)[-1]
        if 'wire_drawing' in classes and tag in GEOMETRY:
            if tag == 'circle':
                dots.add(key(transform_point(matrix, float(element.get('cx', '0')),
                                             float(element.get('cy', '0')))))
            else:
                pieces = body_line_segments(element, matrix)
                if not pieces:
                    return 0
                segments.extend((key(a), key(b)) for a, b in pieces)
        if tag == 'text' and 'wire_label' in classes:
            labels.append(element)
        if classes & {'pin_drawing', 'annotate_drawing9'} and tag in GEOMETRY:
            if tag == 'rect':
                x, y = float(element.get('x', '0')), float(element.get('y', '0'))
                w, h = float(element.get('width', '0')), float(element.get('height', '0'))
                points = [transform_point(matrix, x+dx, y+dy)
                          for dx, dy in ((0, 0), (w, 0), (w, h), (0, h))]
            elif tag in ('circle', 'ellipse'):
                x, y = float(element.get('cx', '0')), float(element.get('cy', '0'))
                rx = float(element.get('r', element.get('rx', '0')))
                ry = float(element.get('r', element.get('ry', '0')))
                points = [transform_point(matrix, x+dx*rx, y+dy*ry)
                          for dx, dy in ((-1, -1), (1, -1), (1, 1), (-1, 1))]
            else:
                points = [point for pair in body_line_segments(element, matrix) for point in pair]
            if not points:
                return 0
            occupied.append((min(p[0] for p in points), min(p[1] for p in points),
                             max(p[0] for p in points), max(p[1] for p in points)))
    if not segments:
        return 0

    # Union segments at their endpoints and explicit junctions, including
    # endpoint-to-interior T connections and duplicate collinear segments.
    parents = list(range(len(segments)))
    def component(index):
        while parents[index] != index:
            parents[index] = parents[parents[index]]
            index = parents[index]
        return index
    endpoints = {point for pair in segments for point in pair}
    incident = {}
    for point in sorted(endpoints | dots):
        attached = [i for i, (a, b) in enumerate(segments)
                    if body_point_on_segment(point, a, b) is not None]
        incident[point] = attached
        for index in attached[1:]:
            parents[component(index)] = component(attached[0])

    names, matched_labels, ambiguous = defaultdict(set), defaultdict(list), set()
    boxes = parameter_bounds(root, labels, False) if labels else []
    for label, box in zip(labels, boxes):
        distances = [body_segment_box_distance(a, b, box) for a, b in segments]
        nearest = min(distances)
        matrix = contexts[label][1]
        size = effective_font_size(label, contexts) * max(math.hypot(*matrix[:2]),
                                                          math.hypot(*matrix[2:4]))
        if nearest > size:
            continue
        matches = {component(i) for i, distance in enumerate(distances)
                   if distance <= nearest + 1e-6}
        if len(matches) != 1:
            ambiguous.update(matches)
            continue
        owner = matches.pop()
        names[owner].add(''.join(label.itertext()).strip())
        matched_labels[owner].append(label)

    count, labelled = 0, set()
    for point in sorted(endpoints):
        attached = incident[point]
        if not attached:
            continue
        owner = component(attached[0])
        if owner in ambiguous or len(names[owner]) != 1:
            continue
        name = next(iter(names[owner]))
        if name not in templates:
            continue
        if any(box[0]-1e-5 <= point[0] <= box[2]+1e-5 and
               box[1]-1e-5 <= point[1] <= box[3]+1e-5 for box in occupied):
            continue
        directions = set()
        for index in attached:
            for other in segments[index]:
                dx, dy = other[0]-point[0], other[1]-point[1]
                length = math.hypot(dx, dy)
                if length > 1e-6:
                    directions.add((round(dx/length, 6), round(dy/length, 6)))
        if len(directions) != 1:
            continue
        dx, dy = next(iter(directions))
        length = math.hypot(dx, dy)
        ux, uy = -dx/length, -dy/length
        points = [(point[0]+ux*x-uy*y, point[1]+uy*x+ux*y)
                  for x, y in templates[name][0]]
        ET.SubElement(root, '{%s}polygon' % SVG, {
            'class': 'annotate_drawing9', 'data-node-port': name,
            'data-node-x': f'{point[0]:.12g}', 'data-node-y': f'{point[1]:.12g}',
            'points': ' '.join(f'{x:.12g},{y:.12g}' for x, y in points),
        })
        labelled.add(owner)
        count += 1
    for owner in labelled:
        for label in matched_labels[owner]:
            label.set('data-node-port-label', next(iter(names[owner])))
    return count


def clean(source, thickness=3.5, padding=32, io_color=IO_COLOR, show_wl=True,
          *, show_instance_number=False, show_instance_name=False, instance_labels=None,
          show_fingers=False, show_multiplier=False, ignore_disabled=False,
          instance_port_color=PORT_COLOR, text_scale=1.0,
          annotation_color=ANNOTATION_COLOR, bold_annotations=False,
          annotation_background=True, io_label_color=PORT_COLOR, transparent_background=False,
          optimize_positions=True, hide_body=False,
          show_ports_on_node=False, ignore_power_port=True, show_wl_units=False,
          show_component_values=False):
    if not math.isfinite(thickness) or not math.isfinite(padding) or thickness <= 0 or padding < 0:
        raise ValueError('Line width must be positive and padding nonnegative')
    if not math.isfinite(text_scale) or not 0.25 <= text_scale <= 4:
        raise ValueError('Text scale must be between 0.25 and 4')
    if io_label_color is None:
        io_label_color = io_color
    for name, color in (('I/O port', io_color), ('I/O name', io_label_color), ('Instance port', instance_port_color),
                        ('Annotation', annotation_color)):
        if not re.fullmatch(r'#[0-9a-fA-F]{6}', color):
            raise ValueError(f'{name} colour must be a six-digit hex colour, e.g. #0066A6')
    if ignore_disabled and (instance_labels or {}).get('filtered') != {'nlAction=ignore'}:
        raise ValueError('Ignoring disabled instances requires a filtered export from the '
                         'Sch2PNG Virtuoso menu; a flat SVG has no reliable disabled-instance status.')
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
    normalize_cadence_classes(root)
    normalize_root_transform(root)
    if hide_body:
        hidden = hide_mos_body_connections(root)
        root.set('data-hidden-mos-bodies', str(hidden))
    if ignore_disabled:
        cleaned = remove_wire_artifacts(root)
        root.set('data-cleaned-wire-artifacts', str(cleaned))
    if show_ports_on_node:
        added = add_node_ports(root, ignore_power_port)
        root.set('data-node-port-count', str(added))
    io_labels = io_port_labels(root) if io_label_color != instance_port_color else set()
    source_pairs = {}
    labels = transistor_labels(root, text_scale, annotation_color=annotation_color,
                               bold_annotations=bold_annotations,
                               annotation_background=annotation_background,
                               avoid_collisions=not optimize_positions,
                               source_pairs=source_pairs, show_units=show_wl_units) if show_wl else []
    parameters = parameter_labels(root, show_fingers, show_multiplier)
    component_values = component_value_labels(root) if show_component_values else {}
    styled_values = {**parameters, **component_values}
    contexts = annotation_contexts(root)
    groups = group_device_annotations(source_pairs, parameters, contexts) if optimize_positions else {}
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
                        or element in styled_values
                        or ('text_drawing' in classes and bool(RATIO.fullmatch(content))))
            else:
                continue
            if not keep:
                parent.remove(element)
                continue
            if element in styled_values:
                rewrite_parameter(element, styled_values[element], contexts)
            if tag in GEOMETRY:
                add_style(element, f'stroke-width:{thickness};vector-effect:none')
                if 'wire_drawing' in classes and tag in ('line', 'path', 'polyline'):
                    add_style(element, 'stroke-linecap:round;stroke-linejoin:round')
            if tag == 'text' and 'pin_label' in classes:
                color = io_label_color if element in io_labels else instance_port_color
                add_style(element, f'fill:{color};stroke:none')
            if tag == 'text' and 'data-node-port-label' in element.attrib:
                add_style(element, f'fill:{io_label_color};stroke:none')
            if tag == 'circle' and 'wire_drawing' in classes:
                element.set('r', f"{float(element.get('r')) * 0.9:g}")
                add_style(element, f'stroke-width:{thickness * 0.9:g};stroke:#000000;fill:#000000')
            if 'pin_drawing' in classes:
                add_style(element, f'stroke:{instance_port_color};fill:{instance_port_color};stroke-width:0.8')
                if tag == 'rect':
                    # Keep pin centres fixed while shrinking square markers.
                    cx = float(element.get('x')) + float(element.get('width')) / 2
                    cy = float(element.get('y')) + float(element.get('height')) / 2
                    element.set('x', f'{cx-2:g}')
                    element.set('y', f'{cy-2:g}')
                    element.set('width', '4')
                    element.set('height', '4')
            if 'annotate_drawing9' in classes:

                # Cadence's top-level I/O port arrows.
                add_style(element, f'stroke:{io_color};fill:{io_color}')
    for element in parameters:
        make_parameter_upright(root, element, contexts)
    # Classify ports and resolve original baselines before resizing labels.
    # Fractions already include text_scale in their layout and bounds.
    scale_text(root, text_scale)
    contexts = annotation_contexts(root)
    for element in styled_values:
        style_annotation(element, annotation_color, bold_annotations,
                         effective_font_size(element, contexts))
    root.extend(labels)
    # Use exactly the same text layout for measurement, SVG and PNG.
    prepare_fonts(root)
    root.set('preserveAspectRatio', 'xMidYMid meet')
    if transparent_background:
        add_style(root, 'background:none;background-color:transparent')
    if optimize_positions:
        optimize_annotation_positions(root, labels, parameters, groups, text_scale, bold_annotations)
    crop_to_drawing(root, padding, parameter_bounds(root, styled_values, bold_annotations))
    return tree


DEFAULTS = {
    'png_width': 4400, 'line_width': 3.5, 'padding': 32,
    'io_color': IO_COLOR, 'io_label_color': PORT_COLOR, 'show_wl': 'true', 'show_wl_units': 'false',
    'show_instance_number': 'false', 'show_instance_name': 'false',
    'show_fingers': 'false', 'show_multiplier': 'false',
    'show_component_values': 'false',
    'instance_port_color': PORT_COLOR, 'text_scale': 1.0,
    'annotation_color': ANNOTATION_COLOR, 'bold_annotations': 'false',
    'annotation_background': 'true', 'transparent_background': 'false',
    'optimize_annotations': 'true',
    'hide_body': 'false',
    'show_ports_on_node': 'false', 'ignore_power_port': 'true',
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
    if args.show_wl_units is None:
        args.show_wl_units = (ask('Show W/L units (auto nm/um)? (y/n)', 'n', yes_no)
                              if args.show_wl == 'true' else 'false')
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
    if args.show_fingers is None:
        args.show_fingers = ask('Include finger counts? (y/n)', 'n', yes_no)
    if args.show_multiplier is None:
        args.show_multiplier = ask('Include multiplier annotations? (y/n)', 'n', yes_no)
    if args.show_component_values is None:
        args.show_component_values = ask('Show component values (R/C)? (y/n)', 'n', yes_no)
    if args.hide_body is None:
        args.hide_body = ask('Hide MOSFET body connections? (y/n)', 'n', yes_no)
    if args.show_ports_on_node is None:
        args.show_ports_on_node = ask('Show ports on the node? (y/n)', 'n', yes_no)
    if args.ignore_power_port is None:
        args.ignore_power_port = (ask('Ignore power port (names containing vdd/vss)? (y/n)',
                                     'y', yes_no)
                                  if args.show_ports_on_node == 'true' else 'true')
    if args.annotation_color is None:
        args.annotation_color = ask('Annotation colour (W/L, nf, m, R/C; #RRGGBB)',
            DEFAULTS['annotation_color'],
            valid=lambda v: bool(re.fullmatch(r'#[0-9a-fA-F]{6}', v)),
            hint='Enter a colour such as #0066A6.')
    if args.bold_annotations is None:
        args.bold_annotations = ask('Bold annotations (W/L, nf, m, R/C)? (y/n)', 'n', yes_no)
    if args.annotation_background is None:
        args.annotation_background = ask('White W/L background? (y/n)', 'y', yes_no)
    if args.optimize_annotations is None:
        args.optimize_annotations = ask('Optimize annotation placement? (y/n)', 'y', yes_no)
    if args.transparent_background is None:
        args.transparent_background = ask('Transparent export background? (y/n)', 'n', yes_no)
    if args.instance_port_color is None:
        args.instance_port_color = ask('Instance port colour (#RRGGBB)', DEFAULTS['instance_port_color'],
            valid=lambda v: bool(re.fullmatch(r'#[0-9a-fA-F]{6}', v)),
            hint='Enter a colour such as #0066A6.')
    if args.line_width is None:
        args.line_width = ask('Wire thickness (SVG units)', DEFAULTS['line_width'], float,
                              lambda v: math.isfinite(v) and v > 0,
                              'Enter a positive finite number.')
    if args.text_scale is None:
        args.text_scale = ask('Text scale (0.25–4; 1 = 100%)', DEFAULTS['text_scale'], float,
                              lambda v: math.isfinite(v) and 0.25 <= v <= 4,
                              'Enter a number between 0.25 and 4.')
    if args.padding is None:
        args.padding = ask('Crop margin (SVG units)', DEFAULTS['padding'], float,
                           lambda v: math.isfinite(v) and v >= 0,
                           'Enter a nonnegative finite number.')
    if args.io_color is None:
        args.io_color = ask('I/O port colour (#RRGGBB)', DEFAULTS['io_color'],
                            valid=lambda v: bool(re.fullmatch(r'#[0-9a-fA-F]{6}', v)),
                            hint='Enter a colour such as #91C9E8.')
    if args.io_label_color is None:
        args.io_label_color = ask('I/O name colour (#RRGGBB)', DEFAULTS['io_label_color'],
                                  valid=lambda v: bool(re.fullmatch(r'#[0-9a-fA-F]{6}', v)),
                                  hint='Enter a colour such as #0066A6.')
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
    parser.add_argument('--text-scale', type=float,
                        help='Scale all labels from 0.25 to 4; 1 = 100%% (default: 1)')
    parser.add_argument('--annotation-color',
                        help=f'W/L, nf, m and R/C value colour as #RRGGBB (default: {ANNOTATION_COLOR})')
    parser.add_argument('--bold-annotations', choices=('true', 'false'),
                        help='Embolden W/L, nf, m and R/C value labels (default: false)')
    parser.add_argument('--annotation-background', choices=('true', 'false'),
                        help='White backdrop behind W/L fractions (default: true)')
    parser.add_argument('--optimize-annotations', choices=('true', 'false'),
                        help='Reduce overlap using nearby annotation placement (default: true)')
    parser.add_argument('--transparent-background', choices=('true', 'false'),
                        help='Transparent PNG/cleaned SVG canvas (default: false)')
    parser.add_argument('--padding', type=float, help='Crop margin (default: 32)')
    parser.add_argument('--io-color', help=f'Top-level I/O arrow colour (default: {IO_COLOR})')
    parser.add_argument('--io-label-color', help=f'I/O name colour (default: {PORT_COLOR})')
    parser.add_argument('--instance-port-color', help=f'Instance pin and label colour (default: {PORT_COLOR})')
    parser.add_argument('--show-fingers', choices=('true', 'false'), help='Include finger counts (default: false)')
    parser.add_argument('--show-multiplier', choices=('true', 'false'), help='Include multipliers (default: false)')
    parser.add_argument('--show-component-values', choices=('true', 'false'),
                        help='Retain displayed resistor/capacitor values (default: false)')
    parser.add_argument('--hide-body', choices=('true', 'false'),
                        help='Hide recognized MOSFET body leads, pins and attached branches (default: false)')
    parser.add_argument('--show-ports-on-node', choices=('true', 'false'),
                        help='Attach existing I/O symbols to matching named wire endpoints (default: false)')
    parser.add_argument('--ignore-power-port', choices=('true', 'false'),
                        help='Skip added node ports for names containing vdd/vss, ignoring case (default: true)')
    parser.add_argument('--ignore-disabled', choices=('true', 'false'), default='false',
                        help='Require a Cadence export filtered by nlAction=ignore (default: false)')
    parser.add_argument('--font-file', type=Path,
                        help='Optional .ttf/.otf/.ttc font file; otherwise detect an installed font')
    parser.add_argument('--show-wl', choices=('true', 'false'),
                        help='Show transistor W/L fractions (default: true)')
    parser.add_argument('--show-wl-units', choices=('true', 'false'),
                        help='Append W/L units: nm below 1 micrometre, otherwise µm (default: false)')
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
    if not math.isfinite(args.text_scale) or not 0.25 <= args.text_scale <= 4:
        parser.error('--text-scale must be between 0.25 and 4')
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
                     show_wl_units=args.show_wl_units == 'true',
                     show_instance_number=args.show_instance_number == 'true',
                     show_instance_name=args.show_instance_name == 'true',
                     instance_labels=identities,
                     show_fingers=args.show_fingers == 'true',
                     show_multiplier=args.show_multiplier == 'true',
                     show_component_values=args.show_component_values == 'true',
                     ignore_disabled=args.ignore_disabled == 'true',
                     instance_port_color=args.instance_port_color,
                     text_scale=args.text_scale,
                     annotation_color=args.annotation_color,
                     bold_annotations=args.bold_annotations == 'true',
                     annotation_background=args.annotation_background == 'true',
                     io_label_color=args.io_label_color,
                     transparent_background=args.transparent_background == 'true',
                     optimize_positions=args.optimize_annotations == 'true',
                     hide_body=args.hide_body == 'true',
                     show_ports_on_node=args.show_ports_on_node == 'true',
                     ignore_power_port=args.ignore_power_port == 'true')
        if args.show_ports_on_node == 'true':
            print(f'Added node ports: {tree.getroot().get("data-node-port-count", "0")}', file=sys.stderr)
        if args.png:
            background = None if args.transparent_background == 'true' else '#ffffff'
            data = render(tree.getroot(), background=background, width=args.png_width)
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
