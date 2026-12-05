"""Primitivas de desenho DXF em espaço de papel (mm) para uma folha A3."""
from __future__ import annotations

import math
import os

import ezdxf
import numpy as np
from ezdxf.enums import TextEntityAlignment

A3 = (420.0, 297.0)
M_OUT = 5.0     # borda externa
M_IN = 12.0     # moldura interna (faixa de coordenadas entre as duas)

LAYERS = {
    "MOLDURA": 7, "TEXTO": 7, "TABELA": 7, "COTAS": 1, "RAIO": 5, "GUINDASTE": 7,
    "LANCA": 7, "CARGA": 5, "ACESSORIOS": 1, "CABO": 8, "CARRETA": 8, "PATOLAMENTO": 30,
    "SOLO": 8, "OK": 94, "NOK": 1, "NV": 30, "ISOLAMENTO": 6, "OBSTACULO": 34, "REDE": 1, "LOCAL": 252, "DIAGONAL": 8,
}

ALIGN = {
    "L": TextEntityAlignment.MIDDLE_LEFT, "C": TextEntityAlignment.MIDDLE_CENTER,
    "R": TextEntityAlignment.MIDDLE_RIGHT, "BL": TextEntityAlignment.BOTTOM_LEFT,
    "BC": TextEntityAlignment.BOTTOM_CENTER, "TL": TextEntityAlignment.TOP_LEFT,
}


class Folha:
    def __init__(self):
        self.doc = ezdxf.new("R2010", setup=True)
        self.doc.units = ezdxf.units.MM
        self.doc.header["$INSUNITS"] = 4
        self.doc.header["$MEASUREMENT"] = 1
        st = self.doc.styles.new("PLANO")
        st.dxf.font = "arial.ttf"
        for name, color in LAYERS.items():
            self.doc.layers.add(name, color=color)
        self.doc.layers.get("RAIO").dxf.linetype = "DASHED"
        self.doc.layers.get("DIAGONAL").dxf.linetype = "CONTINUOUS"
        self.doc.layers.get("ISOLAMENTO").dxf.linetype = "DASHDOT"
        self.doc.layers.get("REDE").dxf.linetype = "PHANTOM"
        self.msp = self.doc.modelspace()

    # ---- básicos -------------------------------------------------------------
    def line(self, a, b, layer="MOLDURA", lw=None, color=None):
        att = {"layer": layer}
        if lw is not None:
            att["lineweight"] = lw
        if color is not None:
            att["color"] = color
        return self.msp.add_line(tuple(map(float, a)), tuple(map(float, b)), dxfattribs=att)

    def rect(self, x0, y0, x1, y1, layer="MOLDURA", lw=None):
        att = {"layer": layer}
        if lw is not None:
            att["lineweight"] = lw
        return self.msp.add_lwpolyline([(x0, y0), (x1, y0), (x1, y1), (x0, y1)], close=True, dxfattribs=att)

    def text(self, s, x, y, h=2.2, align="L", layer="TEXTO", rot=0.0, color=None, width=None):
        s = str(s)
        if width is not None:  # reduz a altura para caber na largura
            est = 0.8 * h * len(s)
            if est > width:
                h = max(1.2, h * width / est)
        att = {"layer": layer, "style": "PLANO", "height": h, "rotation": rot}
        if color is not None:
            att["color"] = color
        t = self.msp.add_text(s, dxfattribs=att)
        t.set_placement((float(x), float(y)), align=ALIGN[align])
        return t

    def solid_poly(self, pts, layer, color_rgb=(255, 255, 255), aci=None):
        h = self.msp.add_hatch(dxfattribs={"layer": layer})
        if aci is not None:
            h.dxf.color = aci
        else:
            h.rgb = color_rgb
        h.paths.add_polyline_path([tuple(map(float, p)) for p in pts], is_closed=True)
        return h

    def arrow(self, tip, direction, size=2.2, layer="COTAS"):
        d = np.asarray(direction, float)
        d /= np.linalg.norm(d)
        n = np.array([-d[1], d[0]])
        tip = np.asarray(tip, float)
        base = tip - d * size
        self.solid_poly([tip, base + n * size * 0.28, base - n * size * 0.28], layer, aci=LAYERS[layer])

    # ---- cotas ---------------------------------------------------------------
    def cota(self, p1, p2, offset, texto, layer="COTAS", h=2.2):
        """Cota alinhada entre p1 e p2 (mm), deslocada de 'offset' mm (lado esquerdo de p1->p2)."""
        p1, p2 = np.asarray(p1, float), np.asarray(p2, float)
        d = p2 - p1
        L = np.linalg.norm(d)
        if L < 1e-6:
            return
        d /= L
        n = np.array([-d[1], d[0]])
        q1, q2 = p1 + n * offset, p2 + n * offset
        s = 1 if offset >= 0 else -1
        self.line(p1 + n * s * 1.0, q1 + n * s * 1.5, layer)
        self.line(p2 + n * s * 1.0, q2 + n * s * 1.5, layer)
        self.line(q1, q2, layer)
        self.arrow(q1, -d, layer=layer)
        self.arrow(q2, d, layer=layer)
        ang = math.degrees(math.atan2(d[1], d[0]))
        if ang > 90.5 or ang < -89.5:
            ang += 180
        mid = (q1 + q2) / 2 + n * s * (h * 0.9)
        self.text(texto, mid[0], mid[1], h=h, align="C", layer=layer, rot=ang)

    def cota_angulo(self, centro, r, a0, a1, texto, layer="COTAS", h=2.2):
        c = np.asarray(centro, float)
        self.msp.add_arc(tuple(c), r, a0, a1, dxfattribs={"layer": layer})
        for a, sgn in ((a0, 1), (a1, -1)):
            ar = math.radians(a)
            tip = c + r * np.array([math.cos(ar), math.sin(ar)])
            tang = sgn * np.array([-math.sin(ar), math.cos(ar)])
            self.arrow(tip, -tang, size=2.0, layer=layer)
        am = math.radians((a0 + a1) / 2)
        p = c + (r + 3.5) * np.array([math.cos(am), math.sin(am)])
        self.text(texto, p[0], p[1], h=h, align="C", layer=layer)

    def leader(self, p_tip, p_txt, texto, layer="COTAS", h=2.2):
        p_tip, p_txt = np.asarray(p_tip, float), np.asarray(p_txt, float)
        self.line(p_tip, p_txt, layer)
        self.arrow(p_tip, p_tip - p_txt, layer=layer)
        lines = texto.split("\n")
        wtxt = max(len(s) for s in lines) * h * 0.66
        x0 = p_txt[0] + 1 if p_txt[0] >= p_tip[0] else p_txt[0] - wtxt
        for i, s in enumerate(lines):
            self.text(s, x0, p_txt[1] + 1 + (len(lines) - 1 - i) * h * 1.6, h=h, align="BL", layer=layer)
        self.line(p_txt, (x0 + wtxt, p_txt[1]) if x0 >= p_txt[0] else (x0, p_txt[1]), layer)

    # ---- cena 3D projetada -------------------------------------------------
    def desenha_itens(self, itens, origem, k, ref, clip=None):
        """itens de geom.render; ponto 2D p(m) -> origem + (p-ref)*k (mm)."""
        o = np.asarray(origem, float)
        ref = np.asarray(ref, float)
        T = lambda p: o + (np.asarray(p, float) - ref) * k
        for it in itens:
            if it[0] == "face":
                _, p2, edges, layer, fill = it
                pts = T(p2)
                if fill is not None:
                    self.solid_poly(pts, layer, fill)
                for a, b in edges:
                    self.line(T(a), T(b), layer)
            else:
                _, a, b, layer = it
                self.line(T(a), T(b), layer)
        return T

    # ---- tabelas ---------------------------------------------------------------
    def tabela(self, x, y_top, larguras, linhas, h=5.2, titulo=None, txt_h=2.1, aligns=None):
        """Desenha tabela; retorna y inferior. linhas: lista de listas de strings."""
        W = sum(larguras)
        y = y_top
        if titulo:
            self.rect(x, y - h, x + W, y, "TABELA")
            self.text(titulo, x + W / 2, y - h / 2, h=txt_h + 0.3, align="C")
            y -= h
        aligns = aligns or (["L"] + ["C"] * (len(larguras) - 1))
        for row in linhas:
            self.rect(x, y - h, x + W, y, "TABELA")
            cx = x
            for i, (w, cell) in enumerate(zip(larguras, row)):
                if i > 0:
                    self.line((cx, y), (cx, y - h), "TABELA")
                if isinstance(cell, tuple):  # (texto, layer)
                    cell, layer = cell
                else:
                    layer = "TEXTO"
                a = aligns[i]
                tx = cx + 1.2 if a == "L" else cx + w / 2 if a == "C" else cx + w - 1.2
                self.text(cell, tx, y - h / 2, h=txt_h, align=a, layer=layer, width=w - 2.4)
                cx += w
            y -= h
        return y

    def diagonal(self, x0, y0, x1, y1):
        self.line((x0, y1), (x1, y0), "DIAGONAL")

    # ---- moldura -----------------------------------------------------------------
    def moldura(self, titulo, cfg, folha_n, n_folhas, titulo_direita=None, logo=None):
        W, H = A3
        self.rect(M_OUT, M_OUT, W - M_OUT, H - M_OUT, "MOLDURA")
        self.rect(M_IN, M_IN, W - M_IN, H - M_IN, "MOLDURA", lw=50)
        cw = (W - 2 * M_IN) / 8
        rh = (H - 2 * M_IN) / 6
        for i in range(8):
            x = M_IN + cw * i
            if i:
                self.line((x, M_OUT), (x, M_IN), "MOLDURA")
                self.line((x, H - M_IN), (x, H - M_OUT), "MOLDURA")
            for y in ((M_OUT + M_IN) / 2, H - (M_OUT + M_IN) / 2):
                self.text(str(i + 1), x + cw / 2, y, h=3, align="C")
        for j in range(6):
            y = H - M_IN - rh * j
            if j:
                self.line((M_OUT, y), (M_IN, y), "MOLDURA")
                self.line((W - M_IN, y), (W - M_OUT, y), "MOLDURA")
            for x in ((M_OUT + M_IN) / 2, W - (M_OUT + M_IN) / 2):
                self.text("ABCDEF"[j], x, y - rh / 2, h=3, align="C")
        # cabeçalho
        xm = W / 2
        yh = H - M_IN - 17
        self.rect(M_IN, yh, xm, H - M_IN, "MOLDURA")
        self.rect(M_IN, yh, M_IN + 45, H - M_IN, "MOLDURA")
        self._logo(cfg, M_IN + 1.5, yh + 1.5, 42, 14, logo)
        self.text(titulo, (M_IN + 45 + xm) / 2, yh + 8.5, h=3.6, align="C")
        if titulo_direita:
            self.rect(xm, yh, W - M_IN, H - M_IN, "MOLDURA")
            self.text(titulo_direita, (xm + W - M_IN) / 2, yh + 8.5, h=3.6, align="C")
        # carimbo inferior direito
        p = cfg["plano"]
        e = p["empresa"]
        x0, x1 = xm, W - M_IN
        y0 = M_IN
        self.rect(x0, y0, x1, y0 + 18, "MOLDURA")
        self.line((x0, y0 + 9), (x1, y0 + 9), "MOLDURA")
        cols = [x0, x0 + 62, x0 + 115, x0 + 160, x1]
        for c in cols[1:-1]:
            self.line((c, y0 + 9), (c, y0 + 18), "MOLDURA")
        peso_t = float(cfg["carga"].get("peso_total_peca_kg", cfg["carga"]["peso_kg"])) / 1000
        vals = [f"NÚMERO PLANO: {p['numero']}", f"PESO DA PEÇA: {peso_t:.1f} t".replace(".", ","),
                f"REVISÃO: {p['revisao']}", f"FOLHA Nº: {folha_n:02d}/{n_folhas:02d}"]
        for i, v in enumerate(vals):
            self.text(v, cols[i] + 2, y0 + 13.5, h=2.3, align="L", width=cols[i + 1] - cols[i] - 3)
        c2 = [x0, x0 + 52, x0 + 135, x1]
        for c in c2[1:-1]:
            self.line((c, y0), (c, y0 + 9), "MOLDURA")
        self.text(e["nome"], (c2[0] + c2[1]) / 2, y0 + 4.5, h=2.0, align="C", width=50)
        self.text(e.get("endereco", ""), (c2[1] + c2[2]) / 2, y0 + 6.2, h=1.7, align="C", width=80)
        self.text(e.get("telefone", ""), (c2[1] + c2[2]) / 2, y0 + 2.6, h=1.7, align="C", width=80)
        self.text(e.get("email", ""), (c2[2] + c2[3]) / 2, y0 + 6.2, h=1.7, align="C", width=60)
        self.text(e.get("site", ""), (c2[2] + c2[3]) / 2, y0 + 2.6, h=1.7, align="C", width=60)

    def _logo(self, cfg, x, y, w, h, logo):
        e = cfg["plano"]["empresa"]
        if logo and os.path.exists(logo):
            img_def = self.doc.add_image_def(filename=os.path.abspath(logo), size_in_pixel=_png_size(logo), name="LOGO")
            px, py = _png_size(logo)
            s = min(w / px, h / py)
            self.msp.add_image(img_def, insert=(x + (w - px * s) / 2, y + (h - py * s) / 2),
                               size_in_units=(px * s, py * s), dxfattribs={"layer": "MOLDURA"})
        else:
            self.text(e.get("sigla", e["nome"][:4]), x + w / 2, y + h / 2, h=7, align="C", width=w - 2)

    def salvar(self, path):
        """Salva o DXF; imagens passam a ser referenciadas pelo nome (copiadas ao lado do DXF)."""
        import shutil
        dest = os.path.dirname(os.path.abspath(path))
        for idef in self.doc.objects.query("IMAGEDEF"):
            src = idef.dxf.filename
            if os.path.isabs(src) and os.path.exists(src):
                if os.path.dirname(src) != dest:
                    shutil.copy(src, dest)
                idef.dxf.filename = os.path.basename(src)
        self.doc.saveas(path)


def _png_size(path):
    import struct
    with open(path, "rb") as f:
        head = f.read(24)
    return struct.unpack(">II", head[16:24])
