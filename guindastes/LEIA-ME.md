# Tabelas de carga da frota

Um arquivo `.json` por guindaste. A matriz de capacidades pode ficar no próprio JSON
(`raios_m`, `lancas_m`, `capacidades_t`) ou num CSV ao lado (`tabela_csv`), que é
mais fácil de digitar no Excel e salvar como "CSV (separado por ponto e vírgula)".

```json
{
  "modelo": "SANY STC800T5",
  "fabricante": "SANY",
  "capacidade_nominal_t": 80,
  "situacao": "CONFERIDA por Fulano em 10/12/2026",
  "fonte": "Manual de operação, tabela 5-3, página 120",
  "vento_max_ms": 9.9,
  "geometria": {"pe_lanca_x": -1.2, "pe_lanca_z": 3.0},
  "configuracoes": [
    {
      "id": "CP15-B7.7x6.3",
      "descricao": "Contrapeso 15 t, patolas 7,7 x 6,3 m, giro 360°",
      "contrapeso_t": 15,
      "base_apoio_m": [7.7, 6.3],
      "vento_max_ms": 9.9,
      "tabela_csv": "sany_stc800t5_cp15.csv"
    }
  ]
}
```

CSV — primeira linha: `raio` e as lanças (m); demais linhas: raio (m) e capacidades (t).
Célula vazia ou `-` = não permitido. Aceita vírgula decimal.

```
raio;10,9;15,0;21,9;28,0
3,0;80;60;;
5,0;55;50;40;
11,0;;22,5;19,0;16,0
```

Regras de consulta (sempre do lado seguro):

* raio que não está na tabela → usa o **próximo raio maior**;
* lança intermediária → usa o **menor** valor entre as duas lanças vizinhas;
* célula vazia / fora da tabela → **não permitido**.

As capacidades são as da tabela do fabricante (capacidade bruta: o peso comparado é
peça + moitão + acessórios). Digite exatamente como no manual, confira duas vezes e
registre em `situacao` quem conferiu.

`sany_stc800t5.json` está **PARCIAL**: só tem o ponto usado no PMC-0002.25 (lança 21,9 m,
raio 11 m = 19,0 t). Complete com a tabela do manual antes de usar em outros planos.
