// Peças de interface: criação de DOM, ícones, tabela (virtual ou estática), menus, blocos.
// Todo texto vindo de dados entra como nó de texto — nunca como HTML.
import * as F from './fmt.js';

export function h(tag, attrs, ...kids) {
  const el = document.createElement(tag);
  if (attrs) {
    for (const [k, v] of Object.entries(attrs)) {
      if (v == null || v === false) continue;
      if (k === 'class') el.className = v;
      else if (k === 'style' && typeof v === 'object') Object.assign(el.style, v);
      else if (k === 'dataset') Object.assign(el.dataset, v);
      else if (k.startsWith('on') && typeof v === 'function') el.addEventListener(k.slice(2), v);
      else if (typeof v === 'boolean') { if (k in el) el[k] = v; else el.setAttribute(k, ''); }
      else if (k === 'value') el.value = v;
      else el.setAttribute(k, v);
    }
  }
  add(el, kids);
  return el;
}
export function add(el, kids) {
  for (const k of kids) {
    if (k == null || k === false || k === '') continue;
    if (Array.isArray(k)) add(el, k);
    else el.append(k.nodeType ? k : document.createTextNode(String(k)));
  }
  return el;
}
/** Tirar da página um campo em foco dispara o "blur" dele; melhor que aconteça antes de mexer na árvore. */
function settle(el) {
  const active = document.activeElement;
  if (active && active !== document.body && el.contains(active) && typeof active.blur === 'function') active.blur();
}
export function clear(el) { settle(el); el.replaceChildren(); return el; }
/**
 * Troca o conteúdo de um elemento. Se, ao perder o foco, um campo lá dentro redesenhar este mesmo elemento,
 * vale o desenho dele (é o mais novo) e esta chamada não faz mais nada.
 */
const turn = new WeakMap();
export function set(el, ...kids) {
  const mine = (turn.get(el) || 0) + 1;
  turn.set(el, mine);
  settle(el);
  if (turn.get(el) !== mine) return el;
  const frag = document.createDocumentFragment();
  add(frag, kids);
  el.replaceChildren(frag);
  return el;
}

const SVG = 'http://www.w3.org/2000/svg';
export function s(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG, tag);
  if (attrs) for (const [k, v] of Object.entries(attrs)) if (v != null && v !== false) el.setAttribute(k, v);
  for (const k of kids.flat()) if (k != null && k !== false) el.append(k.nodeType ? k : document.createTextNode(String(k)));
  return el;
}

const ICONS = {
  search: 'M7 12a5 5 0 1 0 0-10 5 5 0 0 0 0 10Zm3.6-1.4L14 14',
  star: 'M8 1.8l1.9 3.9 4.3.6-3.1 3 .7 4.3L8 11.6l-3.8 2 .7-4.3-3.1-3 4.3-.6L8 1.8Z',
  plus: 'M8 3v10M3 8h10',
  x: 'M4 4l8 8M12 4l-8 8',
  down: 'M4 6l4 4 4-4',
  up: 'M4 10l4-4 4 4',
  right: 'M6 4l4 4-4 4',
  ext: 'M9 3h4v4M13 3L7.5 8.5M11 9.5V13H3V5h3.5',
  copy: 'M5.5 5.5V3h7.5v7.5h-2.5M3 5.5h7.5V13H3V5.5Z',
  sheet: 'M3 2.5h10v11H3v-11ZM3 6h10M3 9.5h10M7 6v7.5',
  chart: 'M3 13V3M3 13h10M6 11V8M9 11V5M12 11V7',
  table: 'M2.5 3.5h11v9h-11v-9ZM2.5 6.5h11M2.5 9.5h11M6.5 6.5v6',
  info: 'M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12ZM8 7.2v3.6M8 5.1v.2',
  warn: 'M8 2.2l6 10.8H2L8 2.2ZM8 6.6v3M8 11.3v.2',
  check: 'M3.5 8.5l3 3 6-7',
  trash: 'M3 4.5h10M6.5 4.5V3h3v1.5M4.5 4.5l.5 8.5h6l.5-8.5',
  send: 'M2.5 8L13.5 3l-3 10-2.6-4.2L2.5 8Zm5.4.8L13.5 3',
  filter: 'M2.5 3.5h11L9.5 8.4v4.1l-3 1V8.4L2.5 3.5Z',
  save: 'M3 3h8l2 2v8H3V3Zm2.5 0v3.5h5V3M5.5 13V9.5h5V13',
  help: 'M8 14A6 6 0 1 0 8 2a6 6 0 0 0 0 12ZM6.3 6.3a1.8 1.8 0 1 1 2.6 1.6c-.6.3-.9.7-.9 1.4M8 11.2v.2',
  paste: 'M5.5 3H4v10.5h8V3h-1.5M5.5 2h5v2.5h-5V2ZM6 7.5h4M6 10h4',
  spark: 'M8 2l1.3 3.9L13 7.2 9.3 8.5 8 12.5 6.7 8.5 3 7.2l3.7-1.3L8 2Z',
  doc: 'M4 2h5.5L12.5 5v9H4V2Zm5.5 0v3h3M6 8.5h4.5M6 11h4.5',
  people: 'M6 8a2.5 2.5 0 1 0 0-5 2.5 2.5 0 0 0 0 5Zm-4 5.5c.3-2.2 1.9-3.5 4-3.5s3.7 1.3 4 3.5M11 7.8a2.2 2.2 0 1 0-.6-4.3M12 10.2c1.2.4 1.9 1.5 2.1 3.3',
  pin: 'M8 14s4.5-4.2 4.5-7.5a4.5 4.5 0 1 0-9 0C3.5 9.8 8 14 8 14Zm0-6a1.6 1.6 0 1 0 0-3.2A1.6 1.6 0 0 0 8 8Z',
  edit: 'M3 13l.6-2.9L10.8 3l2.2 2.2-7.2 7.2L3 13Zm6.6-8.8l2.2 2.2',
  list: 'M5.5 4h8M5.5 8h8M5.5 12h8M2.5 4h.2M2.5 8h.2M2.5 12h.2',
  refresh: 'M13 8a5 5 0 1 1-1.5-3.6M13 3v2.8h-2.8',
};
export function icon(name, size = 16) {
  const fill = name === 'starOn';
  const el = s('svg', { width: size, height: size, viewBox: '0 0 16 16', fill: fill ? 'currentColor' : 'none', stroke: 'currentColor',
    'stroke-width': 1.4, 'stroke-linecap': 'round', 'stroke-linejoin': 'round', 'aria-hidden': 'true' });
  el.append(s('path', { d: ICONS[fill ? 'star' : name] || ICONS.info }));
  return el;
}

export function toast(msg, ms = 3200) {
  document.querySelectorAll('.toast').forEach((t) => t.remove());
  const el = h('div', { class: 'toast', role: 'status' }, msg);
  document.body.append(el);
  setTimeout(() => el.remove(), ms);
}

/** Copia texto; só funciona a partir de um clique. */
export async function copyText(text, okMsg = 'Copiado.') {
  try {
    await navigator.clipboard.writeText(text);
    toast(okMsg);
    return true;
  } catch {
    const ta = h('textarea', { style: { position: 'fixed', opacity: 0 } });
    ta.value = text;
    document.body.append(ta);
    ta.select();
    let done = false;
    try { done = document.execCommand('copy'); } catch { /* sem área de transferência */ }
    ta.remove();
    toast(done ? okMsg : 'O navegador bloqueou a cópia. Selecione a tabela e use Ctrl+C.');
    return done;
  }
}

/* ------------------------------------------------------------------ colunas */

const tone = (v, rep) => (F.ok(v) && v < 0 ? 'neg' : rep ? 'rep' : 'calc');
const DIV = { mil: 1, mi: 1e3, bi: 1e6 };

/** Fábricas de coluna. `rep: true` marca dado reportado (azul); o padrão é calculado (preto). */
export const C = {
  text: (id, label, get, o = {}) => ({ id, label, get, width: 160, kind: 'text', ...o }),
  money: (id, label, get, o = {}) => ({
    id, label, get, align: 'r', width: 92, kind: 'money', rep: !!o.rep,
    text: (r) => F.money(get(r), o.dec), cls: (r) => tone(get(r), o.rep),
    exp: (r) => (F.ok(get(r)) ? get(r) / DIV[F.prefs.unit] : null), ...o,
  }),
  brl: (id, label, get, o = {}) => ({   // valores guardados em reais
    id, label, get, align: 'r', width: 96, kind: 'money', rep: !!o.rep,
    text: (r) => (F.ok(get(r)) ? F.num(get(r) / 1e6, o.dec ?? 1) : F.DASH), cls: (r) => tone(get(r), o.rep),
    exp: (r) => (F.ok(get(r)) ? get(r) / 1e6 : null), ...o,
  }),
  pct: (id, label, get, o = {}) => ({
    id, label, get, align: 'r', width: 72, kind: 'pct', rep: !!o.rep,
    text: (r) => F.pct(get(r), o.dec ?? 1), cls: (r) => tone(get(r), o.rep), ...o,
  }),
  mult: (id, label, get, o = {}) => ({
    id, label, get, align: 'r', width: 70, kind: 'mult',
    text: (r) => F.mult(get(r), o.dec ?? 1), cls: (r) => tone(get(r), false), ...o,
  }),
  lev: (id, label, get, o = {}) => ({
    id, label, get, align: 'r', width: 78, kind: 'mult', title: 'Dívida líquida sobre EBITDA; "caixa líq." quando o caixa supera a dívida',
    text: (r) => F.lev(get(r)), cls: () => 'calc', ...o,
  }),
  int: (id, label, get, o = {}) => ({
    id, label, get, align: 'r', width: 80, kind: 'int', rep: !!o.rep,
    text: (r) => F.int(get(r)), cls: () => (o.rep ? 'rep' : 'calc'), ...o,
  }),
  date: (id, label, get, o = {}) => ({ id, label, get, width: 84, kind: 'text', text: (r) => F.date(get(r)), exp: (r) => F.date(get(r)), cls: () => 'muted', ...o }),
};

const collator = new Intl.Collator('pt-BR', { sensitivity: 'base', numeric: true });
function compare(a, b) {
  const na = a == null || a === '' || (typeof a === 'number' && !Number.isFinite(a));
  const nb = b == null || b === '' || (typeof b === 'number' && !Number.isFinite(b));
  if (na || nb) return na && nb ? 0 : na ? 1 : -1;
  if (typeof a === 'number' && typeof b === 'number') return a - b;
  return collator.compare(String(a), String(b));
}

/* ------------------------------------------------------------------ tabela */

/**
 * Tabela com ordenação, seleção de linha e navegação por teclado.
 * `virtual: true` (padrão) desenha só as linhas visíveis e ocupa a altura do contêiner;
 * `virtual: false` desenha tudo e cresce com o conteúdo.
 */
export class Table {
  constructor(o) {
    this.o = { rowHeight: 24, overscan: 10, virtual: true, ...o };
    this.cols = o.columns;
    this.sort = o.sort || null; // { id, dir: 1 | -1 }
    this.sel = -1;
    this.range = null;
    this.src = [];
    this.rows = [];
    const cls = 't' + (o.model ? ' model' : '') + (o.className ? ' ' + o.className : '');
    this.table = h('table', { class: cls });
    this.table.style.minWidth = this.cols.reduce((sum, c) => sum + (c.width || c.min || 140), 0) + 'px';
    this.table.append(h('colgroup', null, this.cols.map((c) => h('col', c.width ? { style: { width: c.width + 'px' } } : null))));
    this.thead = h('thead');
    this.tbody = h('tbody');
    this.table.append(this.thead, this.tbody);
    this.el = h('div', { class: 'vt', tabindex: 0, role: 'group', 'aria-label': o.label || 'Tabela' }, this.table);
    if (!this.o.virtual) { this.el.style.flex = 'none'; this.el.style.overflowY = 'visible'; }
    this.drawHead();
    if (this.o.virtual) {
      this.el.addEventListener('scroll', () => this.draw(), { passive: true });
      new ResizeObserver(() => this.draw()).observe(this.el);
    }
    this.tbody.addEventListener('click', (ev) => {
      const tr = ev.target.closest('tr[data-i]');
      if (!tr) return;
      this.select(+tr.dataset.i, false);
      if (this.o.onOpen && this.o.openOnClick && !ev.target.closest('a,button,input')) this.o.onOpen(this.rows[this.sel]);
    });
    this.tbody.addEventListener('dblclick', (ev) => {
      const tr = ev.target.closest('tr[data-i]');
      if (tr && this.o.onOpen && !ev.target.closest('a,button,input')) this.o.onOpen(this.rows[+tr.dataset.i]);
    });
    this.el.addEventListener('keydown', (ev) => this.key(ev));
    this.setRows(o.rows || []);
  }

  drawHead() {
    const tr = h('tr');
    this.cols.forEach((c, i) => {
      const sorted = this.sort && this.sort.id === c.id;
      const th = h('th', {
        class: [c.align === 'r' ? 'num' : c.align === 'c' ? 'ctr' : '', i === 0 && this.o.stick !== false ? 'stick' : ''].join(' ').trim() || null,
        title: c.title || null, scope: 'col',
        'aria-sort': sorted ? (this.sort.dir > 0 ? 'ascending' : 'descending') : null,
      });
      if (c.sortable === false) th.append(c.label);
      else {
        th.append(h('button', { class: 'sortb', type: 'button', onclick: () => this.sortBy(c.id) },
          h('span', null, c.label), sorted ? icon(this.sort.dir > 0 ? 'up' : 'down', 10) : null));
      }
      tr.append(th);
    });
    set(this.thead, tr);
  }

  sortBy(id) {
    const c = this.cols.find((x) => x.id === id);
    const first = c.kind === 'text' ? 1 : -1; // números começam do maior
    this.sort = this.sort && this.sort.id === id ? { id, dir: -this.sort.dir } : { id, dir: first };
    this.drawHead();
    this.applySort();
    this.sel = -1;
    this.range = null;
    if (this.o.virtual) this.el.scrollTop = 0;
    this.draw(true);
    this.o.onSort?.(this.sort);
  }

  applySort() {
    if (!this.sort) { this.rows = this.src; return; }
    const c = this.cols.find((x) => x.id === this.sort.id);
    if (!c) { this.rows = this.src; return; }
    const get = c.sortGet || c.get, dir = this.sort.dir;
    const keyed = this.src.map((r, i) => [get(r), i, r]);
    keyed.sort((a, b) => {
      const na = a[0] == null || a[0] === '' || (typeof a[0] === 'number' && !Number.isFinite(a[0]));
      const nb = b[0] == null || b[0] === '' || (typeof b[0] === 'number' && !Number.isFinite(b[0]));
      if (na || nb) return na && nb ? a[1] - b[1] : na ? 1 : -1; // vazios sempre no fim
      return dir * compare(a[0], b[0]) || a[1] - b[1];
    });
    this.rows = keyed.map((k) => k[2]);
  }

  /** Troca o conjunto de colunas mantendo linhas, filtro e, se possível, a ordenação. */
  setColumns(cols) {
    this.cols = cols;
    this.table.style.minWidth = cols.reduce((sum, c) => sum + (c.width || c.min || 140), 0) + 'px';
    set(this.table.querySelector('colgroup'), cols.map((c) => h('col', c.width ? { style: { width: c.width + 'px' } } : null)));
    if (this.sort && !cols.some((c) => c.id === this.sort.id)) this.sort = null;
    this.drawHead();
    this.applySort();
    this.draw(true);
  }

  setRows(rows, keepScroll = false) {
    this.src = rows;
    this.applySort();
    this.sel = -1;
    this.range = null;
    if (!keepScroll && this.o.virtual) this.el.scrollTop = 0;
    this.draw(true);
  }

  row(r, i) {
    const tr = h('tr', { 'data-i': i, class: [i === this.sel ? 'sel' : '', this.o.rowClass ? this.o.rowClass(r) : ''].join(' ').trim() || null });
    this.cols.forEach((c, j) => {
      const td = document.createElement('td');
      let cls = c.align === 'r' ? 'num' : c.align === 'c' ? 'ctr' : '';
      if (j === 0 && this.o.stick !== false) cls += ' stick';
      if (c.cls) { const x = c.cls(r); if (x) cls += ' ' + x; }
      if (cls) td.className = cls.trim();
      if (c.cell) { const out = c.cell(r, td); if (out != null) add(td, [out]); }
      else {
        const v = c.text ? c.text(r) : c.get(r);
        td.textContent = v == null || v === '' ? F.DASH : String(v);
        if (c.kind === 'text' && v) td.title = String(v);
      }
      tr.append(td);
    });
    return tr;
  }

  draw(force) {
    const n = this.rows.length;
    if (!n) {
      set(this.tbody, h('tr', { class: 'sp' }, h('td', { colspan: this.cols.length },
        h('div', { class: 'empty' }, this.o.empty || 'Nenhuma linha para os filtros atuais.'))));
      this.range = null;
      return;
    }
    if (!this.o.virtual) {
      if (!force) return;
      const frag = document.createDocumentFragment();
      for (let i = 0; i < n; i++) frag.append(this.row(this.rows[i], i));
      if (this.o.foot) for (const tr of this.o.foot(this.rows)) frag.append(tr);
      set(this.tbody, frag);
      return;
    }
    const rh = this.o.rowHeight;
    const first = Math.max(0, Math.floor(this.el.scrollTop / rh) - this.o.overscan);
    const last = Math.min(n, Math.ceil((this.el.scrollTop + (this.el.clientHeight || 600)) / rh) + this.o.overscan);
    if (!force && this.range && this.range[0] === first && this.range[1] === last) return;
    this.range = [first, last];
    const frag = document.createDocumentFragment();
    frag.append(h('tr', { class: 'sp' }, h('td', { colspan: this.cols.length, style: { height: first * rh + 'px' } })));
    for (let i = first; i < last; i++) frag.append(this.row(this.rows[i], i));
    frag.append(h('tr', { class: 'sp' }, h('td', { colspan: this.cols.length, style: { height: (n - last) * rh + 'px' } })));
    set(this.tbody, frag);
  }

  select(i, scroll = true) {
    if (i < 0 || i >= this.rows.length) return;
    this.sel = i;
    if (scroll && this.o.virtual) {
      const rh = this.o.rowHeight, head = 26, top = head + i * rh;
      if (top < this.el.scrollTop + head) this.el.scrollTop = top - head;
      else if (top + rh > this.el.scrollTop + this.el.clientHeight) this.el.scrollTop = top + rh - this.el.clientHeight;
    }
    this.draw(true);
    this.o.onSelect?.(this.rows[i]);
  }

  key(ev) {
    if (ev.target !== this.el) return;
    const page = Math.max(1, Math.floor((this.el.clientHeight - 26) / this.o.rowHeight) - 1);
    const move = { ArrowDown: 1, ArrowUp: -1, PageDown: page, PageUp: -page }[ev.key];
    if (move != null) { ev.preventDefault(); this.select(Math.max(0, Math.min(this.rows.length - 1, (this.sel < 0 ? -1 : this.sel) + move))); return; }
    if (ev.key === 'Home') { ev.preventDefault(); this.select(0); return; }
    if (ev.key === 'End') { ev.preventDefault(); this.select(this.rows.length - 1); return; }
    if (ev.key === 'Enter' && this.sel >= 0 && this.o.onOpen) { ev.preventDefault(); this.o.onOpen(this.rows[this.sel]); return; }
    if ((ev.ctrlKey || ev.metaKey) && ev.key.toLowerCase() === 'c' && this.sel >= 0 && !String(getSelection())) {
      ev.preventDefault();
      copyText(matrixToTSV([this.cols.map((c) => c.label), exportRow(this.cols, this.rows[this.sel])]), 'Linha copiada.');
    }
  }

  /** Cabeçalho + linhas, com números crus, para copiar ou exportar. */
  matrix() { return [this.cols.map((c) => c.label), ...this.rows.map((r) => exportRow(this.cols, r))]; }
  kinds() { return this.cols.map((c) => ({ kind: c.kind || 'text', rep: !!c.rep })); }
}

function exportRow(cols, r) {
  return cols.map((c) => {
    const v = c.exp ? c.exp(r) : c.get(r);
    if (v == null) return null;
    if (typeof v === 'number') return Number.isFinite(v) ? v : null;
    return String(v);
  });
}

/** Matriz → texto separado por tabulação, com vírgula decimal (cola direto no Excel em português). */
export function matrixToTSV(m) {
  return m.map((row) => row.map((v) => {
    if (v == null) return '';
    if (typeof v === 'number') return String(Math.round(v * 1e6) / 1e6).replace('.', ',');
    return String(v).replace(/[\t\r\n]+/g, ' ');
  }).join('\t')).join('\n');
}

/* ------------------------------------------------------------------ controles */

export function segmented(options, value, onChange, label) {
  const el = h('div', { class: 'seg', role: 'group', 'aria-label': label || null });
  const draw = (v) => set(el, options.map(([val, text]) => h('button', {
    type: 'button', 'aria-pressed': String(val === v), onclick: () => { if (val !== el.value) { el.value = val; draw(val); onChange(val); } },
  }, text)));
  el.value = value;
  draw(value);
  return el;
}

let openPop = null;
export function closePop() { if (openPop) { openPop(); openPop = null; } }

/** Abre um menu ancorado num botão. `build(pop, close)` preenche o conteúdo. */
export function popover(anchor, build) {
  closePop();
  const pop = h('div', { class: 'pop', role: 'dialog' });
  const close = () => {
    pop.remove();
    document.removeEventListener('pointerdown', outside, true);
    document.removeEventListener('keydown', esc, true);
    window.removeEventListener('resize', close);
    anchor.setAttribute('aria-expanded', 'false');
    if (openPop === close) openPop = null;
  };
  const outside = (ev) => { if (!pop.contains(ev.target) && !anchor.contains(ev.target)) close(); };
  const esc = (ev) => { if (ev.key === 'Escape') { ev.stopPropagation(); close(); anchor.focus(); } };
  build(pop, close);
  document.body.append(pop);
  const r = anchor.getBoundingClientRect(), pw = pop.offsetWidth, ph = pop.offsetHeight;
  let left = Math.min(r.left, window.innerWidth - pw - 8);
  let top = r.bottom + 3;
  if (top + ph > window.innerHeight - 8 && r.top - ph - 3 > 8) top = r.top - ph - 3;
  pop.style.left = Math.max(8, left) + 'px';
  pop.style.top = Math.max(8, top) + 'px';
  anchor.setAttribute('aria-expanded', 'true');
  setTimeout(() => {
    document.addEventListener('pointerdown', outside, true);
    document.addEventListener('keydown', esc, true);
    window.addEventListener('resize', close);
  }, 0);
  openPop = close;
  const first = pop.querySelector('input,button,select,textarea');
  if (first) first.focus();
  return close;
}

let uid = 0;
export const nextId = (p = 'f') => `${p}${++uid}`;

/** Filtro de múltipla escolha: botão com contagem + lista de caixas. */
export function multiFilter({ label, options, selected, onChange }) {
  const btn = h('button', { class: 'btn', type: 'button', 'aria-haspopup': 'dialog' });
  const paint = () => {
    set(btn, label, selected.size ? h('span', { class: 'n' }, String(selected.size)) : null, icon('down', 10));
    btn.classList.toggle('on', selected.size > 0);
  };
  btn.addEventListener('click', () => {
    if (btn.getAttribute('aria-expanded') === 'true') { closePop(); return; }
    popover(btn, (pop) => {
      const opts = typeof options === 'function' ? options() : options;
      const list = h('div');
      const drawList = (q) => {
        const nq = F.norm(q);
        set(list, opts.filter((o) => !nq || F.norm(o.label).includes(nq)).map((o) => {
          const id = nextId('o');
          return h('label', { class: 'opt', for: id },
            h('input', { type: 'checkbox', id, checked: selected.has(o.value), onchange: (ev) => {
              if (ev.target.checked) selected.add(o.value); else selected.delete(o.value);
              paint(); onChange(selected);
            } }),
            h('span', { class: 'l' }, o.label), o.count != null ? h('span', { class: 'c' }, F.int(o.count)) : null);
        }));
      };
      if (opts.length > 9) {
        const q = h('input', { class: 'inp', type: 'search', id: nextId('q'), placeholder: 'Filtrar a lista', 'aria-label': 'Filtrar a lista', oninput: () => drawList(q.value) });
        pop.append(h('div', { class: 'ph' }, q));
      }
      drawList('');
      pop.append(list, h('div', { class: 'pf' },
        h('button', { class: 'btn sm bare', type: 'button', onclick: () => { selected.clear(); paint(); onChange(selected); drawList(''); } }, 'Limpar'),
        h('button', { class: 'btn sm', type: 'button', onclick: () => closePop() }, 'Fechar')));
    });
  });
  paint();
  btn.repaint = paint;
  return btn;
}

/** Filtro de faixa numérica: botão + dois campos. `state` = { min, max } (números ou null). */
export function rangeFilter({ label, unit, state, onChange, step }) {
  const btn = h('button', { class: 'btn', type: 'button', 'aria-haspopup': 'dialog' });
  const show = (v) => F.num(v, Number.isInteger(v) ? 0 : 1);
  const paint = () => {
    const on = state.min != null || state.max != null;
    const txt = !on ? label
      : state.min != null && state.max != null ? `${label}: ${show(state.min)} a ${show(state.max)}`
        : state.min != null ? `${label} ≥ ${show(state.min)}` : `${label} ≤ ${show(state.max)}`;
    set(btn, txt, icon('down', 10));
    btn.classList.toggle('on', on);
  };
  const parse = F.parse;
  btn.addEventListener('click', () => {
    if (btn.getAttribute('aria-expanded') === 'true') { closePop(); return; }
    popover(btn, (pop) => {
      const a = h('input', { class: 'inp', id: nextId('r'), inputmode: 'decimal', placeholder: 'mínimo', 'aria-label': `${label}, mínimo`, value: state.min ?? '' });
      const b = h('input', { class: 'inp', id: nextId('r'), inputmode: 'decimal', placeholder: 'máximo', 'aria-label': `${label}, máximo`, value: state.max ?? '' });
      const apply = () => { state.min = parse(a.value); state.max = parse(b.value); paint(); onChange(state); };
      a.addEventListener('input', apply); b.addEventListener('input', apply);
      pop.append(
        h('div', { class: 'range' }, a, h('span', { class: 'muted' }, 'a'), b),
        unit ? h('div', { class: 'small faint', style: { padding: '0 10px 6px' } }, unit) : null,
        h('div', { class: 'pf' },
          h('button', { class: 'btn sm bare', type: 'button', onclick: () => { a.value = ''; b.value = ''; apply(); } }, 'Limpar'),
          h('button', { class: 'btn sm', type: 'button', onclick: () => closePop() }, 'Fechar')));
    });
  });
  paint();
  btn.repaint = paint;
  void step;
  return btn;
}

export function toggle(label, value, onChange) {
  const btn = h('button', { class: 'btn' + (value ? ' on' : ''), type: 'button', 'aria-pressed': String(!!value) }, label);
  btn.addEventListener('click', () => {
    const v = btn.getAttribute('aria-pressed') !== 'true';
    btn.setAttribute('aria-pressed', String(v));
    btn.classList.toggle('on', v);
    onChange(v);
  });
  return btn;
}

/** Bloco com faixa de título, corpo e nota de fonte. */
export function block({ title, unit, actions, body, foot, flush, scrollX }) {
  return h('figure', { class: 'blk' },
    h('figcaption', { class: 'blk-h' }, h('h3', null, title), unit ? h('span', { class: 'u' }, unit) : null,
      actions ? h('div', { class: 'a' }, actions) : null),
    h('div', { class: 'blk-b' + (flush ? ' flush' : '') + (scrollX ? ' x' : '') }, body),
    foot ? h('div', { class: 'blk-f' }, foot) : null);
}

/** Bloco de gráfico com a tabela equivalente a um clique. */
export function vizBlock({ title, unit, foot, chart, table }) {
  const body = h('div');
  let mode = 'chart';
  const btn = h('button', { class: 'btn sm bare', type: 'button', title: 'Alternar entre gráfico e tabela' });
  const draw = () => {
    set(body, mode === 'chart' ? chart() : h('div', { style: { overflowX: 'auto' } }, table()));
    set(btn, icon(mode === 'chart' ? 'table' : 'chart', 14), mode === 'chart' ? 'Tabela' : 'Gráfico');
  };
  btn.addEventListener('click', () => { mode = mode === 'chart' ? 'table' : 'chart'; draw(); });
  draw();
  const el = block({ title, unit, foot, actions: table ? btn : null, body });
  el.redraw = draw;
  return el;
}

/** Tabela simples a partir de cabeçalho e linhas já formatadas (para o equivalente textual dos gráficos). */
export function miniTable(head, rows, numFrom = 1) {
  return h('table', { class: 't model' },
    h('thead', null, h('tr', null, head.map((x, i) => h('th', { class: i >= numFrom ? 'num' : null, scope: 'col' }, x)))),
    h('tbody', null, rows.map((r) => h('tr', null, r.map((x, i) => h('td', { class: i >= numFrom ? 'num calc' : null }, x ?? F.DASH))))));
}

/**
 * Tabela em formato de modelo financeiro: uma linha por conta, uma coluna por período.
 * rows: { label, values, kind: 'money' | 'pct' | 'mult' | 'lev' | 'int' | 'num', rep, cls: 'grp' | 'sub' | 'tot' | 'dim', indent, dec }
 * Devolve o elemento com .matrix() e .rowKinds() para exportar.
 */
export function sheet({ corner = '', head, rows, labelWidth = 264, colWidth = 86 }) {
  const fmtv = (r, v) => (r.kind === 'pct' ? F.pct(v, r.dec ?? 1) : r.kind === 'mult' ? F.mult(v, r.dec ?? 1) : r.kind === 'lev' ? F.lev(v)
    : r.kind === 'int' ? F.int(v) : r.kind === 'num' ? F.num(v, r.dec ?? 2) : r.kind === 'delta' ? F.delta(v) : F.money(v, r.dec));
  const tone_ = (r, v) => (r.kind === 'lev' ? 'calc' : F.ok(v) && v < 0 ? 'neg' : r.rep ? 'rep' : 'calc');
  const table = h('table', { class: 't model', style: { minWidth: labelWidth + head.length * colWidth + 'px', tableLayout: 'fixed' } },
    h('colgroup', null, h('col', { style: { width: labelWidth + 'px' } }), head.map(() => h('col', { style: { width: colWidth + 'px' } }))),
    h('thead', null, h('tr', null, h('th', { class: 'stick', scope: 'col' }, corner), head.map((x) => h('th', { class: 'num', scope: 'col' }, x)))),
    h('tbody', null, rows.map((r) => (r.cls === 'grp'
      ? h('tr', { class: 'grp' }, h('td', { class: 'stick' }, r.label), head.map(() => h('td')))
      : h('tr', { class: r.cls || null },
        h('th', { class: 'stick lbl' + (r.indent ? ' i' + r.indent : ''), scope: 'row', title: r.title || r.label }, r.label),
        head.map((_, i) => h('td', { class: 'num ' + tone_(r, r.values[i]) }, r.text ? r.text(r.values[i], i) : fmtv(r, r.values[i]))))))));
  const el = h('div', { style: { overflowX: 'auto' } }, table);
  el.matrix = () => [[corner, ...head], ...rows.map((r) => [r.label, ...(r.cls === 'grp' ? [] : head.map((_, i) => {
    const v = r.values[i];
    if (!F.ok(v)) return null;
    return !r.kind || r.kind === 'money' ? v / DIV[F.prefs.unit] : v;
  }))])];
  el.rowKinds = () => [null, ...rows.map((r) => (r.cls === 'grp' ? null : { kind: r.kind === 'lev' ? 'mult' : r.kind === 'num' || r.kind === 'delta' ? (r.kind === 'delta' ? 'pct' : 'money') : r.kind || 'money', rep: !!r.rep }))];
  el.scrollEnd = () => { el.scrollLeft = el.scrollWidth; };
  return el;
}

/** Gaveta lateral dentro de uma página. */
export function drawer(host, { title, sub, body, onClose }) {
  host.querySelectorAll(':scope > .drawer').forEach((d) => d.remove());
  const close = () => { el.remove(); document.removeEventListener('keydown', esc); onClose?.(); };
  const esc = (ev) => { if (ev.key === 'Escape' && !document.querySelector('.pop')) close(); };
  const el = h('aside', { class: 'drawer', role: 'dialog', 'aria-label': title },
    h('div', { class: 'dh' }, h('div', { style: { flex: '1 1 auto', minWidth: 0 } }, h('h2', null, title), sub ? h('div', { class: 'small muted', style: { marginTop: '3px' } }, sub) : null),
      h('button', { class: 'tb', type: 'button', 'aria-label': 'Fechar', onclick: () => close() }, icon('x'))),
    h('div', { class: 'db' }, body));
  host.append(el);
  document.addEventListener('keydown', esc);
  el.close = close;
  return el;
}

export function facts(pairs) {
  return h('dl', { class: 'facts' }, pairs.filter((p) => p && p[1] != null && p[1] !== '').map(([k, v]) => [h('dt', null, k), h('dd', null, v)]));
}

export function extLink(url, label = 'Abrir documento') {
  if (!url) return null;
  return h('a', { class: 'ext', href: url, target: '_blank', rel: 'noopener noreferrer', title: label, 'aria-label': label }, icon('ext', 14));
}

export function empty(titleText, text) {
  return h('div', { class: 'empty' }, h('b', null, titleText), text);
}

/** Situação de uma conferência dos números: ponto e palavra, nunca só a cor. */
export const NIVEL = { ok: 'em ordem', nota: 'nota', atencao: 'atenção' };
export function nivel(n) {
  return h('span', { class: 'lv ' + n }, h('span', { class: 'qdot' + (n === 'ok' ? ' on' : n === 'atencao' ? ' warn' : '') }), NIVEL[n] || n);
}

/** Ao lado do nome, nas listas: a companhia tem ponto de atenção na conferência dos números. Leva às conferências da ficha. */
export function audMark(e) {
  if (!e || !e.aud) return null;
  const txt = `${e.aud === 1 ? 'Um ponto' : `${e.aud} pontos`} de atenção na conferência dos números desta companhia`;
  return h('a', { class: 'audm', href: `#empresa-${e.cd}-conferencias`, title: txt, 'aria-label': txt }, icon('warn', 12));
}

export function note(text) {
  return h('div', { class: 'note' }, icon('warn', 14), h('div', null, text));
}

export function debounce(fn, ms = 140) {
  let t;
  return (...a) => { clearTimeout(t); t = setTimeout(() => fn(...a), ms); };
}
