"""Fit printed room sizes to detected wall faces and report what does not agree.

Each printed label is matched to the wall-free rectangle whose faces best explain it.
The scale comes from those matches alone. Face positions are then solved by weighted
least squares: printed sizes and pixel measurements are both observations, so a label
that disagrees with the rest shows up as a residual instead of bending the plan unseen.
"""
import numpy as np

SIGMA_PRINTED = 3.0
SIGMA_PIXEL = 18.0
SIGMA_WALL = 3.0
CONFLICT_MM = 12.0
PIXEL_REVIEW_MM = 60.0


def wall_free_spans(walls, xs, ys):
    occupied = np.zeros((len(ys) - 1, len(xs) - 1), bool)
    for wall in walls:
        if wall['axis'] == 'x':
            x1, x2, y1, y2 = wall['a'], wall['b'], wall['c1'], wall['c2']
        else:
            x1, x2, y1, y2 = wall['c1'], wall['c2'], wall['a'], wall['b']
        i1, i2 = xs.index(x1), xs.index(x2)
        j1, j2 = ys.index(y1), ys.index(y2)
        occupied[j1:j2, i1:i2] = True
        for opening in wall['openings']:
            if wall['axis'] == 'x':
                occupied[j1:j2, xs.index(opening['a']):xs.index(opening['b'])] = True
            else:
                occupied[ys.index(opening['a']):ys.index(opening['b']), i1:i2] = True
    spans = []
    for i1 in range(len(xs) - 1):
        for i2 in range(i1 + 1, len(xs)):
            for j1 in range(len(ys) - 1):
                for j2 in range(j1 + 1, len(ys)):
                    if not occupied[j1:j2, i1:i2].any():
                        spans.append((i1, i2, j1, j2))
    return spans


def best_match(room, spans, xs, ys, scale):
    a, b = room['width_mm'], room['depth_mm']
    scored = []
    for span in spans:
        i1, i2, j1, j2 = span
        dx, dy = (xs[i2] - xs[i1]) * scale, (ys[j2] - ys[j1]) * scale
        for x_size, y_size, swapped in ((a, b, False), (b, a, True)):
            error = max(abs(dx - x_size), abs(dy - y_size))
            scored.append((error, span, x_size, y_size, swapped))
    scored.sort(key=lambda s: s[0])
    return scored


def estimate_scale(rooms, spans, xs, ys):
    best = None
    for scale in np.arange(1.0, 8.0, 0.004):
        errors = sorted(best_match(room, spans, xs, ys, scale)[0][0] for room in rooms)
        core = errors[:max(3, int(len(errors) * 0.7))]
        total = sum(core)
        if best is None or total < best[0]:
            best = (total, float(scale))
    return best[1]


def solve_axis(lines, printed, scale, wall_pairs):
    n = len(lines)
    rows, values, weights = [], [], []

    def observe(i, j, value, sigma):
        row = np.zeros(n)
        row[j], row[i] = 1, -1
        rows.append(row)
        values.append(value)
        weights.append(1 / sigma)

    for i in range(n - 1):
        observe(i, i + 1, (lines[i + 1] - lines[i]) * scale, SIGMA_PIXEL)
    for i, j, value in printed:
        observe(i, j, value, SIGMA_PRINTED)
    for i, j, value in wall_pairs:
        observe(i, j, value, SIGMA_WALL)
    anchor = np.zeros(n)
    anchor[0] = 1
    rows.append(anchor)
    values.append(0.0)
    weights.append(1e3)
    w = np.array(weights)
    A = np.array(rows) * w[:, None]
    y = np.array(values) * w
    solution, *_ = np.linalg.lstsq(A, y, rcond=None)
    return solution.tolist()


def nominal_wall(walls, scale):
    sizes = [(w['c2'] - w['c1']) * scale for w in walls]
    median = float(np.median(sizes))
    return round(median / 25) * 25, median


def solve(perception, rooms):
    walls = perception['walls']
    y_flip = list(perception['y_faces'])
    xs, ys = perception['x_faces'], y_flip
    usable = [r for r in rooms if r.get('width_mm') and r.get('depth_mm')]
    if len(usable) < 2:
        raise ValueError('At least two readable printed room sizes are needed to calibrate this image.')
    spans = wall_free_spans(walls, xs, ys)
    if not spans:
        raise ValueError('No wall-enclosed rectangles were detected, so printed sizes cannot be matched.')
    scale = estimate_scale(usable, spans, xs, ys)
    matches = []
    for room in usable:
        scored = best_match(room, spans, xs, ys, scale)
        error, span, x_size, y_size, swapped = scored[0]
        rival = next((s for s in scored[1:] if s[1] != span), None)
        ambiguous = bool(rival and rival[0] - error < 12)
        matches.append(dict(room=room, span=span, x_size=x_size, y_size=y_size, swapped=swapped, error=error, ambiguous=ambiguous,
                            rival_error=round(rival[0], 1) if rival else None))
    trusted = [m for m in matches if m['error'] <= PIXEL_REVIEW_MM]
    # Refine the scale against the matched spans only.
    ratios = []
    for m in trusted:
        i1, i2, j1, j2 = m['span']
        ratios += [(m['x_size'], xs[i2] - xs[i1]), (m['y_size'], ys[j2] - ys[j1])]
    x_scale = sum(p * m for m, p in [(a, b) for a, b in ratios[0::2]]) / sum(p * p for _, p in ratios[0::2])
    y_scale = sum(p * m for m, p in [(a, b) for a, b in ratios[1::2]]) / sum(p * p for _, p in ratios[1::2])
    scale = sum(p * m for m, p in ratios) / sum(p * p for _, p in ratios)
    thickness, measured = nominal_wall(walls, scale)
    x_walls = {(xs.index(w['c1']), xs.index(w['c2'])) for w in walls if w['axis'] == 'y'}
    y_walls = {(ys.index(w['c1']), ys.index(w['c2'])) for w in walls if w['axis'] == 'x'}
    x_printed, y_printed = [], []
    for m in trusted:
        i1, i2, j1, j2 = m['span']
        x_printed.append((i1, i2, m['x_size']))
        y_printed.append((j1, j2, m['y_size']))
    x_solved = solve_axis(xs, x_printed, scale, [(i, j, float(thickness)) for i, j in x_walls])
    y_solved = solve_axis(ys, y_printed, scale, [(i, j, float(thickness)) for i, j in y_walls])
    rows = []
    for m in matches:
        i1, i2, j1, j2 = m['span']
        pixel_x, pixel_y = (xs[i2] - xs[i1]) * scale, (ys[j2] - ys[j1]) * scale
        model_x, model_y = x_solved[i2] - x_solved[i1], y_solved[j2] - y_solved[j1]
        residual_x, residual_y = model_x - m['x_size'], model_y - m['y_size']
        status = 'ok'
        if m['error'] > PIXEL_REVIEW_MM:
            status = 'unresolved: no wall-free rectangle matches this label'
        elif max(abs(residual_x), abs(residual_y)) > CONFLICT_MM:
            status = 'conflict: labels disagree around this room'
        elif m['ambiguous']:
            status = 'ambiguous: another rectangle fits about as well'
        rows.append(dict(name=m['room']['name'], printed=[m['room'].get('width_text'), m['room'].get('depth_text')],
                         printed_x_mm=m['x_size'], printed_y_mm=m['y_size'], swapped=m['swapped'], span=list(m['span']),
                         pixel_x_mm=round(pixel_x, 1), pixel_y_mm=round(pixel_y, 1), solved_x_mm=round(model_x, 1), solved_y_mm=round(model_y, 1),
                         residual_x_mm=round(residual_x, 1), residual_y_mm=round(residual_y, 1),
                         pixel_error_mm=round(m['error'], 1), rival_error_mm=m['rival_error'], status=status,
                         confidence=round(max(0.1, 1 - m['error'] / PIXEL_REVIEW_MM), 2)))
    covered_x, covered_y = set(), set()
    for m in trusted:
        i1, i2, j1, j2 = m['span']
        covered_x.update(range(i1, i2))
        covered_y.update(range(j1, j2))
    for a, b in x_walls:
        covered_x.update(range(a, b))
    for a, b in y_walls:
        covered_y.update(range(a, b))
    under_x = [dict(between=[i, i + 1], px=round(xs[i + 1] - xs[i], 1), mm=round(x_solved[i + 1] - x_solved[i], 1))
               for i in range(len(xs) - 1) if i not in covered_x]
    under_y = [dict(between=[j, j + 1], px=round(ys[j + 1] - ys[j], 1), mm=round(y_solved[j + 1] - y_solved[j], 1))
               for j in range(len(ys) - 1) if j not in covered_y]
    return dict(scale_mm_per_px=scale, scale_x=x_scale, scale_y=y_scale, axis_scale_difference_pct=round(abs(x_scale - y_scale) / scale * 100, 3),
                wall_thickness_mm=thickness, wall_thickness_measured_mm=round(measured, 1),
                x_faces_mm=x_solved, y_faces_mm=y_solved, rooms=rows,
                max_abs_residual_mm=round(max(max(abs(r['residual_x_mm']), abs(r['residual_y_mm'])) for r in rows), 1),
                underconstrained=dict(x=under_x, y=under_y),
                review=[r for r in rows if r['status'] != 'ok'],
                method='Weighted least squares: printed sigma %.0f mm, pixel sigma %.0f mm, wall sigma %.0f mm.' % (SIGMA_PRINTED, SIGMA_PIXEL, SIGMA_WALL))
