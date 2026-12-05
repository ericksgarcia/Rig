"""Fundo da planta: imagem (satélite/print do Google Earth/planta escaneada) ou DXF do local.

Plano:
    "local": {
      "imagem": {"arquivo": "local.png", "m_por_px": 0.10, "px_centro_giro": [812, 455],
                 "rotacao_graus": 0},
      "dxf":    {"arquivo": "planta.dxf", "unidade": "mm", "ponto_centro_giro": [125000, 48000],
                 "rotacao_graus": 0, "camadas": ["EDIFICACOES", "VIAS"]},
      "norte_graus": 90
    }

rotacao_graus = ângulo do eixo X do guindaste (frente do chassi) medido na imagem/planta
(anti-horário). norte_graus = direção do norte no referencial do guindaste.
"""
from __future__ import annotations

import math
import os

import numpy as np

_CACHE = {}


def _rot(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])


def segmentos_dxf(spec, base_dir):
    """Linhas do DXF do local no referencial do guindaste (m): lista de arrays (n,2)."""
    import ezdxf
    from ezdxf import disassemble, path

    arq = spec["arquivo"]
    if not os.path.isabs(arq):
        arq = os.path.join(base_dir, arq)
    key = (arq, json_key(spec))
    if key in _CACHE:
        return _CACHE[key]
    doc = ezdxf.readfile(arq)
    unit = {"m": 1.0, "cm": 0.01, "mm": 0.001}[spec.get("unidade", "m")]
    p0 = np.asarray(spec.get("ponto_centro_giro", [0, 0]), float)
    R = _rot(-float(spec.get("rotacao_graus", 0)))
    camadas = set(spec.get("camadas") or [])
    out = []
    skip = {"TEXT", "MTEXT", "DIMENSION", "HATCH", "IMAGE", "ATTRIB", "ATTDEF", "POINT", "SOLID", "WIPEOUT"}
    for e in disassemble.recursive_decompose(doc.modelspace()):
        if e.dxftype() in skip:
            continue
        if camadas and e.dxf.get("layer", "0") not in camadas:
            continue
        try:
            pth = path.make_path(e)
        except (TypeError, ValueError):
            continue
        for sub in pth.sub_paths():
            pts = np.array([(v.x, v.y) for v in sub.flattening(distance=0.01 / unit)], float)
            if len(pts) < 2:
                continue
            out.append(((pts - p0) * unit) @ R.T)
    _CACHE[key] = out
    return out


def json_key(d):
    import json
    return json.dumps(d, sort_keys=True)


def desenha_dxf(f, spec, base_dir, T, k, caixa_mm):
    """Desenha o DXF do local recortado pela caixa da vista (mm)."""
    from shapely.geometry import LineString, box

    x0, y0, x1, y1 = caixa_mm
    clip = box(x0 + 1, y0 + 1, x1 - 1, y1 - 7)
    n = 0
    for pts in segmentos_dxf(spec, base_dir):
        pp = np.array([T(p) for p in pts])
        ln = LineString(pp)
        if not ln.intersects(clip):
            continue
        g = ln.intersection(clip)
        for part in getattr(g, "geoms", [g]):
            if part.geom_type == "LineString" and len(part.coords) > 1:
                f.msp.add_lwpolyline(list(part.coords), dxfattribs={"layer": "LOCAL"})
                n += 1
    return n


def desenha_imagem(f, spec, base_dir, T, k, caixa_mm):
    """Insere a imagem do local em escala, recortada pela caixa da vista."""
    from .desenho import _png_size

    arq = spec["arquivo"]
    if not os.path.isabs(arq):
        arq = os.path.join(base_dir, arq)
    if arq.lower().endswith(".png"):
        W, H = _png_size(arq)
    else:
        from PIL import Image
        with Image.open(arq) as im:
            W, H = im.size
    s = float(spec["m_por_px"])
    cx, cy = (float(v) for v in spec["px_centro_giro"])
    rot = float(spec.get("rotacao_graus", 0))
    R = _rot(-rot)

    def px2m(u, v):  # pixel (u para a direita, v para baixo) -> m no referencial do guindaste
        return R @ np.array([(u - cx) * s, (cy - v) * s])

    ins = T(px2m(0, H))
    ux = T(px2m(1, H)) - ins
    vy = T(px2m(0, H - 1)) - ins
    img_def = f.doc.add_image_def(filename=os.path.abspath(arq), size_in_pixel=(W, H),
                                  name=os.path.basename(arq))
    img = f.msp.add_image(img_def, insert=tuple(ins), size_in_units=(W * np.linalg.norm(ux), H * np.linalg.norm(vy)),
                          rotation=math.degrees(math.atan2(ux[1], ux[0])), dxfattribs={"layer": "LOCAL"})
    # recorte pela caixa (em pixels)
    x0, y0, x1, y1 = caixa_mm
    A = np.column_stack([ux, vy])
    Ai = np.linalg.inv(A)
    cantos = [(x0 + 1, y0 + 1), (x1 - 1, y0 + 1), (x1 - 1, y1 - 7), (x0 + 1, y1 - 7)]
    bpx = []
    for c in cantos:
        u, w = Ai @ (np.asarray(c) - ins)
        bpx.append((float(np.clip(u, 0, W)) - 0.5, float(np.clip(H - w, 0, H)) - 0.5))
    img.set_boundary_path(bpx)
    return img


def desenha_fundo(f, cfg, base_dir, T, k, caixa_mm):
    loc = cfg.get("local") or {}
    if loc.get("imagem"):
        desenha_imagem(f, loc["imagem"], base_dir, T, k, caixa_mm)
    if loc.get("dxf"):
        desenha_dxf(f, loc["dxf"], base_dir, T, k, caixa_mm)


def seta_norte(f, cfg, x, y):
    loc = cfg.get("local") or {}
    if loc.get("norte_graus") is None:
        return
    a = math.radians(float(loc["norte_graus"]))
    d = np.array([math.cos(a), math.sin(a)])
    n = np.array([-d[1], d[0]])
    c = np.array([x, y])
    tip, tail = c + d * 8, c - d * 8
    f.solid_poly([tip, tail + n * 3, c - d * 3, tail - n * 3], "COTAS", aci=7)
    p = tip + d * 3.5
    f.text("N", p[0], p[1], h=3, align="C", layer="TEXTO")
