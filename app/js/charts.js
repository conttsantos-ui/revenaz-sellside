// Gráficos em SVG e HTML, sem dependências. Cada função devolve um elemento que se redesenha quando a largura muda.
// Regras: um eixo só, marcas finas, grade discreta, texto sempre na cor de texto (a cor fica na marca),
// legenda quando há mais de uma série, e dica ao passar o ponteiro. Quem chama oferece a tabela equivalente.
import { h, s, set } from './ui.js';
import * as F from './fmt.js';

const SLOTS = ['var(--s1)', 'var(--s2)', 'var(--s3)', 'var(--s4)', 'var(--s5)', 'var(--s6)', 'var(--s7)', 'var(--s8)'];
export const color = (i) => SLOTS[i] || 'var(--s-mute)';

/* ------------------------------------------------------------------ dica */

let tipEl;
function tip(ev, title, rows) {
  if (!tipEl) { tipEl = h('div', { class: 'tip', role: 'presentation' }); document.body.append(tipEl); }
  set(tipEl, title ? h('div', { class: 'th' }, title) : null,
    rows.map((r) => h('div', { class: 'tr' },
      r.color ? h('i', { class: 'sw' + (r.line ? ' ln' : ''), style: { background: r.color } }) : null,
      h('b', null, r.value), r.name ? h('span', null, r.name) : null)));
  tipEl.hidden = false;
  const pad = 14, w = tipEl.offsetWidth, hh = tipEl.offsetHeight;
  let x = ev.clientX + pad, y = ev.clientY + pad;
  if (x + w > window.innerWidth - 8) x = ev.clientX - w - pad;
  if (y + hh > window.innerHeight - 8) y = ev.clientY - hh - pad;
  tipEl.style.left = Math.max(8, x) + 'px';
  tipEl.style.top = Math.max(8, y) + 'px';
}
function untip() { if (tipEl) tipEl.hidden = true; }

/* ------------------------------------------------------------------ apoio */

export function ticks(min, max, n = 4) {
  if (!(max > min)) max = min + 1;
  const raw = (max - min) / n, mag = Math.pow(10, Math.floor(Math.log10(raw)));
  const step = [1, 2, 2.5, 5, 10].map((m) => m * mag).find((x) => x >= raw - 1e-12);
  const lo = Math.floor(min / step + 1e-9) * step, hi = Math.ceil(max / step - 1e-9) * step;
  const out = [];
  for (let v = lo; v <= hi + step * 1e-6; v += step) out.push(Math.abs(v) < step * 1e-9 ? 0 : +v.toPrecision(12));
  return out;
}

function responsive(height, draw) {
  const el = h('div', { class: 'viz', style: { height: height + 'px' } });
  let w = 0;
  new ResizeObserver(() => {
    const nw = Math.floor(el.clientWidth);
    if (nw > 0 && nw !== w) { w = nw; set(el, draw(nw)); }
  }).observe(el);
  el.addEventListener('pointerleave', untip);
  return el;
}

export function legend(series, line) {
  return h('div', { class: 'legend' }, series.map((x, i) =>
    h('span', null, h('i', { class: 'sw' + (line ? ' ln' : ''), style: { background: x.color || color(i) } }), x.name)));
}

const wrap = (series, chart, line) => (series.length > 1 ? h('div', null, legend(series, line), chart) : chart);
const leftPad = (tk, fmt) => Math.max(...tk.map((t) => fmt(t).length)) * 6.2 + 10;

/** Barra com a ponta de dados arredondada e a base reta. */
function barPath(x, y0, y1, w) {
  const up = y1 < y0, hgt = Math.abs(y1 - y0), r = Math.min(4, w / 2, hgt);
  if (hgt < 0.5) return `M${x},${y0}h${w}`;
  return up
    ? `M${x},${y0}V${y1 + r}a${r},${r} 0 0 1 ${r},${-r}h${w - 2 * r}a${r},${r} 0 0 1 ${r},${r}V${y0}Z`
    : `M${x},${y0}V${y1 - r}a${r},${r} 0 0 0 ${r},${r}h${w - 2 * r}a${r},${r} 0 0 0 ${r},${-r}V${y0}Z`;
}

/* ------------------------------------------------------------------ colunas */

/**
 * Colunas agrupadas ou empilhadas.
 * @param {{labels:string[], series:{name:string, values:(number|null)[], color?:string}[], fmt?:Function, tipFmt?:Function,
 *          stacked?:boolean, height?:number, valueLabels?:boolean}} o
 */
export function columns(o) {
  const { labels, series, stacked = false, height = 190 } = o;
  const fmt = o.fmt || F.axis, tipFmt = o.tipFmt || fmt;
  const n = labels.length, k = stacked ? 1 : series.length;
  const el = responsive(height, (w) => {
    let lo = 0, hi = 0;
    for (let i = 0; i < n; i++) {
      if (stacked) {
        let pos = 0, neg = 0;
        for (const sr of series) { const v = sr.values[i]; if (F.ok(v)) { if (v >= 0) pos += v; else neg += v; } }
        hi = Math.max(hi, pos); lo = Math.min(lo, neg);
      } else for (const sr of series) { const v = sr.values[i]; if (F.ok(v)) { hi = Math.max(hi, v); lo = Math.min(lo, v); } }
    }
    const tk = ticks(lo, hi || 1, 4);
    const m = { l: leftPad(tk, fmt), r: 6, t: o.valueLabels ? 16 : 8, b: 20 };
    const pw = w - m.l - m.r, ph = height - m.t - m.b;
    const y = (v) => m.t + ph - ((v - tk[0]) / (tk[tk.length - 1] - tk[0])) * ph;
    const band = pw / Math.max(1, n);
    const bw = Math.max(2, Math.min(24, (band * 0.74 - (k - 1) * 2) / k));
    const svg = s('svg', { width: w, height, role: 'img', 'aria-label': o.label || 'Gráfico de colunas' });
    for (const t of tk) {
      svg.append(s('line', { class: t === 0 ? 'ax' : 'gl', x1: m.l, x2: w - m.r, y1: y(t), y2: y(t) }),
        s('text', { x: m.l - 6, y: y(t) + 3.5, 'text-anchor': 'end' }, fmt(t)));
    }
    const hl = s('rect', { class: 'hl', y: m.t, height: ph, width: band, visibility: 'hidden' });
    svg.append(hl);
    const every = Math.max(1, Math.ceil((Math.max(...labels.map((x) => String(x).length)) * 6.4 + 8) / band));
    for (let i = 0; i < n; i++) {
      const gx = m.l + band * i + (band - (bw * k + 2 * (k - 1))) / 2;
      let pos = 0, neg = 0;
      series.forEach((sr, j) => {
        const v = sr.values[i];
        if (!F.ok(v)) return;
        const fill = sr.color || color(j);
        if (stacked) {
          const from = v >= 0 ? pos : neg, to = from + v;
          if (v >= 0) pos = to; else neg = to;
          const top = Math.min(y(from), y(to)) + 1, hgt = Math.max(0, Math.abs(y(to) - y(from)) - 2);
          if (hgt > 0) svg.append(s('rect', { x: gx, y: top, width: bw, height: hgt, fill, rx: Math.min(2, hgt / 2) }));
        } else {
          svg.append(s('path', { d: barPath(gx + j * (bw + 2), y(0), y(v), bw), fill }));
          if (o.valueLabels && k === 1 && band >= 34) {
            svg.append(s('text', { class: 'v', x: gx + bw / 2, y: v >= 0 ? y(v) - 4 : y(v) + 12, 'text-anchor': 'middle' }, tipFmt(v)));
          }
        }
      });
      if (i % every === 0 || i === n - 1 && every === 1) {
        svg.append(s('text', { x: m.l + band * (i + 0.5), y: height - 5, 'text-anchor': 'middle' }, labels[i]));
      }
      const hit = s('rect', { class: 'hit', x: m.l + band * i, y: m.t, width: band, height: ph + m.b });
      hit.addEventListener('pointermove', (ev) => {
        hl.setAttribute('x', m.l + band * i); hl.setAttribute('visibility', 'visible');
        const rows = series.map((sr, j) => ({ color: sr.color || color(j), name: series.length > 1 ? sr.name : '', value: F.ok(sr.values[i]) ? tipFmt(sr.values[i]) : F.DASH }));
        if (stacked && series.length > 1) rows.push({ name: 'Total', value: tipFmt(series.reduce((a, sr) => a + (sr.values[i] || 0), 0)) });
        tip(ev, o.tipTitle ? o.tipTitle(labels[i], i) : String(labels[i]), rows);
      });
      hit.addEventListener('pointerleave', () => { hl.setAttribute('visibility', 'hidden'); untip(); });
      if (o.onPick) { hit.style.cursor = 'pointer'; hit.addEventListener('click', () => o.onPick(i)); }
      svg.append(hit);
    }
    return svg;
  });
  return wrap(series, el, false);
}

/* ------------------------------------------------------------------ linhas */

/**
 * Linhas com mira e dica. Valores nulos interrompem a linha.
 * @param {{labels:string[], series:{name:string, values:(number|null)[], color?:string}[], fmt?:Function, tipFmt?:Function,
 *          height?:number, zero?:boolean}} o
 */
export function lines(o) {
  const { labels, series, height = 190 } = o;
  const fmt = o.fmt || F.axis, tipFmt = o.tipFmt || fmt;
  const n = labels.length;
  const el = responsive(height, (w) => {
    let lo = Infinity, hi = -Infinity;
    for (const sr of series) for (const v of sr.values) if (F.ok(v)) { lo = Math.min(lo, v); hi = Math.max(hi, v); }
    if (!Number.isFinite(lo)) { lo = 0; hi = 1; }
    if (o.zero || (lo > 0 && lo < (hi - lo) * 1.2)) lo = Math.min(0, lo);
    if (lo === hi) { hi = lo + Math.abs(lo || 1) * 0.1; }
    const tk = ticks(lo, hi, 4);
    const m = { l: leftPad(tk, fmt), r: 10, t: 8, b: 20 };
    const pw = w - m.l - m.r, ph = height - m.t - m.b;
    const x = (i) => m.l + (n === 1 ? pw / 2 : (pw * i) / (n - 1));
    const y = (v) => m.t + ph - ((v - tk[0]) / (tk[tk.length - 1] - tk[0])) * ph;
    const svg = s('svg', { width: w, height, role: 'img', 'aria-label': o.label || 'Gráfico de linhas' });
    for (const t of tk) {
      svg.append(s('line', { class: t === 0 && tk[0] < 0 ? 'ax' : 'gl', x1: m.l, x2: w - m.r, y1: y(t), y2: y(t) }),
        s('text', { x: m.l - 6, y: y(t) + 3.5, 'text-anchor': 'end' }, fmt(t)));
    }
    const lw = Math.max(...labels.map((l) => String(l).length)) * 6.4 + 14;
    const every = Math.max(1, Math.ceil(lw / (pw / Math.max(1, n - 1))));
    for (let i = n - 1; i >= 0; i -= every) {
      svg.append(s('text', { x: x(i), y: height - 5, 'text-anchor': i === n - 1 ? 'end' : i === 0 ? 'start' : 'middle' }, labels[i]));
    }
    series.forEach((sr, j) => {
      let d = '', pen = false, count = 0, lastI = -1;
      sr.values.forEach((v, i) => {
        if (!F.ok(v)) { if (!o.connect) pen = false; return; }
        d += `${pen ? 'L' : 'M'}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
        pen = true; count++; lastI = i;
      });
      const stroke = sr.color || color(j);
      if (d) svg.append(s('path', { d, fill: 'none', stroke, 'stroke-width': 2, 'stroke-linejoin': 'round', 'stroke-linecap': 'round' }));
      if (count === 1) svg.append(s('circle', { cx: x(lastI), cy: y(sr.values[lastI]), r: 4, fill: stroke, stroke: 'var(--sheet)', 'stroke-width': 2 }));
    });
    const cross = s('line', { class: 'cross', y1: m.t, y2: m.t + ph, visibility: 'hidden' });
    const dots = series.map((sr, j) => s('circle', { r: 4, fill: sr.color || color(j), stroke: 'var(--sheet)', 'stroke-width': 2, visibility: 'hidden' }));
    svg.append(cross, ...dots);
    const hit = s('rect', { class: 'hit', x: m.l, y: m.t, width: pw, height: ph + m.b });
    hit.addEventListener('pointermove', (ev) => {
      const box = svg.getBoundingClientRect();
      const i = Math.max(0, Math.min(n - 1, Math.round(((ev.clientX - box.left - m.l) / pw) * (n - 1))));
      cross.setAttribute('x1', x(i)); cross.setAttribute('x2', x(i)); cross.setAttribute('visibility', 'visible');
      series.forEach((sr, j) => {
        const v = sr.values[i];
        if (F.ok(v)) { dots[j].setAttribute('cx', x(i)); dots[j].setAttribute('cy', y(v)); dots[j].setAttribute('visibility', 'visible'); }
        else dots[j].setAttribute('visibility', 'hidden');
      });
      tip(ev, o.tipTitle ? o.tipTitle(labels[i], i) : String(labels[i]),
        series.map((sr, j) => ({ color: sr.color || color(j), line: true, name: series.length > 1 ? sr.name : '', value: F.ok(sr.values[i]) ? tipFmt(sr.values[i]) : F.DASH })));
    });
    hit.addEventListener('pointerleave', () => { cross.setAttribute('visibility', 'hidden'); dots.forEach((d) => d.setAttribute('visibility', 'hidden')); untip(); });
    svg.append(hit);
    return svg;
  });
  return wrap(series, el, true);
}

/* ------------------------------------------------------------------ barras horizontais (ranking) */

/**
 * Ranking em barras horizontais, com o valor escrito ao lado.
 * @param {{rows:{label:string, value:number, sub?:string, href?:string, color?:string}[], fmt?:Function, max?:number}} o
 */
export function hbars(o) {
  const fmt = o.fmt || F.axis;
  const max = o.max || Math.max(1e-9, ...o.rows.map((r) => Math.abs(r.value) || 0));
  return h('div', { class: 'rank', role: 'table', 'aria-label': o.label || 'Ranking' }, o.rows.map((r) => [
    h('div', { class: 'l', title: r.label }, r.href ? h('a', { href: r.href }, r.label) : r.label),
    h('div', { class: 'b' }, h('i', { style: { width: Math.max(0.5, (Math.abs(r.value) / max) * 100) + '%', background: r.color || 'var(--s1)' } })),
    h('div', { class: 'v' }, fmt(r.value), r.sub ? h('small', null, ' ' + r.sub) : null),
  ]));
}

/* ------------------------------------------------------------------ faixas (campo de futebol) */

/**
 * Faixas de valor: linha fina do mínimo ao máximo, barra do 1º ao 3º quartil, traço na mediana.
 * @param {{rows:{label:string, min:number, q1:number, med:number, q3:number, max:number, n?:number}[], fmt?:Function,
 *          marker?:{value:number, label:string}, rowHeight?:number}} o
 */
export function football(o) {
  const fmt = o.fmt || F.axis, rh = o.rowHeight || 30, ends = o.ends || ['mínimo', 'máximo'];   // `ends`: nomes das pontas da linha, quando não são mínimo e máximo
  const rows = o.rows.filter((r) => F.ok(r.min) && F.ok(r.max));
  const height = rows.length * rh + 30;
  return responsive(height, (w) => {
    let lo = Math.min(...rows.map((r) => r.min)), hi = Math.max(...rows.map((r) => r.max));
    if (o.marker && F.ok(o.marker.value)) { lo = Math.min(lo, o.marker.value); hi = Math.max(hi, o.marker.value); }
    if (lo > 0) lo = 0;
    const tk = ticks(lo, hi, 5);
    const ml = Math.min(220, Math.max(...rows.map((r) => r.label.length)) * 6.3 + 14), mr = 14, mt = 6;
    const pw = w - ml - mr, ph = rows.length * rh;
    const x = (v) => ml + ((v - tk[0]) / (tk[tk.length - 1] - tk[0])) * pw;
    const svg = s('svg', { width: w, height, role: 'img', 'aria-label': o.label || 'Faixas de valor' });
    for (const t of tk) {
      svg.append(s('line', { class: t === 0 ? 'ax' : 'gl', x1: x(t), x2: x(t), y1: mt, y2: mt + ph }),
        s('text', { x: x(t), y: mt + ph + 15, 'text-anchor': 'middle' }, fmt(t)));
    }
    rows.forEach((r, i) => {
      const cy = mt + rh * i + rh / 2, fill = r.color || 'var(--s1)';
      svg.append(s('text', { x: ml - 10, y: cy + 4, 'text-anchor': 'end', class: 'v' }, r.label),
        s('line', { x1: x(r.min), x2: x(r.max), y1: cy, y2: cy, stroke: fill, 'stroke-width': 2, 'stroke-linecap': 'round' }),
        s('rect', { x: x(r.q1), y: cy - 6, width: Math.max(2, x(r.q3) - x(r.q1)), height: 12, rx: 3, fill }),
        s('line', { x1: x(r.med), x2: x(r.med), y1: cy - 9, y2: cy + 9, stroke: 'var(--ink)', 'stroke-width': 2 }));
      const hit = s('rect', { class: 'hit', x: ml, y: mt + rh * i, width: pw, height: rh });
      hit.addEventListener('pointermove', (ev) => tip(ev, r.label + (r.n ? ` (${r.n} companhias)` : ''), [
        { name: ends[1], value: fmt(r.max) }, { name: '3º quartil', value: fmt(r.q3) }, { name: 'mediana', value: fmt(r.med) },
        { name: '1º quartil', value: fmt(r.q1) }, { name: ends[0], value: fmt(r.min) }]));
      hit.addEventListener('pointerleave', untip);
      svg.append(hit);
    });
    if (o.marker && F.ok(o.marker.value)) {
      svg.append(s('line', { class: 'ref', x1: x(o.marker.value), x2: x(o.marker.value), y1: mt - 2, y2: mt + ph }),
        s('text', { x: x(o.marker.value), y: mt + ph + 27, 'text-anchor': 'middle', class: 'v' }, `${o.marker.label}: ${fmt(o.marker.value)}`));
    }
    return svg;
  });
}

/* ------------------------------------------------------------------ composição */

/**
 * Barra segmentada (parte do todo) com legenda de valores.
 * @param {{parts:{name:string, value:number, color?:string}[], fmt?:Function}} o
 */
export function segbar(o) {
  const parts = o.parts.filter((p) => F.ok(p.value) && p.value > 0);
  const total = parts.reduce((a, p) => a + p.value, 0) || 1;
  const fmt = o.fmt || ((v) => F.pct(v / total, 1));
  const bar = h('div', { class: 'segbar tall', role: 'img', 'aria-label': o.label || 'Composição' }, parts.map((p, i) => {
    const seg = h('i', { style: { flex: `${p.value} 1 0`, background: p.color || color(i) } });
    seg.addEventListener('pointermove', (ev) => tip(ev, null, [{ color: p.color || color(i), name: p.name, value: fmt(p.value) }]));
    seg.addEventListener('pointerleave', untip);
    return seg;
  }));
  return h('div', null, bar, h('div', { class: 'legend', style: { margin: '8px 0 0' } }, parts.map((p, i) =>
    h('span', null, h('i', { class: 'sw', style: { background: p.color || color(i) } }), p.name, ' ', h('b', { style: { color: 'var(--ink)' } }, fmt(p.value))))));
}

/** Linha miniatura para células de tabela. */
export function spark(values, w = 72, hh = 18) {
  const v = values.filter(F.ok);
  if (v.length < 2) return h('span', { class: 'faint' }, F.DASH);
  const lo = Math.min(...v), hi = Math.max(...v), span = hi - lo || 1;
  const pts = values.map((x, i) => (F.ok(x) ? [2 + ((w - 4) * i) / (values.length - 1), 2 + (hh - 4) * (1 - (x - lo) / span)] : null)).filter(Boolean);
  const svg = s('svg', { width: w, height: hh, 'aria-hidden': 'true' });
  svg.append(s('polyline', { points: pts.map((p) => p.map((n) => n.toFixed(1)).join(',')).join(' '), fill: 'none', stroke: 'var(--ink-2)', 'stroke-width': 1.5, 'stroke-linejoin': 'round' }),
    s('circle', { cx: pts[pts.length - 1][0], cy: pts[pts.length - 1][1], r: 2, fill: 'var(--ink)' }));
  return svg;
}
