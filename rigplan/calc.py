"""Cálculos do plano de movimentação de carga (rigging).

Todas as massas em kg, comprimentos em m (dormentes em cm), ângulos em graus.
"""
from __future__ import annotations

import math
from dataclasses import dataclass, field
from datetime import date, datetime


def fmt(v, nd=1, unit=""):
    """Número no padrão brasileiro: 13753.4 -> '13.753,4'."""
    if v is None:
        return "N/A"
    if isinstance(v, str):
        return v
    s = f"{v:,.{nd}f}".replace(",", "X").replace(".", ",").replace("X", ".")
    return f"{s} {unit}".strip()


@dataclass
class Check:
    item: str
    valor: str
    limite: str
    ok: bool


@dataclass
class Resultado:
    peso_peca: float = 0
    peso_moitao: float = 0
    peso_acessorios: float = 0
    peso_total: float = 0
    capacidade_raio: float = 0
    utilizacao: float = 0
    margem: float = 0
    angulo_lanca: float = 0
    pe_lanca_x: float = 0
    capacidade_cabo: float = 0
    n_pernas_efetivas: int = 0
    angulo_perna_vertical: float = 0
    angulo_entre_pernas: float = 0
    tracao_perna: float = 0
    altura_lingas: float = 0
    capacidade_perna_linga: float = 0
    carga_patola: float = 0
    carga_patola_origem: str = ""
    area_patolamento_cm2: float = 0
    pressao_solo: float = 0
    validade: date | None = None
    checks: list = field(default_factory=list)
    memorial: list = field(default_factory=list)


def _date(s):
    if isinstance(s, date):
        return s
    for f in ("%d/%m/%Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, f).date()
        except ValueError:
            pass
    raise ValueError(f"data inválida: {s}")


def _add_months(d: date, m: int) -> date:
    y, mo = divmod(d.month - 1 + m, 12)
    y += d.year
    mo += 1
    import calendar
    return date(y, mo, min(d.day, calendar.monthrange(y, mo)[1]))


def geometria_lingas(pontos, comprimento):
    """Gancho acima do centroide dos pontos de içamento. Retorna
    (altura do gancho acima dos pontos, ângulo máx. perna-vertical, ângulo entre pernas)."""
    cx = sum(p[0] for p in pontos) / len(pontos)
    cy = sum(p[1] for p in pontos) / len(pontos)
    ztop = max(p[2] for p in pontos)
    rmax = max(math.hypot(p[0] - cx, p[1] - cy) for p in pontos)
    if rmax >= comprimento:
        raise ValueError("lingas curtas demais para os pontos de içamento")
    # altura definida pela perna mais aberta (pontos no mesmo nível)
    h = math.sqrt(comprimento ** 2 - rmax ** 2)
    beta = math.degrees(math.asin(rmax / comprimento))
    return (cx, cy, ztop + h), h, beta, 2 * beta


def reacoes_patolas(cfg, peso_total_carga, raio, base_x, base_y, passos=360):
    """Carga máxima por patola (kg) girando 360°, modelo de placa rígida em 4 apoios.
    Requer guindaste.massas: chassi_kg, chassi_cg_x, superestrutura_kg,
    superestrutura_cg_x (no referencial da lança), contrapeso_kg, contrapeso_cg_x.
    """
    m = cfg["guindaste"]["massas"]
    pior = 0.0
    pior_giro = 0
    for k in range(passos):
        a = math.radians(360 * k / passos)
        c, s = math.cos(a), math.sin(a)
        cargas = [
            (m["chassi_kg"], m.get("chassi_cg_x", 0.0), m.get("chassi_cg_y", 0.0)),
            (m["superestrutura_kg"], m.get("superestrutura_cg_x", 0.0) * c, m.get("superestrutura_cg_x", 0.0) * s),
            (m["contrapeso_kg"], m["contrapeso_cg_x"] * c, m["contrapeso_cg_x"] * s),
            (m.get("lanca_kg", 0.0), m.get("lanca_cg_raio_frac", 0.5) * raio * c, m.get("lanca_cg_raio_frac", 0.5) * raio * s),
            (peso_total_carga, raio * c, raio * s),
        ]
        V = sum(w for w, _, _ in cargas)
        ex = sum(w * x for w, x, _ in cargas) / V
        ey = sum(w * y for w, _, y in cargas) / V
        for sx in (-1, 1):
            for sy in (-1, 1):
                r = V / 4 + V * ex * sx / (2 * base_x) + V * ey * sy / (2 * base_y)
                if r > pior:
                    pior, pior_giro = r, 360 * k / passos
    return pior, pior_giro


def calcular(cfg) -> Resultado:
    g = cfg["guindaste"]
    op = cfg["operacao"]
    ac = cfg["acessorios"]
    pt = cfg["patolamento"]
    carga = cfg["carga"]
    r = Resultado()
    mem = r.memorial

    # --- pesos -----------------------------------------------------------
    r.peso_peca = float(carga["peso_kg"])
    r.peso_moitao = float(g["moitao"]["peso_kg"])
    r.peso_acessorios = sum(float(i.get("peso_kg", 0)) * int(i.get("quantidade", 1)) for i in ac.get("itens", []))
    r.peso_total = r.peso_peca + r.peso_moitao + r.peso_acessorios
    mem.append(f"Peso total = peça + moitão + acessórios = {fmt(r.peso_peca)} + {fmt(r.peso_moitao)} + "
               f"{fmt(r.peso_acessorios)} = {fmt(r.peso_total)} kg")

    # --- capacidade / utilização -----------------------------------------
    r.capacidade_raio = min(float(op["capacidade_raio_max_kg"]), float(op["capacidade_raio_min_kg"]))
    r.utilizacao = 100 * r.peso_total / r.capacidade_raio
    r.margem = 100 - r.utilizacao
    lim = float(op.get("limite_utilizacao_pct", 80))
    mem.append(f"Utilização = {fmt(r.peso_total)} / {fmt(r.capacidade_raio, 0)} = {fmt(r.utilizacao)} %  "
               f"(limite {fmt(lim, 0)} %)")
    r.checks.append(Check("Taxa de utilização", fmt(r.utilizacao, 1, "%"), f"≤ {fmt(lim, 0)} %", r.utilizacao <= lim))

    # --- geometria da lança ----------------------------------------------
    L = float(g["comprimento_lanca_m"])
    R = float(op["raio_max_m"])
    geo = g.get("geometria", {})
    if op.get("angulo_lanca_graus"):
        r.angulo_lanca = float(op["angulo_lanca_graus"])
        r.pe_lanca_x = R - L * math.cos(math.radians(r.angulo_lanca))
        mem.append(f"Ângulo da lança informado (tabela de carga) = {fmt(r.angulo_lanca)}°")
    else:
        r.pe_lanca_x = float(geo.get("pe_lanca_x", -1.2))
        cosv = (R - r.pe_lanca_x) / L
        if not -1 < cosv < 1:
            raise ValueError("raio incompatível com o comprimento de lança")
        r.angulo_lanca = math.degrees(math.acos(cosv))
        mem.append(f"Ângulo da lança = acos((R − x_pé)/L) = acos(({fmt(R, 2)} − {fmt(r.pe_lanca_x, 2)})/{fmt(L, 1)}) "
                   f"= {fmt(r.angulo_lanca)}°")

    # --- cabo e moitão -----------------------------------------------------
    cap_perna = float(g["cabo"]["capacidade_perna_kg"])
    passadas = int(g["cabo"]["passadas"])
    r.capacidade_cabo = cap_perna * passadas
    mem.append(f"Cabo: {passadas} passadas × {fmt(cap_perna, 0)} kg = {fmt(r.capacidade_cabo, 0)} kg")
    r.checks.append(Check("Capacidade do cabo (passadas)", fmt(r.capacidade_cabo, 0, "kg"),
                          f"≥ {fmt(r.peso_total, 0)} kg", r.capacidade_cabo >= r.peso_total))
    cap_moitao = float(g["moitao"]["capacidade_t"]) * 1000
    r.checks.append(Check("Capacidade do moitão", fmt(cap_moitao, 0, "kg"), f"≥ {fmt(r.peso_total, 0)} kg",
                          cap_moitao >= r.peso_total))
    nom = float(g["capacidade_nominal_t"]) * 1000
    r.checks.append(Check("Capacidade no raio ≤ nominal", fmt(r.capacidade_raio, 0, "kg"), f"≤ {fmt(nom, 0)} kg",
                          r.capacidade_raio <= nom))

    # --- lingas ------------------------------------------------------------
    lg = ac["lingas"]
    pts = carga["pontos_icamento"]
    _, r.altura_lingas, r.angulo_perna_vertical, r.angulo_entre_pernas = geometria_lingas(pts, float(lg["comprimento_m"]))
    n_pernas = int(ac.get("n_pernas", len(pts)))
    r.n_pernas_efetivas = int(ac.get("n_pernas_efetivas", n_pernas if n_pernas <= 2 else 2))
    cosb = math.cos(math.radians(r.angulo_perna_vertical))
    r.tracao_perna = r.peso_peca / (r.n_pernas_efetivas * cosb)
    r.capacidade_perna_linga = float(lg["capacidade_por_perna_t"]) * 1000
    mem.append(f"Lingas: β = asen(r/L) = {fmt(r.angulo_perna_vertical)}° com a vertical "
               f"(ângulo entre pernas {fmt(r.angulo_entre_pernas)}°)")
    mem.append(f"Tração/perna = P / (n·cos β) = {fmt(r.peso_peca)} / ({r.n_pernas_efetivas} × {fmt(cosb, 3)}) "
               f"= {fmt(r.tracao_perna)} kg")
    r.checks.append(Check("Tração por perna de linga", fmt(r.tracao_perna, 0, "kg"),
                          f"≤ {fmt(r.capacidade_perna_linga, 0)} kg", r.tracao_perna <= r.capacidade_perna_linga))
    lim_ang = float(ac.get("angulo_max_vertical_graus", 45))
    r.checks.append(Check("Ângulo perna × vertical", fmt(r.angulo_perna_vertical, 1, "°"), f"≤ {fmt(lim_ang, 0)}°",
                          r.angulo_perna_vertical <= lim_ang))
    for nome in ("manilhas", "cintas"):
        it = ac.get(nome)
        if it and it.get("capacidade_t"):
            capm = float(it["capacidade_t"]) * 1000
            r.checks.append(Check(f"Capacidade {nome}", fmt(capm, 0, "kg"), f"≥ {fmt(r.tracao_perna, 0)} kg",
                                  capm >= r.tracao_perna))

    # --- patolamento -------------------------------------------------------
    bx, by = (float(v) for v in g["base_apoio_m"])
    if "massas" in g:
        r.carga_patola, giro = reacoes_patolas(cfg, r.peso_total, R, bx, by)
        r.carga_patola_origem = f"calculada (placa rígida, pior giro {giro:.0f}°)"
    else:
        r.carga_patola = float(pt["carga_max_patola_kg"])
        r.carga_patola_origem = pt.get("origem_carga_patola", "informada (fabricante/software)")
    d = pt["dormente"]
    r.area_patolamento_cm2 = float(d["comprimento_cm"]) * float(d["largura_cm"]) * int(d["quantidade_por_patola"])
    r.pressao_solo = r.carga_patola / r.area_patolamento_cm2
    mem.append(f"Carga máx. por patola = {fmt(r.carga_patola, 0)} kg ({r.carga_patola_origem})")
    mem.append(f"Área = {d['quantidade_por_patola']} × {fmt(float(d['comprimento_cm']), 0)} × "
               f"{fmt(float(d['largura_cm']), 0)} = {fmt(r.area_patolamento_cm2, 0)} cm²")
    mem.append(f"Pressão no solo = {fmt(r.carga_patola, 0)} / {fmt(r.area_patolamento_cm2, 0)} = "
               f"{fmt(r.pressao_solo, 2)} kg/cm²")
    if pt.get("resistencia_solo_kgcm2"):
        adm = float(pt["resistencia_solo_kgcm2"])
        r.checks.append(Check("Pressão no solo", fmt(r.pressao_solo, 2, "kg/cm²"), f"≤ {fmt(adm, 2)} kg/cm²",
                              r.pressao_solo <= adm))

    # --- vento ---------------------------------------------------------------
    if op.get("vento_previsto_ms") is not None:
        v, vadm = float(op["vento_previsto_ms"]), float(g["vento_admissivel_ms"])
        r.checks.append(Check("Vento previsto", fmt(v, 1, "m/s"), f"≤ {fmt(vadm, 1)} m/s", v <= vadm))

    # --- validade -------------------------------------------------------------
    emissao = _date(cfg["plano"]["data"])
    r.validade = _add_months(emissao, int(cfg["plano"].get("validade_meses", 12)))
    return r
