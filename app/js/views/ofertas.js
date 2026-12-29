// Ofertas públicas registradas na CVM: ações, debêntures e notas comerciais, ranking de coordenadores e volume do mercado.
import { h, set, C, Table, multiFilter, rangeFilter, segmented, vizBlock, miniTable, block, debounce } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as G from '../charts.js';
import { exportButtons } from '../caps.js';

const SUBS = [['lista', 'Ofertas'], ['ranking', 'Coordenadores'], ['mercado', 'Mercado']];
const CLASSES = ['Ações', 'Debêntures', 'Notas comerciais'];
const RANKING = ['Ações', 'Debêntures', 'Notas comerciais', 'CRI', 'CRA e agro', 'FIDC', 'FII'];
const MERCADO = ['Ações', 'Debêntures', 'Notas comerciais', 'CRI', 'CRA e agro', 'FIDC', 'FII', 'Outros'];
const PERIODS = [['365', '12 meses'], ['1095', '3 anos'], ['1825', '5 anos'], ['0', 'Tudo']];
const TIPO = { PRIMARIA: 'Primária', SECUNDARIA: 'Secundária', MISTA: 'Mista' };
const tipo = (t) => (t ? TIPO[F.norm(t).toUpperCase()] || t : '');
const since = (days) => (days ? new Date(Date.now() - days * 864e5).toISOString().slice(0, 10) : '');

export async function mount(el, ctx, route) {
  const [db, meta] = await Promise.all([S.offers(), S.meta()]);
  const years = [...new Set(db.ranking.map((r) => r.ano))].sort((a, b) => b - a);
  const st = { sub: 'lista', q: '', classes: new Set(), tipos: new Set(), valor: {}, period: '1095', ano: years[0], classe: 'Ações' };
  const subtabs = h('div', { class: 'subtabs', role: 'tablist', 'aria-label': 'Visões de ofertas' });
  const tools = h('div', { class: 'vtools' });
  const body = h('div', { style: { flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column' } });
  const countEl = h('span', { class: 'count' });
  const foot = h('div', { class: 'blk-f', style: { borderTop: '1px solid var(--grid)' } });
  let table = null, exportData = null;

  const columns = [
    C.date('dt', 'Registro', (o) => o.dt),
    C.text('emissor', 'Emissor', (o) => F.title(o.emissor), { width: 330, cell: (o) => (o.e ? h('a', { href: `#empresa-${o.e.cd}`, title: o.emissor }, o.e.nome) : F.title(o.emissor)) }),
    C.text('classe', 'Classe', (o) => o.classe, { width: 124 }),
    C.text('tipo', 'Distribuição', (o) => tipo(o.tipo), { width: 96 }),
    C.brl('valor', 'Valor', (o) => o.valor, { rep: true, width: 100 }),
    C.text('lider', 'Coordenador líder', (o) => F.title(o.lider), { width: 300 }),
    C.text('rito', 'Rito', (o) => o.rito || '', { width: 170 }),
    C.text('status', 'Situação', (o) => o.status || '', { width: 150 }),
    C.text('ipo', 'Oferta inicial', (o) => (o.inicial ? 'Sim' : ''), { width: 92, title: 'Primeira oferta pública de ações do emissor (IPO)' }),
  ];

  function applyList() {
    const q = F.norm(st.q).trim(), from = since(+st.period);
    const rows = db.ofertas.filter((o) => (!from || o.dt >= from) && (!st.classes.size || st.classes.has(o.classe)) && (!st.tipos.size || st.tipos.has(tipo(o.tipo)))
      && (st.valor.min == null || (F.ok(o.valor) && o.valor / 1e6 >= st.valor.min)) && (st.valor.max == null || (F.ok(o.valor) && o.valor / 1e6 <= st.valor.max))
      && (!q || o.k.includes(q) || F.digits(o.cnpj || '').startsWith(F.digits(q) || '#')));
    table.setRows(rows);
    countEl.textContent = `${F.plural(rows.length, 'oferta', 'ofertas')}, ${F.brl(F.sum(rows.map((o) => o.valor)))}`;
  }
  const applyLater = debounce(applyList, 140);

  function drawRanking() {
    const rows = db.ranking.filter((r) => r.ano === st.ano && r.classe === st.classe).sort((a, b) => b.valor - a.valor);
    const total = F.sum(rows.map((r) => r.valor));
    const top = rows.slice(0, 25);
    exportData = () => ({ matrix: [['Posição', 'Coordenador líder', 'Ofertas', 'Valor (R$ milhões)', 'Participação'], ...rows.map((r, i) => [i + 1, F.title(r.lider), r.ofertas, r.valor / 1e6, total ? r.valor / total : null])],
      kinds: [{ kind: 'int' }, null, { kind: 'int', rep: true }, { kind: 'money', rep: true }, { kind: 'pct' }], name: `Ranking ${st.classe} ${st.ano}`, notes: [NOTES.ranking] });
    set(body, h('div', { class: 'scroll' },
      rows.length ? vizBlock({ title: `Coordenadores líderes em ${st.classe.toLowerCase()}, ${st.ano}`, unit: 'R$, valor das ofertas lideradas',
        chart: () => G.hbars({ rows: top.map((r) => ({ label: F.title(r.lider), value: r.valor, sub: `${F.plural(r.ofertas, 'oferta', 'ofertas')}, ${F.pct(total ? r.valor / total : null, 0)}` })), fmt: (v) => F.brl(v, false), label: 'Ranking de coordenadores' }),
        table: () => miniTable(['Posição', 'Coordenador líder', 'Ofertas', 'Valor', 'Participação'], rows.map((r, i) => [String(i + 1), F.title(r.lider), F.int(r.ofertas), F.brl(r.valor, false), F.pct(total ? r.valor / total : null, 1)]), 2),
        foot: `${F.plural(rows.length, 'coordenador', 'coordenadores')} e ${F.brl(total)} no ano. O crédito integral de cada oferta vai para o coordenador líder registrado.` })
        : h('div', { class: 'empty' }, h('b', null, 'Sem ofertas desta classe no ano escolhido.'), 'Troque o ano ou a classe acima.')));
  }

  function drawMarket() {
    const ys = [...new Set(db.volume.map((r) => r.ano))].sort().filter((y) => y >= 2010);
    const fold = (c) => (MERCADO.includes(c) ? c : 'Outros');
    const cell = (y, c, key) => F.sum(db.volume.filter((r) => r.ano === y && fold(r.classe) === c).map((r) => r[key]));
    const series = (key) => MERCADO.map((c) => ({ name: c, values: ys.map((y) => cell(y, c, key)) }));
    const tbl = (key, fmt) => () => miniTable(['Ano', ...MERCADO, 'Total'], ys.map((y) => [String(y), ...MERCADO.map((c) => fmt(cell(y, c, key))), fmt(F.sum(MERCADO.map((c) => cell(y, c, key))))]).reverse());
    exportData = () => ({ matrix: [['Ano', 'Classe', 'Ofertas', 'Valor (R$ milhões)'], ...db.volume.map((r) => [r.ano, r.classe, r.ofertas, r.valor / 1e6])],
      kinds: [null, null, { kind: 'int', rep: true }, { kind: 'money', rep: true }], name: 'Ofertas por ano e classe', notes: [NOTES.mercado] });
    const ipos = db.ofertas.filter((o) => o.inicial && o.classe === 'Ações');
    const ipoYears = ys.map((y) => ipos.filter((o) => +o.dt.slice(0, 4) === y));
    set(body, h('div', { class: 'scroll' },
      h('div', { class: 'cells c2' },
        vizBlock({ title: 'Volume de ofertas públicas por classe', unit: 'R$, por ano de registro',
          chart: () => G.columns({ labels: ys.map(String), series: series('valor'), stacked: true, height: 270, fmt: F.axis, tipFmt: (v) => F.brl(v), label: 'Volume de ofertas por classe' }),
          table: tbl('valor', (v) => F.brl(v, false)), foot: 'Fonte: CVM, ofertas públicas de distribuição. "Outros" reúne FIP, Fiagro, securitização e títulos diversos; cotas de fundos abertos ficam fora.' }),
        vizBlock({ title: 'Número de ofertas por classe', unit: 'ofertas registradas',
          chart: () => G.columns({ labels: ys.map(String), series: series('ofertas'), stacked: true, height: 270, fmt: (v) => F.int(v), label: 'Número de ofertas por classe' }),
          table: tbl('ofertas', (v) => F.int(v)), foot: 'Fonte: CVM.' })),
      vizBlock({ title: 'Ofertas iniciais de ações (IPO)', unit: 'R$, por ano de registro',
        chart: () => G.columns({ labels: ys.map(String), series: [{ name: 'Ofertas iniciais', values: ipoYears.map((l) => F.sum(l.map((o) => o.valor))) }], height: 200, fmt: F.axis,
          tipFmt: (v) => F.brl(v), valueLabels: false, label: 'Ofertas iniciais de ações por ano' }),
        table: () => miniTable(['Ano', 'Ofertas iniciais', 'Valor'], ys.map((y, i) => [String(y), F.int(ipoYears[i].length), F.brl(F.sum(ipoYears[i].map((o) => o.valor)), false)]).reverse()),
        foot: 'Fonte: CVM. Conta as ofertas de ações marcadas como iniciais no registro.' })));
  }

  const NOTES = {
    lista: `Fonte: CVM, ofertas públicas de distribuição registradas até ${F.date(db.ofertas[0]?.dt)}. Valores em R$ milhões; ações, debêntures e notas comerciais.`,
    ranking: 'Fonte: CVM, ofertas públicas de distribuição. Ranking pelo valor das ofertas em que a instituição é coordenadora líder.',
    mercado: 'Fonte: CVM, ofertas públicas de distribuição por ano de registro.',
  };

  function show(sub) {
    st.sub = SUBS.some((x) => x[0] === sub) ? sub : 'lista';
    set(subtabs, SUBS.map(([id, label]) => h('button', { class: 'subtab', type: 'button', role: 'tab', 'aria-selected': String(st.sub === id),
      onclick: () => ctx.go(id === 'lista' ? 'ofertas' : `ofertas-${id}`) }, label)));
    foot.textContent = NOTES[st.sub];
    table = null;
    if (st.sub === 'lista') {
      const search = h('input', { class: 'inp', type: 'search', value: st.q, placeholder: 'Emissor, coordenador ou CNPJ', 'aria-label': 'Filtrar ofertas', style: { width: '250px' },
        oninput: () => { st.q = search.value; applyLater(); } });
      tools.hidden = false;
      set(tools, search,
        multiFilter({ label: 'Classe', options: CLASSES.map((c) => ({ value: c, label: c })), selected: st.classes, onChange: applyList }),
        multiFilter({ label: 'Distribuição', options: Object.values(TIPO).map((c) => ({ value: c, label: c })), selected: st.tipos, onChange: applyList }),
        rangeFilter({ label: 'Valor', unit: 'R$ mi', state: st.valor, onChange: applyList }),
        segmented(PERIODS, st.period, (v) => { st.period = v; applyList(); }, 'Período'),
        h('span', { class: 'grow' }), countEl);
      table = new Table({ columns, rows: [], sort: { id: 'dt', dir: -1 }, label: 'Ofertas públicas', onOpen: (o) => o.e && ctx.go(`empresa-${o.e.cd}`) });
      exportData = () => ({ matrix: table.matrix(), kinds: table.kinds(), name: 'Ofertas públicas', notes: [NOTES.lista] });
      set(body, table.el);
      applyList();
    } else if (st.sub === 'ranking') {
      tools.hidden = false;
      const ano = h('select', { class: 'inp', 'aria-label': 'Ano', onchange: () => { st.ano = +ano.value; drawRanking(); } }, years.map((y) => h('option', { value: y, selected: y === st.ano ? '' : null }, String(y))));
      set(tools, segmented(RANKING.map((c) => [c, c]), st.classe, (v) => { st.classe = v; drawRanking(); }, 'Classe de ativo'), ano, h('span', { class: 'grow' }));
      drawRanking();
    } else {
      tools.hidden = true;
      drawMarket();
    }
  }

  set(el,
    h('header', { class: 'vh' }, h('h1', null, 'Ofertas'),
      h('span', { class: 'meta' }, `${F.int(meta.contagens.ofertas)} ofertas: ações desde 2004; debêntures e notas comerciais de R$ 50 milhões ou mais desde 2019.`),
      h('div', { class: 'act' }, exportButtons(() => exportData()))),
    subtabs, tools, body, foot);
  show(route.sub);

  return {
    onRoute(r) { if ((r.sub || 'lista') !== st.sub) show(r.sub); },
    refresh() { table?.draw(true); },
    onShow() { table?.draw(true); },
  };
}
