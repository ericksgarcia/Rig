"""Modelos 3D paramétricos simplificados: guindaste (caminhão/todo-terreno),
patolas com dormentes, carga, carreta. Origem = centro de giro no solo, X = frente
do chassi, Z para cima.
"""
from __future__ import annotations

import math

import numpy as np

from .geom import Scene, box, cylinder, obox, prism, rot_z

DEFAULT_GEO = {
    "chassi_x_tras": -4.3,
    "chassi_x_frente": 9.4,
    "largura": 2.75,
    "eixos_x": [7.9, 6.3, -1.3, -2.8],
    "roda_raio": 0.55,
    "patola_centro_x": 0.0,
    "pe_lanca_z": 3.0,
    "lanca_retraida_m": 11.5,
    "lanca_secoes": 5,
    "lanca_altura_m": 1.05,
    "lanca_largura_m": 0.75,
}

L_GUI, L_LAN, L_CARGA, L_ACESS, L_CAR, L_SOLO, L_CABO = (
    "GUINDASTE", "LANCA", "CARGA", "ACESSORIOS", "CARRETA", "PATOLAMENTO", "CABO")


def geo_cfg(cfg):
    g = dict(DEFAULT_GEO)
    g.update(cfg["guindaste"].get("geometria", {}))
    return g


def dormentes_scene(cx, cy, d, layer=L_SOLO, orient="x") -> Scene:
    """Dormentes lado a lado centrados em (cx,cy). comprimento ao longo de 'orient'."""
    lc, lw, h = d["comprimento_cm"] / 100, d["largura_cm"] / 100, d.get("altura_cm", 20) / 100
    n = int(d["quantidade_por_patola"])
    sc = Scene()
    for i in range(n):
        off = (i - (n - 1) / 2) * lw
        if orient == "x":
            sc.add(box((cx - lc / 2, cy + off - lw / 2, 0), (lc, lw, h), layer, nseg=2))
        else:
            sc.add(box((cx + off - lw / 2, cy - lc / 2, 0), (lw, lc, h), layer, nseg=1))
    return sc


def camadas_scene(camadas, cx, cy, layer=L_SOLO) -> tuple[Scene, float]:
    """Empilha as camadas de patolamento (lista de cima para baixo) a partir do solo.
    Retorna (cena, cota do topo)."""
    sc = Scene()
    z = 0.0
    for c in reversed(camadas):
        n = c.quantidade if c.tipo != "chapa" else 1
        w = c.largura
        for i in range(n):
            off = (i - (n - 1) / 2) * w
            if c.orientacao == "x":
                sc.add(box((cx - c.comprimento / 2, cy + off - w / 2, z), (c.comprimento, w, c.espessura), layer,
                           nseg=2))
            else:
                sc.add(box((cx + off - w / 2, cy - c.comprimento / 2, z), (w, c.comprimento, c.espessura), layer))
        z += c.espessura
    return sc, z


def patola_scene(px, py, ybeam_from, camadas, z_beam, sapata_r=0.3, layer=L_GUI) -> Scene:
    """Viga de patola de y=ybeam_from até py, macaco e sapata sobre o patolamento."""
    sc, h_d = camadas_scene(camadas, px, py)
    y0, y1 = sorted((ybeam_from, py))
    sc.add(box((px - 0.22, y0, z_beam), (0.44, y1 - y0, 0.38), layer, nseg=3))
    sc.add(cylinder((px, py, z_beam + 0.55), (px, py, h_d + 0.12), 0.16, layer, n=14))
    sc.add(cylinder((px, py, h_d + 0.12), (px, py, h_d), sapata_r, layer, n=20))
    return sc


def chassi_scene(cfg) -> Scene:
    g = geo_cfg(cfg)
    gc = cfg["guindaste"]
    from .patolamento import camadas_cfg
    pt = cfg["patolamento"]
    camadas = camadas_cfg(pt)
    sap_r = float(pt.get("sapata_diametro_m", 0.6)) / 2
    xr, xf, W = g["chassi_x_tras"], g["chassi_x_frente"], g["largura"]
    rr = g["roda_raio"]
    sc = Scene()
    cab_len = 2.3
    # longarina / plataforma
    sc.add(box((xr, -W / 2, 1.0), (xf - cab_len - xr, W, 0.75), L_GUI, nseg=6))
    # cabine do caminhão (prisma com para-brisa inclinado), extrudada em Y
    x0, x1 = xf - cab_len, xf
    poly = [(x0, 0.85), (x1, 0.85), (x1, 2.2), (x1 - 0.45, 3.3), (x0, 3.3)]
    sc.add(prism((0, -W / 2, 0), (1, 0, 0), (0, 0, 1), poly, (0, W, 0), L_GUI))
    # rodas
    for ex in g["eixos_x"]:
        for s in (-1, 1):
            yc = s * (W / 2 - 0.35)
            sc.add(cylinder((ex, yc - 0.3, rr + 0.05), (ex, yc + 0.3, rr + 0.05), rr, L_GUI, n=18))
    # patolas
    bx, by = (float(v) for v in gc["base_apoio_m"])
    xc = g["patola_centro_x"]
    for sx in (-1, 1):
        for sy in (-1, 1):
            sc.add(patola_scene(xc + sx * bx / 2, sy * by / 2, sy * (W / 2 - 0.1), camadas, 1.05, sap_r))
    return sc


def superestrutura_scene(cfg, res, giro_deg, hook_z) -> tuple[Scene, dict]:
    """Superestrutura + lança + moitão, girada de giro_deg. Retorna também pontos úteis."""
    g = geo_cfg(cfg)
    gc = cfg["guindaste"]
    L = float(gc["comprimento_lanca_m"])
    th = math.radians(res.angulo_lanca)
    px, pz = res.pe_lanca_x, g["pe_lanca_z"]
    sc = Scene()
    # giro + base
    sc.add(cylinder((0, 0, 1.75), (0, 0, 2.0), 1.25, L_GUI, n=24))
    sc.add(box((-3.0, -1.25, 2.0), (4.2, 2.5, 0.7), L_GUI, nseg=3))
    # contrapeso
    sc.add(box((-4.0, -1.35, 1.95), (1.0, 2.7, 1.35), L_GUI))
    # cabine do operador (lado esquerdo), para-brisa inclinado
    poly = [(-0.2, 2.05), (1.6, 2.05), (2.15, 3.0), (1.75, 3.7), (-0.2, 3.7)]
    sc.add(prism((0, -1.3, 0), (1, 0, 0), (0, 0, 1), poly, (0, 0.95, 0), L_GUI))
    # guincho
    sc.add(cylinder((-2.4, -0.6, 3.05), (-2.4, 0.6, 3.05), 0.38, L_GUI, n=16))
    # torre do pé da lança
    sc.add(box((px - 0.5, -0.55, 2.7), (1.0, 1.1, pz - 2.7 + 0.2), L_GUI))

    # lança telescópica
    u = np.array([math.cos(th), 0, math.sin(th)])
    up = np.array([-math.sin(th), 0, math.cos(th)])
    P = np.array([px, 0, pz])
    n = int(g["lanca_secoes"])
    Lr = min(float(g["lanca_retraida_m"]), L - 0.6)
    h0, w0 = g["lanca_altura_m"], g["lanca_largura_m"]
    ext = (L - 0.6 - Lr) / max(1, n - 1)
    start = -0.8
    for k in range(n):
        end = Lr + k * ext if k < n - 1 else L - 0.6
        if k > 0 and end - start < 0.3:
            continue
        hk, wk = h0 * (1 - 0.13 * k), w0 * (1 - 0.12 * k)
        seglen = end - start
        sc.add(obox(P + start * u, u, up, seglen, wk, hk, L_LAN, nseg=max(1, int(seglen / 1.2))))
        start = end - 0.35
    # cabeça da lança e polias
    hk = h0 * (1 - 0.13 * (n - 1))
    sc.add(obox(P + (L - 0.65) * u, u, up, 0.8, w0 * 0.6, hk * 1.15, L_LAN))
    tip = P + L * u
    sc.add(cylinder(tip + np.array([0, -0.22, 0]), tip + np.array([0, 0.22, 0]), 0.42, L_LAN, n=18))
    # cilindro de elevação
    A = np.array([1.0, 0, 2.35])
    B = P + 0.42 * Lr * u - (h0 / 2) * up
    mid = A + 0.55 * (B - A)
    sc.add(cylinder(A, mid, 0.22, L_GUI, n=14, nseg=3))
    sc.add(cylinder(mid - 0.1 * (B - A), B, 0.13, L_GUI, n=14, nseg=3))

    # moitão
    hook = np.array([tip[0], 0, hook_z])
    sc.add(moitao_scene(hook))
    # cabos (passadas) entre polia e moitão
    for dy in (-0.12, 0.12):
        sc.line(tip + [0.42 * 0.5, dy, -0.3], hook + [0.2, dy, 1.05], L_CABO)
        sc.line(tip + [-0.42 * 0.5, dy, -0.3], hook + [-0.2, dy, 1.05], L_CABO)
    R = rot_z(giro_deg)
    sc.transformed(R)
    pts = {"tip": R @ tip, "pivot": R @ P, "hook": R @ hook, "u": R @ u}
    return sc, pts


def carga_scene(cfg, origem, rot_deg) -> tuple[Scene, list]:
    """Carga a partir das primitivas em cfg['carga']['geometria'] (coordenadas locais,
    origem no centro da base). Retorna a cena e os pontos de içamento no mundo."""
    sc = Scene()
    for p in cfg["carga"]["geometria"]:
        t = p["tipo"]
        if t == "caixa":
            dx, dy, dz = p["dim"]
            cx, cy, z0 = p.get("pos", [0, 0, 0])
            b = box((-dx / 2, -dy / 2, 0), (dx, dy, dz), L_CARGA, nseg=2)
            sc.add(b.transformed(rot_z(float(p.get("rot_graus", 0))), (cx, cy, z0)))
        elif t == "cilindro":
            r = p["diametro"] / 2
            c = np.array(p.get("pos", [0, 0, r]), float)
            ax = {"x": (1, 0, 0), "y": (0, 1, 0), "z": (0, 0, 1)}[p.get("eixo", "x")]
            h = np.array(ax, float) * p["comprimento"] / 2
            sc.add(cylinder(c - h, c + h, r, L_CARGA, n=28))
            if p.get("aletas"):
                for s in (-1, 1):
                    sc.add(cylinder(c + s * h, c + s * h * 1.08, r * 1.08, L_CARGA, n=28, r1=r * 1.08))
            if p.get("furo_diametro"):
                for s in (-1, 1):
                    sc.add(cylinder(c + s * h * 1.08, c + s * h * 1.1, p["furo_diametro"] / 2, L_CARGA, n=24))
        else:
            raise ValueError(f"primitiva desconhecida: {t}")
    des = cfg["carga"].get("desenho") or {}
    if des.get("_blocos_abs"):
        from .blocos import biblioteca_carga
        sc.ancoras.append({"bib": biblioteca_carga(des["_blocos_abs"], des.get("unidade", "mm")),
                           "layer": L_CARGA, "p": np.zeros(3), "ex": np.array([1.0, 0.0, 0.0])})
    R = rot_z(rot_deg)
    sc.transformed(R, origem)
    pts = [R @ np.asarray(p, float) + origem for p in cfg["carga"]["pontos_icamento"]]
    return sc, pts


MOITAO_ALTURA = 1.45  # do bico do gancho ao topo da polia


def moitao_scene(hook) -> Scene:
    """Moitão com gancho; 'hook' = ponto de apoio das lingas no gancho."""
    hook = np.asarray(hook, float)
    sc = Scene()
    sc.add(cylinder(hook + [0, -0.22, 1.05], hook + [0, 0.22, 1.05], 0.38, L_ACESS, n=18))
    sc.add(box((hook[0] - 0.32, hook[1] - 0.27, hook[2] + 0.35), (0.64, 0.54, 0.55), L_ACESS))
    sc.add(cylinder(hook + [0, 0, 0.35], hook + [0, 0, 0.12], 0.09, L_ACESS, n=10))
    sc.add(prism(hook + [0, -0.06, 0], (1, 0, 0), (0, 0, 1),
                 [(-0.12, -0.05), (0.18, -0.05), (0.22, 0.12), (-0.12, 0.12)], (0, 0.12, 0), L_ACESS))
    return sc


def lingas_scene(pts_world, hook) -> Scene:
    sc = Scene()
    for p in pts_world:
        sc.line(hook, p, L_ACESS, max_seg=0.4)
    return sc


def amarracao_scene(am, rot_deg=0.0, origem=(0, 0, 0)) -> Scene:
    """Pernas (e balancim) da amarração, do referencial local da carga para o mundo."""
    R = rot_z(rot_deg)
    o = np.asarray(origem, float)
    T = lambda p: R @ np.asarray(p, float) + o
    sc = Scene()
    for p in am.pernas:
        sc.line(T(p.topo), T(p.ponto), L_ACESS, max_seg=0.4)
    if am.balancim:
        e0, e1 = am.balancim["topo"]
        zb, hb = am.balancim["zb"], am.balancim["hb"]
        a, b = T(e0), T(e1)
        axis = b - a
        L = float(np.linalg.norm(axis))
        ext = 0.15
        u = axis / L
        sc.add(obox(a - u * ext + np.array([0, 0, hb / 2]), u, (0, 0, 1), L + 2 * ext, 0.25, hb, L_ACESS,
                    nseg=max(1, int(L / 0.8))))
    return sc


def carreta_scene(apoio, origem, rot_deg) -> Scene:
    """Cavalo mecânico + prancha. 'origem' = centro da prancha (topo)."""
    hb = apoio.get("altura_prancha_m", 1.5)
    lb = apoio.get("comprimento_prancha_m", 12.0)
    wb = apoio.get("largura_prancha_m", 2.6)
    sc = Scene()
    sc.add(box((-lb / 2, -wb / 2, hb - 0.25), (lb, wb, 0.25), L_CAR, nseg=6))
    for ex in (-lb / 2 + 1.0, -lb / 2 + 2.4, -lb / 2 + 3.8):
        for s in (-1, 1):
            yc = s * (wb / 2 - 0.4)
            sc.add(cylinder((ex, yc - 0.3, 0.5), (ex, yc + 0.3, 0.5), 0.5, L_CAR, n=16))
    # cavalo
    x0 = lb / 2 - 1.2
    sc.add(box((x0, -1.1, 0.9), (5.0, 2.2, 0.45), L_CAR, nseg=3))
    poly = [(x0 + 2.6, 1.0), (x0 + 5.6, 1.0), (x0 + 5.6, 2.3), (x0 + 5.3, 3.4), (x0 + 2.6, 3.4)]
    sc.add(prism((0, -1.25, 0), (1, 0, 0), (0, 0, 1), poly, (0, 2.5, 0), L_CAR))
    for ex in (x0 + 0.6, x0 + 1.9, x0 + 4.7):
        for s in (-1, 1):
            sc.add(cylinder((ex, s * 0.85 - 0.3, 0.5), (ex, s * 0.85 + 0.3, 0.5), 0.5, L_CAR, n=16))
    sc.transformed(rot_z(rot_deg), origem - np.array([0, 0, hb]))
    return sc
