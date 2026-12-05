# Roadmap — melhorias do rigplan

Pesquisa feita em dez/2026 comparando o projeto com softwares comerciais (3D Lift Plan, Liebherr Crane Planner 2.0), normas (ASME P30.1, EN 13000, NR-18, NR-10, CIRIA C703) e bibliotecas open source.

Prioridade: **P1** = segurança/cálculo (maior valor), **P2** = desenho, **P3** = produto/uso diário.

## P1 — Cálculo e segurança

### 1. Tabela de carga digital + seleção de guindaste — ✅ feito
- Hoje a capacidade no raio é digitada à mão. Proposta: arquivo por guindaste/configuração (contrapeso, base de patola, lança × raio → capacidade, ângulo, altura da cabeça).
- Busca automática: dado peso + raio + altura, listar guindastes da frota e configurações que atendem, com a % de utilização (o 3D Lift Plan faz isso com 1.400+ guindastes).
- Regra conservadora: **sem interpolar para cima** — usar o raio maior / lança mais longa da tabela, como manda o fabricante.
- Não existe formato aberto padrão de tabela de carga; será um esquema próprio (JSON/CSV), digitado a partir do manual SANY/Liebherr/etc.

### 2. Vento na carga — ✅ feito (fórmula a conferir no manual)
- Tabelas de carga assumem ~1,2 m² de área exposta por tonelada (EN 13000 / Liebherr). Cargas "leves e grandes" exigem vento admissível menor.
- Proposta: informar área projetada e coeficiente cw da carga → calcular m²/t e o vento máximo reduzido; alerta quando > 1,2 m²/t.
- Implementar o "Método 2 – fórmula" do guia Liebherr *Influence of wind on crane operation* (conferir a fórmula no documento antes de usar).

### 3. Lingas com CG excêntrico, pernas desiguais, balancim — ✅ feito (sem cesto/enforcado)
- Hoje: pontos simétricos e CG no centroide. Proposta: equilíbrio 3D com CG informado → tração em cada perna, comprimentos diferentes, olhal/manilha por ponto.
- 4 pernas: considerar só 2 trabalhando (prática ITI/ASME B30.9) — já configurável, mas mostrar a distribuição real.
- Balancim/viga de içamento, cesto (basket), enforcado (choker) com fator de redução.

### 4. Patolamento completo — ✅ feito (rigidez do mat: método conservador 45°)
- Reações por patola calculadas para toda a faixa de giro (já existe se `guindaste.massas` for informado) — completar com dados de massa por configuração.
- Checagem dos dormentes/pranchas: flexão e cisalhamento, espraiamento a 45°, rigidez (mat pouco rígido concentra pressão no centro).
- Pranchas de aço e compósito, empilhamento aço sobre madeira.
- Resistência do solo com origem documentada (laudo geotécnico), comparação automática.

### 5. Classificação e checklists normativos — ✅ feito (resumo NR-18; distâncias NR-10 são dado de entrada)
- Classificar o içamento como **rotina × crítico** (ASME P30.1 tem plano padrão e plano crítico) por regras configuráveis: % utilização, peso, tandem, proximidade de rede elétrica, sobre pessoas/instalações.
- Checklist automático com as alíneas **a–j do item 18.10.1.17 da NR-18** (documentação do equipamento, inventário de acessórios, isolamento de área, lista de verificação, interferência com outro guindaste…), conferir no texto oficial vigente.
- Rede elétrica: zonas de risco/controlada da NR-10 (Anexo) — atenção, nova redação aprovada pela Portaria MTE nº 737/2026.

### 6. Interferências e área isolada — ✅ feito
- Raio de cauda (contrapeso) e varredura do giro entre posição inicial e final.
- Obstáculos (prédios, tubovias, redes) com altura → checar colisão de lança/carga.
- Desenhar a área de isolamento (NR-18 alínea g) na vista de topo.

## P2 — Desenho

### 7. Planta real do local — ✅ feito (imagem/DXF com escala manual)
- Fundo da vista de topo com imagem de satélite (biblioteca `contextily`, ESRI World Imagery) ou com o DXF/PDF do cliente, em escala, com norte.
- O 3D Lift Plan importa imagem de satélite ou planta de engenharia.

### 8. Modelos reais e linhas ocultas exatas — ✅ feito (precisa dos blocos/malhas reais da frota)
- Trocar o modelo simplificado pelo motor OpenCascade via **build123d** (`project_to_viewport`): importa STEP/STL do fabricante, gera linhas visíveis e ocultas (tracejado ISO) em camadas separadas, exporta DXF/SVG.
- Biblioteca de blocos por modelo de guindaste (SANY STC800T5, LTM 1090…).
- Feito com motor próprio: blocos DXF (`modelo-blocos`) e malhas STL/OBJ com linhas ocultas exatas (shapely). STEP direto (build123d/OpenCascade) fica para depois.

### 9. Diagrama de alcance — ✅ feito
- Curva de alcance (range chart) na vista de corte com a posição da carga, e as cotas de altura de içamento/folga.

### 10. Tandem e múltiplas posições — ✅ feito (2 guindastes, cabos verticais, trajetória interpolada)
- Dois guindastes na mesma carga: regra da alavanca pelo CG, incerteza do CG (±δ), limite reduzido de utilização,
  raios ao longo da trajetória posição A → B, distância mínima entre lanças. Exemplo: `exemplos/motoniveladora/`.
- Conferido contra o plano manual PMC-0014.26 (mesmos números; ver README, "Padrão TSL").
- Falta: carga que gira/inclina entre os guindastes (cabos não verticais), 3+ guindastes, carreta como obstáculo,
  blocos DXF reais do STC600 e da motoniveladora.

## P3 — Produto

### 11. App web em vez de JSON
- Formulário (Streamlit ou NiceGUI) com pré-visualização ao vivo das folhas; visualizador 3D no navegador (glTF + three.js) e link compartilhável — o 3D Lift Plan compartilha plano por URL.

### 12. Cadastro e rastreabilidade
- Frota, acessórios (com certificado, capacidade e validade), operadores/riggers com qualificação.
- Revisões automáticas, QR code no PDF apontando para a versão atual, assinatura digital.

### 13. Qualidade
- Testes automáticos (pytest) com planos de referência conferidos à mão; CI no GitHub.
- Executável para Windows (PyInstaller) para quem não usa Python.
- Importar a planilha Excel atual da empresa.

## Ordem sugerida
1. Tabela de carga digital (1) + vento (2) — eliminam os dois dados mais perigosos digitados à mão.
2. Lingas com CG excêntrico (3) + checagem de dormentes (4).
3. Checklist NR-18 / classificação crítica (5) + área isolada (6).
4. Planta de satélite (7) e app web (11).

## Fontes
- Liebherr Crane Planner 2.0 — https://www.liebherr.com/craneplanner
- 3D Lift Plan — https://3dliftplan.com/Info/Features.aspx , https://www.3dliftplan.com/Download/3DLiftPlanBrochure.pdf
- KHL, *Lift planning software continues to evolve* — https://www.khl.com/news/lift-planning-software-continues-to-evolve/8013517.article
- ASME P30.1-2024 — https://www.asme.org/getmedia/41ec35ba-c7e4-45b1-a070-13fe38221992/c-t_p30_1_2024.pdf
- Liebherr, vento — https://www.liebherr.com/en-dk/mobile-and-crawler-cranes/customer-magazine/in-focus/standing-steady-in-the-wind-4065808 , https://assets-cdn.liebherr.com/versions/61d28acb-d5bc-4fad-8941-6b243f024396/original
- CPA TIN 101 (1–1,25 m²/t) — https://www.cpa.uk.net/downloads/419/CPA%20CIG%20TIN%20101%20(21)%20Issue%20B%20220601.pdf
- ITI, ground bearing pressure — https://www.iti.com/hs-fs/hub/78935/file-619707622-pdf/docs/ground_bearing_pressure_-_practical_applications_for_lifts_of_all_sizes.pdf
- Brilliant Ideas, load spread — https://www.brilliantideasltd.co.uk/guides/load-spread-calculation-guide
- Rigidez de mats (engrXiv) — https://engrxiv.org/preprint/download/3687/6563/5282
- ITI, sling angles — https://www.iti.com/hubfs/ToolboxTalks_42_041015.pdf
- CBIC, NR-18 — https://cbic.org.br/wp-content/uploads/2022/11/cbicmanualsst2021anexoagrupo01.pdf
- NR-18 vigente — https://www.gov.br/trabalho-e-emprego/pt-br/acesso-a-informacao/participacao-social/conselhos-e-orgaos-colegiados/comissao-tripartite-partitaria-permanente/normas-regulamentadora/normas-regulamentadoras-vigentes/nr-18-atualizada-2026.pdf
- NR-10, Portaria 737/2026 — https://www.normaslegais.com.br/legislacao/portaria-mte-737-2026.htm
- build123d, desenho técnico — https://build123d.readthedocs.io/en/latest/tech_drawing_tutorial.html
- contextily — https://contextily.readthedocs.io/
