// Macro: o pano de fundo de qualquer tese setorial. Juros, câmbio, crédito e investimento direto vêm do
// Banco Central; inflação, PIB, atividade e emprego, do IBGE.
import { h, set, segmented, vizBlock, miniTable, empty } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as CH from '../charts.js';
import { exportButtons } from '../caps.js';

const MES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];
const mon = (p) => `${MES[+p.slice(5, 7) - 1]}/${p.slice(2, 4)}`;
const tri = (p) => `${Math.ceil(+p.slice(5, 7) / 3)}T${p.slice(2, 4)}`;
const label = (sr, p) => (sr.freq === 'T' ? tri(p) : mon(p));
const p1 = (v) => (F.ok(v) ? F.num(v, 1) + '%' : F.DASH);
const p2 = (v) => (F.ok(v) ? F.num(v, 2) + '%' : F.DASH);
const fx = (v) => (F.ok(v) ? `R$ ${F.num(v, 4)}` : F.DASH); // a PTAX é divulgada com quatro casas
const usdBi = (v) => (F.ok(v) ? `US$ ${F.num(v, 1)} bi` : F.DASH);

export async function mount(el) {
  if (!(await S.has('macro'))) {
    set(el, h('header', { class: 'vh' }, h('h1', null, 'Macro')),
      empty('As séries macroeconômicas ainda não foram carregadas.', 'Rode o pipeline com a fonte macro (IBGE e Banco Central) para preencher esta página.'));
    return {};
  }
  const m = await S.macro();
  const get = (id) => m.byId.get(id);
  const bcb = m.series.some((sr) => sr.fonte === 'Banco Central');
  const st = { anos: 10 };
  const body = h('div', { class: 'scroll' });
  const last = (id) => { const sr = get(id); const p = sr?.pontos.at(-1); return p ? { v: p[1], em: label(sr, p[0]) } : null; };
  const hoje = (id) => m.correntes.find((c) => c.id === id);

  // Com o Banco Central: dez indicadores, mercado na linha de cima, economia e crédito na de baixo.
  // Sem ele, os oito de antes (Selic e CDI da BrasilAPI e as séries do IBGE).
  function kpis() {
    const out = [];
    const add = (l, v, d, tone = 'rep') => out.push(h('div', { class: 'kpi' }, h('div', { class: 'l' }, l),
      h('div', { class: String(v).startsWith('(') ? 'v neg' : `v ${tone}` }, v), h('div', { class: 'd' }, d)));
    const serie = (id, l, fmt, det) => { const x = last(id); if (x) add(l, fmt(x.v), det(x.em)); };
    const selic = hoje('selic'), cdi = hoje('cdi'), dolar = hoje('dolar'), euro = hoje('euro');
    if (selic) add('Selic', p2(selic.valor), `${bcb ? 'meta ' : ''}ao ano, em ${F.date(selic.em)}`);
    if (cdi) add('CDI', p2(cdi.valor), `ao ano, em ${F.date(cdi.em)}`);
    if (dolar) add('Dólar', fx(dolar.valor), `PTAX de venda, em ${F.date(dolar.em)}`);
    if (euro) add('Euro', fx(euro.valor), `PTAX de venda, em ${F.date(euro.em)}`);
    const idp = last('idp_12m'), share = last('idp_pib');
    if (idp) add('Investimento direto em 12 meses', usdBi(idp.v / 1000), `${share && share.em === idp.em ? `${p1(share.v)} do PIB, ` : ''}até ${idp.em}`, 'calc');
    serie('ipca_12m', 'IPCA em 12 meses', p2, (em) => em);
    serie('pib_4t', 'PIB em quatro trimestres', p1, (em) => em);
    serie('desemprego', 'Desocupação', p1, (em) => `trimestre até ${em}`);
    if (bcb) {
      serie('juros_pj', 'Juros do crédito a empresas', p1, (em) => `taxa média ao ano, ${em}`);
      serie('inad_pj', 'Inadimplência de empresas', p2, (em) => `atraso acima de 90 dias, ${em}`);
    } else {
      serie('industria_12m', 'Indústria em 12 meses', p1, (em) => em);
      serie('varejo_12m', 'Varejo em 12 meses', p1, (em) => em);
      serie('servicos_12m', 'Serviços em 12 meses', p1, (em) => em);
    }
    return h('div', { class: out.length === 10 ? 'kpis k5' : 'kpis' }, out);
  }

  // Alinha várias séries da mesma frequência num eixo de períodos comum, cortado na janela escolhida.
  function frame(ids, scale = 1) {
    const srs = ids.map(get).filter(Boolean);
    if (!srs.length) return null;
    const periods = [...new Set(srs.flatMap((sr) => sr.pontos.map((p) => p[0])))].sort();
    const from = st.anos ? `${+periods.at(-1).slice(0, 4) - st.anos}-${periods.at(-1).slice(5, 7)}` : '';
    const keep = periods.filter((p) => p > from);
    const maps = srs.map((sr) => new Map(sr.pontos));
    return { srs, periods: keep, labels: keep.map((p) => label(srs[0], p)),
      values: maps.map((mp) => keep.map((p) => (mp.has(p) ? mp.get(p) * scale : null))) };
  }

  // opt: unit (texto ao lado do título), scale (multiplica os valores), axis (formato do eixo).
  function chart(title, ids, names, foot, fmt = p1, opt = {}) {
    const fr = frame(ids, opt.scale);
    if (!fr) return null;
    const series = fr.srs.map((sr, i) => ({ name: names[i], values: fr.values[i] }));
    const matrix = () => [['Período', ...names], ...fr.periods.map((p, i) => [fr.labels[i], ...fr.values.map((v) => v[i])])];
    const blk = vizBlock({
      title, unit: opt.unit || fr.srs[0].unidade, foot,
      chart: () => CH.lines({ labels: fr.labels, series, height: 210, zero: false, fmt: opt.axis || ((v) => F.num(v, 1)), tipFmt: fmt, label: title }),
      table: () => miniTable(['Período', ...names], fr.periods.map((p, i) => [fr.labels[i], ...fr.values.map((v) => fmt(v[i]))]).reverse()),
    });
    blk.matrix = matrix;
    return blk;
  }

  function nominal() {
    const sr = get('pib_valor');
    if (!sr) return null;
    const byYear = new Map();
    for (const [p, v] of sr.pontos) { const y = p.slice(0, 4); const o = byYear.get(y) || { v: 0, n: 0 }; o.v += v; o.n++; byYear.set(y, o); }
    const rows = [...byYear.entries()].filter(([, o]) => o.n === 4).map(([y, o]) => [y, o.v * 1e6]);
    const cut = st.anos ? rows.slice(-st.anos) : rows;
    return vizBlock({
      title: 'PIB a preços correntes', unit: 'R$, anos completos', foot: 'Fonte: IBGE, Contas Nacionais Trimestrais (soma dos quatro trimestres).',
      chart: () => CH.columns({ labels: cut.map((r) => r[0]), series: [{ name: 'PIB', values: cut.map((r) => r[1]) }], height: 210, fmt: (v) => F.brl(v, false), label: 'PIB a preços correntes por ano' }),
      table: () => miniTable(['Ano', 'PIB'], cut.map((r) => [r[0], F.brl(r[1])]).reverse()),
    });
  }

  let blocks = [];
  function draw() {
    blocks = [
      chart('Juros', ['selic', 'juros_pj'], ['Selic (meta)', 'Crédito a empresas (taxa média)'],
        'Fonte: Banco Central (SGS 432 e 20715). Selic: meta em vigor no fim de cada mês. Crédito a empresas: taxa média das concessões do mês, com recursos livres e direcionados.', p2, { unit: '% ao ano' }),
      chart('Câmbio', ['dolar', 'euro'], ['Dólar', 'Euro'],
        'Fonte: Banco Central (SGS 1 e 21619). PTAX de venda do último dia útil de cada mês.', fx, { unit: 'R$', axis: (v) => F.num(v, 2) }),
      chart('Inflação', ['ipca_12m'], ['IPCA em 12 meses'], 'Fonte: IBGE, IPCA.', p2),
      chart('Inadimplência do crédito', ['inad_pj', 'inad_pf'], ['Empresas', 'Famílias'],
        'Fonte: Banco Central (SGS 21083 e 21084). Parcela da carteira com atraso acima de 90 dias.', p2),
      chart('Investimento direto no país', ['idp_12m'], ['Soma de 12 meses'],
        'Fonte: Banco Central (SGS 22885), balanço de pagamentos. Soma de 12 meses calculada a partir do fluxo líquido mensal.', usdBi,
        { unit: 'US$ bilhões, soma de 12 meses', scale: 1 / 1000, axis: (v) => F.num(v, 0) }),
      nominal(),
      chart('PIB', ['pib_aa', 'pib_4t'], ['Contra o mesmo trimestre do ano anterior', 'Acumulado em quatro trimestres'], 'Fonte: IBGE, Contas Nacionais Trimestrais.'),
      chart('PIB por setor', ['pib_agro', 'pib_industria', 'pib_servicos'], ['Agropecuária', 'Indústria', 'Serviços'], 'Fonte: IBGE. Variação contra o mesmo trimestre do ano anterior.'),
      chart('Atividade mensal', ['industria_12m', 'varejo_12m', 'servicos_12m'], ['Produção industrial', 'Vendas do varejo', 'Volume de serviços'], 'Fonte: IBGE (PIM, PMC e PMS). Variação acumulada em 12 meses.'),
      chart('Desocupação', ['desemprego'], ['Taxa de desocupação'], 'Fonte: IBGE, PNAD Contínua, trimestre móvel.'),
    ].filter(Boolean);
    const pairs = [];
    for (let i = 0; i < blocks.length; i += 2) pairs.push(h('div', { class: 'cells c11' }, blocks[i], blocks[i + 1] || h('div')));
    set(body, kpis(), pairs,
      h('p', { class: 'note', style: { margin: '10px 14px 16px' } }, bcb
        ? 'Selic é a meta definida pelo Copom; CDI, a taxa do dia anualizada; dólar e euro, a PTAX de venda. Nos gráficos, juros e câmbio entram pelo valor do fim de cada mês.'
        : 'Selic e CDI são as taxas vigentes informadas pela BrasilAPI. As séries de juros, câmbio e crédito do Banco Central não foram carregadas nesta base.'));
  }

  const exportAll = () => {
    const ids = m.series.map((x) => x.id);
    const periods = [...new Set(m.series.flatMap((sr) => sr.pontos.map((p) => p[0])))].sort().reverse();
    const maps = m.series.map((sr) => new Map(sr.pontos));
    return { name: 'Macro', matrix: [['Período', ...m.series.map((x) => `${x.nome} (${x.unidade})`)], ...periods.map((p) => [p, ...maps.map((mp) => mp.get(p) ?? null)])],
      kinds: ['text', ...ids.map(() => 'num')],
      notes: [bcb ? 'Fonte: IBGE (SIDRA) e Banco Central (SGS). Período no formato ano-mês; trimestres aparecem no mês em que terminam; juros e câmbio, pelo valor do fim do mês.'
        : 'Fonte: IBGE (SIDRA). Período no formato ano-mês; trimestres aparecem no mês em que terminam.'] };
  };

  const ult = m.series.map((sr) => sr.pontos.at(-1)?.[0]).filter(Boolean).sort().at(-1);
  set(el,
    h('header', { class: 'vh' }, h('h1', null, 'Macro'),
      h('span', { class: 'meta' }, `${m.series.length} séries do IBGE${bcb ? ' e do Banco Central' : ''}, a mais recente de ${mon(ult)}.`),
      h('div', { class: 'act' }, segmented([[5, '5 anos'], [10, '10 anos'], [0, 'Tudo']], st.anos, (v) => { st.anos = v; draw(); }, 'Janela'), exportButtons(exportAll))),
    body);
  draw();
  return { refresh() { draw(); } };
}
