"""Tabelas de carga digitais e seleção de guindaste.

Arquivo JSON por guindaste (ver guindastes/LEIA-ME.md). Cada configuração
(contrapeso + base de patolas + área de giro) tem uma matriz raio × lança, em
toneladas, digitada da tabela do fabricante — direto no JSON ou num CSV:

    raio;10,9;15,0;21,9
    3,0;80;55;
    11,0;;22,5;19,0

Regras conservadoras de consulta (nunca a favor da segurança):
* raio que não está na tabela -> usa o PRÓXIMO RAIO MAIOR;
* lança que não está na tabela -> usa o MENOR valor entre as duas lanças vizinhas;
* célula vazia / fora da tabela -> não permitido (None).
"""
from __future__ import annotations

import csv
import glob
import json
import math
import os
from dataclasses import dataclass

TOL = 1e-6


def _br(x):
    return f"{x:g}".replace(".", ",")


def _num(s):
    s = str(s).strip().replace(" ", "")
    if s in ("", "-", "—", "x", "X", "None", "null"):
        return None
    if "," in s and "." in s:
        s = s.replace(".", "").replace(",", ".")
    else:
        s = s.replace(",", ".")
    return float(s)


def ler_csv(path):
    """CSV raio × lança (separador ; ou ,). Retorna (raios, lancas, matriz)."""
    with open(path, encoding="utf-8-sig") as fh:
        txt = fh.read()
    sep = ";" if txt.count(";") >= txt.count("\t") and ";" in txt else ("\t" if "\t" in txt else ",")
    rows = [r for r in csv.reader(txt.splitlines(), delimiter=sep) if any(c.strip() for c in r)]
    lancas = [_num(c) for c in rows[0][1:]]
    raios, mat = [], []
    for r in rows[1:]:
        raios.append(_num(r[0]))
        vals = [_num(c) for c in r[1:]]
        vals += [None] * (len(lancas) - len(vals))
        mat.append(vals[: len(lancas)])
    return raios, lancas, mat


@dataclass
class Consulta:
    capacidade_kg: float | None
    raio_usado: float | None
    lancas_usadas: list
    texto: str


class Configuracao:
    def __init__(self, tabela: "TabelaCarga", d: dict, base_dir: str):
        self.tabela = tabela
        self.id = d["id"]
        self.descricao = d.get("descricao", self.id)
        self.contrapeso_t = d.get("contrapeso_t")
        self.base_apoio_m = d.get("base_apoio_m")
        self.area_giro = d.get("area_giro", "360°")
        self.vento_max_ms = d.get("vento_max_ms", tabela.vento_max_ms)
        if "tabela_csv" in d:
            self.raios, self.lancas, self.cap = ler_csv(os.path.join(base_dir, d["tabela_csv"]))
        else:
            self.raios = [float(r) for r in d["raios_m"]]
            self.lancas = [float(x) for x in d["lancas_m"]]
            self.cap = [[None if v is None else float(v) for v in row] for row in d["capacidades_t"]]
        if len(self.cap) != len(self.raios) or any(len(r) != len(self.lancas) for r in self.cap):
            raise ValueError(f"{tabela.modelo} / {self.id}: matriz não confere com raios × lanças")
        if sorted(self.raios) != self.raios or sorted(self.lancas) != self.lancas:
            raise ValueError(f"{tabela.modelo} / {self.id}: raios e lanças devem estar em ordem crescente")

    # ---------------------------------------------------------------------
    def _col_ids(self, L):
        for j, x in enumerate(self.lancas):
            if abs(x - L) < 0.05:
                return [j]
        if L < self.lancas[0] - TOL or L > self.lancas[-1] + TOL:
            return []
        j = next(j for j, x in enumerate(self.lancas) if x > L)
        return [j - 1, j]

    def _row_id(self, R):
        for i, r in enumerate(self.raios):
            if r >= R - TOL:
                return i
        return None

    def capacidade(self, L, R) -> Consulta:
        cols = self._col_ids(L)
        i = self._row_id(R)
        nome = f"{self.tabela.modelo} [{self.id}]"
        if not cols:
            return Consulta(None, None, [], f"{nome}: lança {_br(L)} m fora da tabela")
        if i is None:
            return Consulta(None, None, [], f"{nome}: raio {_br(R)} m acima do máximo da tabela")
        vals = [self.cap[i][j] for j in cols]
        lan = [self.lancas[j] for j in cols]
        if any(v is None for v in vals):
            return Consulta(None, self.raios[i], lan, f"{nome}: lança {_br(L)} m / raio {_br(self.raios[i])} m não permitido")
        v = min(vals) * 1000
        txt = f"{nome}: lança {'/'.join(_br(x) for x in lan)} m, raio {_br(self.raios[i])} m"
        if abs(self.raios[i] - R) > TOL:
            txt += f" (próximo maior que {_br(R)} m)"
        if len(lan) > 1:
            txt += " — menor valor entre as lanças vizinhas"
        return Consulta(v, self.raios[i], lan, txt)

    def raio_max(self, L):
        cols = self._col_ids(L)
        best = None
        for i, r in enumerate(self.raios):
            if cols and all(self.cap[i][j] is not None for j in cols):
                best = r
        return best


class TabelaCarga:
    def __init__(self, path):
        with open(path, encoding="utf-8") as fh:
            d = json.load(fh)
        self.path = path
        self.modelo = d["modelo"]
        self.fabricante = d.get("fabricante", "")
        self.fonte = d.get("fonte", "")
        self.situacao = d.get("situacao", "")
        self.capacidade_nominal_t = d.get("capacidade_nominal_t")
        self.vento_max_ms = d.get("vento_max_ms")
        self.geometria = d.get("geometria", {})
        self.desenho = d.get("desenho", {})
        base = os.path.dirname(os.path.abspath(path))
        self.base_dir = base
        self.configuracoes = [Configuracao(self, c, base) for c in d["configuracoes"]]

    def config(self, cid=None) -> Configuracao:
        if cid is None:
            if len(self.configuracoes) != 1:
                raise ValueError(f"{self.modelo}: informe 'configuracao' ({[c.id for c in self.configuracoes]})")
            return self.configuracoes[0]
        for c in self.configuracoes:
            if c.id == cid:
                return c
        raise ValueError(f"{self.modelo}: configuração '{cid}' não existe ({[c.id for c in self.configuracoes]})")


def carregar_frota(pasta):
    out = []
    for p in sorted(glob.glob(os.path.join(pasta, "*.json"))):
        try:
            out.append(TabelaCarga(p))
        except (KeyError, ValueError) as e:
            print(f"aviso: {os.path.basename(p)} ignorado: {e}")
    return out


@dataclass
class Opcao:
    tabela: TabelaCarga
    config: Configuracao
    lanca: float
    capacidade_kg: float
    utilizacao: float
    altura_cabeca: float | None
    texto: str


def selecionar(frota, peso_total_kg, raio_m, limite_pct=80.0, altura_gancho_min_m=None,
               pe_lanca=(-1.2, 3.0), folga_cabeca_m=3.0):
    """Lista combinações (guindaste, configuração, lança) que atendem, ordenadas
    pelo guindaste de menor capacidade nominal, menor contrapeso e lança mais curta."""
    opcoes = []
    for t in frota:
        px, pz = t.geometria.get("pe_lanca_x", pe_lanca[0]), t.geometria.get("pe_lanca_z", pe_lanca[1])
        for c in t.configuracoes:
            for L in c.lancas:
                q = c.capacidade(L, raio_m)
                if q.capacidade_kg is None:
                    continue
                dx = raio_m - px
                if dx >= L:
                    continue
                h = pz + math.sqrt(L * L - dx * dx)
                if altura_gancho_min_m is not None and h - folga_cabeca_m < altura_gancho_min_m:
                    continue
                u = 100 * peso_total_kg / q.capacidade_kg
                if u <= limite_pct:
                    opcoes.append(Opcao(t, c, L, q.capacidade_kg, u, h, q.texto))
    opcoes.sort(key=lambda o: (o.tabela.capacidade_nominal_t or 0, o.config.contrapeso_t or 0, o.lanca))
    return opcoes
