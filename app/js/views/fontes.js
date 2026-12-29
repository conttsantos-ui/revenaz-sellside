// Fontes e método: de onde vem cada número, como é calculado e o que o terminal não cobre.
import { h, set, block, facts, copyText, matrixToTSV } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as L from '../live.js';
import { classOf, sheetTemplate } from '../valor.js';

const METODO = [
  ['Demonstrações', 'DFP (anual) e ITR (trimestral) da CVM desde 2010, consolidado quando existe. O quarto trimestre é o exercício menos os nove meses; os últimos doze meses somam os quatro trimestres mais recentes e, na falta deles, valem os do último exercício.'],
  ['EBITDA', 'Resultado antes do resultado financeiro e dos tributos (conta 3.05) mais depreciação e amortização (demonstração do valor adicionado, linha 7.04.01; na falta, o fluxo de caixa). Sem ajustes por itens não recorrentes: confira nas notas da companhia antes de usar num múltiplo.'],
  ['Dívida líquida', 'Empréstimos e financiamentos de curto e longo prazo (2.01.04 e 2.02.01) menos caixa e aplicações financeiras. Arrendamentos só entram quando a companhia os apresenta dentro dessas contas.'],
  ['Cotação', 'Três origens, nesta ordem de precedência: a que você digita numa célula amarela; o último negócio do dia, quando as cotações do dia estão ligadas (ver o bloco Cotações do dia, acima); e o fechamento de fim de mês implícito nas carteiras que os fundos entregam à CVM, que é a mediana do valor de mercado dividido pela quantidade entre pelo menos três fundos que concordam em 1%. A série mensal do gráfico é sempre a da CVM e não é ajustada por proventos nem desdobramentos.'],
  ['Valor de mercado', 'Cotação vezes ações de cada classe, sem as em tesouraria, com as quantidades do formulário de referência. A página refaz a conta a cada cotação nova, com a mesma regra do pipeline. Em companhias negociadas só por units o valor é aproximado e vem marcado.'],
  ['Valor da firma', 'Valor de mercado mais dívida líquida mais participação de não controladores. Não se calcula para bancos e seguradoras.'],
  ['Múltiplos', 'EV/Receita, EV/EBITDA e EV/EBIT sobre os últimos doze meses; P/L sobre o lucro atribuído aos controladores; P/VP sobre o patrimônio dos controladores. Negativos aparecem como "n.s." e ficam fora de medianas e quartis.'],
  ['Temas dos anúncios', 'Aquisição, alienação, fusão, controle, OPA e os demais temas vêm de regras de texto aplicadas ao assunto do documento. Servem para filtrar; o documento original está a um clique.'],
  ['Setores', 'Companhias abertas seguem o setor de atividade do cadastro da CVM, com nomes abreviados. Empresas fechadas seguem a CNAE principal da Receita.'],
  ['Fundos detentores', 'Posições em ações declaradas pelos fundos brasileiros nas carteiras mensais. A CVM libera cada carteira com defasagem, e fundos estrangeiros não aparecem.'],
  ['Atos de concentração', 'Uma linha por processo no CADE desde 2015. Compradora, alvo e grupo econômico são os do registro público do processo, quando ele aponta; os casos mais recentes vêm do edital e só ganham esses campos quando o CADE atualiza os dados abertos. Casos de 2015 sem decisão nas fontes aparecem como "Sem informação".'],
  ['Vínculo entre bases', 'Uma requerente do CADE é ligada a uma companhia aberta ou a uma empresa fechada só quando a razão social coincide por inteiro (sem acentos, pontuação e forma societária) e aponta para um único CNPJ, ou para um homônimo muito maior que os demais. Não há casamento aproximado: empresas que mudaram de nome, estrangeiras e homônimas ficam sem vínculo.'],
  ['Empresas fechadas', 'Sociedades com matriz ativa no cadastro da Receita e algum sinal de porte: lucro real com capital de R$ 1 milhão ou mais, capital de R$ 30 milhões ou mais (R$ 5 milhões em S.A.), dez filiais, fundo no quadro societário, contrato com o BNDES, registro na CVM ou participação em ato de concentração. Capital declarado acima de R$ 1 bilhão só é aceito com outra evidência de porte, porque o cadastro tem erros grosseiros.'],
  ['Controle das fechadas', 'Lido do quadro societário: fundo de investimento, estatal, sócio no exterior, outra pessoa jurídica ou pessoas físicas. Sociedades anônimas listam diretores e conselheiros, não acionistas, e por isso aparecem como "acionistas fora do cadastro".'],
  ['Juros e câmbio', 'Séries do Banco Central. As diárias (meta da Selic, CDI, dólar e euro pela PTAX de venda) entram nos gráficos pelo valor do último dia de cada mês; os indicadores do topo da aba Macro mostram o último dia disponível. O investimento direto em 12 meses é a soma dos fluxos mensais, calculada pelo terminal.'],
  ['Fôlego de compradores', 'Na aba Compradores, quanto de dívida líquida ainda cabe até 3x o EBITDA dos últimos doze meses. É uma régua única para ordenar a lista, não o limite de crédito de cada companhia.'],
];

const LIMITES = [
  'Não há valor nem múltiplo de transações privadas: nem a CVM nem o CADE divulgam preço de operações em dados estruturados. Quando uma companhia aberta divulga o preço, ele está no fato relevante.',
  'O CADE só recebe operações acima dos pisos de faturamento da lei: aquisições pequenas não passam por lá e não aparecem em Operações.',
  'Juros e câmbio são os do Banco Central: valor do último dia e, nas séries, o do fim de cada mês. Não há curva de juros futuros, expectativas de mercado nem cotação de moeda durante o dia.',
  'A carteira de investidas dos FIPs não é pública em dados estruturados. O vínculo entre fundo e empresa aparece quando o fundo consta como sócio no cadastro da Receita ou como acionista no formulário de referência.',
  'Empresas fechadas não publicam demonstrações numa base única. O que há delas é cadastro (atividade, capital social, sócios, filiais), regime de tributação e financiamentos do BNDES; capital social não é medida de tamanho.',
  'Cotação em tempo real, livro de ofertas e negócio a negócio não existem aqui. As cotações do dia chegam com atraso de 15 minutos e dependem de uma planilha sua; sem ela, valem as de fim de mês da CVM e as digitadas.',
  'Média de preço por período (30, 60, 90 pregões) e preço ajustado por proventos ainda não entram: a função do Google não entrega histórico à página.',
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
      h('dt', null, 'O que recalcula'), dd('Cotação, variação do dia, valor de mercado, valor da firma e todos os múltiplos, em Monitor, Screener, Comps, Compradores e na ficha de cada companhia. Onde a planilha não tem negócio recente, segue o fechamento de fim de mês da CVM, e a nota de cada bloco diz qual foi usado. Cotação digitada continua valendo acima de todas.'),
      h('dt', null, 'Limites da fonte'), dd('O Google informa atraso de 15 minutos para a B3 e descreve os dados como informativos, não para negociação nem aconselhamento. Não é cotação em tempo real nem dado licenciado de mercado: para uso profissional com garantia de fonte, o caminho é um provedor licenciado (FactSet, por exemplo) ou os arquivos oficiais da B3. Cerca de um em cada dez códigos não tem cotação no Google, e a quantidade de ações que ele informa serve só de alerta, nunca de base: fica desatualizada depois de grupamentos e aumentos de capital.'),
      h('dt', null, 'Como montar a sua'), dd('Crie uma planilha no Google Planilhas, nomeie a aba como cotacoes, copie o modelo com o botão acima e cole na célula A1. Em instantes as colunas se preenchem. Depois abra o painel de cotações, cole o link da planilha e ligue. Para acompanhar outros códigos, acrescente-os na coluna A e ajuste o intervalo das fórmulas da linha 2.')) });
  el.id = 'fontes-cotacoes';
  el.cleanup = off;
  return el;
}

export async function mount(el, ctx, route) {
  const [meta, idx] = await Promise.all([S.meta(), S.companies()]);
  const c = meta.contagens, cob = meta.cobertura;
  const live = liveBlock(idx, ctx);
  const scroll = h('div', { class: 'scroll' });
  const jump = (r) => { if (r?.sub === 'cotacoes') requestAnimationFrame(() => live.scrollIntoView({ block: 'start' })); };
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
          ['Cotações', `fechamento de ${F.date(cob.cotacao)}; as do dia vêm da sua planilha`],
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
      live,
      block({ title: 'Como os números são calculados', body: h('dl', { class: 'facts', style: { gridTemplateColumns: '170px minmax(0, 76ch)', rowGap: '10px' } },
        METODO.map(([k, v]) => [h('dt', null, k), h('dd', { style: { whiteSpace: 'normal', lineHeight: 1.5 } }, v)])) }),
      h('div', { class: 'cells c11' },
        block({ title: 'O que o terminal não tem', body: h('ul', { class: 'prose', style: { paddingLeft: '18px', margin: 0 } }, LIMITES.map((t) => h('li', { style: { marginBottom: '8px' } }, t))) }),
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
