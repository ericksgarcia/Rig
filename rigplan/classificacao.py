"""Classificação do içamento (rotina × crítico) e listas de verificação.

Os critérios são configuráveis em `classificacao` no plano. Padrões adotados
(ajuste ao procedimento da empresa / cliente):

* utilização ≥ 75 % da capacidade no raio;
* peso ≥ `peso_critico_t` (se informado);
* dois ou mais guindastes (tandem);
* carga sobre área ocupada / instalações em operação;
* içamento de pessoas;
* rede elétrica ou obstáculo com folga abaixo do exigido, ou rede a menos de
  2× a distância de segurança;
* verificações reprovadas no plano.

A ASME P30.1 separa plano "padrão" e plano "crítico" sem fixar os números; a
NR-18 (item 18.10.1.17) define o conteúdo mínimo do plano de cargas — confira a
redação vigente no gov.br.
"""
from __future__ import annotations

from .calc import fmt

# Tópicos do item 18.10.1.17 da NR-18 (resumo; confira o texto oficial vigente)
NR18_TOPICOS = [
    ("Documentação do equipamento e do responsável pela montagem, desmontagem e manutenção", "anexar"),
    ("Inventário dos acessórios de içamento (com capacidade e identificação)", "folha 1 — item 3"),
    ("Medidas de isolamento das áreas sob cargas suspensas e adjacentes", "planta de locação"),
    ("Lista de verificação do equipamento e dispositivos auxiliares (fabricante, locador ou PLH)", "anexar"),
    ("Lista de verificação da plataforma de carga e descarga, quando houver", "anexar / N/A"),
    ("Situações singulares de alto risco (ensaios, treinamentos preliminares etc.)", "avaliar"),
    ("Medidas complementares quando houver outro equipamento de guindar no local", "avaliar"),
    ("Plano elaborado por profissional legalmente habilitado e contemplado no PGR", "folha 1 — assinaturas"),
]

PRE_ICAMENTO = [
    "Terreno conferido / preparado para a pressão exigida (item 4)",
    "Patolas totalmente na base de apoio prevista e guindaste nivelado",
    "Configuração do guindaste conforme o plano (contrapeso, lança, passadas)",
    "Limitador de momento (LMI) configurado e testado",
    "Anemômetro funcionando; vento abaixo do admissível do plano",
    "Peso da carga, pontos de içamento e CG confirmados",
    "Acessórios inspecionados, identificados e com capacidade adequada",
    "Área isolada e sinalizada conforme a planta de locação",
    "Sinaleiro/amarrador definido e comunicação (rádio) testada",
    "Rede elétrica desenergizada ou distância de segurança garantida",
    "Interferências conferidas no local (obstáculos, outros equipamentos)",
    "APR / permissão de trabalho emitidas; reunião pré-tarefa realizada",
]


def classificar(cfg, res, analise=None):
    c = cfg.get("classificacao") or {}
    motivos = []
    lim = float(c.get("limite_critico_pct", 75))
    if res.utilizacao >= lim:
        motivos.append(f"utilização {fmt(res.utilizacao, 1)} % ≥ {fmt(lim, 0)} %")
    if c.get("peso_critico_t") and res.peso_total / 1000 >= float(c["peso_critico_t"]):
        motivos.append(f"peso {fmt(res.peso_total / 1000, 1)} t ≥ {fmt(float(c['peso_critico_t']), 1)} t")
    if c.get("tandem"):
        motivos.append("içamento com dois ou mais guindastes")
    if c.get("sobre_area_ocupada"):
        motivos.append("carga sobre área ocupada / instalação em operação")
    if c.get("icamento_pessoas"):
        motivos.append("içamento de pessoas")
    for m in c.get("outros", []):
        motivos.append(m)
    if analise is not None:
        for r in analise.resultados:
            if r.tipo == "rede" and r.exigido is not None and r.distancia < 2 * r.exigido:
                motivos.append(f"proximidade de rede elétrica: {r.nome} a {fmt(r.distancia, 2)} m")
            elif r.tipo == "rede" and r.exigido is None:
                motivos.append(f"rede elétrica sem distância de segurança informada: {r.nome}")
            elif r.ok is False:
                motivos.append(f"interferência: {r.nome} ({r.tipo}) a {fmt(r.distancia, 2)} m")
    if any(ch.ok is False for ch in res.checks):
        motivos.append("há verificações NÃO OK no plano")
    critico = bool(motivos) or bool(c.get("forcar_critico"))
    if c.get("forcar_critico") and not motivos:
        motivos.append("classificado como crítico pelo responsável")
    return critico, motivos
