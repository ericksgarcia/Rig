"""Patolamento em camadas (dormentes, pranchas, chapas) sob a sapata da patola.

Para cada camada, de cima para baixo:

* área de contato de cima: sapata (círculo ≈ quadrado de mesmo lado) ou a
  camada anterior;
* espraiamento a 45° pela espessura (camada flexível): a área cresce 2·t em cada
  direção, limitada às dimensões da camada;
* camada rígida (área total): só se a flexão e o cisalhamento do balanço além da
  área de cima forem verificados (tensões admissíveis informadas):

      q = P / (L·B)              pressão sob a camada, uniforme
      c = (L − a) / 2            balanço além da área de cima
      σ = 3·q·c² / t²            flexão  (M = q·c²/2 por metro, W = t²/6)
      τ = 1,5·q·c / t            cisalhamento na face do apoio

Dormentes são peças independentes: na direção transversal só trabalham as peças
tocadas pela área de cima. Método 'auto' (padrão): usa a área total se a camada
passar nas verificações; senão (ou sem tensões admissíveis) usa os 45°.
"""
from __future__ import annotations

import math
from dataclasses import dataclass

G = 9.81


@dataclass
class Camada:
    tipo: str
    comprimento: float
    largura: float
    espessura: float
    quantidade: int
    orientacao: str          # direção do comprimento no referencial do guindaste: 'x' ou 'y'
    fm_mpa: float | None
    fv_mpa: float | None
    # resultados
    topo: tuple = (0, 0)      # (dx, dy) da área de cima
    rigida: tuple = (0, 0)
    flexivel: tuple = (0, 0)
    adotada: tuple = (0, 0)
    sigma_mpa: float | None = None
    tau_mpa: float | None = None
    verificada: bool | None = None   # None = sem tensões admissíveis
    metodo: str = ""

    @property
    def descricao(self):
        if self.tipo == "chapa":
            return f"chapa {self.comprimento:.2f} x {self.largura:.2f} x {self.espessura * 1000:.0f} mm"
        return (f"{self.quantidade} {self.tipo} {self.comprimento * 100:.0f} x {self.largura * 100:.0f} x "
                f"{self.espessura * 100:.0f} cm")


def camadas_cfg(pt):
    if pt.get("camadas"):
        out = []
        for c in pt["camadas"]:
            out.append(Camada(c.get("tipo", "dormentes"), float(c["comprimento_m"]), float(c["largura_m"]),
                              float(c["espessura_m"]), int(c.get("quantidade", 1)), c.get("orientacao", "x"),
                              c.get("fm_mpa"), c.get("fv_mpa")))
        return out
    d = pt["dormente"]
    return [Camada(pt.get("material", "dormentes").lower(), d["comprimento_cm"] / 100, d["largura_cm"] / 100,
                   d.get("altura_cm", 20) / 100, int(d["quantidade_por_patola"]), d.get("orientacao", "x"),
                   d.get("fm_mpa"), d.get("fv_mpa"))]


def _pecas_tocadas(largura_peca, n, b):
    """Largura transversal efetiva (peças independentes) tocadas por uma área de largura b centrada."""
    total = n * largura_peca
    if b >= total:
        return total
    cnt = 0
    for k in range(n):
        y0 = -total / 2 + k * largura_peca
        y1 = y0 + largura_peca
        if min(y1, b / 2) - max(y0, -b / 2) > 1e-9:
            cnt += 1
    return cnt * largura_peca


def calcular(carga_kg, sapata_m, camadas, metodo="auto"):
    """Retorna (camadas com resultados, (dx, dy) final no solo, pressão kg/cm²)."""
    P = carga_kg * G  # N
    dx, dy = sapata_m, sapata_m
    for c in camadas:
        c.topo = (dx, dy)
        # dimensões na direção do comprimento (a) e transversal (b) da camada
        a, b = (dx, dy) if c.orientacao == "x" else (dy, dx)
        Lc = c.comprimento
        Bc = c.largura * c.quantidade
        if c.tipo != "chapa":  # peças independentes: só trabalham as tocadas pela área de cima
            Bc = _pecas_tocadas(c.largura, c.quantidade, b)
        t = c.espessura
        rig = (Lc, Bc)
        flx = (min(Lc, a + 2 * t), min(Bc, b + 2 * t))
        q = P / (Lc * Bc)                       # Pa
        cl = max(0.0, (Lc - a) / 2)
        c.sigma_mpa = 3 * q * cl ** 2 / t ** 2 / 1e6
        c.tau_mpa = 1.5 * q * cl / t / 1e6
        if c.tipo == "chapa":                     # chapa: balanço também na transversal
            ct = max(0.0, (Bc - b) / 2)
            c.sigma_mpa = max(c.sigma_mpa, 3 * q * ct ** 2 / t ** 2 / 1e6)
            c.tau_mpa = max(c.tau_mpa, 1.5 * q * ct / t / 1e6)
        if c.fm_mpa and c.fv_mpa:
            c.verificada = c.sigma_mpa <= float(c.fm_mpa) and c.tau_mpa <= float(c.fv_mpa)
        if metodo == "rigido" or (metodo == "auto" and c.verificada):
            ad, c.metodo = rig, "área total (camada verificada)" if c.verificada else "área total (adotada)"
        else:
            ad, c.metodo = flx, "espraiamento 45°"
        c.rigida, c.flexivel, c.adotada = rig, flx, ad
        dx, dy = (ad[0], ad[1]) if c.orientacao == "x" else (ad[1], ad[0])
    pressao = carga_kg / (dx * dy * 1e4)
    return camadas, (dx, dy), pressao
