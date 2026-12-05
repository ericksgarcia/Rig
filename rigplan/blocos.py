"""Desenhos reais do guindaste: blocos DXF 2D e malhas 3D (STL/OBJ).

1) Blocos DXF — biblioteca com blocos nomeados (os que faltarem continuam com o
   modelo paramétrico). Convenções (unidade do arquivo informada em "unidade"):

   CHASSI_TOPO       origem = centro de giro; +X = frente do chassi; +Y = esquerda
   CHASSI_LATERAL    origem = centro de giro no solo; +X = frente; +Y = para cima
   SUPER_TOPO        origem = centro de giro; +X = direção da lança
   SUPER_LATERAL     origem = centro de giro no solo; +X = direção da lança; +Y = cima
   LANCA_BASE_TOPO   origem = pino do pé da lança; +X = eixo da lança (lança na horizontal)
   LANCA_BASE_LATERAL  idem, vista lateral; +Y = lado de cima da lança
   LANCA_PONTA_TOPO / LANCA_PONTA_LATERAL   origem = pino da polia da cabeça; +X = eixo da lança
   MOITAO_LATERAL    origem = ponto de apoio no gancho; +Y = cima

   As seções intermediárias da lança telescópica são desenhadas pelo programa.
   Gere o modelo com:  python -m rigplan modelo-blocos guindastes/meu_guindaste_blocos.dxf

2) Malhas 3D — STL (binário/ASCII) ou OBJ por parte, mesmas origens/eixos 3D
   (Z para cima): "chassi", "superestrutura", "moitao". Usadas em todas as vistas,
   inclusive a isométrica, com remoção de linhas ocultas.

No plano / na tabela de carga:
    "desenho": {"blocos_dxf": "sany_stc800t5_blocos.dxf", "unidade": "mm",
                "malhas": {"chassi": "chassi.stl", "superestrutura": "super.stl"},
                "unidade_malhas": "mm"}
"""
from __future__ import annotations

import math
import os
import struct

import numpy as np

from .geom import Face, Scene

BLOCOS = ["CHASSI_TOPO", "CHASSI_LATERAL", "SUPER_TOPO", "SUPER_LATERAL", "LANCA_BASE_TOPO",
          "LANCA_BASE_LATERAL", "LANCA_PONTA_TOPO", "LANCA_PONTA_LATERAL", "MOITAO_LATERAL"]
UNID = {"m": 1.0, "cm": 0.01, "mm": 0.001}

# Blocos da CARGA (carga.desenho): origem = origem da geometria da carga (centro, no solo);
#   CARGA_TOPO      planta: +X = eixo X da carga (frente), +Y = esquerda
#   CARGA_LATERAL   vista do lado -Y: +X à direita, +Y do bloco = para cima
#   CARGA_FRENTE    vista do lado +X (de frente): +Y da carga à direita, para cima
#   CARGA_TRASEIRA  vista do lado -X (opcional; sem ele usa CARGA_FRENTE espelhado)
BLOCOS_CARGA = ["CARGA_TOPO", "CARGA_LATERAL", "CARGA_FRENTE", "CARGA_TRASEIRA"]
_CACHE = {}


def biblioteca_carga(path, unidade="mm"):
    key = (os.path.abspath(path), unidade)
    if key not in _CACHE:
        _CACHE[key] = Biblioteca(path, unidade, nomes=BLOCOS_CARGA)
    return _CACHE[key]


class Biblioteca:
    """Blocos importados de um DXF de biblioteca para o documento da folha."""

    def __init__(self, path, unidade="mm", nomes=None):
        import ezdxf
        self.path = path
        self.src = ezdxf.readfile(path)
        self.escala = UNID[unidade]
        validos = nomes or BLOCOS
        self.nomes = {b.name.upper(): b.name for b in self.src.blocks if b.name.upper() in validos}

    def tem(self, nome):
        return nome in self.nomes

    def comprimento_base(self):
        """Comprimento (m) da seção base da lança no bloco lateral (extensão em X)."""
        if not self.tem("LANCA_BASE_LATERAL"):
            return None
        from ezdxf import bbox
        ext = bbox.extents(self.src.blocks[self.nomes["LANCA_BASE_LATERAL"]])
        return ext.extmax.x * self.escala if ext.has_data else None

    def inserir(self, folha, nome, pos_mm, k, rot=0.0, sx=1.0, sy=1.0, layer="GUINDASTE"):
        """Insere o bloco na folha: k = mm de papel por metro."""
        from ezdxf.addons import importer
        doc = folha.doc
        nb = self.nomes[nome]
        if doc.blocks.get(nb) is None:  # (id(doc) não serve de chave: o Python reaproveita ids)
            imp = importer.Importer(self.src, doc)
            imp.import_block(self.nomes[nome], rename=False)
            imp.finalize()
            blk = doc.blocks.get(self.nomes[nome])
            for e in list(blk):  # marcas de origem do modelo não vão para o plano
                if e.dxf.get("layer", "0").upper() == "ORIGEM":
                    blk.delete_entity(e)
        e = self.escala * k
        folha.msp.add_blockref(nb, tuple(map(float, pos_mm)),
                               dxfattribs={"xscale": e * sx, "yscale": e * sy, "rotation": rot, "layer": layer})


def carregar(cfg, base_dir, tabela=None):
    """Retorna (Biblioteca | None, malhas dict) a partir de cfg['guindaste']['desenho']
    ou do bloco 'desenho' da tabela de carga."""
    spec = dict((tabela.desenho if tabela is not None and getattr(tabela, "desenho", None) else {}))
    base_spec = tabela.base_dir if spec and tabela is not None else base_dir
    if cfg["guindaste"].get("desenho"):
        spec, base_spec = cfg["guindaste"]["desenho"], base_dir
    if not spec:
        return None, {}
    bib = None
    if spec.get("blocos_dxf"):
        p = spec["blocos_dxf"]
        p = p if os.path.isabs(p) else os.path.join(base_spec, p)
        bib = Biblioteca(p, spec.get("unidade", "mm"))
    malhas = {}
    for parte, arq in (spec.get("malhas") or {}).items():
        p = arq if os.path.isabs(arq) else os.path.join(base_spec, arq)
        malhas[parte] = ler_malha(p, UNID[spec.get("unidade_malhas", "mm")])
    return bib, malhas


# ---------------------------------------------------------------------------- malhas
def ler_malha(path, escala=1.0):
    """Lê STL (binário ou ASCII) ou OBJ. Retorna (vértices (n,3), triângulos (m,3))."""
    ext = os.path.splitext(path)[1].lower()
    if ext == ".obj":
        V, F = [], []
        with open(path, encoding="utf-8", errors="ignore") as fh:
            for ln in fh:
                if ln.startswith("v "):
                    V.append([float(x) for x in ln.split()[1:4]])
                elif ln.startswith("f "):
                    idx = [int(t.split("/")[0]) for t in ln.split()[1:]]
                    idx = [i - 1 if i > 0 else len(V) + i for i in idx]
                    for j in range(1, len(idx) - 1):
                        F.append([idx[0], idx[j], idx[j + 1]])
        return np.array(V) * escala, np.array(F, int)
    with open(path, "rb") as fh:
        data = fh.read()
    tris = None
    if len(data) >= 84:
        n = struct.unpack("<I", data[80:84])[0]
        if 84 + n * 50 == len(data):
            arr = np.frombuffer(data[84:], dtype=np.dtype([("n", "<3f4"), ("v", "<9f4"), ("a", "<u2")]), count=n)
            tris = arr["v"].reshape(-1, 3, 3).astype(float)
    if tris is None:
        pts = [[float(x) for x in ln.split()[1:4]] for ln in data.decode("utf-8", "ignore").splitlines()
               if ln.strip().startswith("vertex")]
        tris = np.array(pts, float).reshape(-1, 3, 3)
    # solda vértices
    flat = np.round(tris.reshape(-1, 3), 6)
    V, inv = np.unique(flat, axis=0, return_inverse=True)
    return V * escala, inv.reshape(-1, 3)


def malha_scene(V, F, layer, angulo_suave=25.0, R=None, t=None) -> Scene:
    """Malha -> faces para o motor de linhas ocultas. Arestas entre triângulos com
    normais a menos de angulo_suave graus são 'suaves' (só aparecem no contorno)."""
    V = np.asarray(V, float)
    if R is not None:
        V = V @ np.asarray(R).T
    if t is not None:
        V = V + np.asarray(t)
    faces = []
    for tri in F:
        f = Face(V[tri].copy(), layer, [None, None, None])
        f.compute_normal()
        faces.append(f)
    arestas = {}
    for fi, tri in enumerate(F):
        for j in range(3):
            a, b = int(tri[j]), int(tri[(j + 1) % 3])
            arestas.setdefault((min(a, b), max(a, b)), []).append((fi, j))
    cos_lim = math.cos(math.radians(angulo_suave))
    for lst in arestas.values():
        if len(lst) == 2:
            (f1, j1), (f2, j2) = lst
            if np.dot(faces[f1].normal, faces[f2].normal) >= cos_lim:
                faces[f1].neighbors[j1] = faces[f2]
                faces[f2].neighbors[j2] = faces[f1]
    sc = Scene()
    sc.faces = [f for f in faces if np.linalg.norm(f.normal) > 0]
    return sc


def salvar_stl(scene: Scene, path):
    """Exporta as faces da cena (triangulando) como STL binário (m)."""
    tris = []
    for f in scene.faces:
        p = f.pts
        for i in range(1, len(p) - 1):
            tris.append((p[0], p[i], p[i + 1]))
    with open(path, "wb") as fh:
        fh.write(b"rigplan".ljust(80, b" "))
        fh.write(struct.pack("<I", len(tris)))
        for a, b, c in tris:
            n = np.cross(b - a, c - a)
            ln = np.linalg.norm(n)
            n = n / ln if ln else n
            fh.write(struct.pack("<12fH", *n, *a, *b, *c, 0))


# ---------------------------------------------------------------------------- modelo
def gerar_modelo_blocos(cfg, res, path):
    """DXF com todos os blocos da biblioteca, preenchidos com o modelo paramétrico
    atual (em mm) e marcação da origem. Substitua o conteúdo de cada bloco pelo
    desenho real mantendo a origem e os eixos."""
    import ezdxf

    from . import modelo as M
    from .geom import View, hidden_line, render, rot_z

    doc = ezdxf.new("R2010", setup=True)
    doc.units = ezdxf.units.MM
    doc.layers.add("ORIGEM", color=1)
    msp = doc.modelspace()
    th = math.radians(res.angulo_lanca)
    g = M.geo_cfg(cfg)
    px, pz = res.pe_lanca_x, g["pe_lanca_z"]
    L = float(cfg["guindaste"]["comprimento_lanca_m"])
    sup, info = M.superestrutura_scene(cfg, res, 0.0, 2.0)
    chassi = Scene()
    chassi.faces = [f for f in M.chassi_scene(cfg).faces if f.layer != M.L_SOLO]  # sem patolamento
    # separa partes da superestrutura (sem lança/moitão/cabos)
    so_super = Scene()
    so_super.faces = [f for f in sup.faces if f.layer == M.L_GUI]
    lanca = Scene()
    lanca.faces = [f for f in sup.faces if f.layer == M.L_LAN]
    # lança no referencial do pino, na horizontal: translada e gira -th em torno de Y
    c, s = math.cos(th), math.sin(th)
    Ry = np.array([[c, 0, s], [0, 1, 0], [-s, 0, c]])
    for f in lanca.faces:
        f.pts = (f.pts - np.array([px, 0, pz])) @ Ry.T
        f.normal = f.normal @ Ry.T
    base = Scene()
    base.faces = [f for f in lanca.faces if f.pts[:, 0].max() <= float(g["lanca_retraida_m"]) + 0.01]
    ponta = Scene()
    ponta.faces = [f for f in lanca.faces if f.pts[:, 0].min() >= L - 0.7]
    for f in ponta.faces:
        f.pts = f.pts - np.array([L, 0, 0])
    moitao = M.moitao_scene(np.zeros(3))

    vistas = {"TOPO": View.top(), "LATERAL": View((1, 0, 0), (0, 0, 1))}
    partes = {"CHASSI": chassi, "SUPER": so_super, "LANCA_BASE": base, "LANCA_PONTA": ponta, "MOITAO": moitao}
    x_off = 0
    for nome, sc in partes.items():
        for vn, v in vistas.items():
            bn = f"{nome}_{vn}"
            if bn not in BLOCOS:
                continue
            blk = doc.blocks.new(bn)
            for it in hidden_line(render(sc, v)):
                _, a, b, layer = it
                blk.add_line(tuple(a * 1000), tuple(b * 1000), dxfattribs={"layer": "0"})
            # marca da origem
            o = {"layer": "ORIGEM", "color": 1}  # camada ORIGEM: ignorada ao inserir no plano
            blk.add_circle((0, 0), 150, dxfattribs=o)
            blk.add_line((-400, 0), (400, 0), dxfattribs=o)
            blk.add_line((0, -400), (0, 400), dxfattribs=o)
            blk.add_text(f"{bn} — ORIGEM", dxfattribs={**o, "height": 120}).set_placement((180, 180))
            msp.add_blockref(bn, (x_off, 0 if vn == "TOPO" else -12000))
            msp.add_text(bn, dxfattribs={"height": 300}).set_placement((x_off, 6000 if vn == "TOPO" else -6000))
        x_off += 25000
    doc.saveas(path)
    return path


def escolher_bloco_carga(bib, view, ex, tol_graus=15.0, prefixo="CARGA"):
    """Qual bloco usar nesta vista: (nome, rot_graus, sx) ou None (fica o 3D).
    prefixo: CARGA (carga), CHASSI ou SUPER (guindaste) — blocos <prefixo>_TOPO/_LATERAL/_FRENTE/_TRASEIRA."""
    P = prefixo
    ex = np.asarray(ex, float)
    ex = ex / np.linalg.norm(ex)
    z = np.array([0.0, 0.0, 1.0])
    ey = np.cross(z, ex)
    c = math.cos(math.radians(tol_graus))
    if abs(float(view.d @ z)) >= c:  # planta
        if not bib.tem(f"{P}_TOPO") or view.d @ z < 0:
            return None
        e2 = view.p2(ex)
        return f"{P}_TOPO", math.degrees(math.atan2(e2[1], e2[0])), 1.0
    if abs(float(view.up @ z)) < c:  # isométrica / oblíqua
        return None
    if abs(float(ex @ view.right)) >= c and bib.tem(f"{P}_LATERAL"):
        return f"{P}_LATERAL", 0.0, math.copysign(1.0, float(ex @ view.right))
    if abs(float(ey @ view.right)) >= c:
        if view.d @ ex > 0 and bib.tem(f"{P}_FRENTE"):
            return f"{P}_FRENTE", 0.0, math.copysign(1.0, float(ey @ view.right))
        if view.d @ ex < 0:
            if bib.tem(f"{P}_TRASEIRA"):
                return f"{P}_TRASEIRA", 0.0, math.copysign(1.0, float(-ey @ view.right))
            if bib.tem(f"{P}_FRENTE"):
                return f"{P}_FRENTE", 0.0, math.copysign(1.0, float(ey @ view.right))
    return None
