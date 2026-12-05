"""Interferências: obstáculos, redes elétricas, raio de cauda, varredura de giro e
área de isolamento. Coordenadas do guindaste (m): origem no centro de giro, X para
a frente do chassi, Z para cima.

As distâncias de segurança de redes elétricas NÃO são assumidas pelo programa:
informe `distancia_seguranca_m` conforme a NR-10 vigente / concessionária.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field

import numpy as np

from .geom import Scene, box, rot_z


# --------------------------------------------------------------------------- geometria
def dist_ponto_caixa(p, centro_base, dim, rot_deg):
    """Distância de p à caixa (centro da base, dimensões, rotação em Z)."""
    R = rot_z(-rot_deg)
    q = R @ (np.asarray(p, float) - np.asarray(centro_base, float))
    hx, hy = dim[0] / 2, dim[1] / 2
    dx = max(abs(q[0]) - hx, 0.0)
    dy = max(abs(q[1]) - hy, 0.0)
    dz = max(-q[2], q[2] - dim[2], 0.0)
    return math.sqrt(dx * dx + dy * dy + dz * dz)


def dist_seg_seg(p1, q1, p2, q2):
    """Menor distância entre os segmentos p1q1 e p2q2 (e os pontos mais próximos)."""
    p1, q1, p2, q2 = (np.asarray(x, float) for x in (p1, q1, p2, q2))
    d1, d2, r = q1 - p1, q2 - p2, p1 - p2
    a, e, f = d1 @ d1, d2 @ d2, d2 @ r
    if a < 1e-12 and e < 1e-12:
        return float(np.linalg.norm(r)), p1, p2
    if a < 1e-12:
        s, t = 0.0, np.clip(f / e, 0, 1)
    else:
        c = d1 @ r
        if e < 1e-12:
            t, s = 0.0, np.clip(-c / a, 0, 1)
        else:
            b = d1 @ d2
            den = a * e - b * b
            s = np.clip((b * f - c * e) / den, 0, 1) if den > 1e-12 else 0.0
            t = (b * s + f) / e
            if t < 0:
                t, s = 0.0, np.clip(-c / a, 0, 1)
            elif t > 1:
                t, s = 1.0, np.clip((b - c) / a, 0, 1)
    c1, c2 = p1 + d1 * s, p2 + d2 * t
    return float(np.linalg.norm(c1 - c2)), c1, c2


def dist_ponto_seg(p, a, b):
    d, _, c = dist_seg_seg(p, p, a, b)
    return d, c


def amostras(a, b, passo=0.25):
    a, b = np.asarray(a, float), np.asarray(b, float)
    n = max(1, int(math.ceil(np.linalg.norm(b - a) / passo)))
    return [a + (b - a) * i / n for i in range(n + 1)]


# --------------------------------------------------------------------------- estados
@dataclass
class Estado:
    """Configuração geométrica do guindaste num ângulo de giro."""
    giro: float
    pivot: np.ndarray
    tip: np.ndarray
    hook: np.ndarray
    carga_pts: list            # vértices da carga (mundo)
    raio_lanca: float = 0.45   # meia largura da lança (cápsula)


@dataclass
class Resultado:
    nome: str
    tipo: str                  # obstáculo, rede, cauda, base
    distancia: float
    exigido: float | None
    ok: bool | None
    onde: str
    p_a: np.ndarray | None = None
    p_b: np.ndarray | None = None


@dataclass
class Analise:
    estados: list = field(default_factory=list)
    resultados: list = field(default_factory=list)
    raio_cauda: float = 0.0
    isolamento: object = None          # shapely Polygon (planta)
    varredura: list = field(default_factory=list)   # [(giro_ini, giro_fim, raio, z)]


def obstaculos_scene(cfg) -> Scene:
    sc = Scene()
    it = cfg.get("interferencias") or {}
    for o in it.get("obstaculos", []):
        dx, dy, dz = o["dim"]
        b = box((-dx / 2, -dy / 2, 0), (dx, dy, dz), "OBSTACULO", nseg=max(1, int(max(dx, dy) / 3)))
        b.transformed(rot_z(o.get("rot_graus", 0)), (o["pos"][0], o["pos"][1], o.get("z0", 0.0)))
        sc.add(b)
    for rd in it.get("redes", []):
        sc.line(rd["p1"], rd["p2"], "REDE", max_seg=1.0)
    return sc


def _sentido(a0, a1, modo):
    d = (a1 - a0) % 360
    if modo == "horario":
        return d - 360 if d else 0.0
    if modo == "anti-horario":
        return d
    return d if d <= 180 else d - 360


def raio_cauda(sup_scene_local):
    """Maior distância horizontal ao centro de giro das partes da superestrutura
    atrás do centro (contrapeso), sem lança/moitão."""
    best = 0.0
    for f in sup_scene_local.faces:
        if f.layer in ("LANCA", "ACESSORIOS"):
            continue
        for p in f.pts:
            if p[0] < 0:
                best = max(best, math.hypot(p[0], p[1]))
    return best


def analisar(cfg, res, posicoes, cena_fn):
    """cena_fn(pos) -> (scene, info) como folhas.cena_posicao."""
    from shapely.geometry import LineString, Point, Polygon
    from shapely.ops import unary_union

    from . import modelo as M

    it = cfg.get("interferencias") or {}
    an = Analise()
    infos = []
    for pos in posicoes:
        _, info = cena_fn(pos)
        infos.append(info)
    # raio de cauda (superestrutura local, giro 0)
    sup0, _ = M.superestrutura_scene(cfg, res, 0.0, infos[0]["hook_z"])
    an.raio_cauda = raio_cauda(sup0)

    # estados: posições + varredura entre posições consecutivas, na maior altura de gancho
    modo = (it.get("giro") or {}).get("sentido", "menor")
    for i, info in enumerate(infos):
        an.estados.append(_estado(info))
        if i + 1 < len(infos):
            a0, a1 = info["giro"], infos[i + 1]["giro"]
            d = _sentido(a0, a1, modo)
            n = max(2, int(abs(d) / 2))
            zt = (it.get("giro") or {}).get("altura_gancho_m")
            zt = float(zt) if zt is not None else max(info["hook_z"], infos[i + 1]["hook_z"])
            an.varredura.append((a0, a0 + d, info["R"], zt))
            for k in range(1, n):
                ang = a0 + d * k / n
                an.estados.append(_estado_girado(info, ang, zt))

    folga = float(it.get("folga_obstaculo_m", 1.0))
    # obstáculos
    for o in it.get("obstaculos", []):
        best = (1e9, None, None, None)
        c, dim, rot = (o["pos"][0], o["pos"][1], o.get("z0", 0.0)), o["dim"], o.get("rot_graus", 0)
        for e in an.estados:
            cand = []
            for p in amostras(e.pivot, e.tip):
                cand.append((dist_ponto_caixa(p, c, dim, rot) - e.raio_lanca, p, "lança"))
            for p in amostras(e.tip, e.hook, 0.5):
                cand.append((dist_ponto_caixa(p, c, dim, rot), p, "cabo"))
            for p in e.carga_pts:
                cand.append((dist_ponto_caixa(p, c, dim, rot), p, "carga"))
            for d, p, parte in cand:
                if d < best[0]:
                    best = (d, p, parte, e.giro)
        d, p, parte, g = best
        an.resultados.append(Resultado(o.get("nome", "obstáculo"), "obstáculo", d, folga, d >= folga,
                                       f"{parte} a {g:.0f}°", p, _proj_caixa(p, c, dim, rot)))
        # cauda: obstáculo mais alto que a base do contrapeso
        if o.get("z0", 0.0) < 3.3 and o.get("z0", 0.0) + dim[2] > 1.9:
            poly = _poligono_caixa(c, dim, rot)
            dc = Point(0, 0).distance(poly) - an.raio_cauda
            an.resultados.append(Resultado(o.get("nome", "obstáculo"), "cauda", dc, folga, dc >= folga,
                                           f"raio de cauda {an.raio_cauda:.2f} m (giro 360°)"))
    # base do guindaste (patolas) x obstáculos
    bx, by = (float(v) for v in cfg["guindaste"]["base_apoio_m"])
    xc = M.geo_cfg(cfg)["patola_centro_x"]
    geo = M.geo_cfg(cfg)
    base_poly = Polygon([(min(xc - bx / 2 - 0.8, geo["chassi_x_tras"]), -by / 2 - 0.8),
                         (max(xc + bx / 2 + 0.8, geo["chassi_x_frente"]), -by / 2 - 0.8),
                         (max(xc + bx / 2 + 0.8, geo["chassi_x_frente"]), by / 2 + 0.8),
                         (min(xc - bx / 2 - 0.8, geo["chassi_x_tras"]), by / 2 + 0.8)])
    for o in it.get("obstaculos", []):
        poly = _poligono_caixa((o["pos"][0], o["pos"][1], 0), o["dim"], o.get("rot_graus", 0))
        d = base_poly.distance(poly)
        an.resultados.append(Resultado(o.get("nome", "obstáculo"), "base", d, 0.0, d > 0,
                                       "chassi/patolas em planta"))
    # redes elétricas
    for rd in it.get("redes", []):
        best = (1e9, None, None, "", 0)
        a, b = rd["p1"], rd["p2"]
        for e in an.estados:
            segs = [(e.pivot, e.tip, e.raio_lanca, "lança"), (e.tip, e.hook, 0.0, "cabo")]
            for s0, s1, rr, parte in segs:
                d, c1, c2 = dist_seg_seg(s0, s1, a, b)
                if d - rr < best[0]:
                    best = (d - rr, c1, c2, parte, e.giro)
            for p in e.carga_pts:
                d, c2 = dist_ponto_seg(p, a, b)
                if d < best[0]:
                    best = (d, p, c2, "carga", e.giro)
        d, p1, p2, parte, g = best
        exig = rd.get("distancia_seguranca_m")
        ok = None if exig is None else d >= float(exig)
        nome = rd.get("nome", "rede elétrica")
        if rd.get("tensao_kv"):
            nome += f" ({str(rd['tensao_kv']).replace('.', ',')} kV)"
        an.resultados.append(Resultado(nome, "rede", d, None if exig is None else float(exig), ok,
                                       f"{parte} a {g:.0f}°", p1, p2))

    # área de isolamento (planta)
    marg = float(it.get("isolamento_folga_m", 2.0))
    geoms = [base_poly, Point(0, 0).buffer(an.raio_cauda, 64)]
    r_carga = max(np.linalg.norm(np.asarray(p[:2]) - infos[0]["hook"][:2]) for p in an.estados[0].carga_pts)
    pts = [e.hook[:2] for e in an.estados]
    if len(pts) > 1:
        geoms.append(LineString(pts).buffer(r_carga, 32))
    for e in an.estados:
        geoms.append(LineString([e.pivot[:2], e.tip[:2]]).buffer(e.raio_lanca + 0.5))
        geoms.append(Point(*e.hook[:2]).buffer(r_carga, 32))
    an.isolamento = unary_union(geoms).buffer(marg, 32)
    return an


def _estado(info):
    return Estado(info["giro"], np.asarray(info["pivot"]), np.asarray(info["tip"]), np.asarray(info["hook"]),
                  [np.asarray(p) for p in info["carga_vertices"]])


def _estado_girado(info, ang, z_gancho):
    R = rot_z(ang - info["giro"])
    dz = np.array([0, 0, z_gancho - info["hook_z"]])
    return Estado(ang, R @ info["pivot"], R @ info["tip"], R @ info["hook"] + dz,
                  [R @ np.asarray(p) + dz for p in info["carga_vertices"]])


def _poligono_caixa(c, dim, rot):
    from shapely.geometry import Polygon
    R = rot_z(rot)
    hx, hy = dim[0] / 2, dim[1] / 2
    pts = [R @ np.array([x, y, 0]) + np.array([c[0], c[1], 0]) for x, y in ((-hx, -hy), (hx, -hy), (hx, hy), (-hx, hy))]
    return Polygon([(p[0], p[1]) for p in pts])


def _proj_caixa(p, c, dim, rot):
    """Ponto da caixa mais próximo de p."""
    R = rot_z(-rot)
    q = R @ (np.asarray(p, float) - np.asarray(c, float))
    q = np.array([np.clip(q[0], -dim[0] / 2, dim[0] / 2), np.clip(q[1], -dim[1] / 2, dim[1] / 2),
                  np.clip(q[2], 0, dim[2])])
    return rot_z(rot) @ q + np.asarray(c, float)
