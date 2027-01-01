r"""Cut the dashboard's two fonts down to what it uses, into static/admin_dashboard/vendor/.

Run it after adding an icon (test_vendor_assets.py says so when one is missing):

    cd plugins/installed/admin_dashboard/frontend
    npm pack remixicon@4.6.0 inter-ui@4.1.0 && for t in *.tgz; do mkdir -p src-$t; tar xzf $t -C src-$t; done
    uv run --no-project --with fonttools --with brotli python build_fonts.py \
        src-remixicon-4.6.0.tgz/package src-inter-ui-4.1.0.tgz/package

Remix Icon 4.6.0 is under Apache 2.0, Inter 4.1 under the SIL Open Font License 1.1.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

from fontTools import subset

HERE = Path(__file__).resolve()
ROOT = HERE.parents[4]
OUT = HERE.parents[1] / 'static' / 'admin_dashboard' / 'vendor'
ICON = re.compile(r'\bri-[a-z0-9]+(?:-[a-z0-9]+)*\b')
#: Two files, so a browser fetches the second only for a page that has such letters.
INTER = {
    'inter.woff2': 'U+0000-024F,U+02B0-02FF,U+0300-036F,U+2000-206F,U+20A0-20CF,U+2100-214F,'
    'U+2190-21FF,U+2212,U+2215,U+2248,U+2260-2265,U+2318,U+2713-2717',
    'inter-more.woff2': 'U+0250-02AF,U+0370-052F,U+1E00-1FFF',
}


def used_icons() -> set[str]:
    names: set[str] = set()
    for folder in ('plugins', 'core', 'themes'):
        for path in (ROOT / folder).rglob('*'):
            if path.suffix in {'.html', '.js', '.py'} and 'node_modules' not in path.parts:
                names |= set(ICON.findall(path.read_text(encoding='utf-8', errors='ignore')))
    return names


def cut(source: Path, target: Path, unicodes: str) -> None:
    subset.main(
        [
            str(source),
            f'--unicodes={unicodes}',
            f'--output-file={target}',
            '--flavor=woff2',
            # Inter's alternates are most of it; these are the ones the sheets ask for.
            '--layout-features=kern,calt,ccmp,locl,mark,mkmk,tnum,cv11,ss01,ss03',
        ]
    )
    print(f'{target.name}: {source.stat().st_size:,} -> {target.stat().st_size:,} bytes')


def main(remix: Path, inter: Path) -> None:
    OUT.mkdir(exist_ok=True)
    css = (remix / 'fonts' / 'remixicon.css').read_text(encoding='utf-8')
    glyphs = dict(re.findall(r'\.(ri-[a-z0-9-]+):before \{ content: "\\([0-9a-f]+)"', css))
    icons = {name: glyphs[name] for name in sorted(used_icons()) if name in glyphs}
    cut(
        remix / 'fonts' / 'remixicon.woff2',
        OUT / 'remixicon.woff2',
        ','.join(f'U+{code}' for code in icons.values()),
    )
    for name, unicodes in INTER.items():
        cut(inter / 'variable' / 'InterVariable.woff2', OUT / name, unicodes)
    (OUT / 'fonts.css').write_text(
        '/* Built by frontend/build_fonts.py: the icons the dashboard names and the letters it\n'
        '   writes, from this store. Remix Icon 4.6.0, Apache 2.0; Inter 4.1, SIL OFL 1.1. */\n'
        + ''.join(
            '@font-face { font-family: InterVariable; font-style: normal; font-weight: 100 900; '
            f'font-display: swap; src: url("{name}") format("woff2"); unicode-range: {unicodes}; }}\n'
            for name, unicodes in INTER.items()
        )
        + '@font-face { font-family: "remixicon"; font-display: block; '
        'src: url("remixicon.woff2") format("woff2"); }\n'
        '[class^="ri-"], [class*=" ri-"] { font-family: "remixicon" !important; font-style: normal; '
        '-webkit-font-smoothing: antialiased; -moz-osx-font-smoothing: grayscale; }\n'
        + ''.join(f'.{name}:before {{ content: "\\{code}"; }}\n' for name, code in icons.items()),
        encoding='utf-8',
    )
    print(f'{len(icons)} icons')


if __name__ == '__main__':
    main(Path(sys.argv[1]), Path(sys.argv[2]))
