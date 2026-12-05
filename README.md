# rigplan — Plano de Movimentação de Carga (Plano de Rigging)

Gera o plano de rigging completo a partir de um arquivo JSON:

- **PDF A3** pronto para assinar (mesmo layout do plano TSL: moldura A–F / 1–8, carimbo, tabelas)
- **DXF por folha** (abre no AutoCAD, BricsCAD, ZWCAD, LibreCAD, QCAD, DraftSight)
- **Cálculos e verificações automáticas** (OK / NÃO OK)

Tudo é código aberto e roda em Linux, Windows ou Mac — não precisa de AutoCAD.

## Folhas geradas

| Folha | Conteúdo |
|---|---|
| 01 | Configuração do equipamento, condições operacionais (inclui **classificação rotina/crítico**), acessórios, patolamento em camadas, **memorial de cálculo**, **verificações** (OK / NÃO OK / N/V), revisões e assinaturas |
| 02… | Uma folha por posição de trabalho: **vista de topo** (com fundo do local, raio de cauda e norte), **vista de corte** no plano da lança e **vista isométrica** |
| +1 | **Planta de locação**: fundo do local (imagem ou DXF), obstáculos, redes, varredura do giro, raio de cauda, **área de isolamento** (m²), menores distâncias e tabela de interferências |
| +2 | **Diagrama de alcance** (altura × raio): arcos de cada lança da tabela (contínuo = permitido, tracejado = sem capacidade), ângulos, configuração atual, obstáculos e rede; ao lado, a **tabela de carga** com a célula usada destacada |
| +3 | Detalhe de patolamento (camadas, área efetiva, σ/τ) e amarração (CG, tração por perna, balancim, tabela de pernas) |
| +4 | **Classificação e listas de verificação**: rotina × crítico com motivos, conteúdo mínimo NR-18 (resumo), checklist pré-içamento para campo |
| última | Considerações, responsabilidades, observações e ciência |

As vistas são geradas de um **modelo 3D paramétrico** (chassi, patolas, superestrutura, lança telescópica, moitão, carga, carreta) com **remoção de linhas ocultas** — o DXF só tem linhas, então imprime corretamente em qualquer CAD (inclusive com `monochrome.ctb`).

## Cálculos

- Peso total = peça + moitão + acessórios
- Taxa de utilização = peso total / capacidade no raio (tabela de carga) — limite configurável (padrão 80 %)
- Ângulo da lança = acos((R − x_pé)/L), ou o valor informado da tabela de carga
- Capacidade do cabo = capacidade por perna × nº de passadas; capacidade do moitão
- **Amarração** (`rigplan/amarracao.py`): equilíbrio 3D no gancho (Σ T·u = P) com **CG informado** (`carga.cg`), pernas de comprimento/capacidade/manilha diferentes (`acessorios.pernas`); 4+ pernas = envoltória das combinações de 2 e 3 pernas (hiperestático); **balancim** (`acessorios.balancim`) pela regra da alavanca + lingas superiores; avisa quando uma perna precisa ser encurtada
- Carga máxima por patola: **informada** (software/tabela do fabricante) **ou calculada** (placa rígida em 4 apoios, girando 360°) se você informar as massas do guindaste em `guindaste.massas`
- **Patolamento em camadas** (`rigplan/patolamento.py`, `patolamento.camadas`): chapa/pranchas/dormentes de cima para baixo; espraiamento a 45° ou área total **só se** a camada passar em flexão (σ = 3qc²/t²) e cisalhamento (τ = 1,5qc/t) com `fm_mpa`/`fv_mpa` informados; dormentes só contam as peças tocadas. Sem tensões admissíveis ou sem laudo do solo a verificação fica **N/V** (não verificada) — nunca é aprovada por omissão
- **Interferências** (`rigplan/interferencias.py`): lança (cápsula), cabo e carga contra obstáculos em toda a varredura do giro entre posições; raio de cauda × obstáculos; base × obstáculos; redes elétricas (distância **informada** pelo responsável — NR-10/concessionária; sem valor = N/V)
- **Classificação** (`rigplan/classificacao.py`): rotina × crítico por regras configuráveis (utilização, peso, tandem, rede elétrica, área ocupada, pessoas, NÃO OK)
- Folga entre moitão e cabeça da lança, vento, validade do plano

> As capacidades vêm **sempre** da tabela de carga do fabricante do guindaste — o programa não inventa capacidade.

## Tabela de carga digital e seleção de guindaste

Cada guindaste da frota é um arquivo em `guindastes/` com a tabela do fabricante
(raio × lança, em t) — veja [guindastes/LEIA-ME.md](guindastes/LEIA-ME.md). No plano:

```json
"operacao": {"raio_max_m": 11.0, "raio_min_m": 11.0,
             "tabela_carga": "../guindastes/sany_stc800t5.json", "configuracao": "CP15-B7.7x6.3"}
```

A capacidade sai da tabela com regra conservadora (raio fora da tabela → próximo raio
maior; lança intermediária → menor valor das vizinhas; célula vazia → não permitido).
Se o plano também informar `capacidade_raio_max_kg`, vale o menor dos dois. O programa
confere se contrapeso e base de apoio do plano são os da tabela.

Para escolher o guindaste:

```bash
python -m rigplan selecionar exemplos/tsl_pmc_0002_25.json --frota guindastes
```

```bash
python -m rigplan selecionar --peso 13753 --raio 11 --altura 15 --frota guindastes
```

## Vento na carga

A área exposta da peça é calculada pela geometria (maior silhueta girando o vento) ou
informada em `carga.vento.area_projetada_m2`; o coeficiente de forma vai em `carga.vento.cw`
(sem ele adota-se 2,4, conservador). Se `A_p·c_w / carga > 1,2 m²/t`, o vento admissível
da tabela é reduzido: `v_adm = v_tab · √(1,2 · m_H / A_w)`. Com `operacao.vento_previsto_ms`
o programa compara com o vento corrigido. **Confira a fórmula no manual do fabricante do
guindaste** — se ele tiver diagrama/cálculo próprio, ele prevalece.

## Planta do local, obstáculos e redes

```json
"interferencias": {
  "folga_obstaculo_m": 1.0, "isolamento_folga_m": 2.0,
  "giro": {"sentido": "anti-horario", "altura_gancho_m": 18.0},
  "obstaculos": [{"nome": "Galpão", "pos": [-18, 21], "dim": [24, 18, 9], "rot_graus": 0, "z0": 0}],
  "redes": [{"nome": "Rede MT", "p1": [-43, 19.5, 10], "p2": [57, 22.5, 10], "tensao_kv": 13.8,
             "distancia_seguranca_m": 5.0}]
},
"local": {
  "imagem": {"arquivo": "local.png", "m_por_px": 0.1, "px_centro_giro": [430, 420], "rotacao_graus": 0},
  "dxf": {"arquivo": "planta.dxf", "unidade": "mm", "ponto_centro_giro": [125000, 48000],
          "rotacao_graus": 0, "camadas": ["EDIFICACOES", "VIAS"]},
  "norte_graus": 90
}
```

Coordenadas em metros no referencial do guindaste: origem no centro de giro, X para a frente
do chassi, Z para cima. A imagem pode ser um print do Google Earth/satélite ou planta
escaneada (meça a escala em m/pixel); o DXF pode ser a planta do cliente. `rotacao_graus` é o
ângulo da frente do chassi medido na imagem/planta (anti-horário). `sentido` do giro:
`menor`, `horario` ou `anti-horario`. **A distância de segurança da rede elétrica é dado de
entrada** (NR-10 vigente / concessionária) — o programa não a assume.

## Desenho real do guindaste (blocos DXF ou malhas 3D)

O modelo paramétrico pode ser trocado pelos desenhos reais da frota:

```bash
python -m rigplan modelo-blocos exemplos/tsl_pmc_0002_25.json guindastes/meu_guindaste_blocos.dxf --stl
```

Isso gera um DXF com os blocos `CHASSI_TOPO`, `CHASSI_LATERAL`, `SUPER_TOPO`, `SUPER_LATERAL`,
`LANCA_BASE_TOPO/LATERAL`, `LANCA_PONTA_TOPO/LATERAL` e `MOITAO_LATERAL` já preenchidos com o
modelo atual e com a origem marcada (camada `ORIGEM`, que não vai para o plano). Abra no
AutoCAD, substitua o conteúdo de cada bloco pelo desenho real (os blocos de guindaste que
você já usa) **mantendo origem e eixos**, e aponte no plano ou na tabela de carga:

```json
"desenho": {"blocos_dxf": "meu_guindaste_blocos.dxf", "unidade": "mm",
            "malhas": {"chassi": "chassi.stl", "superestrutura": "super.stl", "moitao": "moitao.stl"},
            "unidade_malhas": "mm"}
```

Blocos são usados nas vistas de topo e de corte (bloco que faltar continua paramétrico; o
chassi lateral só entra com a lança alinhada ao chassi ±15°). Malhas STL/OBJ (exportadas do
SolidWorks/Inventor/SketchUp etc., mesmas origens, Z para cima) entram em **todas** as vistas,
inclusive a isométrica, com remoção de linhas ocultas. As seções intermediárias da lança
telescópica são sempre desenhadas pelo programa.

## Içamento em tandem (dois guindastes)

Com um bloco `tandem` no JSON, a peça é içada por dois guindastes ao mesmo tempo
(exemplo: `exemplos/motoniveladora/motoniveladora_tandem.json` — motoniveladora ~18 t colocada
na prancha). Cada guindaste pega um grupo de pontos de içamento; com cabos verticais (gancho
sobre o centro de cada grupo) a peça é uma viga sobre dois apoios:

- parcela nominal pela regra da alavanca: `W_A = W·b/d`, `W_B = W·a/d`;
- parcela de projeto com o CG deslocado `±cg_incerteza_m` ao longo do eixo entre ganchos;
- raio máximo/mínimo de cada guindaste ao longo da trajetória (posições interpoladas);
- utilização de cada guindaste ≤ `limite_utilizacao_pct` (padrão 75 %);
- distância mínima entre as lanças ≥ `folga_lancas_m` durante toda a trajetória.

```json
"tandem": {
  "limite_utilizacao_pct": 75, "cg_incerteza_m": 0.3, "folga_lancas_m": 2.0,
  "guindastes": [
    {"id": "A", "nome": "Guindaste A", "base": [-10, 3], "rumo_graus": 90, "pontos": [0, 1],
     "guindaste": {...}, "operacao": {...}, "patolamento": {...}, "acessorios": {...}},
    {"id": "B", ...}
  ]
}
```

`base` é a posição do centro de giro no referencial do local (m), `rumo_graus` é a direção da frente
do chassi, `pontos` são os índices em `carga.pontos_icamento`. O içamento é sempre classificado
como **crítico**.

`"folhas": "compacto"` (padrão) segue o PMC da TSL: dados do guindaste 01, dados do guindaste 02,
uma folha por posição (planta, corte e isométrica), detalhe de patolamento e amarração dos dois, e
considerações. `"folhas": "completo"` acrescenta a distribuição de carga, a locação, o alcance e os
detalhes de cada guindaste e o checklist.

### Padrão TSL (comparação com o PMC-0014.26)

`exemplos/motoniveladora/pmc_0014_26_reproducao.json` refaz o plano manual PMC-0014.26 com os
mesmos dados e chega aos mesmos números (utilização 57,3 % × 57,4 % e 34,1 % × 34,1 %; pressão
3,58 × 3,57 e 3,06 × 3,05 kg/cm²). O que o plano real faz e deve ser seguido nos próximos:

- **Método:** a peça é suspensa **no lugar** pelos dois guindastes (raio fixo, sem giro); a carreta
  entra de ré sob a peça e a peça desce na prancha. Duas posições: no solo e sobre a prancha.
- **Guindastes diferentes**, cada um do lado da peça, perpendiculares ao eixo dela. O maior
  (STC800T5, 21,9 m, R 8 m) pega a traseira, o menor (STC600, 17,3 m, R 7 m) pega a dianteira.
- **Divisão de peso ≈ 70/30**: motoniveladora tem o CG perto do tandem traseiro.
- **Amarração simples:** uma linga de corrente de 2 pernas por guindaste, direto até 45°,
  traseira longa (12 m) para passar acima da cabine, dianteira curta (4 m). Sem balancim, sem manilhas.
- **Cabo do guindaste entra no peso**: comprimento × kg/m × passadas (`guindaste.cabo.peso_kg_m`,
  `operacao.comprimento_cabo_m`).
- **Pressão no solo pela área total dos dormentes** (`patolamento.metodo_pressao: "rigido"`).
- **Reação na patola pelo método simplificado** quando não há os CGs do guindaste
  (`patolamento.metodo_reacao: "simplificado"`, `guindaste.peso_proprio_kg`): FS = CBE·R/DS + (PG+CW)/4.
  Ver `exemplos/cegos/COMPARACAO.md`.
- **Carga por patola, contrapeso e capacidade** são do caso (contrapeso 3 t aqui; 23,5 t a 8 m).
  Não reaproveitar valores de outro plano.

Diferenças que ficaram do lado do programa (mais conservadoras ou só de apresentação):
vento corrigido pela área da peça (7,3 m/s em vez de 9,9 m/s da tabela) e verificações de
interferência, distância entre lanças e folga do moitão.

## Desenho real da carga (blocos DXF)

`carga.desenho` troca o modelo de caixas da carga pelo desenho real nas vistas alinhadas com ela
(planta, lateral, frente); na isométrica continua o modelo 3D:

```json
"desenho": {"blocos_dxf": "../../cargas/motoniveladora_6rodas_blocos.dxf", "unidade": "mm"}
```

Blocos: `CARGA_TOPO`, `CARGA_LATERAL` (vista do lado −Y), `CARGA_FRENTE` (vista do lado +X) e,
opcional, `CARGA_TRASEIRA`. Origem = origem da geometria da carga (centro, no solo), +X = frente.
`cargas/motoniveladora_6rodas_blocos.dxf` (lateral e planta) foi extraído de uma coleção DWG gratuita
de motoniveladoras ([dwgmodels.com](https://dwgmodels.com/586-road-graders.html)).

## Desenho real do guindaste a partir do catálogo (PDF vetorial)

Os catálogos dos fabricantes costumam trazer o desenho dimensional em vetor. `ferramentas/pdf_para_blocos.py`
converte esse desenho em blocos DXF em mm, na convenção do `rigplan` (`CHASSI_TOPO`, `CHASSI_LATERAL`,
`SUPER_TOPO`, `SUPER_LATERAL`; origem no centro de giro, +X = frente). A lança recolhida vai para
`LANCA_RECOLHIDA_*`, só como referência: no plano a lança é desenhada pelo programa na posição real.

```bash
python -I ferramentas/pdf_para_blocos.py catalogo.pdf guindastes/sany_stc600s_extracao.json guindastes/sany_stc600s_blocos.dxf
```

O JSON de extração diz, por vista: página, envelope, escala (tirada das cotas do próprio desenho),
centro de giro e o retângulo da superestrutura. `guindastes/sany_stc600s_blocos.dxf` saiu do desenho
"DIMENSION" do catálogo SANY STC600S: escala única de 31,7 mm/pt, conferida pela base 6000 × 7200,
pelos entre-eixos 1450 + 4200 + 1350 e pela largura de 2730. O `sany_stc600.json` já aponta para ele
(`"desenho"`). Nos planos em tandem, o chassi e a superestrutura entram como bloco na planta e,
quando o eixo do guindaste está a até 15° do plano da vista, também na elevação.
DWG → DXF: conversor libredwg (`@mlightcad/libredwg-web`, Node) ou "Salvar como DXF" no AutoCAD.

## Deixando os desenhos das máquinas mais precisos

Em ordem de precisão:

1. **Blocos DXF do próprio AutoCAD da empresa** (vista de topo/lateral/frente do guindaste e da carga) —
   o caminho `guindaste.desenho` (ver acima) usa o desenho real em vez do paramétrico.
2. **Desenho dimensional do fabricante** (catálogo/manual com cotas): calibrar `guindaste.geometria`
   (comprimentos do chassi, entre-eixos, patolas, pé da lança, contrapeso).
3. **Malha 3D (STL/OBJ)** — de fabricante, de biblioteca de blocos, ou gerada a partir de fotos com um
   modelo imagem→3D (ex.: TRELLIS / Hunyuan3D); entra em todas as vistas com linhas ocultas.
4. **Geometria paramétrica da carga** (`carga.geometria`) a partir das cotas do catálogo da máquina.

## Uso

```bash
pip install -r requirements.txt
```

```bash
python -m rigplan exemplos/tsl_pmc_0002_25.json -o saida
```

```bash
python -m rigplan exemplos/demo/demo_recursos.json -o saida_demo
```

O segundo é um **exemplo de demonstração com dados fictícios** (guindaste, tabela, local e
distâncias inventados) que usa todos os recursos: balancim com CG excêntrico, chapa + dormentes
verificados, obstáculos, rede elétrica, fundo de imagem, giro anti-horário.

Opcional: `--librecad` também gera um PDF pelo LibreCAD (`apt install librecad`), útil para conferir que os DXF abrem num CAD real.

O código de saída é `2` se alguma verificação der **NÃO OK**.

## Fazendo um plano novo

Copie `exemplos/tsl_pmc_0002_25.json` (ou o demo) e altere:

- `plano` — número, revisão, data, cliente, local, responsáveis, empresa/logo
- `guindaste` — modelo, lança, moitão, cabo; `geometria` ajusta o desenho; `desenho` para blocos/malhas reais
- `operacao` — raios, tabela de carga e configuração, ângulo da lança (opcional), `vento_previsto_ms`
- `carga` — peso, `cg`, geometria (caixas e cilindros), pontos de içamento, `vento` (área, cw)
- `acessorios` — lingas, `pernas` (por ponto), `balancim`, manilhas, cintas, pesos
- `patolamento` — `camadas` (ou `dormente`), sapata, carga por patola (ou `guindaste.massas`), `resistencia_solo_kgcm2` (laudo)
- `interferencias`, `local` — obstáculos, redes, giro, fundo da planta
- `classificacao` — `limite_critico_pct`, `peso_critico_t`, `tandem`, `sobre_area_ocupada`, `icamento_pessoas`, `outros`, `forcar_critico`
- `posicoes` — uma folha por posição: giro da lança, rotação da carga, apoio (`solo`, `carreta`, `bloco`)
- `consideracoes` — textos da última folha

## Estrutura

```
rigplan/
  calc.py           cálculos e verificações
  tabela.py         tabelas de carga digitais e seleção de guindaste
  vento.py          área exposta e vento admissível
  amarracao.py      lingas: equilíbrio 3D, CG excêntrico, balancim
  patolamento.py    camadas de patolamento (45° / área total verificada)
  interferencias.py obstáculos, redes, raio de cauda, varredura, isolamento
  classificacao.py  rotina × crítico, NR-18 (resumo), checklist pré-içamento
  local.py          fundo da planta (imagem / DXF), seta de norte
  blocos.py         blocos DXF reais, malhas STL/OBJ, modelo de blocos
  geom.py           sólidos 3D, projeções e remoção de linhas ocultas
  modelo.py         modelos paramétricos (guindaste, patola, carga, carreta)
  desenho.py        primitivas DXF (moldura, tabelas, cotas)
  folhas.py         folhas de dados, posições, detalhes, considerações
  folhas_extra.py   locação, diagrama de alcance, checklist
  gerar.py          CLI, DXF e PDF
guindastes/   tabelas de carga da frota (JSON + CSV)
exemplos/     plano PMC-0002.25 + demo/ (fictício) e saídas geradas
tests/        testes automáticos (python -m pytest)
```

Feito com [ezdxf](https://github.com/mozman/ezdxf), [shapely](https://github.com/shapely/shapely) e [PyMuPDF](https://github.com/pymupdf/PyMuPDF). Para editar os DXF sem AutoCAD: [LibreCAD](https://github.com/LibreCAD/LibreCAD) ou [QCAD](https://github.com/qcad/qcad).
