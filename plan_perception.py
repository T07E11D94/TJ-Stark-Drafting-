"""Deterministic floor-plan perception. Pixels in, reviewable measurements out.

Works on orthogonal plans with solid wall fills. Everything here is measured from the
image; nothing is taken from a source-specific landmark list. Results keep pixel
locations and a confidence so the panel can show what was actually detected.
"""
import csv, io, subprocess
from pathlib import Path
import cv2
import numpy as np
from PIL import Image

Image.MAX_IMAGE_PIXELS = None
FRAME = 3600
TESSERACT = Path(r'C:\Program Files\Tesseract-OCR\tesseract.exe')
LABELS = ('KITCHEN', 'M.BEDROOM', 'BEDROOM', 'LIVING', 'DINING', 'TOI.', 'P.TOI.', 'W.I.W', 'TERRACE', 'BALCONY')


def load(path):
    with Image.open(path) as source:
        source.draft('RGB', (FRAME, FRAME))
        image = source.convert('RGB')
        full = source.size
        image.thumbnail((FRAME, FRAME))
    return np.asarray(image), full


def wall_mask(rgb):
    low, high = rgb.min(axis=2), rgb.max(axis=2)
    raw = ((low >= 60) & (high <= 125) & (high - low <= 12)).astype('uint8') * 255
    return cv2.morphologyEx(raw, cv2.MORPH_OPEN, np.ones((15, 15), np.uint8))


def rectangles(mask, width, height):
    opened = cv2.morphologyEx(mask, cv2.MORPH_OPEN, np.ones((height, width), np.uint8))
    count, _, stats, _ = cv2.connectedComponentsWithStats(opened, connectivity=4)
    return [(int(s[0]), int(s[1]), int(s[0] + s[2]), int(s[1] + s[3])) for s in stats[1:]]


def cluster(values, gap=7):
    groups = []
    for value in sorted(values):
        if groups and value - groups[-1][-1] <= gap:
            groups[-1].append(value)
        else:
            groups.append([value])
    return [float(np.median(g)) for g in groups]


def snap(value, lines):
    return min(lines, key=lambda line: abs(line - value))


def detect_walls(mask):
    horizontal = rectangles(mask, 60, 25)
    vertical = rectangles(mask, 25, 60)
    vertical = [r for r in vertical if r[3] - r[1] > r[2] - r[0]]
    horizontal = [r for r in horizontal if r[2] - r[0] >= r[3] - r[1]]
    xs = cluster([v for r in vertical for v in (r[0], r[2])])
    ys = cluster([v for r in horizontal for v in (r[1], r[3])])
    # A long wall opened by the other kernel can leave only stubs, so keep every face seen in either direction.
    xs = cluster(xs + [v for r in horizontal for v in (r[0], r[2])])
    ys = cluster(ys + [v for r in vertical for v in (r[1], r[3])])
    snapped_v = [(snap(a, xs), snap(b, ys), snap(c, xs), snap(d, ys)) for a, b, c, d in vertical]
    snapped_h = [(snap(a, xs), snap(b, ys), snap(c, xs), snap(d, ys)) for a, b, c, d in horizontal]
    walls = []
    for r in sorted(set(snapped_v)):
        walls.append(dict(axis='y', rect=list(r)))
    # Horizontal walls butt into vertical ones, so junctions never overlap.
    for r in sorted(set(snapped_h)):
        spans = [(r[0], r[2])]
        for v in snapped_v:
            if v[1] <= r[1] + 6 and v[3] >= r[3] - 6:
                next_spans = []
                for a, b in spans:
                    if v[2] <= a or v[0] >= b:
                        next_spans.append((a, b))
                    else:
                        if a < v[0]:
                            next_spans.append((a, v[0]))
                        if v[2] < b:
                            next_spans.append((v[2], b))
                spans = next_spans
        for a, b in spans:
            if b - a >= 8:
                walls.append(dict(axis='x', rect=[a, r[1], b, r[3]]))
    return walls, xs, ys


def blue_mask(rgb):
    r, g, b = [rgb[:, :, i].astype(int) for i in range(3)]
    return ((b - r > 50) & (b > 110)).astype('uint8')


def arc_score(dark, hinge, along, side, radius):
    best = 0.0
    for scale in (0.84, 0.88, 0.92, 0.96, 1.0, 1.04):
        hits = total = 0
        for t in np.linspace(0.08, 0.92, 48):
            x = hinge[0] + radius * scale * (along[0] * np.cos(t * np.pi / 2) + side[0] * np.sin(t * np.pi / 2))
            y = hinge[1] + radius * scale * (along[1] * np.cos(t * np.pi / 2) + side[1] * np.sin(t * np.pi / 2))
            ix, iy = int(round(x)), int(round(y))
            total += 1
            if 0 <= iy < dark.shape[0] and 0 <= ix < dark.shape[1] and dark[iy, ix]:
                hits += 1
        best = max(best, hits / total)
    return best


def classify_gap(wall_axis, a, b, c1, c2, blue, dark):
    if wall_axis == 'x':
        band = blue[int(c1):int(c2), int(a):int(b)]
        ends = [(a, 1), (b, -1)]
    else:
        band = blue[int(a):int(b), int(c1):int(c2)]
        ends = [(a, 1), (b, -1)]
    blue_ratio = float(band.mean()) if band.size else 0.0
    if blue_ratio > 0.04:
        return dict(kind='window', confidence=min(1.0, 0.6 + blue_ratio), evidence='blue glazing band %.0f%%' % (blue_ratio * 100))
    width = b - a
    best = None
    for end, direction in ends:
        for face, side in ((c1, -1), (c2, 1)):
            if wall_axis == 'x':
                hinge, along, normal = (end, face), (direction, 0), (0, side)
            else:
                hinge, along, normal = (face, end), (0, direction), (side, 0)
            score = arc_score(dark, hinge, along, normal, width)
            if best is None or score > best['score']:
                best = dict(score=score, hinge=[float(hinge[0]), float(hinge[1])], closed=list(along), open=list(normal))
    if best and best['score'] >= 0.45:
        return dict(kind='door', confidence=round(best['score'], 2), evidence='quarter-circle swing %.0f%%' % (best['score'] * 100),
                    hinge_px=best['hinge'], closed_dir_px=best['closed'], open_dir_px=best['open'])
    return dict(kind='opening', confidence=0.3, evidence='wall gap without glazing or swing')


def merge_openings(walls, mask, blue, dark, xs, ys, scale_guess=3.6):
    """Join collinear wall pieces across gaps and classify what fills each gap."""
    merged = []
    min_gap, max_gap = 450 / scale_guess, 3200 / scale_guess
    for axis in 'xy':
        lines = {}
        for w in walls:
            if w['axis'] != axis:
                continue
            r = w['rect']
            lines.setdefault((r[1], r[3]) if axis == 'x' else (r[0], r[2]), []).append(r)
        for (c1, c2), pieces in lines.items():
            pieces.sort(key=lambda r: r[0] if axis == 'x' else r[1])
            current = None
            for r in pieces:
                a, b = (r[0], r[2]) if axis == 'x' else (r[1], r[3])
                if current and min_gap <= a - current['b'] <= max_gap:
                    band = mask[int(c1):int(c2), int(current['b']):int(a)] if axis == 'x' else mask[int(current['b']):int(a), int(c1):int(c2)]
                    if band.size and band.mean() < 40:
                        current['openings'].append(dict(a=current['b'], b=a, **classify_gap(axis, current['b'], a, c1, c2, blue, dark)))
                        current['b'] = b
                        continue
                if current and a - current['b'] <= 2:
                    current['b'] = b
                    continue
                if current:
                    merged.append(current)
                current = dict(axis=axis, c1=c1, c2=c2, a=a, b=b, openings=[])
            if current:
                merged.append(current)
    # A wall end facing a perpendicular wall across a gap, as at a corner door.
    verticals = [w for w in merged if w['axis'] == 'y']
    horizontals = [w for w in merged if w['axis'] == 'x']
    for wall, others in ((w, verticals) for w in horizontals):
        for other in others:
            if not (other['a'] <= wall['c1'] and other['b'] >= wall['c2']):
                continue
            for end, far in ((wall['a'], other['c2']), (wall['b'], other['c1'])):
                gap = end - far if end == wall['a'] else far - end
                if min_gap <= gap <= max_gap and mask[int(wall['c1']):int(wall['c2']), int(min(end, far)):int(max(end, far))].mean() < 40:
                    a, b = (far, end) if end == wall['a'] else (end, far)
                    result = classify_gap('x', a, b, wall['c1'], wall['c2'], blue, dark)
                    if result['kind'] != 'opening':
                        wall['openings'].append(dict(a=a, b=b, **result))
                        if end == wall['a']:
                            wall['a'] = far
                        else:
                            wall['b'] = far
    for wall, others in ((w, horizontals) for w in verticals):
        for other in others:
            if not (other['a'] <= wall['c1'] and other['b'] >= wall['c2']):
                continue
            for end, far in ((wall['a'], other['c2']), (wall['b'], other['c1'])):
                gap = end - far if end == wall['a'] else far - end
                if min_gap <= gap <= max_gap and mask[int(min(end, far)):int(max(end, far)), int(wall['c1']):int(wall['c2'])].mean() < 40:
                    a, b = (far, end) if end == wall['a'] else (end, far)
                    result = classify_gap('y', a, b, wall['c1'], wall['c2'], blue, dark)
                    if result['kind'] != 'opening':
                        wall['openings'].append(dict(a=a, b=b, **result))
                        if end == wall['a']:
                            wall['a'] = far
                        else:
                            wall['b'] = far
    for wall in merged:
        wall['openings'].sort(key=lambda o: o['a'])
    return merged


def read_labels(rgb):
    if not TESSERACT.exists():
        return []
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    ok, data = cv2.imencode('.png', np.where(gray < 65, 0, 255).astype('uint8'))
    run = subprocess.run([str(TESSERACT), 'stdin', 'stdout', '--psm', '11', 'tsv'], input=data.tobytes(), capture_output=True,
                         timeout=120, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
    found = []
    for row in csv.DictReader(io.StringIO(run.stdout.decode('utf-8', errors='replace')), delimiter='\t', quoting=csv.QUOTE_NONE):
        text = (row.get('text') or '').upper().strip()
        if text in LABELS:
            found.append(dict(name=text, at=[float(row['left']) + float(row['width']) / 2, float(row['top']) + float(row['height']) / 2],
                              confidence=round(float(row['conf']) / 100, 2)))
    return found


FINISHES = ('stone', 'parquet', 'toilet_tile', 'terrace_tile', 'ledge')


def classify_cell(patch):
    pixels = patch.reshape(-1, 3).astype(int)
    low, high = pixels.min(axis=1), pixels.max(axis=1)
    keep = pixels[(low > 95) & (low < 238)]
    if len(keep) < 0.12 * len(pixels):
        return None, 0.0
    r, g, b = np.median(keep, axis=0)
    warm = r - b
    if warm > 22:
        return ('terrace_tile' if g < 185 and r < 200 else 'parquet'), float(len(keep) / len(pixels))
    if warm > 3:
        return 'ledge', float(len(keep) / len(pixels))
    return ('toilet_tile' if r < 190 else 'stone'), float(len(keep) / len(pixels))


def classify_cells(rgb, wall_mask_image, xs, ys):
    cells = []
    for j in range(len(ys) - 1):
        row = []
        for i in range(len(xs) - 1):
            x1, x2, y1, y2 = int(xs[i]), int(xs[i + 1]), int(ys[j]), int(ys[j + 1])
            if x2 - x1 < 3 or y2 - y1 < 3:
                row.append(dict(kind='wall' if False else 'void', finish=None))
                continue
            wall_part = wall_mask_image[y1:y2, x1:x2].mean() / 255
            if wall_part > 0.5:
                row.append(dict(kind='wall', finish=None))
                continue
            finish, share = classify_cell(rgb[y1:y2, x1:x2])
            row.append(dict(kind='floor' if finish else 'covered', finish=finish, share=round(share, 2)))
        cells.append(row)
    return cells


def perceive(path):
    rgb, full = load(path)
    mask = wall_mask(rgb)
    gray = cv2.cvtColor(rgb, cv2.COLOR_RGB2GRAY)
    dark = cv2.dilate((gray < 75).astype('uint8'), np.ones((3, 3), np.uint8))
    blue = blue_mask(rgb)
    walls, xs, ys = detect_walls(mask)
    merged = merge_openings(walls, mask, blue, dark, xs, ys)
    frame_h, frame_w = rgb.shape[:2]
    covered = np.zeros_like(mask)
    for wall in merged:
        if wall['axis'] == 'x':
            spans = [(wall['a'], wall['b'])]
            covered[int(wall['c1']):int(wall['c2']), int(wall['a']):int(wall['b'])] = 255
        else:
            covered[int(wall['a']):int(wall['b']), int(wall['c1']):int(wall['c2'])] = 255
        for opening in wall['openings']:
            if wall['axis'] == 'x':
                covered[int(wall['c1']):int(wall['c2']), int(opening['a']):int(opening['b'])] = 0
            else:
                covered[int(opening['a']):int(opening['b']), int(wall['c1']):int(wall['c2'])] = 0
    union = np.count_nonzero((mask > 0) | (covered > 0))
    coverage = np.count_nonzero((mask > 0) & (covered > 0)) / max(1, union)
    labels = read_labels(rgb)
    cells = classify_cells(rgb, mask, xs, ys)
    return dict(frame=[frame_w, frame_h], full_size=list(full), x_faces=xs, y_faces=ys, walls=merged, labels=labels, cells=cells,
                wall_coverage_iou=round(float(coverage), 4)), rgb, mask


def overlay(rgb, perception, target):
    picture = rgb.copy()
    for wall in perception['walls']:
        a, b, c1, c2 = int(wall['a']), int(wall['b']), int(wall['c1']), int(wall['c2'])
        p1, p2 = ((a, c1), (b, c2)) if wall['axis'] == 'x' else ((c1, a), (c2, b))
        cv2.rectangle(picture, p1, p2, (235, 40, 40), 3)
        for opening in wall['openings']:
            a, b = int(opening['a']), int(opening['b'])
            p1, p2 = ((a, c1), (b, c2)) if wall['axis'] == 'x' else ((c1, a), (c2, b))
            color = {'window': (0, 110, 255), 'door': (0, 190, 0)}.get(opening['kind'], (255, 170, 0))
            cv2.rectangle(picture, p1, p2, color, 6)
            if opening['kind'] == 'door':
                hinge = opening['hinge_px']
                width = opening['b'] - opening['a']
                tip = (int(hinge[0] + opening['open_dir_px'][0] * width), int(hinge[1] + opening['open_dir_px'][1] * width))
                cv2.line(picture, (int(hinge[0]), int(hinge[1])), tip, (0, 190, 0), 6)
    for label in perception['labels']:
        cv2.circle(picture, (int(label['at'][0]), int(label['at'][1])), 12, (200, 0, 200), -1)
    Image.fromarray(picture).save(target)
