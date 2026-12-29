// Monitor: a página de abertura. O que mudou no mercado, a lista de acompanhamento e os múltiplos por setor.
import { h, set, C, Table, block, extLink } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as L from '../live.js';
import { list, exportButtons } from '../caps.js';

const MNA_TAGS = new Set(['aquisicao', 'alienacao', 'fusao', 'controle', 'opa', 'fechamento', 'parceria', 'cade']);
const daysAgo = (n) => new Date(Date.now() - n * 864e5).toISOString().slice(0, 10);
const positive = (x) => (F.ok(x) && x > 0 && x < 1000 ? x : null);

export async function mount(el, ctx) {
  const [idx, meta, events, offers, hasDeals, hasPriv] = await Promise.all([S.companies(), S.meta(), S.events(), S.offers(), S.has('deals'), S.has('privadas')]);
  const deals = hasDeals ? (await S.deals()).list : null;
  const watch = list('watch'), mandatos = list('mandatos');
  const mna = events.filter((ev) => (ev.classe === 'FR' || ev.classe === 'CM') && ev.tags.some((t) => MNA_TAGS.has(t)));
  const body = h('div', { class: 'scroll' });
  const kpi = (l, v, d, href) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, l), h('div', { class: 'v' }, href ? h('a', { href, style: { color: 'inherit' } }, v) : v), d ? h('div', { class: 'd' }, d) : null);

  /* ---------------------------------------------------------------- indicadores */

  function kpis() {
    const quoted = idx.list.filter((e) => e.v && e.sit === 'A');
    const cap = F.sum(quoted.map((e) => e.v.cap));
    const d30 = daysAgo(30), d60 = daysAgo(60);
    const n30 = mna.filter((x) => x.dt >= d30).length, n60 = mna.filter((x) => x.dt >= d60 && x.dt < d30).length;
    const out = [
      kpi('Companhias abertas', F.int(meta.contagens.empresas), `${F.int(quoted.length)} com valor de mercado`, '#screener'),
      kpi('Valor de mercado somado', F.brlMil(cap), L.isOn() ? `último negócio ${F.dhm(S.live.last)}` : `cotações de ${F.date(meta.cobertura.cotacao)}`, '#screener'),
      kpi('Anúncios de M&A em 30 dias', F.int(n30), `${F.int(n60)} nos 30 dias anteriores`, '#operacoes'),
    ];
    if (deals) {
      const c30 = deals.filter((d) => d.dt >= d30).length, year = deals.filter((d) => d.dt >= `${new Date().getFullYear()}-01-01`).length;
      out.push(kpi('Atos de concentração em 30 dias', F.int(c30), `${F.int(year)} notificados no ano`, '#operacoes-cade'));
    }
    out.push(kpi('Fundos de participações', F.int(meta.contagens.fips), `${F.int(meta.contagens.gestoras)} gestoras`, '#investidores'));
    if (hasPriv) out.push(kpi('Empresas fechadas', F.int(meta.contagens.privadas), 'cadastro da Receita Federal', '#privadas'));
    return h('div', { class: 'kpis' }, out);
  }

  /* ---------------------------------------------------------------- pregão (só com as cotações do dia ligadas) */

  function pregao() {
    const lv = S.live;
    if (!L.isOn() || lv.last == null) return null;
    const day = F.spDay(lv.last);
    const rows = [];
    for (const e of idx.list) {
      if (e.sit !== 'A') continue;
      const tk = S.mainTicker(e), q = tk && lv.rows.get(tk);
      if (!q || q.d !== day || !(q.prev > 0)) continue;
      rows.push({ e, tk, px: q.px, chg: q.px / q.prev - 1, medio: (q.volavg || 0) * q.px, giro: (q.vol || 0) * q.px });
    }
    if (!rows.length) return null;
    const liquid = rows.filter((r) => r.medio >= 1e6);
    const BIG = 'Variação de 20% ou mais: pode refletir grupamento, desdobramento ou provento, e não só o pregão. Confira os anúncios da companhia.';
    const top = (list, key, dir) => [...list].sort((a, b) => dir * (b[key] - a[key])).slice(0, 8);
    const table = (list, last) => h('table', { class: 't' },
      h('thead', null, h('tr', null, h('th', null, 'Companhia'), h('th', { class: 'num' }, 'Último (R$)'), h('th', { class: 'num' }, 'Dia'), last ? h('th', { class: 'num' }, 'Giro') : null)),
      h('tbody', null, list.map((r) => h('tr', null,
        h('td', null, h('a', { href: `#empresa-${r.e.cd}`, title: r.e.razao }, r.e.nome), ' ', h('span', { class: 'tk' }, r.tk)),
        h('td', { class: 'num rep' }, F.num(r.px, 2)),
        h('td', { class: 'num ' + (r.chg < 0 ? 'neg' : 'calc'), title: Math.abs(r.chg) >= 0.2 ? BIG : null }, F.delta(r.chg), Math.abs(r.chg) >= 0.2 ? '*' : null),
        last ? h('td', { class: 'num calc' }, F.brl(r.giro, false)) : null))));
    const up = top(liquid, 'chg', 1), down = top(liquid, 'chg', -1), active = top(rows, 'giro', 1);
    const big = [...up, ...down, ...active].some((r) => Math.abs(r.chg) >= 0.2);
    const src = `Fonte: Google Finance, pela sua planilha. Último negócio às ${F.hm(lv.last)} de ${F.date(day)}` + (lv.delay ? `, com atraso de ${lv.delay} minutos.` : '.');
    return h('div', { class: 'cells c111' },
      block({ title: 'Maiores altas do pregão', unit: 'contra o fechamento anterior', flush: true, body: table(up),
        foot: 'Entre as ações com giro médio de R$ 1 milhão por dia ou mais.' + (big ? ' * Variação de 20% ou mais pode refletir grupamento, desdobramento ou provento: confira os anúncios.' : '') }),
      block({ title: 'Maiores baixas do pregão', unit: 'contra o fechamento anterior', flush: true, body: table(down), foot: src }),
      block({ title: 'Mais negociadas hoje', unit: 'giro em R$', flush: true, body: table(active, true),
        foot: 'Giro aproximado: quantidade negociada no dia vezes o último preço.' }));
  }

  /* ---------------------------------------------------------------- blocos */

  function feed() {
    const rows = mna.slice(0, 14);
    return block({
      title: 'Anúncios de M&A das companhias abertas', flush: true,
      body: h('table', { class: 't feed' }, h('tbody', null, rows.map((x) => h('tr', null,
        h('td', { class: 'd' }, F.dshort(x.dt)),
        h('td', { style: { width: '190px' } }, x.e ? h('a', { href: `#empresa-${x.e.cd}`, title: x.e.razao }, x.e.nome) : x.nome),
        h('td', { class: 'what' }, x.assunto || S.CLASSES[x.classe], ' ', h('span', { class: 'chips' }, x.tags.filter((t) => MNA_TAGS.has(t)).slice(0, 2).map((t) => h('span', { class: 'chip' }, S.TAGS[t] || t)))),
        h('td', { style: { width: '30px' } }, extLink(S.ipeUrl(x.link), 'Abrir o documento na CVM')))))),
      foot: ['Fonte: CVM, fatos relevantes e comunicados ao mercado. ', h('a', { href: '#operacoes' }, 'Ver todos')],
    });
  }

  const watchHost = h('div');
  function drawWatch() {
    const items = watch.values().map((w) => idx.byCd.get(+w.id) || idx.byCd.get(w.cd)).filter(Boolean);
    const lastOf = new Map(), on = L.isOn();
    for (const ev of mna) if (ev.e && !lastOf.has(ev.e.cd)) lastOf.set(ev.e.cd, ev);
    set(watchHost, block({
      title: 'Sua lista', unit: items.length ? F.unitLabel() : null, flush: true,
      body: items.length ? h('table', { class: 't' },
        h('thead', null, h('tr', null, h('th', null, 'Companhia'), on ? h('th', { class: 'num' }, 'Último (R$)') : null, on ? h('th', { class: 'num' }, 'Dia') : null,
          h('th', { class: 'num' }, 'Valor de mercado'), h('th', { class: 'num' }, 'EV/EBITDA'), h('th', null, 'Último anúncio'))),
        h('tbody', null, items.map((e) => { const ev = lastOf.get(e.cd), tk = S.mainTicker(e), q = tk ? S.quote(e, tk) : null, d = tk ? S.dayChange(tk) : null; return h('tr', null,
          h('td', null, h('a', { href: `#empresa-${e.cd}`, title: e.razao }, e.nome), ' ', h('span', { class: 'tk' }, tk || '')),
          on ? h('td', { class: 'num rep' }, q ? F.num(q.px, 2) : F.DASH) : null, on ? h('td', { class: 'num ' + (d < 0 ? 'neg' : 'calc') }, F.delta(d)) : null,
          h('td', { class: 'num calc' }, F.money(e.v?.cap)), h('td', { class: 'num calc' }, F.mult(e.v?.evebitda)),
          h('td', { class: 'muted', title: ev?.assunto || '' }, ev ? F.dshort(ev.dt) : F.DASH)); })))
        : h('div', { class: 'empty', style: { padding: '22px 14px' } }, h('b', null, 'Nada na sua lista ainda.'), 'Abra a ficha de uma companhia e use Acompanhar: ela passa a aparecer aqui, com valor de mercado e o último anúncio.'),
      foot: items.length ? 'Lista só sua; edite pela ficha de cada companhia.' : null,
    }));
  }

  function sectors() {
    const groups = new Map();
    for (const e of idx.list) if (e.sit === 'A' && e.v && e.setor) { if (!groups.has(e.setor)) groups.set(e.setor, []); groups.get(e.setor).push(e); }
    const rows = [...groups.entries()].filter(([, l]) => l.length >= 3).map(([setor, l]) => {
      // Mediana só com três observações ou mais (em bancos e seguradoras quase ninguém tem EBITDA ou valor da firma).
      const med = (f) => { const sx = F.stats(l.map(f)); return sx && sx.n >= 3 ? sx.med : null; };
      return { setor, n: l.length, cap: F.sum(l.map((e) => e.v.cap)), evebitda: med((e) => positive(e.v.evebitda)), evrec: med((e) => positive(e.v.evrec)), pl: med((e) => positive(e.v.pl)),
        pvp: med((e) => positive(e.v.pvp)), me: med((e) => e.me), g: med((e) => e.g), alav: med((e) => e.alav) };
    });
    const table = new Table({
      virtual: false, label: 'Múltiplos por setor', sort: { id: 'cap', dir: -1 }, rows,
      columns: [
        C.text('setor', 'Setor', (r) => r.setor, { width: 230 }),
        C.int('n', 'Cias.', (r) => r.n, { width: 54 }),
        C.money('cap', 'Valor de mercado', (r) => r.cap, { width: 116 }),
        C.mult('evebitda', 'EV/EBITDA', (r) => r.evebitda, { width: 84 }),
        C.mult('evrec', 'EV/Receita', (r) => r.evrec, { width: 84 }),
        C.mult('pl', 'P/L', (r) => r.pl, { width: 64 }),
        C.mult('pvp', 'P/VP', (r) => r.pvp, { width: 64 }),
        C.pct('me', 'Mg. EBITDA', (r) => r.me, { width: 86 }),
        C.pct('g', 'Cresc. receita', (r) => r.g, { width: 96 }),
        C.lev('alav', 'DL/EBITDA', (r) => r.alav, { width: 86 }),
      ],
    });
    return block({
      title: 'Múltiplos por setor', unit: `mediana das companhias listadas; valor de mercado em ${F.unitLabel()}`, flush: true,
      actions: exportButtons(() => ({ matrix: table.matrix(), kinds: table.kinds(), name: 'Múltiplos por setor',
        notes: [`Fonte: CVM. Medianas por setor entre companhias cotadas. ${L.stamp(meta.cobertura)}. Múltiplos negativos ficam fora.`] })),
      body: table.el,
      foot: `Setores com ao menos três companhias cotadas. ${L.stamp(meta.cobertura)}; resultados dos últimos doze meses; múltiplos negativos ficam fora da mediana.`,
    });
  }

  function recentDeals() {
    if (deals) {
      const rows = deals.slice(0, 12);
      return block({
        title: 'Atos de concentração notificados ao CADE', flush: true,
        body: h('table', { class: 't feed' }, h('tbody', null, rows.map((d) => h('tr', null,
          h('td', { class: 'd' }, F.dshort(d.dt)),
          h('td', { class: 'what' }, d.partes, d.setor ? h('div', { class: 'small muted' }, d.setor) : null),
          h('td', { style: { width: '30px' } }, extLink(S.https(d.url), 'Abrir o processo no CADE')))))),
        foot: ['Fonte: CADE. ', h('a', { href: '#operacoes-cade' }, 'Ver todos')],
      });
    }
    const rows = offers.ofertas.filter((o) => o.valor >= 200e6).slice(0, 12);
    return block({
      title: 'Ofertas públicas recentes', unit: 'R$', flush: true,
      body: h('table', { class: 't feed' }, h('tbody', null, rows.map((o) => h('tr', null,
        h('td', { class: 'd' }, F.dshort(o.dt)),
        h('td', { class: 'what' }, o.e ? h('a', { href: `#empresa-${o.e.cd}` }, o.e.nome) : F.title(o.emissor), h('div', { class: 'small muted' }, `${o.classe}, ${F.title(o.lider || '')}`)),
        h('td', { class: 'num rep', style: { width: '80px' } }, F.brl(o.valor, false)))))),
      foot: ['Fonte: CVM, ofertas de R$ 200 milhões ou mais. ', h('a', { href: '#ofertas' }, 'Ver todas')],
    });
  }

  const mandHost = h('div');
  function drawMandates() {
    const items = mandatos.values().sort((a, b) => String(b.em || '').localeCompare(String(a.em || '')));
    set(mandHost, block({
      title: 'Mandatos', flush: true,
      body: items.length ? h('table', { class: 't' }, h('tbody', null, items.slice(0, 8).map((m) => h('tr', null,
        h('td', null, h('a', { href: '#compradores', onclick: () => { ctx.session.mandato = m.id; } }, m.nome || 'Sem nome')),
        h('td', { class: 'muted' }, m.setor || ''), h('td', { class: 'muted', style: { width: '74px' } }, F.dshort(m.em))))))
        : h('div', { class: 'empty', style: { padding: '22px 14px' } }, h('b', null, 'Nenhum mandato aberto.'), 'Na aba Compradores você cria um mandato, monta a lista de potenciais compradores e acompanha o contato com cada um.'),
      foot: [h('a', { href: '#compradores' }, 'Abrir Compradores')],
    }));
  }

  function draw() {
    set(body, kpis(), pregao(),
      h('div', { class: 'cells c2' }, feed(), h('div', null, watchHost, mandHost)),
      h('div', { class: 'cells c2' }, sectors(), recentDeals()));
    drawWatch();
    drawMandates();
  }

  const offWatch = watch.onChange(drawWatch), offMand = mandatos.onChange(drawMandates);
  const quoteBtn = h('button', { class: 'btn', type: 'button', onclick: () => ctx.quotes() });
  const paintQuoteBtn = () => {
    const ph = L.state.phase;
    quoteBtn.hidden = ph === 'unavailable' || ph === 'idle';
    quoteBtn.textContent = ph === 'on' ? `Cotações do dia: ${F.dhm(S.live.last)}` : ph === 'starting' ? 'Lendo cotações…' : 'Ligar cotações do dia';
    quoteBtn.classList.toggle('on', ph === 'on');
  };
  const offLive = L.subscribe(paintQuoteBtn);
  paintQuoteBtn();
  set(el,
    h('header', { class: 'vh' }, h('h1', null, 'Monitor'),
      h('span', { class: 'meta' }, `Demonstrações até ${F.quarter(meta.cobertura.ultimo_trimestre)}, documentos até ${F.date(meta.cobertura.ultimo_evento)}.`),
      h('div', { class: 'act' }, quoteBtn, h('a', { class: 'btn', href: '#fontes' }, 'Fontes e método'))),
    body);
  draw();

  return {
    refresh() { draw(); },
    destroy() { offWatch(); offMand(); offLive(); },
  };
}
