// Ficha de uma gestora de fundos de participações: fundos, capital, safras e perfil dos cotistas.
import { h, set, C, Table, block, vizBlock, miniTable, empty } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as G from '../charts.js';
import { exportButtons } from '../caps.js';
import { COTISTAS, fundDrawer, baseDate } from './investidores.js';
import { dealsTable } from '../deals.js';

const short = (nome) => {
  const t = F.title(nome).replace(/\b(Ltda\.?|S\.?A\.?|S\/A|Eireli|Gestora De Recursos|Gestão De Recursos|Gestora de Recursos|Gestão de Recursos|Administração de Recursos|Investimentos|Asset Management|Serviços de Administração de Fundos)\b\.?/gi, '').replace(/\s+/g, ' ').trim();
  return (t || F.title(nome)).slice(0, 24);
};

export async function mount(el, ctx, route) {
  const db = await S.funds();
  const g = db.gBySlug.get(route.id);
  if (!g) {
    set(el, empty('Gestora não encontrada.', 'O endereço não corresponde a nenhuma gestora de FIP registrada na CVM. Procure pelo nome na aba Investidores.'));
    ctx.name(route.key, 'Gestora', '');
    return {};
  }
  const nome = F.title(g.nome);
  ctx.name(route.key, short(g.nome), nome);
  const funds = (db.byGestora.get(g.id) || []).slice().sort((a, b) => (b.ativo - a.ativo) || (b.pl || 0) - (a.pl || 0));
  const ativos = funds.filter((f) => f.ativo && !f.suspeito);
  const base = baseDate(funds.filter((f) => f.ativo)) || baseDate(funds);
  const body = h('div', { class: 'scroll', style: { position: 'relative' } });
  // Atos de concentração em que um fundo da casa é requerente; o bloco só existe se houver algum.
  const cadeSlot = h('div');
  S.has('deals').then(async (yes) => {
    if (!yes) return;
    const rows = (await S.deals()).byGestora.get(g.slug) || [];
    const tbl = dealsTable(el, ctx, rows, (p) => p.gid && S.gestoraSlug(p.gid) === g.slug, 30);
    if (tbl) set(cadeSlot, block({ title: 'Operações notificadas ao CADE por fundos da casa', unit: F.plural(rows.length, 'ato de concentração', 'atos de concentração'), body: tbl }));
  }).catch((err) => console.error(err));

  const kpi = (l, v, d) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, l), h('div', { class: 'v' }, v), d ? h('div', { class: 'd' }, d) : null);
  const called = F.ok(g.integ) && g.comp > 0 ? g.integ / g.comp : null;

  const table = new Table({
    virtual: false, label: `Fundos de ${nome}`, sort: null,
    rowClass: (f) => (f.ativo ? '' : 'dim'),
    onOpen: (f) => fundDrawer(el, f, g),
    columns: [
      C.text('nome', 'Fundo', (f) => F.title(f.nome), { width: 400, cell: (f) => [h('a', { href: `#${route.key}`, title: f.nome, onclick: (ev) => { ev.preventDefault(); fundDrawer(el, f, g); } }, F.title(f.nome)),
        f.suspeito ? h('span', { class: 'chip warn', style: { marginLeft: '6px' }, title: 'Valor fora do plausível no informe; fora dos totais' }, 'conferir') : null] }),
      C.text('tipo', 'Tipo', (f) => f.tipo, { width: 130 }),
      C.text('sit', 'Situação', (f) => (f.ativo ? 'Em funcionamento' : 'Encerrado'), { width: 120 }),
      C.brl('pl', 'Patrimônio', (f) => f.pl, { rep: true, width: 100 }),
      C.brl('comp', 'Comprometido', (f) => f.comp, { rep: true, width: 108 }),
      C.brl('integ', 'Integralizado', (f) => f.integ, { rep: true, width: 104 }),
      C.brl('chamar', 'A chamar', (f) => f.chamar, { rep: true, width: 92 }),
      C.int('cotistas', 'Cotistas', (f) => f.cotistas, { rep: true, width: 72 }),
      C.int('desde', 'Desde', (f) => f.desde, { width: 60, text: (f) => f.desde ?? F.DASH }),
      C.date('dt', 'Informe', (f) => f.dt, { width: 84 }),
    ],
    rows: funds,
  });

  // Safras: capital comprometido dos fundos pelo ano de início.
  const years = [...new Set(funds.map((f) => f.desde).filter(Boolean))].sort();
  const span = years.length ? Array.from({ length: years[years.length - 1] - years[0] + 1 }, (_, i) => years[0] + i) : [];
  const byYear = (key) => span.map((y) => F.sum(funds.filter((f) => f.desde === y && !f.suspeito).map((f) => f[key])));
  const count = span.map((y) => funds.filter((f) => f.desde === y).length);

  const totalPl = F.sum(ativos.map((f) => f.pl)) || 0;
  const tipos = [...new Set(ativos.map((f) => f.tipo))].map((t) => ({ name: t, value: F.sum(ativos.filter((f) => f.tipo === t).map((f) => f.pl)) })).sort((a, b) => b.value - a.value);
  const cot = COTISTAS.map(([k, name]) => ({ name, value: totalPl > 0 ? F.sum(ativos.map((f) => (f[k] || 0) * (f.pl || 0))) / totalPl : 0 })).filter((p) => p.value > 0.5);

  set(body,
    h('div', { class: 'kpis' },
      kpi('Fundos em funcionamento', F.int(g.fundos), `${F.int(g.fundos_hist)} já geridos`),
      kpi('Patrimônio líquido', F.brl(g.pl), base ? `informes até ${F.date(base)}` : null),
      kpi('Capital comprometido', F.brl(g.comp), called != null ? `${F.pct(called, 0)} integralizado` : null),
      kpi('Capital a chamar', F.brl(g.chamar), 'comprometido e ainda não investido'),
      kpi('Primeiro fundo', g.desde ?? F.DASH, g.tipo ? `predomina ${g.tipo.toLowerCase()}` : null)),
    h('div', { class: 'cells c2' },
      span.length > 1 ? vizBlock({ title: 'Capital comprometido por safra', unit: 'R$, pelo ano de início do fundo',
        chart: () => G.columns({ labels: span.map(String), series: [{ name: 'Capital comprometido', values: byYear('comp') }], height: 210, fmt: F.axis, tipFmt: (v) => F.brl(v), label: 'Capital comprometido por safra' }),
        table: () => miniTable(['Ano de início', 'Fundos', 'Comprometido', 'Integralizado'], span.map((y, i) => [String(y), F.int(count[i]), F.brl(byYear('comp')[i], false), F.brl(byYear('integ')[i], false)]).reverse()),
        foot: 'Fonte: CVM. Fundos encerrados entram com o último informe que entregaram.' })
        : block({ title: 'Capital comprometido por safra', body: h('div', { class: 'empty', style: { padding: '18px 4px' } }, 'Só há um ano de início entre os fundos desta gestora.') }),
      block({ title: 'Onde está o patrimônio', unit: 'fundos em funcionamento',
        body: [tipos.length ? h('div', null, h('div', { class: 'small muted', style: { marginBottom: '6px' } }, 'Por tipo de fundo'), G.segbar({ parts: tipos, fmt: (v) => F.brl(v, false), label: 'Patrimônio por tipo de fundo' })) : null,
          cot.length ? h('div', { style: { marginTop: '18px' } }, h('div', { class: 'small muted', style: { marginBottom: '6px' } }, 'Por tipo de cotista, ponderado pelo patrimônio'), G.segbar({ parts: cot, fmt: (v) => F.pct(v / 100, 0), label: 'Cotistas por tipo' })) : null,
          !tipos.length ? h('div', { class: 'empty', style: { padding: '18px 4px' } }, 'Nenhum fundo em funcionamento com informe recente.') : null],
        foot: 'Fonte: CVM, informes dos FIPs.' })),
    block({ title: 'Fundos', unit: 'R$ milhões', flush: true, body: table.el,
      foot: 'Clique no nome para ver a ficha do fundo. A carteira de investidas dos FIPs não é divulgada em dados estruturados; para chegar às empresas, cruze o nome do fundo com os acionistas no formulário de referência e com o quadro de sócios na aba Privadas.' }),
    cadeSlot);

  set(el,
    h('header', { class: 'vh' }, h('h1', null, nome),
      h('span', { class: 'meta' }, g.cnpj ? `CNPJ ${F.cnpj(g.cnpj)}` : 'Gestor registrado na CVM'),
      h('div', { class: 'act' },
        h('a', { class: 'btn', href: '#investidores' }, 'Todas as gestoras'),
        exportButtons(() => ({ matrix: table.matrix(), kinds: table.kinds(), name: `Fundos ${short(g.nome)}`, notes: [`Fonte: CVM, informes dos FIPs até ${F.date(base)}. Valores em R$ milhões.`] })))),
    body);

  return { refresh() { table.draw(true); } };
}
