// Screener: todas as companhias com registro na CVM, filtradas por setor, porte, margem, crescimento, alavancagem e múltiplo.
import { h, set, C, Table, multiFilter, rangeFilter, segmented, toggle, icon, debounce, audMark } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as L from '../live.js';
import { exportButtons } from '../caps.js';

export const CTRL = {
  PRIVADO: 'Privado', 'PRIVADO HOLDING': 'Privado (holding)', ESTATAL: 'Estatal', 'ESTATAL HOLDING': 'Estatal (holding)',
  ESTRANGEIRO: 'Estrangeiro', 'ESTRANGEIRO HOLDING': 'Estrangeiro (holding)',
};

export async function mount(el, ctx) {
  const [idx, meta] = await Promise.all([S.companies(), S.meta()]);
  const st = {
    q: '', setores: new Set(), ufs: new Set(), ctrl: new Set(), sit: 'A', listed: false, view: 'res',
    rec: { min: null, max: null }, me: { min: null, max: null }, g: { min: null, max: null }, alav: { min: null, max: null },
    cap: { min: null, max: null }, evebitda: { min: null, max: null },
  };

  const count = (key) => {
    const m = new Map();
    for (const e of idx.list) { const k = e[key]; if (k) m.set(k, (m.get(k) || 0) + 1); }
    return m;
  };
  const cSet = count('setor'), cUf = count('uf'), cCtrl = count('ctrl');

  const base = (e) => (e.base === 'LTM' ? `LTM ${F.mon(e.dt)}` : e.dt ? F.fy(e.dt) : F.DASH);
  const col = {
    nome: C.text('nome', 'Companhia', (e) => e.nome, {
      width: 232,
      cell: (e) => [h('a', { href: `#empresa-${e.cd}`, title: e.razao }, e.nome), audMark(e), e.sit !== 'A' ? h('span', { class: 'sub2' }, e.sit === 'C' ? 'cancelada' : 'suspensa') : null],
    }),
    setor: C.text('setor', 'Setor', (e) => e.setor, { width: 178 }),
    uf: C.text('uf', 'UF', (e) => e.uf, { width: 40 }),
    rec: C.money('rec', 'Receita', (e) => e.rec, { rep: true, title: 'Receita líquida dos últimos doze meses (ou do último exercício)' }),
    g: C.pct('g', 'Cresc.', (e) => e.g, { title: 'Receita contra os doze meses anteriores' }),
    cagr: C.pct('cagr', 'CAGR 3a', (e) => e.cagr, { title: 'Crescimento anual composto da receita nos três últimos exercícios' }),
    mb: C.pct('mb', 'Mg. bruta', (e) => e.mb, { width: 76 }),
    ebitda: C.money('ebitda', 'EBITDA', (e) => (e.tpl === 'g' ? e.ebitda : null), { title: 'EBIT + depreciação e amortização, sem ajustes' }),
    me: C.pct('me', 'Mg. EBITDA', (e) => e.me, { width: 84 }),
    ll: C.money('ll', 'Lucro líq.', (e) => e.ll, { rep: true }),
    ml: C.pct('ml', 'Mg. líq.', (e) => e.ml),
    fco: C.money('fco', 'Caixa oper.', (e) => e.fco, { rep: true, title: 'Caixa líquido das atividades operacionais' }),
    capex: C.money('capex', 'Capex', (e) => e.capex, { title: 'Aquisição de imobilizado e intangível' }),
    at: C.money('at', 'Ativo total', (e) => e.at, { rep: true }),
    cx: C.money('cx', 'Caixa', (e) => (e.tpl === 'g' ? e.cx : null), { title: 'Caixa, equivalentes e aplicações financeiras' }),
    db: C.money('db', 'Dív. bruta', (e) => (e.tpl === 'g' ? e.db : null), { title: 'Empréstimos, financiamentos e debêntures' }),
    dl: C.money('dl', 'Dív. líq.', (e) => (e.tpl === 'g' ? e.dl : null), { title: 'Dívida bruta menos caixa e aplicações' }),
    alav: C.lev('alav', 'DL/EBITDA', (e) => e.alav, { width: 78 }),
    pl: C.money('pl', 'Patr. líq.', (e) => e.pl, { rep: true }),
    roe: C.pct('roe', 'ROE', (e) => e.roe, { width: 64, title: 'Lucro do controlador sobre o patrimônio do controlador no fim do período' }),
    tk: C.text('tk', 'Código', (e) => S.mainTicker(e) || '', { width: 68, cls: () => 'tk' }),
    px: { id: 'px', label: 'Cotação', align: 'r', width: 76, kind: 'int', rep: true, title: 'Em R$ por ação: último negócio do dia, se as cotações do dia estiverem ligadas; senão, o fechamento da base: o do último pregão da B3 ou, sem ele, o de fim de mês das carteiras de fundos (CVM)',
      get: (e) => { const tk = S.mainTicker(e); return tk ? S.quote(e, tk)?.px ?? null : null; },
      text: (e) => { const tk = S.mainTicker(e), q = tk && S.quote(e, tk); return q ? F.num(q.px, 2) : F.DASH; }, cls: () => 'rep' },
    dia: C.pct('dia', 'Dia', (e) => { const tk = S.mainTicker(e); return tk ? S.dayChange(tk) : null; }, { width: 64, title: 'Variação do dia contra o fechamento anterior (só com as cotações do dia ligadas)' }),
    giro: { id: 'giro', label: 'Giro médio', align: 'r', width: 92, kind: 'int', title: 'Giro médio diário em R$: quantidade média negociada vezes o último preço (só com as cotações do dia ligadas)',
      get: (e) => { const q = S.live.rows.get(S.mainTicker(e)); return q && q.volavg ? q.volavg * q.px : null; },
      text: (e) => { const q = S.live.rows.get(S.mainTicker(e)); return q && q.volavg ? F.brl(q.volavg * q.px, false) : F.DASH; }, cls: () => 'calc' },
    cap: C.money('cap', 'Valor de mercado', (e) => e.v?.cap ?? null, { width: 112, title: 'Cotação × ações de cada classe, sem as ações em tesouraria' }),
    ev: C.money('ev', 'Valor da firma', (e) => e.v?.ev ?? null, { width: 100, title: 'Valor de mercado + dívida líquida + participação de não controladores' }),
    evrec: C.mult('evrec', 'EV/Receita', (e) => e.v?.evrec ?? null, { width: 80 }),
    evebitda: C.mult('evebitda', 'EV/EBITDA', (e) => e.v?.evebitda ?? null, { width: 80 }),
    pe: C.mult('pe', 'P/L', (e) => e.v?.pl ?? null, { width: 60, title: 'Valor de mercado sobre o lucro atribuído ao controlador' }),
    pvp: C.mult('pvp', 'P/VP', (e) => e.v?.pvp ?? null, { width: 60, title: 'Valor de mercado sobre o patrimônio do controlador' }),
    base: C.text('base', 'Base', base, { width: 82, sortGet: (e) => e.dt, cls: () => 'muted' }),
    add: { id: 'add', label: '', width: 34, sortable: false, get: () => null, exp: () => null,
      cell: (e) => h('button', { class: 'btn sm bare', type: 'button', title: `Adicionar ${e.code} aos comps`, 'aria-label': `Adicionar ${e.nome} aos comps`,
        onclick: () => { const n = ctx.addComp(e.cd); paintComps(); ctx.toast(`${e.code} nos comps (${n}).`); } }, icon('plus', 12)) },
  };
  const pick = (...ids) => ids.map((id) => col[id]);
  const VIEWS = {
    res: pick('nome', 'tk', 'setor', 'uf', 'rec', 'g', 'cagr', 'mb', 'ebitda', 'me', 'll', 'ml', 'alav', 'roe', 'base', 'add'),
    mkt: pick('nome', 'tk', 'setor', 'px', 'dia', 'cap', 'ev', 'rec', 'ebitda', 'evrec', 'evebitda', 'pe', 'pvp', 'alav', 'giro', 'base', 'add'),
    bal: pick('nome', 'tk', 'setor', 'at', 'cx', 'db', 'dl', 'pl', 'alav', 'fco', 'capex', 'roe', 'base', 'add'),
  };

  const table = new Table({ columns: VIEWS[st.view], rows: [], sort: { id: 'rec', dir: -1 }, label: 'Companhias', onOpen: (e) => ctx.go(`empresa-${e.cd}`) });

  const countEl = h('span', { class: 'count' });
  const inRange = (v, r, k = 1) => (r.min == null || (F.ok(v) && v >= r.min * k)) && (r.max == null || (F.ok(v) && v <= r.max * k));
  const apply = () => {
    const q = F.norm(st.q).trim(), d = F.digits(st.q);
    const rows = idx.list.filter((e) => {
      if (st.sit === 'A' && e.sit !== 'A') return false;
      if (st.listed && !e.tks.length) return false;
      if (st.setores.size && !st.setores.has(e.setor)) return false;
      if (st.ufs.size && !st.ufs.has(e.uf)) return false;
      if (st.ctrl.size && !st.ctrl.has(e.ctrl)) return false;
      if (!inRange(e.rec, st.rec, 1e3)) return false;
      if (!inRange(e.me, st.me, 0.01)) return false;
      if (!inRange(e.g, st.g, 0.01)) return false;
      if (!inRange(e.alav, st.alav)) return false;
      if (!inRange(e.v?.cap, st.cap, 1e3)) return false;
      if (!inRange(e.v?.evebitda, st.evebitda)) return false;
      if (q && !(e.k.includes(q) || e.kt.some((t) => t.startsWith(q)) || (d.length >= 4 && e.kc.includes(d)))) return false;
      return true;
    });
    table.setRows(rows);
    countEl.textContent = F.plural(rows.length, 'companhia', 'companhias');
  };
  const applyLater = debounce(apply, 120);

  const compsBtn = h('a', { class: 'btn', href: '#comps' });
  const paintComps = () => set(compsBtn, 'Abrir comps', ctx.session.comps.length ? h('span', { class: 'n' }, String(ctx.session.comps.length)) : null);
  paintComps();

  const opt = (map, labels) => [...map.entries()].sort((a, b) => String(a[0]).localeCompare(String(b[0]), 'pt-BR'))
    .map(([value, n]) => ({ value, label: labels ? labels[value] || F.title(value) : value, count: n }));

  const search = h('input', { class: 'inp', id: 'scr-q', type: 'search', placeholder: 'Nome, código ou CNPJ', 'aria-label': 'Filtrar por nome, código ou CNPJ', style: { width: '190px' },
    oninput: () => { st.q = search.value; applyLater(); } });
  const metaEl = h('span', { class: 'meta' });
  const paintMeta = () => {
    metaEl.textContent = `Indicadores dos últimos doze meses até ${F.quarter(meta.cobertura.ultimo_trimestre)}`
      + (L.isOn() ? `, cotações do pregão (último negócio ${F.dhm(S.live.last)})` : meta.cobertura.cotacao ? `, cotações de ${F.date(meta.cobertura.cotacao)}` : '') + `. Valores em ${F.unitLabel()}.`;
  };
  paintMeta();

  set(el,
    h('header', { class: 'vh' },
      h('h1', null, 'Screener'), metaEl,
      h('div', { class: 'act' }, compsBtn, exportButtons(() => ({ matrix: table.matrix().map((r) => r.slice(0, -1)), kinds: table.kinds().slice(0, -1), name: 'Screener',
        notes: [`Fonte das demonstrações: CVM (DFP e ITR). ${L.stamp(meta.cobertura)}. Valores em ${F.unitLabel()}. Gerado pelo Revenaz Terminal em ${F.date(new Date().toISOString())}.`] })))),
    h('div', { class: 'vtools' },
      search,
      multiFilter({ label: 'Setor', options: opt(cSet), selected: st.setores, onChange: apply }),
      multiFilter({ label: 'UF', options: opt(cUf), selected: st.ufs, onChange: apply }),
      multiFilter({ label: 'Controle', options: opt(cCtrl, CTRL), selected: st.ctrl, onChange: apply }),
      rangeFilter({ label: 'Receita', unit: 'Em R$ milhões, últimos doze meses', state: st.rec, onChange: applyLater }),
      rangeFilter({ label: 'Mg. EBITDA', unit: 'Em %', state: st.me, onChange: applyLater }),
      rangeFilter({ label: 'Crescimento', unit: 'Em %, receita contra doze meses antes', state: st.g, onChange: applyLater }),
      rangeFilter({ label: 'DL/EBITDA', unit: 'Em vezes', state: st.alav, onChange: applyLater }),
      rangeFilter({ label: 'Valor de mercado', unit: 'Em R$ milhões', state: st.cap, onChange: applyLater }),
      rangeFilter({ label: 'EV/EBITDA', unit: 'Em vezes', state: st.evebitda, onChange: applyLater }),
      toggle('Só listadas', st.listed, (v) => { st.listed = v; apply(); }),
      segmented([['A', 'Ativas'], ['T', 'Todas']], st.sit, (v) => { st.sit = v; apply(); }, 'Situação do registro'),
      h('span', { class: 'grow' }),
      segmented([['res', 'Resultado'], ['mkt', 'Mercado'], ['bal', 'Balanço']], st.view, (v) => {
        st.view = v;
        table.setColumns(VIEWS[v]);
        if (!table.sort) table.sortBy(v === 'mkt' ? 'cap' : 'rec');
      }, 'Conjunto de colunas'),
      countEl),
    table.el);
  apply();

  return {
    refresh() { table.draw(true); paintComps(); paintMeta(); },
    onShow() { paintComps(); table.draw(true); },
  };
}
