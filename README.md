# Revenaz Terminal

Terminal de inteligência de M&A para o Brasil, montado só com dados públicos oficiais. Junta o que se
usa de um FactSet, de um PitchBook e de um Capital IQ num lugar só: companhias abertas com
demonstrações e múltiplos, operações notificadas ao CADE, fundos de participações e suas gestoras,
ofertas públicas, o universo de empresas fechadas de porte médio e grande e as listas de compradores
de cada mandato.

Nenhum número é inventado. O que vem da fonte aparece em azul, o que o terminal calcula aparece em
preto, e cada bloco diz de onde veio.

## O que tem

| Aba | Para quê | Fonte |
| --- | --- | --- |
| Monitor | O que saiu nos últimos dias: anúncios de M&A, atos de concentração, múltiplos por setor | CVM, CADE |
| Screener | Filtrar as companhias abertas por setor, porte, margem, alavancagem e múltiplos | CVM |
| Comps | Comparáveis lado a lado, com medianas, quartis e a faixa de valor implícita para um alvo | CVM |
| Operações | Atos de concentração do CADE, fatos relevantes de M&A, laudos, OPAs, acordos de acionistas e participações relevantes | CADE, CVM |
| Investidores | Gestoras e FIPs: patrimônio, capital a chamar, cotistas, histórico | CVM |
| Ofertas | Emissões registradas e ranking de coordenadores | CVM |
| Privadas | Cerca de 109 mil empresas fechadas: atividade, capital, filiais, sócios, lucro real, BNDES, CADE | Receita Federal, BNDES, CADE |
| Compradores | Lista de potenciais compradores por mandato, com sugestões de abertas, fechadas, fundos e de quem já comprou no setor | todas |
| Impacto | Simular a compra de uma empresa de porte médio por cada companhia listada: alavancagem depois da compra, lucro por ação, preço máximo que não dilui, gatilhos de assembleia e de CADE; e a faixa de preço pelos múltiplos das listadas do setor | CVM, CADE, Banco Central |
| Macro | Juros, câmbio, crédito e investimento direto; inflação, PIB, atividade e desemprego | Banco Central, IBGE |
| Copiloto | Perguntas em português respondidas com os dados do terminal | — |

Cada companhia aberta tem uma ficha (demonstrações desde 2010, acionistas, administração, grupo,
eventos, pares) e cada gestora tem a sua (fundos, operações no CADE, investidas conhecidas).
Tudo exporta para Excel.

Os números das companhias listadas passam por conferências automáticas antes de aparecer: escala e
período de cada entrega, demonstração que a base da CVM traz em cópias, formulário de referência
gravado mais de uma vez, quantidade de ações entre duas fontes oficiais, lucro por ação contra o
lucro do período, demonstrações em dia, e a cotação da B3
contra o preço que os fundos informam à CVM. O que a conferência corrige ou não consegue fechar fica
marcado na ficha da companhia e reunido em "Fontes e método".

A cotação de cada ação é o fechamento oficial do último pregão da B3 (arquivo de cotações históricas
do mercado à vista), com média de 90 dias ponderada pelo volume, giro médio diário e faixa de 52
semanas. Papel sem negócio em cem dias, ou base gerada sem o arquivo da B3, usa o fechamento de fim de
mês implícito nas carteiras de fundos da CVM, e a tela diz qual foi usado.

## Como rodar

O terminal é uma página estática que lê os arquivos de `app/data`. Esses arquivos não vêm com o
código: são gerados pelo pipeline a partir das fontes públicas.

```sh
make setup          # ambiente Python (uv) com duckdb, requests e pytest
make dados          # fetch + load + build + export: baixa tudo e grava app/data
make serve          # http://127.0.0.1:8765
make teste
make reproduz       # gera duas vezes em pastas de trabalho e confere que os arquivos saem iguais
```

Ou etapa por etapa, e só para o que interessa:

```sh
python -m pipeline fetch --only cvm cade      # baixa o que mudou
python -m pipeline fetch --only b3            # cotações do pregão: um arquivo por ano, refeito a cada 12 horas
python -m pipeline load  --only cade          # converte para Parquet
python -m pipeline build --only deals privadas entidades
python -m pipeline export --only deals privadas
```

A primeira carga completa pede cerca de 20 GB de disco e 12 GB de memória. A parte pesada é o
cadastro da Receita (7 GB compactados, 21 milhões de empresas); as atualizações seguintes só baixam
o que mudou. Sem a Receita (`--only` nas demais fontes) o terminal funciona sem a aba Privadas.

## Como é feito

```
fontes públicas ─► data/raw ─► data/warehouse (Parquet + DuckDB) ─► app/data (JSON) ─► app (página estática)
       fetch            load                 build                      export
```

- `pipeline/` — ETL em Python sobre DuckDB. Cada fonte é um módulo com `download()` e `load()`; cada
  estágio de `build` é um módulo com `build(con)`; `export` grava JSON compacto, fatiado por empresa
  ou por faixa de CNPJ para que a página só baixe o que abre.
- `app/` — a página: módulos ES sem empacotador nem dependência externa. `js/store.js` lê os dados,
  `js/views/` tem uma visão por aba, `js/caps.js` cuida do que depende de onde a página está hospedada
  (listas salvas, exportação, copiloto) e degrada para o navegador quando não há.
- `tests/` — pytest para as regras do pipeline e, via Node, para formatação, Excel, fatiamento e a
  conta de impacto (`app/js/impacto.js`, funções puras conferidas contra a conta à mão).

Variáveis de ambiente: `RVZ_RAW`, `RVZ_WAREHOUSE`, `RVZ_APP_DATA` e `RVZ_DB` mudam os caminhos;
`RVZ_USER_AGENT` muda a identificação nas requisições; `RVZ_CADE_EDICAO` aponta a edição dos dados
abertos do CADE quando ela muda; `RVZ_RFB_CONNECTIONS` limita as conexões à Receita; `RVZ_THREADS`
limita as linhas de execução do DuckDB (máquina com pouca memória).

### A mesma entrada dá sempre a mesma saída

Os mesmos arquivos em `data/raw` dão os mesmos arquivos em `app/data`, byte a byte; muda só a hora da
geração em `meta.json`. Para isso todo desempate tem critério escrito, toda lista termina numa chave
única e as janelas de data contam a partir das datas da própria base, não do dia em que se roda.

`make reproduz` confere: roda `build` e `export` duas vezes em pastas de trabalho e compara tudo. A
segunda geração usa 3 linhas de execução em vez de 1 e recebe a carga embaralhada: as mesmas linhas,
em outra ordem, em cada Parquet e em cada tabela que a carga grava no banco. Lista sem critério de
desempate, soma em ponto flutuante que depende da ordem das parcelas e objeto montado na ordem em que
as linhas chegam aparecem como arquivo diferente. `--semente N` troca o embaralhamento, e `python -m
pipeline.reproduz --carga` refaz também a carga a partir de `data/raw` (demora: inclui o cadastro da
Receita). Duas cargas dos mesmos arquivos dão as mesmas linhas, mas não na mesma ordem: por isso
nada depois da carga pode depender da ordem, e é isso que o embaralhamento confere.

## Fontes

| Fonte | O que entra |
| --- | --- |
| CVM, Dados Abertos | Cadastro, DFP e ITR, formulário de referência, documentos eventuais, FIPs, ofertas, carteiras mensais de fundos |
| B3, cotações históricas | Fechamento, máxima, mínima, quantidade e volume de cada pregão do mercado à vista (arquivo anual `COTAHIST`) |
| CADE | Atos de concentração desde 2015: dados abertos e editais e despachos publicados no SEI |
| Receita Federal | Cadastro do CNPJ (empresas, estabelecimentos, sócios) e relação de empresas no lucro real |
| BNDES, Dados Abertos | Financiamentos diretos e indiretos não automáticos; carteira da BNDESPar |
| IBGE, SIDRA | Séries de preços, atividade e trabalho |
| Banco Central, SGS | Meta da Selic, CDI, dólar e euro (PTAX), juros e inadimplência do crédito, investimento direto no país |
| BrasilAPI | Selic e CDI correntes, só quando o Banco Central não responde |

O pipeline baixa uma coisa de cada vez de cada fonte, com intervalo entre pedidos ao SEI do CADE e no
máximo três conexões à Receita, e para quando a fonte recusa. Não usa rota que exija captcha nem se
faz passar por navegador.

A B3 é fonte opcional: se o arquivo dela não puder ser baixado, o resto do pipeline segue e a cotação
de base volta a ser a de fim de mês da CVM. O arquivo é lido registro a registro pelo leiaute de
posições fixas que a B3 publica, e a carga recusa arquivo truncado (o rodapé declara o total de
registros). Os arquivos da B3 não entram no repositório.

Em rede restrita, o pipeline precisa alcançar só estes endereços: `dados.cvm.gov.br`,
`arquivos.receitafederal.gov.br`, `sei.cade.gov.br`, `cdn.cade.gov.br`, `dadosabertos.bndes.gov.br`,
`apisidra.ibge.gov.br`, `api.bcb.gov.br`, `brasilapi.com.br` e `bvmf.bmfbovespa.com.br` (cotações da
B3).

## Onde as fontes enganam, e o que o terminal faz

- **Entregas em cópias.** A base aberta da CVM traz algumas entregas, quase todas de companhias
  recém-registradas, com cada conta de uma demonstração repetida duas, três ou quatro vezes (97
  entregas de 64 companhias em dezembro de 2026). Somadas, as linhas contam investimento, dividendos
  e despesas em dobro. O terminal fica com um valor por conta (`pipeline/copias.py`). Quando as cópias
  divergem, decide nesta ordem: só um valor fecha as somas da própria demonstração; a entrega seguinte
  repete o período como comparativo; outra demonstração da mesma entrega confirma. Sem nenhuma das
  três, fica o valor da maioria das cópias, ou a cópia preenchida contra a em branco, e a conta sai
  sinalizada como aposta; com duas versões inteiras e nada que decida, fica uma versão coerente e o
  aviso de conferir no documento. Medido decidindo sem o comparativo e conferindo com ele onde existe:
  soma, 16 contas de 16; maioria, 27 de 27; cópia preenchida, 6 de 6; escolha sem critério, 19 de 65.
  São poucas entregas, e as contas de uma entrega acertam ou erram juntas: por isso só soma,
  comparativo e outra demonstração contam como confirmação.
- **Formulário de referência gravado mais de uma vez.** Quando o formulário é reenviado sem mudar de
  número (no pedido de registro de uma companhia nova, por exemplo), a base aberta guarda todas as
  gravações de cada seção no mesmo documento. Lidas juntas, davam acionistas diretos com 300% do
  capital na Claro e 400% na J&F, controladas repetidas e conselheiros que já saíram (16 dos 2.083
  formulários de 2024 a 2026; dois em uso em dezembro de 2026). Vale a última gravação
  (`pipeline/fre.py`). Nas seções que a CVM numera linha a linha, um salto na numeração separa as
  gravações: dentro de uma, o maior salto medido é de 10; entre duas, o menor é de 555. A lista de
  administradores não tem numeração: é cortada pela ordem do arquivo, só nesses documentos, e fica
  sinalizada quando o ponto de corte não é certo. Conferido por fora nos dois formulários em uso: de
  uma gravação para a seguinte, a eleição mais recente nunca recua (Claro: abril e depois agosto de
  2026; J&F: fevereiro e depois outubro de 2026), e na J&F a data em que o diretor de relações com
  investidores assumiu só é a do formulário cadastral nas duas últimas gravações. A mesma sociedade
  ou a mesma pessoa listada duas vezes com dados idênticos aparece uma vez. A conferência
  "Formulário de referência" de cada companhia diz o que foi cortado e acusa a lista de acionistas
  diretos que não soma 100% do capital (meio ponto de tolerância, para mais ou para menos): linha a
  mais ou linha cortada por engano aparecem aí.
- **Fluxo de caixa nos dois métodos.** Quando a entrega traz o direto e o indireto, vale o indireto.
- **Documentos do mesmo dia com o mesmo assunto.** Sai só o que é repetição: a linha repetida do mesmo
  protocolo e a versão anterior de um documento reapresentado. Dois documentos diferentes com o mesmo
  assunto (duas declarações de participação, o acordo e o aditivo) ficam os dois.
- **Segmento de listagem e diretor de RI.** O formulário cadastral guarda as linhas antigas ao lado das
  atuais. Vale a linha em vigor com início mais recente; nome e e-mail do diretor saem da mesma linha,
  de quem está no cargo. O segmento é o que a companhia declara à CVM.
- **Códigos de negociação.** Bônus de subscrição não entram. Código terminado em 11 é unit, salvo quando
  o formulário cadastral diz que é ação preferencial.
- **Gestora de fundo em cogestão.** O cadastro de fundos da CVM tem uma linha por gestora. O terminal
  atribui o fundo a uma só: registro em funcionamento, o mais recente, gestora pessoa jurídica e, na
  cogestão, a que tem mais fundos no cadastro.
- **Formulários do ano.** A janela dos formulários de referência e cadastral são os três últimos anos
  com arquivo baixado, não os três últimos do calendário: na virada do ano, antes de a CVM publicar o
  arquivo novo, nada some.

## O que não tem, e por quê

- **Valor e múltiplo de transações privadas.** Nem a CVM nem o CADE divulgam preço de operações em
  dados estruturados. Quando uma companhia aberta divulga, está no fato relevante, a um clique.
- **Cotação em tempo real.** A cotação de base é o fechamento oficial do último pregão da B3 que a base
  alcança (ou o de fim de mês da CVM, sem o arquivo da B3). Com o terminal aberto no claude.ai, as
  cotações do dia podem vir de uma planilha do Google Sheets de quem usa (função GOOGLEFINANCE), com
  atraso de cerca de 15 minutos, e as células amarelas aceitam cotação digitada. Tempo real de fato,
  livro de ofertas e negócio a negócio pedem uma fonte licenciada.
- **Preço ajustado por proventos.** Média de 90 dias, faixa de 52 semanas e gráficos usam o preço
  negociado em cada dia. Quando a B3 marca grupamento, bonificação ou desdobramento no registro do papel,
  média e faixa contam só dali em diante, com aviso. Alta de mais de 60% ou queda de mais de 37,5% de um
  pregão para o outro, sem essa marca, é movimento de mercado: continua na conta e também ganha aviso.
- **Preço de mercado para classe de ação que quase não negocia.** Papel com negócio em menos de 10% dos
  últimos 63 pregões fecha a preço de negócio isolado, que pode ficar meses parado enquanto a classe
  negociada da companhia se move. Esse preço fica fora do valor de mercado quando a companhia tem outra
  classe com negociação regular: a cotação dela vale para todas as ações, o valor sai marcado como
  aproximado e a ficha diz qual papel ficou fora e por quê. A célula amarela aceita outro preço.
- **Quantidade de ações depois de grupamento ou desdobramento.** A CVM não publica a data em que o evento
  chega ao pregão; a B3 marca essa data no registro do papel. O terminal cruza as duas: cotação anterior à
  marca multiplica a quantidade anterior, cotação posterior multiplica a nova. Se a quantidade informada à
  CVM ainda é a de antes de um evento já marcado, a companhia fica sem quantidade e sem valor de mercado,
  com o motivo na aba Conferências. As posições de fundos, que são de meses atrás, são divididas pela
  quantidade de ações do balanço mais próximo da data delas; sem balanço que confira, ficam sem percentual.
- **Parecer jurídico.** Os gatilhos da aba Impacto (assembleia e direito de retirada do art. 256 da Lei
  das S.A., notificação ao CADE) são triagem pelos números informados. A lei compara o preço com o
  patrimônio do alvo a preços de mercado e, no CADE, com o faturamento bruto do grupo econômico: o
  laudo e o advogado decidem. Em alvo listado, a cotação média de 90 dias entra na comparação contada
  até o último pregão da base, não até a data do contrato.
- **Carteira de investidas dos FIPs.** Não é pública em dados estruturados. O vínculo aparece quando o
  fundo consta como sócio na Receita ou como acionista no formulário de referência.
- **Demonstrações de empresas fechadas.** O que há delas é cadastro, regime de tributação e
  financiamentos do BNDES. Capital social é declaratório e não mede tamanho.
- **Curva de juros e câmbio durante o dia.** Juros e câmbio são os do Banco Central: o valor do último
  dia e, nas séries, o do fim de cada mês. Não há juros futuros nem expectativas de mercado.
- **EBITDA ajustado.** O EBITDA é o reportado (EBIT mais depreciação e amortização), sem ajuste por
  itens não recorrentes.

A aba "Fontes e método" do terminal detalha cada cálculo.

## Dados pessoais

O cadastro da Receita é público, mas o terminal carrega só o que serve à análise de empresas: não
entram registros de pessoas físicas (empresário individual, produtor rural), nem e-mail, telefone ou
endereço de rua, nem o CPF mascarado de sócios. Entram nome, qualificação e data de entrada de
sócios e administradores de sociedades.
