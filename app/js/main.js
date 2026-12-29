// Casca do terminal: rotas por hash, abas, barra de comando e barra de status.
import { h, set, add, icon, toast, closePop, popover } from './ui.js';
import * as F from './fmt.js';
import * as S from './store.js';
import * as L from './live.js';
import { list } from './caps.js';

const MODULES = [
  { id: 'monitor', label: 'Monitor', load: () => import('./views/monitor.js') },
  { id: 'screener', label: 'Screener', load: () => import('./views/screener.js') },
  { id: 'comps', label: 'Comps', load: () => import('./views/comps.js') },
  { id: 'operacoes', label: 'Operações', load: () => import('./views/operacoes.js') },
  { id: 'investidores', label: 'Investidores', load: () => import('./views/investidores.js') },
  { id: 'ofertas', label: 'Ofertas', load: () => import('./views/ofertas.js') },
  { id: 'privadas', label: 'Privadas', load: () => import('./views/privadas.js') },
  { id: 'compradores', label: 'Compradores', load: () => import('./views/compradores.js') },
  { id: 'impacto', label: 'Impacto', load: () => import('./views/impacto.js') },
  { id: 'macro', label: 'Macro', load: () => import('./views/macro.js') },
  { id: 'copiloto', label: 'Copiloto', load: () => import('./views/copiloto.js') },
];
const HIDDEN = [
  { id: 'fontes', label: 'Fontes e método', load: () => import('./views/fontes.js') },
  { id: 'empresa', label: 'Companhia', load: () => import('./views/empresa.js') },
  { id: 'gestora', label: 'Gestora', load: () => import('./views/gestora.js') },
];
const BY_ID = new Map([...MODULES, ...HIDDEN].map((m) => [m.id, m]));

const $ = (id) => document.getElementById(id);
const sheet = $('sheet'), tablist = $('tablist'), nbox = $('nbox'), cmd = $('cmd'), cmdlist = $('cmdlist');

const state = {
  tabs: [],          // abas de entidade: { key, label, title }
  current: null,     // rota em exibição
  mounted: new Map(),
  session: { comps: [] },
};

/* ------------------------------------------------------------------ rotas */

function parse(hash) {
  const s = String(hash || '').replace(/^#/, '');
  let m;
  if ((m = /^empresa-(\d+)(?:-([a-z]+))?$/.exec(s))) return { key: `empresa-${m[1]}`, mod: 'empresa', cd: +m[1], sub: m[2] || null };
  if ((m = /^gestora-([a-z0-9-]+)$/.exec(s))) return { key: `gestora-${m[1]}`, mod: 'gestora', id: m[1] };
  const [mod, ...rest] = s.split('-');
  if (BY_ID.has(mod) && mod !== 'empresa' && mod !== 'gestora') return { key: mod, mod, sub: rest.join('-') || null };
  return { key: 'monitor', mod: 'monitor', sub: null };
}

const ctx = {
  session: state.session,
  go(hash) { if (location.hash === '#' + hash) route(); else location.hash = hash; },
  /** A página informa o código (caixa de nome) e o rótulo da aba quando souber. */
  name(key, code, title) {
    const t = state.tabs.find((x) => x.key === key);
    if (t && (t.label !== code || t.title !== title)) { t.label = code; t.title = title; drawTabs(); }
    const v = state.mounted.get(key);
    if (v) v.code = code;
    if (state.current && state.current.key === key) nbox.textContent = code;
    snapshot();
  },
  addComp(cd) {
    const set_ = state.session.comps;
    if (!set_.includes(cd)) set_.push(cd);
    state.mounted.get('comps')?.api?.refresh?.();
    snapshot();
    return set_.length;
  },
  toast,
  /** Guarda abas e conjunto de comps (entre recargas e entre versões da página). */
  save() { snapshot(); },
  /** Abre o painel de cotações (origem, horário, ligar e desligar as do dia). */
  quotes() { openQuotes(); },
};

async function route() {
  closePop();
  const r = parse(location.hash);
  const prev = state.current;
  state.current = r;
  if (r.mod === 'empresa' || r.mod === 'gestora') {
    if (!state.tabs.some((t) => t.key === r.key)) state.tabs.push({ key: r.key, label: r.mod === 'empresa' ? `CVM ${r.cd}` : 'Gestora', title: '' });
  }
  drawTabs();
  for (const [key, v] of state.mounted) v.el.hidden = key !== r.key;
  let v = state.mounted.get(r.key);
  if (v) {
    nbox.textContent = v.code;
    try { v.api?.onRoute?.(r); } catch (e) { console.error(e); }
    if (v.stale) { v.stale = false; redraw(v); }
    v.api?.onShow?.();
    return;
  }
  const mod = BY_ID.get(r.mod);
  const el = h('section', { class: 'view', 'data-view': r.key });
  v = { el, api: null, code: (mod.label || r.mod).toUpperCase() };
  state.mounted.set(r.key, v);
  sheet.append(el);
  nbox.textContent = v.code;
  const busy = h('div', { class: 'busy', role: 'progressbar', 'aria-label': 'Carregando' });
  el.append(busy);
  try {
    const m = await mod.load();
    v.api = (await m.mount(el, ctx, r)) || {};
  } catch (e) {
    console.error(e);
    const msg = String(e && e.message ? e.message : e);
    // Cópia local sem app/data: os dados são gerados pelo pipeline, não vêm com o código.
    const semDados = !window.claude && /HTTP 404/.test(msg);
    set(el, h('div', { class: 'empty' }, h('b', null, semDados ? 'Os dados ainda não foram gerados nesta cópia.' : 'Esta página não carregou.'),
      semDados ? `${msg} Rode "make dados" na raiz do repositório para baixar as fontes públicas e gravar app/data; o README explica as etapas.`
        : `${msg} Recarregue a página; se persistir, o arquivo de dados desta seção pode não ter sido publicado.`));
    state.mounted.delete(r.key);
    el.dataset.dead = '1';
    setTimeout(() => { if (state.current.key !== r.key) el.remove(); }, 0);
  } finally {
    busy.remove();
  }
  if (state.current.key !== r.key) el.hidden = true;
  void prev;
}

function closeTab(key) {
  const i = state.tabs.findIndex((t) => t.key === key);
  if (i < 0) return;
  state.tabs.splice(i, 1);
  const v = state.mounted.get(key);
  if (v) { try { v.api?.destroy?.(); } catch { /* nada a limpar */ } v.el.remove(); state.mounted.delete(key); }
  if (state.current && state.current.key === key) {
    const next = state.tabs[i] || state.tabs[i - 1];
    ctx.go(next ? next.key : 'screener');
  } else drawTabs();
  snapshot();
}

function drawTabs() {
  const cur = state.current?.key;
  set(tablist,
    MODULES.map((m) => h('a', { class: 'tab', href: '#' + m.id, 'aria-current': cur === m.id ? 'page' : null }, m.label)),
    state.tabs.length ? h('span', { class: 'tabsep', 'aria-hidden': 'true' }) : null,
    state.tabs.map((t) => h('span', { class: 'tab ent', 'aria-current': cur === t.key ? 'page' : null, title: t.title || null },
      h('a', { href: '#' + t.key, style: { color: 'inherit' } }, t.label),
      h('button', { class: 'x', type: 'button', 'aria-label': `Fechar ${t.label}`, onclick: (ev) => { ev.preventDefault(); closeTab(t.key); } }, icon('x', 12)))));
  const active = tablist.querySelector('[aria-current="page"]');
  if (active) active.scrollIntoView({ block: 'nearest', inline: 'nearest' });
}

/* ------------------------------------------------------------------ barra de status */

let coverage = null; // datas de cobertura dos arquivos (meta.json)
const quoteBtn = h('button', { type: 'button', class: 'qstat', 'aria-haspopup': 'dialog', 'aria-expanded': 'false' });

/** Rótulo curto do estado das cotações, para a barra de status. */
function quoteLabel() {
  const st = L.state, lv = S.live;
  if (st.phase === 'on' && lv.last != null) {
    return { tone: st.warn ? 'warn' : 'on', text: `Cotações ${F.dhm(lv.last)}`, hint: lv.delay ? `atraso de ${lv.delay} min` : '' };
  }
  if (st.phase === 'starting') return { tone: 'wait', text: 'Lendo cotações…', hint: '' };
  if (st.phase === 'error') return { tone: 'bad', text: 'Cotações do dia: ver aviso', hint: '' };
  const base = coverage?.cotacao ? `Cotações de ${F.date(coverage.cotacao)}` : 'Cotações';
  return { tone: 'off', text: base, hint: st.phase === 'off' ? 'ligar as do dia' : '' };
}
function paintQuote() {
  const q = quoteLabel();
  set(quoteBtn, h('i', { class: 'qdot ' + q.tone, 'aria-hidden': 'true' }), q.text, q.hint ? h('span', { class: 'qhint' }, q.hint) : null);
  quoteBtn.title = L.state.phase === 'on' ? 'Cotações do dia ligadas: ver origem, horário e opções' : 'De onde vêm as cotações e como ligar as do dia';
}

function quotePop(pop, close) {
  const st = L.state, lv = S.live;
  const body = h('div', { class: 'qpop' });
  const inp = h('input', { class: 'cellin', type: 'text', spellcheck: 'false', autocomplete: 'off', placeholder: 'Link da planilha do Google',
    value: st.planilha ? `https://docs.google.com/spreadsheets/d/${st.planilha}` : '', 'aria-label': 'Link da planilha de cotações' });
  const go = async (fn) => { close(); await fn(); };
  const lines = [];
  if (st.phase === 'unavailable') {
    lines.push(h('p', null, coverage?.cotacao ? (coverage.cotacao_b3 ? `Em uso: fechamento oficial de ${F.date(coverage.cotacao_b3)} na B3. `
      : `Em uso: fechamento de ${F.date(coverage.cotacao)}, calculado das carteiras de fundos que a CVM publica. `) : '',
      'As cotações do dia dependem do conector Google Sheets e só funcionam com o terminal aberto no claude.ai, na sua conta. Aqui você ainda pode digitar a cotação nas células amarelas.'));
  } else if (st.phase === 'on') {
    const n = lv.rows.size, hoje = lv.last != null ? [...lv.rows.values()].filter((q) => q.d === F.spDay(lv.last)).length : 0;
    lines.push(h('p', null, h('b', null, `Último negócio lido: ${F.dhm(lv.last)}.`), ` ${F.int(n)} códigos com preço, ${F.int(hoje)} negociados nesse pregão.`,
      lv.delay ? ` A fonte informa atraso de ${lv.delay} minutos.` : '', lv.at ? ` Leitura feita às ${F.hm(lv.at)}; a página relê a cada minuto.` : ''));
    if (st.warn) lines.push(h('p', { class: 'qwarn' }, st.warn));
  } else if (st.phase === 'error') {
    lines.push(h('p', { class: 'qwarn' }, st.error?.text || 'Não foi possível ler a planilha.'));
  } else {
    lines.push(h('p', null, coverage?.cotacao ? (coverage.cotacao_b3 ? `Em uso: fechamento oficial de ${F.date(coverage.cotacao_b3)} na B3. `
      : `Em uso: fechamento de ${F.date(coverage.cotacao)} (CVM, carteiras de fundos). `) : '',
      'Ligue para trazer o último negócio de cada ação da B3, com atraso de 15 minutos, e recalcular valor de mercado, valor da firma e múltiplos em todas as páginas.'));
  }
  if (st.phase !== 'unavailable') {
    lines.push(h('label', { class: 'qfield' }, h('span', null, 'Planilha'), inp));
    const acts = [];
    if (st.phase === 'on') {
      acts.push(h('button', { class: 'btn', type: 'button', onclick: () => go(() => L.refreshNow()) }, 'Atualizar agora'),
        h('button', { class: 'btn', type: 'button', onclick: () => go(() => L.turnOn(inp.value)) }, 'Trocar planilha'),
        h('button', { class: 'btn', type: 'button', onclick: () => go(async () => L.turnOff()) }, 'Desligar'));
    } else {
      acts.push(h('button', { class: 'btn on', type: 'button', disabled: st.phase === 'starting', onclick: () => go(() => L.turnOn(inp.value)) },
        st.phase === 'error' ? 'Tentar de novo' : 'Ligar cotações do dia'));
    }
    lines.push(h('div', { class: 'qacts' }, acts));
    inp.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') go(() => L.turnOn(inp.value)); });
    lines.push(h('p', { class: 'qsmall' }, 'A leitura usa a sua conta Google, pelo conector Google Sheets, e pede a sua autorização na primeira vez. A planilha traz os preços com a função GOOGLEFINANCE: é referência com atraso, não cotação em tempo real nem licença de dados de mercado. ',
      h('a', { href: '#fontes-cotacoes', onclick: () => close() }, 'Como montar a planilha e o que cada fonte cobre')));
  }
  set(body, h('h3', null, 'Cotações'), lines);
  pop.classList.add('wide');
  pop.append(body);
}
quoteBtn.addEventListener('click', () => popover(quoteBtn, quotePop));

/** Abre o painel de cotações a partir de qualquer página (botão "Ligar cotações do dia"). */
function openQuotes() { quoteBtn.scrollIntoView({ block: 'nearest', inline: 'nearest' }); popover(quoteBtn, quotePop); }

// Cotação nova: só as páginas que mostram valor de mercado são redesenhadas. A que está à vista, na hora (salvo se
// você estiver digitando ou com um menu aberto), mantendo a rolagem; as outras, quando voltarem a ser abertas.
const QUOTED = new Set(['monitor', 'screener', 'comps', 'empresa', 'compradores', 'impacto']);
let quoteTimer = null;
function typing() {
  const a = document.activeElement;
  return !!a && sheet.contains(a) && (/^(INPUT|TEXTAREA|SELECT)$/.test(a.tagName) || a.isContentEditable);
}
function redraw(v) {
  const keep = [...v.el.querySelectorAll('.scroll')].map((n) => [n, n.scrollTop]);
  try { v.api?.refresh?.(); } catch (e) { console.error(e); }
  for (const [n, top] of keep) if (n.isConnected && top) n.scrollTop = top;
}
function refreshForQuotes() {
  clearTimeout(quoteTimer);
  const here = state.current?.key;
  for (const [key, v] of state.mounted) if (key !== here && QUOTED.has(key.split('-')[0])) v.stale = true;
  const cur = here && QUOTED.has(state.current.mod) ? state.mounted.get(here) : null;
  if (!cur || !cur.api) return;
  if (typing() || document.querySelector('.pop')) {
    cur.stale = true;
    quoteTimer = setTimeout(() => { if (cur.stale && state.current?.key === here) { cur.stale = false; refreshForQuotes(); } }, 4000);
    return;
  }
  cur.stale = false;
  redraw(cur);
}

async function drawStatus() {
  const el = $('status');
  let cov = '';
  try {
    const m = await S.meta();
    coverage = m.cobertura;
    cov = `CVM até ${F.quarter(m.cobertura.ultimo_trimestre)}`;
  } catch { cov = 'Dados não carregados'; }
  const unit = h('button', { type: 'button', title: 'Trocar a unidade monetária das tabelas' }, F.unitShort());
  unit.addEventListener('click', () => {
    F.prefs.unit = { mil: 'mi', mi: 'bi', bi: 'mil' }[F.prefs.unit];
    unit.textContent = F.unitShort();
    try { localStorage.setItem('rvz:unit', F.prefs.unit); } catch { /* preferência só desta sessão */ }
    for (const v of state.mounted.values()) { try { v.api?.refresh?.(); } catch (e) { console.error(e); } }
    snapshot();
  });
  paintQuote();
  set(el,
    h('span', { class: 'opt legendkey', title: 'Convenção de cores dos números' },
      h('b', { class: 'rep' }, 'Reportado'), h('b', { class: 'calc' }, 'Calculado'), h('b', { style: { color: 'var(--link)' } }, 'Vínculo')),
    quoteBtn,
    unit,
    h('a', { href: '#fontes', class: 'opt', style: { color: 'inherit' } }, cov));
}

/* ------------------------------------------------------------------ barra de comando */

let sugg = [], pick = -1, fundsIdx = null, privIdx = null, privLoading = null, hasDeals = false;
S.has('deals').then((yes) => { hasDeals = yes; }).catch(() => {});

// O índice de empresas fechadas é grande: só é carregado quando a busca tem três letras ou mais.
function ensurePriv() {
  if (privIdx || privLoading) return;
  privLoading = S.has('privadas').then((yes) => yes && import('./views/privadas.js').then((m) => m.index()).then((ix) => {
    privIdx = ix;
    if (document.activeElement === cmd && cmd.value.trim().length >= 3) onInput();
  })).catch(() => { privLoading = null; });
}

function pageHits(q) {
  const s = F.norm(q);
  return [...MODULES, HIDDEN[0]].filter((m) => !s || F.norm(m.label).includes(s) || m.id.startsWith(s))
    .map((m) => ({ kind: 'Páginas', c1: m.label, c2: PAGE_HINT[m.id] || '', run: () => ctx.go(m.id) }));
}
const PAGE_HINT = {
  monitor: 'O que saiu nos últimos dias', screener: 'Filtrar companhias abertas', comps: 'Comparáveis e faixa de valor',
  operacoes: 'CADE, fatos relevantes, laudos, OPAs', investidores: 'Gestoras e fundos de participações', ofertas: 'Emissões e ranking de coordenadores',
  privadas: 'Empresas fechadas por setor e porte', compradores: 'Listas de compradores por mandato', impacto: 'Simular uma aquisição nas listadas', macro: 'Juros, câmbio, inflação, atividade',
  copiloto: 'Perguntar ao Claude sobre os dados', fontes: 'De onde vem cada número',
};

async function suggest(q) {
  const out = [];
  const text = q.trim();
  const mcmd = /^comps\s+(.+)$/i.exec(text);
  if (mcmd) {
    const idx = await S.companies();
    const found = mcmd[1].split(/[\s,;]+/).map((t) => idx.byTicker.get(t.toUpperCase())).filter(Boolean);
    if (found.length) {
      out.push({ kind: 'Comando', c1: 'Comps', c2: found.map((e) => e.code).join(', '), c3: 'abrir comparáveis',
        run: () => { for (const e of found) ctx.addComp(e.cd); ctx.go('comps'); } });
    }
  }
  if (text) {
    const idx = await S.companies();
    for (const e of S.searchCompanies(idx, text, 9)) {
      out.push({ kind: 'Companhias', c1: e.tks[0] || '', c2: e.nome, c3: [e.setor, e.sit === 'A' ? null : 'registro cancelado'].filter(Boolean).join(', '),
        run: () => ctx.go(`empresa-${e.cd}`) });
    }
    if (fundsIdx) {
      const s = F.norm(text);
      if (s.length >= 2) {
        for (const g of fundsIdx.gestoras.filter((g) => g.k.includes(s)).slice(0, 4)) {
          out.push({ kind: 'Gestoras', c1: '', c2: F.title(g.nome), c3: `${g.fundos} FIPs, ${F.brl(g.pl)}`, run: () => ctx.go('gestora-' + S.gestoraSlug(g.id)) });
        }
      }
    }
    if (privIdx && text.length >= 3) {
      for (const p of privIdx.search(text, 5)) out.push({ kind: 'Empresas privadas', c1: '', c2: p.nome, c3: p.sub, run: () => { ctx.session.privada = p.id; ctx.go('privadas'); state.mounted.get('privadas')?.api?.open?.(p.id); } });
    }
    if (hasDeals && text.length >= 3 && !mcmd) {
      out.push({ kind: 'Buscar em', c1: 'CADE', c2: `Atos de concentração com "${text}"`, c3: 'requerente, grupo ou setor',
        run: () => { ctx.session.busca = { cade: text }; ctx.go('operacoes-cade'); state.mounted.get('operacoes')?.api?.onRoute?.({ sub: 'cade' }); } });
    }
  }
  out.push(...pageHits(text));
  return out;
}

function drawSugg() {
  if (!sugg.length) { cmdlist.hidden = true; cmd.setAttribute('aria-expanded', 'false'); return; }
  let last = null;
  const kids = [];
  sugg.forEach((x, i) => {
    if (x.kind !== last) { kids.push(h('div', { class: 'cmdgrp' }, x.kind)); last = x.kind; }
    kids.push(h('div', { class: 'cmdrow', role: 'option', id: 'sg' + i, 'aria-selected': String(i === pick),
      onpointerdown: (ev) => { ev.preventDefault(); run(i); } },
      h('span', { class: 'c1' }, x.c1), h('span', { class: 'c2' }, x.c2), x.c3 ? h('span', { class: 'c3' }, x.c3) : null));
  });
  kids.push(h('div', { class: 'cmdhint' }, 'Enter abre. Setas escolhem. Para comparar: comps PETR4 PRIO3 BRAV3.'));
  set(cmdlist, kids);
  cmdlist.hidden = false;
  cmd.setAttribute('aria-expanded', 'true');
  cmd.setAttribute('aria-activedescendant', pick >= 0 ? 'sg' + pick : '');
  if (pick >= 0) $('sg' + pick)?.scrollIntoView({ block: 'nearest' });
}
function run(i) {
  const x = sugg[i];
  if (!x) return;
  cmd.value = '';
  sugg = []; pick = -1;
  drawSugg();
  cmd.blur();
  x.run();
}
let seq = 0;
async function onInput() {
  const my = ++seq;
  if (cmd.value.trim().length >= 3) ensurePriv();
  const list = await suggest(cmd.value);
  if (my !== seq) return;
  sugg = list;
  pick = cmd.value.trim() && list.length ? 0 : -1;
  drawSugg();
}
cmd.addEventListener('input', onInput);
cmd.addEventListener('focus', () => {
  onInput();
  if (!fundsIdx) S.funds().then((f) => { fundsIdx = f; }).catch(() => {});
});
cmd.addEventListener('blur', () => setTimeout(() => { sugg = []; drawSugg(); }, 120));
cmd.addEventListener('keydown', (ev) => {
  if (ev.key === 'ArrowDown') { ev.preventDefault(); pick = Math.min(sugg.length - 1, pick + 1); drawSugg(); }
  else if (ev.key === 'ArrowUp') { ev.preventDefault(); pick = Math.max(0, pick - 1); drawSugg(); }
  else if (ev.key === 'Enter') { ev.preventDefault(); if (pick >= 0) run(pick); else if (sugg.length && cmd.value.trim()) run(0); }
  else if (ev.key === 'Escape') { cmd.value = ''; cmd.blur(); }
});
document.addEventListener('keydown', (ev) => {
  const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || '') || document.activeElement?.isContentEditable;
  if ((ev.key === '/' && !typing) || ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'k')) { ev.preventDefault(); cmd.focus(); cmd.select(); }
});

/* ------------------------------------------------------------------ estado entre versões e início */

function snapshot() {
  window.claude?.hot?.snapshot?.(() => ({ tabs: state.tabs, comps: state.session.comps, unit: F.prefs.unit }));
  try { localStorage.setItem('rvz:tabs', JSON.stringify(state.tabs)); localStorage.setItem('rvz:comps', JSON.stringify(state.session.comps)); } catch { /* opcional */ }
}

function start(saved) {
  let ls = {};
  try {
    ls = { tabs: JSON.parse(localStorage.getItem('rvz:tabs') || 'null'), comps: JSON.parse(localStorage.getItem('rvz:comps') || 'null'), unit: localStorage.getItem('rvz:unit') };
  } catch { ls = {}; }
  const tabs = saved?.tabs || ls.tabs;
  if (Array.isArray(tabs)) state.tabs = tabs.filter((t) => t && typeof t.key === 'string' && /^(empresa|gestora)-[a-z0-9-]+$/.test(t.key)).slice(0, 14);
  const comps = saved?.comps || ls.comps;
  if (Array.isArray(comps)) state.session.comps.push(...comps.filter((x) => Number.isInteger(x)).slice(0, 40));
  const unit = saved?.unit || ls.unit;
  if (unit === 'mil' || unit === 'mi' || unit === 'bi') F.prefs.unit = unit;
  add($('help'), [icon('help')]);
  drawStatus();
  // Cotações digitadas (células amarelas) valem em todas as páginas e ficam guardadas.
  let sig = '';
  list('precos').onChange(async (l) => {
    const rows = l.values().filter((v) => F.ok(v.px) && v.px > 0).map((v) => [v.id, v.px]).sort();
    const next = JSON.stringify(rows);
    if (next === sig) return;
    sig = next;
    const idx = await S.companies();
    S.overrides.clear();
    for (const [tk, px] of rows) S.overrides.set(tk, px);
    S.revalue(idx);
    for (const v of state.mounted.values()) { try { v.api?.refresh?.(); } catch (e) { console.error(e); } }
  });
  // Cotações do dia: cada leitura recalcula valor de mercado e múltiplos.
  L.subscribe((why) => {
    paintQuote();
    if (why === 'error' && L.state.error?.text) toast(L.state.error.text);
    if (why === 'data' || why === 'off' || why === 'error') refreshForQuotes();
  });
  L.init();
  window.addEventListener('hashchange', route);
  route();
}

if (window.claude?.hot?.ready) window.claude.hot.ready(start); else start(window.claude?.hot?.data ?? {});
