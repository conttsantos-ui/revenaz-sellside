# Mesa de situações especiais

Terminal de pesquisa para M&A e situações especiais em companhias abertas brasileiras:
ofertas públicas de aquisição, vendas de controle, atos de concentração no CADE,
reestruturações, insiders, recompras e eventos de capital.

Tudo vem de fontes públicas e oficiais. Um pipeline em Python baixa e classifica os dados e grava
arquivos JSON; o terminal é uma página estática que lê esses arquivos.

## O que tem no terminal

| Código | Tela | O que mostra |
| --- | --- | --- |
| MESA | Painel do dia | Onde há mais sinais, ofertas em aberto, documentos da semana, CADE, insiders e as maiores altas e quedas do mês |
| SIT | Situações | Companhias ordenadas pela intensidade dos sinais, com as teses detectadas |
| OPA | Ofertas públicas | Casos de OPA com situação, preço ou relação de troca, preço de mercado, leilão e linha do tempo |
| MA | Fusões e aquisições | Compras, vendas, propostas, rumores e mudanças de controle |
| CADE | Concentrações | Atos de concentração notificados, inclusive entre empresas fechadas |
| DIST | Crédito | Recuperações judiciais e extrajudiciais, alavancagem alta, documentos de dívida |
| INS | Insiders | Negócios de controladores e administradores com ações da própria companhia |
| REC | Recompras | Programas de recompra e o que a tesouraria de fato comprou |
| ECM | Ofertas de ações | Ofertas de distribuição registradas na CVM |
| TRI | Triagem | Filtro por números das demonstrações, por variação de preço e por estrutura acionária |
| DOC | Documentos | Tudo o que as companhias enviaram à CVM, por categoria |
| CALC | Calculadoras | Retorno de OPA em dinheiro e por permuta, tag along, subscrição e recesso |
| ROT | Roteiros | Como cada situação dá dinheiro, o que dá errado e qual regra sustenta a tese |
| LISTA | Minha lista | Companhias marcadas com a estrela (ficam só no navegador) |

Na linha de comando do topo, digite um ticker, o nome de uma companhia ou o código de uma tela.
A ficha de cada companhia junta os sinais, os números, o preço com gráfico mensal, os donos,
os insiders, as recompras, o CADE e os documentos.

## Como rodar

Requisitos: Python 3.10 ou mais novo (só biblioteca padrão). `pdftotext` (pacote poppler-utils) é
opcional e serve para ler os editais de OPA.

```bash
# 1. gerar os dados em terminal/data/ (a primeira vez baixa cerca de 450 MB para .cache/)
python3 -m pipeline.build

# variações úteis
python3 -m pipeline.build --skip prices            # não pede cotações à B3
python3 -m pipeline.build --skip fundpx            # sem as carteiras de fundos (300 MB a menos)
python3 -m pipeline.build --no-docs                # sem baixar editais de OPA
python3 -m pipeline.build --cade-since 2025-01-01  # CADE a partir de uma data

# 2. testes
python3 -m unittest discover -s tests -t .

# 3. abrir o terminal
python3 -m http.server 8000 -d terminal   # depois abra http://localhost:8000
```

O terminal não tem etapa de build: `terminal/index.html` carrega os módulos de `terminal/js/`
e os dados de `terminal/data/`.

## De onde vêm os dados

| Dado | Fonte |
| --- | --- |
| Fatos relevantes, comunicados, editais, atas | CVM, dados abertos (documentos eventuais, IPE) |
| Cadastro, tickers, segmento de listagem | CVM, cadastro de companhias e formulário cadastral |
| Demonstrações financeiras (12 meses) | CVM, DFP e ITR |
| Acionistas e ações em circulação | CVM, formulário de referência |
| Negócios de administradores e controladores | CVM, valores mobiliários negociados e detidos |
| Programas de recompra e ofertas de ações | CVM, dados abertos |
| Atos de concentração | CADE, editais e despachos publicados no Diário Oficial da União |
| Selic, CDI, IPCA, câmbio e feriados | Banco Central e feriados nacionais, via BrasilAPI |
| Preço de fechamento no fim de cada mês | CVM, composição das carteiras dos fundos (CDA) |
| Cotações diárias (opcional) | B3, arquivo de cotações históricas (COTAHIST) |

## Preços

O site da B3 recusa downloads automáticos feitos de servidores de nuvem, então o terminal não
depende dele. O preço de cada ação sai das carteiras que os fundos entregam à CVM todo mês: valor
de mercado da posição dividido pela quantidade, com a mediana entre os fundos. Os fundos marcam a
carteira pelo fechamento, e por isso centenas deles chegam ao mesmo centavo. Conferido contra os
negócios de insiders dos últimos pregões de setembro, outubro e novembro de 2026, o desvio mediano
ficou em torno de 1% a 2%.

O que isso dá e o que não dá:

- Fechamento do último pregão de cada mês, 13 meses de história, para cerca de 290 papéis no mês
  mais recente (os que algum fundo carrega). O arquivo de cada mês aparece na CVM ao longo do mês
  seguinte.
- Variação em 1, 3, 6 e 12 meses, sem ajuste por proventos. Quando a série mostra um salto de mais
  de três vezes, ou há documento de grupamento, desdobramento ou bonificação por perto, a variação
  não é calculada.
- Não há preço de hoje, variação no dia, volume nem máxima e mínima. Papéis que nenhum fundo
  carrega ficam com o último negócio declarado por insiders, que pode ser antigo.

Para ter cotações diárias, baixe o arquivo de cotações históricas no site da B3 (anual, mensal ou
diário, `COTAHIST_*.ZIP`), salve em `.cache/b3/` e rode o pipeline. Ele lê o que encontrar na pasta
e passa a mostrar fechamento do dia, variação no dia, faixa de 52 semanas e volume. Rodando no seu
computador, o pipeline também tenta baixar o arquivo do ano, uma vez, sem insistir. O leitor desse
arquivo segue o layout publicado pela B3 e foi testado com registros montados à mão, não com um
arquivo real.

## Como o pipeline está organizado

- `pipeline/build.py`: orquestra tudo e grava os JSON.
- `pipeline/events.py` e `classify.py`: leem os documentos da CVM e classificam por assunto e relevância.
- `pipeline/opa.py`: agrupa os documentos em casos de OPA e define a situação de cada um.
- `pipeline/cade.py` e `match.py`: leem o Diário Oficial e ligam as partes às companhias abertas.
- `pipeline/situations.py`: combina os sinais em um número de 0 a 100 por companhia.
- `pipeline/insiders.py`, `buybacks.py`, `fundamentals.py`, `ownership.py`, `ecm.py`, `macro.py`: um arquivo por fonte.
- `pipeline/fundpx.py`: fechamento mensal a partir das carteiras de fundos. `pipeline/prices.py`: arquivo de cotações da B3.
- `pipeline/manual/`: conferências feitas à mão (tickers e termos de OPAs lidos no edital).

O pipeline se identifica com um agente próprio, espaça os pedidos e para ao primeiro bloqueio de um
servidor. O servidor de documentos da CVM limita downloads; quando ele recusa, o edital fica sem
leitura e o terminal avisa.

## Limites

- A classificação dos documentos, os casos de OPA e a ligação de nomes do CADE com companhias abertas
  são automáticos e erram. O terminal aponta para o documento original: confira antes de decidir.
- O número de sinais mede quanto se publicou de relevante sobre a companhia, com peso maior para o
  que é recente. Não diz se a ação está barata nem se a tese vai dar certo.
- O preço é o do fim do último mês publicado, não o de hoje. Valor de mercado, múltiplos e
  diferenças de preço em ofertas são aproximações: informe o preço atual nas calculadoras.
- Valor de mercado é número de ações vezes preço. Com asterisco, o preço tem mais de quatro meses
  ou houve grupamento, desdobramento ou bonificação recente, e o número de ações pode não estar na
  mesma base do preço. Companhias com classes de ações de direitos econômicos diferentes ficam com
  valor de mercado distorcido.
- A CVM publica os negócios de insiders com cerca de um mês de atraso.
- Não há notícias, relatórios de corretoras nem preços de dívida.

## Aviso

Ferramenta de pesquisa. Não é recomendação de investimento, oferta de valores mobiliários nem parecer
jurídico. Os roteiros resumem regras da Lei 6.404, da Resolução CVM 215, da Lei 12.529 e da Lei 11.101;
cada oferta tem edital próprio e cada companhia, estatuto próprio.
