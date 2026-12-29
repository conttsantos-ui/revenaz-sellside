// Investidores: fundos de participações (private equity, venture capital e infraestrutura) e as casas que os gerem.
import { h, set, C, Table, multiFilter, rangeFilter, toggle, vizBlock, miniTable, block, drawer, facts, debounce, note } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as G from '../charts.js';
import { exportButtons } from '../caps.js';

const SUBS = [['gestoras', 'Gestoras'], ['fundos', 'Fundos'], ['mercado', 'Mercado']];
const TIPOS = ['Multiestratégia', 'Infraestrutura', 'Empresas Emergentes', 'Capital Semente', 'PD&I', 'Outros'];
export const COTISTAS = [['pct_prev', 'Previdência'], ['pct_fundos', 'Outros fundos'], ['pct_fin', 'Instituições financeiras'], ['pct_pj', 'Empresas'], ['pct_pf', 'Pessoas físicas'], ['pct_ext', 'Não residentes']];
/** Data de informe mais frequente de um conjunto de fundos. */
export function baseDate(funds) {
  const n = new Map();
  for (const f of funds) if (f.dt) n.set(f.dt, (n.get(f.dt) || 0) + 1);
  return [...n.entries()].sort((a, b) => b[1] - a[1] || (a[0] < b[0] ? 1 : -1))[0]?.[0] || '';
}
const called = (r) => (F.ok(r.integ) && F.ok(r.comp) && r.comp > 0 ? Math.min(r.integ / r.comp, 9.99) : null);

/** Ficha de um fundo numa gaveta lateral (usada também na página da gestora). */
export function fundDrawer(host, f, gestora) {
  const parts = COTISTAS.map(([k, name]) => ({ name, value: f[k] })).filter((p) => p.value > 0);
  return drawer(host, {
    title: F.title(f.nome), sub: `CNPJ ${F.cnpj(f.cnpj)}`,
    body: h('div', { class: 'pad' },
      facts([
        ['Tipo', f.tipo], ['Situação', f.ativo ? 'Em funcionamento' : 'Encerrado ou sem informe recente'],
        ['Gestor', gestora ? h('a', { href: `#gestora-${gestora.slug}` }, F.title(f.gestor)) : F.title(f.gestor)],
        ['Administrador', F.title(f.admin)], ['Desde', f.desde], ['Informe de', F.date(f.dt)],
        ['Patrimônio líquido', F.brl(f.pl)],
        ['Capital comprometido', F.brl(f.comp)], ['Capital integralizado', F.brl(f.integ)], ['Capital a chamar', F.brl(f.chamar)],
        ['Cotistas', F.int(f.cotistas)],
      ]),
      f.suspeito ? note('O informe traz patrimônio ou capital comprometido fora do plausível (provável erro de digitação). O fundo fica fora dos totais; confira no documento original.') : null,
      parts.length ? h('div', { style: { marginTop: '16px' } }, h('h3', { style: { margin: '0 0 8px', fontSize: '12px' } }, 'Quem são os cotistas'),
        G.segbar({ parts, fmt: (v) => F.pct(v / 100, 0), label: 'Composição dos cotistas' })) : null,
      h('p', { class: 'small faint', style: { marginTop: '16px' } }, 'Fonte: CVM, informe trimestral e quadrimestral dos FIPs. A carteira de investidas não é divulgada em dados estruturados.')),
  });
}

export async function mount(el, ctx, route) {
  const [db, meta, hasBndes] = await Promise.all([S.funds(), S.meta(), S.has('bndes')]);
  const bn = hasBndes ? await S.bndes() : null;
  const subs = bn ? [...SUBS, ['bndespar', 'BNDESPAR']] : SUBS;
  const st = { sub: 'gestoras', q: '', tipos: new Set(), pl: {}, chamar: {}, ativos: true };
  const subtabs = h('div', { class: 'subtabs', role: 'tablist', 'aria-label': 'Visões de investidores' });
  const tools = h('div', { class: 'vtools' });
  const body = h('div', { style: { flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column', position: 'relative' } });
  const countEl = h('span', { class: 'count' });
  const foot = h('div', { class: 'blk-f', style: { borderTop: '1px solid var(--grid)' } });
  let table = null;
  // Data-base: a do informe mais comum (um ou outro fundo entrega com data adiantada ou atrasada).
  const base = baseDate(db.fips.filter((f) => f.ativo));

  const COLS = {
    gestoras: [
      C.text('nome', 'Gestora', (g) => F.title(g.nome), { width: 320, cell: (g) => h('a', { href: `#gestora-${g.slug}`, title: g.nome }, F.title(g.nome)) }),
      C.text('tipo', 'Tipo predominante', (g) => g.tipo, { width: 150 }),
      C.int('fundos', 'Fundos ativos', (g) => g.fundos, { rep: true, width: 92 }),
      C.int('fundos_hist', 'Já geridos', (g) => g.fundos_hist, { rep: true, width: 84 }),
      C.brl('pl', 'Patrimônio', (g) => g.pl, { rep: true, width: 104 }),
      C.brl('comp', 'Comprometido', (g) => g.comp, { rep: true, width: 108 }),
      C.brl('integ', 'Integralizado', (g) => g.integ, { rep: true, width: 104 }),
      C.brl('chamar', 'A chamar', (g) => g.chamar, { rep: true, width: 96, title: 'Capital comprometido ainda não integralizado' }),
      C.pct('cham', '% chamado', called, { width: 82, dec: 0 }),
      C.int('desde', 'Desde', (g) => g.desde, { width: 64, text: (g) => g.desde ?? F.DASH }),
    ],
    fundos: [
      C.text('nome', 'Fundo', (f) => F.title(f.nome), { width: 380, cell: (f) => [h('a', { href: '#investidores-fundos', title: f.nome, onclick: (ev) => { ev.preventDefault(); fundDrawer(body, f, db.gById.get(f.gid)); } }, F.title(f.nome)),
        f.suspeito ? h('span', { class: 'chip warn', style: { marginLeft: '6px' }, title: 'Valor fora do plausível no informe; fora dos totais' }, 'conferir') : null] }),
      C.text('tipo', 'Tipo', (f) => f.tipo, { width: 130 }),
      C.text('gestor', 'Gestor', (f) => F.title(f.gestor), { width: 250, cell: (f) => { const g = db.gById.get(f.gid); return g ? h('a', { href: `#gestora-${g.slug}`, title: f.gestor }, F.title(f.gestor)) : F.title(f.gestor); } }),
      C.brl('pl', 'Patrimônio', (f) => f.pl, { rep: true, width: 100 }),
      C.brl('comp', 'Comprometido', (f) => f.comp, { rep: true, width: 108 }),
      C.brl('integ', 'Integralizado', (f) => f.integ, { rep: true, width: 104 }),
      C.brl('chamar', 'A chamar', (f) => f.chamar, { rep: true, width: 92 }),
      C.pct('cham', '% chamado', called, { width: 82, dec: 0 }),
      C.int('cotistas', 'Cotistas', (f) => f.cotistas, { rep: true, width: 72 }),
      C.int('desde', 'Desde', (f) => f.desde, { width: 60, text: (f) => f.desde ?? F.DASH }),
      C.date('dt', 'Informe', (f) => f.dt, { width: 84 }),
      C.text('admin', 'Administrador', (f) => F.title(f.admin), { width: 240 }),
    ],
  };

  function apply() {
    const q = F.norm(st.q).trim();
    const inRange = (v, r) => (r.min == null || (F.ok(v) && v / 1e6 >= r.min)) && (r.max == null || (F.ok(v) && v / 1e6 <= r.max));
    let rows;
    if (st.sub === 'gestoras') {
      rows = db.gestoras.filter((g) => (!st.ativos || g.fundos > 0) && (!st.tipos.size || st.tipos.has(g.tipo)) && inRange(g.pl, st.pl) && inRange(g.chamar, st.chamar) && (!q || g.k.includes(q)));
      countEl.textContent = F.plural(rows.length, 'gestora', 'gestoras');
    } else {
      rows = db.fips.filter((f) => (!st.ativos || f.ativo) && (!st.tipos.size || st.tipos.has(f.tipo)) && inRange(f.pl, st.pl) && inRange(f.chamar, st.chamar)
        && (!q || f.k.includes(q) || F.norm(f.gestor).includes(q) || F.digits(f.cnpj).startsWith(F.digits(q) || '#')));
      countEl.textContent = F.plural(rows.length, 'fundo', 'fundos');
    }
    table.setRows(rows);
  }
  const applyLater = debounce(apply, 140);

  function market() {
    const years = [...new Set(db.historico.map((r) => r.ano))].sort();
    const cell = (ano, tipo, key) => db.historico.find((r) => r.ano === ano && r.tipo === tipo)?.[key] ?? 0;
    const total = (ano, key) => F.sum(db.historico.filter((r) => r.ano === ano).map((r) => r[key]));
    const labels = years.map(String);
    const byType = (key) => TIPOS.map((t) => ({ name: t, values: years.map((y) => cell(y, t, key)) }));
    const tbl = (key, fmt) => () => miniTable(['Ano', ...TIPOS, 'Total'], years.map((y) => [String(y), ...TIPOS.map((t) => fmt(cell(y, t, key))), fmt(total(y, key))]).reverse());
    const top = (key) => db.gestoras.filter((g) => g[key] > 0).sort((a, b) => b[key] - a[key]).slice(0, 15)
      .map((g) => ({ label: F.title(g.nome), value: g[key], sub: F.plural(g.fundos, 'fundo', 'fundos'), href: `#gestora-${g.slug}` }));
    const ativos = db.fips.filter((f) => f.ativo && !f.suspeito);
    const kpi = (l, v, d) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, l), h('div', { class: 'v' }, v), d ? h('div', { class: 'd' }, d) : null);
    const comp = F.sum(ativos.map((f) => f.comp)), integ = F.sum(ativos.map((f) => f.integ)), chamar = F.sum(ativos.map((f) => f.chamar));
    return h('div', { class: 'scroll' },
      h('div', { class: 'kpis' },
        kpi('Fundos em funcionamento', F.int(ativos.length), `${F.int(db.gestoras.filter((g) => g.fundos > 0).length)} gestoras`),
        kpi('Patrimônio líquido', F.brl(F.sum(ativos.map((f) => f.pl))), `informes até ${F.date(base)}`),
        kpi('Capital comprometido', F.brl(comp), `${F.pct(integ / comp, 0)} já integralizado`),
        kpi('Capital a chamar', F.brl(chamar), 'comprometido e ainda não investido')),
      h('div', { class: 'cells c2' },
        vizBlock({ title: 'Patrimônio dos FIPs por tipo', unit: 'R$, fim de cada ano',
          chart: () => G.columns({ labels, series: byType('pl'), stacked: true, height: 250, fmt: F.axis, tipFmt: (v) => F.brl(v), label: 'Patrimônio dos FIPs por tipo' }),
          table: tbl('pl', (v) => F.brl(v, false)), foot: 'Fonte: CVM, informes periódicos dos FIPs. 2026 é o último informe disponível.' }),
        vizBlock({ title: 'Fundos em funcionamento por tipo', unit: 'número de fundos',
          chart: () => G.columns({ labels, series: byType('fundos'), stacked: true, height: 250, fmt: (v) => F.int(v), label: 'Fundos por tipo' }),
          table: tbl('fundos', (v) => F.int(v)), foot: 'Fonte: CVM.' })),
      h('div', { class: 'cells c2' },
        block({ title: 'Maiores gestoras por patrimônio', unit: 'R$', body: G.hbars({ rows: top('pl'), fmt: (v) => F.brl(v, false), label: 'Maiores gestoras por patrimônio' }),
          foot: 'Gestor registrado na CVM. Em parte dos fundos ele é um prestador fiduciário, e não a casa que origina os investimentos.' }),
        block({ title: 'Mais capital a chamar', unit: 'R$', body: G.hbars({ rows: top('chamar'), fmt: (v) => F.brl(v, false), label: 'Gestoras com mais capital a chamar' }),
          foot: 'Capital comprometido pelos cotistas e ainda não integralizado: a medida mais próxima de "pólvora seca" nos dados públicos.' })));
  }

  // BNDESPAR: o braço de participações do BNDES, o maior investidor institucional em ações do país.
  function bndespar() {
    const yes = (v) => (v ? 'Sim' : '');
    const fundByCnpj = new Map(db.fips.map((f) => [F.digits(f.cnpj), f]));
    const kpi = (l, v, d) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, l), h('div', { class: 'v' }, v), d ? h('div', { class: 'd' }, d) : null);
    const anoDes = Math.max(...bn.parDesemb.map((d) => d.ano));
    const noAno = bn.parDesemb.filter((d) => d.ano === anoDes);
    const company = (r) => (r.e ? h('a', { href: `#empresa-${r.e.cd}`, title: r.razao }, r.e.nome) : F.title(r.razao || r.sigla));
    const par = new Table({ virtual: false, label: 'Participações da BNDESPAR', sort: { id: 'total', dir: -1 }, rows: bn.par, columns: [
      C.text('razao', 'Empresa', (r) => r.razao || r.sigla, { width: 300, cell: company }),
      C.text('setor', 'Setor', (r) => F.title(r.setor || ''), { width: 190 }),
      C.pct('total', '% do capital', (r) => (F.ok(r.total_pp) ? r.total_pp / 100 : null), { rep: true, width: 92, dec: 2 }),
      C.pct('on', '% das ON', (r) => (F.ok(r.on_pp) ? r.on_pp / 100 : null), { rep: true, width: 84, dec: 2 }),
      C.pct('pn', '% das PN', (r) => (F.ok(r.pn_pp) ? r.pn_pp / 100 : null), { rep: true, width: 84, dec: 2 }),
      C.text('aberta', 'Capital', (r) => (r.aberta ? 'Aberto' : 'Fechado'), { width: 76 }),
      C.text('acordo', 'Acordo de acionistas', (r) => yes(r.acordo), { width: 138 }),
      C.text('ca', 'Indica conselheiro', (r) => yes(r.conselho_adm), { width: 124 }),
      C.text('cf', 'Conselho fiscal', (r) => yes(r.conselho_fiscal), { width: 106 }),
      C.int('desde', 'Na carteira desde', (r) => r.desde, { width: 118, text: (r) => r.desde ?? F.DASH }),
    ] });
    const fundos = new Table({ virtual: false, label: 'Fundos investidos pela BNDESPAR', sort: { id: 'pp', dir: -1 }, rows: bn.parFundos, columns: [
      C.text('razao', 'Fundo', (r) => r.razao, { width: 420, cell: (r) => { const f = fundByCnpj.get(r.cnpj); const g = f && db.gById.get(f.gid);
        return g ? h('a', { href: `#gestora-${g.slug}`, title: `Gerido por ${F.title(f.gestor)}` }, F.title(r.razao)) : F.title(r.razao); } }),
      C.text('gestor', 'Gestor', (r) => { const f = fundByCnpj.get(r.cnpj); return f ? F.title(f.gestor) : ''; }, { width: 260 }),
      C.pct('pp', '% das cotas', (r) => (F.ok(r.pp) ? r.pp / 100 : null), { rep: true, width: 92, dec: 1 }),
      C.int('desde', 'Desde', (r) => r.desde, { width: 70, text: (r) => r.desde ?? F.DASH }),
    ] });
    const des = new Table({ virtual: false, label: 'Desembolsos da BNDESPAR', sort: { id: 'ano', dir: -1 }, rows: bn.parDesemb.filter((d) => d.ano >= anoDes - 9), columns: [
      C.int('ano', 'Ano', (r) => r.ano, { width: 56, text: (r) => String(r.ano) }),
      C.text('razao', 'Empresa ou fundo', (r) => r.razao, { width: 320, cell: company }),
      C.text('tipo', 'Instrumento', (r) => F.title(r.tipo || ''), { width: 160 }),
      C.brl('valor', 'Valor', (r) => r.valor, { rep: true, width: 96 }),
      C.text('objetivo', 'Objetivo', (r) => F.title(r.objetivo || ''), { width: 230 }),
      C.text('setor', 'Setor', (r) => F.title(r.setor || ''), { width: 200 }),
    ] });
    bndesparTables = { par, fundos, des };
    return h('div', { class: 'scroll' },
      h('div', { class: 'kpis' },
        kpi('Participações acionárias', F.int(bn.par.length), `carteira de ${bn.parAno}`),
        kpi('Com acordo de acionistas', F.int(bn.par.filter((r) => r.acordo).length), 'onde a BNDESPAR tem voz em eventos societários'),
        kpi('Com conselheiro indicado', F.int(bn.par.filter((r) => r.conselho_adm).length), 'conselho de administração'),
        kpi('Fundos investidos', F.int(bn.parFundos.length), 'cotas de FIPs e outros fundos'),
        kpi(`Desembolsado em ${anoDes}`, F.brl(F.sum(noAno.map((d) => d.valor))), F.plural(noAno.length, 'operação', 'operações'))),
      block({ title: `Participações acionárias, ${bn.parAno}`, unit: '% do capital de cada empresa', flush: true, body: par.el,
        foot: 'Fonte: BNDES, histórico da carteira de renda variável. Numa venda de controle, o acordo de acionistas pode dar à BNDESPAR direito de preferência ou de venda conjunta: confira o acordo arquivado na CVM.' }),
      h('div', { class: 'cells c11' },
        block({ title: `Cotas de fundos, ${bn.parAno}`, unit: '% das cotas', flush: true, body: fundos.el, foot: 'Fonte: BNDES. O gestor vem do cadastro de FIPs da CVM, quando o fundo está lá.' }),
        block({ title: 'Desembolsos via renda variável', unit: 'R$ milhões, últimos dez anos', flush: true, body: des.el, foot: 'Fonte: BNDES.' })));
  }
  let bndesparTables = null;

  const NOTES = {
    gestoras: `Fonte: CVM, cadastro e informes dos FIPs até ${F.date(base)}. Valores em R$ milhões, somando os fundos em funcionamento de cada gestora.`,
    fundos: `Fonte: CVM, cadastro e informes dos FIPs até ${F.date(base)}. Valores em R$ milhões. A carteira de investidas não é divulgada em dados estruturados.`,
    mercado: '',
    bndespar: '',
  };

  function show(sub) {
    st.sub = subs.some((x) => x[0] === sub) ? sub : 'gestoras';
    set(subtabs, subs.map(([id, label]) => h('button', { class: 'subtab', type: 'button', role: 'tab', 'aria-selected': String(st.sub === id),
      onclick: () => ctx.go(id === 'gestoras' ? 'investidores' : `investidores-${id}`) }, label)));
    foot.textContent = NOTES[st.sub];
    foot.hidden = !NOTES[st.sub];
    if (st.sub === 'mercado' || st.sub === 'bndespar') {
      tools.hidden = true;
      table = null;
      set(body, st.sub === 'mercado' ? market() : bndespar());
      return;
    }
    tools.hidden = false;
    const search = h('input', { class: 'inp', type: 'search', value: st.q, placeholder: st.sub === 'gestoras' ? 'Nome da gestora' : 'Fundo, gestor ou CNPJ', 'aria-label': 'Filtrar',
      style: { width: '240px' }, oninput: () => { st.q = search.value; applyLater(); } });
    set(tools, search,
      multiFilter({ label: 'Tipo', options: TIPOS.map((t) => ({ value: t, label: t })), selected: st.tipos, onChange: apply }),
      rangeFilter({ label: 'Patrimônio', unit: 'R$ mi', state: st.pl, onChange: apply }),
      rangeFilter({ label: 'A chamar', unit: 'R$ mi', state: st.chamar, onChange: apply }),
      toggle(st.sub === 'gestoras' ? 'Só com fundos ativos' : 'Só em funcionamento', st.ativos, (v) => { st.ativos = v; apply(); }),
      h('span', { class: 'grow' }), countEl);
    table = new Table({ columns: COLS[st.sub], rows: [], sort: { id: 'pl', dir: -1 }, label: subs.find((x) => x[0] === st.sub)[1],
      onOpen: (r) => (st.sub === 'gestoras' ? ctx.go(`gestora-${r.slug}`) : fundDrawer(body, r, db.gById.get(r.gid))) });
    set(body, table.el);
    apply();
  }

  set(el,
    h('header', { class: 'vh' }, h('h1', null, 'Investidores'),
      h('span', { class: 'meta' }, `Fundos de participações registrados na CVM: ${F.int(meta.contagens.fips)} fundos de ${F.int(meta.contagens.gestoras)} gestoras.`),
      h('div', { class: 'act' }, exportButtons(() => (table ? { matrix: table.matrix(), kinds: table.kinds(), name: `Investidores ${st.sub}`, notes: [NOTES[st.sub]] }
        : st.sub === 'bndespar' && bndesparTables ? { matrix: bndesparTables.par.matrix(), kinds: bndesparTables.par.kinds(), name: 'Carteira BNDESPAR', notes: ['Fonte: BNDES, histórico da carteira de renda variável.'] }
        : { matrix: [['Ano', 'Tipo', 'Fundos', 'Patrimônio (R$)', 'Comprometido (R$)', 'Integralizado (R$)'], ...db.historico.map((r) => [r.ano, r.tipo, r.fundos, r.pl, r.comp, r.integ])],
          kinds: [null, null, { kind: 'int' }, { kind: 'int' }, { kind: 'int' }, { kind: 'int' }], name: 'FIPs por ano', notes: ['Fonte: CVM, informes periódicos dos FIPs.'] })))),
    subtabs, tools, body, foot);
  show(route.sub);

  return {
    onRoute(r) { if ((r.sub || 'gestoras') !== st.sub) show(r.sub); },
    refresh() { table?.draw(true); },
    onShow() { table?.draw(true); },
  };
}
