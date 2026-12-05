"""Folhas adicionais: planta de locação e interferências, diagrama de alcance e
classificação / listas de verificação."""
from __future__ import annotations

import math

import numpy as np

from . import local as LC
from . import modelo as M
from .calc import fmt, status
from .classificacao import NR18_TOPICOS, PRE_ICAMENTO
from .desenho import A3, M_IN, Folha
from .folhas import TITULO, blocos_vista, cena_posicao, cena_sem, sufixo, vista, wrap
from .geom import Scene, View, render


def _poly_mm(f, geom, T, layer, close=True):
    """Desenha (Multi)Polygon do shapely em mm."""
    geoms = getattr(geom, "geoms", [geom])
    for g in geoms:
        rings = [g.exterior, *g.interiors] if hasattr(g, "exterior") else [g]
        for r in rings:
            pts = [tuple(T(p)) for p in r.coords]
            f.msp.add_lwpolyline(pts, close=close, dxfattribs={"layer": layer})


def _arco(f, c_mm, r_mm, a0, a1, layer):
    if a1 < a0:
        a0, a1 = a1, a0
    f.msp.add_arc(tuple(c_mm), r_mm, a0, a1, dxfattribs={"layer": layer})


# ----------------------------------------------------------------------------
# planta de locação e interferências
# ----------------------------------------------------------------------------
def folha_locacao(cfg, res, analise, posicoes, folha_n, n_folhas, logo, base_dir="."):
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita="PLANTA DE LOCAÇÃO, INTERFERÊNCIAS E ISOLAMENTO",
              logo=logo)
    W, H = A3
    ytop = H - M_IN - 17
    xr = W - M_IN - 132          # coluna direita (tabelas)
    f.line((xr, M_IN + 18), (xr, ytop), "MOLDURA")
    caixa = (M_IN, M_IN + 18, xr, ytop)

    sc0, info0 = cena_posicao(cfg, res, posicoes[0])
    exc, lan, ins = blocos_vista(cfg, res, info0, "topo")
    sc = cena_sem(info0, exc, lan)
    infos = [info0]
    for pos in posicoes[1:]:
        _, inf = cena_posicao(cfg, res, pos)
        infos.append(inf)
        # carga, apoio e acessórios das demais posições (sem repetir o guindaste)
        sc.add(inf["resto"]).add(inf["partes"]["amarracao"])
    v = View.top()
    iso = analise.isolamento
    ext = []
    if iso is not None:
        mn = np.array(iso.bounds[:2])
        mx = np.array(iso.bounds[2:])
        ext = [("seg", mn, mx, "ISOLAMENTO")]
    T, k, _ = vista(f, sc, v, caixa, "PLANTA DE LOCAÇÃO", extra_ext=ext,
                    fundo=lambda T, k: LC.desenha_fundo(f, cfg, base_dir, T, k, caixa),
                    depois=lambda T, k: ins(f, T, k, v))
    c = T((0, 0))
    # área de isolamento
    if iso is not None:
        _poly_mm(f, iso, T, "ISOLAMENTO")
        bx = iso.bounds
        p = T((bx[0], bx[1]))
        f.text(f"ÁREA DE ISOLAMENTO ≈ {fmt(iso.area, 0)} m²", p[0], p[1] - 4, h=2.3, align="L",
               layer="ISOLAMENTO")
    # raio de cauda
    if analise.raio_cauda:
        f.msp.add_circle(tuple(c), analise.raio_cauda * k, dxfattribs={"layer": "ISOLAMENTO"})
        a = math.radians(225)
        p = c + analise.raio_cauda * k * np.array([math.cos(a), math.sin(a)])
        f.leader(p, p + [-18, -10], f"RAIO DE CAUDA {fmt(analise.raio_cauda, 2)} m")
    # varredura de giro (arcos no raio de trabalho) e posições do gancho
    for a0, a1, Rv, _z in analise.varredura:
        _arco(f, c, Rv * k, a0, a1, "RAIO")
        am = math.radians((a0 + a1) / 2)
        p = c + (Rv * k + 4) * np.array([math.cos(am), math.sin(am)])
        f.text(f"GIRO {fmt(abs(a1 - a0), 0)}°", p[0], p[1], h=2.1, align="C", layer="COTAS")
    for i, inf in enumerate(infos, 1):
        hk = T(inf["hook"][:2])
        f.msp.add_circle(tuple(hk), 1.6, dxfattribs={"layer": "COTAS"})
        f.text(f"P{i}", hk[0] + 2.5, hk[1] + 2.5, h=2.4, align="L", layer="COTAS")
    f.line(c - [2, 0], c + [2, 0], "COTAS")
    f.line(c - [0, 2], c + [0, 2], "COTAS")
    # obstáculos e redes: nomes
    it = cfg.get("interferencias") or {}
    for o in it.get("obstaculos", []):
        p = T(o["pos"][:2])
        f.text(o.get("nome", "OBSTÁCULO").upper(), p[0], p[1], h=2.0, align="C", layer="OBSTACULO")
    for rd in it.get("redes", []):
        a, b = np.asarray(rd["p1"][:2], float), np.asarray(rd["p2"][:2], float)
        p = T((a + b) / 2)
        ang = math.degrees(math.atan2(*(b - a)[::-1]))
        if ang > 90 or ang < -90:
            ang += 180
        f.text(rd.get("nome", "REDE ELÉTRICA").upper(), p[0], p[1] + 2.5, h=2.0, align="C", layer="REDE", rot=ang)
    # menores distâncias
    for r in analise.resultados:
        if r.p_a is None or r.p_b is None:
            continue
        a, b = T(np.asarray(r.p_a)[:2]), T(np.asarray(r.p_b)[:2])
        lay = status(r.ok)[1]
        f.line(a, b, lay)
        m = (a + b) / 2
        f.text(f"{fmt(r.distancia, 2)} m", m[0] + 1.5, m[1] - 2.5, h=2.0, align="L", layer=lay)
    LC.seta_norte(f, cfg, xr - 14, ytop - 18)

    # coluna direita: resultados
    x = xr
    linhas = [[r.nome.upper(), r.tipo.upper(), fmt(r.distancia, 2),
               "—" if r.exigido is None else fmt(r.exigido, 2), status(r.ok)[0]] for r in analise.resultados]
    if not linhas:
        linhas = [["SEM OBSTÁCULOS / REDES CADASTRADOS", "", "", "", ""]]
    y = f.tabela(x, ytop, [44, 22, 22, 22, 22], [["ELEMENTO", "TIPO", "DIST. m", "EXIG. m", "SITUAÇÃO"]] + linhas,
                 titulo="INTERFERÊNCIAS (MENOR DISTÂNCIA EM TODO O GIRO)", h=4.6, txt_h=1.8, aligns=["L", "C", "C", "C", "C"])
    giro_cfg = it.get("giro") or {}
    notas = [
        f"Raio de cauda (contrapeso): {fmt(analise.raio_cauda, 2)} m — manter livre em 360°.",
        f"Área de isolamento: envoltória da base, da cauda, da lança e da carga em todo o giro + "
        f"{fmt(float(it.get('isolamento_folga_m', 2.0)), 1)} m de folga"
        + (f" ≈ {fmt(analise.isolamento.area, 0)} m²." if analise.isolamento is not None else "."),
        f"Folga mínima exigida de obstáculos: {fmt(float(it.get('folga_obstaculo_m', 1.0)), 2)} m.",
        "Redes elétricas: distância de segurança informada pelo responsável conforme NR-10 / concessionária; "
        "sem valor informado a verificação fica N/V.",
        "Lança modelada como cápsula com meia largura de 0,45 m; carga pelos vértices do modelo.",
        "Giro entre posições: " + {"menor": "menor arco", "horario": "sentido horário",
                                   "anti-horario": "sentido anti-horário"}.get(giro_cfg.get("sentido", "menor"), "menor arco")
        + (f", gancho a {fmt(float(giro_cfg['altura_gancho_m']), 1)} m durante o giro."
           if giro_cfg.get("altura_gancho_m") is not None else ", gancho na maior altura das posições."),
    ]
    if (cfg.get("local") or {}).get("imagem") or (cfg.get("local") or {}).get("dxf"):
        notas.append("Fundo: imagem/planta do local fornecida — conferir georreferência em campo.")
    y -= 4
    f.text("NOTAS", x + 2, y, h=2.4, align="L")
    y -= 4.5
    for s in notas:
        for ln in wrap(s, 70):
            f.text(ln, x + 2, y, h=1.9, align="L")
            y -= 3.3
        y -= 0.8
    # legenda
    y -= 3
    leg = [("ISOLAMENTO", "Área de isolamento / raio de cauda"), ("RAIO", "Raio de trabalho / varredura"),
           ("OBSTACULO", "Obstáculo cadastrado"), ("REDE", "Rede elétrica"), ("LOCAL", "Planta / imagem do local")]
    for lay, txt in leg:
        f.line((x + 3, y), (x + 15, y), lay)
        f.text(txt, x + 18, y, h=1.9, align="L")
        y -= 4
    return f


# ----------------------------------------------------------------------------
# diagrama de alcance (altura × raio)
# ----------------------------------------------------------------------------
def folha_alcance(cfg, res, analise, posicoes, folha_n, n_folhas, logo):
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita="DIAGRAMA DE ALCANCE E TABELA DE CARGA" + sufixo(cfg), logo=logo)
    W, H = A3
    ytop = H - M_IN - 17
    xr = W - M_IN - 150
    f.line((xr, M_IN + 18), (xr, ytop), "MOLDURA")
    g = M.geo_cfg(cfg)
    px, pz = res.pe_lanca_x, float(g["pe_lanca_z"])
    L = float(cfg["guindaste"]["comprimento_lanca_m"])
    cfgc = res.config_carga
    lancas = list(cfgc.lancas) if cfgc is not None else [L]
    if all(abs(x - L) > 0.05 for x in lancas):
        lancas = sorted(lancas + [L])
    Lmax = max(lancas)
    _, info = cena_posicao(cfg, res, posicoes[0])
    R = info["R"]
    rmax_t = max(cfgc.raios) if cfgc is not None else R
    it = cfg.get("interferencias") or {}

    # silhuetas radiais de obstáculos e redes
    from .interferencias import _poligono_caixa
    from shapely.geometry import Point
    obst = []
    for o in it.get("obstaculos", []):
        poly = _poligono_caixa((o["pos"][0], o["pos"][1], 0), o["dim"], o.get("rot_graus", 0))
        r0 = Point(0, 0).distance(poly)
        r1 = max(math.hypot(*p) for p in poly.exterior.coords)
        z0 = float(o.get("z0", 0.0))
        obst.append((o.get("nome", "OBSTÁCULO"), r0, r1, z0, z0 + o["dim"][2]))
    redes = []
    for rd in it.get("redes", []):
        a = np.asarray(rd["p1"], float)
        b = np.asarray(rd["p2"], float)
        a = np.append(a, 0) if len(a) == 2 else a
        b = np.append(b, 0) if len(b) == 2 else b
        pts = [a + (b - a) * t for t in np.linspace(0, 1, 60)]
        redes.append((rd.get("nome", "REDE"), [(math.hypot(p[0], p[1]), p[2]) for p in pts]))

    rx = max(rmax_t, R + 4, px + Lmax * 0.98, *(o[2] + 1 for o in obst), 10)
    hy = pz + Lmax + 3
    rx = math.ceil(rx / 5) * 5
    hy = math.ceil(hy / 5) * 5
    x0, y0, x1, y1 = M_IN + 16, M_IN + 34, xr - 8, ytop - 10
    k = min((x1 - x0) / rx, (y1 - y0) / hy)
    T = lambda r, h: np.array([x0 + r * k, y0 + h * k])
    # grade
    passo = 5 if max(rx, hy) > 40 else 2
    for r in np.arange(0, rx + 0.01, passo):
        f.line(T(r, 0), T(r, hy), "DIAGONAL")
        f.text(fmt(r, 0), *T(r, 0) - [0, 3.5], h=1.9, align="C")
    for h in np.arange(0, hy + 0.01, passo):
        f.line(T(0, h), T(rx, h), "DIAGONAL")
        f.text(fmt(h, 0), *T(0, h) - [3, 0], h=1.9, align="R")
    f.rect(*T(0, 0), *T(rx, hy), "MOLDURA")
    f.text("RAIO (m) — a partir do centro de giro", *(T(rx / 2, 0) - [0, 8]), h=2.2, align="C")
    f.text("ALTURA (m)", *(T(0, hy / 2) - [12, 0]), h=2.2, align="C", rot=90)
    f.text("DIAGRAMA DE ALCANCE", x0, ytop - 4, h=2.6, align="L")
    f.line(T(0, 0), T(rx, 0), "SOLO")
    # raios angulares a partir do pé da lança
    piv = T(px, pz)
    for a in range(10, 90, 10):
        e = np.array([px + (Lmax + 1) * math.cos(math.radians(a)), pz + (Lmax + 1) * math.sin(math.radians(a))])
        if e[0] > rx:
            e = np.array([px, pz]) + (e - [px, pz]) * (rx - px) / (e[0] - px)
        if e[1] > hy:
            e = np.array([px, pz]) + (e - [px, pz]) * (hy - pz) / (e[1] - pz)
        p = T(*e)
        f.line(piv, p, "CABO")
        f.text(f"{a}°", *(p + (p - piv) / np.linalg.norm(p - piv) * 3), h=1.8, align="C", layer="CABO")
    # arcos das lanças: contínuo = permitido na tabela, tracejado = sem capacidade
    for Lj in lancas:
        seg, prev = [], None
        for a in np.linspace(0, 85, 120):
            r = px + Lj * math.cos(math.radians(a))
            h = pz + Lj * math.sin(math.radians(a))
            okc = cfgc is not None and cfgc.capacidade(Lj, max(r, 0.1)).capacidade_kg is not None
            p = T(r, h)
            if prev is not None:
                f.line(prev[0], p, "LANCA" if (okc and prev[1]) else "RAIO")
            prev = (p, okc)
            seg.append(p)
        f.text(f"{fmt(Lj, 1)} m", *(seg[-1] + [1, 2]), h=1.9, align="L", layer="LANCA" if abs(Lj - L) > 0.05 else "COTAS")
    # obstáculos (silhueta radial: vale para qualquer giro)
    for nome, r0, r1, z0, z1 in obst:
        a, b = T(r0, z0), T(min(r1, rx), z1)
        f.rect(a[0], a[1], b[0], b[1], "OBSTACULO")
        f.text(nome.upper(), (a[0] + b[0]) / 2, b[1] - 2.5, h=1.9, align="C", layer="OBSTACULO",
               width=max(12, b[0] - a[0]))
    for nome, pts in redes:
        pp = [tuple(T(r, h)) for r, h in pts if r <= rx]
        if len(pp) > 1:
            f.msp.add_lwpolyline(pp, dxfattribs={"layer": "REDE"})
            f.text(nome.upper(), pp[0][0] + 1, pp[0][1] + 2.5, h=1.9, align="L", layer="REDE")
    # configuração atual
    tip = np.array([px + L * math.cos(math.radians(res.angulo_lanca)), pz + L * math.sin(math.radians(res.angulo_lanca))])
    f.line(piv, T(*tip), "COTAS", lw=50)
    f.msp.add_circle(tuple(piv), 1.2, dxfattribs={"layer": "COTAS"})
    for inf in [info]:
        hz = inf["hook_z"]
        f.line(T(*tip), T(tip[0], hz + M.MOITAO_ALTURA), "CABO")
        f.rect(*(T(tip[0], hz) - [1.2, 0]), *(T(tip[0], hz + M.MOITAO_ALTURA) + [1.2, 0]), "ACESSORIOS")
        zs = [p[2] for p in inf["carga_vertices"]]
        rs = [math.hypot(p[0], p[1]) for p in inf["carga_vertices"]]
        f.rect(*T(min(rs), min(zs)), *T(max(rs), max(zs)), "CARGA")
    f.leader(T(*tip), T(*tip) + [14, 10], f"L = {fmt(L, 1)} m / {fmt(res.angulo_lanca, 1)}° / R = {fmt(R, 2)} m")
    f.leader(T(tip[0], info["hook_z"]), T(tip[0], info["hook_z"]) + [16, -6],
             f"GANCHO A {fmt(info['hook_z'], 1)} m — CABEÇA A {fmt(tip[1], 1)} m")
    if analise is not None and analise.raio_cauda:
        f.line(T(analise.raio_cauda, 0), T(analise.raio_cauda, 3), "ISOLAMENTO")
        f.text(f"CAUDA {fmt(analise.raio_cauda, 2)} m", *(T(analise.raio_cauda, 3) + [1, 1.5]), h=1.8, align="L",
               layer="ISOLAMENTO")
    # legenda
    yl = M_IN + 21
    for lay, txt in [("LANCA", "lança permitida na tabela"), ("RAIO", "lança sem capacidade na tabela"),
                     ("OBSTACULO", "obstáculo (silhueta radial)"), ("REDE", "rede elétrica")]:
        f.line((x0 + 2, yl), (x0 + 12, yl), lay)
        f.text(txt, x0 + 14, yl, h=1.8, align="L")
        x0 += 52

    # tabela de carga (direita)
    x = xr + 3
    f.text("TABELA DE CARGA (t)", x, ytop - 4, h=2.6, align="L")
    if cfgc is None:
        f.text("Capacidade informada manualmente — sem tabela digital.", x, ytop - 10, h=2.0, align="L")
        return f
    t = cfgc.tabela
    f.text(f"{t.modelo} — {cfgc.descricao}", x, ytop - 9, h=1.9, align="L", width=144)
    yy = ytop - 13
    if t.situacao:
        for ln in wrap(t.situacao, 85):
            f.text(ln, x, yy, h=1.8, align="L", layer="NV")
            yy -= 3.2
    if t.fonte:
        f.text(f"Fonte: {t.fonte}", x, yy, h=1.7, align="L", width=144)
        yy -= 3.4
    cols_j = list(range(len(cfgc.lancas)))
    usados_j = set(cfgc._col_ids(L))
    if len(cols_j) > 11:  # mantém as colunas usadas e vizinhas
        c0 = max(0, min(usados_j or {0}) - 5)
        cols_j = cols_j[c0:c0 + 11]
    rows_i = list(range(len(cfgc.raios)))
    usados_i = {cfgc._row_id(float(cfg["operacao"]["raio_max_m"])), cfgc._row_id(float(cfg["operacao"]["raio_min_m"]))}
    disp = yy - (M_IN + 22)
    rh = max(2.6, min(4.6, disp / (len(rows_i) + 1)))
    if (len(rows_i) + 1) * rh > disp:
        n = int(disp / rh) - 1
        ic = min(i for i in usados_i if i is not None)
        r0 = max(0, min(ic - n // 2, len(rows_i) - n))
        rows_i = rows_i[r0:r0 + n]
    cw = min(13.0, (144 - 14) / max(1, len(cols_j)))
    larg = [14] + [cw] * len(cols_j)
    linhas = [["R \\ L"] + [fmt(cfgc.lancas[j], 1) for j in cols_j]]
    for i in rows_i:
        linhas.append([fmt(cfgc.raios[i], 1)] + ["" if cfgc.cap[i][j] is None else fmt(cfgc.cap[i][j], 1)
                                                for j in cols_j])
    ybot = f.tabela(x, yy, larg, linhas, h=rh, txt_h=min(1.8, rh * 0.55), aligns=["C"] * len(larg))
    # destaca células usadas
    for i in usados_i:
        if i is None or i not in rows_i:
            continue
        ri = rows_i.index(i) + 1
        for j in usados_j:
            if j not in cols_j:
                continue
            cj = cols_j.index(j)
            xa = x + 14 + cj * cw
            ya = yy - (ri + 1) * rh
            f.rect(xa + 0.4, ya + 0.4, xa + cw - 0.4, ya + rh - 0.4, "NOK", lw=50)
    ybot -= 4
    txt = [f"Célula destacada: capacidade usada — {res.fonte_capacidade}.",
           "Raio fora da tabela: próximo raio maior. Lança intermediária: menor das vizinhas.",
           "Célula vazia: configuração não permitida."]
    for s in txt:
        for ln in wrap(s, 85):
            f.text(ln, x, ybot, h=1.8, align="L")
            ybot -= 3.2
    return f


# ----------------------------------------------------------------------------
# classificação e listas de verificação
# ----------------------------------------------------------------------------
def folha_checklist(cfg, res, critico, motivos, folha_n, n_folhas, logo, itens_extra=()):
    f = Folha()
    f.moldura(TITULO, cfg, folha_n, n_folhas, titulo_direita="CLASSIFICAÇÃO E LISTAS DE VERIFICAÇÃO", logo=logo)
    W, H = A3
    xm = W / 2
    ytop = H - M_IN - 17
    f.line((xm, M_IN + 18), (xm, ytop), "MOLDURA")
    x = M_IN + 4
    y = ytop - 8
    lay = "NOK" if critico else "OK"
    f.rect(x, y - 12, xm - 4, y + 3, lay, lw=50)
    f.text("IÇAMENTO CRÍTICO" if critico else "IÇAMENTO DE ROTINA", (x + xm - 4) / 2, y - 4.5, h=5, align="C", layer=lay)
    y -= 19
    f.text("MOTIVOS / CRITÉRIOS:", x, y, h=2.3, align="L")
    y -= 4.5
    lim = float((cfg.get("classificacao") or {}).get("limite_critico_pct", 75))
    for m in motivos or [f"nenhum critério de içamento crítico atingido (utilização < {fmt(lim, 0)} %, "
                         "sem tandem, sem rede elétrica próxima, sem içamento de pessoas)"]:
        for i, ln in enumerate(wrap(m, 92)):
            f.text(("• " if i == 0 else "  ") + ln, x + 2, y, h=2.0, align="L")
            y -= 3.5
    y -= 2
    for ln in wrap("Critérios configuráveis em 'classificacao' no plano. Plano crítico exige revisão "
                   "e aprovação por profissional legalmente habilitado antes da execução.", 98):
        f.text(ln, x, y, h=1.8, align="L")
        y -= 3.2
    y -= 4
    linhas = [[t, onde, ""] for t, onde in NR18_TOPICOS]
    y = f.tabela(M_IN, y, [118, 50, 30], [["CONTEÚDO MÍNIMO DO PLANO (RESUMO)", "ONDE", "CONFERIDO"]] + linhas,
                 titulo="NR-18 — PLANO DE CARGAS (item 18.10.1.17 — conferir texto vigente)", h=5.4, txt_h=1.7,
                 aligns=["L", "C", "C"])
    y -= 4
    for ln in wrap("Resumo para conferência. O texto legal prevalece: consulte a NR-18 vigente (gov.br) e "
                   "os procedimentos do cliente.", 98):
        f.text(ln, x, y, h=1.8, align="L", layer="NV")
        y -= 3.2

    # direita: lista pré-içamento
    xr = xm
    linhas = [[f"{i}", s, "", "", "", ""] for i, s in enumerate(list(PRE_ICAMENTO) + list(itens_extra), 1)]
    y = f.tabela(xr, ytop, [8, 112, 12, 12, 12, 42], [["Nº", "ITEM", "SIM", "NÃO", "N/A", "OBS."]] + linhas,
                 titulo="LISTA DE VERIFICAÇÃO PRÉ-IÇAMENTO (preencher em campo)", h=6.2, txt_h=1.8,
                 aligns=["C", "L", "C", "C", "C", "L"])
    y -= 6
    resumo = [
        f"Peso total: {fmt(res.peso_total, 0)} kg — utilização {fmt(res.utilizacao, 1)} %",
        f"Vento admissível: {fmt(res.vento_admissivel, 1)} m/s — pressão no solo exigida: {fmt(res.pressao_solo, 2)} kg/cm²",
        f"Tração máx. por perna: {fmt(res.tracao_perna, 0)} kg — β máx. {fmt(res.angulo_perna_vertical, 1)}°",
    ]
    f.text("DADOS-CHAVE DO PLANO", xr + 3, y, h=2.4, align="L")
    y -= 5
    for s in resumo:
        f.text(s, xr + 3, y, h=2.0, align="L", width=W - M_IN - xr - 6)
        y -= 4
    y -= 6
    for lab in ("SUPERVISOR DE RIGGING", "OPERADOR DO GUINDASTE", "SINALEIRO / AMARRADOR", "TÉC. SEGURANÇA"):
        f.text(f"{lab}: ________________________________  ASS.: ________________", xr + 3, y, h=2.0, align="L")
        y -= 7
    f.text("DATA / HORA: ____/____/______  ____:____", xr + 3, y, h=2.0, align="L")
    return f
