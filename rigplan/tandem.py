"""Içamento em tandem: dois (ou mais) guindastes na mesma peça.

Cada guindaste pega um grupo de pontos de içamento. Com os cabos de carga na
vertical (gancho sobre o centro do seu grupo), a peça é uma viga sobre dois
apoios e a parcela de cada guindaste sai da regra da alavanca ao longo do eixo
que liga os dois grupos:

    W_B = W · a / d        W_A = W · b / d        (a = G_A→CG, b = CG→G_B, d = a + b)

O CG nunca é exato: cada guindaste é dimensionado para a pior parcela com o CG
deslocado de ± `cg_incerteza_m` ao longo do eixo. A utilização de cada
guindaste fica limitada a `limite_utilizacao_pct` (padrão 75 % — prática
corrente em planos de içamento múltiplo; confira o procedimento do cliente).

O movimento entre posições é amostrado (pose da peça interpolada): em cada
amostra calculam-se raio e giro de cada guindaste; a capacidade é consultada no
MAIOR raio de todo o caminho, e a distância entre as lanças é verificada.

Plano (JSON):
    "carga": {... "pontos_icamento": [[x,y,z], ...], "cg": [x,y,z]},
    "tandem": {
      "limite_utilizacao_pct": 75, "cg_incerteza_m": 0.3, "folga_lancas_m": 2.0,
      "guindastes": [
        {"id": "A", "nome": "Guindaste A (traseiro)", "base": [x, y], "rumo_graus": 180,
         "pontos": [0, 1], "guindaste": {...}, "operacao": {...}, "patolamento": {...},
         "acessorios": {...}}, ...]},
    "posicoes": [{"nome": "...", "carga": {"pos": [x, y], "rot_graus": 0}, "apoio": {...}}]

`base` = centro de giro do guindaste no referencial do local (m); `rumo_graus` =
direção da frente do chassi. As posições dão a pose da peça no local.
"""
from __future__ import annotations

import copy
import math

import numpy as np

from .calc import Check, calcular, fmt

ITENS_TANDEM = [
    "Sinaleiro único coordenando os dois guindastes; operadores em rádio no mesmo canal",
    "Cabos de carga na vertical durante todo o movimento (sem arraste lateral)",
    "Movimentos lentos, um de cada vez, com os dois limitadores (LMI) ativos",
]


def _rz(deg):
    a = math.radians(deg)
    return np.array([[math.cos(a), -math.sin(a)], [math.sin(a), math.cos(a)]])


def _rz3(deg):
    from .geom import rot_z
    return rot_z(deg)


class Tandem:
    def __init__(self, cfg, base_dir="."):
        self.cfg = cfg
        self.base_dir = base_dir
        t = cfg["tandem"]
        self.t = t
        self.lim = float(t.get("limite_utilizacao_pct", 75))
        self.delta = float(t.get("cg_incerteza_m", 0.3))
        self.folga_lancas = float(t.get("folga_lancas_m", 2.0))
        carga = cfg["carga"]
        self.W = float(carga["peso_kg"])
        self.pts = np.array(carga["pontos_icamento"], float)
        self.cg = np.array(carga["cg"], float)
        self.gs = t["guindastes"]
        if len(self.gs) != 2:
            raise ValueError("tandem: por enquanto são 2 guindastes")
        self.G = [self.pts[g["pontos"]][:, :2].mean(axis=0) for g in self.gs]
        self.avisos = []
        self.memorial = []
        self._parcelas()
        self.posicoes = cfg["posicoes"]
        self.amostras = self._caminho()
        self.subs = [self._sub(i) for i in range(2)]
        self.res = [calcular(c, base_dir) for c in self.subs]
        self.checks = []
        self._verificar()

    # ------------------------------------------------------------- parcelas
    def _parcelas(self):
        GA, GB = self.G
        d = float(np.linalg.norm(GB - GA))
        u = (GB - GA) / d
        a = float((self.cg[:2] - GA) @ u)
        w = self.cg[:2] - GA
        e = float(u[0] * w[1] - u[1] * w[0])
        if not 0 < a < d:
            raise ValueError("tandem: o CG não fica entre os dois grupos de pontos")
        if abs(e) > 0.05:
            self.avisos.append(f"CG a {fmt(abs(e), 2)} m fora do eixo entre os ganchos — a peça inclina "
                               "lateralmente; usar balancim/ajustar pontos")
        self.d, self.a, self.u = d, a, u
        nom = [self.W * (d - a) / d, self.W * a / d]
        da = self.delta
        mx = [self.W * (d - (a - da)) / d, self.W * (a + da) / d]
        self.parcela_nominal = nom
        self.parcela_projeto = [min(self.W, v) for v in mx]
        m = self.memorial
        m.append(f"Tandem: peça {fmt(self.W, 0)} kg; CG a a = {fmt(a, 2)} m do grupo {self.gs[0]['id']} e "
                 f"b = {fmt(d - a, 2)} m do grupo {self.gs[1]['id']} (d = {fmt(d, 2)} m)")
        m.append(f"Parcelas (regra da alavanca, cabos verticais): {self.gs[0]['id']} = W·b/d = {fmt(nom[0], 0)} kg "
                 f"({fmt(100 * nom[0] / self.W, 1)} %); {self.gs[1]['id']} = W·a/d = {fmt(nom[1], 0)} kg "
                 f"({fmt(100 * nom[1] / self.W, 1)} %)")
        m.append(f"Incerteza do CG ± {fmt(da, 2)} m ao longo do eixo → parcela de projeto "
                 f"{self.gs[0]['id']} = {fmt(mx[0], 0)} kg, {self.gs[1]['id']} = {fmt(mx[1], 0)} kg")

    # ------------------------------------------------------------- caminho
    def pose(self, pos):
        c = pos["carga"]
        return np.array(c["pos"][:2], float), float(c.get("rot_graus", 0))

    def gancho_local(self, i, P, rot):
        """(giro, raio) do guindaste i com a peça na pose (P, rot)."""
        g = self.gs[i]
        Hw = P + _rz(rot) @ self.G[i]
        q = _rz(-float(g.get("rumo_graus", 0))) @ (Hw - np.asarray(g["base"], float))
        return math.degrees(math.atan2(q[1], q[0])) % 360, float(np.hypot(*q))

    def _caminho(self, n=12):
        out = []
        poses = [self.pose(p) for p in self.posicoes]
        for k, (P, r) in enumerate(poses):
            out.append((P, r))
            if k + 1 < len(poses):
                P2, r2 = poses[k + 1]
                dr = (r2 - r + 180) % 360 - 180
                for j in range(1, n):
                    s = j / n
                    out.append((P + (P2 - P) * s, r + dr * s))
        return out

    # ------------------------------------------------------------- sub-planos
    def _sub(self, i):
        cfg, g = self.cfg, self.gs[i]
        h = float(g.get("rumo_graus", 0))
        base = np.asarray(g["base"], float)
        c = {k: copy.deepcopy(v) for k, v in cfg.items() if k not in ("tandem", "posicoes")}
        for k in ("guindaste", "operacao", "patolamento", "acessorios"):
            if k in g:
                c[k] = copy.deepcopy(g[k])
        raios = [self.gancho_local(i, P, r)[1] for P, r in self.amostras]
        op = c["operacao"]
        op["raio_max_m"] = math.ceil(max(raios) * 100 - 1e-9) / 100  # arredonda a favor da segurança
        op["raio_min_m"] = math.floor(min(raios) * 100 + 1e-9) / 100
        op["limite_utilizacao_pct"] = self.lim
        ca = c["carga"]
        ca["peso_total_peca_kg"] = self.W
        ca["peso_kg"] = round(self.parcela_projeto[i], 1)
        ca["pontos_icamento"] = self.pts[g["pontos"]].tolist()
        ca["cg"] = [float(self.G[i][0]), float(self.G[i][1]), float(self.cg[2]) if len(self.cg) > 2 else 0.0]
        frac = self.parcela_projeto[i] / self.W
        vt = dict(ca.get("vento") or {})
        if not vt.get("area_projetada_m2"):
            from .modelo import carga_scene
            from .vento import area_projetada
            vt["area_projetada_m2"] = round(area_projetada(carga_scene(cfg, np.zeros(3), 0)[0])[0] * frac, 2)
        ca["vento"] = vt
        c["classificacao"] = dict(cfg.get("classificacao") or {}, tandem=True)
        c["_tandem"] = {"id": g["id"], "nome": g.get("nome", f"Guindaste {g['id']}"), "rumo": h,
                        "base": base.tolist()}
        # posições no referencial do guindaste
        c["posicoes"] = []
        for pos in self.posicoes:
            P, rot = self.pose(pos)
            giro, R = self.gancho_local(i, P, rot)
            ap = copy.deepcopy(pos.get("apoio", {"tipo": "solo"}))
            if "rot_graus" in ap:
                ap["rot_graus"] = float(ap["rot_graus"]) - h
            c["posicoes"].append({"nome": pos["nome"], "giro_graus": giro, "raio_m": R,
                                  "rot_carga_graus": rot - h, "apoio": ap})
        # obstáculos, redes e fundo do local no referencial do guindaste
        it = copy.deepcopy(cfg.get("interferencias") or {})
        Rl = _rz(-h)
        for o in it.get("obstaculos", []):
            o["pos"] = (Rl @ (np.asarray(o["pos"][:2], float) - base)).tolist()
            o["rot_graus"] = float(o.get("rot_graus", 0)) - h
        for rd in it.get("redes", []):
            for k in ("p1", "p2"):
                p = np.asarray(rd[k], float)
                p[:2] = Rl @ (p[:2] - base)
                rd[k] = p.tolist()
        c["interferencias"] = it
        loc = copy.deepcopy(cfg.get("local") or {})
        if loc.get("imagem"):
            im = loc["imagem"]
            s = float(im["m_por_px"])
            r0 = float(im.get("rotacao_graus", 0))
            cx, cy = im["px_centro_giro"]
            v = _rz(r0) @ base / s
            im["px_centro_giro"] = [cx + v[0], cy - v[1]]
            im["rotacao_graus"] = r0 + h
            if not __import__("os").path.isabs(im["arquivo"]):
                im["arquivo"] = __import__("os").path.join(self.base_dir, im["arquivo"])
        if loc.get("dxf"):
            dx = loc["dxf"]
            un = {"m": 1.0, "cm": 0.01, "mm": 0.001}[dx.get("unidade", "m")]
            r0 = float(dx.get("rotacao_graus", 0))
            dx["ponto_centro_giro"] = (np.asarray(dx.get("ponto_centro_giro", [0, 0]), float)
                                       + _rz(r0) @ base / un).tolist()
            dx["rotacao_graus"] = r0 + h
        if loc.get("norte_graus") is not None:
            loc["norte_graus"] = float(loc["norte_graus"]) - h
        c["local"] = loc
        return c

    # ------------------------------------------------------------- verificações
    def lancas_mundo(self, i, giro, R):
        """(pé, ponta) da lança do guindaste i no referencial do local."""
        res, cfg_i, g = self.res[i], self.subs[i], self.gs[i]
        from .modelo import geo_cfg
        L = float(cfg_i["guindaste"]["comprimento_lanca_m"])
        px, pz = res.pe_lanca_x, float(geo_cfg(cfg_i)["pe_lanca_z"])
        th = math.acos(max(-1, min(1, (R - px) / L)))
        a = math.radians(giro)
        d = np.array([math.cos(a), math.sin(a), 0])
        piv = np.array([px * d[0], px * d[1], pz])
        tip = piv + L * np.array([math.cos(th) * d[0], math.cos(th) * d[1], math.sin(th)])
        R3 = _rz3(float(g.get("rumo_graus", 0)))
        b = np.array([*g["base"], 0.0])
        return R3 @ piv + b, R3 @ tip + b

    def _verificar(self):
        from .interferencias import dist_seg_seg
        best = (1e9, None)
        for P, r in self.amostras:
            segs = [self.lancas_mundo(i, *self.gancho_local(i, P, r)) for i in range(2)]
            dist, _, _ = dist_seg_seg(*segs[0], *segs[1])
            dist -= 2 * 0.45
            if dist < best[0]:
                best = (dist, (P, r))
        self.dist_lancas = best[0]
        ck = [Check("Distância entre as lanças (tandem)", fmt(best[0], 2, "m"), f"≥ {fmt(self.folga_lancas, 1)} m",
                    best[0] >= self.folga_lancas)]
        for i, r in enumerate(self.res):
            ck.append(Check(f"Utilização {self.gs[i]['id']} (tandem, CG ± {fmt(self.delta, 2)} m)",
                            fmt(r.utilizacao, 1, "%"), f"≤ {fmt(self.lim, 0)} %", r.utilizacao <= self.lim))
        self.checks = ck
        for r in self.res:
            r.memorial[:0] = list(self.memorial)
            r.checks += [c for c in ck if c.item.startswith("Distância")]
        for a in self.avisos:
            for r in self.res:
                r.memorial.append("ATENÇÃO: " + a)


# ============================================================================ cenas
def cena_mundo(tdm: Tandem, k):
    """Cena da posição k no referencial do local + info por guindaste (em coordenadas do local)."""
    from . import folhas as F
    from .geom import Scene
    sc = Scene()
    infos = []
    for i in range(2):
        cfg_i, res_i = tdm.subs[i], tdm.res[i]
        _, info = F.cena_posicao(cfg_i, res_i, cfg_i["posicoes"][k])
        part = Scene()
        if i == 0:
            part.add(info["resto"])
        for prt in info["partes"].values():
            part.add(prt)
        bib = getattr(res_i, "desenho", (None, {}))[0]
        if bib is not None:  # desenho real do guindaste nas vistas alinhadas (topo / lateral)
            gr = math.radians(info["giro"])
            for pre, nome_p, ex in (("CHASSI", "chassi", (1.0, 0.0, 0.0)),
                                    ("SUPER", "super", (math.cos(gr), math.sin(gr), 0.0))):
                if bib.tem(f"{pre}_TOPO") or bib.tem(f"{pre}_LATERAL"):
                    part.ancoras.append({"bib": bib, "prefixo": pre, "faces": list(info["partes"][nome_p].faces),
                                         "layer": "GUINDASTE", "p": np.zeros(3), "ex": np.array(ex)})
        g = tdm.gs[i]
        R3 = _rz3(float(g.get("rumo_graus", 0)))
        b = np.array([*g["base"], 0.0])
        part = part.transformed(R3, b)
        sc.add(part)
        w = {kk: (R3 @ np.asarray(info[kk]) + b) for kk in ("pivot", "tip", "hook")}
        w.update(base=b, R=info["R"], giro=info["giro"], hook_z=info["hook_z"], rumo=float(g.get("rumo_graus", 0)),
                 carga_vertices=[R3 @ p + b for p in info["carga_vertices"]])
        infos.append(w)
    return sc, infos


# ============================================================================ folhas
def folha_distribuicao(tdm: Tandem, folha_n, n_folhas, logo):
    from . import modelo as M
    from .desenho import A3, M_IN, Folha
    from .folhas import TITULO, vista, wrap
    from .geom import Scene, View

    cfg = tdm.cfg
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita="IÇAMENTO EM TANDEM — DISTRIBUIÇÃO DE CARGA", logo=logo)
    W, H = A3
    xm = W / 2
    ytop = H - M_IN - 17
    ymid = (ytop + M_IN) / 2 + 4
    f.line((M_IN, ymid), (xm, ymid), "MOLDURA")
    f.line((xm, M_IN + 18), (xm, ytop), "MOLDURA")
    carga, _ = M.carga_scene(cfg, np.zeros(3), 0)
    sc = Scene().add(carga)
    for r in tdm.res:
        sc.add(M.amarracao_scene(r.amarracao)).add(M.moitao_scene(r.amarracao.gancho))
    ang = math.degrees(math.atan2(tdm.u[1], tdm.u[0]))
    v = View.elevation(ang)
    T, k, _ = vista(f, sc, v, (M_IN, ymid, xm, ytop), "ELEVAÇÃO — EIXO ENTRE OS GANCHOS",
                    escalas=[25, 30, 40, 50, 75, 100, 125, 150])
    zcg = float(tdm.cg[2]) if len(tdm.cg) > 2 else 1.0
    cgp = T(v.p2((*tdm.cg[:2], zcg)))
    f.msp.add_circle(tuple(cgp), 2.4, dxfattribs={"layer": "COTAS"})
    f.line(cgp - [3.4, 0], cgp + [3.4, 0], "COTAS")
    f.line(cgp - [0, 3.4], cgp + [0, 3.4], "COTAS")
    f.text("CG", cgp[0] + 3, cgp[1] - 3.6, h=2.1, align="L", layer="COTAS")
    ga = T(v.p2((*tdm.G[0], 0)))
    gb = T(v.p2((*tdm.G[1], 0)))
    gc = T(v.p2((*tdm.cg[:2], 0)))
    y0 = min(ga[1], gb[1]) - 9
    for p in (ga, gb, gc):
        f.line((p[0], y0 - 2), (p[0], y0 + 2), "COTAS")
    lo, hi = sorted([ga, gc], key=lambda p: p[0])
    f.cota((lo[0], y0), (hi[0], y0), 0, f"a = {fmt(tdm.a, 2)} m")
    lo, hi = sorted([gc, gb], key=lambda p: p[0])
    f.cota((lo[0], y0), (hi[0], y0), 0, f"b = {fmt(tdm.d - tdm.a, 2)} m")
    for i, r in enumerate(tdm.res):
        hk = T(v.p2(r.amarracao.gancho + [0, 0, M.MOITAO_ALTURA]))
        f.arrow(hk + [0, 14], (0, 1))
        f.line(hk, hk + [0, 14], "COTAS")
        f.text(f"{tdm.gs[i]['id']}: {fmt(tdm.parcela_nominal[i] / 1000, 2)} t", hk[0], hk[1] + 17, h=2.4, align="C",
               layer="COTAS")
    f.arrow(cgp - [0, 14], (0, -1))
    f.line(cgp - [0, 3], cgp - [0, 14], "COTAS")
    f.text(f"W = {fmt(tdm.W / 1000, 2)} t", cgp[0] + 2, cgp[1] - 11, h=2.2, align="L", layer="COTAS")

    v = View.iso(ang - 60, 28)
    vista(f, sc, v, (M_IN, M_IN, xm, ymid), "AMARRAÇÃO — ISOMÉTRICA", escalas=[25, 30, 40, 50, 75, 100, 125, 150])

    # tabela
    x = xm
    hdr = ["", *[f"GUINDASTE {g['id']}" for g in tdm.gs]]
    linhas = [hdr,
              ["EQUIPAMENTO", *[s["guindaste"].get("modelo", "") for s in tdm.subs]],
              ["PONTOS DE IÇAMENTO", *[", ".join(str(p + 1) for p in g["pontos"]) for g in tdm.gs]],
              ["PARCELA NOMINAL (kg)", *[f"{fmt(p, 0)} ({fmt(100 * p / tdm.W, 1)} %)" for p in tdm.parcela_nominal]],
              [f"PARCELA C/ CG ± {fmt(tdm.delta, 2)} m (kg)", *[fmt(p, 0) for p in tdm.parcela_projeto]],
              ["MOITÃO + ACESSÓRIOS (kg)", *[fmt(r.peso_moitao + r.peso_acessorios, 0) for r in tdm.res]],
              ["TOTAL NO GANCHO (kg)", *[fmt(r.peso_total, 0) for r in tdm.res]],
              ["RAIO MÁX. NO CAMINHO (m)", *[fmt(s["operacao"]["raio_max_m"], 2) for s in tdm.subs]],
              ["LANÇA (m) / ÂNGULO", *[f"{fmt(s['guindaste']['comprimento_lanca_m'], 1)} / {fmt(r.angulo_lanca, 1)}°"
                                       for s, r in zip(tdm.subs, tdm.res)]],
              ["CAPACIDADE NO RAIO (kg)", *[fmt(r.capacidade_raio, 0) for r in tdm.res]],
              ["UTILIZAÇÃO", *[f"{fmt(r.utilizacao, 1)} % (≤ {fmt(tdm.lim, 0)} %)" for r in tdm.res]]]
    y = f.tabela(x, ytop, [70, 64, 64], linhas, titulo="DISTRIBUIÇÃO DE CARGA ENTRE OS GUINDASTES", h=5.4,
                 txt_h=1.9, aligns=["L", "C", "C"])
    from .calc import status
    y = f.tabela(x, y, [100, 40, 30, 28], [[c.item, c.valor, c.limite, status(c.ok)[0]] for c in tdm.checks],
                 titulo="VERIFICAÇÕES DO TANDEM", h=5.0, txt_h=1.9, aligns=["L", "C", "C", "C"])
    y -= 5
    f.text("MEMORIAL", x + 2, y, h=2.4, align="L")
    y -= 5
    notas = list(tdm.memorial) + [
        f"Menor distância entre as lanças em todo o movimento: {fmt(tdm.dist_lancas, 2)} m (lanças como cápsulas de "
        "0,45 m).",
        "Movimento amostrado com a pose da peça interpolada entre as posições; a capacidade é a do maior raio do "
        "caminho, pela regra conservadora da tabela.",
        "Ganchos sobre o centro de cada grupo de pontos: cabos de carga verticais. Inclinação dos cabos durante o "
        "movimento cria esforço lateral na lança — não permitido.",
    ] + [f"ATENÇÃO: {a}" for a in tdm.avisos]
    for s in notas:
        for ln in wrap(s, 105):
            f.text(ln, x + 2, y, h=1.9, align="L", layer="NOK" if s.startswith("ATENÇÃO") else "TEXTO")
            y -= 3.3
        y -= 0.6
    return f


def folha_posicao(tdm: Tandem, k, folha_n, n_folhas, logo, analises=None):
    from . import local as LC
    from .desenho import A3, M_IN, Folha
    from .folhas import TITULO, circulo_raio, vista
    from .geom import Scene, View, render

    cfg = tdm.cfg
    pos = tdm.posicoes[k]
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita=f"POSIÇÃO: {pos['nome'].upper()}", logo=logo)
    W, H = A3
    xm = W / 2
    ytop = H - M_IN - 17
    ymid = (ytop + M_IN) / 2 + 4
    f.line((M_IN, ymid), (xm, ymid), "MOLDURA")
    f.line((xm, M_IN + 18), (xm, ytop), "MOLDURA")
    sc, infos = cena_mundo(tdm, k)
    # topo
    v = View.top()
    circ = Scene()
    for inf in infos:
        circ.add(circulo_raio(inf["R"]).transformed(np.eye(3), inf["base"]))
    caixa = (M_IN, ymid, xm, ytop)
    from .interferencias import obstaculos_scene
    T, kk, _ = vista(f, Scene().add(sc).add(obstaculos_scene(cfg)), v, caixa, "VISTA DE TOPO",
                     extra_ext=render(circ, v),
                     fundo=lambda T, k_: LC.desenha_fundo(f, cfg, tdm.base_dir, T, k_, caixa))
    for o in (cfg.get("interferencias") or {}).get("obstaculos", []):
        po = T(o["pos"][:2])
        if caixa[0] + 10 < po[0] < caixa[2] - 10 and caixa[1] + 5 < po[1] < caixa[3] - 10:
            f.text(o["nome"].upper(), po[0], po[1] + 2.5, h=2.0, align="C")
    for i, inf in enumerate(infos):
        c = T(inf["base"][:2])
        hk = T(inf["hook"][:2])
        f.msp.add_circle(tuple(c), inf["R"] * kk, dxfattribs={"layer": "RAIO"})
        f.line(c, hk, "COTAS")
        f.arrow(hk, hk - c)
        m = c + (hk - c) * 0.55
        ang = math.degrees(math.atan2(*(hk - c)[::-1]))
        if ang > 90 or ang < -90:
            ang += 180
        nrm = np.array([-math.sin(math.radians(ang)), math.cos(math.radians(ang))])
        p = m + nrm * 4
        f.text(f"R{tdm.gs[i]['id']} = {fmt(inf['R'], 2)} m", p[0], p[1], h=2.2, align="C", layer="COTAS", rot=ang)
        hd = math.radians(inf["rumo"])
        pl = T(inf["base"][:2] + 11.0 * np.array([math.cos(hd), math.sin(hd)]))
        f.text(tdm.gs[i].get("nome", tdm.gs[i]["id"]).upper(), pl[0], pl[1] + 3, h=2.2, align="C")
        if analises:
            f.msp.add_circle(tuple(c), analises[i].raio_cauda * kk, dxfattribs={"layer": "ISOLAMENTO"})
    LC.seta_norte(f, cfg, caixa[2] - 12, caixa[3] - 16)
    # elevação perpendicular ao eixo entre os guindastes
    b0, b1 = infos[0]["base"], infos[1]["base"]
    ang = math.degrees(math.atan2(b1[1] - b0[1], b1[0] - b0[0]))
    v = View.elevation(ang)
    T, kk, _ = vista(f, sc, v, (M_IN, M_IN, xm, ymid), "ELEVAÇÃO")
    for i, inf in enumerate(infos):
        piv, tip = T(v.p2(inf["pivot"])), T(v.p2(inf["tip"]))
        bang = math.degrees(math.atan2(tip[1] - piv[1], tip[0] - piv[0]))
        a0, a1 = (0, bang) if bang <= 90 else (bang, 180)
        f.cota_angulo(piv, 14, a0, a1, f"{fmt(math.degrees(math.atan2(inf['tip'][2] - inf['pivot'][2], np.hypot(*(inf['tip'][:2] - inf['pivot'][:2])))), 1)}°")
        hp = T(v.p2(inf["hook"]))
        lado = 1 if hp[0] >= piv[0] else -1  # rótulo do lado oposto à lança, acima do moitão
        f.text(f"{tdm.gs[i]['id']}: gancho {fmt(inf['hook_z'], 1)} m", hp[0] + 2 * lado, hp[1] + 9,
               h=2.0, align="L" if lado > 0 else "R", layer="COTAS")
    xs = [T(v.p2(p))[0] for inf in infos for p in (inf["base"] + [-8, 0, 0], inf["base"] + [8, 0, 0])]
    f.line((min(xs) - 5, T((0, 0))[1]), (max(xs) + 5, T((0, 0))[1]), "SOLO")
    # isométrica
    v = View.iso(ang - 120, 30)
    vista(f, sc, v, (xm, M_IN + 18, W - M_IN, ytop), "VISTA ISOMÉTRICA")
    ap = pos.get("apoio", {"tipo": "solo"})
    nota = {"carreta": "PEÇA SOBRE A PRANCHA", "bloco": "PEÇA SOBRE BLOCO/BERÇO", "solo": "PEÇA NO SOLO"}[ap["tipo"]]
    txt = " — ".join(f"{tdm.gs[i]['id']}: R {fmt(inf['R'], 2)} m, giro {fmt(inf['giro'], 0)}°"
                     for i, inf in enumerate(infos))
    f.text(f"{nota} — {txt}", xm + 3, M_IN + 21.5, h=2.0, align="L", width=W - M_IN - xm - 6)
    return f


def folha_locacao(tdm: Tandem, analises, folha_n, n_folhas, logo):
    from shapely import affinity
    from shapely.ops import unary_union

    from . import local as LC
    from .calc import status
    from .desenho import A3, M_IN, Folha
    from .folhas import TITULO, vista, wrap
    from .folhas_extra import _poly_mm
    from .geom import Scene, View

    cfg = tdm.cfg
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita="PLANTA DE LOCAÇÃO, INTERFERÊNCIAS E ISOLAMENTO",
              logo=logo)
    W, H = A3
    ytop = H - M_IN - 17
    xr = W - M_IN - 132
    f.line((xr, M_IN + 18), (xr, ytop), "MOLDURA")
    caixa = (M_IN, M_IN + 18, xr, ytop)
    sc, infos = cena_mundo(tdm, 0)
    from .interferencias import obstaculos_scene
    sc.add(obstaculos_scene(cfg))
    for k in range(1, len(tdm.posicoes)):
        s2, _ = cena_mundo(tdm, k)
        # só a peça/apoio das demais posições
        n0 = len(sc.faces)
        sc.add(Scene())
        sc.faces += [fc for fc in s2.faces if fc.layer in ("CARGA", "CARRETA", "ACESSORIOS")]
        del n0
    isos = []
    for i, an in enumerate(analises):
        g = tdm.gs[i]
        p = affinity.rotate(an.isolamento, float(g.get("rumo_graus", 0)), origin=(0, 0))
        isos.append(affinity.translate(p, *g["base"]))
    iso = unary_union(isos)
    mn, mx = np.array(iso.bounds[:2]), np.array(iso.bounds[2:])
    v = View.top()
    T, k, _ = vista(f, sc, v, caixa, "PLANTA DE LOCAÇÃO", extra_ext=[("seg", mn, mx, "ISOLAMENTO")],
                    fundo=lambda T, k_: LC.desenha_fundo(f, cfg, tdm.base_dir, T, k_, caixa))
    _poly_mm(f, iso, T, "ISOLAMENTO")
    p = T((iso.bounds[0], iso.bounds[1]))
    f.text(f"ÁREA DE ISOLAMENTO ≈ {fmt(iso.area, 0)} m²", p[0], p[1] - 4, h=2.3, align="L", layer="ISOLAMENTO")
    for i, an in enumerate(analises):
        c = T(np.asarray(tdm.gs[i]["base"], float))
        f.msp.add_circle(tuple(c), an.raio_cauda * k, dxfattribs={"layer": "ISOLAMENTO"})
        f.text(tdm.gs[i]["id"], c[0], c[1] + 3, h=3, align="C", layer="COTAS")
    # trajetória dos ganchos
    for i in range(2):
        pts = [T(P + _rz(r) @ tdm.G[i]) for P, r in tdm.amostras]
        f.msp.add_lwpolyline([tuple(q) for q in pts], dxfattribs={"layer": "RAIO"})
    for j, pos in enumerate(tdm.posicoes, 1):
        P, _ = tdm.pose(pos)
        q = T(P)
        f.text(f"P{j}", q[0] + 2, q[1] + 2, h=2.6, align="L", layer="COTAS")
    LC.seta_norte(f, cfg, xr - 14, ytop - 18)
    # tabela
    linhas = []
    for i, an in enumerate(analises):
        for r in an.resultados:
            linhas.append([f"{tdm.gs[i]['id']}: {r.nome.upper()}", r.tipo.upper(), fmt(r.distancia, 2),
                           "—" if r.exigido is None else fmt(r.exigido, 2), status(r.ok)[0]])
    linhas.append(["LANÇA A × LANÇA B", "TANDEM", fmt(tdm.dist_lancas, 2), fmt(tdm.folga_lancas, 2),
                   status(tdm.dist_lancas >= tdm.folga_lancas)[0]])
    y = f.tabela(xr, ytop, [44, 22, 22, 22, 22], [["ELEMENTO", "TIPO", "DIST. m", "EXIG. m", "SITUAÇÃO"]] + linhas,
                 titulo="INTERFERÊNCIAS", h=4.6, txt_h=1.8, aligns=["L", "C", "C", "C", "C"])
    notas = [f"Raio de cauda: {', '.join(tdm.gs[i]['id'] + ' ' + fmt(an.raio_cauda, 2) + ' m' for i, an in enumerate(analises))} "
             "— manter livre em 360°.",
             f"Área de isolamento: envoltória dos dois guindastes, lanças e peça em todo o movimento + folga "
             f"≈ {fmt(iso.area, 0)} m².",
             "Linhas tracejadas: trajetória dos ganchos entre as posições (movimento coordenado).",
             "Locação dos guindastes, prancha e área a CONFIRMAR em visita técnica (solo, acessos, redes)."]
    y -= 4
    f.text("NOTAS", xr + 2, y, h=2.4, align="L")
    y -= 4.5
    for s in notas:
        for ln in wrap(s, 70):
            f.text(ln, xr + 2, y, h=1.9, align="L")
            y -= 3.3
        y -= 0.8
    return f, iso


# ============================================================================ geração
def folha_detalhes_tandem(tdm: Tandem, folha_n, n_folhas, logo):
    """Patolamento e amarração dos dois guindastes numa folha só (padrão PMC TSL)."""
    from .desenho import A3, M_IN, Folha
    from .folhas import TITULO, _det_amarracao, _det_patola

    f = Folha()
    f.moldura(TITULO, tdm.cfg, folha_n, n_folhas, titulo_direita="DETALHE DE PATOLAMENTO E AMARRAÇÃO", logo=logo)
    W, H = A3
    xm = W / 2
    ytop = H - M_IN - 17
    ymid = (ytop + M_IN) / 2 + 4
    f.line((M_IN, ymid), (W - M_IN, ymid), "MOLDURA")
    f.line((xm, M_IN + 18), (xm, ytop), "MOLDURA")
    caixas = [(ymid, ytop, ymid, ytop), (M_IN, ymid, M_IN + 18, ymid)]
    for i in range(2):
        nome = tdm.gs[i].get("nome", f"Guindaste {tdm.gs[i]['id']}").upper()
        yl0, yl1, yr0, yr1 = caixas[i]
        _det_patola(f, tdm.subs[i], tdm.res[i], M_IN, yl0, xm, yl1, f"{nome} — PATOLA")
        _det_amarracao(f, tdm.subs[i], tdm.res[i], xm, yr0, W - M_IN, yr1, f"{nome} — AMARRAÇÃO")
    return f


def gerar(cfg, base_dir, outdir, logo, librecad=False):
    import os

    from . import blocos
    from . import folhas as F
    from . import folhas_extra as FX
    from .classificacao import classificar
    from .gerar import pdf_ezdxf, pdf_librecad
    from .interferencias import analisar
    from .modelo import MOITAO_ALTURA

    tdm = Tandem(cfg, base_dir)
    analises = []
    for i in range(2):
        c, r = tdm.subs[i], tdm.res[i]
        r.desenho = (None, {})
        if c["guindaste"].get("desenho") or (r.tabela_carga is not None and r.tabela_carga.desenho):
            r.desenho = blocos.carregar(c, base_dir, r.tabela_carga)
        folga = min(F.cena_posicao(c, r, p)[1]["tip"][2] - 0.42 - (F.cena_posicao(c, r, p)[1]["hook_z"] + MOITAO_ALTURA)
                    for p in c["posicoes"])
        lim = float(c["operacao"].get("folga_min_moitao_m", 1.0))
        r.checks.append(Check("Folga moitão × cabeça da lança", fmt(folga, 2, "m"), f"≥ {fmt(lim, 1)} m", folga >= lim))
        an = analisar(c, r, c["posicoes"], lambda pos, c=c, r=r: F.cena_posicao(c, r, pos))
        for x in an.resultados:
            rot = {"obstáculo": "Interferência", "cauda": "Raio de cauda ×", "base": "Base ×",
                   "rede": "Rede elétrica"}[x.tipo]
            r.checks.append(Check(f"{rot} {x.nome}", fmt(x.distancia, 2, "m"),
                                  "informar (NR-10)" if x.tipo == "rede" and x.exigido is None
                                  else (f"≥ {fmt(x.exigido, 2)} m" if x.tipo != "base" else "> 0"), x.ok))
        r.analise = an
        r.classificacao = classificar(c, r, an)
        analises.append(an)
    crit = any(r.classificacao[0] for r in tdm.res)
    motivos = []
    for r in tdm.res:
        for m in r.classificacao[1]:
            if m not in motivos:
                motivos.append(m)

    compacto = str(tdm.t.get("folhas", "compacto")).lower() == "compacto"
    if compacto:  # padrão PMC TSL: dados × 2, posições, detalhes, considerações
        n = 2 + len(tdm.posicoes) + 1 + 1
    else:
        n = 2 + 1 + len(tdm.posicoes) + 1 + 2 + 2 + 2
    sheets = []
    k = 0
    iso = None

    def nx():
        nonlocal k
        k += 1
        return k
    for i in range(2):
        sheets.append(F.folha_dados(tdm.subs[i], tdm.res[i], nx(), n, logo))
    if not compacto:
        sheets.append(folha_distribuicao(tdm, nx(), n, logo))
    for j in range(len(tdm.posicoes)):
        sheets.append(folha_posicao(tdm, j, nx(), n, logo, analises))
    pior = max(tdm.res, key=lambda r: r.utilizacao)
    if compacto:
        sheets.append(folha_detalhes_tandem(tdm, nx(), n, logo))
    else:
        fl, iso = folha_locacao(tdm, analises, nx(), n, logo)
        sheets.append(fl)
        for i in range(2):
            sheets.append(FX.folha_alcance(tdm.subs[i], tdm.res[i], analises[i], tdm.subs[i]["posicoes"], nx(), n, logo))
        for i in range(2):
            sheets.append(F.folha_detalhes(tdm.subs[i], tdm.res[i], nx(), n, logo))
        sheets.append(FX.folha_checklist(cfg, pior, crit, motivos, nx(), n, logo, itens_extra=ITENS_TANDEM))
    sheets.append(F.folha_consideracoes(cfg, pior, nx(), n, logo))

    os.makedirs(outdir, exist_ok=True)
    nome = cfg["plano"]["numero"].replace("/", "-")
    pdf = os.path.join(outdir, f"{nome}.pdf")
    pdf_ezdxf([s.doc for s in sheets], pdf)
    dxfs = []
    for j, s in enumerate(sheets, 1):
        p = os.path.join(outdir, f"{nome}_folha{j:02d}.dxf")
        s.salvar(p)
        dxfs.append(p)
    if librecad:
        pdf_librecad(dxfs, os.path.join(outdir, f"{nome}_librecad.pdf"))

    print(f"Plano {cfg['plano']['numero']} — TANDEM — {len(sheets)} folhas")
    for s in tdm.memorial:
        print("  ", s)
    from .calc import status
    for i, r in enumerate(tdm.res):
        print(f"Guindaste {tdm.gs[i]['id']} ({tdm.subs[i]['guindaste'].get('modelo', '')}):")
        for c in r.checks:
            print(f"   [{status(c.ok)[0]:^6}] {c.item}: {c.valor} (limite {c.limite})")
    for c in tdm.checks:
        print(f"   [{status(c.ok)[0]:^6}] {c.item}: {c.valor} (limite {c.limite})")
    print("Classificação:", "CRÍTICO" if crit else "ROTINA", *(f"\n   - {m}" for m in motivos))
    print("Arquivos:", pdf, *dxfs, sep="\n   ")
    tdm.classificacao = (crit, motivos)
    tdm.iso = iso
    return tdm
