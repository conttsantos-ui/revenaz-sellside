// Fontes e método: de onde vem cada número, como é calculado e o que o terminal não cobre.
import { h, set, block, facts, copyText, matrixToTSV, segmented, nivel, NIVEL } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as L from '../live.js';
import { classOf, sheetTemplate } from '../valor.js';

// Texto fixo, ou função de (b3): b3 diz se a base traz os fechamentos diários da B3; sem eles vale o fim de mês da CVM.
const METODO = [
  ['Demonstrações', 'DFP (anual) e ITR (trimestral) da CVM desde 2010, consolidado quando existe. O quarto trimestre é o exercício menos os nove meses; os últimos doze meses somam os quatro trimestres mais recentes e, na falta deles, valem os do último exercício. Quando a companhia passa a apresentar consolidado (ou deixa de apresentar) sem mudar de tamanho, os doze meses somam as duas visões e a ficha avisa; sem essa prova, vale o último exercício. Quando a entrega traz o fluxo de caixa pelos métodos direto e indireto, vale o indireto.'],
  ['Escala das entregas', 'Cada entrega declara se os valores estão em reais ou em milhares, e algumas declaram errado. Como toda entrega repete o ativo total do exercício anterior, o terminal compara esse comparativo com o que a entrega anterior informou: diferença de mil vezes denuncia a escala errada, e a entrega é corrigida. O capital social do formulário de referência, que vem sempre em reais, serve de âncora. Correções só de mil vezes, só quando aproximam a entrega das vizinhas, e listadas companhia a companhia no quadro de qualidade.'],
  ['Entregas em cópias', 'A base aberta da CVM traz algumas entregas, quase todas de companhias recém-registradas, com cada conta de uma demonstração repetida duas, três ou quatro vezes. Somadas, as linhas contam investimento, dividendos e despesas em dobro: o terminal fica com um valor por conta. '
    + 'Quando as cópias trazem valores diferentes, decide nesta ordem: só um deles fecha as somas da própria demonstração; a entrega seguinte da companhia repete o período como comparativo; outra demonstração da mesma entrega confirma (ativo igual a passivo, lucro igual à remuneração de capitais próprios do valor adicionado). '
    + 'Sem nenhuma das três, fica o valor da maioria das cópias, ou a cópia preenchida contra a em branco, e a conta sai sinalizada como aposta; com duas versões inteiras e nada que decida, fica uma versão coerente e o aviso de conferir no documento. '
    + 'Medido em dezembro de 2026, decidindo sem o comparativo e conferindo com ele onde existe: a soma acertou 16 contas de 16, a maioria 27 de 27 e a cópia preenchida 6 de 6, em poucas entregas; escolher sem critério acertou 19 de 65, e por isso não vale como resposta.'],
  ['Formulário de referência', 'Quando o formulário é reenviado sem mudar de número, como no pedido de registro de uma companhia nova, a base aberta da CVM guarda todas as gravações de cada seção no mesmo documento. Lidas juntas, dão acionistas diretos com 300% ou 400% do capital, controladas em triplicata e conselheiros que já saíram. Vale a última gravação. '
    + 'Nas seções que a CVM numera linha a linha (acionistas, participações, capital, auditores), um salto na numeração separa uma gravação da seguinte: dentro de uma gravação os números são vizinhos, e entre duas o salto é de centenas ou milhares. A lista de administradores não tem numeração: é cortada pela ordem do arquivo, só nos documentos em que a numeração das outras seções mostra mais de uma gravação, e fica sinalizada quando o ponto de corte não é certo. '
    + 'A mesma sociedade ou a mesma pessoa listada duas vezes com dados idênticos aparece uma vez. Medido em dezembro de 2026: 16 dos 2.083 formulários de 2024 a 2026 vêm assim, e dois estão em uso (Claro e J&F).'],
  ['Quantidade de ações', 'Duas fontes oficiais: o capital social do formulário de referência e a composição do capital que acompanha cada balanço. Quando coincidem, valem. Quando divergem, o terminal procura a explicação nos próprios dados: ações em tesouraria já descontadas ou canceladas, aumento de capital aprovado depois do balanço, grupamento ou desdobramento. O lucro por ação do balanço decide qual das duas está certa. Sem explicação, a ficha traz o ponto de atenção e as duas quantidades. Grupamento e desdobramento pedem cotação e quantidade na mesma base: quando a B3 marca o evento no papel, a data da marca diz de que lado está cada cotação; e se a quantidade informada à CVM ainda é a de antes de um evento que a B3 já marcou, a ficha fica sem quantidade e sem valor de mercado, com o motivo, em vez de multiplicar preço novo por quantidade antiga.'],
  ['Lucro por ação', 'Conferência de cada companhia: o lucro por ação básico do balanço, vezes as ações fora da tesouraria, tem de reproduzir o lucro dos controladores do mesmo período, dentro do arredondamento do próprio lucro por ação. Quando não reproduz, a ficha diz por quê: quantidade que mudou no período (a companhia usa a média), evento posterior ao balanço ou critério próprio da companhia.'],
  ['Grupamentos e desdobramentos', 'Cotação e quantidade de ações precisam estar na mesma base. Se a quantidade já reflete o evento e a cotação de fechamento ainda é anterior, ela multiplica a quantidade de antes. A cotação do dia e a digitada são comparadas com a de fechamento: a que estiver mais perto do salto esperado é tratada como nova.'],
  ['Lucro dos controladores', 'Linha da demonstração do resultado. Desde 2021, cerca de um quarto das entregas consolidadas traz essa linha zerada, sem a divisão entre controladores e não controladores. Nesses casos o terminal não assume zero: usa o lucro líquido total se os não controladores têm até 2% do patrimônio (e avisa), e deixa P/L e retorno sobre o patrimônio em branco se têm mais.'],
  ['EBITDA', 'Resultado antes do resultado financeiro e dos tributos (conta 3.05) mais depreciação e amortização (demonstração do valor adicionado, linha 7.04.01; na falta, o fluxo de caixa). Sem ajustes por itens não recorrentes: confira nas notas da companhia antes de usar num múltiplo.'],
  ['Dívida líquida', 'Empréstimos e financiamentos de curto e longo prazo (2.01.04 e 2.02.01) menos caixa e aplicações financeiras. Arrendamentos só entram quando a companhia os apresenta dentro dessas contas.'],
  ['Cotação', (b3) => 'Origens, nesta ordem de precedência: a que você digita numa célula amarela; o último negócio do dia, quando as cotações do dia estão ligadas (ver o bloco Cotações do dia, acima); '
    + (b3 ? 'o fechamento oficial do último pregão em que o papel teve negócio na B3, do arquivo de cotações históricas do mercado à vista, se houve negócio nos últimos cem dias; e, na falta dele, ' : 'e ')
    + 'o fechamento de fim de mês implícito nas carteiras que os fundos entregam à CVM, que é a mediana do valor de mercado dividido pela quantidade entre pelo menos três fundos que concordam em 1%. '
    + (b3 ? 'O gráfico mostra a série diária da B3 e a mensal da CVM; nenhuma é ajustada por proventos nem desdobramentos.' : 'A série mensal do gráfico é a da CVM e não é ajustada por proventos nem desdobramentos. '
      + 'O pipeline também lê o arquivo de cotações históricas da B3 (fechamento de cada pregão), mas esta versão da base foi gerada sem ele.')],
  ['Conferência B3 × CVM', (b3) => (b3 ? '' : 'Quando a base traz os fechamentos da B3: ') + 'As duas fontes são independentes, uma é a bolsa e a outra são os gestores de fundos. Para cada papel o terminal compara o preço que os fundos '
    + 'informaram para o fim de mês com o fechamento da B3 no último pregão daquele mês. Diferença de até 1,5% confere; acima disso a conferência da companhia marca atenção e pede para olhar provento, grupamento ou troca de código.'],
  ['Média de 90 dias, giro e faixa', (b3) => (b3 ? '' : 'Quando a base traz os fechamentos da B3: ') + 'Média de 90 dias é o volume financeiro dividido pela quantidade negociada nos 90 dias corridos até o último pregão da base, ou seja, '
    + 'ponderada pelo volume. Giro médio é o volume financeiro por pregão nos últimos 21 e 63 pregões; dia sem negócio conta como zero. A faixa de 52 semanas usa máximas e mínimas de cada pregão. Nada é ajustado por proventos. '
    + 'Quando a B3 marca grupamento, bonificação ou desdobramento na especificação do papel, os preços de antes ficam em outra base: média e faixa passam a contar só do primeiro pregão com a marca em diante, com aviso. '
    + 'Alta de mais de 60% ou queda de mais de 37,5% entre dois fechamentos, sem essa marca, é movimento de mercado: continua na conta e também ganha aviso.'],
  ['Valor de mercado', 'Cotação vezes ações de cada classe, sem as em tesouraria, com a quantidade conferida entre formulário de referência e balanço (ver Quantidade de ações). A página refaz a conta a cada cotação nova, com a mesma regra do pipeline. Em companhias negociadas só por units o valor é aproximado e vem marcado. '
    + 'Papel com negócio em menos de 10% dos últimos 63 pregões não tem negociação regular: o fechamento dele é preço de negócio isolado e fica fora da conta quando a companhia tem outra classe negociada, '
    + 'cuja cotação passa a valer para todas as ações (valor aproximado, com o papel e o motivo na ficha). Se nenhuma classe negocia com regularidade, vale a cotação que houver, também marcada.'],
  ['Valor da firma', 'Valor de mercado mais dívida líquida mais participação de não controladores. Não se calcula para bancos e seguradoras.'],
  ['Múltiplos', 'EV/Receita, EV/EBITDA e EV/EBIT sobre os últimos doze meses; P/L sobre o lucro atribuído aos controladores (em branco quando a companhia não o informa e tem não controladores relevantes); P/VP sobre o patrimônio dos controladores. Negativos aparecem como "n.s." e ficam fora de medianas e quartis.'],
  ['Anúncios', 'Aquisição, alienação, fusão, controle, OPA e os demais temas vêm de regras de texto aplicadas ao assunto do documento. Servem para filtrar; o documento original está a um clique. '
    + 'Dois documentos diferentes entregues no mesmo dia com o mesmo assunto aparecem os dois; sai só a linha repetida do mesmo protocolo e a versão anterior de um documento reapresentado.'],
  ['Setores', 'Companhias abertas seguem o setor de atividade do cadastro da CVM, com nomes abreviados. Empresas fechadas seguem a CNAE principal da Receita.'],
  ['Segmento, códigos e diretor de RI', 'Vêm do formulário cadastral, que guarda as linhas antigas ao lado das atuais. Vale a linha em vigor com início mais recente; nome e e-mail do diretor de relações com investidores saem da mesma linha, de quem está no cargo. '
    + 'O segmento de listagem é o que a companhia declara à CVM. Bônus de subscrição não entram na lista de códigos; código terminado em 11 é unit, salvo quando o formulário diz que é ação preferencial.'],
  ['Fundos detentores', 'Posições em ações declaradas pelos fundos brasileiros nas carteiras mensais. A CVM libera cada carteira com defasagem, e fundos estrangeiros não aparecem. O % do capital divide a posição pela quantidade de ações da companhia; quando a B3 marcou grupamento, bonificação ou desdobramento depois da data das carteiras, o divisor é a quantidade do balanço mais próximo daquela data, e a participação fica em branco se nenhum balanço confere com o evento. A gestora de cada fundo é a do cadastro da CVM, pelo registro em funcionamento mais recente; fundo em cogestão é atribuído a uma só gestora, a que tem mais fundos no cadastro.'],
  ['Atos de concentração', 'Uma linha por processo no CADE desde 2015. Compradora, alvo e grupo econômico são os do registro público do processo, quando ele aponta; os casos mais recentes vêm do edital e só ganham esses campos quando o CADE atualiza os dados abertos. Casos de 2015 sem decisão nas fontes aparecem como "Sem informação".'],
  ['Vínculo entre bases', 'Uma requerente do CADE é ligada a uma companhia aberta ou a uma empresa fechada só quando a razão social coincide por inteiro (sem acentos, pontuação e forma societária) e aponta para um único CNPJ, ou para um homônimo muito maior que os demais. Não há casamento aproximado: empresas que mudaram de nome, estrangeiras e homônimas ficam sem vínculo.'],
  ['Empresas fechadas', 'Sociedades com matriz ativa no cadastro da Receita e algum sinal de porte: lucro real com capital de R$ 1 milhão ou mais, capital de R$ 30 milhões ou mais (R$ 5 milhões em S.A.), dez filiais, fundo no quadro societário, contrato com o BNDES, registro na CVM ou participação em ato de concentração. Capital declarado acima de R$ 1 bilhão só é aceito com outra evidência de porte, porque o cadastro tem erros grosseiros.'],
  ['Controle das fechadas', 'Lido do quadro societário: fundo de investimento, estatal, sócio no exterior, outra pessoa jurídica ou pessoas físicas. Sociedades anônimas listam diretores e conselheiros, não acionistas, e por isso aparecem como "acionistas fora do cadastro".'],
  ['Geração da base', 'Os mesmos arquivos das fontes dão sempre os mesmos números: todo desempate tem critério escrito, toda lista termina numa chave única e as janelas de data contam a partir das datas da própria base, não do dia em que ela é gerada. '
    + 'A conferência gera a base duas vezes e compara os arquivos byte a byte; na segunda, a carga entra embaralhada (as mesmas linhas, em outra ordem) e o número de linhas de execução muda. Lista sem desempate ou soma que dependa da ordem das parcelas aparece como arquivo diferente.'],
  ['Juros e câmbio', 'Séries do Banco Central. As diárias (meta da Selic, CDI, dólar e euro pela PTAX de venda) entram nos gráficos pelo valor do último dia de cada mês; os indicadores do topo da aba Macro mostram o último dia disponível. O investimento direto em 12 meses é a soma dos fluxos mensais, calculada pelo terminal.'],
  ['Fôlego de compradores', 'Na aba Compradores, quanto de dívida líquida ainda cabe até 3x o EBITDA dos últimos doze meses. É uma régua única para ordenar a lista, não o limite de crédito de cada companhia.'],
  ['Impacto: alavancagem', 'Na aba Impacto, a conta de cada compradora parte do que ela publicou nos últimos doze meses. Dívida líquida depois da compra: a de hoje, mais o caixa usado e a dívida nova, mais a dívida líquida do alvo quando a fatia passa de 50%. EBITDA depois: os dois somados, sem sinergias. Bancos e seguradoras ficam sem essa conta.'],
  ['Impacto: lucro por ação', 'Lucro dos controladores da compradora, mais a fatia comprada do lucro do alvo e as sinergias depois do imposto, menos os juros da dívida nova e o rendimento que o caixa usado deixa de ter, também depois do imposto; dividido pelas ações de hoje mais as emitidas ao preço de mercado. Fica de fora o que depende do contrato e do laudo: alocação do preço (amortização de mais-valia), ágio fiscal, custos da operação e mudança no custo da dívida que já existe. O CDI é o do Banco Central; spread, rendimento do caixa, alíquota, sinergias e teto de alavancagem são premissas suas, nas células amarelas.'],
  ['Impacto: preço que não dilui', 'Maior preço pela fatia que deixa o lucro por ação da compradora igual, mantida a forma de pagamento: o ganho anual (fatia do lucro do alvo mais sinergias depois do imposto) dividido pelo custo de cada real pago (juros e rendimento perdido depois do imposto, mais o lucro por real de valor de mercado na parte paga em ações). Com pagamento só em caixa e dívida o limite é o mesmo para qualquer compradora; com ações, depende do P/L de cada uma. A arbitragem de múltiplo é o EBITDA comprado avaliado ao múltiplo em que a compradora negocia, menos o que se pagou por ele, e só vale se o mercado mantiver esse múltiplo.'],
  ['Impacto: gatilhos', 'Triagem pelos números, não parecer jurídico. Assembleia da compradora: compra de controle por companhia aberta em que o preço é investimento relevante, a partir de 10% do patrimônio líquido dela (Lei 6.404, art. 256, I, e art. 247, parágrafo único). Preço acima das referências: preço por 100% do capital maior que uma vez e meia o maior entre o patrimônio líquido contábil e 15 vezes o lucro líquido do alvo, o que também leva à assembleia e, sem liquidez e dispersão das ações da compradora, ao direito de retirada (art. 256, II e § 2º). A lei manda avaliar o patrimônio a preços de mercado, o que depende de laudo e o terminal não faz. Em alvo listado ela olha também a cotação média de 90 dias: quando o alvo é uma companhia aberta e a base traz os fechamentos da B3, o valor de mercado por essa média entra como terceira referência, contado até o último pregão da base e não até a data do contrato. O giro médio da B3 também dá os pregões necessários para o mercado absorver as ações do pagamento, a 20% do giro. CADE: faturamento de R$ 750 milhões num grupo e R$ 75 milhões no outro (Lei 12.529, art. 88, com os valores da Portaria Interministerial 994/2012), comparados aqui com a receita líquida consolidada, que é aproximação do faturamento bruto do grupo. Os pisos são células editáveis porque há proposta de aumento em estudo. Os dispositivos foram conferidos em publicações jurídicas, não no texto oficial: confirme antes de levar a um documento.'],
  ['Impacto: referência de preço', 'Quartis dos múltiplos das listadas do setor aplicados aos números do alvo; a linha vai do 10º ao 90º percentil, para que um múltiplo fora da curva não esconda a faixa. P/L e P/VP somam a dívida líquida do alvo para chegar ao valor da firma. O desconto de porte e liquidez é uma célula sua: o terminal não sugere um número.'],
];

const LIMITES = [
  'Não há valor nem múltiplo de transações privadas: nem a CVM nem o CADE divulgam preço de operações em dados estruturados. Quando uma companhia aberta divulga o preço, ele está no fato relevante.',
  'O CADE só recebe operações acima dos pisos de faturamento da lei: aquisições pequenas não passam por lá e não aparecem em Operações.',
  'Juros e câmbio são os do Banco Central: valor do último dia e, nas séries, o do fim de cada mês. Não há curva de juros futuros, expectativas de mercado nem cotação de moeda durante o dia.',
  'A carteira de investidas dos FIPs não é pública em dados estruturados. O vínculo entre fundo e empresa aparece quando o fundo consta como sócio no cadastro da Receita ou como acionista no formulário de referência.',
  'Empresas fechadas não publicam demonstrações numa base única. O que há delas é cadastro (atividade, capital social, sócios, filiais), regime de tributação e financiamentos do BNDES; capital social não é medida de tamanho.',
  (b3) => 'Cotação em tempo real, livro de ofertas e negócio a negócio não existem aqui. As cotações do dia chegam com atraso de 15 minutos e dependem de uma planilha sua; sem ela, valem '
    + (b3 ? 'o fechamento oficial do último pregão da B3 que a base alcança, o de fim de mês da CVM para o papel sem negócio recente, e as digitadas.' : 'as de fim de mês da CVM e as digitadas.'),
  (b3) => (b3 ? 'Preço ajustado por proventos não entra: média de 90 dias, faixa de 52 semanas e gráficos usam o preço negociado em cada dia. Em companhia que paga muito dividendo isso puxa a média para cima em relação ao preço de hoje.'
    : 'Média de preço por período, giro médio e faixa de 52 semanas oficiais dependem dos fechamentos diários da B3, que esta versão da base não traz; preço ajustado por proventos não entra em nenhum caso.'),
  'O CPF de sócios pessoa física, já mascarado pela Receita, não é carregado; telefones e e-mails de contato do cadastro também não.',
];

/** Bloco das cotações do dia: o que são, o estado nesta sessão e o modelo da planilha. */
function liveBlock(idx, ctx) {
  const tickers = [];
  for (const e of idx.list) if (e.sit === 'A') for (const tk of e.tks) if (classOf(tk) !== 'BDR') tickers.push(tk);
  const state = h('dd', { style: { whiteSpace: 'normal' } });
  const paint = () => {
    const ph = L.state.phase, lv = S.live;
    state.textContent = ph === 'on' ? `Ligadas: ${F.int(lv.rows.size)} códigos com preço, último negócio ${F.dhm(lv.last)}${lv.delay ? `, atraso de ${lv.delay} minutos` : ''}.`
      : ph === 'unavailable' ? 'Indisponíveis nesta visualização: funcionam com o terminal aberto no claude.ai, na sua conta, com o conector Google Sheets.'
        : ph === 'starting' ? 'Lendo a planilha…' : ph === 'error' ? (L.state.error?.text || 'A última leitura falhou.') : 'Desligadas. Em uso, o fechamento de fim de mês da CVM.';
  };
  const off = L.subscribe(paint);
  paint();
  const copy = h('button', { class: 'btn', type: 'button', onclick: () => copyText(matrixToTSV(sheetTemplate(tickers)),
    `Modelo copiado: ${F.int(tickers.length)} códigos. Cole na célula A1 de uma aba chamada cotacoes.`) }, 'Copiar modelo da planilha');
  const open = h('button', { class: 'btn', type: 'button', onclick: () => ctx.quotes() }, 'Abrir painel de cotações');
  const dd = (text) => h('dd', { style: { whiteSpace: 'normal', lineHeight: 1.5 } }, text);
  const el = block({ title: 'Cotações do dia', actions: [open, copy],
    body: h('dl', { class: 'facts', style: { gridTemplateColumns: '170px minmax(0, 76ch)', rowGap: '10px' } },
      h('dt', null, 'Nesta sessão'), state,
      h('dt', null, 'De onde vêm'), dd('De uma planilha do Google na sua conta. As fórmulas GOOGLEFINANCE da planilha trazem, para cada código da B3, o último negócio, o fechamento anterior, o volume do dia e o médio e a faixa de 52 semanas. A página lê essa planilha pelo conector Google Sheets, com a sua autorização, a cada minuto enquanto está aberta. Os preços não são gravados nos arquivos do terminal nem enviados a outro lugar.'),
      h('dt', null, 'O que recalcula'), dd('Cotação, variação do dia, valor de mercado, valor da firma e todos os múltiplos, em Monitor, Screener, Comps, Compradores e na ficha de cada companhia. Onde a planilha não tem negócio recente, segue o fechamento da base'
        + (S.hasB3 ? ' (o da B3 ou, sem negócio recente, o de fim de mês da CVM)' : ' (fim de mês, CVM)') + ', e a nota de cada bloco diz qual foi usado. Cotação digitada continua valendo acima de todas.'),
      h('dt', null, 'Limites da fonte'), dd('O Google informa atraso de 15 minutos para a B3 e descreve os dados como informativos, não para negociação nem aconselhamento. Não é cotação em tempo real nem dado licenciado de mercado: para uso profissional com garantia de fonte, o caminho é um provedor licenciado (FactSet, por exemplo) ou os arquivos oficiais da B3. Cerca de um em cada dez códigos não tem cotação no Google, e a quantidade de ações que ele informa serve só de alerta, nunca de base: fica desatualizada depois de grupamentos e aumentos de capital.'),
      h('dt', null, 'Como montar a sua'), dd('Crie uma planilha no Google Planilhas, nomeie a aba como cotacoes, copie o modelo com o botão acima e cole na célula A1. Em instantes as colunas se preenchem. Depois abra o painel de cotações, cole o link da planilha e ligue. Para acompanhar outros códigos, acrescente-os na coluna A e ajuste o intervalo das fórmulas da linha 2.')) });
  el.id = 'fontes-cotacoes';
  el.cleanup = off;
  return el;
}

/* O que cada conferência verifica, em uma frase (a ordem e os nomes vêm de auditoria.json). */
const CONFERE = {
  acoes: 'Formulário de referência e composição do capital do último balanço dão a mesma quantidade? Se não, os dados explicam a diferença?',
  lpa: 'O lucro por ação do balanço, vezes as ações fora da tesouraria, reproduz o lucro dos controladores do período?',
  lucro: 'A demonstração do resultado informa a parte do lucro que cabe aos controladores, base do P/L e do retorno sobre o patrimônio?',
  ebitda: 'Há depreciação e amortização nas demonstrações para somar ao resultado operacional?',
  escala: 'O ativo do exercício anterior que cada entrega repete bate com o que a entrega anterior informou, sem diferença de mil vezes?',
  copias: 'A base da CVM traz alguma entrega com a demonstração repetida? Se as cópias divergem, há como saber qual valor vale?',
  formulario: 'A base traz alguma seção do formulário de referência gravada mais de uma vez? Os acionistas diretos somam até 100% do capital?',
  balanco: 'Ativo igual a passivo mais patrimônio líquido, e os grupos somam o total, em todas as entregas dos últimos seis anos?',
  resultado: 'Os subtotais da demonstração do resultado somam, do resultado bruto ao lucro líquido?',
  prazo: 'O trimestre mais recente foi entregue, e os últimos doze meses fecham com quatro trimestres seguidos?',
  cotacao: 'A cotação é do último fechamento e está na mesma base da quantidade de ações?',
};

/** Quadro das conferências automáticas: resumo por conferência nas listadas e a lista do que não está em ordem. */
async function qualityBlock(idx) {
  let a;
  try { a = await S.load('auditoria'); } catch { return null; }
  const items = Object.entries(a.itens);
  const tot = { ok: 0, nota: 0, atencao: 0 };
  for (const [, it] of items) for (const k of Object.keys(tot)) tot[k] += it.listadas[k] || 0;
  const n = (x) => (x ? F.int(x) : F.DASH);
  const resumo = h('table', { class: 't wrap aud' },
    h('thead', null, h('tr', null, h('th', { scope: 'col', style: { width: '190px' } }, 'Conferência'), h('th', { scope: 'col' }, 'O que confere'),
      ['Em ordem', 'Nota', 'Atenção'].map((x) => h('th', { class: 'num', scope: 'col', style: { width: '84px' } }, x)))),
    h('tbody', null, items.map(([id, it]) => h('tr', null,
      h('td', { class: 'k' }, it.rotulo), h('td', { class: 'x' }, CONFERE[id] || ''),
      h('td', { class: 'num calc' }, n(it.listadas.ok)), h('td', { class: 'num calc' }, n(it.listadas.nota)), h('td', { class: 'num calc' }, n(it.listadas.atencao)))),
    h('tr', { class: 'tot' }, h('td', { class: 'k', colspan: 2 }, `Total nas ${F.int(a.companhias.listadas)} companhias com ações negociadas`),
      h('td', { class: 'num calc' }, n(tot.ok)), h('td', { class: 'num calc' }, n(tot.nota)), h('td', { class: 'num calc' }, n(tot.atencao)))));

  // Lista do que não está em ordem (listadas; das demais, só os pontos de atenção).
  const col = Object.fromEntries(a.cols.map((c, i) => [c, i]));
  const rows = a.rows.map((r) => ({ e: idx.byCd.get(r[col.cd]), item: r[col.item], lv: r[col.nivel], texto: r[col.texto] })).filter((r) => r.e);
  const rank = (r) => (r.lv === 'atencao' ? 0 : 2) + (r.e.tks.length ? 0 : 1);   // atenção antes de nota; com ações negociadas antes das demais
  rows.forEach((r, i) => { r.i = i; });
  rows.sort((x, y) => rank(x) - rank(y) || x.i - y.i);
  const st = { lv: 'atencao', item: '' };
  const list = h('div');
  const count = h('span', { class: 'count' });
  const sel = h('select', { class: 'btn', 'aria-label': 'Conferência', onchange: () => { st.item = sel.value; draw(); } },
    h('option', { value: '' }, 'Todas as conferências'), items.map(([id, it]) => h('option', { value: id }, it.rotulo)));
  const draw = () => {
    const out = rows.filter((r) => (st.lv === 'tudo' || r.lv === st.lv) && (!st.item || r.item === st.item));
    count.textContent = F.plural(out.length, 'apontamento', 'apontamentos');
    set(list, out.length ? h('table', { class: 't wrap aud' },
      h('thead', null, h('tr', null, h('th', { scope: 'col', style: { width: '230px' } }, 'Companhia'), h('th', { scope: 'col', style: { width: '170px' } }, 'Conferência'),
        h('th', { scope: 'col', style: { width: '96px' } }, 'Situação'), h('th', { scope: 'col' }, 'O que o terminal verificou'))),
      h('tbody', null, out.map((r) => h('tr', null,
        h('td', { class: 'k' }, h('a', { href: `#empresa-${r.e.cd}-conferencias`, title: r.e.razao }, r.e.nome), r.e.tks[0] ? [' ', h('span', { class: 'tk' }, r.e.tks[0])] : null),
        h('td', null, a.itens[r.item]?.rotulo || r.item), h('td', { class: 's' }, nivel(r.lv)), h('td', { class: 'x' }, r.texto)))))
      : h('div', { class: 'empty' }, h('b', null, 'Nenhum apontamento com este filtro.'), 'Troque a situação ou a conferência acima.'));
  };
  draw();
  const esc = a.entregas, cp = a.copias;
  const el = block({ title: 'Qualidade dos números', unit: `${F.int(tot.ok + tot.nota + tot.atencao)} conferências nas companhias com ações negociadas`, flush: true, scrollX: true,
    body: [
      h('p', { class: 'about', style: { padding: '10px 12px 12px', maxWidth: '96ch' } },
        'A cada atualização da base o terminal confere os números de cada companhia contra as próprias entregas dela à CVM. ',
        `${NIVEL.ok[0].toUpperCase()}${NIVEL.ok.slice(1)}: a conferência fechou. Nota: há uma particularidade explicada, que não muda o número. Atenção: os dados não fecham e o número pede conferência na fonte antes de ir para um material. `,
        esc && esc.total ? `Das ${F.int(esc.total)} entregas de demonstrações lidas, ${F.int(esc.escala_corrigida)} declaravam a escala errada e foram corrigidas.` : '',
        cp && cp.entregas ? ` A base da CVM traz ${F.int(cp.entregas)} delas com alguma demonstração em cópias: cada conta entra uma vez, e das ${F.int(cp.contas)} contas em que as cópias divergem, `
          + `${F.int(cp.com_evidencia)} foram decididas com evidência e ${F.int(cp.sem_confirmacao)} ficam sinalizadas na companhia.` : ''),
      resumo,
      h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: '8px', alignItems: 'center', padding: '10px 12px', borderBottom: '1px solid var(--grid)' } },
        h('b', { style: { fontSize: '12px', marginRight: '4px' } }, 'O que não está em ordem'),
        segmented([['atencao', 'Atenção'], ['nota', 'Notas'], ['tudo', 'Tudo']], st.lv, (v) => { st.lv = v; draw(); }, 'Situação'), sel, h('span', { style: { flex: '1 1 auto' } }), count),
      list],
    foot: 'Fonte: cálculo do terminal sobre DFP, ITR e formulário de referência (CVM). A lista traz as companhias com ações negociadas e, das demais, só os pontos de atenção. A ficha de cada companhia tem a aba Conferências, com todas as verificações dela.' });
  el.id = 'fontes-qualidade';
  return el;
}

export async function mount(el, ctx, route) {
  const [meta, idx] = await Promise.all([S.meta(), S.companies()]);
  const c = meta.contagens, cob = meta.cobertura;
  const live = liveBlock(idx, ctx);
  const quality = c.auditoria != null ? await qualityBlock(idx) : null;
  const scroll = h('div', { class: 'scroll' });
  const jump = (r) => {
    const target = r?.sub === 'cotacoes' ? live : r?.sub === 'qualidade' ? quality : null;
    if (target) requestAnimationFrame(() => target.scrollIntoView({ block: 'start' }));
  };
  const fontes = h('table', { class: 't wrap' },
    h('thead', null, h('tr', null, h('th', { style: { width: '230px' } }, 'Fonte'), h('th', null, 'O que alimenta'), h('th', { style: { width: '120px' } }, 'Endereço'))),
    h('tbody', null, meta.fontes.map((f) => { const url = S.https(f.url); return h('tr', null,
      h('td', null, h('b', null, f.nome)), h('td', { style: { whiteSpace: 'normal', lineHeight: 1.4, padding: '6px 8px' } }, f.uso),
      h('td', null, url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, new URL(url).hostname) : '')); })));

  set(el,
    h('header', { class: 'vh' }, h('h1', null, 'Fontes e método'),
      h('span', { class: 'meta' }, `Base gerada em ${F.date(meta.gerado_em.slice(0, 10))}. Tudo vem de fontes públicas oficiais; nenhum número é estimado pelo terminal sem estar marcado como cálculo.`)),
    set(scroll,
      h('div', { class: 'cells c2' },
        block({ title: 'De onde vêm os dados', flush: true, body: fontes }),
        block({ title: 'Cobertura desta versão', body: facts([
          ['Companhias abertas', `${F.int(c.empresas)}, ${F.int(c.cotadas)} com valor de mercado`],
          ['Demonstrações', `${F.year(cob.primeiro_exercicio)} a ${F.quarter(cob.ultimo_trimestre)}`],
          ['Cotações', `fechamento de ${F.date(cob.cotacao)}${cob.cotacao_b3 ? ' (B3)' : ' (fim de mês, CVM)'}; as do dia vêm da sua planilha`],
          ['Fundos detentores', `carteiras de ${F.date(cob.detentores)}`],
          ['Documentos da CVM', `${F.int(c.eventos)} até ${F.date(cob.ultimo_evento)}`],
          ['Participações relevantes', F.int(c.participacoes)],
          ['Atos de concentração', c.deals ? `${F.int(c.deals)}${cob.cade ? ` até ${F.date(cob.cade)}` : ''}` : null],
          ['Fundos de participações', `${F.int(c.fips)} de ${F.int(c.gestoras)} gestoras`],
          ['Ofertas públicas', F.int(c.ofertas)],
          ['Empresas fechadas', c.privadas ? `${F.int(c.privadas)}${cob.rfb ? `, cadastro de ${F.mon(`${cob.rfb}-01`)}` : ''}` : null],
          ['Financiamentos do BNDES', c.bndes ? `${F.int(c.bndes)}${cob.bndes ? ` até ${F.date(cob.bndes)}` : ''}` : null],
          ['Séries macroeconômicas', c.macro ? `${F.int(c.macro)}${cob.cambio ? `, câmbio de ${F.date(cob.cambio)}` : ''}` : null],
        ]) })),
      quality,
      live,
      block({ title: 'Como os números são calculados', body: h('dl', { class: 'facts', style: { gridTemplateColumns: '170px minmax(0, 76ch)', rowGap: '10px' } },
        METODO.map(([k, v]) => [h('dt', null, k), h('dd', { style: { whiteSpace: 'normal', lineHeight: 1.5 } }, typeof v === 'function' ? v(S.hasB3) : v)])) }),
      h('div', { class: 'cells c11' },
        block({ title: 'O que o terminal não tem', body: h('ul', { class: 'prose', style: { paddingLeft: '18px', margin: 0 } }, LIMITES.map((t) => h('li', { style: { marginBottom: '8px' } }, typeof t === 'function' ? t(S.hasB3) : t))) }),
        block({ title: 'Convenções da planilha', body: h('dl', { class: 'facts', style: { gridTemplateColumns: '130px minmax(0, 1fr)', rowGap: '8px' } },
          h('dt', null, h('span', { class: 'rep' }, 'Azul')), h('dd', { style: { whiteSpace: 'normal' } }, 'Dado reportado pela fonte, sem transformação.'),
          h('dt', null, h('span', { class: 'calc' }, 'Preto')), h('dd', { style: { whiteSpace: 'normal' } }, 'Cálculo do terminal a partir de dados reportados.'),
          h('dt', null, h('a', { href: '#fontes' }, 'Verde')), h('dd', { style: { whiteSpace: 'normal' } }, 'Vínculo: leva a outra página ou ao documento original.'),
          h('dt', null, h('span', { class: 'neg' }, '(Vermelho)')), h('dd', { style: { whiteSpace: 'normal' } }, 'Valor negativo, entre parênteses.'),
          h('dt', null, h('span', { class: 'cellin', style: { display: 'inline-block', padding: '1px 8px', width: 'auto' } }, 'Amarelo')), h('dd', { style: { whiteSpace: 'normal' } }, 'Célula de entrada: você digita e o que depende dela recalcula.'),
          h('dt', null, 'n.s.'), h('dd', { style: { whiteSpace: 'normal' } }, 'Não significativo: múltiplo negativo ou acima de 1.000x.'),
          h('dt', null, F.DASH), h('dd', { style: { whiteSpace: 'normal' } }, 'Dado não disponível na fonte.')) }))));
  jump(route);
  return { onRoute: jump, destroy() { live.cleanup(); } };
}
