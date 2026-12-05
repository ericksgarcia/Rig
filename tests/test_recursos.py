"""Testes dos itens 3–9: patolamento, interferências, classificação, fundo, blocos/malhas, alcance."""
import json
import math
import os

import numpy as np
import pytest

from rigplan import blocos
from rigplan import interferencias as I
from rigplan.calc import calcular
from rigplan.classificacao import classificar
from rigplan.patolamento import Camada, calcular as patolar

RAIZ = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEMO = os.path.join(RAIZ, "exemplos", "demo", "demo_recursos.json")
TSL = os.path.join(RAIZ, "exemplos", "tsl_pmc_0002_25.json")


def _load(p):
    with open(p, encoding="utf-8") as fh:
        return json.load(fh)


# ------------------------------------------------------------------ patolamento
def test_espraiamento_45_graus():
    c = Camada("chapa", 2.0, 2.0, 0.10, 1, "x", None, None)
    cam, (dx, dy), p = patolar(10000, 0.6, [c])
    assert (dx, dy) == pytest.approx((0.8, 0.8))          # 0,6 + 2·0,10
    assert p == pytest.approx(10000 / (0.8 * 0.8 * 1e4))
    assert cam[0].verificada is None and "45" in cam[0].metodo


def test_area_total_so_se_verificada():
    rig = Camada("chapa", 1.2, 1.2, 0.05, 1, "x", 250, 145)
    _, (dx, dy), _ = patolar(10000, 0.6, [rig])
    assert (dx, dy) == pytest.approx((1.2, 1.2))
    fraca = Camada("chapa", 1.2, 1.2, 0.05, 1, "x", 5, 1)  # tensões admissíveis baixas: reprova
    cam, (dx, dy), _ = patolar(10000, 0.6, [fraca])
    assert cam[0].verificada is False and dx < 1.2


def test_flexao_balanco():
    c = Camada("chapa", 1.6, 1.6, 0.04, 1, "x", 1e9, 1e9)
    patolar(20000, 0.6, [c])
    q = 20000 * 9.81 / (1.6 * 1.6)
    cl = 0.5
    assert c.sigma_mpa == pytest.approx(3 * q * cl ** 2 / 0.04 ** 2 / 1e6)
    assert c.tau_mpa == pytest.approx(1.5 * q * cl / 0.04 / 1e6)


def test_dormentes_so_pecas_tocadas():
    # 6 dormentes de 0,2 m (-0,6..0,6); sapata de 0,6 m (-0,3..0,3) toca 4 peças -> 0,8 m
    c = Camada("dormentes", 1.4, 0.2, 0.2, 6, "x", 1e9, 1e9)
    patolar(10000, 0.6, [c])
    assert c.rigida == pytest.approx((1.4, 0.8))
    c = Camada("dormentes", 1.4, 0.2, 0.2, 6, "x", 1e9, 1e9)
    patolar(10000, 0.4, [c])          # -0,2..0,2: só as 2 centrais
    assert c.rigida == pytest.approx((1.4, 0.4))


# ------------------------------------------------------------------ geometria
def test_distancias():
    d, _, _ = I.dist_seg_seg((0, 0, 0), (10, 0, 0), (5, 3, -1), (5, 3, 1))
    assert d == pytest.approx(3)
    assert I.dist_ponto_caixa((5, 0, 1), (0, 0, 0), (2, 2, 2), 0) == pytest.approx(4)
    assert I.dist_ponto_caixa((0, 0, 3), (0, 0, 0), (2, 2, 2), 45) == pytest.approx(1)
    assert I.dist_ponto_caixa((0.5, 0.5, 1), (0, 0, 0), (2, 2, 2), 30) == 0


def test_sentido_giro():
    assert I._sentido(180, 77, "menor") == pytest.approx(-103)
    assert I._sentido(180, 77, "anti-horario") == pytest.approx(257)
    assert I._sentido(10, 350, "horario") == pytest.approx(-20)


# ------------------------------------------------------------------ demo completo
@pytest.fixture(scope="module")
def demo():
    from rigplan import folhas as F
    cfg = _load(DEMO)
    res = calcular(cfg, os.path.dirname(DEMO))
    res.desenho = (None, {})
    an = I.analisar(cfg, res, cfg["posicoes"], lambda pos: F.cena_posicao(cfg, res, pos))
    return cfg, res, an


def test_demo_interferencias(demo):
    cfg, res, an = demo
    nomes = {(r.nome, r.tipo): r for r in an.resultados}
    assert ("Galpão existente", "obstáculo") in nomes
    assert all(r.ok for r in an.resultados)          # giro anti-horário com gancho a 18 m
    assert 4.0 < an.raio_cauda < 4.5
    assert an.isolamento.area > 100
    assert an.isolamento.contains(__import__("shapely.geometry", fromlist=["Point"]).Point(0, 0))


def test_demo_giro_curto_colide(demo):
    from rigplan import folhas as F
    cfg, res, _ = demo
    cfg = json.loads(json.dumps(cfg))
    cfg["interferencias"]["giro"] = {"sentido": "menor"}
    an = I.analisar(cfg, res, cfg["posicoes"], lambda pos: F.cena_posicao(cfg, res, pos))
    galpao = [r for r in an.resultados if r.nome == "Galpão existente" and r.tipo == "obstáculo"][0]
    assert galpao.ok is False


def test_rede_sem_distancia_fica_nv(demo):
    from rigplan import folhas as F
    cfg, res, _ = demo
    cfg = json.loads(json.dumps(cfg))
    del cfg["interferencias"]["redes"][0]["distancia_seguranca_m"]
    an = I.analisar(cfg, res, cfg["posicoes"], lambda pos: F.cena_posicao(cfg, res, pos))
    rede = [r for r in an.resultados if r.tipo == "rede"][0]
    assert rede.ok is None and rede.exigido is None
    critico, motivos = classificar(cfg, res, an)
    assert critico and any("sem distância" in m for m in motivos)


def test_classificacao(demo):
    cfg, res, an = demo
    critico, motivos = classificar(cfg, res, an)
    assert critico and any("rede elétrica" in m for m in motivos)
    tsl = _load(TSL)
    r = calcular(tsl, os.path.join(RAIZ, "exemplos"))
    assert classificar(tsl, r) == (False, [])
    tsl["classificacao"] = {"limite_critico_pct": 70}
    critico, motivos = classificar(tsl, r)
    assert critico and "utilização" in motivos[0]


# ------------------------------------------------------------------ blocos e malhas
def test_stl_ida_e_volta(tmp_path):
    from rigplan.geom import Scene, box
    sc = Scene().add(box((0, 0, 0), (1, 2, 3), "X"))
    p = str(tmp_path / "caixa.stl")
    blocos.salvar_stl(sc, p)
    V, F = blocos.ler_malha(p)
    assert len(V) == 8 and len(F) == 12
    assert V.max(axis=0) == pytest.approx([1, 2, 3])
    ms = blocos.malha_scene(V, F, "X")
    # arestas da diagonal das faces planas são suaves (vizinhas coplanares)
    duras = sum(1 for f in ms.faces for n in f.neighbors if n is None)
    assert duras == 24  # 12 arestas da caixa × 2 lados


def test_obj(tmp_path):
    p = tmp_path / "t.obj"
    p.write_text("v 0 0 0\nv 1000 0 0\nv 0 1000 0\nv 0 0 1000\nf 1 2 3\nf 1 2 4\nf 1 3 4\nf 2 3 4\n")
    V, F = blocos.ler_malha(str(p), 0.001)
    assert V.max() == pytest.approx(1.0) and len(F) == 4


def test_modelo_blocos_e_plano_com_blocos(tmp_path):
    from rigplan.gerar import gerar, main_modelo_blocos
    dxf = str(tmp_path / "blocos.dxf")
    assert main_modelo_blocos([TSL, dxf, "--stl"]) == 0
    import ezdxf
    doc = ezdxf.readfile(dxf)
    assert set(blocos.BLOCOS) <= {b.name for b in doc.blocks}
    cfg = _load(TSL)
    ex = os.path.join(RAIZ, "exemplos")
    cfg["plano"]["empresa"]["logo"] = os.path.join(ex, cfg["plano"]["empresa"]["logo"])
    cfg["operacao"]["tabela_carga"] = os.path.join(ex, cfg["operacao"]["tabela_carga"])
    cfg["guindaste"]["desenho"] = {"blocos_dxf": dxf, "unidade": "mm",
                                   "malhas": {"moitao": str(tmp_path / "moitao.stl")}, "unidade_malhas": "m"}
    p = tmp_path / "plano.json"
    p.write_text(json.dumps(cfg), encoding="utf-8")
    gerar(str(p), str(tmp_path / "out"))
    f2 = ezdxf.readfile(str(tmp_path / "out" / "PMC-0002.25_folha02.dxf"))
    ins = {e.dxf.name for e in f2.modelspace().query("INSERT")}
    assert {"CHASSI_TOPO", "SUPER_TOPO", "SUPER_LATERAL", "LANCA_BASE_LATERAL"} <= ins
    # marcas de origem não entram no plano
    assert not [e for e in f2.blocks["SUPER_TOPO"] if e.dxf.layer.upper() == "ORIGEM"]


# ------------------------------------------------------------------ fundo do local
def test_fundo_dxf(tmp_path):
    import ezdxf

    from rigplan import local
    from rigplan.desenho import Folha
    d = ezdxf.new()
    d.modelspace().add_line((100000, 50000), (110000, 50000), dxfattribs={"layer": "VIAS"})
    d.modelspace().add_line((100000, 50000), (100000, 60000), dxfattribs={"layer": "OUTRA"})
    p = str(tmp_path / "planta.dxf")
    d.saveas(p)
    spec = {"arquivo": p, "unidade": "mm", "ponto_centro_giro": [100000, 50000], "rotacao_graus": 90,
            "camadas": ["VIAS"]}
    segs = local.segmentos_dxf(spec, ".")
    assert len(segs) == 1
    # eixo X do guindaste está a 90° na planta: a linha +X da planta vira -Y do guindaste
    assert segs[0][-1] == pytest.approx([0, -10])
    f = Folha()
    n = local.desenha_dxf(f, spec, ".", lambda q: np.asarray(q) * 2 + 100, 2, (0, 0, 400, 280))
    assert n == 1


def test_fundo_imagem_registro():
    """Pixel do centro de giro da imagem do demo cai no centro de giro do desenho."""
    from rigplan import local
    from rigplan.desenho import Folha
    cfg = _load(DEMO)
    f = Folha()
    T = lambda q: np.asarray(q, float) * 4 + np.array([200.0, 150.0])
    img = local.desenha_imagem(f, cfg["local"]["imagem"], os.path.dirname(DEMO), T, 4, (12, 12, 400, 280))
    s = cfg["local"]["imagem"]["m_por_px"]
    cx, cy = cfg["local"]["imagem"]["px_centro_giro"]
    W, H = list(img.dxf.image_size)[:2]
    ins = np.array(img.dxf.insert)[:2]
    u, v = np.array(img.dxf.u_pixel)[:2], np.array(img.dxf.v_pixel)[:2]
    p = ins + u * cx + v * (H - cy)
    assert p == pytest.approx([200, 150], abs=0.05)
    assert np.linalg.norm(u) == pytest.approx(s * 4)


# ------------------------------------------------------------------ geração completa do demo
def test_gera_demo(tmp_path):
    from rigplan.gerar import gerar
    res = gerar(DEMO, str(tmp_path))
    assert len(list(tmp_path.glob("*.dxf"))) == 8  # 6 + 2 posições
    assert res.classificacao[0] is True
    assert all(c.ok is not False for c in res.checks)
    assert res.amarracao.tipo == "balancim"
    import ezdxf
    txt = " ".join(e.dxf.text for p in sorted(tmp_path.glob("*.dxf"))
                   for e in ezdxf.readfile(str(p)).modelspace().query("TEXT"))
    for s in ("DIAGRAMA DE ALCANCE", "PLANTA DE LOCAÇÃO", "IÇAMENTO CRÍTICO", "ÁREA DE ISOLAMENTO"):
        assert s in txt


def test_reacao_patola_simplificada_unesp():
    """Método dos TCCs: FS = CBE·R/DS + (PG+CW)/4 (UNESP: 17.020,4·5/3,87 + 31.620/4 = 29.895 kg)."""
    import copy
    c = _load(os.path.join(os.path.dirname(__file__), "..", "exemplos", "cegos", "unesp_transformador_br300.json"))
    c = copy.deepcopy(c)
    c["guindaste"]["peso_proprio_kg"] = 31620
    c["patolamento"]["metodo_reacao"] = "simplificado"
    r = calcular(c, os.path.join(os.path.dirname(__file__), "..", "exemplos", "cegos"))
    esperado = r.peso_total * 5.0 / math.hypot(4.88 / 2, 6.0 / 2) + 31620 / 4
    assert r.carga_patola == pytest.approx(esperado)
    assert abs(r.carga_patola - 29895) < 60  # diferença só do peso da linga adotado
