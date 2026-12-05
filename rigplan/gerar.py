"""Gera o plano completo: DXF por folha + PDF único.

Uso:  python -m rigplan exemplos/tsl_pmc_0002_25.json -o saida/
"""
from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys

from . import folhas as F
from .calc import Check, calcular, fmt
from .modelo import MOITAO_ALTURA


def pdf_ezdxf(docs, path):
    import pymupdf
    from ezdxf.addons.drawing import Frontend, RenderContext, config, layout
    from ezdxf.addons.drawing import pymupdf as pmb

    out = pymupdf.open()
    for doc in docs:
        backend = pmb.PyMuPdfBackend()
        cfgd = config.Configuration(background_policy=config.BackgroundPolicy.WHITE,
                                    lineweight_scaling=0.6, min_lineweight=0.08)
        ctx = RenderContext(doc)
        if ctx.document_dir is None:  # documento ainda não salvo: imagens têm caminho absoluto
            import pathlib
            ctx.document_dir = pathlib.Path.cwd()
        Frontend(ctx, backend, config=cfgd).draw_layout(doc.modelspace())
        page = layout.Page(420, 297, layout.Units.mm, margins=layout.Margins.all(0))
        data = backend.get_pdf_bytes(page, settings=layout.Settings(fit_page=False, scale=1))
        out.insert_pdf(pymupdf.open("pdf", data))
    out.save(path, deflate=True)


def pdf_librecad(dxfs, path):
    exe = shutil.which("librecad")
    if not exe:
        return False
    import tempfile

    import pymupdf
    env = dict(os.environ, QT_QPA_PLATFORM="offscreen")
    out = pymupdf.open()
    with tempfile.TemporaryDirectory() as tmp:
        for dxf in dxfs:  # o dxf2pdf grava <nome>.pdf ao lado de cada DXF
            local = shutil.copy(dxf, tmp)
            subprocess.run([exe, "dxf2pdf", "-a", "-p", "420x297", local], env=env,
                           capture_output=True, text=True, timeout=300)
            pdf = os.path.splitext(local)[0] + ".pdf"
            if not os.path.exists(pdf):
                return False
            out.insert_pdf(pymupdf.open(pdf))
    out.save(path, deflate=True)
    return True


def gerar(cfg_path, outdir, librecad=False):
    with open(cfg_path, encoding="utf-8") as fh:
        cfg = json.load(fh)
    base_dir = os.path.dirname(os.path.abspath(cfg_path))
    logo = cfg["plano"]["empresa"].get("logo")
    if logo and not os.path.isabs(logo):
        logo = os.path.normpath(os.path.join(base_dir, logo))
    res = calcular(cfg, base_dir)

    posicoes = cfg.get("posicoes") or [{"nome": "Içamento", "giro_graus": 180}]
    # folga entre moitão e cabeça da lança em cada posição
    folga_min = None
    for pos in posicoes:
        _, info = F.cena_posicao(cfg, res, pos)
        folga = info["tip"][2] - 0.42 - (info["hook_z"] + MOITAO_ALTURA)
        folga_min = folga if folga_min is None else min(folga_min, folga)
    lim = float(cfg["operacao"].get("folga_min_moitao_m", 1.0))
    res.checks.append(Check("Folga moitão × cabeça da lança", fmt(folga_min, 2, "m"), f"≥ {fmt(lim, 1)} m",
                            folga_min >= lim))

    n = 3 + len(posicoes)
    sheets = [F.folha_dados(cfg, res, 1, n, logo)]
    for i, pos in enumerate(posicoes):
        fpos, _ = F.folha_posicao(cfg, res, pos, 2 + i, n, logo)
        sheets.append(fpos)
    sheets.append(F.folha_detalhes(cfg, res, n - 1, n, logo))
    sheets.append(F.folha_consideracoes(cfg, res, n, n, logo))

    os.makedirs(outdir, exist_ok=True)
    nome = cfg["plano"]["numero"].replace("/", "-")
    pdf = os.path.join(outdir, f"{nome}.pdf")
    pdf_ezdxf([f.doc for f in sheets], pdf)
    dxfs = []
    for i, f in enumerate(sheets, 1):
        p = os.path.join(outdir, f"{nome}_folha{i:02d}.dxf")
        f.salvar(p)
        dxfs.append(p)
    if librecad:
        pdf_librecad(dxfs, os.path.join(outdir, f"{nome}_librecad.pdf"))

    print(f"Plano {cfg['plano']['numero']} — {len(sheets)} folhas")
    for s in res.memorial:
        print("  ", s)
    print("Verificações:")
    for c in res.checks:
        print(f"   [{'OK ' if c.ok else 'NOK'}] {c.item}: {c.valor} (limite {c.limite})")
    print("Arquivos:", pdf, *dxfs, sep="\n   ")
    return res


def peso_total_plano(cfg):
    ac = cfg["acessorios"]
    return (float(cfg["carga"]["peso_kg"]) + float(cfg["guindaste"]["moitao"]["peso_kg"])
            + sum(float(i.get("peso_kg", 0)) * int(i.get("quantidade", 1)) for i in ac.get("itens", [])))


def main_selecionar(argv):
    from .tabela import carregar_frota, selecionar

    ap = argparse.ArgumentParser(prog="python -m rigplan selecionar",
                                 description="Seleciona guindaste/configuração/lança da frota para a carga")
    ap.add_argument("plano", nargs="?", help="JSON do plano (usa peso total e raio dele)")
    ap.add_argument("--frota", default="guindastes", help="pasta com as tabelas de carga (*.json)")
    ap.add_argument("--peso", type=float, help="peso total a içar em kg (peça + moitão + acessórios)")
    ap.add_argument("--raio", type=float, help="raio de trabalho em m")
    ap.add_argument("--altura", type=float, help="altura mínima do gancho em m (opcional)")
    ap.add_argument("--limite", type=float, default=None, help="utilização máxima em %% (padrão 80)")
    ap.add_argument("-n", type=int, default=15, help="quantas opções mostrar")
    a = ap.parse_args(argv)
    peso, raio, limite = a.peso, a.raio, a.limite
    if a.plano:
        with open(a.plano, encoding="utf-8") as fh:
            cfg = json.load(fh)
        peso = peso or peso_total_plano(cfg)
        raio = raio or float(cfg["operacao"]["raio_max_m"])
        limite = limite or float(cfg["operacao"].get("limite_utilizacao_pct", 80))
    if peso is None or raio is None:
        ap.error("informe o plano ou --peso e --raio")
    limite = limite or 80.0
    frota = carregar_frota(a.frota)
    ops = selecionar(frota, peso, raio, limite, a.altura)
    print(f"Peso total {fmt(peso, 0)} kg — raio {fmt(raio, 2)} m — limite {fmt(limite, 0)} % — "
          f"{len(frota)} guindaste(s) na frota")
    if not ops:
        print("Nenhuma configuração atende. Verifique raio, peso ou cadastre mais tabelas.")
        return 2
    print(f"{'GUINDASTE':<26}{'CONFIG.':<16}{'LANÇA':>7}{'CAPAC. kg':>11}{'UTIL.':>8}{'H CABEÇA':>10}")
    for o in ops[: a.n]:
        print(f"{o.tabela.modelo[:25]:<26}{o.config.id[:15]:<16}{fmt(o.lanca, 1):>7}{fmt(o.capacidade_kg, 0):>11}"
              f"{fmt(o.utilizacao, 1) + ' %':>8}{fmt(o.altura_cabeca, 1) + ' m':>10}")
    avisos = {o.tabela.modelo: o.tabela.situacao for o in ops if o.tabela.situacao}
    for m, sit in avisos.items():
        print(f"  * {m}: {sit}")
    return 0


def main(argv=None):
    argv = sys.argv[1:] if argv is None else argv
    if argv and argv[0] == "selecionar":
        sys.exit(main_selecionar(argv[1:]))
    ap = argparse.ArgumentParser(description="Gerador de Plano de Movimentação de Carga (rigging)")
    ap.add_argument("config", help="arquivo JSON do plano")
    ap.add_argument("-o", "--saida", default="saida")
    ap.add_argument("--librecad", action="store_true", help="também gera PDF pelo LibreCAD (dxf2pdf)")
    a = ap.parse_args(argv)
    try:
        res = gerar(a.config, a.saida, a.librecad)
    except ValueError as e:
        sys.exit(f"ERRO: {e}")
    sys.exit(0 if all(c.ok for c in res.checks) else 2)


if __name__ == "__main__":
    main()
