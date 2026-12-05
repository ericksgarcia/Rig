"""Extrai o desenho dimensional vetorial de um catálogo PDF para blocos DXF (mm).

Uso (exemplo do SANY STC600S, página 5 do catálogo):
    python -I ferramentas/pdf_para_blocos.py catalogo.pdf config.json saida_blocos.dxf

config.json descreve cada vista: página, retângulo (pt), escala (mm/pt, das cotas do próprio
desenho), centro de giro (pt), linha do solo (pt, só lateral), e o que é superestrutura.
Traços dentro dos preenchimentos com a cor da lança vão para a camada LANCA (fora dos blocos).
"""
import json
import sys

import ezdxf
import numpy as np
import pymupdf


def _bez(P, n=6):
    P = [np.array([q.x, q.y]) for q in P]
    t = np.linspace(0, 1, n)[:, None]
    return ((1 - t) ** 3) * P[0] + 3 * ((1 - t) ** 2) * t * P[1] + 3 * (1 - t) * t * t * P[2] + t ** 3 * P[3]


def _dentro(poly_list, pts):
    from matplotlib.path import Path
    m = np.zeros(len(pts), bool)
    for pl in poly_list:
        m |= Path(pl).contains_points(pts)
    return m


def extrair(pdf, cfg):
    doc = pymupdf.open(pdf)
    out = {}
    for nome, v in cfg["vistas"].items():
        pg = doc[v["pagina"] - 1]
        R = pymupdf.Rect(*v["retangulo"])
        dr = pg.get_drawings()
        cor_lanca = np.array(cfg.get("cor_lanca", [0.83, 0.0, 0.06]))
        lanca = []
        for x in dr:
            if x["type"] in ("f", "fs") and x.get("fill") and R.intersects(x["rect"]) \
                    and np.abs(np.array(x["fill"]) - cor_lanca).max() < 0.08:
                pts = []
                for it in x["items"]:
                    if it[0] == "l":
                        pts += [(it[1].x, it[1].y), (it[2].x, it[2].y)]
                    elif it[0] == "c":
                        pts += [tuple(p) for p in _bez(it[1:5])]
                    elif it[0] == "re":
                        r = it[1]
                        pts += [(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1)]
                if len(pts) >= 3:
                    lanca.append(np.array(pts))
        s = v["escala_mm_pt"]
        cx, cy = v["centro_giro_pt"]
        solo = v.get("solo_pt")
        env = [pymupdf.Rect(*r) for r in v["envelope_pt"]]
        exc = [pymupdf.Rect(*r) for r in v.get("excluir_pt", [])]
        C = np.array([cx, cy])

        def descartar(poly):
            for q in poly:
                if not any(e.x0 - 1e-6 <= q[0] <= e.x1 + 1e-6 and e.y0 - 1e-6 <= q[1] <= e.y1 + 1e-6 for e in env):
                    return True
                if any(e.x0 <= q[0] <= e.x1 and e.y0 <= q[1] <= e.y1 for e in exc):
                    return True
            d = np.hypot(*(poly - C).T)
            if len(poly) > 2 and d.min() > 20 and np.ptp(d) < 1.0:      # arco concêntrico (raio de cauda)
                return True
            a, b = poly[0], poly[-1]
            L = np.hypot(*(b - a))
            if len(poly) == 2 and L > 40:
                dist = abs((b - a)[0] * (C - a)[1] - (b - a)[1] * (C - a)[0]) / L                # linha de centro / raio cotado
                if dist < 0.6:
                    return True
                if solo is not None and abs(a[1] - solo) < 0.8 and abs(b[1] - solo) < 0.8:
                    return True                                         # linha do solo
            if len(poly) == 2:
                ang = abs(np.degrees(np.arctan2(b[1] - a[1], b[0] - a[0]))) % 180
                ang = min(ang, 180 - ang)
                for d0, d1, lmin in v.get("excluir_angulos", []):       # linhas de ângulo de ataque, raios cotados
                    if d0 <= ang <= d1 and L >= lmin:
                        return True
            return False

        segs = set()
        for x in dr:
            if x["type"] not in ("s", "fs") or not R.contains(x["rect"]):
                continue
            for it in x["items"]:
                if it[0] == "l":
                    poly = np.array([(it[1].x, it[1].y), (it[2].x, it[2].y)])
                elif it[0] == "c":
                    poly = _bez(it[1:5])
                elif it[0] == "re":
                    r = it[1]
                    poly = np.array([(r.x0, r.y0), (r.x1, r.y0), (r.x1, r.y1), (r.x0, r.y1), (r.x0, r.y0)])
                else:
                    continue
                if descartar(poly):
                    continue
                for a, b in zip(poly[:-1], poly[1:]):
                    if np.hypot(*(b - a)) < 0.05:
                        continue
                    k = tuple(np.round(np.r_[a, b], 2))
                    if tuple(np.round(np.r_[b, a], 2)) not in segs:
                        segs.add(k)
        S = np.array(sorted(segs))
        A, B = S[:, :2], S[:, 2:]
        mid = (A + B) / 2
        ok = np.ones(len(mid), bool)
        e_lanca = _dentro(lanca, mid) if lanca else np.zeros(len(mid), bool)
        for r in v.get("lanca_extra_pt", []):
            e_lanca |= (mid[:, 0] >= r[0]) & (mid[:, 0] <= r[2]) & (mid[:, 1] >= r[1]) & (mid[:, 1] <= r[3])
        sx0, sy0, sx1, sy1 = v["super_pt"]
        e_super = (mid[:, 0] >= sx0) & (mid[:, 0] <= sx1) & (mid[:, 1] >= sy0) & (mid[:, 1] <= sy1) & ~e_lanca

        # pt -> mm no referencial do guindaste: +X = frente (página: esquerda), origem no centro de giro
        def T(P):
            X = -(P[:, 0] - cx) * s
            Y = (solo - P[:, 1]) * s if solo is not None else (P[:, 1] - cy) * s
            return np.c_[X, Y]
        At, Bt = T(A), T(B)
        out[nome] = {
            "LANCA": (At[ok & e_lanca], Bt[ok & e_lanca]),
            "SUPER": (At[ok & e_super], Bt[ok & e_super]),
            "CHASSI": (At[ok & ~e_lanca & ~e_super], Bt[ok & ~e_lanca & ~e_super]),
        }
        print(nome, {k: len(a) for k, (a, b) in out[nome].items()})
    return out


def _cadeias(A, B):
    """Junta segmentos com extremos coincidentes em polilinhas (DXF bem menor)."""
    from collections import defaultdict
    key = lambda p: (round(float(p[0]), 1), round(float(p[1]), 1))
    adj = defaultdict(list)
    for i, (a, b) in enumerate(zip(A, B)):
        adj[key(a)].append(i); adj[key(b)].append(i)
    usado = np.zeros(len(A), bool)
    out = []
    for i0 in range(len(A)):
        if usado[i0]:
            continue
        usado[i0] = True
        cad = [tuple(A[i0]), tuple(B[i0])]
        for lado in (1, 0):
            while True:
                ponta = cad[-1] if lado else cad[0]
                nxt = next((j for j in adj[key(ponta)] if not usado[j]), None)
                if nxt is None:
                    break
                usado[nxt] = True
                q = tuple(B[nxt]) if key(A[nxt]) == key(ponta) else tuple(A[nxt])
                cad.append(q) if lado else cad.insert(0, q)
        out.append(cad)
    return out


def salvar(out, blocos_path):
    """Um único DXF: blocos CHASSI_/SUPER_ (convenção do rigplan) + LANCA_RECOLHIDA_ (referência),
    inseridos no modelspace (lateral em cima, planta embaixo) para conferência no CAD."""
    cores = {"CHASSI": 7, "SUPER": 30, "LANCA": 1}
    doc = ezdxf.new("R2010", setup=True)
    for c, k in cores.items():
        doc.layers.add(c, color=k)
    msp = doc.modelspace()
    for i, (nome, partes) in enumerate(out.items()):
        suf = "TOPO" if nome == "topo" else "LATERAL"
        dy = 0 if suf == "LATERAL" else -10000
        for parte in ("CHASSI", "SUPER", "LANCA"):
            bn = f"{parte}_{suf}" if parte != "LANCA" else f"LANCA_RECOLHIDA_{suf}"
            blk = doc.blocks.new(bn)
            A, B = partes[parte]
            for cad in _cadeias(A, B):
                pts = [(round(x, 1), round(y, 1)) for x, y in cad]
                if len(pts) == 2:
                    blk.add_line(pts[0], pts[1], dxfattribs={"layer": "0"})
                else:
                    blk.add_lwpolyline(pts, dxfattribs={"layer": "0"})
            msp.add_blockref(bn, (0, dy), dxfattribs={"layer": parte})
        msp.add_text(f"VISTA {suf} — origem = centro de giro" + (" no solo" if suf == "LATERAL" else ""),
                     dxfattribs={"height": 250, "layer": "0"}).set_placement((-4000, dy - 1000 if suf == "LATERAL" else dy - 5000))
    doc.saveas(blocos_path)


if __name__ == "__main__":
    pdf, cfgp, blocos = sys.argv[1:4]
    salvar(extrair(pdf, json.load(open(cfgp, encoding="utf-8"))), blocos)
