"""Animated facecam frames: setting keys and validation (drawing lives further down)."""
import styling

KEYS = ('frame_style', 'frame_c1', 'frame_c2', 'frame_thickness', 'frame_glow', 'frame_radius',
        'frame_speed', 'frame_name', 'frame_name_text', 'frame_name_pos', 'frame_live')
STYLES = ('none', 'neon', 'ring', 'hud', 'sticker', 'glass', 'live', 'glitch', 'gold', 'duo')
DEFAULTS = {'frame_style': 'none', 'frame_c1': '#39F3FF', 'frame_c2': '#9B5CFF', 'frame_thickness': 4.0, 'frame_glow': 18.0,
            'frame_radius': 16.0, 'frame_speed': 1.0, 'frame_name': False, 'frame_name_text': '', 'frame_name_pos': 'bottom',
            'frame_live': False}
NUMBERS = {'frame_thickness': (1, 10, 'Frame thickness'), 'frame_glow': (0, 40, 'Frame glow'),
           'frame_radius': (0, 60, 'Frame corner roundness'), 'frame_speed': (0.3, 2.5, 'Frame speed')}


def _flag(body, key, message):
    value = body.get(key)
    if value in (None, ''):
        return DEFAULTS[key]
    if not isinstance(value, bool):
        raise ValueError(message)
    return value


def settings(body):
    """Validated frame settings (all keys, defaults filled) or None when no frame is chosen. Raises ValueError."""
    style = body.get('frame_style')
    if style in (None, '', 'none'):
        return None
    if style not in STYLES:
        raise ValueError('Choose a facecam frame style.')
    out = {'frame_style': style}
    for key in ('frame_c1', 'frame_c2'):
        out[key] = styling.hexcolor(body.get(key), DEFAULTS[key]).upper()
    for key, (lo, hi, name) in NUMBERS.items():
        out[key] = styling.number(body.get(key), DEFAULTS[key], lo, hi, name)
    out['frame_name'] = _flag(body, 'frame_name', 'Name tag must be on or off.')
    out['frame_name_text'] = styling.text_field(body.get('frame_name_text'), 30, 'Name tag text')
    pos = body.get('frame_name_pos')
    pos = DEFAULTS['frame_name_pos'] if pos in (None, '') else pos
    if pos not in ('bottom', 'corner'):
        raise ValueError('Name tag position must be bottom or corner.')
    out['frame_name_pos'] = pos
    out['frame_live'] = _flag(body, 'frame_live', 'Live badge must be on or off.')
    return out


def card(fs, layout):
    return fs is not None and layout in ('stack', 'bottom', 'side')


def layout_frame(body, layout, width):
    """Layout hints for the graph: {'card', 'radius'} or None when no frame applies."""
    fs = settings(body)
    if fs is None or body.get('template') not in (None, '', 'none'):
        return None
    k = width / 288
    radius = 0 if layout == 'circle' else round(6 * k) if fs['frame_style'] == 'hud' else round(fs['frame_radius'] * k)
    return {'card': card(fs, layout), 'radius': radius}
