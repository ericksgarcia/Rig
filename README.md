# rigplan — Plano de Movimentação de Carga (Plano de Rigging)

Gera o plano de rigging completo a partir de um arquivo JSON:

- **PDF A3** pronto para assinar (mesmo layout do plano TSL: moldura A–F / 1–8, carimbo, tabelas)
- **DXF por folha** (abre no AutoCAD, BricsCAD, ZWCAD, LibreCAD, QCAD, DraftSight)
- **Cálculos e verificações automáticas** (OK / NÃO OK)

Tudo é código aberto e roda em Linux, Windows ou Mac — não precisa de AutoCAD.

## Folhas geradas

| Folha | Conteúdo |
|---|---|
| 01 | Configuração do equipamento, condições operacionais, acessórios, patolamento, **memorial de cálculo**, **verificações**, revisões e assinaturas |
| 02… | Uma folha por posição de trabalho (içamento, descarregamento…): **vista de topo** com raio, **vista de corte** no plano da lança (L, ângulo, R, altura) e **vista isométrica** |
| N-1 | Detalhe de patolamento (planta + isométrica dos dormentes) e amarração (elevação com ângulo das pernas + isométrica) |
| N | Considerações, responsabilidades, observações e ciência |

As vistas são geradas de um **modelo 3D paramétrico** (chassi, patolas, superestrutura, lança telescópica, moitão, carga, carreta) com **remoção de linhas ocultas** — o DXF só tem linhas, então imprime corretamente em qualquer CAD (inclusive com `monochrome.ctb`).

## Cálculos

- Peso total = peça + moitão + acessórios
- Taxa de utilização = peso total / capacidade no raio (tabela de carga) — limite configurável (padrão 80 %)
- Ângulo da lança = acos((R − x_pé)/L), ou o valor informado da tabela de carga
- Capacidade do cabo = capacidade por perna × nº de passadas; capacidade do moitão
- Lingas: ângulo com a vertical, ângulo entre pernas, tração por perna = P / (n · cos β)
- Carga máxima por patola: **informada** (software/tabela do fabricante) **ou calculada** (placa rígida em 4 apoios, girando 360°) se você informar as massas do guindaste em `guindaste.massas`
- Pressão no solo = carga por patola / área dos dormentes (comparada com a resistência do solo, se informada)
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

## Uso

```bash
pip install -r requirements.txt
```

```bash
python -m rigplan exemplos/tsl_pmc_0002_25.json -o saida
```

Opcional: `--librecad` também gera um PDF pelo LibreCAD (`apt install librecad`), útil para conferir que os DXF abrem num CAD real.

O código de saída é `2` se alguma verificação der **NÃO OK**.

## Fazendo um plano novo

Copie `exemplos/tsl_pmc_0002_25.json` e altere:

- `plano` — número, revisão, data, cliente, local, responsáveis, empresa/logo
- `guindaste` — modelo, capacidade, base de apoio, contrapeso, lança, moitão, cabo, vento; `geometria` ajusta o desenho (comprimento do chassi, eixos, altura do pé da lança, seções)
- `operacao` — raio, capacidade no raio (tabela de carga), ângulo da lança (opcional)
- `carga` — peso, geometria (caixas e cilindros) e pontos de içamento
- `acessorios` — lingas, manilhas, cintas, pesos
- `patolamento` — dormentes e carga por patola (ou `guindaste.massas` para calcular)
- `posicoes` — uma folha por posição: giro da lança, rotação da carga, apoio (`solo`, `carreta`, `bloco`)
- `consideracoes` — textos da última folha

## Estrutura

```
rigplan/
  calc.py     cálculos e verificações
  tabela.py   tabelas de carga digitais e seleção de guindaste
  vento.py    área exposta e vento admissível
  geom.py     sólidos 3D, projeções e remoção de linhas ocultas
  modelo.py   modelos paramétricos (guindaste, patola, carga, carreta)
  desenho.py  primitivas DXF (moldura, tabelas, cotas)
  folhas.py   montagem das folhas
  gerar.py    CLI, DXF e PDF
guindastes/   tabelas de carga da frota (JSON + CSV)
exemplos/     plano de exemplo (PMC-0002.25) e saída gerada
tests/        testes automáticos (python -m pytest)
```

Feito com [ezdxf](https://github.com/mozman/ezdxf), [shapely](https://github.com/shapely/shapely) e [PyMuPDF](https://github.com/pymupdf/PyMuPDF). Para editar os DXF sem AutoCAD: [LibreCAD](https://github.com/LibreCAD/LibreCAD) ou [QCAD](https://github.com/qcad/qcad).
