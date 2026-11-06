from workspace import theme


def test_a_design_becomes_the_apps_theme():
    css = theme.theme_css({'direction': 'Calm and clinical for a sterile-processing floor.', 'accent': '#0f766e',
                           'background': '#f4f7f6', 'surface': '#ffffff', 'text': '#13201d', 'type': 'humanist',
                           'corners': 'sharp', 'density': 'compact', 'navigation': 'side'})
    assert '--accent: #0f766e; --accent-ink: #ffffff;' in css
    assert '--radius: 4px;' in css and '--pad: 12px;' in css and 'Seravek' in css
    assert 'grid-template-columns: 232px 1fr' in css and 'Calm and clinical' in css
    assert '@media (prefers-color-scheme: dark)' in css  # a light design still follows the viewer's dark mode


def test_unreadable_or_missing_colours_fall_back():
    c = theme.colours({'accent': '#fafafa', 'background': '#ffffff', 'surface': 'white', 'text': '#dddddd'})
    assert c['surface'] == '#ffffff' and c['text'] == theme.DEFAULT['text'] and c['accent'] == theme.DEFAULT['accent']
    dark = theme.colours({'accent': '#7dd3fc', 'background': '#0b1220', 'surface': '#111a2e', 'text': '#333333'})
    assert dark['dark'] and dark['text'] == '#f1f3f7' and dark['accent_ink'] == '#111111'
    assert theme.contrast('#ffffff', '#000000') == 21


def test_no_design_keeps_the_scaffold_look_and_unknown_words_use_defaults():
    assert theme.theme_css({}).startswith('/*') and ':root' not in theme.theme_css({'direction': ' '})
    css = theme.theme_css({'accent': '#b45309', 'type': 'comic', 'corners': 'wobbly', 'navigation': 'top'})
    assert 'system-ui' in css and '--radius: 10px;' in css and '232px' not in css
    assert '*/' not in theme.theme_css({'direction': 'evil */ body{}'}).split('\n', 2)[0][:-2]
    assert theme.design_markdown({})[:1] == [] and theme.design_markdown({'direction': 'Warm.'})[0] == '## Visual design'
