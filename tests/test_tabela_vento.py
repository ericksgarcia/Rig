"""Testes da tabela de carga digital, seleção de guindaste e vento na carga.
As tabelas em tests/dados são FICTÍCIAS (só para teste)."""
import copy
import json
import math
import os

import numpy as np
import pytest

from rigplan.calc import calcular
from rigplan.geom import Scene, box, cylinder
from rigplan.tabela import TabelaCarga, carregar_frota, ler_csv, selecionar
from rigplan.vento import area_projetada, vento_admissivel

AQUI = os.path.dirname(__file__)
DADOS = os.path.join(AQUI, "dados")
RAIZ = os.path.dirname(AQUI)


@pytest.fixture
def t50():
    return TabelaCarga(os.path.join(DADOS, "ficticio_50t.json")).config("CP8")


# ---------------------------------------------------------------- tabela ----
def test_valor_exato(t50):
    assert t50.capacidade(15.0, 8.0).capacidade_kg == 17000


def test_raio_intermediario_usa_proximo_maior(t50):
    q = t50.capacidade(15.0, 6.0)  # entre 5 e 8 -> usa 8
    assert q.capacidade_kg == 17000 and q.raio_usado == 8.0


def test_lanca_intermediaria_usa_menor_das_vizinhas(t50):
    # raio 12: lança 15 = 9,0 t, lança 20 = 9,5 t -> 17,5 m usa 9,0
    assert t50.capacidade(17.5, 12.0).capacidade_kg == 9000
    # raio 5: lança 10 = 30, lança 15 = 28 -> 12 m usa 28
    assert t50.capacidade(12.0, 5.0).capacidade_kg == 28000


def test_celula_vazia_nao_permitido(t50):
    assert t50.capacidade(20.0, 3.0).capacidade_kg is None
    assert t50.capacidade(12.0, 10.0).capacidade_kg is None  # vizinha 10 m vazia


def test_fora_da_tabela(t50):
    assert t50.capacidade(15.0, 12.5).capacidade_kg is None  # raio acima do máximo
    assert t50.capacidade(25.0, 5.0).capacidade_kg is None   # lança acima do máximo
    assert t50.capacidade(8.0, 5.0).capacidade_kg is None    # lança abaixo do mínimo


def test_raio_abaixo_do_minimo_usa_primeira_linha(t50):
    assert t50.capacidade(10.0, 2.0).capacidade_kg == 50000


def test_csv_decimal_virgula():
    raios, lancas, mat = ler_csv(os.path.join(DADOS, "ficticio_100t_cp20.csv"))
    assert raios == [5.0, 10.0, 15.0] and lancas == [12.0, 24.0]
    assert mat[2] == [None, 16.0]


def test_matriz_inconsistente(tmp_path):
    p = tmp_path / "ruim.json"
    p.write_text(json.dumps({"modelo": "X", "configuracoes": [
        {"id": "A", "lancas_m": [10, 20], "raios_m": [3, 5], "capacidades_t": [[1, 2]]}]}))
    with pytest.raises(ValueError):
        TabelaCarga(str(p))


def test_selecao_prefere_menor_guindaste():
    frota = carregar_frota(DADOS)
    ops = selecionar(frota, 8000, 10.0, limite_pct=80)
    assert ops, "deveria haver opção"
    assert ops[0].tabela.modelo.startswith("FICTICIO 50T")
    assert all(o.utilizacao <= 80 for o in ops)
    # 50T: raio 10 -> lança 15 = 12 t (66,7 %), lança 20 = 11,5 t (69,6 %); 10 m vazio
    l50 = {o.lanca: round(o.utilizacao, 1) for o in ops if o.tabela.modelo.startswith("FICTICIO 50T")}
    assert l50 == {15.0: 66.7, 20.0: 69.6}


def test_selecao_altura_minima():
    frota = carregar_frota(DADOS)
    ops = selecionar(frota, 8000, 10.0, 80, altura_gancho_min_m=18.0)
    assert all(o.altura_cabeca - 3.0 >= 18.0 for o in ops)
    assert ops and all(o.lanca >= 20 for o in ops)


# ----------------------------------------------------------------- vento ----
def test_vento_sem_reducao_ate_1_2():
    v, aw, razao = vento_admissivel(9.9, 10.0, 1.2, 10.0)  # 1,2 m²/t exatos
    assert v == 9.9 and math.isclose(razao, 1.2)


def test_vento_nunca_aumenta():
    v, _, _ = vento_admissivel(9.9, 2.0, 1.0, 20.0)
    assert v == 9.9


def test_vento_reduzido():
    # 70 t, A_w = 110 m² -> 1,57 m²/t ; v = v_tab * sqrt(1,2*70/110)
    v, aw, razao = vento_admissivel(11.2, 110.0, 1.0, 70.0)
    assert math.isclose(v, 11.2 * math.sqrt(1.2 * 70 / 110))
    assert v < 11.2


def test_area_projetada_caixa():
    sc = box((0, 0, 0), (4.0, 1.0, 2.0), "X")  # maior face: 4 x 2 = 8 m²
    a, _ = area_projetada(sc, passo_graus=15)
    assert a == pytest.approx(8.0, rel=1e-6) or a > 8.0  # vista oblíqua pode ser maior
    assert a <= math.hypot(4, 1) * 2 + 1e-6


def test_area_projetada_cilindro():
    sc = cylinder((0, 0, 1), (2, 0, 1), 1.0, "X", n=48)  # lateral: 2 x 2 = 4 m²
    a, _ = area_projetada(sc, passo_graus=15)
    assert a == pytest.approx(4.0, rel=0.02) or a > 4.0
    assert a < 4.0 + math.pi + 0.1


# ------------------------------------------------------------- integração ----
def _cfg():
    with open(os.path.join(RAIZ, "exemplos", "tsl_pmc_0002_25.json"), encoding="utf-8") as fh:
        return json.load(fh)


def test_exemplo_usa_tabela():
    r = calcular(_cfg(), os.path.join(RAIZ, "exemplos"))
    assert r.capacidade_raio == 19000
    assert r.fonte_capacidade.startswith("TABELA SANY STC800T5")
    assert round(r.utilizacao, 1) == 72.4
    assert all(c.ok is not False for c in r.checks)
    # sem fm/fv e sem laudo: verificações ficam N/V (None), nunca aprovadas por omissão
    assert any(c.ok is None for c in r.checks)


def test_capacidade_informada_maior_que_tabela_vale_tabela():
    cfg = _cfg()
    cfg["operacao"]["capacidade_raio_max_kg"] = 25000
    cfg["operacao"]["capacidade_raio_min_kg"] = 25000
    r = calcular(cfg, os.path.join(RAIZ, "exemplos"))
    assert r.capacidade_raio == 19000
    assert any("vale a da tabela" in m for m in r.memorial)


def test_raio_fora_da_tabela_erro():
    cfg = _cfg()
    cfg["operacao"]["raio_max_m"] = 14.0
    with pytest.raises(ValueError, match="raio"):
        calcular(cfg, os.path.join(RAIZ, "exemplos"))


def test_contrapeso_diferente_da_tabela_nok():
    cfg = _cfg()
    cfg["guindaste"]["contrapeso_t"] = 10
    r = calcular(cfg, os.path.join(RAIZ, "exemplos"))
    assert not next(c for c in r.checks if c.item == "Contrapeso = tabela").ok


def test_vento_previsto_compara_com_corrigido():
    cfg = _cfg()
    cfg["carga"]["vento"] = {"area_projetada_m2": 30.0, "cw": 1.5}
    cfg["operacao"]["vento_previsto_ms"] = 9.0
    r = calcular(cfg, os.path.join(RAIZ, "exemplos"))
    m = r.peso_total / 1000
    esperado = 9.9 * math.sqrt(1.2 * m / 45.0)
    assert r.vento_admissivel == pytest.approx(esperado)
    chk = next(c for c in r.checks if c.item == "Vento previsto")
    assert chk.ok == (9.0 <= esperado)


def test_sem_capacidade_erro():
    cfg = _cfg()
    del cfg["operacao"]["tabela_carga"]
    with pytest.raises(ValueError):
        calcular(cfg, os.path.join(RAIZ, "exemplos"))


def test_gera_plano(tmp_path):
    from rigplan.gerar import gerar
    res = gerar(os.path.join(RAIZ, "exemplos", "tsl_pmc_0002_25.json"), str(tmp_path))
    assert (tmp_path / "PMC-0002.25.pdf").exists()
    assert len(list(tmp_path.glob("*.dxf"))) == 8
    assert res.vento_admissivel <= res.vento_tabela
    import pymupdf
    assert pymupdf.open(str(tmp_path / "PMC-0002.25.pdf"))[0].get_images(), "logo não renderizado"
