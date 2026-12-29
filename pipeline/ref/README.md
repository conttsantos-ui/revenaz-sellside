# Tabelas de referência

## `tickers.csv` (mantida à mão)

`tickers.csv` liga a raiz de um código de negociação (as quatro primeiras posições, como `BPAC`
em `BPAC11`) ao código CVM da companhia. Só é necessária para quem preencheu o campo de código de
negociação do formulário cadastral com algo que não é um código (`000000`, `ADR`, o próprio código
CVM). As demais companhias são ligadas automaticamente pelo formulário cadastral.

O estágio `mercado` do pipeline avisa no log quando encontra, nas carteiras de fundos, um papel de
valor relevante cuja raiz não está ligada a nenhuma companhia. Para ligar, confira a razão social no
cadastro da CVM e acrescente uma linha.

## `cnae_divisoes.csv`

Nome curto de cada divisão da CNAE (os dois primeiros dígitos do código), usado para agrupar as empresas
fechadas e os atos de concentração por setor. Segue a tabela oficial do IBGE, com nomes abreviados.

## `cade_lexico.json` (gerada)

Palavras que continuam uma razão social depois de vírgula ou de " e " ("Indústria e Comércio"). O
leitor de editais do CADE usa a lista para separar as requerentes sem partir um nome ao meio. É
recalculada dos próprios dados abertos do CADE:

```sh
python -c "from pipeline import cade; cade.atualizar_lexico()"
```
