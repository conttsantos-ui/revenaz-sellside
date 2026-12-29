// Operações: atos de concentração no CADE e o que as companhias abertas anunciam à CVM
// (aquisições, alienações, fusões, OPAs, laudos, acordos de acionistas e participações relevantes).
import { h, set, C, Table, multiFilter, segmented, vizBlock, miniTable, extLink, debounce, empty } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as G from '../charts.js';
import { exportButtons } from '../caps.js';
import { openDeal } from '../deals.js';

const SUBS = [['anuncios', 'Anúncios de M&A'], ['cade', 'CADE'], ['laudos', 'Laudos e OPAs'], ['acordos', 'Acordos de acionistas'], ['participacoes', 'Participações relevantes']];
const MNA_TAGS = ['aquisicao', 'alienacao', 'fusao', 'controle', 'parceria', 'opa', 'fechamento', 'cade'];
const PERIODS = [['30', '30 dias'], ['90', '90 dias'], ['365', '12 meses'], ['1825', '5 anos'], ['0', 'Tudo']];
const iso = (d) => d.toISOString().slice(0, 10);
const since = (days) => (days ? iso(new Date(Date.now() - days * 864e5)) : '');

export async function mount(el, ctx, route) {
  const [idx, meta, events, stakes, hasDeals] = await Promise.all([S.companies(), S.meta(), S.events(), S.stakes(), S.has('deals')]);
  const deals = hasDeals ? await S.deals() : null;
  const st = { sub: 'anuncios', q: '', setores: new Set(), tags: new Set(), period: '365', casos: new Set(), ritos: new Set(), tipos: new Set(), paises: new Set() };
  const subtabs = h('div', { class: 'subtabs', role: 'tablist', 'aria-label': 'Tipos de operação' });
  const tools = h('div', { class: 'vtools' });
  const chartHost = h('div');
  const body = h('div', { style: { flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column', position: 'relative' } });
  const countEl = h('span', { class: 'count' });
  let table = null, current = [];
  const metaEl = h('span', { class: 'meta' });

  const setorOpts = () => {
    const m = new Map();
    for (const ev of events) { const s = ev.e?.setor; if (s) m.set(s, (m.get(s) || 0) + 1); }
    return [...m.entries()].sort((a, b) => a[0].localeCompare(b[0], 'pt-BR')).map(([value, count]) => ({ value, label: value, count }));
  };

  const company = C.text('cia', 'Companhia', (r) => r.nome, { width: 210, cell: (r) => (r.e ? h('a', { href: `#empresa-${r.e.cd}`, title: r.e.razao }, r.e.nome) : r.nome) });
  const code = C.text('tk', 'Código', (r) => r.e?.tks[0] || '', { width: 66, cls: () => 'tk' });
  const sector = C.text('setor', 'Setor', (r) => r.e?.setor || '', { width: 170 });
  const doc = { id: 'doc', label: '', width: 34, sortable: false, get: () => null, exp: (r) => S.ipeUrl(r.link), cell: (r) => extLink(S.ipeUrl(r.link), 'Abrir o documento na CVM') };
  const COLS = {
    anuncios: [C.date('dt', 'Data', (r) => r.dt), company, code, sector,
      C.text('classe', 'Documento', (r) => S.CLASSES[r.classe] || r.classe, { width: 150 }),
      C.text('assunto', 'Assunto', (r) => r.assunto, { width: 520 }),
      C.text('tags', 'Tema', (r) => r.tags.map((t) => S.TAGS[t] || t).join(', '), { width: 210, cell: (r) => h('span', { class: 'chips' }, r.tags.slice(0, 3).map((t) => h('span', { class: 'chip' }, S.TAGS[t] || t))) }), doc],
    laudos: [C.date('dt', 'Data', (r) => r.dt), company, code, sector, C.text('classe', 'Documento', (r) => S.CLASSES[r.classe] || r.classe, { width: 150 }),
      C.text('assunto', 'Assunto', (r) => r.assunto || (r.classe === 'LAUDO' ? 'Laudo de avaliação' : 'Oferta pública de aquisição'), { width: 620 }), doc],
    acordos: [C.date('dt', 'Data', (r) => r.dt), company, code, sector, C.text('assunto', 'Assunto', (r) => r.assunto || 'Acordo de acionistas arquivado na companhia', { width: 620 }), doc],
    participacoes: [C.date('dt', 'Data', (r) => r.dt), company, code, sector,
      C.text('sentido', 'Movimento', (r) => (r.sentido === 'C' ? 'Aumento' : r.sentido === 'V' ? 'Redução' : ''), { width: 90 }),
      C.money('cap', 'Valor de mercado', (r) => r.e?.v?.cap ?? null, { width: 112 }),
      C.text('assunto', 'Assunto', (r) => r.assunto || 'Comunicado de aquisição ou alienação de participação relevante', { width: 480 }), doc],
    cade: [C.date('dt', 'Notificação', (r) => r.dt, { width: 88 }),
      C.text('partes', 'Requerentes', (r) => r.partes, { width: 470, title: 'Quando o processo diz quem compra, a compradora vem primeiro',
        cell: (r) => h('a', { href: '#operacoes-cade', title: r.partes, onclick: (ev) => { ev.preventDefault(); openDeal(body, ctx, r); } }, r.partes) }),
      C.text('grupo', 'Grupo comprador', (r) => r.grupo, { width: 170 }),
      C.text('setor', 'Setor', (r) => r.setor || '', { width: 230 }),
      C.text('tipo', 'Operação', (r) => r.tipo || '', { width: 160 }),
      C.text('rito', 'Rito', (r) => r.rito || '', { width: 80 }),
      C.text('decisao', 'Decisão', (r) => r.decisao || 'Em análise', { width: 190 }),
      C.date('dtd', 'Decidido em', (r) => r.dtd, { width: 92 }),
      C.text('num', 'Processo', (r) => r.num, { width: 170, cls: () => 'muted' }),
      { id: 'doc', label: '', width: 34, sortable: false, get: () => null, exp: (r) => r.url || null, cell: (r) => extLink(S.https(r.url), 'Abrir o processo no CADE') }],
  };

  function source() {
    if (st.sub === 'cade') return deals ? deals.list : [];
    if (st.sub === 'participacoes') return stakes;
    if (st.sub === 'laudos') return events.filter((r) => r.classe === 'LAUDO' || r.classe === 'OPA');
    if (st.sub === 'acordos') return events.filter((r) => r.classe === 'ACORDO');
    return events.filter((r) => (r.classe === 'FR' || r.classe === 'CM') && r.tags.some((t) => MNA_TAGS.includes(t)));
  }

  // Filtros da aba do CADE, menos o período (o gráfico mostra sempre 36 meses).
  const cadeOk = (r, q) => !(st.casos.size && !st.casos.has(r.decisao || 'Em análise')) && !(st.ritos.size && !st.ritos.has(r.rito || ''))
    && !(st.tipos.size && !st.tipos.has(r.tipo || '')) && !(st.paises.size && !r.paises.some((x) => st.paises.has(x))) && (!q || r.k.includes(q));

  function apply() {
    const q = F.norm(st.q).trim(), from = since(+st.period);
    const cade = st.sub === 'cade';
    current = source().filter((r) => {
      if (from && r.dt < from) return false;
      if (cade) return cadeOk(r, q);
      if (st.setores.size && !st.setores.has(r.e?.setor)) return false;
      if (st.sub === 'anuncios' && st.tags.size && !r.tags.some((t) => st.tags.has(t))) return false;
      if (q && !(F.norm(r.assunto).includes(q) || (r.e ? r.e.k.includes(q) || r.e.kt.some((t) => t.startsWith(q)) : F.norm(r.nome).includes(q)))) return false;
      return true;
    });
    table.setRows(current);
    countEl.textContent = F.plural(current.length, cade ? 'ato de concentração' : 'documento', cade ? 'atos de concentração' : 'documentos');
    drawChart();
  }
  const applyLater = debounce(apply, 140);

  function drawChart() {
    const months = [];
    const now = new Date();
    for (let i = 35; i >= 0; i--) months.push(iso(new Date(Date.UTC(now.getUTCFullYear(), now.getUTCMonth() - i, 1))).slice(0, 7));
    const count = new Map(months.map((m) => [m, 0]));
    const q = F.norm(st.q).trim();
    for (const r of source()) {
      const m = r.dt.slice(0, 7);
      if (!count.has(m)) continue;
      if (st.sub === 'cade') { if (!cadeOk(r, q)) continue; } else {
        if (st.setores.size && !st.setores.has(r.e?.setor)) continue;
        if (st.sub === 'anuncios' && st.tags.size && !r.tags.some((t) => st.tags.has(t))) continue;
      }
      count.set(m, count.get(m) + 1);
    }
    const labels = months.map((m) => F.mon(m + '-01')), values = months.map((m) => count.get(m));
    const what = SUBS.find((x) => x[0] === st.sub)[1];
    set(chartHost, vizBlock({
      title: st.sub === 'cade' ? 'Atos de concentração por mês' : `${what} por mês`, unit: st.sub === 'cade' ? 'notificações, 36 meses' : 'documentos, 36 meses',
      chart: () => G.columns({ labels, series: [{ name: what, values }], height: 120, fmt: (x) => F.int(x), label: `${what} por mês` }),
      table: () => miniTable(['Mês', st.sub === 'cade' ? 'Notificações' : 'Documentos'], labels.map((l, i) => [l, F.int(values[i])]).reverse()),
    }));
  }

  function drawTools() {
    const cade = st.sub === 'cade';
    const search = h('input', { class: 'inp', type: 'search', value: st.q, placeholder: cade ? 'Requerente, setor ou processo' : 'Companhia, código ou palavra do assunto',
      'aria-label': 'Filtrar operações', style: { width: '260px' }, oninput: () => { st.q = search.value; applyLater(); } });
    const counted = (values) => { const m = new Map(); for (const v of values) if (v) m.set(v, (m.get(v) || 0) + 1); return [...m.entries()].sort((a, b) => b[1] - a[1]).map(([value, count]) => ({ value, label: value, count })); };
    const uniq = (key) => counted((deals?.list || []).map((r) => r[key] || (key === 'decisao' ? 'Em análise' : '')));
    set(tools, search,
      cade ? [multiFilter({ label: 'Operação', options: () => uniq('tipo'), selected: st.tipos, onChange: apply }),
        multiFilter({ label: 'Decisão', options: () => uniq('decisao'), selected: st.casos, onChange: apply }),
        multiFilter({ label: 'Rito', options: () => uniq('rito'), selected: st.ritos, onChange: apply }),
        multiFilter({ label: 'País de origem', options: () => counted((deals?.list || []).flatMap((r) => r.paises)), selected: st.paises, onChange: apply })]
        : multiFilter({ label: 'Setor', options: setorOpts, selected: st.setores, onChange: apply }),
      st.sub === 'anuncios' ? multiFilter({ label: 'Tema', options: MNA_TAGS.map((t) => ({ value: t, label: S.TAGS[t] })), selected: st.tags, onChange: apply }) : null,
      segmented(PERIODS, st.period, (v) => { st.period = v; apply(); }, 'Período'),
      h('span', { class: 'grow' }), countEl);
  }

  const NOTES = {
    anuncios: 'Fonte: CVM, fatos relevantes e comunicados ao mercado desde 2010. O tema vem de regras de texto sobre o assunto do documento; confira no original.',
    laudos: 'Fonte: CVM. Laudos de avaliação e editais de oferta pública de aquisição arquivados pelas companhias.',
    acordos: 'Fonte: CVM. Acordos de acionistas arquivados na sede das companhias abertas.',
    participacoes: 'Fonte: CVM, comunicados de aquisição ou alienação de participação acionária relevante (art. 12 da Resolução CVM 44), desde 2022.',
    cade: 'Fonte: CADE, atos de concentração notificados desde 2015 (editais, despachos e dados abertos). Compradora e grupo vêm do registro do processo, quando ele os aponta. Não há valor da operação: o CADE o trata como informação de acesso restrito.',
  };
  const foot = h('div', { class: 'blk-f', style: { borderTop: '1px solid var(--grid)' } });

  // Busca vinda da barra de comando: entra no filtro da aba CADE, com o período aberto para "Tudo".
  function takeSearch() {
    const q = ctx.session.busca?.cade;
    if (!q) return false;
    delete ctx.session.busca;
    st.q = q; st.period = '0';
    return true;
  }

  function show(sub) {
    takeSearch();
    st.sub = SUBS.some((x) => x[0] === sub) ? sub : 'anuncios';
    set(subtabs, SUBS.map(([id, label]) => h('button', { class: 'subtab', type: 'button', role: 'tab', 'aria-selected': String(st.sub === id),
      onclick: () => ctx.go(id === 'anuncios' ? 'operacoes' : `operacoes-${id}`) }, label)));
    drawTools();
    foot.textContent = NOTES[st.sub];
    metaEl.textContent = st.sub === 'cade' && deals?.list.length ? `Notificações ao CADE até ${F.date(deals.list[0].dt)}.` : `Documentos até ${F.date(meta.cobertura.ultimo_evento)}.`;
    if (st.sub === 'cade' && !deals) {
      set(chartHost);
      set(body, empty('A base do CADE ainda não foi carregada nesta versão.', 'Os atos de concentração entram quando o pipeline roda a etapa do CADE. As outras abas desta página já mostram o que as companhias abertas anunciaram à CVM.'));
      countEl.textContent = '';
      table = { setRows() {}, draw() {}, matrix: () => [[]], kinds: () => [] };
      return;
    }
    table = new Table({ columns: COLS[st.sub], rows: [], sort: { id: 'dt', dir: -1 }, label: SUBS.find((x) => x[0] === st.sub)[1],
      onOpen: (r) => (st.sub === 'cade' ? openDeal(body, ctx, r) : r.e && ctx.go(`empresa-${r.e.cd}`)) });
    set(body, table.el);
    apply();
  }

  set(el,
    h('header', { class: 'vh' }, h('h1', null, 'Operações'),
      metaEl,
      h('div', { class: 'act' }, exportButtons(() => ({ matrix: table.matrix().map((r) => r.slice(0, -1)), kinds: table.kinds().slice(0, -1), name: `Operações ${st.sub}`, notes: [NOTES[st.sub]] })))),
    subtabs, tools, chartHost, body, foot);
  show(route.sub);

  return {
    onRoute(r) { if (takeSearch() || (r.sub || 'anuncios') !== st.sub) show(r.sub); },
    refresh() { table.draw(true); },
    onShow() { table.draw(true); },
  };
}
