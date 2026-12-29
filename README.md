# Mesa de situações especiais

Terminal de pesquisa para M&A e situações especiais em companhias abertas brasileiras:
ofertas públicas de aquisição, vendas de controle, atos de concentração no CADE,
reestruturações, insiders, recompras e eventos de capital.

Tudo vem de fontes públicas e oficiais. Um pipeline em Python baixa e classifica os dados e grava
arquivos JSON; o terminal é uma página estática que lê esses arquivos.

## O que tem no terminal

| Código | Tela | O que mostra |
| --- | --- | --- |
| MESA | Painel do dia | Onde há mais sinais, ofertas em aberto, documentos da semana, CADE e insiders |
| SIT | Situações | Companhias ordenadas pela intensidade dos sinais, com as teses detectadas |
| OPA | Ofertas públicas | Casos de OPA com situação, preço ou relação de troca, leilão e linha do tempo |
| MA | Fusões e aquisições | Compras, vendas, propostas, rumores e mudanças de controle |
| CADE | Concentrações | Atos de concentração notificados, inclusive entre empresas fechadas |
| DIST | Crédito | Recuperações judiciais e extrajudiciais, alavancagem alta, documentos de dívida |
| INS | Insiders | Negócios de controladores e administradores com ações da própria companhia |
| REC | Recompras | Programas de recompra e o que a tesouraria de fato comprou |
| ECM | Ofertas de ações | Ofertas de distribuição registradas na CVM |
| TRI | Triagem | Filtro por números das demonstrações e por estrutura acionária |
| DOC | Documentos | Tudo o que as companhias enviaram à CVM, por categoria |
| CALC | Calculadoras | Retorno de OPA em dinheiro e por permuta, tag along, subscrição e recesso |
| ROT | Roteiros | Como cada situação dá dinheiro, o que dá errado e qual regra sustenta a tese |
| LISTA | Minha lista | Companhias marcadas com a estrela (ficam só no navegador) |

Na linha de comando do topo, digite um ticker, o nome de uma companhia ou o código de uma tela.

## Como rodar

Requisitos: Python 3.10 ou mais novo (só biblioteca padrão). `pdftotext` (pacote poppler-utils) é
opcional e serve para ler os editais de OPA.

```bash
# 1. gerar os dados em terminal/data/ (a primeira vez baixa cerca de 140 MB para .cache/)
python3 -m pipeline.build

# variações úteis
python3 -m pipeline.build --skip prices            # sem cotações da B3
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
| Cotações de fechamento | B3, arquivo COTAHIST (quando o host está liberado) |

## Como o pipeline está organizado

- `pipeline/build.py`: orquestra tudo e grava os JSON.
- `pipeline/events.py` e `classify.py`: leem os documentos da CVM e classificam por assunto e relevância.
- `pipeline/opa.py`: agrupa os documentos em casos de OPA e define a situação de cada um.
- `pipeline/cade.py` e `match.py`: leem o Diário Oficial e ligam as partes às companhias abertas.
- `pipeline/situations.py`: combina os sinais em um número de 0 a 100 por companhia.
- `pipeline/insiders.py`, `buybacks.py`, `fundamentals.py`, `ownership.py`, `ecm.py`, `macro.py`, `prices.py`: um arquivo por fonte.
- `pipeline/manual/`: conferências feitas à mão (tickers e termos de OPAs lidos no edital).

O pipeline se identifica com um agente próprio, espaça os pedidos e para ao primeiro bloqueio de um
servidor. O servidor de documentos da CVM limita downloads; quando ele recusa, o edital fica sem
leitura e o terminal avisa.

## Limites

- A classificação dos documentos, os casos de OPA e a ligação de nomes do CADE com companhias abertas
  são automáticos e erram. O terminal aponta para o documento original: confira antes de decidir.
- O número de sinais mede quanto se publicou de relevante sobre a companhia, com peso maior para o
  que é recente. Não diz se a ação está barata nem se a tese vai dar certo.
- Sem as cotações da B3, o valor de mercado usa o último preço de negócio declarado por insiders,
  que pode ter meses. Valores com asterisco usam preço com mais de quatro meses.
- A CVM publica os negócios de insiders com cerca de um mês de atraso.
- Não há notícias, relatórios de corretoras nem preços de dívida.

## Aviso

Ferramenta de pesquisa. Não é recomendação de investimento, oferta de valores mobiliários nem parecer
jurídico. Os roteiros resumem regras da Lei 6.404, da Resolução CVM 215, da Lei 12.529 e da Lei 11.101;
cada oferta tem edital próprio e cada companhia, estatuto próprio.
