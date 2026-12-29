// Comps: múltiplos de mercado de um conjunto de companhias, estatísticas e faixa de valor implícita para um alvo.
import { h, set, C, Table, block, icon, popover, closePop, segmented, nextId, empty, audMark } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as L from '../live.js';
import * as G from '../charts.js';
import { exportButtons, list, newId, storageNote } from '../caps.js';

const MULTS = [
  { id: 'evrec', label: 'EV / Receita', get: (e) => e.v?.evrec, metric: 'rec', on: 'ev' },
  { id: 'evebitda', label: 'EV / EBITDA', get: (e) => e.v?.evebitda, metric: 'ebitda', on: 'ev' },
  { id: 'evebit', label: 'EV / EBIT', get: (e) => e.v?.evebit, metric: 'ebit', on: 'ev' },
  { id: 'pe', label: 'P / L', get: (e) => e.v?.pl, metric: 'llc', on: 'eq' },
  { id: 'pvp', label: 'P / VP', get: (e) => e.v?.pvp, metric: 'plc', on: 'eq' },
];
const TARGET_FIELDS = [['rec', 'Receita líquida'], ['ebitda', 'EBITDA'], ['ebit', 'EBIT'], ['llc', 'Lucro líquido'], ['plc', 'Patrimônio líquido'], ['dl', 'Dívida líquida e minoritários']];
const STAT_ROWS = [['max', 'Máximo'], ['q3', '3º quartil'], ['med', 'Mediana'], ['mean', 'Média'], ['q1', '1º quartil'], ['min', 'Mínimo']];
const DIV = { mil: 1, mi: 1e3, bi: 1e6 };
const positive = (x) => (F.ok(x) && x > 0 && x < 1000 ? x : null);

export async function mount(el, ctx) {
  const [idx, meta] = await Promise.all([S.companies(), S.meta()]);
  const precos = list('precos'), saved = list('comps');
  const st = { alvo: { nome: '', cd: null, rec: null, ebitda: null, ebit: null, llc: null, plc: null, dl: null }, basis: 'ev' };
  const cds = ctx.session.comps;
  const rows = () => cds.map((cd) => idx.byCd.get(cd)).filter(Boolean);
  const inStats = (e) => e.cd !== st.alvo.cd;
  const persist = () => ctx.save();

  const body = h('div', { class: 'scroll' });
  const setbar = h('div', { class: 'setbar' });
  const head = h('header', { class: 'vh' });

  /* ---------------------------------------------------------------- conjunto */

  const dlId = nextId('dl');
  const datalist = h('datalist', { id: dlId }, idx.list.filter((e) => e.sit === 'A' && e.tks.length).map((e) => h('option', { value: e.tks[0] }, e.nome)));
  const addInput = h('input', { class: 'inp', list: dlId, placeholder: 'Adicionar por código ou nome', 'aria-label': 'Adicionar companhia aos comps', style: { width: '230px' } });
  const tryAdd = () => {
    const text = addInput.value.trim();
    if (!text) return;
    const found = [];
    for (const tok of text.split(/[\s,;]+/)) { const e = idx.byTicker.get(tok.toUpperCase()); if (e) found.push(e); }
    if (!found.length) { const hit = S.searchCompanies(idx, text, 1)[0]; if (hit) found.push(hit); }
    if (!found.length) { ctx.toast(`Nada encontrado para "${text}".`); return; }
    for (const e of found) if (!cds.includes(e.cd)) cds.push(e.cd);
    addInput.value = '';
    persist(); draw();
  };
  addInput.addEventListener('change', tryAdd);
  addInput.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') { ev.preventDefault(); tryAdd(); } });

  const remove = (cd) => { const i = cds.indexOf(cd); if (i >= 0) cds.splice(i, 1); if (st.alvo.cd === cd) st.alvo.cd = null; persist(); draw(); };

  function sectorMenu(btn) {
    popover(btn, (pop) => {
      const counts = new Map();
      for (const e of idx.list) if (e.sit === 'A' && e.v && e.setor) counts.set(e.setor, (counts.get(e.setor) || 0) + 1);
      pop.append(h('div', { class: 'cmdgrp' }, 'Leva as dez maiores do setor em valor de mercado'),
        ...[...counts.entries()].filter(([, n]) => n >= 3).sort((a, b) => a[0].localeCompare(b[0], 'pt-BR')).map(([setor, n]) =>
          h('button', { class: 'opt', type: 'button', style: { width: '100%', border: 0, background: 'none', textAlign: 'left' }, onclick: () => {
            const top = idx.list.filter((e) => e.sit === 'A' && e.setor === setor && e.v).sort((a, b) => b.v.cap - a.v.cap).slice(0, 10);
            for (const e of top) if (!cds.includes(e.cd)) cds.push(e.cd);
            closePop(); persist(); draw();
          } }, h('span', { class: 'l' }, setor), h('span', { class: 'c' }, F.int(n)))));
    });
  }

  function saveMenu(btn) {
    popover(btn, (pop) => {
      const name = h('input', { class: 'inp', placeholder: 'Nome do conjunto', 'aria-label': 'Nome do conjunto', value: st.alvo.nome ? `Comps ${st.alvo.nome}` : '' });
      const go = async () => {
        const nome = name.value.trim() || `Conjunto de ${F.date(new Date().toISOString())}`;
        closePop();
        const okay = await saved.put(newId('c'), { nome, cds: [...cds], alvo: { ...st.alvo }, em: new Date().toISOString().slice(0, 10) });
        if (okay) ctx.toast(`"${nome}" salvo.`);
      };
      name.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') go(); });
      pop.append(h('div', { class: 'ph' }, name, h('button', { class: 'btn pri', type: 'button', onclick: go }, 'Salvar')));
      const note = h('div', { class: 'cmdhint' });
      storageNote().then((t) => { note.textContent = t; });
      pop.append(note);
    });
  }

  function openMenu(btn) {
    popover(btn, (pop) => {
      const items = saved.values().sort((a, b) => String(b.em).localeCompare(String(a.em)));
      if (!items.length) { pop.append(h('div', { class: 'empty', style: { padding: '14px' } }, 'Nenhum conjunto salvo ainda. Monte um e use Salvar.')); return; }
      for (const it of items) {
        pop.append(h('div', { class: 'opt' },
          h('button', { type: 'button', class: 'l', style: { border: 0, background: 'none', textAlign: 'left', padding: 0 }, onclick: () => {
            cds.length = 0;
            for (const cd of it.cds || []) if (idx.byCd.has(cd)) cds.push(cd);
            Object.assign(st.alvo, { nome: '', cd: null, rec: null, ebitda: null, ebit: null, llc: null, plc: null, dl: null }, it.alvo || {});
            closePop(); persist(); draw();
          } }, it.nome),
          h('span', { class: 'c' }, `${(it.cds || []).length} cias., ${F.dshort(it.em)}`),
          h('button', { class: 'btn sm bare', type: 'button', 'aria-label': `Apagar ${it.nome}`, title: 'Apagar', onclick: () => { saved.remove(it.id); closePop(); } }, icon('trash', 12))));
      }
    });
  }

  /* ---------------------------------------------------------------- tabela */

  const priceCell = (e) => {
    const tk = (e.v?.recipe?.[0]?.[0]) || e.tks[0];
    if (!tk) return F.DASH;
    const q = S.quote(e, tk), base = S.baseQuote(e, tk)?.px;
    const inp = h('input', { class: 'cellin', inputmode: 'decimal', value: q ? F.num(q.px, 2) : '', placeholder: base != null ? F.num(base, 2) : 'digite',
      title: `${tk}: ${q?.manual ? 'cotação digitada' : q?.src === 'live' ? 'último negócio de ' + F.dhm(q.t) : q ? `fechamento de ${F.date(q.dt)}${q.src === 'b3' ? ' na B3' : q.src === 'cvm' ? ' (fim de mês, CVM)' : ''}` : 'sem cotação'}`, 'aria-label': `Cotação de ${tk}, em reais por ação` });
    inp.addEventListener('change', () => {
      const x = F.parse(inp.value);
      if (x == null || x <= 0 || (base != null && Math.abs(x - base) < 0.005)) precos.remove(tk); else precos.put(tk, { px: x, em: new Date().toISOString().slice(0, 10) });
    });
    inp.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') inp.blur(); });
    return inp;
  };

  const columns = [
    C.text('nome', 'Companhia', (e) => e.nome, { width: 210, cell: (e) => [h('a', { href: `#empresa-${e.cd}`, title: e.razao }, e.nome), audMark(e), e.cd === st.alvo.cd ? h('span', { class: 'chip', style: { marginLeft: '6px' } }, 'alvo') : null] }),
    C.text('tk', 'Código', (e) => (e.v?.recipe?.[0]?.[0]) || e.tks[0] || '', { width: 66, cls: () => 'tk' }),
    { id: 'px', label: 'Cotação (R$)', align: 'r', width: 84, kind: 'num', rep: true, get: (e) => { const tk = (e.v?.recipe?.[0]?.[0]) || e.tks[0]; return tk ? S.quote(e, tk)?.px ?? null : null; },
      cell: (e, td) => { td.style.padding = '0'; return priceCell(e); } },
    C.money('cap', 'Valor de mercado', (e) => e.v?.cap ?? null, { width: 108 }),
    C.money('ev', 'Valor da firma', (e) => e.v?.ev ?? null, { width: 100 }),
    C.money('rec', 'Receita', (e) => e.rec, { rep: true, width: 88 }),
    C.money('ebitda', 'EBITDA', (e) => (e.tpl === 'g' ? e.ebitda : null), { width: 88 }),
    C.pct('g', 'Cresc.', (e) => e.g, { width: 66, stat: true }),
    C.pct('me', 'Mg. EBITDA', (e) => e.me, { width: 82, stat: true }),
    C.pct('ml', 'Mg. líq.', (e) => e.ml, { width: 68, stat: true }),
    ...MULTS.map((m) => C.mult(m.id, m.label.replace(/ \/ /, '/'), (e) => m.get(e) ?? null, { width: 80, stat: true, title: m.label })),
    C.lev('alav', 'DL/EBITDA', (e) => e.alav, { stat: true }),
    C.pct('roe', 'ROE', (e) => e.roe, { width: 62, stat: true }),
    { id: 'rm', label: '', width: 34, sortable: false, get: () => null, exp: () => null,
      cell: (e) => h('button', { class: 'btn sm bare', type: 'button', title: `Tirar ${e.code} dos comps`, 'aria-label': `Tirar ${e.nome} dos comps`, onclick: () => remove(e.cd) }, icon('x', 12)) },
  ];
  const statOf = (c, list_) => {
    const vals = list_.filter(inStats).map((e) => c.get(e));
    return F.stats(c.kind === 'mult' && c.id !== 'alav' ? vals.map(positive) : vals);
  };
  const statText = (c, v) => (c.id === 'alav' ? F.lev(v) : c.kind === 'mult' ? F.mult(v) : F.pct(v));
  const foot = (list_) => {
    const stats = columns.map((c) => (c.stat ? statOf(c, list_) : null));
    return STAT_ROWS.map(([key, label], i) => h('tr', { class: 'stat' + (i === 0 ? ' first' : '') },
      columns.map((c, j) => (j === 0 ? h('td', { class: 'stick' }, label) : h('td', { class: 'num' }, c.stat && stats[j] ? statText(c, stats[j][key]) : '')))));
  };
  const table = new Table({ virtual: false, columns, rows: [], foot, label: 'Comparáveis', onOpen: (e) => ctx.go(`empresa-${e.cd}`) });

  const exportData = () => {
    const m = table.matrix().map((r) => r.slice(0, -1));
    const stats = columns.map((c) => (c.stat ? statOf(c, table.rows) : null));
    for (const [key, label] of STAT_ROWS) m.push(columns.slice(0, -1).map((c, j) => (j === 0 ? label : stats[j] ? stats[j][key] : null)));
    return { matrix: m, kinds: table.kinds().slice(0, -1), name: st.alvo.nome ? `Comps ${st.alvo.nome}` : 'Comps',
      notes: [`Fonte das demonstrações: CVM (DFP/ITR e formulário de referência). Valores em ${F.unitLabel()}. ${L.stamp(meta.cobertura)}, salvo as digitadas.`,
        'Múltiplos negativos ou acima de 1.000x ficam fora das estatísticas. EBITDA sem ajustes.'] };
  };

  /* ---------------------------------------------------------------- alvo e faixa de valor */

  function fillFrom(e) {
    Object.assign(st.alvo, { nome: e.nome, cd: e.cd, rec: e.rec, ebitda: e.tpl === 'g' ? e.ebitda : null, ebit: e.tpl === 'g' ? e.ebit : null, llc: e.llc, plc: e.plc,
      dl: e.tpl === 'g' && F.ok(e.dl) ? e.dl + (e.mino || 0) : null });
    draw();
  }

  function targetBlock() {
    const cell = (key) => {
      const v = st.alvo[key];
      const inp = h('input', { class: 'cellin', inputmode: 'decimal', value: F.ok(v) ? F.num(v / DIV[F.prefs.unit], F.prefs.unit === 'mil' ? 0 : 1) : '', placeholder: 'digite', 'aria-label': `${TARGET_FIELDS.find((f) => f[0] === key)[1]} do alvo` });
      inp.addEventListener('change', () => { const x = F.parse(inp.value); st.alvo[key] = x == null ? null : x * DIV[F.prefs.unit]; drawValue(); });
      inp.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') inp.blur(); });
      return inp;
    };
    const nome = h('input', { class: 'cellin', style: { textAlign: 'left' }, value: st.alvo.nome || '', placeholder: 'Nome do alvo (por exemplo, a empresa do mandato)', 'aria-label': 'Nome do alvo' });
    nome.addEventListener('change', () => { st.alvo.nome = nome.value.trim(); drawValue(); });
    const pickId = nextId('dl');
    const pick = h('input', { class: 'inp', list: pickId, placeholder: 'Preencher com uma companhia aberta', 'aria-label': 'Preencher o alvo com uma companhia aberta', style: { width: '100%' } });
    pick.addEventListener('change', () => {
      const e = idx.byTicker.get(pick.value.trim().toUpperCase()) || S.searchCompanies(idx, pick.value, 1)[0];
      if (e) fillFrom(e);
    });
    return block({
      title: 'Alvo', unit: F.unitLabel(), flush: true,
      body: [h('datalist', { id: pickId }, idx.list.filter((e) => e.sit === 'A').slice(0, 700).map((e) => h('option', { value: e.tks[0] || e.nome }, e.nome))),
        h('table', { class: 't model', style: { tableLayout: 'fixed' } }, h('colgroup', null, h('col'), h('col', { style: { width: '130px' } })),
          h('tbody', null,
            h('tr', null, h('td', { colspan: 2, style: { padding: 0 } }, nome)),
            TARGET_FIELDS.map(([key, label]) => h('tr', null, h('th', { class: 'lbl', scope: 'row' }, label), h('td', { style: { padding: 0 } }, cell(key)))))),
        h('div', { style: { padding: '8px 12px' } }, pick)],
      foot: 'Digite os números do alvo nas células amarelas (últimos doze meses) ou preencha com uma companhia aberta. Um alvo que faz parte do conjunto fica fora das estatísticas.',
    });
  }

  const valueHost = h('div');
  function drawValue() {
    const list_ = rows(), a = st.alvo;
    const out = [];
    for (const m of MULTS) {
      const sx = F.stats(list_.filter(inStats).map((e) => positive(m.get(e))));
      const metric = a[m.metric];
      if (!sx || sx.n < 2 || !F.ok(metric) || metric <= 0) continue;
      const shift = m.on === st.basis ? 0 : !F.ok(a.dl) ? null : m.on === 'ev' ? -a.dl : a.dl;
      if (shift == null) continue;
      const val = (k) => (sx[k] * metric + shift) * 1e3;
      out.push({ label: `${m.label}  (${F.mult(sx.q1)} a ${F.mult(sx.q3)})`, min: val('min'), q1: val('q1'), med: val('med'), q3: val('q3'), max: val('max'), n: sx.n });
    }
    const tgt = a.cd ? idx.byCd.get(a.cd) : null;
    const now = tgt?.v ? (st.basis === 'ev' ? tgt.v.ev : tgt.v.cap) : null;
    const what = st.basis === 'ev' ? 'valor da firma' : 'valor do capital';
    set(valueHost, block({
      title: `Faixa de valor implícita${a.nome ? ' de ' + a.nome : ''}`, unit: `${what}, em R$`,
      actions: segmented([['ev', 'Valor da firma'], ['eq', 'Valor do capital']], st.basis, (x) => { st.basis = x; drawValue(); }, 'Base da faixa'),
      body: out.length ? G.football({ rows: out, fmt: (x) => F.brl(x, false), marker: F.ok(now) ? { value: now * 1e3, label: 'Hoje' } : null, label: 'Faixa de valor implícita por múltiplo' })
        : h('div', { class: 'empty', style: { padding: '18px 4px' } }, list_.length < 2 ? 'Ponha ao menos duas companhias no conjunto.' : 'Informe os números do alvo ao lado para ver a faixa de valor.'),
      foot: out.length ? `Barra: do 1º ao 3º quartil dos múltiplos do conjunto aplicados ao alvo; linha: do mínimo ao máximo; traço: mediana. ${st.basis === 'ev' ? 'P/L e P/VP somam a dívida líquida do alvo.' : 'Múltiplos de valor da firma descontam a dívida líquida do alvo.'}`
        + ' Referência de mercado, não avaliação: não considera prêmio de controle nem desconto de liquidez.' : null,
    }));
  }

  /* ---------------------------------------------------------------- desenho */

  const sectorBtn = h('button', { class: 'btn', type: 'button', 'aria-haspopup': 'dialog' }, 'Começar por um setor', icon('down', 10));
  sectorBtn.addEventListener('click', () => sectorMenu(sectorBtn));
  const saveBtn = h('button', { class: 'btn', type: 'button', 'aria-haspopup': 'dialog' }, icon('save', 14), 'Salvar');
  saveBtn.addEventListener('click', () => saveMenu(saveBtn));
  const openBtn = h('button', { class: 'btn', type: 'button', 'aria-haspopup': 'dialog' });
  openBtn.addEventListener('click', () => openMenu(openBtn));
  const paintOpen = () => set(openBtn, 'Conjuntos salvos', saved.items.size ? h('span', { class: 'n' }, String(saved.items.size)) : null, icon('down', 10));
  const offSaved = saved.onChange(paintOpen);
  paintOpen();

  const metaEl = h('span', { class: 'meta' });
  const paintMeta = () => {
    metaEl.textContent = (L.isOn() ? `Múltiplos de mercado com as cotações do pregão (último negócio ${F.dhm(S.live.last)})` : `Múltiplos de mercado com as cotações de ${F.date(meta.cobertura.cotacao)}`)
      + ' e resultados dos últimos doze meses.';
  };
  set(head, h('h1', null, 'Comps'), metaEl,
    h('div', { class: 'act' }, saveBtn, openBtn, exportButtons(exportData)));

  function draw() {
    paintMeta();
    const list_ = rows();
    set(setbar, datalist, addInput, sectorBtn,
      list_.map((e) => h('span', { class: 'chip' }, h('a', { href: `#empresa-${e.cd}`, style: { color: 'inherit' } }, e.code),
        h('button', { type: 'button', 'aria-label': `Tirar ${e.nome}`, onclick: () => remove(e.cd) }, icon('x', 10)))),
      list_.length ? h('button', { class: 'btn sm bare', type: 'button', onclick: () => { cds.length = 0; st.alvo.cd = null; persist(); draw(); } }, 'Limpar') : null);
    if (!list_.length) {
      set(body, empty('Monte um conjunto de comparáveis.',
        'Digite códigos de negociação acima (PETR4 PRIO3 BRAV3), comece por um setor, ou use o botão + no Screener e na ficha de cada companhia. Na barra de fórmulas, "comps PETR4 PRIO3" faz o mesmo de qualquer página.'));
      return;
    }
    table.setRows(list_);
    const unitNote = h('div', { class: 'blk-f' }, `Valores em ${F.unitLabel()}. Azul é dado reportado, preto é cálculo; células amarelas aceitam outra cotação. `
      + 'Valor da firma = valor de mercado + dívida líquida + minoritários (não se aplica a bancos e seguradoras). Fonte: CVM.');
    set(body, table.el, unitNote, h('div', { class: 'cells c2', style: { borderTop: '1px solid var(--grid)' } }, valueHost, targetBlock()));
    drawValue();
  }

  set(el, head, setbar, body);
  draw();

  return {
    refresh() { draw(); },
    onShow() { draw(); },
    destroy() { offSaved(); },
  };
}
