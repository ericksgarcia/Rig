# Testes cegos — planos feitos só com os dados de entrada, depois comparados

Método: um agente separado leu cada TCC e entregou **só os dados de entrada**; os resultados
dos autores ficaram em arquivo à parte, aberto só depois que o plano foi gerado.
Premissas que faltavam estão marcadas como ADOTADO nas considerações de cada JSON.

## UNESP 2024 — transformador TRSA 16,6 t, XCMG BR300 (tabela completa)

| Item | Autor | rigplan (cego) |
|---|---|---|
| Lança / raio / ângulo | 13,65 m / 5,0 m / 65° | 13,65 m / 5,0 m / 65° |
| Capacidade na tabela | 20.000 kg | 20.000 kg |
| Carga bruta | 17.020 kg | 16.996 kg (linga estimada 40 kg × 88,7 kg reais) |
| Utilização | 85,1 % (acima do limite de 85 %) | 85,0 % (no limite; plano crítico) |
| Linga | grab 4 ramais 10 t, **8 m**, β 13° | grab 4 ramais 10 t, **5 m**, β 27° |
| Tração por perna | 5,7 t (3 pernas efetivas) | 9,3 t (2 pernas efetivas, mais conservador) |
| Reação na patola | 29.895 kg (método simplificado) | 23.377 kg (placa rígida, peso do guindaste no centro) → 29.880 kg com o método simplificado |
| Pressão / dormentes | 3,3 kg/cm² (3 × 1,5 × 0,6 m) | 2,09 kg/cm² (4 × 1,4 × 0,2 m adotados) |
| Vento | 8,0 m/s (sem cálculo) | 5,3 m/s corrigido pela área (cw 2,4 adotado) |

O autor ainda descartou a cinta simples de 4 pernas porque não cabia no gancho DIN 15401 nº 12
(a1 = 125 mm). O programa não verifica essa acomodação.

## IFPI 2026 — contêiner 40', XCMG XCT90BR (sem planta e só 1 ponto da tabela)

| Item | Autor | rigplan (cego) |
|---|---|---|
| Peso do contêiner | 28.750 kg (só a carga, **sem a tara**) | 32.470 kg (tara 3.720 + carga 28.750) |
| Carga bruta | 33.336 kg | 37.056 kg |
| Utilização | 40 % (36/90: contra a capacidade **nominal**) / 91 % | **102,9 % — NÃO OK** (contra os 36 t da tabela a 8 m) |
| Limite adotado | 95 % da nominal | 80 % da tabela |
| Reação na patola | 72,6 t (simplificado, com 36 t) | 55,1 t (placa rígida) → 74,2 t com o método simplificado |
| Patolamento | pranchão 2,2 × 2,0 m (4,4 m²) | área mínima 3,71 m² → 2,0 × 2,0 m |
| Pernas / manilhas 17 t | 7,19 t por ponto (só o contêiner, 4 pontos) | 20,2 t por perna (2 pernas efetivas) — NÃO OK |
| Vento | força: 2,12 kN a 10 m/s | 9,8 m/s adotado (limite do fabricante não informado) |

Conclusão: com o peso real (tara + carga) o içamento **não cabe** na tabela a 8 m. O TCC aprova
porque compara com a capacidade nominal (90 t) e não com a capacidade no raio.

## O que mudou no programa por causa destes testes
- `patolamento.metodo_reacao: "simplificado"` (FS = CBE·R/DS + (PG+CW)/4, com
  `guindaste.peso_proprio_kg` e `contrapeso_adicional_kg`): é o método dos dois TCCs.
- Com `resistencia_solo_kgcm2`, o memorial indica a área mínima de patolamento e o tamanho do pranchão.
- Pendências: verificar a acomodação das pernas no gancho; sugerir o comprimento de linga
  mais longo que a altura permite (menor ângulo).

Fontes: [TCC UNESP](https://repositorio.unesp.br/bitstreams/a73334f7-8374-41c1-a819-716517503ddb/download),
[TCC IFPI](https://bia.ifpi.edu.br/jspui/bitstream/123456789/5820/9/2026_tcc_twvslira_pdf.pdf).
