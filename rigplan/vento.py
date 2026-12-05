"""Vento na carga.

As tabelas de carga (EN 13000) admitem a velocidade de vento da tabela para uma
área exposta de até 1,2 m² por tonelada de carga içada. Para cargas com mais
área por tonelada a velocidade admissível deve ser reduzida:

    A_w   = A_p · c_w                     (área exposta ao vento, m²)
    v_adm = v_tab · √(1,2 m²/t · m_H / A_w)   se A_w / m_H > 1,2 m²/t
    v_adm = v_tab                             caso contrário (nunca maior que a tabela)

m_H = carga içada em t (peça + moitão + acessórios). v = rajada de 3 s na
altura máxima da lança. Fórmula do método da Liebherr ("Influence of wind on
crane operation", método 2) — CONFERIR no manual do fabricante do guindaste;
quando o fabricante fornecer diagrama/cálculo próprio, ele prevalece.
"""
from __future__ import annotations

import math

import numpy as np

AREA_PADRAO_M2_T = 1.2

# c_w adotado quando o plano não informa o coeficiente de forma da peça (conservador)
CW_PADRAO = 2.4


def area_projetada(cena, passo_graus=15):
    """Maior área de silhueta (m²) vista na horizontal, girando o vento 0–180°.
    Retorna (área, azimute do vento)."""
    from shapely.geometry import Polygon
    from shapely.ops import unary_union

    from .geom import View, render

    melhor = (0.0, 0.0)
    for a in np.arange(0, 180, passo_graus):
        v = View.elevation(float(a))
        polys = []
        for it in render(cena, v):
            if it[0] == "face":
                p = Polygon(it[1])
                if p.is_valid and p.area > 1e-9:
                    polys.append(p)
        if polys:
            area = unary_union(polys).area
            if area > melhor[0]:
                melhor = (area, float(a))
    return melhor


def vento_admissivel(v_tab, area_p_m2, cw, carga_t):
    """Retorna (v_adm, A_w, razão m²/t)."""
    aw = area_p_m2 * cw
    razao = aw / carga_t
    if razao <= AREA_PADRAO_M2_T:
        return v_tab, aw, razao
    return v_tab * math.sqrt(AREA_PADRAO_M2_T * carga_t / aw), aw, razao


def beaufort(v):
    lim = [0.3, 1.6, 3.4, 5.5, 8.0, 10.8, 13.9, 17.2, 20.8, 24.5, 28.5, 32.7]
    for i, x in enumerate(lim):
        if v < x:
            return i
    return 12
