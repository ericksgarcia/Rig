import math

import numpy as np
import pytest

from rigplan.amarracao import resolver, tracoes


def cfg(pontos, L=4.0, cap=8.0, cg=None, balancim=None, pernas=None):
    c = {"carga": {"pontos_icamento": pontos},
         "acessorios": {"lingas": {"comprimento_m": L, "capacidade_por_perna_t": cap, "descricao": "linga"}}}
    if cg is not None:
        c["carga"]["cg"] = cg
    if balancim:
        c["acessorios"]["balancim"] = balancim
    if pernas:
        c["acessorios"]["pernas"] = pernas
    return c


def test_duas_pernas_simetricas():
    am = resolver(cfg([[0, -1.13, 2.3], [0, 1.13, 2.3]]), 13000)
    beta = math.asin(1.13 / 4)
    for p in am.pernas:
        assert p.tracao_kg == pytest.approx(13000 / (2 * math.cos(beta)))
        assert p.comprimento_necessario == pytest.approx(4.0)
    assert am.angulo_entre_pernas() == pytest.approx(2 * math.degrees(beta))


def test_duas_pernas_cg_excentrico():
    # CG a 0,5 m do ponto A e 1,5 m do B: perna A leva mais carga
    am = resolver(cfg([[-0.5, 0, 0], [1.5, 0, 0]], L=3.0, cg=[0, 0]), 10000)
    ta, tb = (p.tracao_kg for p in am.pernas)
    va = ta * math.cos(math.radians(am.pernas[0].angulo_vertical))
    vb = tb * math.cos(math.radians(am.pernas[1].angulo_vertical))
    assert va + vb == pytest.approx(10000)
    assert va == pytest.approx(10000 * 1.5 / 2.0)  # regra da alavanca nas componentes verticais
    # a perna mais aberta tem o comprimento nominal; a outra precisa encurtar
    assert am.pernas[1].comprimento_necessario == pytest.approx(3.0)
    assert am.pernas[0].comprimento_necessario < 3.0
    assert any("encurtar" in a for a in am.avisos)


def test_cg_fora_da_linha_tomba():
    with pytest.raises(ValueError):
        resolver(cfg([[-1, 0, 0], [1, 0, 0]], cg=[0, 0.5]), 1000)


def test_tres_pernas_soma_vertical():
    pts = [[1, 0, 0], [-0.5, 0.8, 0], [-0.5, -0.8, 0]]
    am = resolver(cfg(pts, L=3.0, cg=[0.1, 0.0]), 9000)
    vert = sum(p.tracao_kg * math.cos(math.radians(p.angulo_vertical)) for p in am.pernas)
    assert vert == pytest.approx(9000)


def test_quatro_pernas_simetricas_duas_trabalham():
    pts = [[1, 1, 0], [-1, 1, 0], [-1, -1, 0], [1, -1, 0]]
    am = resolver(cfg(pts, L=3.0), 8000)
    beta = math.asin(math.sqrt(2) / 3)
    assert am.envoltoria
    for p in am.pernas:
        assert p.tracao_kg == pytest.approx(8000 / (2 * math.cos(beta)), rel=1e-6)


def test_tracoes_equilibrio_generico():
    pts = [[0, 0, 0], [2, 0, 0.5], [1, 1.5, 0.2]]
    topo = [1, 0.5, 3]
    T, env = tracoes(pts, topo, 5000)
    U = [(np.array(topo) - p) / np.linalg.norm(np.array(topo) - p) for p in np.array(pts, float)]
    assert np.allclose(sum(t * u for t, u in zip(T, U)), [0, 0, 5000])


def test_balancim():
    am = resolver(cfg([[-2, 0, 1], [2, 0, 1]], L=2.0, cg=[1, 0],
                      balancim={"peso_kg": 400, "capacidade_t": 20, "altura_m": 0.4,
                                "lingas_superiores": {"comprimento_m": 4.0, "capacidade_por_perna_t": 10}}), 10000)
    inf, sup = am.inferiores, am.superiores
    assert [p.angulo_vertical for p in inf] == pytest.approx([0, 0], abs=1e-9)
    # CG a 3 m de A e 1 m de B -> A leva 25 %, B 75 %
    assert inf[0].tracao_kg == pytest.approx(2500) and inf[1].tracao_kg == pytest.approx(7500)
    vert = sum(p.tracao_kg * math.cos(math.radians(p.angulo_vertical)) for p in sup)
    assert vert == pytest.approx(10400)
    assert am.peso_balancim == 400


def test_pernas_individuais():
    am = resolver(cfg([[-1, 0, 0], [1, 0, 0]], L=3.0,
                      pernas=[{"capacidade_t": 5, "manilha_t": 4.75}, {"capacidade_t": 3.2}]), 6000)
    assert am.pernas[0].capacidade_kg == 5000 and am.pernas[1].capacidade_kg == 3200
    assert am.pernas[0].manilha_t == 4.75
