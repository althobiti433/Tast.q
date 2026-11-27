"""Build index.html from src/index.src.html and the district file data/makkah.json."""
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
src = (ROOT / 'src' / 'index.src.html').read_text(encoding='utf-8')
geo = (ROOT / 'data' / 'makkah.json').read_text(encoding='utf-8')
assert src.count('__GEO_JSON__') == 1, 'the placeholder __GEO_JSON__ must appear exactly once in the source'
assert '<' not in geo, 'the district file must not contain "<"'
out = src.replace('__GEO_JSON__', geo)
(ROOT / 'index.html').write_text(out, encoding='utf-8')
print('index.html', f'{len(out.encode()):,}', 'bytes')
