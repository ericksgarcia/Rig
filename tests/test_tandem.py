import copy
import json
import os

import numpy as np
import pytest

from rigplan.tandem import Tandem

AQUI = os.path.dirname(__file__)
EX = os.path.join(AQUI, "..", "exemplos", "motoniveladora")
CFG = os.path.join(EX, "motoniveladora_tandem.json")


@pytest.fixture(scope="module")
def cfg():
    with open(CFG, encoding="utf-8") as fh:
        return json.load(fh)


@pytest.fixture(scope="module")
def tdm(cfg):
    return Tandem(copy.deepcopy(cfg), EX)


def test_regra_da_alavanca(tdm):
    W = tdm.W
    a, b = tdm.a, tdm.d - tdm.a
    assert sum(tdm.parcela_nominal) == pytest.approx(W)
    assert tdm.parcela_nominal[0] == pytest.approx(W * b / tdm.d)
    assert tdm.parcela_nominal[1] == pytest.approx(W * a / tdm.d)


def test_incerteza_cg_aumenta_parcela(tdm):
    for nom, proj in zip(tdm.parcela_nominal, tdm.parcela_projeto):
        assert proj > nom
        # ±δ ao longo do eixo: acréscimo = W·δ/d
        assert proj - nom == pytest.approx(min(tdm.W, nom + tdm.W * tdm.delta / tdm.d) - nom)
    assert sum(tdm.parcela_projeto) > tdm.W


def test_subconfig_peso_e_raios(tdm):
    for i, sub in enumerate(tdm.subs):
        assert sub["carga"]["peso_kg"] == pytest.approx(tdm.parcela_projeto[i], abs=0.1)
        assert sub["carga"]["peso_total_peca_kg"] == pytest.approx(tdm.W)
        op = sub["operacao"]
        assert op["raio_min_m"] <= op["raio_max_m"]
        assert op["limite_utilizacao_pct"] == tdm.lim
        for pos in sub["posicoes"]:
            assert op["raio_min_m"] - 1e-6 <= pos["raio_m"] <= op["raio_max_m"] + 1e-6


def test_utilizacao_e_distancia(tdm):
    for r in tdm.res:
        assert r.utilizacao <= tdm.lim
    assert tdm.dist_lancas >= tdm.folga_lancas
    assert all(c.ok is not False for c in tdm.checks)


def test_lancas_proximas_reprovam(cfg):
    c = copy.deepcopy(cfg)
    c["tandem"]["folga_lancas_m"] = 50.0
    t = Tandem(c, EX)
    assert any(c.ok is False for c in t.checks)


def test_gerar_completo(cfg, tmp_path):
    from rigplan.gerar import gerar
    t = gerar(CFG, str(tmp_path))
    dxfs = sorted(p for p in os.listdir(tmp_path) if p.endswith(".dxf"))
    assert len(dxfs) == 12
    assert any(p.endswith(".pdf") for p in os.listdir(tmp_path))
    critico, motivos = t.classificacao
    assert critico and any("dois ou mais" in m for m in motivos)


REP = os.path.join(EX, "pmc_0014_26_reproducao.json")


def test_reproducao_pmc_0014_26(tmp_path):
    """Mesmos dados do plano manual PMC-0014.26: resultados têm que bater com o plano da TSL."""
    from rigplan.gerar import gerar
    t = gerar(REP, str(tmp_path))
    r1, r2 = t.res
    assert t.parcela_nominal[0] == pytest.approx(12600, abs=1)   # 70 % no guindaste traseiro
    assert r1.utilizacao == pytest.approx(57.4, abs=0.2)          # PMC: 57,4 %
    assert r2.utilizacao == pytest.approx(34.1, abs=0.2)          # PMC: 34,1 %
    assert r1.peso_cabo == pytest.approx(11.5 * 1.81 * 4)
    assert r2.peso_cabo == pytest.approx(58.0)                     # PMC: 58,0 kg
    assert r1.pressao_solo == pytest.approx(40040 / 11200, abs=0.01)  # PMC: 3,57 kg/cm²
    assert r2.pressao_solo == pytest.approx(34255 / 11200, abs=0.01)  # PMC: 3,05 kg/cm²
    dxfs = [p for p in os.listdir(tmp_path) if p.endswith(".dxf")]
    assert len(dxfs) == 6                                          # padrão compacto = 6 folhas


def test_bloco_dxf_da_carga_na_planta(tmp_path):
    """Com carga.desenho, a planta insere o bloco real CARGA_TOPO no lugar do modelo 3D."""
    import ezdxf
    from rigplan.gerar import gerar
    gerar(REP, str(tmp_path))
    doc = ezdxf.readfile(os.path.join(tmp_path, "PMC-0014.26-R_folha03.dxf"))
    nomes = {e.dxf.name for e in doc.modelspace().query("INSERT")}
    assert "CARGA_TOPO" in nomes
    # STC600 com desenho real (vetorizado do catálogo SANY): chassi e superestrutura em bloco
    assert {"CHASSI_TOPO", "SUPER_TOPO"} <= nomes


def test_blocos_stc600s_escala():
    """Blocos extraídos do catálogo: base de patolas 6000 x 7200 mm e origem no centro de giro."""
    import ezdxf
    import numpy as np
    doc = ezdxf.readfile(os.path.join(os.path.dirname(__file__), "..", "guindastes", "sany_stc600s_blocos.dxf"))
    from ezdxf import bbox
    e = bbox.extents(doc.blocks["CHASSI_TOPO"])
    assert e.extmin.y == pytest.approx(-3850, abs=150) and e.extmax.y == pytest.approx(3850, abs=150)
    lat = bbox.extents(doc.blocks["CHASSI_LATERAL"])
    assert lat.extmin.y == pytest.approx(0, abs=80)                     # pneus no solo
    # chassi: 11 720 mm do para-choque à traseira (2650+1450+4200+1350+2070) + estepe/caixa traseira
    assert lat.extmax.x == pytest.approx(8270, abs=250) and -3950 < lat.extmin.x < -3450
