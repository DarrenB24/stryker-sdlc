"""The built app's public/theme.css, from the visual design the interface agent chose (models.VisualDesign).

Every node-web app starts from one scaffold whose styles.css no feature task may edit (parallel tasks would clash
in it), so before this every app looked the same. The design varies what can safely vary per app: colours, type,
corners, density and where the navigation sits. Colours are checked for contrast here rather than trusted, so a
poor pick falls back to a readable one instead of shipping grey on grey."""
import re

TYPE = {  # (body, headings): system font stacks only, so the app needs no network to look right
    'system': ('system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',) * 2,
    'humanist': ('Seravek, "Gill Sans Nova", Ubuntu, Calibri, "DejaVu Sans", source-sans-pro, sans-serif',) * 2,
    'geometric': ('Avenir, Montserrat, Corbel, "URW Gothic", source-sans-pro, sans-serif',) * 2,
    'editorial': ('Seravek, "Gill Sans Nova", Ubuntu, Calibri, "DejaVu Sans", sans-serif',
                  'Charter, "Bitstream Charter", "Sitka Text", Cambria, Georgia, serif'),
    'technical': ('system-ui, -apple-system, "Segoe UI", Roboto, sans-serif',
                  'ui-monospace, "Cascadia Code", "Source Code Pro", Menlo, Consolas, monospace'),
    'rounded': ('ui-rounded, "Hiragino Maru Gothic ProN", Quicksand, Comfortaa, Manjari, "Arial Rounded MT", Calibri, sans-serif',) * 2,
}
CORNERS = {'sharp': (4, 3), 'soft': (10, 8), 'round': (18, 12)}  # (cards, controls) in px
DENSITY = {'compact': (12, 10, 14), 'comfortable': (18, 16, 15), 'airy': (26, 22, 16)}  # (card padding, gap, body px)
DEFAULT = {'accent': '#4f46e5', 'background': '#f5f6f8', 'surface': '#ffffff', 'text': '#1d2330'}

SIDE_NAV = '''
/* Side navigation: for many pages, or a tool someone keeps open all day. */
@media (min-width: 900px) {
  body { display: grid; grid-template-columns: 232px 1fr; }
  .app-header { position: sticky; top: 0; height: 100vh; flex-direction: column; align-items: stretch; gap: 20px;
    padding: 20px 14px; border-bottom: 0; border-right: 1px solid var(--line); }
  .tabs { flex-direction: column; }
  .tabs a { padding: 9px 12px; }
  .view { margin: 0; width: 100%; max-width: 1180px; padding: calc(var(--gap) * 2); }
}
'''


def _hex(value: str) -> str | None:
    m = re.fullmatch(r'#?([0-9a-fA-F]{6}|[0-9a-fA-F]{3})', (value or '').strip())
    if not m:
        return None
    h = m.group(1)
    return '#' + (''.join(c * 2 for c in h) if len(h) == 3 else h).lower()


def _luminance(hex_colour: str) -> float:
    def channel(c):
        c = c / 255
        return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4
    r, g, b = (int(hex_colour[i:i + 2], 16) for i in (1, 3, 5))
    return 0.2126 * channel(r) + 0.7152 * channel(g) + 0.0722 * channel(b)


def contrast(a: str, b: str) -> float:
    la, lb = sorted((_luminance(a), _luminance(b)), reverse=True)
    return (la + 0.05) / (lb + 0.05)


def colours(design: dict) -> dict:
    """The design's colours, each replaced by the default when it is not a colour or would be hard to read: text
    must reach 4.5:1 on both background and surface, and the accent 3:1 against the surface it sits on."""
    out = {k: _hex(design.get(k, '')) or v for k, v in DEFAULT.items()}
    dark = _luminance(out['background']) < 0.2
    if dark != (_luminance(out['surface']) < 0.2):
        out['surface'] = out['background']
    if min(contrast(out['text'], out['background']), contrast(out['text'], out['surface'])) < 4.5:
        out['text'] = '#f1f3f7' if dark else DEFAULT['text']
    if contrast(out['accent'], out['surface']) < 3:
        out['accent'] = '#818cf8' if dark else DEFAULT['accent']
    out['accent_ink'] = '#ffffff' if contrast('#ffffff', out['accent']) >= contrast('#111111', out['accent']) else '#111111'
    out['dark'] = dark
    return out


def theme_css(design: dict | None) -> str:
    """theme.css for one app. Loaded after styles.css, so its tokens win; an empty design keeps the scaffold's look."""
    design = design or {}
    if not any(str(v).strip() for v in design.values()):
        return '/* No visual design chosen: the scaffold\'s default look (styles.css). */\n'
    c = colours(design)
    body, head = TYPE.get(str(design.get('type', '')).strip().lower(), TYPE['system'])
    radius, control = CORNERS.get(str(design.get('corners', '')).strip().lower(), CORNERS['soft'])
    pad, gap, size = DENSITY.get(str(design.get('density', '')).strip().lower(), DENSITY['comfortable'])
    direction = ' '.join(str(design.get('direction', '')).split()).replace('*/', '')
    lines = [f'/* This app\'s look, chosen with its screens: {direction or "no direction given"}',
             '   Generated from the functional spec (theme.py); features use these variables, never their own colours. */',
             ':root {',
             f'  --accent: {c["accent"]}; --accent-ink: {c["accent_ink"]};',
             f'  --bg: {c["background"]}; --surface: {c["surface"]}; --text: {c["text"]};',
             '  --muted: color-mix(in srgb, var(--text) 62%, var(--surface));',
             '  --line: color-mix(in srgb, var(--text) 13%, var(--surface));',
             '  --accent-soft: color-mix(in srgb, var(--accent) 12%, var(--surface));',
             f'  --radius: {radius}px; --radius-sm: {control}px; --pad: {pad}px; --gap: {gap}px;',
             f'  --font: {body}; --font-head: {head};',
             f'  font-size: {size}px;' + (' color-scheme: dark;' if c['dark'] else ''),
             '}']
    if not c['dark']:
        # A light design still follows the viewer's dark mode: the same accent over surfaces tinted with it.
        lines += ['@media (prefers-color-scheme: dark) {', '  :root {',
                  '    --bg: color-mix(in srgb, var(--accent) 7%, #0d0f14); --surface: color-mix(in srgb, var(--accent) 9%, #161a22);',
                  '    --text: #e9ebf0; --accent: color-mix(in srgb, ' + c['accent'] + ' 70%, #ffffff);',
                  '    --accent-ink: #0d0f14; color-scheme: dark;', '  }', '}']
    if str(design.get('navigation', '')).strip().lower() == 'side':
        lines.append(SIDE_NAV.strip('\n'))
    return '\n'.join(lines) + '\n'


def design_markdown(design: dict | None) -> list[str]:
    """The Visual design section of FUNCTIONAL_SPEC.md."""
    design = design or {}
    if not any(str(v).strip() for v in design.values()):
        return []
    c = colours(design)
    facts = [f'{label}: {str(design.get(key, "")).strip()}' for key, label in
             (('type', 'Type'), ('corners', 'Corners'), ('density', 'Density'), ('navigation', 'Navigation')) if str(design.get(key, '')).strip()]
    return ['## Visual design', '', ' '.join(str(design.get('direction', '')).split()) or '-', '',
            f'Colours: accent {c["accent"]}, background {c["background"]}, surface {c["surface"]}, text {c["text"]}.'
            + (' ' + ' · '.join(facts) if facts else ''), '']
