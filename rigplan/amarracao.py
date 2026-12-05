"""Amarração: lingas com CG excêntrico, pernas desiguais e balancim.

Modelo: a carga fica nivelada e o gancho fica na vertical do centro de gravidade
(CG). Todas as pernas concorrem no gancho, então o equilíbrio é só de forças no
gancho: Σ T_i·u_i = (0, 0, W), u_i = vetor unitário do ponto de içamento ao gancho.

* 2 pernas: o CG precisa estar (em planta) na reta entre os pontos;
* 3 pernas: solução única;
* 4 ou mais: hiperestático — envoltória conservadora: para cada perna, a maior
  tração entre todas as combinações de 2 e 3 pernas capazes de sustentar a carga
  sozinhas (para 4 pernas simétricas equivale a "só 2 pernas trabalham").

A altura do gancho sai da perna mais aberta com o comprimento nominal da linga;
as demais pernas recebem o "comprimento necessário" (ajuste com encurtador).
Coordenadas locais da carga (m), origem no centro da base.
"""
from __future__ import annotations

import itertools
import math
from dataclasses import dataclass, field

import numpy as np

TOL_AJUSTE_M = 0.02


@dataclass
class Perna:
    ponto: np.ndarray            # ponto de içamento (local)
    topo: np.ndarray             # ponto superior (gancho ou extremidade do balancim)
    comprimento_nominal: float
    capacidade_kg: float
    descricao: str
    manilha_t: float | None = None
    tracao_kg: float = 0.0
    nivel: str = "inferior"      # "inferior" (na carga) ou "superior" (balancim -> gancho)

    @property
    def comprimento_necessario(self):
        return float(np.linalg.norm(self.topo - self.ponto))

    @property
    def angulo_vertical(self):
        v = self.topo - self.ponto
        return math.degrees(math.atan2(math.hypot(v[0], v[1]), v[2]))


@dataclass
class Amarracao:
    tipo: str
    cg: np.ndarray
    gancho: np.ndarray
    pernas: list = field(default_factory=list)
    balancim: dict | None = None
    peso_balancim: float = 0.0
    envoltoria: bool = False
    avisos: list = field(default_factory=list)

    @property
    def inferiores(self):
        return [p for p in self.pernas if p.nivel == "inferior"]

    @property
    def superiores(self):
        return [p for p in self.pernas if p.nivel == "superior"]

    def angulo_entre_pernas(self, nivel=None):
        ps = [p for p in self.pernas if nivel is None or p.nivel == nivel]
        best = 0.0
        for a, b in itertools.combinations(ps, 2):
            u = (a.ponto - a.topo) / np.linalg.norm(a.ponto - a.topo)
            v = (b.ponto - b.topo) / np.linalg.norm(b.ponto - b.topo)
            best = max(best, math.degrees(math.acos(np.clip(np.dot(u, v), -1, 1))))
        return best


def tracoes(pontos, topo, W):
    """Trações (kg) nas pernas que concorrem em 'topo' para equilibrar W vertical.
    Retorna (trações, envoltória?)."""
    P = [np.asarray(p, float) for p in pontos]
    topo = np.asarray(topo, float)
    U = [(topo - p) / np.linalg.norm(topo - p) for p in P]
    b = np.array([0.0, 0.0, W])
    n = len(P)

    def resolve(idx):
        A = np.column_stack([U[i] for i in idx])
        T, *_ = np.linalg.lstsq(A, b, rcond=None)
        if np.linalg.norm(A @ T - b) > 1e-6 * W or (T < -1e-6 * W).any():
            return None
        return T

    if n == 1:
        T = resolve([0])
        if T is None:
            raise ValueError("perna única fora da vertical do CG")
        return [float(T[0])], False
    if n <= 3:
        T = resolve(list(range(n)))
        if T is None:
            raise ValueError("CG fora da área de suspensão dos pontos de içamento (carga tomba)")
        return [float(t) for t in T], False
    env = [0.0] * n
    achou = False
    for k in (2, 3):
        for idx in itertools.combinations(range(n), k):
            T = resolve(list(idx))
            if T is None:
                continue
            achou = True
            for i, t in zip(idx, T):
                env[i] = max(env[i], float(t))
    if not achou:
        raise ValueError("nenhuma combinação de pernas sustenta a carga — verifique o CG")
    return env, True


def _altura(pontos, cg_xy, comprimento):
    """Altura do topo acima do ponto mais alto, limitada pela perna mais aberta."""
    ztop = max(p[2] for p in pontos)
    best = None
    for p in pontos:
        r = math.hypot(p[0] - cg_xy[0], p[1] - cg_xy[1])
        if r >= comprimento:
            raise ValueError("linga curta demais para os pontos de içamento")
        h = p[2] + math.sqrt(comprimento ** 2 - r ** 2) - ztop
        best = h if best is None else min(best, h)
    return ztop + best


def resolver(cfg, peso_peca_kg) -> Amarracao:
    carga = cfg["carga"]
    ac = cfg["acessorios"]
    lg = ac["lingas"]
    pts = [np.asarray(p, float) for p in carga["pontos_icamento"]]
    cg = np.asarray(carga.get("cg") or [*np.mean([p[:2] for p in pts], axis=0), 0.0], float)
    if len(cg) == 2:
        cg = np.array([cg[0], cg[1], 0.0])
    extras = ac.get("pernas") or [{} for _ in pts]
    if len(extras) != len(pts):
        raise ValueError("acessorios.pernas deve ter um item por ponto de içamento")
    L_nom = [float(e.get("comprimento_m", lg["comprimento_m"])) for e in extras]
    cap = [float(e.get("capacidade_t", lg["capacidade_por_perna_t"])) * 1000 for e in extras]
    desc = [e.get("descricao", lg.get("descricao", "linga")) for e in extras]
    man = [e.get("manilha_t", (ac.get("manilhas") or {}).get("capacidade_t")) for e in extras]

    bal = ac.get("balancim")
    if not bal:
        # gancho na vertical do CG; altura pela perna mais restritiva
        z = min(_altura([p], cg[:2], L) for p, L in zip(pts, L_nom))
        gancho = np.array([cg[0], cg[1], z])
        am = Amarracao("lingas", cg, gancho)
        T, env = tracoes(pts, gancho, peso_peca_kg)
        am.envoltoria = env
        for p, L, c, d, m, t in zip(pts, L_nom, cap, desc, man, T):
            am.pernas.append(Perna(p, gancho, L, c, d, m, t))
    else:
        # balancim: pernas inferiores verticais, barra acima dos pontos, lingas superiores ao gancho
        if len(pts) != 2:
            raise ValueError("balancim: use 2 pontos de içamento")
        wb = float(bal.get("peso_kg", 0))
        hb = float(bal.get("altura_m", 0.4))
        tops = [p + np.array([0, 0, L]) for p, L in zip(pts, L_nom)]
        zb = max(t[2] for t in tops)
        tops = [np.array([t[0], t[1], zb]) for t in tops]
        # cargas inferiores pela regra da alavanca ao longo da barra
        a, b = tops[0][:2], tops[1][:2]
        ab = b - a
        s = float(np.dot(cg[:2] - a, ab) / np.dot(ab, ab))
        if not -1e-9 <= s <= 1 + 1e-9:
            raise ValueError("balancim: CG fora do vão entre os pontos")
        T_inf = [peso_peca_kg * (1 - s), peso_peca_kg * s]
        # CG combinado (carga + barra no meio do vão)
        mid = (a + b) / 2
        cgc = (cg[:2] * peso_peca_kg + mid * wb) / (peso_peca_kg + wb)
        sup = bal.get("lingas_superiores", {})
        Ls = float(sup.get("comprimento_m", L_nom[0]))
        ends = [np.array([t[0], t[1], zb + hb]) for t in tops]
        z = min(_altura([e], cgc, Ls) for e in ends)
        gancho = np.array([cgc[0], cgc[1], z])
        T_sup, _ = tracoes(ends, gancho, peso_peca_kg + wb)
        am = Amarracao("balancim", cg, gancho, balancim={"topo": tops, "ends": ends, "zb": zb, "hb": hb,
                                                           "comprimento": float(np.linalg.norm(ab))})
        am.peso_balancim = wb
        for p, t, L, c, d, m, tt in zip(pts, tops, L_nom, cap, desc, man, T_inf):
            am.pernas.append(Perna(p, t, L, c, d, m, tt))
        cs = float(sup.get("capacidade_por_perna_t", lg["capacidade_por_perna_t"])) * 1000
        ds = sup.get("descricao", desc[0])
        for e, tt in zip(ends, T_sup):
            am.pernas.append(Perna(e, gancho, Ls, cs, ds, None, tt, nivel="superior"))
    for p in am.pernas:
        dif = p.comprimento_necessario - p.comprimento_nominal
        if dif > TOL_AJUSTE_M:
            am.avisos.append(f"perna em ({p.ponto[0]:.2f}; {p.ponto[1]:.2f}) precisa de "
                             f"{p.comprimento_necessario:.2f} m > nominal {p.comprimento_nominal:.2f} m")
        elif dif < -TOL_AJUSTE_M:
            am.avisos.append(f"encurtar perna em ({p.ponto[0]:.2f}; {p.ponto[1]:.2f}) para "
                             f"{p.comprimento_necessario:.2f} m (nominal {p.comprimento_nominal:.2f} m)")
    return am
