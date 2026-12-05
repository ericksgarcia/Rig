"""Geometria 3D simples (sólidos convexos facetados) + remoção de linhas ocultas
pelo algoritmo do pintor. Unidades: metros. Z para cima.

Cada sólido é um conjunto de faces planas com normal para fora. Cada aresta de
face guarda a face vizinha quando a aresta é "suave" (facetas de cilindro ou
subdivisões coplanares): ela só é desenhada se a vizinha estiver de costas
(contorno/silhueta). Arestas "vivas" são sempre desenhadas.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np


@dataclass(eq=False)
class Face:
    pts: np.ndarray                     # (n,3)
    layer: str
    neighbors: list                     # por aresta i->i+1: Face ou None (viva)
    fill: tuple | None = (255, 255, 255)
    normal: np.ndarray = field(default=None)

    def compute_normal(self):
        p = self.pts
        n = np.zeros(3)
        for i in range(len(p)):
            a, b = p[i], p[(i + 1) % len(p)]
            n += np.array([(a[1] - b[1]) * (a[2] + b[2]),
                           (a[2] - b[2]) * (a[0] + b[0]),
                           (a[0] - b[0]) * (a[1] + b[1])])
        ln = np.linalg.norm(n)
        self.normal = n / ln if ln > 0 else n
        return self.normal

    def reverse(self):
        n = len(self.pts)
        old = self.neighbors
        self.pts = self.pts[::-1].copy()
        self.neighbors = [old[(n - 2 - i) % n] for i in range(n)]


@dataclass
class Wire:
    a: np.ndarray
    b: np.ndarray
    layer: str


class Scene:
    def __init__(self):
        self.faces: list[Face] = []
        self.wires: list[Wire] = []
        # blocos DXF que podem substituir faces numa vista alinhada:
        # dict(bib, layer, p=origem 3D, ex=eixo X local 3D)
        self.ancoras: list[dict] = []

    def add(self, other: "Scene"):
        self.faces += other.faces
        self.wires += other.wires
        self.ancoras += getattr(other, "ancoras", [])
        return self

    def transformed(self, R=np.eye(3), t=(0, 0, 0)) -> "Scene":
        """Aplica rotação/translação *in place* (as faces são novas cópias de pts)."""
        R = np.asarray(R, float)
        t = np.asarray(t, float)
        for f in self.faces:
            f.pts = f.pts @ R.T + t
            f.normal = f.normal @ R.T
        for w in self.wires:
            w.a = R @ w.a + t
            w.b = R @ w.b + t
        self.ancoras = [dict(a, p=R @ np.asarray(a["p"], float) + t, ex=R @ np.asarray(a["ex"], float))
                        for a in getattr(self, "ancoras", [])]
        return self

    def line(self, a, b, layer, max_seg=0.6):
        a = np.asarray(a, float)
        b = np.asarray(b, float)
        n = max(1, int(math.ceil(np.linalg.norm(b - a) / max_seg)))
        for i in range(n):
            self.wires.append(Wire(a + (b - a) * i / n, a + (b - a) * (i + 1) / n, layer))
        return self

    def polyline(self, pts, layer, closed=False, max_seg=0.6):
        pts = [np.asarray(p, float) for p in pts]
        if closed:
            pts = pts + [pts[0]]
        for a, b in zip(pts, pts[1:]):
            self.line(a, b, layer, max_seg)
        return self


def rot_z(deg):
    a = math.radians(deg)
    c, s = math.cos(a), math.sin(a)
    return np.array([[c, -s, 0], [s, c, 0], [0, 0, 1.0]])


def _perp(v):
    v = v / np.linalg.norm(v)
    t = np.array([0, 0, 1.0]) if abs(v[2]) < 0.9 else np.array([1.0, 0, 0])
    e1 = np.cross(v, t)
    e1 /= np.linalg.norm(e1)
    e2 = np.cross(v, e1)
    return e1, e2


def prism(origin, e1, e2, poly2d, ext, layer, nseg=1, smooth=False, fill=(255, 255, 255)) -> Scene:
    """Extruda o polígono convexo poly2d (no plano origin+e1,e2) ao longo de ext.
    nseg subdivide a extrusão (melhora a ordenação do pintor em peças longas)."""
    origin, e1, e2, ext = (np.asarray(x, float) for x in (origin, e1, e2, ext))
    base = np.array([origin + u * e1 + v * e2 for u, v in poly2d])
    m = len(base)
    ts = [k / nseg for k in range(nseg + 1)]
    grid = [[b + t * ext for b in base] for t in ts]  # grid[k][i]
    sides = [[None] * m for _ in range(nseg)]
    for k in range(nseg):
        for i in range(m):
            j = (i + 1) % m
            pts = np.array([grid[k][i], grid[k][j], grid[k + 1][j], grid[k + 1][i]])
            sides[k][i] = Face(pts, layer, [None] * 4, fill)
    cap0 = Face(np.array(grid[0]), layer, [None] * m, fill)
    cap1 = Face(np.array(grid[nseg]), layer, [None] * m, fill)
    for k in range(nseg):
        for i in range(m):
            f = sides[k][i]
            f.neighbors = [
                sides[k - 1][i] if k > 0 else None,
                sides[k][(i + 1) % m] if smooth else None,
                sides[k + 1][i] if k < nseg - 1 else None,
                sides[k][(i - 1) % m] if smooth else None,
            ]
    sc = Scene()
    sc.faces = [f for row in sides for f in row] + [cap0, cap1]
    center = np.mean(np.vstack([base, base + ext]), axis=0)
    for f in sc.faces:
        n = f.compute_normal()
        if np.dot(n, f.pts.mean(axis=0) - center) < 0:
            f.reverse()
            f.normal = -n
    return sc


def box(p0, size, layer, nseg=1, R=None, fill=(255, 255, 255)) -> Scene:
    """Caixa alinhada aos eixos (canto mínimo p0, tamanho (dx,dy,dz)), extrudada em X."""
    dx, dy, dz = size
    sc = prism(p0, (0, 1, 0), (0, 0, 1), [(0, 0), (dy, 0), (dy, dz), (0, dz)],
               (dx, 0, 0), layer, nseg, fill=fill)
    if R is not None:
        sc.transformed(R)
    return sc


def obox(p_start, axis, up, length, width, height, layer, nseg=1, fill=(255, 255, 255)) -> Scene:
    """Caixa orientada: centro da face inicial em p_start, comprimento ao longo de axis,
    'up' define a direção da altura."""
    axis = np.asarray(axis, float) / np.linalg.norm(axis)
    up = np.asarray(up, float)
    up = up - np.dot(up, axis) * axis
    up /= np.linalg.norm(up)
    side = np.cross(up, axis)
    w, h = width / 2, height / 2
    return prism(p_start, side, up, [(-w, -h), (w, -h), (w, h), (-w, h)],
                 axis * length, layer, nseg, fill=fill)


def cylinder(p0, p1, r, layer, n=18, nseg=1, r1=None, fill=(255, 255, 255)) -> Scene:
    p0 = np.asarray(p0, float)
    p1 = np.asarray(p1, float)
    if r1 is not None and abs(r1 - r) > 1e-9:
        return _frustum(p0, p1, r, r1, layer, n, fill)
    e1, e2 = _perp(p1 - p0)
    poly = [(r * math.cos(2 * math.pi * i / n), r * math.sin(2 * math.pi * i / n)) for i in range(n)]
    return prism(p0, e1, e2, poly, p1 - p0, layer, nseg, smooth=True, fill=fill)


def _frustum(p0, p1, r0, r1, layer, n, fill):
    e1, e2 = _perp(p1 - p0)
    ring = lambda c, r: [c + r * (math.cos(2 * math.pi * i / n) * e1 + math.sin(2 * math.pi * i / n) * e2) for i in range(n)]
    a, b = ring(p0, r0), ring(p1, r1)
    sides = [Face(np.array([a[i], a[(i + 1) % n], b[(i + 1) % n], b[i]]), layer, [None] * 4, fill) for i in range(n)]
    for i, f in enumerate(sides):
        f.neighbors = [None, sides[(i + 1) % n], None, sides[i - 1]]
    sc = Scene()
    sc.faces = sides + [Face(np.array(a), layer, [None] * n, fill), Face(np.array(b), layer, [None] * n, fill)]
    center = (p0 + p1) / 2
    for f in sc.faces:
        nn = f.compute_normal()
        if np.dot(nn, f.pts.mean(axis=0) - center) < 0:
            f.reverse()
            f.normal = -nn
    return sc


# ----------------------------------------------------------------------------
# Projeção
# ----------------------------------------------------------------------------
class View:
    def __init__(self, right, up):
        self.right = np.asarray(right, float) / np.linalg.norm(right)
        self.up = np.asarray(up, float) / np.linalg.norm(up)
        self.d = np.cross(self.right, self.up)  # aponta para o observador

    @classmethod
    def top(cls):
        return cls((1, 0, 0), (0, 1, 0))

    @classmethod
    def elevation(cls, right_dir_deg):
        a = math.radians(right_dir_deg)
        return cls((math.cos(a), math.sin(a), 0), (0, 0, 1))

    @classmethod
    def iso(cls, azimuth_deg, elev_deg=35.264):
        """Observador na direção azimuth (plano) e elevação dadas."""
        a, e = math.radians(azimuth_deg), math.radians(elev_deg)
        d = np.array([math.cos(e) * math.cos(a), math.cos(e) * math.sin(a), math.sin(e)])
        right = np.cross((0, 0, 1.0), d)
        right /= np.linalg.norm(right)
        up = np.cross(d, right)
        return cls(right, up)

    def p2(self, p):
        p = np.asarray(p, float)
        return np.stack([p @ self.right, p @ self.up], axis=-1)

    def depth(self, p):
        return np.asarray(p, float) @ self.d


def render(scene: Scene, view: View):
    """Retorna itens 2D ordenados do fundo para a frente:
    ('face', pts2d, [(a2d,b2d),...], layer, fill) ou ('wire', a2d, b2d, layer)."""
    vis = {}
    for f in scene.faces:
        vis[id(f)] = float(np.dot(f.normal, view.d)) > 1e-7
    items = []
    for f in scene.faces:
        if not vis[id(f)]:
            continue
        p2 = view.p2(f.pts)
        n = len(p2)
        edges = []
        for i, nb in enumerate(f.neighbors):
            if nb is None or not vis.get(id(nb), False):
                edges.append((p2[i], p2[(i + 1) % n]))
        dep = view.depth(f.pts)
        items.append((float(dep.mean()) + 1e-4 * float(dep.max()), ('face', p2, edges, f.layer, f.fill)))
    for w in scene.wires:
        items.append((float(view.depth((w.a + w.b) / 2)) + 1e-3, ('wire', view.p2(w.a), view.p2(w.b), w.layer)))
    items.sort(key=lambda x: x[0])
    return [it for _, it in items]


def extents2d(items):
    pts = []
    for it in items:
        if it[0] == 'face':
            pts.append(it[1])
        elif it[0] == 'seg':
            pts.append(np.array([it[1], it[2]]))
        else:
            pts.append(np.array([it[1], it[2]]))
    if not pts:
        return np.zeros(2), np.zeros(2)
    a = np.vstack(pts)
    return a.min(axis=0), a.max(axis=0)


def hidden_line(items):
    """Remoção exata de linhas ocultas: percorre as faces da frente para o fundo,
    recortando as arestas pela área já coberta. Retorna [('seg', a, b, layer)]."""
    from shapely import make_valid
    from shapely.geometry import LineString, Polygon
    from shapely.ops import unary_union
    from shapely.prepared import prep

    out = []
    covered = None
    prepared = None
    batch = []

    def emit(geom, layer):
        if geom.is_empty:
            return
        parts = getattr(geom, "geoms", [geom])
        for g in parts:
            if g.geom_type == "LineString" and g.length > 1e-6:
                c = list(g.coords)
                for a, b in zip(c, c[1:]):
                    out.append(("seg", np.array(a), np.array(b), layer))
            elif hasattr(g, "geoms"):
                emit(g, layer)

    def clip(a, b, layer):
        ln = LineString([tuple(a), tuple(b)])
        if ln.length < 1e-9:
            return
        if covered is None and not batch:
            emit(ln, layer)
            return
        g = ln
        if covered is not None and prepared.intersects(g):
            g = g.difference(covered)
        for p in batch:
            if g.is_empty:
                break
            if p.intersects(g):
                g = g.difference(p)
        emit(g, layer)

    for it in reversed(items):
        if it[0] == "face":
            _, p2, edges, layer, _ = it
            for a, b in edges:
                clip(a, b, layer)
            poly = Polygon(p2)
            if not poly.is_valid:
                poly = make_valid(poly)
            if poly.area > 1e-10:
                batch.append(poly)
            if len(batch) >= 40:
                covered = unary_union(batch + ([covered] if covered is not None else []))
                prepared = prep(covered)
                batch = []
        else:
            _, a, b, layer = it
            clip(a, b, layer)
    out.reverse()
    return out
