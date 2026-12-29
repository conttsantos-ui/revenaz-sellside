// Impacto: o que a compra de uma empresa de porte médio faz com cada companhia listada que poderia comprá-la.
// À esquerda, as premissas (alvo, preço, forma de pagamento); à direita, as compradoras com peso, alavancagem,
// lucro por ação, preço máximo que não dilui e gatilhos societários. A conta está em ../impacto.js.
import { h, set, C, Table, block, sheet, drawer, facts, multiFilter, toggle, nextId, audMark, debounce } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as L from '../live.js';
import * as G from '../charts.js';
import * as I from '../impacto.js';
import { exportButtons, list } from '../caps.js';
import { mandatos, compradores, addBuyerButton, inMandate } from '../mandatos.js';

const DIV = { mil: 1, mi: 1e3, bi: 1e6 };
const MESES = 36;
const GATILHO = { age: 'Assembleia', recesso: 'Retirada', cade: 'CADE' };
const NOME = { age: 'Assembleia da compradora', recesso: 'Preço acima das referências', cade: 'Notificação ao CADE' };
const positive = (x) => (F.ok(x) && x > 0 && x < 1000 ? x : null);
const tone = (v) => (F.ok(v) && v < 0 ? 'neg' : 'calc');
const pctl = (sorted, p) => { const i = (sorted.length - 1) * p, lo = Math.floor(i), hi = Math.ceil(i); return sorted[lo] + (sorted[hi] - sorted[lo]) * (i - lo); };
const seed = () => ({
  alvo: { nome: '', cd: null, setor: null, rec: null, ebitda: null, ll: null, dl: null, pl: null },
  by: 'mult', mult: null, ev: null, stake: 1, fCash: 0.5, fShares: 0,
  cdi: null, spread: 0.02, cashPct: 1, tax: 0.34, syn: 0, ceiling: 3, cadeMaior: I.CADE_MAIOR, cadeMenor: I.CADE_MENOR, desc: 0,
});
const NUMS = ['mult', 'ev', 'stake', 'fCash', 'fShares', 'cdi', 'spread', 'cashPct', 'tax', 'syn', 'ceiling', 'cadeMaior', 'cadeMenor', 'desc'];
const ALVO_NUMS = ['rec', 'ebitda', 'll', 'dl', 'pl'];

export async function mount(el, ctx) {
  const [idx, meta, hasDeals, hasMacro] = await Promise.all([S.companies(), S.meta(), S.has('deals'), S.has('macro')]);
  const mac = hasMacro ? await S.macro() : null;
  const cdiUlt = mac?.byId.get('cdi')?.ult || null;                   // [aaaa-mm-dd, % a.a.]
  const M = mandatos(), B = compradores(), config = list('config');
  const st = seed();
  const ui = { tab: 'compradoras', setores: new Set(), q: '', mid: '', cabe: false, refSetor: null, open: null, touched: false, loaded: false };
  const acq = new Map(), atos = new Map();
  let secBtn = null, dr = null, swapping = false;
  // O filtro de setores guarda o conjunto que recebeu: o conteúdo muda sempre no mesmo conjunto.
  const setSectors = (arr) => { ui.setores.clear(); for (const x of arr) ui.setores.add(x); secBtn?.repaint(); };

  /* ---------------------------------------------------------------- cenário */

  const cdi = () => st.cdi ?? (cdiUlt ? cdiUlt[1] / 100 : null);
  // Alvo listado: junta o valor do capital pela cotação média de 90 dias da B3 (dado da base, fora do cenário salvo).
  const listed = () => (st.alvo.cd != null ? idx.byCd.get(st.alvo.cd) : null);
  const target = () => { const e = listed(); return e && F.ok(e.cap90) ? { ...st.alvo, cap90: e.cap90 } : st.alvo; };
  const ev = () => (st.by === 'mult' ? (F.ok(st.mult) && F.ok(st.alvo.ebitda) && st.alvo.ebitda > 0 ? st.mult * st.alvo.ebitda : null) : st.ev);
  const terms = () => {
    const c = cdi();
    return { ev: ev(), stake: st.stake, fCash: st.fCash, fShares: st.fShares, debtCost: c != null ? c + (st.spread || 0) : null, cashYield: c != null ? c * (st.cashPct ?? 1) : null,
      tax: st.tax ?? 0.34, syn: st.syn || 0, ceiling: st.ceiling ?? 3, cadeMaior: st.cadeMaior ?? I.CADE_MAIOR, cadeMenor: st.cadeMenor ?? I.CADE_MENOR };
  };
  // Giro médio diário em R$ mil: o oficial da B3 (63 pregões, todas as classes); sem ele, o da planilha de cotações do dia.
  const adtv = (e) => {
    if (e.giro > 0) return { v: e.giro / 1e3, src: 'B3, 63 pregões' };
    const tk = S.mainTicker(e), l = tk ? S.live.rows.get(tk) : null;
    return l && l.volavg > 0 && l.px > 0 ? { v: (l.volavg * l.px) / 1e3, src: 'Google Finance' } : null;
  };

  let all = [];
  function compute() {
    const a = target(), t = terms(), d = I.deal(a, t);
    all = idx.list.filter((e) => e.sit === 'A' && e.tks.length && e.cd !== a.cd).map((e) => {
      const b = I.buyerOf(e);
      return { e, b, x: d ? I.impact(b, a, t) : null, g: d ? I.triggers(b, a, t) : [], acq: acq.get(e.cd) || 0, atos: atos.get(e.cd) || 0,
        folego: b.geral && F.ok(b.dl) && F.ok(b.ebitda) && b.ebitda > 0 ? t.ceiling * b.ebitda - b.dl : null };
    });
    return d;
  }

  // Cenário guardado entre visitas, junto das outras listas de quem usa o terminal.
  const clean = (d) => {
    const out = seed();
    if (!d || typeof d !== 'object') return out;
    for (const k of NUMS) if (typeof d[k] === 'number' && Number.isFinite(d[k])) out[k] = d[k];
    out.by = d.by === 'ev' ? 'ev' : 'mult';
    const a = d.alvo && typeof d.alvo === 'object' ? d.alvo : {};
    out.alvo.nome = typeof a.nome === 'string' ? a.nome.slice(0, 120) : '';
    out.alvo.setor = typeof a.setor === 'string' && idx.setores.includes(a.setor) ? a.setor : null;
    out.alvo.cd = Number.isInteger(a.cd) && idx.byCd.has(a.cd) ? a.cd : null;
    for (const k of ALVO_NUMS) out.alvo[k] = typeof a[k] === 'number' && Number.isFinite(a[k]) ? a[k] : null;
    return out;
  };
  const save = debounce(() => { if (ui.loaded) config.put('impacto', { ...st, alvo: { ...st.alvo }, em: new Date().toISOString().slice(0, 10) }); }, 900);

  /* ---------------------------------------------------------------- células de premissa */

  const paints = [];                                                 // o que se atualiza sem refazer as células (para não tirar o foco de quem digita)
  // kind: 'money' (guardado em R$ mil, mostrado na unidade da página), 'mi' (R$ mil, sempre em R$ milhões), 'pct' (fração), 'x' (vezes)
  function cell(label, kind, get, put, o = {}) {
    const dec = o.dec ?? (kind === 'money' ? (F.prefs.unit === 'mil' ? 0 : 1) : kind === 'mi' ? 0 : 1);
    const show = () => { const v = get(); return !F.ok(v) ? '' : F.num(kind === 'money' ? v / DIV[F.prefs.unit] : kind === 'mi' ? v / 1e3 : kind === 'pct' ? v * 100 : v, dec); };
    const inp = h('input', { class: 'cellin', inputmode: 'decimal', value: show(), placeholder: o.placeholder || 'digite', 'aria-label': label, title: o.title || null });
    inp.addEventListener('change', () => {
      let x = F.parse(inp.value.replace(/[%x]/gi, ''));
      if (x != null && o.min != null) x = Math.max(o.min, x);
      if (x != null && o.max != null) x = Math.min(o.max, x);
      put(x == null ? (o.empty ?? null) : kind === 'money' ? x * DIV[F.prefs.unit] : kind === 'mi' ? x * 1e3 : kind === 'pct' ? x / 100 : x);
      changed();
    });
    inp.addEventListener('keydown', (ev_) => { if (ev_.key === 'Enter') inp.blur(); });
    paints.push(() => { if (document.activeElement !== inp) inp.value = show(); });
    return inp;
  }
  const calc = (text, cls = 'num calc') => { const td = h('td', { class: cls }); paints.push(() => { const v = text(); td.textContent = v; td.classList.toggle('neg', typeof v === 'string' && v.startsWith('(')); }); return td; };
  const wrap = (x) => (!x ? h('td') : x.tagName === 'TD' ? x : h('td', { style: { padding: 0 } }, x));
  const row = (label, c2, c3, o = {}) => h('tr', { class: o.cls || null }, h('th', { class: 'lbl', scope: 'row', title: o.title || label }, label), wrap(c2), wrap(c3));
  const grid = (rows, w2 = 86, w3 = 92) => h('table', { class: 't model', style: { tableLayout: 'fixed' } },
    h('colgroup', null, h('col'), h('col', { style: { width: w2 + 'px' } }), h('col', { style: { width: w3 + 'px' } })), h('tbody', null, rows));

  function fillFrom(e) {
    Object.assign(st.alvo, { nome: e.nome, cd: e.cd, setor: e.setor || null, rec: e.rec, ebitda: e.tpl === 'g' ? e.ebitda : null, ll: e.llc, dl: e.tpl === 'g' ? e.dl : null, pl: e.plc });
    if (e.v?.ev != null && ev() == null) { st.by = 'ev'; st.ev = e.v.ev; }
    if (e.setor) setSectors([e.setor]);
    ui.touched = true;
    drawAll(); save();
  }

  function leftColumn() {
    paints.length = 0;
    const a = st.alvo, money = (v) => (F.ok(v) ? F.money(v) : F.DASH);
    const nome = h('input', { class: 'cellin', style: { textAlign: 'left' }, value: a.nome || '', placeholder: 'Nome do alvo (a empresa do mandato)', 'aria-label': 'Nome do alvo' });
    nome.addEventListener('change', () => {
      a.nome = nome.value.trim().slice(0, 120);
      if (a.cd != null && idx.byCd.get(a.cd)?.nome !== a.nome) a.cd = null;   // outro nome, outra empresa: deixa de ser a listada
      changed();
    });
    const setor = h('select', { class: 'cellin', style: { textAlign: 'left', padding: '0 2px' }, 'aria-label': 'Setor do alvo na bolsa',
      onchange: () => { a.setor = setor.value || null; setSectors(a.setor ? [a.setor] : []); ui.refSetor = null; changed(); } },
      h('option', { value: '' }, 'Setor na bolsa'), idx.setores.map((s) => h('option', { value: s }, s)));
    setor.value = a.setor || '';
    const pickId = nextId('dl');
    const pick = h('input', { class: 'inp', list: pickId, placeholder: 'Preencher com uma companhia aberta', 'aria-label': 'Preencher o alvo com os números de uma companhia aberta', style: { flex: '1 1 auto', minWidth: 0 } });
    pick.addEventListener('change', () => { const e = idx.byTicker.get(pick.value.trim().toUpperCase()) || S.searchCompanies(idx, pick.value, 1)[0]; if (e) fillFrom(e); });
    const ms = M.values().filter((m) => m.alvo?.nome);
    const fromMandate = ms.length ? h('select', { class: 'inp', 'aria-label': 'Usar o alvo de um mandato', style: { flex: '0 1 150px', minWidth: 0 }, onchange: (ev_) => {
      const m = M.get(ev_.target.value);
      if (!m) return;
      const e = m.alvo.tipo === 'cvm' ? idx.byCd.get(+m.alvo.ref) : null;
      ui.mid = m.id;
      if (e) { fillFrom(e); return; }
      Object.assign(a, { nome: m.alvo.nome, cd: null, setor: m.setor && idx.setores.includes(m.setor) ? m.setor : a.setor });
      if (a.setor) setSectors([a.setor]);
      ui.touched = true; drawAll(); save();
    } }, h('option', { value: '' }, 'Alvo de um mandato'), ms.map((m) => h('option', { value: m.id }, m.nome || m.alvo.nome))) : null;
    const clear = h('button', { class: 'btn sm bare', type: 'button', onclick: () => { Object.assign(st, seed()); setSectors([]); ui.refSetor = null; ui.touched = true; drawAll(); save(); } }, 'Limpar');

    const alvo = block({ title: 'Alvo', unit: F.unitLabel(), flush: true, actions: clear,
      body: [h('datalist', { id: pickId }, idx.list.filter((e) => e.sit === 'A' && e.tks.length).map((e) => h('option', { value: e.tks[0] }, e.nome))),
        grid([
          h('tr', null, h('td', { colspan: 3, style: { padding: 0 } }, nome)),
          h('tr', null, h('td', { colspan: 3, style: { padding: 0 } }, setor)),
          row('Receita líquida', cell('Receita líquida do alvo', 'money', () => a.rec, (v) => { a.rec = v; })),
          row('EBITDA', cell('EBITDA do alvo', 'money', () => a.ebitda, (v) => { a.ebitda = v; }), calc(() => (F.ok(a.ebitda) && a.rec > 0 ? F.pct(a.ebitda / a.rec) + ' mg.' : ''), 'num muted')),
          row('Lucro líquido', cell('Lucro líquido do alvo', 'money', () => a.ll, (v) => { a.ll = v; })),
          row('Dívida líquida', cell('Dívida líquida do alvo', 'money', () => a.dl, (v) => { a.dl = v; }, { title: 'Dívida menos caixa; negativa quando o caixa é maior' }),
            calc(() => (F.ok(a.dl) && a.ebitda > 0 ? F.lev(a.dl / a.ebitda) : ''), 'num muted')),
          row('Patrimônio líquido', cell('Patrimônio líquido do alvo', 'money', () => a.pl, (v) => { a.pl = v; })),
          (() => {  // só aparece para alvo listado com fechamentos da B3
            const tr = row('Mercado, média de 90 dias', null, calc(() => (F.ok(listed()?.cap90) ? F.money(listed().cap90) : '')),
              { title: 'Valor de mercado do alvo listado pela cotação média de 90 dias na B3, ponderada pelo volume: a referência da alínea a do inciso II do art. 256 da Lei 6.404.' });
            paints.push(() => { tr.hidden = !F.ok(listed()?.cap90); });
            return tr;
          })(),
        ]),
        h('div', { style: { padding: '8px 12px', display: 'flex', gap: '6px' } }, pick, fromMandate)],
      foot: 'Células amarelas: números do alvo nos últimos doze meses. Dívida líquida negativa quando o caixa supera a dívida.' });

    const d = () => I.deal(target(), terms());
    const multIn = cell('Valor da firma sobre EBITDA do alvo', 'x', () => (st.by === 'mult' ? st.mult : d()?.mult ?? null), (v) => { st.by = 'mult'; st.mult = v; }, { min: 0 });
    const evIn = cell('Valor da firma de 100% do alvo', 'money', () => ev(), (v) => { st.by = 'ev'; st.ev = v; }, { min: 0 });
    const preco = block({ title: 'Preço e pagamento', unit: F.unitLabel(), flush: true,
      body: grid([
        row('EV / EBITDA', multIn, calc(() => 'vezes', 'num muted')),
        row('Valor da firma (100%)', evIn),
        row('(−) Dívida líquida do alvo', null, calc(() => (d() ? money(-(F.ok(a.dl) ? a.dl : 0)) : F.DASH))),
        row('Valor do capital (100%)', null, calc(() => money(d()?.eq100)), { cls: 'sub' }),
        row('Fatia comprada', cell('Fatia do capital comprada, em %', 'pct', () => st.stake, (v) => { st.stake = v ?? 1; }, { min: 1, max: 100, dec: 0 }), calc(() => '%', 'num muted')),
        row('Preço pela fatia', null, calc(() => money(d()?.price)), { cls: 'tot' }),
        row('Pago em caixa', cell('Parte do preço paga em caixa, em %', 'pct', () => st.fCash, (v) => { st.fCash = v ?? 0; st.fShares = Math.min(st.fShares, 1 - st.fCash); }, { min: 0, max: 100, dec: 0, empty: 0 }),
          calc(() => money(d()?.cash))),
        row('Pago em ações', cell('Parte do preço paga em ações da compradora, em %', 'pct', () => st.fShares, (v) => { st.fShares = v ?? 0; st.fCash = Math.min(st.fCash, 1 - st.fShares); }, { min: 0, max: 100, dec: 0, empty: 0 }),
          calc(() => money(d()?.shares))),
        row('Pago com dívida nova', calc(() => F.num(Math.max(0, 1 - st.fCash - st.fShares) * 100, 0)), calc(() => money(d()?.debt)), { title: 'O que não é caixa nem ação: 100% menos os dois' }),
      ]),
      foot: 'Digite o múltiplo ou o valor da firma: um calcula o outro. Percentuais do pagamento em % do preço; a dívida nova é o que sobra.' });

    const premissas = block({ title: 'Premissas', flush: true,
      body: grid([
        row('CDI', cell('CDI, em % ao ano', 'pct', () => cdi(), (v) => { st.cdi = v; }, { min: 0, max: 100, dec: 2, placeholder: cdiUlt ? F.num(cdiUlt[1], 2) : 'digite' }), calc(() => '% a.a.', 'num muted'),
          { title: cdiUlt ? `Banco Central, ${F.date(cdiUlt[0])}; digite outro valor para simular` : 'Digite a taxa' }),
        row('Spread da dívida nova', cell('Spread da dívida nova sobre o CDI, em pontos percentuais', 'pct', () => st.spread, (v) => { st.spread = v ?? 0; }, { min: 0, max: 50, dec: 2, empty: 0 }), calc(() => 'p.p.', 'num muted')),
        row('Custo da dívida nova', null, calc(() => (terms().debtCost != null ? F.pct(terms().debtCost, 2) : F.DASH))),
        row('Caixa rende', cell('Rendimento do caixa da compradora, em % do CDI', 'pct', () => st.cashPct, (v) => { st.cashPct = v ?? 1; }, { min: 0, max: 200, dec: 0 }), calc(() => '% do CDI', 'num muted')),
        row('Imposto sobre o lucro', cell('Imposto de renda e contribuição social, em %', 'pct', () => st.tax, (v) => { st.tax = v ?? 0.34; }, { min: 0, max: 60, dec: 0 }), calc(() => '%', 'num muted'),
          { title: 'Imposto de renda (25%) e contribuição social (9%) das empresas em geral' }),
        row('Sinergias por ano', cell('Sinergias anuais antes do imposto', 'money', () => st.syn, (v) => { st.syn = v ?? 0; }, { empty: 0 }), calc(() => F.unitShort(), 'num muted'), { title: 'Ganho anual antes do imposto; entra no lucro, não no EBITDA da alavancagem' }),
        row('Teto de DL / EBITDA', cell('Teto de dívida líquida sobre EBITDA depois da compra, em vezes', 'x', () => st.ceiling, (v) => { st.ceiling = v ?? 3; }, { min: 0, max: 20 }), calc(() => 'vezes', 'num muted')),
        row('Piso do CADE, grupo maior', cell('Piso de faturamento do grupo maior para notificação ao CADE, em R$ milhões', 'mi', () => st.cadeMaior, (v) => { st.cadeMaior = v ?? I.CADE_MAIOR; }, { min: 0 }), calc(() => 'R$ mi', 'num muted')),
        row('Piso do CADE, outro grupo', cell('Piso de faturamento do outro grupo para notificação ao CADE, em R$ milhões', 'mi', () => st.cadeMenor, (v) => { st.cadeMenor = v ?? I.CADE_MENOR; }, { min: 0 }), calc(() => 'R$ mi', 'num muted')),
      ], 76, 102),
      foot: [cdiUlt ? `CDI: Banco Central, ${F.date(cdiUlt[0])}. ` : '', 'Spread, rendimento do caixa, imposto, sinergias e teto são premissas suas. Pisos do CADE: Portaria Interministerial 994/2012; há proposta de aumento em estudo.'] });
    set(left, alvo, preco, premissas);
    for (const p of paints) p();
  }

  /* ---------------------------------------------------------------- compradoras */

  const trigCell = (r) => (r.g.some((t) => t.on) ? h('span', { class: 'chips' }, r.g.filter((t) => t.on).map((t) => h('span', { class: 'chip warn' }, GATILHO[t.id]))) : r.x ? h('span', { class: 'faint' }, 'nenhum') : F.DASH);
  const epsText = (r) => (!r.x ? F.DASH : r.x.eps != null ? F.delta(r.x.eps, Math.abs(r.x.eps) < 0.001 ? 2 : 1) : F.ok(r.b.ll) && r.b.ll <= 0 ? 'n.s.' : F.DASH);
  const columns = () => [
    C.text('nome', 'Compradora', (r) => r.e.nome, { width: 214, cell: (r) => [h('a', { href: `#empresa-${r.e.cd}`, title: r.e.razao }, r.e.nome), audMark(r.e)] }),
    C.text('tk', 'Código', (r) => S.mainTicker(r.e) || '', { width: 66, cls: () => 'tk' }),
    C.text('setor', 'Setor', (r) => r.e.setor || '', { width: 150 }),
    C.money('cap', 'Valor de mercado', (r) => r.b.cap, { width: 108 }),
    C.mult('evebitda', 'EV/EBITDA', (r) => r.e.v?.evebitda ?? null, { width: 80, title: 'Múltiplo em que a compradora negocia hoje' }),
    C.mult('pl', 'P/L', (r) => r.e.v?.pl ?? null, { width: 62, title: 'Preço sobre lucro da compradora: até esse múltiplo, pagar em ações não dilui' }),
    C.pct('pcap', 'Preço ÷ valor de mercado', (r) => r.x?.pCap ?? null, { width: 142, title: 'Preço da fatia sobre o valor de mercado da compradora' }),
    C.pct('ppl', 'Preço ÷ patrimônio', (r) => r.x?.pPl ?? null, { width: 116, title: 'A partir de 10% do patrimônio líquido da compradora, o preço é investimento relevante (Lei 6.404, art. 247)' }),
    C.lev('lev0', 'DL/EBITDA hoje', (r) => (r.x ? r.x.lev0 : r.e.alav), { width: 100 }),
    C.lev('levpf', 'DL/EBITDA depois', (r) => r.x?.levPf ?? null, { width: 112, title: 'Dívida líquida da compradora mais caixa usado, dívida nova e dívida do alvo, sobre o EBITDA somado (sem sinergias)',
      cls: (r) => (r.x && r.x.levPf != null && r.x.levPf > terms().ceiling ? 'neg' : 'calc') }),
    C.money('room', 'Folga até o teto', (r) => (r.x ? r.x.room : r.folego), { width: 110, title: 'Quanto de dívida líquida ainda cabe até o teto depois desta compra; entre parênteses, quanto passa do teto' }),
    { id: 'eps', label: 'Lucro por ação', align: 'r', width: 100, kind: 'pct', get: (r) => r.x?.eps ?? null, text: epsText, cls: (r) => tone(r.x?.eps),
      title: 'Variação do lucro por ação da compradora com esta compra: lucro do alvo e sinergias, menos o custo do pagamento, sobre as ações de antes e as novas' },
    C.mult('multmax', 'Múltiplo máximo', (r) => r.x?.multMax ?? null, { width: 108, title: 'EV/EBITDA do alvo até o qual o lucro por ação da compradora não cai, mantida a forma de pagamento' }),
    C.money('arb', 'Arbitragem de múltiplo', (r) => r.x?.arb ?? null, { width: 136, title: 'EBITDA comprado, avaliado ao múltiplo em que a compradora negocia, menos o que se pagou por ele. Supõe que o mercado mantenha o múltiplo da compradora' }),
    { id: 'gat', label: 'Gatilhos', width: 190, kind: 'text', get: (r) => r.g.filter((t) => t.on).length || null, cell: trigCell, exp: (r) => r.g.filter((t) => t.on).map((t) => GATILHO[t.id]).join(', '),
      title: 'Triagem pelos números: assembleia da compradora e direito de retirada (Lei 6.404, art. 256) e notificação ao CADE (Lei 12.529, art. 88)' },
    C.int('acq', 'Aquisições', (r) => r.acq, { width: 84, title: `Fatos relevantes e comunicados sobre aquisições nos últimos ${MESES} meses`, text: (r) => (r.acq ? F.int(r.acq) : F.DASH) }),
    ...(hasDeals ? [C.int('atos', 'Atos no CADE', (r) => r.atos, { width: 96, title: 'Atos de concentração desde 2015 em que a companhia aparece como requerente', text: (r) => (r.atos ? F.int(r.atos) : F.DASH) })] : []),
  ];
  const table = new Table({ columns: columns(), rows: [], sort: { id: 'cap', dir: -1 }, label: 'Compradoras listadas', openOnClick: true, onOpen: (r) => openBuyer(r),
    empty: 'Nenhuma companhia para os filtros atuais.' });

  const inList = (r) => !ui.mid || inMandate(ui.mid, 'cvm', r.e.cd);
  const fits = (r) => { const room = r.x ? r.x.room : r.folego; return room != null && room >= 0; };      // sem EBITDA ou dívida líquida (bancos), não entra
  const visible = () => all.filter((r) => (!ui.setores.size || ui.setores.has(r.e.setor)) && (!ui.q || r.e.k.includes(ui.q) || r.e.kt.some((t) => t.startsWith(ui.q)))
    && inList(r) && (!ui.cabe || fits(r)));

  function kpis(d, rows) {
    if (!d) {
      return h('div', { class: 'empty', style: { padding: '12px 20px', maxWidth: 'none', borderBottom: '1px solid var(--grid)' } },
        h('b', null, 'Informe o alvo e o preço para ver o impacto em cada compradora.'),
        'Bastam EBITDA, dívida líquida e o múltiplo (ou o valor da firma). Lucro e patrimônio do alvo completam o lucro por ação e os gatilhos. Enquanto isso, a tabela mostra as compradoras como estão hoje.');
    }
    const kpi = (label, value, sub) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, label), h('div', { class: 'v calc' }, value), h('div', { class: 'd' }, sub || '\u00a0'));
    const withRoom = rows.filter((r) => r.x?.room != null), fits = withRoom.filter((r) => r.x.room >= 0).length;
    const withEps = rows.filter((r) => r.x?.eps != null), up = withEps.filter((r) => r.x.eps > 0).length;
    const mm = F.stats(rows.map((r) => r.x?.multMax).filter(F.ok));
    const nAge = rows.filter((r) => r.g.some((t) => (t.id === 'age' || t.id === 'recesso') && t.on)).length, nCade = rows.filter((r) => r.g.some((t) => t.id === 'cade' && t.on)).length;
    return h('div', { class: 'kpis' },
      kpi('Preço pela fatia', F.brlMil(d.price), `${d.mult != null ? F.mult(d.mult) + ' o EBITDA; ' : ''}${F.pct(d.stake, 0)} do capital`),
      kpi('Pagam dentro do teto', withRoom.length ? `${F.int(fits)} de ${F.int(withRoom.length)}` : F.DASH, `DL/EBITDA depois de até ${F.mult(terms().ceiling)}`),
      kpi('Lucro por ação sobe', withEps.length ? `${F.int(up)} de ${F.int(withEps.length)}` : F.DASH, withEps.length ? 'com este preço e este pagamento' : 'informe o lucro do alvo'),
      kpi('Múltiplo que não dilui', mm ? F.mult(mm.med) : F.DASH, mm ? (mm.max - mm.min < 0.05 ? 'igual para todas: não há ações no pagamento' : `mediana; de ${F.mult(mm.min)} a ${F.mult(mm.max)}`) : 'informe o lucro do alvo'),
      kpi('Exigem assembleia', F.int(nAge), 'art. 256 da Lei das S.A.'),
      kpi('Notificam o CADE', F.int(nCade), 'pelos pisos de faturamento'));
  }

  /* ---------------------------------------------------------------- ficha de uma compradora */

  function trigText(t, r, d) {
    const e = r.e, a = target(), tt = terms();
    if (t.why === 'minoritaria') return 'Fatia de até 50% não é compra de controle pelos números informados, e o art. 256 da Lei 6.404 trata de compra de controle. O controle também pode vir por acordo de acionistas: conferir.';
    if (t.id === 'age') {
      if (t.on == null) return 'Sem patrimônio líquido positivo da compradora para comparar com o preço.';
      return t.on ? `O preço equivale a ${F.pct(t.share)} do patrimônio líquido da compradora. A partir de 10% é investimento relevante (Lei 6.404, art. 247, parágrafo único, a), e a compra do controle depende de `
        + 'assembleia geral da compradora, convocada para isso, com laudo de avaliação (art. 256, I e § 1º).'
        : `O preço equivale a ${F.pct(t.share)} do patrimônio líquido da compradora, abaixo dos 10% que fazem dele investimento relevante (Lei 6.404, art. 256, I).`;
    }
    if (t.id === 'recesso') {
      if (t.on == null) return 'Informe patrimônio líquido ou lucro do alvo para comparar com o preço.';
      const ref = t.por === 'cotacao' ? 'o valor de mercado pela cotação média de 90 dias na B3' : t.por === 'pl' ? 'o patrimônio líquido contábil' : t.por === 'lucro' ? '15 vezes o lucro líquido' : null;
      const falta = (t.parcial ? ' Só uma das duas referências contábeis foi informada.' : '')
        + (t.cotacao ? ' A cotação média de 90 dias na B3 entrou na comparação, contada até o último pregão da base; a lei conta até a data do contrato.'
          : listed() ? ' A cotação média de 90 dias do alvo não entrou: a base não tem os fechamentos diários da B3 para ele.' : '');
      if (!ref) return 'O alvo não tem patrimônio líquido nem lucro positivos: qualquer preço passa de uma vez e meia as referências contábeis (Lei 6.404, art. 256, II). O patrimônio a preços de mercado, que depende de laudo, decide.' + falta;
      return t.on ? `O preço por 100% do capital é ${F.mult(t.ratio)} a maior referência calculável do alvo (${ref}), acima de uma vez e meia. Pelo art. 256, II, da Lei 6.404 a compra depende de assembleia da compradora; `
        + 'pelo § 2º, o acionista que discordar pode se retirar mediante reembolso, salvo se as ações tiverem liquidez e dispersão no mercado (art. 137, II). A lei compara também com o patrimônio a preços de mercado, que depende de laudo.' + falta
        : `O preço por 100% do capital é ${F.mult(t.ratio)} a maior referência calculável do alvo (${ref}), dentro de uma vez e meia (Lei 6.404, art. 256, II). A lei limita o valor pelo lucro a 15 vezes, sem fixar 15: um laudo com múltiplo menor pode mudar a conclusão.` + falta;
    }
    if (t.on == null) return 'Informe a receita do alvo.';
    const pisos = `${F.brlMil(tt.cadeMaior)} num grupo e ${F.brlMil(tt.cadeMenor)} no outro`;
    return t.on ? `Receita de ${F.brlMil(e.rec)} da compradora e de ${F.brlMil(a.rec)} do alvo alcançam os pisos (${pisos}): a operação tende a exigir aprovação prévia do CADE (Lei 12.529/2011, art. 88). `
      + 'A lei olha o faturamento bruto do grupo no Brasil no ano anterior; a receita líquida consolidada é aproximação.'
      : `Pelos números informados não se alcançam os dois pisos (${pisos}; Lei 12.529/2011, art. 88). A lei olha o faturamento bruto do grupo econômico inteiro no Brasil: um controlador com outros negócios muda a conta.`
        + (d.consol ? '' : ' Fatias minoritárias seguem critérios próprios do CADE.');
  }

  function sensitivity(r, d) {
    const a = target(), t = terms();
    if (d.mult == null || !F.ok(a.ll) || !(r.b.ll > 0)) return null;
    const step = d.mult >= 12 ? 1 : 0.5;
    const mults = [-2, -1, 0, 1, 2].map((k) => d.mult + k * step).filter((m) => m > 0);
    const fracs = [...new Set([0, 0.25, 0.5, 0.75, 1, Math.round(d.fShares * 100) / 100])].sort((x, y) => x - y);
    const g = I.grid(r.b, a, t, mults, fracs);
    if (!g) return null;
    return h('div', { style: { overflowX: 'auto' } }, h('table', { class: 't model', 'aria-label': 'Variação do lucro por ação por múltiplo de entrada e parcela em ações' },
      h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'EV/EBITDA'), fracs.map((f, j) => h('th', { class: 'num', scope: 'col' }, F.pct(f, 0) + (j === 0 ? ' em ações' : ''))))),
      h('tbody', null, mults.map((m, i) => h('tr', null, h('th', { class: 'lbl', scope: 'row' }, F.mult(m)), fracs.map((f, j) => {
        const base = Math.abs(m - d.mult) < 1e-9 && Math.abs(f - d.fShares) < 0.005;
        return h('td', { class: 'num ' + tone(g[i][j]), style: base ? { fontWeight: 700, boxShadow: 'inset 0 0 0 2px var(--sel)' } : null, title: base ? 'Cenário da página' : null }, g[i][j] == null ? F.DASH : F.delta(g[i][j]));
      }))))));
  }

  function openBuyer(r0) {
    const r = all.find((x) => x.e.cd === r0.e.cd) || r0;
    const { e, b, x } = r, a = target(), t = terms(), d = I.deal(a, t);
    const keep = dr && ui.open === e.cd ? dr.querySelector('.db')?.scrollTop || 0 : 0;
    if (dr) { swapping = true; dr.close(); swapping = false; }
    ui.open = e.cd;
    const parts = [facts([
      ['Setor', e.setor], ['Valor de mercado', b.cap != null ? F.brlMil(b.cap) : 'sem cotação'],
      ['Negocia a', [e.v?.evebitda != null ? `${F.mult(e.v.evebitda)} o EBITDA` : null, e.v?.pl != null ? `${F.mult(e.v.pl)} o lucro` : null].filter(Boolean).join(' e ') || null],
      ['Caixa e aplicações', F.ok(b.cx) ? F.brlMil(b.cx) : null],
      ['Histórico', [r.acq ? `${F.plural(r.acq, 'aquisição anunciada', 'aquisições anunciadas')} em ${MESES} meses` : null, r.atos ? `requerente em ${F.plural(r.atos, 'ato de concentração', 'atos de concentração')} no CADE` : null].filter(Boolean).join('; ') || null],
    ])];
    if (!x || !d) parts.push(h('p', { class: 'small muted', style: { marginTop: '14px' } }, 'Informe o alvo e o preço na coluna de premissas para ver a conta desta compradora.'));
    else {
      const stakeLl = F.ok(a.ll) ? d.stake * a.ll : null;
      const before = sheet({ corner: F.unitLabel(), head: ['Compradora', 'Alvo', 'Ajustes', 'Depois'], labelWidth: 176, colWidth: 86, rows: [
        { label: 'Receita líquida', values: [b.rec, d.consol ? a.rec : null, null, d.consol && F.ok(a.rec) && F.ok(b.rec) ? b.rec + a.rec : b.rec] },
        { label: 'EBITDA', values: [b.ebitda, d.consol ? a.ebitda : null, null, x.ebitdaPf] },
        { label: 'Dívida líquida', values: [b.dl, d.consol ? a.dl : null, b.geral ? d.cash + d.debt : null, x.dlPf], title: 'Ajuste: caixa usado e dívida nova' },
        { label: 'DL / EBITDA', kind: 'lev', values: [x.lev0, F.ok(a.dl) && a.ebitda > 0 ? a.dl / a.ebitda : null, null, x.levPf], cls: 'sub' },
        { label: 'Lucro dos controladores', values: [b.ll, stakeLl, x.llPf != null && stakeLl != null ? x.llPf - b.ll - stakeLl : null, x.llPf], title: 'Ajuste: sinergias menos o custo do pagamento, depois do imposto' },
        { label: 'Ações (hoje = 100)', kind: 'num', dec: 1, values: [100, null, x.dil != null ? x.dil * 100 : null, x.dil != null ? 100 * (1 + x.dil) : null] },
        { label: 'Lucro por ação (hoje = 100)', kind: 'num', dec: 1, values: [100, null, null, x.eps != null ? 100 * (1 + x.eps) : null], cls: 'tot' },
      ] });
      const pay = [];
      if (d.cash > 0) pay.push(['Em caixa', `${F.brlMil(d.cash)}${F.ok(b.cx) ? (x.cashShort > 0 ? `: faltam ${F.brlMil(x.cashShort)} no caixa de hoje` : ': cabe no caixa de hoje') : ''}`]);
      if (d.debt > 0) pay.push(['Em dívida nova', `${F.brlMil(d.debt)}${t.debtCost != null ? ` a ${F.pct(t.debtCost, 2)} ao ano` : ''}`]);
      if (d.shares > 0) {
        const giro = adtv(e), days = I.daysToPlace(d.shares, giro?.v);
        pay.push(['Em ações', x.dil != null ? `${F.brlMil(d.shares)}: ${F.pct(x.dil, x.dil < 0.01 ? 2 : 1)} a mais de ações; os vendedores ficam com ${F.pct(d.shares / (b.cap + d.shares), 1)} da compradora`
          + (days != null ? `. Equivale a ${F.num(days, days < 10 ? 1 : 0)} pregões a 20% do giro médio de ${F.brlMil(giro.v)} por dia (${giro.src})` : '')
          : `${F.brlMil(d.shares)}: sem valor de mercado para calcular as ações novas`]);
      }
      const gw = I.goodwill(a, t);
      const limits = [];
      if (x.pMax != null) limits.push(['Preço que não dilui', `${F.brlMil(x.pMax)} pela fatia${x.multMax != null ? `, ou ${F.mult(x.multMax)} o EBITDA do alvo` : ''}, mantida a forma de pagamento`]);
      else if (F.ok(b.ll) && b.ll <= 0) limits.push(['Preço que não dilui', 'não se aplica: a compradora teve prejuízo nos últimos doze meses']);
      if (x.maxDebtPrice != null) limits.push(['Cabe em caixa e dívida', x.maxDebtPrice > 0 ? `${F.brlMil(x.maxDebtPrice)} até ${F.mult(t.ceiling)} de DL/EBITDA, já com o EBITDA e a dívida do alvo` : `nada: a compradora já está acima de ${F.mult(t.ceiling)}`]);
      if (x.arb != null) limits.push(['Arbitragem de múltiplo', `${F.brlMil(x.arb)}${x.arbCap != null ? ` (${F.pct(x.arbCap, Math.abs(x.arbCap) < 0.01 ? 2 : 1)} do valor de mercado)` : ''}: negocia a ${F.mult(x.multB)} o EBITDA e compra a ${F.mult(d.mult)}, se o mercado mantiver o múltiplo`]);
      if (gw && gw.shield > 0) limits.push(['Ágio e mais-valia', `${F.brlMil(gw.excess)} acima do patrimônio contábil comprado. Se for tudo ágio por rentabilidade futura e houver incorporação, a economia de imposto chega a ${F.brlMil(gw.shield)} por ano, por cinco anos (Lei 12.973/2014, art. 22). Não está no lucro por ação acima`]);
      const mark = (t_) => h('span', { class: 'lv ' + (t_.on ? 'atencao' : t_.on === false ? 'ok' : '') }, h('span', { class: 'qdot' + (t_.on ? ' warn' : t_.on === false ? ' on' : '') }), t_.on ? 'aplica' : t_.on === false ? 'não aplica' : 'falta dado');
      const sens = sensitivity(r, d);
      parts.push(
        h('h3', { class: 'sec' }, 'Antes e depois'), before,
        h('p', { class: 'small faint', style: { marginTop: '6px' } }, d.consol ? 'Acima de 50% a compradora consolida o alvo: EBITDA e dívida entram inteiros; no lucro, só a fatia comprada.' : 'Até 50% a compradora não consolida: só a fatia do lucro entra, e o preço pesa inteiro na dívida.'),
        h('h3', { class: 'sec' }, 'Pagamento'), facts(pay),
        limits.length ? [h('h3', { class: 'sec' }, 'Limites'), facts(limits)] : null,
        h('h3', { class: 'sec' }, 'Gatilhos'),
        h('table', { class: 't aud' }, h('tbody', null, r.g.map((t_) => h('tr', null, h('td', { class: 'k', style: { width: '150px', whiteSpace: 'normal' } }, NOME[t_.id]), h('td', { style: { width: '96px' } }, mark(t_)),
          h('td', { class: 'x', style: { whiteSpace: 'normal' } }, trigText(t_, r, d)))))),
        h('p', { class: 'small faint', style: { marginTop: '6px' } }, 'Triagem pelos números informados, não parecer jurídico.'),
        sens ? [h('h3', { class: 'sec' }, 'Lucro por ação conforme o preço e a parcela em ações'), sens,
          h('p', { class: 'small faint', style: { marginTop: '6px' } }, 'Linhas: valor da firma sobre EBITDA do alvo. Colunas: parte do preço paga em ações; o restante mantém a proporção entre caixa e dívida do cenário.')] : null);
    }
    parts.push(h('div', { style: { display: 'flex', gap: '6px', flexWrap: 'wrap', marginTop: '18px' } },
      h('a', { class: 'btn', href: `#empresa-${e.cd}` }, 'Abrir a ficha'),
      addBuyerButton(ctx, { tipo: 'cvm', ref: e.cd, nome: e.nome, sub: e.setor || '', motivo: x && d ? [x.levPf != null ? `DL/EBITDA de ${F.lev(x.levPf)} depois da compra` : null,
        x.eps != null ? `lucro por ação ${F.delta(x.eps)}` : null, x.multMax != null ? `paga até ${F.mult(x.multMax)} o EBITDA sem diluir` : null].filter(Boolean).join('; ') : '' })));
    parts.push(h('p', { class: 'small faint', style: { marginTop: '12px' } }, `${L.stamp(meta.cobertura)}. Resultados dos últimos doze meses, das demonstrações entregues à CVM.`));
    dr = drawer(body, { title: e.nome, sub: [S.mainTicker(e), a.nome ? `compra de ${a.nome}` : null].filter(Boolean).join(', '), body: h('div', { class: 'pad' }, parts),
      onClose: () => { if (!swapping) { ui.open = null; dr = null; } } });
    if (keep) dr.querySelector('.db').scrollTop = keep;
  }

  /* ---------------------------------------------------------------- referência de preço */

  const REF = [
    { label: 'EV / EBITDA', get: (e) => e.v?.evebitda, on: 'ev', metric: 'ebitda' }, { label: 'EV / Receita', get: (e) => e.v?.evrec, on: 'ev', metric: 'rec' },
    { label: 'P / L', get: (e) => e.v?.pl, on: 'eq', metric: 'll' }, { label: 'P / VP', get: (e) => e.v?.pvp, on: 'eq', metric: 'pl' },
  ];
  let refTable = null;
  function reference(d) {
    const a = target(), setor = ui.refSetor || a.setor || null;
    const peers = idx.list.filter((e) => e.sit === 'A' && e.v && e.cd !== a.cd && (!setor || e.setor === setor));
    const sel = h('select', { class: 'inp', 'aria-label': 'Setor das companhias de referência', style: { width: '250px' }, onchange: () => { ui.refSetor = sel.value || null; drawRight(); } },
      h('option', { value: '' }, 'Todos os setores'), idx.setores.map((s) => h('option', { value: s }, s)));
    sel.value = setor || '';
    const descIn = h('input', { class: 'cellin', inputmode: 'decimal', style: { width: '62px' }, value: F.num((st.desc || 0) * 100, 0), 'aria-label': 'Desconto de porte e liquidez sobre os múltiplos das listadas, em %' });
    descIn.addEventListener('change', () => { const v = F.parse(descIn.value.replace('%', '')); st.desc = v == null ? 0 : Math.min(90, Math.max(0, v)) / 100; ui.touched = true; save(); drawRight(); });
    descIn.addEventListener('keydown', (ev_) => { if (ev_.key === 'Enter') descIn.blur(); });
    const k = 1 - (st.desc || 0), out = [];
    for (const m of REF) {
      const vals = peers.map((e) => positive(m.get(e))).filter(F.ok).sort((x, y) => x - y), sx = F.stats(vals), metric = a[m.metric];
      if (!sx || sx.n < 3 || !F.ok(metric) || metric <= 0) continue;
      if (m.on === 'eq' && !F.ok(a.dl)) continue;
      const val = (mult) => (mult * k * metric + (m.on === 'eq' ? a.dl : 0)) * 1e3;
      // Pontas no 10º e no 90º percentil: um múltiplo fora da curva não achata a faixa que interessa.
      out.push({ label: `${m.label}  (${F.mult(sx.q1 * k)} a ${F.mult(sx.q3 * k)})`, min: val(pctl(vals, 0.1)), q1: val(sx.q1), med: val(sx.med), q3: val(sx.q3), max: val(pctl(vals, 0.9)), n: sx.n });
    }
    refTable = new Table({ virtual: false, rows: peers, sort: { id: 'cap', dir: -1 }, label: 'Companhias de referência', onOpen: (e) => ctx.go(`empresa-${e.cd}`), columns: [
      C.text('nome', 'Companhia', (e) => e.nome, { width: 230, cell: (e) => [h('a', { href: `#empresa-${e.cd}`, title: e.razao }, e.nome), audMark(e)] }),
      C.text('tk', 'Código', (e) => S.mainTicker(e) || '', { width: 66, cls: () => 'tk' }),
      C.money('cap', 'Valor de mercado', (e) => e.v.cap, { width: 110 }), C.money('ev', 'Valor da firma', (e) => e.v.ev, { width: 104 }),
      C.money('rec', 'Receita', (e) => e.rec, { rep: true, width: 92 }), C.pct('me', 'Mg. EBITDA', (e) => e.me, { width: 84 }), C.pct('g', 'Cresc.', (e) => e.g, { width: 68 }),
      ...REF.map((m, i) => C.mult('m' + i, m.label.replace(/ \/ /, '/'), (e) => m.get(e) ?? null, { width: 84 })),
    ] });
    const chart = block({ title: `Valor da firma implícito${a.nome ? ' de ' + a.nome : ''}`, unit: 'em R$',
      actions: [h('span', { class: 'small muted' }, 'Desconto de porte e liquidez (%)'), descIn],
      body: out.length ? G.football({ rows: out, fmt: (v) => F.brl(v, false), marker: d ? { value: d.ev * 1e3, label: 'Preço' } : null, ends: ['10º percentil', '90º percentil'],
        label: 'Valor da firma implícito do alvo pelos múltiplos das listadas' })
        : h('div', { class: 'empty', style: { padding: '18px 4px' } }, peers.length < 3 ? 'Menos de três companhias listadas com cotação neste setor: escolha outro setor ou todos.' : 'Informe os números do alvo na coluna de premissas para ver a faixa de valor.'),
      foot: `Barra: do 1º ao 3º quartil dos múltiplos de ${F.plural(peers.length, 'companhia listada', 'companhias listadas')}${setor ? ` do setor ${setor}` : ''}, aplicados ao alvo; linha: do 10º ao 90º percentil; traço: mediana. `
        + 'P/L e P/VP somam a dívida líquida do alvo. '
        + ((st.desc || 0) > 0 ? `Múltiplos reduzidos em ${F.pct(st.desc, 0)}, desconto de porte e liquidez informado por você. ` : 'Sem desconto de porte e liquidez: empresa fechada de porte médio costuma sair abaixo das listadas, e o tamanho do desconto é premissa sua. ')
        + `Referência de mercado, não avaliação. ${L.stamp(meta.cobertura)}. Fonte: CVM.` });
    return { out, peers, setor, el: [h('div', { class: 'vtools' }, h('span', { class: 'small muted' }, 'Companhias de referência'), sel, h('span', { class: 'grow' }),
      h('button', { class: 'btn', type: 'button', disabled: !peers.length, onclick: () => { for (const e of [...peers].sort((x, y) => y.v.cap - x.v.cap).slice(0, 12)) ctx.addComp(e.cd); ctx.go('comps'); } }, 'Levar as 12 maiores para Comps'),
      h('span', { class: 'count' }, F.plural(peers.length, 'companhia', 'companhias'))),
      h('div', { class: 'scroll' }, chart, refTable.el)] };
  }

  /* ---------------------------------------------------------------- desenho */

  const left = h('div', { class: 'imp-l' });
  const strip = h('div');
  const subtabs = h('div', { class: 'subtabs', role: 'tablist', 'aria-label': 'Compradoras e referência de preço' });
  const tools = h('div', { class: 'vtools' });
  const pane = h('div', { style: { flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column' } });
  const body = h('div', { style: { flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column', position: 'relative' } }, pane);
  const foot = h('div', { class: 'blk-f', style: { borderTop: '1px solid var(--grid)' } });
  const metaEl = h('span', { class: 'meta' });
  const countEl = h('span', { class: 'count' });

  const search = h('input', { class: 'inp', type: 'search', placeholder: 'Nome ou código', 'aria-label': 'Filtrar compradoras por nome ou código', style: { width: '170px' } });
  search.addEventListener('input', debounce(() => { ui.q = F.norm(search.value).trim(); drawRight(); }, 140));
  secBtn = multiFilter({ label: 'Setor', selected: ui.setores, onChange: () => drawRight(),
    options: () => { const n = new Map(); for (const r of all) if (r.e.setor) n.set(r.e.setor, (n.get(r.e.setor) || 0) + 1); return [...n.entries()].sort((x, y) => x[0].localeCompare(y[0], 'pt-BR')).map(([value, count]) => ({ value, label: value, count })); } });
  const mandSel = h('select', { class: 'inp', 'aria-label': 'Mostrar só os compradores de um mandato', style: { maxWidth: '230px' }, onchange: () => { ui.mid = mandSel.value; drawRight(); } });
  const paintMand = () => {
    const ms = M.values().sort((x, y) => String(y.em).localeCompare(String(x.em)));
    if (ui.mid && !M.has(ui.mid)) ui.mid = '';
    mandSel.hidden = !ms.length;
    set(mandSel, h('option', { value: '' }, 'Todas as listadas'), ms.map((m) => h('option', { value: m.id }, `Compradores de ${m.nome || 'mandato sem nome'}`)));
    mandSel.value = ui.mid;
  };
  const cabeBtn = toggle('Só quem cabe no teto', ui.cabe, (v) => { ui.cabe = v; drawRight(); });

  function drawRight() {
    const d = I.deal(target(), terms());
    set(subtabs, [['compradoras', 'Compradoras'], ['referencia', 'Referência de preço']].map(([id, label]) => h('button', { class: 'subtab', type: 'button', role: 'tab', 'aria-selected': String(ui.tab === id),
      onclick: () => { ui.tab = id; drawRight(); } }, label)));
    if (ui.tab === 'referencia') {
      const ref = reference(d);
      set(strip); tools.hidden = true;
      set(pane, ref.el);
      foot.hidden = true;
      return;
    }
    const rows = visible();
    set(strip, kpis(d, rows));
    tools.hidden = false;
    countEl.textContent = F.plural(rows.length, 'companhia', 'companhias');
    table.setRows(rows, true);
    if (!pane.contains(table.el)) set(pane, table.el);
    foot.hidden = false;
    foot.textContent = `Valores em ${F.unitLabel()}. ${L.stamp(meta.cobertura)}; resultados dos últimos doze meses até ${F.quarter(meta.cobertura.ultimo_trimestre)}. `
      + 'Alavancagem e lucro por ação seguem as premissas ao lado, sem alocação do preço nem ágio fiscal; bancos e seguradoras não têm EBITDA nem dívida líquida. '
      + 'Gatilhos são triagem pelos números, não parecer jurídico. Clique numa linha para abrir a conta; o método está em Fontes e método.';
  }

  function drawAll() {
    compute();
    paintMand();
    metaEl.textContent = 'Quanto cada companhia listada consegue pagar por um alvo de porte médio, e o que a compra faz com ela.';
    leftColumn();
    drawRight();
    if (ui.open != null) { const r = all.find((x) => x.e.cd === ui.open); if (r) openBuyer(r); }
  }
  function changed() {
    ui.touched = true;
    compute();
    for (const p of paints) p();
    drawRight();
    if (ui.open != null) { const r = all.find((x) => x.e.cd === ui.open); if (r) openBuyer(r); }
    save();
  }

  const exportData = () => {
    const a = target(), t = terms(), d = I.deal(a, t);
    const premissas = [`Alvo: ${a.nome || 'sem nome'}${a.setor ? ` (${a.setor})` : ''}. Receita ${F.brlMil(a.rec)}, EBITDA ${F.brlMil(a.ebitda)}, lucro ${F.brlMil(a.ll)}, dívida líquida ${F.brlMil(a.dl)}, patrimônio ${F.brlMil(a.pl)}.`,
      d ? `Preço: valor da firma de ${F.brlMil(d.ev)}${d.mult != null ? ` (${F.mult(d.mult)} o EBITDA)` : ''}; ${F.pct(d.stake, 0)} do capital por ${F.brlMil(d.price)}; ${F.pct(d.fCash, 0)} em caixa, ${F.pct(d.fShares, 0)} em ações, ${F.pct(d.fDebt, 0)} em dívida nova.` : 'Preço não informado.',
      `Premissas: dívida nova a ${t.debtCost != null ? F.pct(t.debtCost, 2) : F.DASH} ao ano; caixa rende ${t.cashYield != null ? F.pct(t.cashYield, 2) : F.DASH}; imposto de ${F.pct(t.tax, 0)}; sinergias de ${F.brlMil(t.syn)} por ano; teto de ${F.mult(t.ceiling)} de DL/EBITDA.`];
    if (ui.tab === 'referencia' && refTable) return { matrix: refTable.matrix(), kinds: refTable.kinds(), name: 'Referência de preço', notes: [...premissas.slice(0, 1), `${L.stamp(meta.cobertura)}. Fonte: CVM. Gerado pelo Revenaz Terminal em ${F.date(new Date().toISOString())}.`] };
    return { matrix: table.matrix(), kinds: table.kinds(), name: a.nome ? `Impacto ${a.nome}` : 'Impacto',
      notes: [...premissas, `Valores em ${F.unitLabel()}. ${L.stamp(meta.cobertura)}. Gatilhos são triagem pelos números, não parecer jurídico. Fontes: CVM, CADE e Banco Central. Gerado pelo Revenaz Terminal em ${F.date(new Date().toISOString())}.`] };
  };

  set(tools, search, secBtn, mandSel, cabeBtn, h('span', { class: 'grow' }), countEl);
  set(el, h('header', { class: 'vh' }, h('h1', null, 'Impacto'), metaEl, h('div', { class: 'act' }, exportButtons(exportData))),
    h('div', { class: 'imp' }, left, h('div', { class: 'imp-r' }, strip, subtabs, tools, body, foot)));
  drawAll();

  // Histórico de cada compradora (anúncios de aquisição e atos no CADE): chega depois, sem segurar a página.
  const since = new Date(Date.now() - MESES * 30.44 * 864e5).toISOString().slice(0, 10);
  S.events().then((events) => {
    for (const ev_ of events) if (ev_.e && ev_.dt >= since && (ev_.classe === 'FR' || ev_.classe === 'CM') && ev_.tags.includes('aquisicao')) acq.set(ev_.e.cd, (acq.get(ev_.e.cd) || 0) + 1);
    for (const r of all) r.acq = acq.get(r.e.cd) || 0;
    table.draw(true);
  }).catch(() => {});
  if (hasDeals) S.deals().then((db) => {
    for (const [cd, arr] of db.byCd) atos.set(cd, arr.length);
    for (const r of all) r.atos = atos.get(r.e.cd) || 0;
    table.draw(true);
  }).catch(() => {});

  const offCfg = config.onChange((l) => {
    if (ui.loaded || !(l.ready || l.has('impacto'))) return;
    ui.loaded = true;
    const d = l.get('impacto');
    if (d && !ui.touched) { Object.assign(st, clean(d)); setSectors(st.alvo.setor ? [st.alvo.setor] : []); drawAll(); }
  });
  const offM = M.onChange(() => { paintMand(); if (!left.contains(document.activeElement)) leftColumn(); });
  const offB = B.onChange(() => { if (ui.mid && ui.tab === 'compradoras') drawRight(); });

  return {
    refresh() { drawAll(); },
    onShow() { drawAll(); },
    destroy() { offCfg(); offM(); offB(); },
  };
}
