"""Prepare a Saudi city's district boundaries for the dashboard map.

Input: districts.json and cities.json from
  https://github.com/homaily/Saudi-Arabia-Regions-Cities-and-Districts  (GPL-2.0)
Output: a compact JSON file, by default data/makkah.json:
  {"city", "src", "d": [{"n": name, "c": [x, y], "r": [[x0, y0, x1, y1, ...], ...]}], "o": [lng0, lat0, k]}

Coordinates are on a flat local plane around the origin (lng0, lat0):
  x = (lng - lng0) * k * 10000,  y = (lat0 - lat) * 10000,  k = cos(lat0)
One unit is about 11 metres. Districts that share a name are merged into one entry,
and each ring is simplified (Douglas-Peucker) and rounded to whole units.

Example (Makkah, origin at the Haram, as shipped):
  python3 tools/prepare_districts.py --src path/to/Saudi-Arabia-Regions-Cities-and-Districts/json \\
      --city "مكة المكرمة" --origin 39.8262,21.4225
"""
import argparse
import json
import math
import pathlib

ROOT = pathlib.Path(__file__).resolve().parent.parent
SRC_NOTE = 'Saudi-Arabia-Regions-Cities-and-Districts · GPL-2.0'


def simplify(pts, tol):
    """Douglas-Peucker on an open polyline; keeps both ends."""
    if len(pts) < 3:
        return pts
    keep = [False] * len(pts)
    keep[0] = keep[-1] = True
    stack = [(0, len(pts) - 1)]
    while stack:
        a, b = stack.pop()
        (ax, ay), (bx, by) = pts[a], pts[b]
        dx, dy = bx - ax, by - ay
        length = math.hypot(dx, dy)
        best, idx = -1.0, -1
        for i in range(a + 1, b):
            px, py = pts[i]
            d = abs(dy * (px - ax) - dx * (py - ay)) / length if length else math.hypot(px - ax, py - ay)
            if d > best:
                best, idx = d, i
        if idx > 0 and best > tol:
            keep[idx] = True
            stack += [(a, idx), (idx, b)]
    return [p for p, k in zip(pts, keep) if k]


def area_centroid(ring):
    a = cx = cy = 0.0
    for i in range(len(ring)):
        (x0, y0), (x1, y1) = ring[i], ring[(i + 1) % len(ring)]
        f = x0 * y1 - x1 * y0
        a += f
        cx += (x0 + x1) * f
        cy += (y0 + y1) * f
    if abs(a) < 1e-9:
        return 0.0, ring[0]
    return a / 2, (cx / (3 * a), cy / (3 * a))


def inside(x, y, rings):
    """Even-odd rule over all rings, the same test the dashboard uses."""
    hit = False
    for r in rings:
        for i in range(len(r)):
            (x1, y1), (x2, y2) = r[i], r[i - 1]
            if (y1 > y) != (y2 > y) and x < (x2 - x1) * (y - y1) / (y2 - y1) + x1:
                hit = not hit
    return hit


def edge_distance(x, y, rings):
    best = math.inf
    for r in rings:
        for i in range(len(r)):
            (x1, y1), (x2, y2) = r[i - 1], r[i]
            dx, dy = x2 - x1, y2 - y1
            t = 0.0 if dx == dy == 0 else max(0.0, min(1.0, ((x - x1) * dx + (y - y1) * dy) / (dx * dx + dy * dy)))
            best = min(best, math.hypot(x - x1 - t * dx, y - y1 - t * dy))
    return best


def label_point(rings):
    """Centroid of the largest ring, or the inside point farthest from the edges."""
    big = max(rings, key=lambda r: abs(area_centroid(r)[0]))
    c = area_centroid(big)[1]
    if inside(c[0], c[1], rings):
        return c
    xs, ys = [p[0] for p in big], [p[1] for p in big]
    best, pick = -1.0, c
    for i in range(1, 30):
        for j in range(1, 30):
            x = min(xs) + (max(xs) - min(xs)) * i / 30
            y = min(ys) + (max(ys) - min(ys)) * j / 30
            if inside(x, y, rings):
                d = edge_distance(x, y, rings)
                if d > best:
                    best, pick = d, (x, y)
    return pick


def clean_name(name):
    name = name.strip()
    for prefix in ('حي ', 'حى '):
        if name.startswith(prefix):
            return name[len(prefix):].strip()
    return name


def main():
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--src', required=True, help='folder that holds districts.json and cities.json')
    ap.add_argument('--city', default='مكة المكرمة', help='Arabic city name as written in cities.json')
    ap.add_argument('--origin', help='lng,lat of the map origin (default: the city centre in cities.json)')
    ap.add_argument('--tol', type=float, default=2.0, help='simplification tolerance in map units (1 unit = about 11 m)')
    ap.add_argument('--out', default=str(ROOT / 'data' / 'makkah.json'))
    a = ap.parse_args()

    src = pathlib.Path(a.src)
    cities = [c for c in json.loads((src / 'cities.json').read_text(encoding='utf-8')) if c['name_ar'] == a.city]
    if not cities:
        raise SystemExit('city not found in cities.json: ' + a.city)
    districts = json.loads((src / 'districts.json').read_text(encoding='utf-8'))
    ids = {c['city_id'] for c in cities}
    rows = [d for d in districts if d['city_id'] in ids and d.get('boundaries')]
    if a.origin:
        lng0, lat0 = (float(v) for v in a.origin.split(','))
    else:
        lat0, lng0 = cities[0]['center']
    k = round(math.cos(math.radians(lat0)), 8)

    groups = {}
    for d in rows:
        name = clean_name(d['name_ar'])
        for ring in d['boundaries']:
            pts = [((lon - lng0) * k * 1e4, (lat0 - lat) * 1e4) for lat, lon in ring]  # source is [lat, lon]
            if len(pts) > 1 and pts[0] == pts[-1]:
                pts = pts[:-1]
            if len(pts) >= 3:
                groups.setdefault(name, []).append(pts)

    out = []
    for name, rings in groups.items():
        kept, full = [], []
        for pts in rings:
            simple = simplify(pts + [pts[0]], a.tol)[:-1]
            q = []
            for x, y in simple:
                p = (round(x), round(y))
                if not q or q[-1] != p:
                    q.append(p)
            if len(q) > 1 and q[0] == q[-1]:
                q.pop()
            if len(q) >= 3:
                kept.append(q)
                full.append(pts)
        if not kept:
            continue
        cx, cy = label_point(full)
        out.append({'n': name, 'c': [round(cx), round(cy)], 'r': [[v for p in q for v in p] for q in kept]})

    doc = {'city': a.city, 'src': SRC_NOTE, 'd': out, 'o': [lng0, lat0, k]}
    text = json.dumps(doc, ensure_ascii=False, separators=(',', ':'))
    pathlib.Path(a.out).write_text(text, encoding='utf-8')
    print(f'{len(out)} districts, {sum(len(r) // 2 for e in out for r in e["r"])} points, {len(text.encode()):,} bytes -> {a.out}')


if __name__ == '__main__':
    main()
