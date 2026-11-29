"""Opening-heading looks beyond the four ASS ones: setting keys and validation (drawing is added in later tasks)."""
import styling

KEYS = ('hook_in', 'hook_pos', 'hook_key', 'hook_c1', 'hook_c2', 'hook_size')
OLD_LOOKS = ('impact', 'neon', 'banner', 'box')
NEW_LOOKS = ('impact2', 'highlight', 'glass', 'outline', 'split', 'news', 'gradient', 'bubble')
ENTRANCES = ('pop', 'slide', 'drop', 'punch', 'wipe', 'type')
POSITIONS = ('under_cam', 'middle', 'over_cam')
DEFAULTS = {'hook_in': 'pop', 'hook_pos': 'under_cam', 'hook_key': '', 'hook_c1': '#FFE600', 'hook_c2': '#FF3D6E', 'hook_size': 1.0}
# A new look whose text cannot be drawn (e.g. Hindi) is written as the closest old ASS look.
FALLBACK = {'impact2': 'impact', 'outline': 'impact', 'gradient': 'impact', 'highlight': 'banner', 'split': 'banner',
            'glass': 'box', 'bubble': 'box', 'news': 'box'}


def _choice(body, key, allowed, message):
    value = body.get(key)
    value = DEFAULTS[key] if value in (None, '') else value
    if value not in allowed:
        raise ValueError(message)
    return value


def settings(body):
    """Validated heading settings (all 6 keys plus hook_style, defaults filled) for a new look, else None.
    The keys are validated whenever present, even with an old look. Raises ValueError."""
    entrance = _choice(body, 'hook_in', ENTRANCES, 'Choose a heading entrance: pop, slide, drop, punch, wipe or type.')
    position = _choice(body, 'hook_pos', POSITIONS, 'Choose where the heading goes: under the facecam, middle or over the facecam.')
    c1 = styling.hexcolor(body.get('hook_c1'), DEFAULTS['hook_c1']).upper()
    c2 = styling.hexcolor(body.get('hook_c2'), DEFAULTS['hook_c2']).upper()
    size = styling.number(body.get('hook_size'), DEFAULTS['hook_size'], .7, 1.4, 'Heading size')
    key = styling.text_field(body.get('hook_key'), 30, 'key word')
    look = body.get('hook_style')
    if look not in NEW_LOOKS:
        return None
    return {'hook_style': look, 'hook_in': entrance, 'hook_pos': position, 'hook_key': key, 'hook_c1': c1, 'hook_c2': c2,
            'hook_size': size}
