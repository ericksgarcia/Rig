"""Montagem das folhas do plano (A3 paisagem)."""
from __future__ import annotations

import math
import textwrap

import numpy as np

from . import blocos as B
from . import modelo as M
from .calc import Check, fmt, status
from .desenho import A3, M_IN, Folha
from .geom import Scene, View, extents2d, hidden_line, render

ESCALAS = [10, 20, 25, 50, 75, 100, 125, 150, 200, 250, 300, 400, 500]
TITULO = "PLANO DE MOVIMENTAÇÃO DE CARGA"


# ----------------------------------------------------------------------------
# cenas
# ----------------------------------------------------------------------------
def cena_posicao(cfg, res, pos):
    op = cfg["operacao"]
    R = float(pos.get("raio_m", op["raio_max_m"]))
    if abs(R - float(op["raio_max_m"])) > 1e-6:  # posição em outro raio: ângulo da lança próprio
        import copy
        L = float(cfg["guindaste"]["comprimento_lanca_m"])
        res = copy.copy(res)
        res.angulo_lanca = math.degrees(math.acos(max(-1.0, min(1.0, (R - res.pe_lanca_x) / L))))
    giro = float(pos["giro_graus"])
    a = math.radians(giro)
    hook_xy = np.array([R * math.cos(a), R * math.sin(a)])
    apoio = pos.get("apoio", {"tipo": "solo"})
    rot = float(pos.get("rot_carga_graus", giro + 90))
    am = res.amarracao
    c_l = am.gancho[:2]
    Rz = np.array([[math.cos(math.radians(rot)), -math.sin(math.radians(rot))],
                   [math.sin(math.radians(rot)), math.cos(math.radians(rot))]])
    org_xy = hook_xy - Rz @ c_l
    base_z = 0.0
    sc = Scene()
    if apoio["tipo"] == "carreta":
        base_z = float(apoio.get("altura_prancha_m", 1.5))
        sc.add(M.carreta_scene(apoio, np.array([*org_xy, base_z]), float(apoio.get("rot_graus", rot))))
    elif apoio["tipo"] == "bloco":
        dx, dy, dz = apoio["dim"]
        from .geom import box, rot_z
        b = box((-dx / 2, -dy / 2, 0), (dx, dy, dz), M.L_CAR)
        b.transformed(rot_z(rot), (org_xy[0], org_xy[1], 0))
        sc.add(b)
        base_z = float(dz)
    origem = np.array([org_xy[0], org_xy[1], base_z])
    carga, pts_w = M.carga_scene(cfg, origem, rot)
    hook_z = float(origem[2] + am.gancho[2])
    sup, info = M.superestrutura_scene(cfg, res, giro, hook_z)
    bib, malhas = getattr(res, "desenho", (None, {}))
    partes = {"chassi": Scene(), "patolamento": Scene(), "super": Scene(), "lanca": Scene(), "moitao": Scene()}
    for fc in M.chassi_scene(cfg).faces:
        partes["patolamento" if fc.layer == M.L_SOLO else "chassi"].faces.append(fc)
    for fc in sup.faces:
        {M.L_GUI: partes["super"], M.L_LAN: partes["lanca"]}.get(fc.layer, partes["moitao"]).faces.append(fc)
    sc.wires += sup.wires
    # malhas 3D reais substituem o modelo paramétrico
    from .geom import rot_z
    if "chassi" in malhas:
        partes["chassi"] = B.malha_scene(*malhas["chassi"], M.L_GUI)
    if "superestrutura" in malhas:
        partes["super"] = B.malha_scene(*malhas["superestrutura"], M.L_GUI, R=rot_z(giro))
    if "moitao" in malhas:
        partes["moitao"] = B.malha_scene(*malhas["moitao"], M.L_ACESS, t=info["hook"])
    from .interferencias import obstaculos_scene
    sc.add(carga)
    partes["amarracao"] = M.amarracao_scene(am, rot, origem)
    verts = {tuple(np.round(p, 4)) for fc in carga.faces for p in fc.pts}
    info.update(hook_z=hook_z, base_z=base_z, pts=pts_w, giro=giro, R=R, partes=partes, resto=sc,
                obstaculos=obstaculos_scene(cfg),
                carga_vertices=[np.array(v) for v in verts])
    full = Scene()
    full.wires = list(sc.wires)
    full.faces = list(sc.faces)
    full.ancoras = list(sc.ancoras)
    for prt in partes.values():
        full.add(prt)
    return full, info


def cena_sem(info, excluir=(), lanca_ate=None, obstaculos=True):
    """Cena da posição sem as partes substituídas por blocos DXF."""
    sc = Scene()
    sc.faces, sc.wires = list(info["resto"].faces), list(info["resto"].wires)
    sc.ancoras = list(getattr(info["resto"], "ancoras", []))
    if obstaculos:
        sc.add(info["obstaculos"])
    for nome, prt in info["partes"].items():
        if nome in excluir:
            continue
        if nome == "lanca" and lanca_ate is not None:
            piv, u = np.asarray(info["pivot"]), np.asarray(info["u"])
            lo, hi = lanca_ate
            fs = [fc for fc in prt.faces
                  if not ((lo is not None and ((fc.pts - piv) @ u).max() <= lo + 0.01)
                          or (hi is not None and ((fc.pts - piv) @ u).min() >= hi - 0.01))]
            sc.faces += fs
        else:
            sc.add(prt)
    return sc


def blocos_vista(cfg, res, info, tipo):
    """Decide quais blocos usar numa vista ('topo' ou 'lateral'). Retorna (excluir, lanca_ate, inserir(f,T,k))."""
    bib, _ = getattr(res, "desenho", (None, {}))
    if bib is None:
        return (), None, lambda f, T, k, v: None
    g = info["giro"]
    th = res.angulo_lanca
    L = float(cfg["guindaste"]["comprimento_lanca_m"])
    lr = float(M.geo_cfg(cfg)["lanca_retraida_m"])
    excluir, ins = [], []
    lo = hi = None
    suf = "TOPO" if tipo == "topo" else "LATERAL"
    if tipo == "topo":
        if bib.tem("CHASSI_TOPO"):
            excluir.append("chassi"); ins.append(("CHASSI_TOPO", (0, 0, 0), 0.0, 1, 1))
        if bib.tem("SUPER_TOPO"):
            excluir.append("super"); ins.append(("SUPER_TOPO", (0, 0, 0), g, 1, 1))
        c = math.cos(math.radians(th))
        if bib.tem("LANCA_BASE_TOPO"):
            lo = bib.comprimento_base() or lr
            ins.append(("LANCA_BASE_TOPO", info["pivot"], g, c, 1))
        if bib.tem("LANCA_PONTA_TOPO"):
            hi = L - 0.7
            ins.append(("LANCA_PONTA_TOPO", info["tip"], g, c, 1))
    else:
        cg = -math.cos(math.radians(g))   # componente do eixo do chassi na direita da vista
        if bib.tem("CHASSI_LATERAL") and abs(cg) >= math.cos(math.radians(15)):
            excluir.append("chassi"); ins.append(("CHASSI_LATERAL", (0, 0, 0), 0.0, math.copysign(1, cg), 1))
        if bib.tem("SUPER_LATERAL"):
            excluir.append("super"); ins.append(("SUPER_LATERAL", (0, 0, 0), 0.0, -1, 1))
        if bib.tem("LANCA_BASE_LATERAL"):
            lo = bib.comprimento_base() or lr
            ins.append(("LANCA_BASE_LATERAL", info["pivot"], 180 - th, 1, -1))
        if bib.tem("LANCA_PONTA_LATERAL"):
            hi = L - 0.7
            ins.append(("LANCA_PONTA_LATERAL", info["tip"], 180 - th, 1, -1))
        if bib.tem("MOITAO_LATERAL"):
            excluir.append("moitao"); ins.append(("MOITAO_LATERAL", info["hook"], 0.0, 1, 1))

    def inserir(f, T, k, v):
        for nome, p3, rot, sx, sy in ins:
            layer = "LANCA" if nome.startswith("LANCA") else ("ACESSORIOS" if nome.startswith("MOITAO") else "GUINDASTE")
            bib.inserir(f, nome, T(v.p2(p3)), k, rot, sx, sy, layer)
    return tuple(excluir), (lo, hi) if (lo or hi) else None, inserir


def circulo_raio(R, z=0.02, n=96):
    sc = Scene()
    pts = [(R * math.cos(2 * math.pi * i / n), R * math.sin(2 * math.pi * i / n), z) for i in range(n)]
    sc.polyline(pts, "RAIO", closed=True, max_seg=1.0)
    return sc


# ----------------------------------------------------------------------------
# utilidades de layout
# ----------------------------------------------------------------------------
def encaixar(itens, caixa, margem=8.0, escalas=ESCALAS):
    (mn, mx) = extents2d(itens)
    w, h = (mx - mn)
    x0, y0, x1, y1 = caixa
    for s in escalas:
        k = 1000.0 / s
        if w * k <= (x1 - x0 - 2 * margem) and h * k <= (y1 - y0 - 2 * margem - 6):
            break
    centro_caixa = np.array([(x0 + x1) / 2, (y0 + y1) / 2 - 3])
    ref = (mn + mx) / 2
    return s, k, centro_caixa, ref


def _clip_seg(a, b, x0, y0, x1, y1):
    """Liang–Barsky: recorta o segmento ab (mm) na caixa; None se fora."""
    a, b = np.asarray(a, float), np.asarray(b, float)
    d = b - a
    t0, t1 = 0.0, 1.0
    for p, q in ((-d[0], a[0] - x0), (d[0], x1 - a[0]), (-d[1], a[1] - y0), (d[1], y1 - a[1])):
        if abs(p) < 1e-12:
            if q < 0:
                return None
        else:
            t = q / p
            if p < 0:
                t0 = max(t0, t)
            else:
                t1 = min(t1, t)
    if t0 > t1:
        return None
    return a + d * t0, a + d * t1


def vista(f: Folha, sc: Scene, view: View, caixa, titulo, escalas=ESCALAS, extra_ext=None, fundo=None,
          depois=None, ignorar_ext=("REDE", "OBSTACULO")):
    """Desenha a cena na caixa. fundo(T, k) é chamado antes (imagem/planta do local) e
    depois(T, k) após as linhas (blocos DXF). Camadas em ignorar_ext não definem a escala
    (redes e obstáculos distantes) e são recortadas pela caixa."""
    # blocos DXF reais (ex.: carga) no lugar do modelo 3D quando a vista está alinhada
    trocas = []
    for a in getattr(sc, "ancoras", []):
        esc = B.escolher_bloco_carga(a["bib"], view, a["ex"], prefixo=a.get("prefixo", "CARGA"))
        if esc:
            trocas.append((a, esc))
    if trocas:
        tirar = {a["layer"] for a, _ in trocas if "faces" not in a}       # por camada (carga)
        tirar_id = {id(fc) for a, _ in trocas for fc in a.get("faces", ())}  # por face (partes do guindaste)
        sc2 = Scene()
        sc2.faces = [fc for fc in sc.faces if fc.layer not in tirar and id(fc) not in tirar_id]
        sc2.wires = list(sc.wires)
        sc = sc2
    itens = hidden_line(render(sc, view))
    base = [it for it in itens if it[-1] not in ignorar_ext] or itens
    if trocas:  # extensão do bloco entra no enquadramento
        from ezdxf import bbox as _bb
        for a, (nome, rot, sx) in trocas:
            ext = _bb.extents(a["bib"].src.blocks[a["bib"].nomes[nome]])
            if ext.has_data:
                e = a["bib"].escala
                c, s_ = math.cos(math.radians(rot)), math.sin(math.radians(rot))
                p0 = view.p2(a["p"])
                cant = [(x * e * sx, y * e) for x in (ext.extmin.x, ext.extmax.x) for y in (ext.extmin.y, ext.extmax.y)]
                pts = [p0 + np.array([x * c - y * s_, x * s_ + y * c]) for x, y in cant]
                for q0, q1 in zip(pts, pts[1:] + pts[:1]):
                    base = base + [("wire", q0, q1, "EXT")]
    ext_itens = base if extra_ext is None else base + extra_ext
    s, k, o, ref = encaixar(ext_itens, caixa, escalas=escalas)
    o, ref = np.asarray(o, float), np.asarray(ref, float)
    T = lambda p: o + (np.asarray(p, float) - ref) * k
    if fundo:
        fundo(T, k)
    cx0, cy0, cx1, cy1 = caixa[0] + 1, caixa[1] + 1, caixa[2] - 1, caixa[3] - 7
    for it in itens:
        if it[0] == "face":
            f.desenha_itens([it], o, k, ref)
            continue
        _, a, b, layer = it
        c = _clip_seg(T(a), T(b), cx0, cy0, cx1, cy1)
        if c is not None:
            f.line(c[0], c[1], layer)
    for a, (nome, rot, sx) in trocas:
        a["bib"].inserir(f, nome, T(view.p2(a["p"])), k, rot, sx, 1.0, a["layer"])
    if depois:
        depois(T, k)
    f.text(f"{titulo}  —  ESC. 1:{s}", caixa[0] + 2.5, caixa[3] - 4, h=2.5, align="L")
    return T, k, view


def wrap(s, n):
    return textwrap.wrap(s, n) or [""]


# ----------------------------------------------------------------------------
# folha 1 — dados e cálculos
# ----------------------------------------------------------------------------
def sufixo(cfg):
    """No tandem, cada folha por guindaste leva o nome dele no título."""
    t = cfg.get("_tandem")
    return f" — {t['nome'].upper()}" if t else ""


def folha_dados(cfg, res, folha_n, n_folhas, logo):
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita="DADOS TÉCNICOS E MEMORIAL" + (sufixo(cfg) or " DE CÁLCULO"),
              logo=logo)
    g, op, ac, pt, p = cfg["guindaste"], cfg["operacao"], cfg["acessorios"], cfg["patolamento"], cfg["plano"]
    W, H = A3
    xm = W / 2
    x = M_IN
    cols = [80, 62, 56]
    y = H - M_IN - 17
    bx, by = g["base_apoio_m"]
    lg = ac["lingas"]
    t1 = [
        ["EQUIPAMENTO:", g["modelo"], ""],
        ["CAPACIDADE NOMINAL:", fmt(g["capacidade_nominal_t"], 0), "TONELADAS"],
        ["BASE DE APOIO:", f"{fmt(bx, 2)} x {fmt(by, 2)}", "METROS"],
        ["CONTRAPESO:", fmt(g["contrapeso_t"], 1), "TONELADAS"],
        ["COMPRIMENTO DE LANÇA:", fmt(g["comprimento_lanca_m"], 1), "METROS"],
        ["ACESSÓRIO (JIB):", g.get("acessorio", "N/A"), "METROS" if g.get("acessorio", "N/A") != "N/A" else ""],
        ["PESO DO MOITÃO:", fmt(g["moitao"]["peso_kg"], 0), "KG"],
        ["CAPACIDADE DO MOITÃO:", fmt(g["moitao"]["capacidade_t"], 0), "TONELADAS"],
        ["NÚMERO DE ROLDANAS:", str(g["moitao"]["roldanas"]), "UNIDADES"],
        ["CAPACIDADE POR PERNA DE CABO:", fmt(g["cabo"]["capacidade_perna_kg"], 0), "KG"],
        ["Nº DE PASSADAS DE CABO:", str(g["cabo"]["passadas"]), "PASSADAS"],
        ["ÂNGULO DA LANÇA:", fmt(res.angulo_lanca, 1), "GRAUS"],
    ]
    y = f.tabela(x, y, cols, t1, titulo="1- CONFIGURAÇÃO DO EQUIPAMENTO")
    t2 = [
        ["RAIO MÁXIMO DE TRABALHO:", fmt(op["raio_max_m"], 2), "METROS"],
        ["RAIO MÍNIMO DE TRABALHO:", fmt(op["raio_min_m"], 2), "METROS"],
        ["CAPACIDADE NO RAIO MÁXIMO:", fmt(res.capacidade_raio_max, 0), "KG"],
        ["CAPACIDADE NO RAIO MÍNIMO:", fmt(res.capacidade_raio_min, 0), "KG"],
        ["FONTE DA CAPACIDADE:", res.fonte_capacidade, ""],
        (["PARCELA DA PEÇA NESTE GUINDASTE:", f"{fmt(res.peso_peca, 1)}  (de {fmt(cfg['carga']['peso_total_peca_kg'], 0)})",
          "KG"] if cfg.get("_tandem") else ["PESO DA PEÇA:", fmt(res.peso_peca, 1), "KG"]),
        ["PESO MOITÃO + CABO + ACESSÓRIOS:", fmt(res.peso_moitao + res.peso_cabo + res.peso_acessorios, 1), "KG"],
        ["PESO TOTAL A SER MOVIMENTADO:", f"{fmt(res.peso_total, 1)}  ({fmt(res.peso_total / 1000, 1)} t)", "KG"],
        ["TAXA DE UTILIZAÇÃO:", fmt(res.utilizacao, 1), "%"],
        ["FATOR DE SEGURANÇA (MARGEM):", fmt(res.margem, 1), "%"],
        ["CLASSIFICAÇÃO DO IÇAMENTO:", ("CRÍTICO" if res.classificacao[0] else "ROTINA")
         if getattr(res, "classificacao", None) else "—", ""],
        ["ÁREA EXPOSTA AO VENTO (Ap × cw):", f"{fmt(res.area_vento, 1)} m²  ({fmt(res.razao_area, 2)} m²/t)", ""],
        ["VENTO ADMISSÍVEL (TABELA / CORRIGIDO):", f"{fmt(res.vento_tabela, 1)} / {fmt(res.vento_admissivel, 1)}", "M/S"],
    ]
    y = f.tabela(x, y, cols, t2, titulo="2- CONDIÇÕES OPERACIONAIS")
    man = ac.get("manilhas") or {}
    cin = ac.get("cintas") or {}
    t3 = [
        ["FORNECIMENTO:", ac.get("fornecimento", ""), ""],
        ["LINGAS:", f"{lg['descricao']} x {fmt(lg['comprimento_m'], 1)} m  ({lg['quantidade']} un.)", ""],
        ["Nº DE PERNAS (EFETIVAS NO CÁLCULO):", f"{ac.get('n_pernas', '')} ({res.n_pernas_efetivas})", "UNIDADES"],
        ["CAPACIDADE DAS LINGAS (TOTAL):", fmt(float(lg["capacidade_por_perna_t"]) * int(lg["quantidade"]), 1), "TONELADAS"],
        ["MANILHAS:", man.get("descricao", "N/A"), "UNIDADES" if man else ""],
        ["CAPACIDADE DAS MANILHAS:", fmt(man.get("capacidade_t"), 1) if man.get("capacidade_t") else "N/A", "TONELADAS"],
        ["CAPACIDADE DAS CINTAS:", fmt(cin.get("capacidade_t"), 1) if cin.get("capacidade_t") else "N/A", "TONELADAS"],
        ["ÂNGULO ENTRE PERNAS / TRAÇÃO POR PERNA:", f"{fmt(res.angulo_entre_pernas, 1)}° / {fmt(res.tracao_perna, 0)}", "KG"],
    ]
    y = f.tabela(x, y, cols, t3, titulo="3- ACESSÓRIOS DE IÇAMENTO")
    # verificações
    linhas = []
    for c in res.checks:
        linhas.append([c.item, c.valor, c.limite, status(c.ok)])
    hv = max(2.6, min(4.6, (y - M_IN - 1) / (len(linhas) + 1)))  # cabe na folha mesmo com muitas verificações
    y = f.tabela(x, y, [74, 46, 50, 28], linhas, titulo="VERIFICAÇÕES", h=hv, txt_h=min(1.9, hv * 0.48),
                 aligns=["L", "C", "C", "C"])
    if y > M_IN + 1:
        f.diagonal(x, M_IN, xm, y)

    # coluna direita
    x = xm
    cols = [86, 56, 56]
    t4 = [["EQUIPAMENTO:", g["modelo"], ""],
          ["CARGA MÁXIMA POR PATOLA:", fmt(res.carga_patola, 0), "KG"]]
    for i, c in enumerate(res.camadas, 1):
        t4.append([f"PATOLAMENTO — CAMADA {i}:", c.descricao.upper(), c.metodo.upper()])
    t4 += [["ÁREA EFETIVA NO SOLO:", fmt(res.area_patolamento_cm2, 0), "CM²"],
           ["RESISTÊNCIA MÍNIMA EXIGIDA DO TERRENO:", fmt(res.pressao_solo, 2), "KG/CM²"]]
    y = f.tabela(x, H - M_IN - 17, cols, t4, titulo="4- PATOLAMENTO")
    if res.peso_cabo:
        y = f.tabela(x, y, cols, [["COMPRIMENTO (ABAIXO DA PONTA):", fmt(res.comprimento_cabo, 1), "M"],
                                  ["PESO POR METRO:", fmt(g["cabo"]["peso_kg_m"], 2), "KG/M"],
                                  ["PASSADAS:", str(g["cabo"]["passadas"]), ""],
                                  ["PESO TOTAL DO CABO:", fmt(res.peso_cabo, 1), "KG"]],
                     titulo="5- CABO DO GUINDASTE")
    # memorial
    f.rect(x, y - 5.2, W - M_IN, y, "TABELA")
    f.text("MEMORIAL DE CÁLCULO", (x + W - M_IN) / 2, y - 2.6, h=2.4, align="C")
    y -= 5.2
    y_mem_top = y
    yy = y - 4
    for s in res.memorial:
        for ln in wrap(s, 105):
            f.text(ln, x + 2, yy, h=1.9, align="L")
            yy -= 3.4
    yy -= 1
    f.text(f"Validade do plano: {res.validade.strftime('%d/%m/%Y')} (emissão {p['data']}, "
           f"{p.get('validade_meses', 12)} meses)", x + 2, yy, h=1.9, align="L")
    yy -= 3.4
    if any(c.ok is False for c in res.checks):
        f.text("ATENÇÃO: existem verificações NÃO OK — não executar sem revisão do plano.",
               x + 2, yy, h=2.1, align="L", layer="NOK")
        yy -= 3.4

    # bloco de revisões / assinaturas / identificação (de baixo para cima)
    y_bot = M_IN + 18
    rows = []
    ident = [
        ("CLIENTE:", p["cliente"], "DATA:", p["data"]),
        ("IDENTIFICAÇÃO DA PEÇA:", cfg["carga"]["descricao"], None, None),
        ("ÁREA DA MOVIMENTAÇÃO:", p["area"], None, None),
        ("LOCAL DA MOVIMENTAÇÃO:", p["local"], None, None),
        ("DESCRIÇÃO:", p["descricao"], None, None),
    ]
    yb = y_bot
    rh = 6.0
    for lab, val, lab2, val2 in ident:
        f.rect(x, yb, W - M_IN, yb + rh, "TABELA")
        f.text(lab, x + 1.2, yb + rh / 2, h=2.0, align="L")
        off = 52
        f.text(val, x + off, yb + rh / 2, h=1.8, align="L", width=(148 if lab2 else 196) - off)
        if lab2:
            f.line((x + 150, yb), (x + 150, yb + rh), "TABELA")
            f.text(lab2, x + 151, yb + rh / 2, h=2.0, align="L")
            f.text(val2, x + 165, yb + rh / 2, h=1.8, align="L")
        yb += rh
    # assinaturas
    sig_cols = [x, x + 62, x + 100, x + 145, W - M_IN]
    pessoas = [("APROVAÇÃO:", p["aprovador"]), ("ELABORAÇÃO:", p["elaborador"])]
    sh = 10
    for lab, pes in pessoas:
        f.rect(x, yb, W - M_IN, yb + sh, "TABELA")
        for c in sig_cols[1:-1]:
            f.line((c, yb), (c, yb + sh), "TABELA")
        f.text(lab, x + 1.2, yb + sh - 2.2, h=1.9, align="L")
        f.text(pes["nome"], x + 1.2, yb + 2.5, h=1.9, align="L", width=58)
        f.text("CARGO:", sig_cols[1] + 1.2, yb + sh - 2.2, h=1.9, align="L")
        f.text(pes.get("cargo", ""), sig_cols[1] + 1.2, yb + 2.5, h=1.6, align="L", width=36)
        f.text("ASSINATURA:", sig_cols[2] + 1.2, yb + sh - 2.2, h=1.9, align="L")
        f.text("OPERADOR DO EQUIP.:" if lab == "ELABORAÇÃO:" else "MATRÍCULA:", sig_cols[3] + 1.2,
               yb + sh - 2.2, h=1.9, align="L")
        yb += sh
    # revisões
    revs = p.get("revisoes", [])
    hdr = ["REV.", "DATA", "RESP.", "DESCRIÇÃO"]
    rc = [12, 30, 40, W - M_IN - x - 82]
    f.tabela(x, yb + 5.2, rc, [hdr], h=5.2, txt_h=1.9, aligns=["C", "C", "C", "C"])
    yb += 5.2
    for rv in revs:
        f.tabela(x, yb + 5.2, rc, [[str(rv["rev"]), rv["data"], rv["resp"], rv["descricao"]]], h=5.2, txt_h=1.9,
                 aligns=["C", "C", "C", "C"])
        yb += 5.2
    if yy > yb + 2:
        f.diagonal(x, yb, W - M_IN, yy)
    f.rect(x, yb, W - M_IN, y_mem_top, "TABELA")
    return f


# ----------------------------------------------------------------------------
# folhas de posição (vistas topo / corte / isométrica)
# ----------------------------------------------------------------------------
def folha_posicao(cfg, res, pos, folha_n, n_folhas, logo, analise=None, base_dir="."):
    f = Folha()
    nome = pos.get("nome", "")
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita=f"POSIÇÃO: {nome.upper()}", logo=logo)
    W, H = A3
    xm = W / 2
    ytop = H - M_IN - 17
    ymid = (ytop + M_IN) / 2 + 4
    f.line((M_IN, ymid), (xm, ymid), "MOLDURA")
    f.line((xm, M_IN + 18), (xm, ytop), "MOLDURA")
    sc, info = cena_posicao(cfg, res, pos)
    R = info["R"]

    # --- vista de topo ---------------------------------------------------------
    v = View.top()
    circ = circulo_raio(R)
    circ_items = render(circ, v)
    caixa = (M_IN, ymid, xm, ytop)
    exc, lan, ins = blocos_vista(cfg, res, info, "topo")
    sc_top = cena_sem(info, exc, lan)
    from . import local as LC
    T, k, _ = vista(f, sc_top, v, caixa, "VISTA DE TOPO", extra_ext=circ_items,
                    fundo=lambda T, k: LC.desenha_fundo(f, cfg, base_dir, T, k, caixa),
                    depois=lambda T, k: ins(f, T, k, v))
    if analise is not None and analise.raio_cauda:
        c0 = T((0, 0))
        f.msp.add_circle(tuple(c0), analise.raio_cauda * k, dxfattribs={"layer": "ISOLAMENTO"})
    LC.seta_norte(f, cfg, caixa[2] - 12, caixa[3] - 16)
    c = T(v.p2((0, 0, 0)))
    f.msp.add_circle(tuple(c), R * k, dxfattribs={"layer": "RAIO"})
    hk = T(v.p2(info["hook"]))
    f.line(c, hk, "COTAS")
    f.arrow(hk, hk - c)
    mid = (c + hk) / 2
    ang = math.degrees(math.atan2(*(hk - c)[::-1]))
    if ang > 90 or ang < -90:
        ang += 180
    nrm = np.array([-math.sin(math.radians(ang)), math.cos(math.radians(ang))])
    p = c + (hk - c) * 0.75 + nrm * 9
    f.text(f"R = {fmt(R, 2)} m", p[0], p[1], h=2.4, align="C", layer="COTAS", rot=ang)
    f.line(c - [2, 0], c + [2, 0], "COTAS")
    f.line(c - [0, 2], c + [0, 2], "COTAS")
    f.leader(c, c + [22, -32], "CENTRO DE GIRO")

    # --- vista de corte (plano da lança) ---------------------------------------
    v = View.elevation(info["giro"] + 180)
    caixa = (M_IN, M_IN, xm, ymid)
    exc, lan, ins = blocos_vista(cfg, res, info, "lateral")
    T, k, _ = vista(f, cena_sem(info, exc, lan, obstaculos=False), v, caixa, "VISTA DE CORTE (PLANO DA LANÇA)",
                    depois=lambda T, k: ins(f, T, k, v))
    piv, tip = T(v.p2(info["pivot"])), T(v.p2(info["tip"]))
    L = float(cfg["guindaste"]["comprimento_lanca_m"])
    f.cota(tip, piv, 9, f"L = {fmt(L, 1)} m") if tip[0] < piv[0] else f.cota(piv, tip, 9, f"L = {fmt(L, 1)} m")
    bang = math.degrees(math.atan2(tip[1] - piv[1], tip[0] - piv[0]))
    if bang > 90:
        f.cota_angulo(piv, 18, bang, 180, f"{fmt(res.angulo_lanca, 1)}°")
        f.line(piv, piv + [-22, 0], "COTAS")
    else:
        f.cota_angulo(piv, 18, 0, bang, f"{fmt(res.angulo_lanca, 1)}°")
        f.line(piv, piv + [22, 0], "COTAS")
    g0 = T(v.p2((0, 0, 0)))
    gh = T(v.p2((info["hook"][0], info["hook"][1], 0)))
    f.line(g0 + [0, -1], g0 + [0, 4], "COTAS")
    f.cota(g0, gh, -4, f"R = {fmt(R, 2)} m") if gh[0] > g0[0] else f.cota(gh, g0, -4, f"R = {fmt(R, 2)} m")
    hp = T(v.p2(info["hook"]))
    ht = T(v.p2(info["tip"]))
    f.cota(hp, (hp[0], ht[1] - 0.42 * k), 6 if hp[0] < g0[0] else -6,
           f"{fmt(info['tip'][2] - 0.42 - info['hook_z'], 1)} m")
    # solo
    mn, mx = extents2d(render(Scene().add(M.chassi_scene(cfg)), v))
    f.line(T((mn[0] - 1, 0)), T((mx[0] + 1, 0)), "SOLO")

    # --- isométrica -------------------------------------------------------------
    az = float(pos.get("iso_azimute_graus", info["giro"] - 135))
    v = View.iso(az, 30)
    sc_iso = Scene().add(circulo_raio(R)).add(cena_sem(info, obstaculos=False))
    caixa = (xm, M_IN + 18, W - M_IN, ytop)
    vista(f, sc_iso, v, caixa, "VISTA ISOMÉTRICA")
    # notas
    ap = pos.get("apoio", {"tipo": "solo"})
    nota = {"carreta": "CARGA SOBRE CARRETA", "bloco": "CARGA SOBRE BLOCO/BERÇO", "solo": "CARGA NO SOLO"}[ap["tipo"]]
    f.text(f"{nota} — GIRO {fmt(info['giro'], 0)}° — RAIO {fmt(R, 2)} m — GANCHO A {fmt(info['hook_z'], 1)} m DO SOLO",
           xm + 3, M_IN + 21.5, h=2.0, align="L")
    return f, info


# ----------------------------------------------------------------------------
# folha de detalhes: patolamento e amarração
# ----------------------------------------------------------------------------
def _det_patola(f, cfg, res, x0, y0, x1, y1, titulo="PATOLA — PLANTA"):
    pt = cfg["patolamento"]
    camadas = res.camadas
    sap = float(pt.get("sapata_diametro_m", 0.6))
    # cena patola isolada
    from .geom import box, cylinder
    sc, hd = M.camadas_scene(camadas, 0, 0)
    sc.add(cylinder((0, 0, hd + 1.0), (0, 0, hd + 0.12), 0.16, M.L_GUI, n=16))
    sc.add(cylinder((0, 0, hd + 0.12), (0, 0, hd), sap / 2, M.L_GUI, n=24))
    sc.add(box((-0.22, -1.2, hd + 1.0), (0.44, 1.2 + 0.2, 0.38), M.L_GUI, nseg=2))
    v = View.top()
    T, k, _ = vista(f, sc, v, (x0, y0 + 6 + 4 * (len(camadas) + 1), x1, y1), titulo,
                    escalas=[10, 15, 20, 25, 30, 40, 50])
    base = camadas[-1]
    bx_, by_ = base.comprimento, base.largura * (base.quantidade if base.tipo != "chapa" else 1)
    if base.orientacao != "x":
        bx_, by_ = by_, bx_
    a, b = T((-bx_ / 2, -by_ / 2)), T((bx_ / 2, -by_ / 2))
    f.cota(a, b, -8, f"{fmt(bx_, 2)} m")
    a, b = T((bx_ / 2, -by_ / 2)), T((bx_ / 2, by_ / 2))
    f.cota(a, b, -8, f"{fmt(by_, 2)} m")
    # área efetiva adotada no solo (tracejada)
    ex, ey = base.adotada if base.orientacao == "x" else base.adotada[::-1]
    p0, p1 = T((-ex / 2, -ey / 2)), T((ex / 2, ey / 2))
    f.msp.add_lwpolyline([(p0[0], p0[1]), (p1[0], p0[1]), (p1[0], p1[1]), (p0[0], p1[1])], close=True,
                         dxfattribs={"layer": "RAIO"})
    f.leader((p1[0], (p0[1] + p1[1]) / 2), (p1[0] + 22, p1[1] + 8), f"ÁREA EFETIVA {fmt(ex, 2)} x {fmt(ey, 2)} m")
    yy = y0 + 5 + 4 * (len(camadas) + 1)
    for i, c in enumerate(camadas, 1):
        f.text(f"CAMADA {i}: {c.descricao.upper()} — σ {fmt(c.sigma_mpa, 1)} MPa / τ {fmt(c.tau_mpa, 2)} MPa — "
               f"{c.metodo.upper()}", x0 + 4, yy, h=2.0, align="L", width=x1 - x0 - 8)
        yy -= 4
    f.text(f"CARGA MÁX. POR PATOLA: {fmt(res.carga_patola, 0)} kg — PRESSÃO NO SOLO: {fmt(res.pressao_solo, 2)} kg/cm²"
           f"  (ÁREA TOTAL: {fmt(res.pressao_area_total, 2)})", x0 + 4, yy, h=2.1, align="L", width=x1 - x0 - 8)
    return sc


def _det_amarracao(f, cfg, res, x0, y0, x1, y1, titulo="AMARRAÇÃO — ELEVAÇÃO"):
    # amarração
    am = res.amarracao
    carga, _ = M.carga_scene(cfg, np.zeros(3), 0)
    hook = am.gancho
    sc = Scene().add(carga).add(M.amarracao_scene(am)).add(M.moitao_scene(hook))
    inf = am.inferiores
    pts_l = np.array([p.ponto for p in inf])
    spread = pts_l[:, :2].max(axis=0) - pts_l[:, :2].min(axis=0)
    right = 0 if spread[0] >= spread[1] else 90
    v = View.elevation(right)
    caixa_el = (x0, y0, x1, y1)
    T, k, _ = vista(f, sc, v, caixa_el, titulo, escalas=[10, 15, 20, 25, 30, 40, 50, 75, 100, 125, 150, 200])
    principais = am.superiores or inf
    hk = T(v.p2(principais[0].topo))
    p2s = sorted(((T(v.p2(p.ponto)), p) for p in principais), key=lambda q: q[0][0])
    (pl, _), (pr, perna_r) = p2s[0], p2s[-1]
    f.cota(hk, pr, 9, f"{fmt(perna_r.comprimento_necessario, 2)} m")
    a_l = math.degrees(math.atan2(pl[1] - hk[1], pl[0] - hk[0])) % 360
    a_r = math.degrees(math.atan2(pr[1] - hk[1], pr[0] - hk[0])) % 360
    a0, a1 = sorted((a_l, a_r))
    if a1 - a0 > 1:
        f.cota_angulo(hk, 0.45 * np.linalg.norm(pr - hk), a0, a1, f"{fmt(res.angulo_entre_pernas, 1)}°")
    # CG
    zcg = am.cg[2] if cfg["carga"].get("cg") and len(cfg["carga"]["cg"]) > 2 else float(np.mean(pts_l[:, 2]))
    cgp = T(v.p2((am.cg[0], am.cg[1], zcg)))
    f.msp.add_circle(tuple(cgp), 2.2, dxfattribs={"layer": "COTAS"})
    f.line(cgp - [3.2, 0], cgp + [3.2, 0], "COTAS")
    f.line(cgp - [0, 3.2], cgp + [0, 3.2], "COTAS")
    f.text("CG", cgp[0] + 3, cgp[1] - 3.5, h=2.0, align="L", layer="COTAS")
    # rótulo de tração em cada perna
    trs = [p.tracao_kg for p in am.pernas]
    if len(trs) > 1 and max(trs) - min(trs) <= 0.01 * max(trs):  # pernas iguais: um rótulo só
        p = am.pernas[-1]
        m2 = T(v.p2(p.topo + (p.ponto - p.topo) * 0.5))
        f.text(f"T = {fmt(trs[0] / 1000, 2)} t (cada perna)", m2[0] + 3, m2[1], h=1.8, align="L", layer="ACESSORIOS")
    else:
        for i, p in enumerate(am.pernas, 1):
            m2 = T(v.p2(p.topo + (p.ponto - p.topo) * (0.7 if p.nivel == "superior" else 0.5)))
            f.text(f"T{i}={fmt(p.tracao_kg / 1000, 2)} t", m2[0] + 1.5, m2[1], h=1.8, align="L", layer="ACESSORIOS")
    lg = cfg["acessorios"]["lingas"]
    f.leader((pl + hk) / 2, (pl + hk) / 2 + [-30, 12],
             f"{len(inf):02d} PERNAS — {lg['descricao']}\nCAP. POR PERNA: {fmt(res.capacidade_perna_linga / 1000, 1)} t")
    if am.tipo == "balancim":
        f.text(f"BALANCIM {fmt(am.balancim['comprimento'], 2)} m — {fmt(am.peso_balancim, 0)} kg",
               x0 + 4, y0 + 9, h=2.1, align="L")
    f.text(f"TRAÇÃO MÁX.: {fmt(res.tracao_perna, 0)} kg  (β máx. = {fmt(res.angulo_perna_vertical, 1)}° c/ vertical)",
           x0 + 4, y0 + 5, h=2.1, align="L")
    return sc, am, inf


def folha_detalhes(cfg, res, folha_n, n_folhas, logo):
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita="DETALHE DE PATOLAMENTO E AMARRAÇÃO" + sufixo(cfg), logo=logo)
    W, H = A3
    xm = W / 2
    ytop = H - M_IN - 17
    ymid = (ytop + M_IN) / 2 + 4
    f.line((M_IN, ymid), (W - M_IN, ymid), "MOLDURA")
    f.line((xm, M_IN + 18), (xm, ytop), "MOLDURA")
    sc = _det_patola(f, cfg, res, M_IN, ymid, xm, ytop)
    v = View.iso(-60, 30)
    T, k, _ = vista(f, sc, v, (M_IN, M_IN, xm, ymid), "PATOLA — ISOMÉTRICA", escalas=[10, 15, 20, 25, 30, 40, 50])

    sc, am, inf = _det_amarracao(f, cfg, res, xm, ymid, W - M_IN, ytop)
    v = View.iso(-60, 28)
    vista(f, sc, v, (xm + 92, M_IN + 18, W - M_IN, ymid), "AMARRAÇÃO — ISOMÉTRICA",
          escalas=[10, 15, 20, 25, 30, 40, 50, 75, 100])
    linhas = [[f"{i}{' sup.' if p.nivel == 'superior' else ''}", fmt(p.angulo_vertical, 1) + "°",
               fmt(p.comprimento_necessario, 2), fmt(p.tracao_kg, 0), fmt(p.capacidade_kg, 0)]
              for i, p in enumerate(am.pernas, 1)]
    nrows = len(linhas) + 1
    f.tabela(xm + 3, M_IN + 22 + nrows * 4.2, [14, 14, 20, 20, 20],
             [["PERNA", "β", "COMPR. m", "TRAÇÃO kg", "CAP. kg"]] + linhas, h=4.2, txt_h=1.7,
             aligns=["C"] * 5)
    return f


# ----------------------------------------------------------------------------
# considerações
# ----------------------------------------------------------------------------
def folha_consideracoes(cfg, res, folha_n, n_folhas, logo):
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita="CONSIDERAÇÕES E RESPONSABILIDADES", logo=logo)
    W, H = A3
    xm = W / 2
    ytop = H - M_IN - 17
    f.line((xm, M_IN + 18), (xm, ytop), "MOLDURA")
    cs = cfg.get("consideracoes", {})

    def bloco(x, y, titulo, itens, ncols=92, num=""):
        f.text(titulo, x, y, h=2.6, align="L")
        y -= 5
        for i, s in enumerate(itens, 1):
            lines = wrap(s, ncols)
            f.text(f"{num}{i}", x + 2, y, h=2.1, align="L")
            for ln in lines:
                f.text(ln, x + 11, y, h=2.1, align="L")
                y -= 3.6
            y -= 1.0
        return y - 2

    y = ytop - 6
    y = bloco(M_IN + 4, y, "1  CONSIDERAÇÕES ESPECÍFICAS", cs.get("especificas", []), num="1.")
    y = bloco(M_IN + 4, y, "2  CONSIDERAÇÕES GERAIS", cs.get("gerais", []), num="2.")
    f.text("Data: ____/____/______        Ass.: ______________________________", M_IN + 6, max(y - 2, M_IN + 6),
           h=2.1, align="L")
    y = ytop - 6
    y = bloco(xm + 4, y, "3  RESPONSABILIDADES", cs.get("responsabilidades", []), num="3.")
    f.line((xm, y), (W - M_IN, y), "MOLDURA")
    f.text("OBSERVAÇÕES", (xm + W - M_IN) / 2, y - 3.5, h=2.4, align="C")
    f.line((xm, y - 7), (W - M_IN, y - 7), "MOLDURA")
    yo = y - 12
    for s in cs.get("observacoes", []):
        for ln in wrap(s, 92):
            f.text(ln, xm + 4, yo, h=2.1, align="L")
            yo -= 3.6
    p = cfg["plano"]
    yc = M_IN + 48
    f.line((xm, yc + 12), (W - M_IN, yc + 12), "MOLDURA")
    f.text("Cientes das informações:", xm + 6, yc + 7, h=2.2, align="L")
    f.text(f"{p['empresa'].get('sigla', '')}: ____________________________________", xm + 60, yc, h=2.2, align="L")
    f.text("MATRÍCULA: ______________   ASS.: _______________________", xm + 60, yc - 8, h=2.2, align="L")
    f.text("________________, ____ DE ______________ DE ______.", xm + 60, yc - 18, h=2.2, align="L")
    return f
