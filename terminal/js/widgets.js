// Peças de interface: tabela, marcas, filtros e gráficos em SVG.
import { DB, FAM_COLOR, FAMILY, FLAG, OPA_PILL, OPA_SHORT, SRC_SHORT, add, brl, catFam, clear, co, date, go, h, marketCap, num, s, signed, capWarn, thesisFam, thesisShort, watch } from "./core.js";

// ---------------------------------------------------------------- marcas
export const chip = (label, fam, title) => h(`span.chip.${fam}`, { title }, h("i"), label);
export const thesisChip = (t) => chip(thesisShort(t), thesisFam(t), `${DB.manifest.theses[t] || t} (${FAMILY[thesisFam(t)] || "outros"})`);
export const catChip = (c) => chip(DB.manifest.cats[c]?.[0] || c, catFam(c), DB.manifest.cats[c]?.[1]);
export const flagTags = (flags) => (flags || []).map((f) => h("span.tag", FLAG[f] || f));
export const opaPill = (st) => h(`span.pill.${OPA_PILL[st] || "done"}`, { title: DB.manifest.opa_status[st] }, OPA_SHORT[st] || st);
export const pill = (text, kind = "done", title) => h(`span.pill.${kind}`, { title }, text);
export const imp = (i) => h(`i.imp.i${i}`, { title: i === 3 ? "Relevância alta" : i === 2 ? "Relevância média" : "Rotina" });
export function meter(v, title) {
  return h("span.meter", { title: title || `Intensidade de sinais: ${v} de 100` }, h("span.bar", h("i", { style: `width:${Math.max(4, v)}%` })), h("b", String(v)));
}
export function star(cd) {
  const b = h("button.star", { type: "button", "aria-pressed": String(watch.has(cd)), title: "Guardar na minha lista (fica só neste navegador)", "aria-label": "Guardar na minha lista" }, "★");
  b.addEventListener("click", (e) => {
    e.stopPropagation();
    b.setAttribute("aria-pressed", String(watch.toggle(cd)));
  });
  return b;
}
export const coCell = (cd, e) => {
  const c = co(cd);
  return h("span", { title: c?.s || "" }, c?.n || e?.n || `CVM ${cd}`);
};
export const tkCell = (cd) => h("span.tk", (co(cd)?.t || []).slice(0, 2).join(" ") || "–");
/** Valor de mercado aproximado; com asterisco e apagado quando o preço é antigo ou o número de ações mudou há pouco. */
export function mcCell(cd) {
  const mc = marketCap(cd);
  if (!mc) return "–";
  const warn = capWarn(mc);
  return h(warn ? "span.faint" : "span", { title: `Calculado com o ${SRC_SHORT[mc.src] || "preço"} de ${date(mc.d)}${warn ? ". Atenção: " + warn : ""}` }, brl(mc.v), warn ? "*" : "");
}
/** Variação percentual com sinal; a cor repete o que o sinal já diz. */
export const chg = (v, d = 1) => (v == null || !isFinite(v) ? "–" : h(v > 0 ? "span.up" : v < 0 ? "span.down" : "span", signed(v, d)));
/** Item de lista que abre algo: clicável e alcançável pelo teclado. */
export const item = (open, ...kids) => h("li", open ? { tabIndex: 0, onclick: open, onkeydown: (e) => { if (e.key === "Enter") open(); } } : {}, ...kids);

// ---------------------------------------------------------------- filtros
/** Grupo de botões exclusivos. opts: [[valor, rótulo]] */
export function seg(opts, value, onPick, label) {
  const el = h("div.seg", { role: "group", "aria-label": label });
  for (const [v, text, title] of opts) {
    el.append(h("button", { type: "button", "aria-pressed": String(v === value), title, onclick: () => {
      for (const b of el.children) b.setAttribute("aria-pressed", "false");
      el.children[opts.findIndex((o) => o[0] === v)].setAttribute("aria-pressed", "true");
      onPick(v);
    } }, text));
  }
  return el;
}
export function search(id, value, onInput, placeholder = "Filtrar por nome ou ticker") {
  let t;
  return h("input", { type: "search", id, value: value || "", placeholder, "aria-label": placeholder, oninput: (e) => {
    clearTimeout(t);
    t = setTimeout(() => onInput(e.target.value), 120);
  } });
}
export function select(id, opts, value, onPick, label) {
  const el = h("select", { id, "aria-label": label, onchange: (e) => onPick(e.target.value) });
  for (const [v, text] of opts) el.append(h("option", { value: v, selected: String(v) === String(value) }, text));
  return el;
}
export const viewHead = (title, desc) => h("div.view-head", h("h1", title), desc ? h("p", desc) : null);

// ---------------------------------------------------------------- tabela
/**
 * cols: [{k, label, num, cls, title, cell(row)->nó|texto, val(row)->valor de ordenação}]
 * opts: {rows, onRow(row), sort:{k,dir}, page, selected(row), empty, label}
 */
export function table(cols, opts) {
  const page = opts.page || 150;
  let rows = opts.rows, shown = page, sort = opts.sort || null;
  const wrap = h("div.tbl-wrap"), tb = h("tbody"), more = h("button.btn.more", { type: "button" });
  const thead = h("thead", h("tr", cols.map((c) => {
    const th = h(`th${c.num ? ".num" : ""}`, { scope: "col", title: c.title });
    if (c.val) th.append(h("button", { type: "button", onclick: () => { sort = { k: c.k, dir: sort?.k === c.k ? -sort.dir : c.num ? -1 : 1 }; shown = page; draw(); } }, c.label));
    else th.append(c.label);
    th.dataset.k = c.k;
    return th;
  })));
  const tbl = h("table.tbl", { "aria-label": opts.label }, thead, tb);
  wrap.append(tbl);
  const box = h("div", wrap, more);

  function row(r) {
    const tr = h("tr", cols.map((c) => {
      const v = c.cell ? c.cell(r) : r[c.k];
      return h(`td${c.num ? ".num" : ""}${c.cls ? "." + c.cls : ""}`, v == null ? "–" : v);
    }));
    if (opts.onRow) {
      tr.classList.add("click");
      tr.tabIndex = 0;
      const open = () => { for (const x of tb.querySelectorAll('[aria-selected="true"]')) x.removeAttribute("aria-selected"); tr.setAttribute("aria-selected", "true"); opts.onRow(r); };
      tr.addEventListener("click", (e) => { if (!e.target.closest("a,button")) open(); });
      tr.addEventListener("keydown", (e) => {
        if (e.key === "Enter") open();
        else if (e.key === "ArrowDown" || e.key === "j") { e.preventDefault(); tr.nextElementSibling?.focus(); }
        else if (e.key === "ArrowUp" || e.key === "k") { e.preventDefault(); tr.previousElementSibling?.focus(); }
      });
    }
    if (opts.selected?.(r)) tr.setAttribute("aria-selected", "true");
    return tr;
  }
  function draw() {
    let list = rows;
    if (sort) {
      const c = cols.find((x) => x.k === sort.k);
      const val = c.val;
      list = rows.slice().sort((a, b) => {
        const x = val(a), y = val(b);
        if (x == null && y == null) return 0;
        if (x == null) return 1; // vazios sempre no fim
        if (y == null) return -1;
        return (x < y ? -1 : x > y ? 1 : 0) * sort.dir;
      });
    }
    for (const th of thead.querySelectorAll("th")) {
      if (sort && th.dataset.k === sort.k) th.setAttribute("aria-sort", sort.dir > 0 ? "ascending" : "descending");
      else th.removeAttribute("aria-sort");
    }
    clear(tb);
    if (!list.length) tb.append(h("tr", h("td.empty", { colSpan: cols.length }, opts.empty || "Nada encontrado com esses filtros.")));
    for (const r of list.slice(0, shown)) tb.append(row(r));
    more.hidden = shown >= list.length;
    more.textContent = `Mostrar mais ${Math.min(page, list.length - shown)} de ${num(list.length - shown)} restantes`;
    more.onclick = () => { shown += page; draw(); };
  }
  draw();
  box.update = (newRows) => { rows = newRows; shown = page; draw(); };
  return box;
}

// ---------------------------------------------------------------- dica flutuante
let tipEl;
export function tip(evt, title, lines) {
  tipEl ||= document.body.appendChild(h("div.tip", { hidden: true, role: "status" }));
  add(clear(tipEl), [h("h4", title), lines.map(([label, value, color]) => h("div", h("span", color ? h("i", { style: `background:${color}` }) : null, label), h("b", value)))]);
  tipEl.hidden = false;
  const r = evt.target.getBoundingClientRect?.() || { left: evt.clientX, right: evt.clientX, top: evt.clientY, bottom: evt.clientY };
  const x = evt.clientX || (r.left + r.right) / 2, y = evt.clientY || r.top;
  const w = tipEl.offsetWidth, hh = tipEl.offsetHeight;
  tipEl.style.left = Math.max(6, Math.min(innerWidth - w - 6, x + 12)) + "px";
  tipEl.style.top = Math.max(6, y - hh - 10 < 6 ? y + 16 : y - hh - 10) + "px";
}
export const untip = () => { if (tipEl) tipEl.hidden = true; };

// ---------------------------------------------------------------- gráficos
const niceMax = (v) => {
  if (v <= 0) return 1;
  const p = 10 ** Math.floor(Math.log10(v)), f = v / p;
  return [1, 1.2, 1.5, 2, 2.5, 3, 4, 5, 6, 8, 10].find((x) => f <= x) * p;
};
function figure(svg, legend, tableView) {
  const tools = h("div.fig-tools", legend || h("span.grow"));
  const fig = h("figure.fig", tools, svg);
  if (tableView) {
    const holder = h("div", { hidden: true });
    const btn = h("button.btn.ghost", { type: "button", "aria-expanded": "false", onclick: () => {
      const open = holder.hidden;
      if (open && !holder.firstChild) holder.append(tableView());
      holder.hidden = !open;
      svg.style.display = open ? "none" : "";
      btn.textContent = open ? "Ver gráfico" : "Ver tabela";
      btn.setAttribute("aria-expanded", String(open));
    } }, "Ver tabela");
    tools.append(btn);
    fig.append(holder);
  }
  return fig;
}
const legendOf = (series) => h("div.legend", series.map((x) => h("span", h("i", { style: `background:${x.color}` }), x.label)));

/**
 * Colunas empilhadas. cats: rótulos do eixo; series: [{label, color, values[]}]; fmt: formata o valor.
 * Com `diverging`, a série 0 sobe e a série 1 desce a partir da linha de base.
 */
export function columns({ cats, series, fmt = (v) => num(v), height = 170, diverging = false, label }) {
  const H = height, L = 40, R = 6, T = 8, B = 20, n = cats.length;
  const tot = cats.map((_, i) => series.reduce((a, x) => a + Math.max(0, x.values[i] || 0), 0));
  const up = diverging ? Math.max(...series[0].values, 0) : Math.max(...tot, 0);
  const dn = diverging ? Math.max(...series[1].values, 0) : 0;
  const scale = niceMax(Math.max(up, dn));
  const ph = H - T - B, unit = ph / (diverging && dn > 0 ? 2 : 1), base = T + unit; // linha de base
  const y = (v) => base - (v / scale) * unit;
  const ticks = diverging && dn > 0 ? [scale, 0, -scale] : [scale, scale / 2, 0];
  const svg = s("svg", { role: "img", "aria-label": label });
  // Desenha na largura real do bloco: assim o texto fica sempre em 11px e a barra nunca passa de 24px.
  function draw(W) {
    svg.replaceChildren();
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const band = (W - L - R) / Math.max(1, n), bw = Math.max(2, Math.min(24, band * 0.62));
    for (const t of ticks) {
      svg.append(s("line", { class: t === 0 ? "axis-l" : "grid-l", x1: L, x2: W - R, y1: y(t), y2: y(t) }));
      svg.append(s("text", { x: L - 6, y: y(t) + 4, "text-anchor": "end" }, fmt(Math.abs(t))));
    }
    const step = Math.ceil(n / Math.max(1, Math.floor((W - L - R) / 46)));
    cats.forEach((c, i) => {
      const cx = L + band * i + band / 2, x0 = cx - bw / 2;
      if (diverging) {
        const a = series[0].values[i] || 0, b = series[1].values[i] || 0;
        if (a > 0) svg.append(s("path", { d: bar(x0, y(a), bw, base - y(a), true), fill: series[0].color }));
        if (b > 0) svg.append(s("path", { d: bar(x0, base, bw, y(-b) - base, false), fill: series[1].color }));
      } else {
        let acc = 0;
        const live = series.filter((x) => (x.values[i] || 0) > 0);
        live.forEach((x, j) => {
          const v = x.values[i], top = y(acc + v), hgt = y(acc) - top - (j ? 2 : 0); // 2px de respiro entre segmentos
          if (hgt > 0.5) svg.append(j === live.length - 1 ? s("path", { d: bar(x0, top, bw, hgt, true), fill: x.color }) : s("rect", { x: x0, y: top, width: bw, height: hgt, fill: x.color }));
          acc += v;
        });
      }
      if (i % step === 0) svg.append(s("text", { x: cx, y: H - 5, "text-anchor": "middle" }, c));
      const lines = series.filter((x) => x.values[i]).map((x) => [x.label, fmt(x.values[i]), x.color]);
      if (!diverging && series.length > 1) lines.push(["Total", fmt(tot[i])]);
      const show = (e) => tip(e, c, lines.length ? lines : [["Sem registros", "0"]]);
      svg.append(s("rect", { class: "hit", x: L + band * i, y: T, width: band, height: ph, onpointermove: show, onpointerleave: untip }));
    });
  }
  draw(640);
  const tv = () => h("div.tbl-wrap", h("table.tbl", h("thead", h("tr", h("th", "Período"), series.map((x) => h("th.num", x.label)))), h("tbody", cats.map((c, i) => h("tr", h("td", c), series.map((x) => h("td.num", fmt(x.values[i] || 0))))))));
  const fig = figure(svg, series.length > 1 ? legendOf(series) : null, tv);
  if (typeof ResizeObserver === "function") {
    let last = 640;
    new ResizeObserver((entries) => {
      const w = Math.round(entries[0].contentRect.width);
      if (w > 120 && w !== last) draw((last = w));
    }).observe(fig);
  }
  return fig;
}
// eixo que começa perto do menor valor, em passos redondos
function niceRange(min, max) {
  if (!(max > min)) { min = min * 0.9; max = max * 1.1 || 1; }
  const raw = (max - min) / 3, p = 10 ** Math.floor(Math.log10(raw)), f = raw / p;
  const step = (f <= 1 ? 1 : f <= 2 ? 2 : f <= 2.5 ? 2.5 : f <= 5 ? 5 : 10) * p;
  const lo = Math.max(0, Math.floor(min / step) * step), hi = Math.ceil(max / step) * step;
  const ticks = [];
  for (let t = lo; t <= hi + step / 1e6; t += step) ticks.push(+t.toFixed(10));
  return [lo, hi, ticks];
}

/**
 * Linha de uma série só. cats: rótulos do eixo; values: números ou null (a linha quebra onde falta dado).
 * fmt formata o eixo; fmtTip, a dica e a tabela.
 */
export function line({ cats, values, fmt = (v) => num(v, 2), fmtTip = fmt, height = 170, label, name = "Valor" }) {
  const H = height, L = 46, R = 14, T = 14, B = 20, n = cats.length;
  const live = values.filter((v) => v != null);
  const [lo, hi, ticks] = niceRange(Math.min(...live), Math.max(...live));
  const lastIdx = values.reduce((a, v, i) => (v != null ? i : a), -1);
  const svg = s("svg", { role: "img", "aria-label": label });
  function draw(W) {
    svg.replaceChildren();
    svg.setAttribute("viewBox", `0 0 ${W} ${H}`);
    const pw = W - L - R, x = (i) => L + (n > 1 ? (pw * i) / (n - 1) : pw / 2), y = (v) => T + (H - T - B) * (1 - (v - lo) / (hi - lo));
    for (const t of ticks) {
      svg.append(s("line", { class: t === 0 ? "axis-l" : "grid-l", x1: L, x2: W - R, y1: y(t), y2: y(t) }));
      svg.append(s("text", { x: L - 6, y: y(t) + 4, "text-anchor": "end" }, fmt(t)));
    }
    // rótulos do fim para o começo: o último mês sempre aparece
    const step = Math.ceil(n / Math.max(1, Math.floor(pw / 52)));
    for (let i = n - 1; i >= 0; i -= step) svg.append(s("text", { x: x(i), y: H - 5, "text-anchor": i === n - 1 ? "end" : i === 0 ? "start" : "middle" }, cats[i]));
    let d = "", pen = false;
    values.forEach((v, i) => {
      if (v == null) { pen = false; return; }
      d += `${pen ? "L" : "M"}${x(i).toFixed(1)},${y(v).toFixed(1)}`;
      pen = true;
    });
    svg.append(s("path", { class: "ln", d }));
    values.forEach((v, i) => {  // ponto sem vizinho não forma linha: ganha marcador, como o último
      if (v != null && (i === lastIdx || (values[i - 1] == null && values[i + 1] == null))) svg.append(s("circle", { class: "pt", cx: x(i), cy: y(v), r: 4 }));
    });
    if (lastIdx >= 0) {
      const ly = y(values[lastIdx]);
      svg.append(s("text", { class: "val", x: x(lastIdx) - (lastIdx === n - 1 ? 8 : 0), y: ly - 9 < T ? ly + 17 : ly - 9, "text-anchor": lastIdx === n - 1 ? "end" : "middle" }, fmt(values[lastIdx])));
    }
    const cross = s("line", { class: "cross", y1: T, y2: H - B, visibility: "hidden" }), dot = s("circle", { class: "pt", r: 4, visibility: "hidden" });
    svg.append(cross, dot);
    const band = n > 1 ? pw / (n - 1) : pw;
    const hide = () => { cross.setAttribute("visibility", "hidden"); dot.setAttribute("visibility", "hidden"); untip(); };
    cats.forEach((c, i) => {
      const show = (e) => {
        const v = values[i];
        cross.setAttribute("x1", x(i)); cross.setAttribute("x2", x(i)); cross.setAttribute("visibility", "visible");
        if (v != null) { dot.setAttribute("cx", x(i)); dot.setAttribute("cy", y(v)); }
        dot.setAttribute("visibility", v != null ? "visible" : "hidden");
        tip(e, c, [[name, v == null ? "sem dado" : fmtTip(v), v == null ? null : "var(--f-mna)"]]);
      };
      svg.append(s("rect", { class: "hit bare", x: x(i) - band / 2, y: T, width: band, height: H - T - B, onpointermove: show, onpointerleave: hide }));
    });
  }
  draw(640);
  const tv = () => h("div.tbl-wrap", h("table.tbl", h("thead", h("tr", h("th", "Período"), h("th.num", name))), h("tbody", cats.map((c, i) => h("tr", h("td", c), h("td.num", values[i] == null ? "–" : fmtTip(values[i])))))));
  const fig = figure(svg, null, tv);
  if (typeof ResizeObserver === "function") {
    let last = 640;
    new ResizeObserver((entries) => {
      const w = Math.round(entries[0].contentRect.width);
      if (w > 120 && w !== last) draw((last = w));
    }).observe(fig);
  }
  return fig;
}

// barra com ponta arredondada só do lado do dado
function bar(x, y, w, hgt, up) {
  const r = Math.min(4, w / 2, Math.abs(hgt));
  if (hgt <= 0) return "";
  return up
    ? `M${x},${y + hgt}V${y + r}q0,${-r} ${r},${-r}H${x + w - r}q${r},0 ${r},${r}V${y + hgt}Z`
    : `M${x},${y}V${y + hgt - r}q0,${r} ${r},${r}H${x + w - r}q${r},0 ${r},${-r}V${y}Z`;
}

/** Barras horizontais ranqueadas: rows [{label, value, text, color, onClick, title}] */
export function hbars(rows, { color = "var(--f-mna)" } = {}) {
  const max = Math.max(...rows.map((r) => Math.abs(r.value)), 1e-9);
  return h("div.hbars", rows.map((r) => [
    h("span.lab", { title: r.title || r.label, onclick: r.onClick, tabIndex: r.onClick ? 0 : null, onkeydown: (e) => e.key === "Enter" && r.onClick?.() }, r.label),
    h("span.track", h("i", { style: `width:${(100 * Math.abs(r.value)) / max}%;background:${r.color || color}` })),
    h("span.val", r.text),
  ]));
}

/** Barra fina segmentada (parte de um todo), com legenda ao lado. parts: [{label, value, color}] */
export function segbar(parts, fmt = (v) => num(v, 1) + "%") {
  const live = parts.filter((p) => p.value > 0);
  const total = live.reduce((a, p) => a + p.value, 0) || 1;
  return h("div", { role: "img", "aria-label": live.map((p) => `${p.label} ${fmt(p.value)}`).join(", ") },
    h("div.segbar", live.map((p) => h("i", { style: `flex:${p.value / total} 0 0;background:${p.color}`, title: `${p.label}: ${fmt(p.value)}` }))),
    h("div.legend", live.map((p) => h("span", h("i", { style: `background:${p.color}` }), `${p.label} ${fmt(p.value)}`))));
}

/** Linha de evento compacta para listas e linhas do tempo. */
export function eventLine(e, { withCo = false } = {}) {
  const open = withCo && co(e.cd) ? () => go("co-" + e.cd) : null;
  return h("li", open ? { class: "click", tabIndex: 0, onclick: open, onkeydown: (ev) => { if (ev.key === "Enter") open(); } } : {},
    h("span.mono.dim", date(e.d)),
    h("span.chips", catChip(e.c[0])),
    h("span.s", withCo ? h("b", (co(e.cd)?.n || e.n || "") + " ") : null, e.s || DB.manifest.kinds[e.k] || e.k, " ", flagTags(e.f)),
    e.u ? h("a.doc", { href: `https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?Tela=ext&descTipo=IPE&CodigoInstituicao=1&numProtocolo=${e.u.split(".")[0]}&numSequencia=${e.u.split(".")[1]}&numVersao=${e.u.split(".")[2]}`, target: "_blank", rel: "noopener", title: "Abre o documento na CVM", onclick: (ev) => ev.stopPropagation() }, "CVM") : h("span"));
}
export { FAM_COLOR };
