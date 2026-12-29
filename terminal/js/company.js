// Fichas: companhia (painel rápido e página inteira), oferta pública e ato de concentração.
import {
  DB, S, h, add, clear, num, pct, mult, money, brl, price, qty, date, dateLong, month, today, ago, inDays, signed, stalePx,
  SIT_EMISSOR, OPA_TIPO, OPA_OPEN, CADE_PILL, FAMILY, FAM_ORDER, catFam, co, coName, metrics, refPrice, tickerClass, docUrl, douUrl, extLink, go, needYears,
} from "./core.js";
import { thesisChip, opaPill, pill, star, seg, table, columns, segbar, eventLine, item } from "./widgets.js";
import { openPanel, closeBtn } from "./shell.js";
import { askBlock } from "./ask.js";

const sum = (rows, f) => rows.reduce((a, r) => a + (f(r) || 0), 0);
const sec = (title, ...kids) => (kids.flat().some(Boolean) ? [h("h3", title), ...kids] : null);

// ---------------------------------------------------------------- pedaços da ficha
function head(cd, { full } = {}) {
  const c = co(cd);
  const meta = [];
  if (c?.t) meta.push(h("span.tk", c.t.join(" ")));
  if (c?.s) meta.push(h("span", c.s));
  if (c?.seg) meta.push(h("span", c.seg));
  if (c?.c) meta.push(h("span", "Controle " + c.c.toLowerCase()));
  if (c?.uf) meta.push(h("span", c.uf));
  if (c && SIT_EMISSOR[c.e]) meta.push(pill(SIT_EMISSOR[c.e] + (c.ed ? " desde " + date(c.ed) : ""), c.e === "PRE" ? "wait" : "off"));
  if (c?.r === "C") meta.push(pill("Registro cancelado na CVM", "done"));
  if (full && c?.aud) meta.push(h("span", "Auditoria: " + c.aud));
  const web = /^https?:\/\//i.test(c?.web || "") ? c.web : /^[\w-]+(\.[\w-]+)+(\/\S*)?$/.test(c?.web || "") ? "https://" + c.web : null;
  if (full && web) meta.push(h("a", { href: web, target: "_blank", rel: "noopener" }, "Site da companhia"));
  return [
    h("div.card-head", h(full ? "h1" : "h2", { style: full ? "font:600 19px/1.2 var(--sans);margin:0" : null }, coName(cd)), h("span.grow"), c ? star(cd) : null, full ? null : closeBtn()),
    h("div.meta", meta),
  ];
}

export function signals(cd, limit = 99) {
  const st = DB.sitByCd.get(cd);
  if (!st) return null;
  return h("ul.sig", st.sg.slice(0, limit).map((g) => h("li",
    thesisChip(g.t),
    h("span.x", g.x, " ", g.u ? extLink(docUrl(g.u), "CVM") : null),
    h("span.d", date(g.d)))));
}

export function kpis(cd) {
  const m = metrics(cd);
  if (!m) return null;
  const f = m.f, items = [];
  const kv = (label, value, small) => items.push(h("div", h("dt", label), h("dd", value, small ? h("small", small) : null)));
  if (m.mc) kv("Valor de mercado", brl(m.mc.v), `aprox., preço ${stalePx(m.mc) ? "defasado " : ""}de ${date(m.mc.d)}`);
  if (!f.fin) {
    if (m.ev != null) kv("Valor da firma", brl(m.ev), "mercado + dívida líquida");
    kv("Receita, 12 meses", brl(f.rec), f.g != null ? `${signed(f.g)} no ano` : null);
    kv("EBITDA, 12 meses", brl(f.ebitda), m.margin != null ? `margem de ${pct(m.margin)}` : null);
    kv("Dívida líquida", brl(f.dl), m.lev != null ? `${mult(m.lev)} o EBITDA` : f.dl < 0 ? "caixa líquido" : null);
    if (m.evEbitda != null) kv("EV/EBITDA", mult(m.evEbitda));
    kv("Caixa", brl(f.cx), f.dcp != null ? `dívida de curto prazo ${brl(f.dcp)}` : null);
  } else {
    kv("Ativo total", brl(f.ta));
  }
  kv("Lucro líquido, 12 meses", brl(f.ll), m.pl != null ? `P/L de ${mult(m.pl)}` : null);
  kv("Patrimônio líquido", brl(f.pl), m.pvp != null ? `P/VP de ${mult(m.pvp, 2)}` : null);
  const src = m.mc?.src === "insiders" ? " O preço usado é o do último negócio declarado por administradores e controladores, que pode estar defasado." : "";
  return [h("dl.kv", items), h("p.faint", { style: "font-size:var(--fs-xs)" }, `Demonstrações ${f.base === "con" ? "consolidadas" : "individuais"} até ${date(f.yd)} (CVM).${src}`)];
}

export function ownership(cd, full) {
  const o = DB.ownByCd.get(cd);
  if (!o) return null;
  const ctl = sum(o.h.filter((x) => x.c), (x) => x.t), rel = sum(o.h.filter((x) => !x.c), (x) => x.t);
  const out = [segbar([
    { label: "Controladores", value: ctl, color: "#ece6d3" },
    { label: "Outros acionistas com 5% ou mais", value: rel, color: "#9fb2a8" },
    { label: "Tesouraria", value: o.tes || 0, color: "#5d766b" },
    { label: "Demais acionistas", value: o.out || 0, color: "var(--f-mna)" },
  ])];
  const facts = [];
  if (o.ff != null) facts.push(`Ações em circulação: ${pct(o.ff, 2)}${o.ffq ? ` (${qty(o.ffq)} ações)` : ""}`);
  if (o.nh) facts.push(`${num(o.nh)} acionistas pessoa física e ${num(o.ni || 0)} institucionais`);
  if (!ctl) facts.push("sem controlador declarado");
  out.push(h("p.dim", { style: "font-size:var(--fs-s)" }, facts.join("; ") + "."));
  if (full && o.h.length) {
    out.push(table([
      { k: "n", label: "Acionista", cls: "name", cell: (x) => x.n },
      { k: "on", label: "ON", num: true, cell: (x) => pct(x.on, 2), val: (x) => x.on },
      { k: "pn", label: "PN", num: true, cell: (x) => (x.pn == null ? "–" : pct(x.pn, 2)), val: (x) => x.pn },
      { k: "t", label: "Total", num: true, cell: (x) => pct(x.t, 2), val: (x) => x.t },
      { k: "c", label: "Papel", cell: (x) => [x.c ? h("span.tag", "controlador") : null, x.a ? h("span.tag", "acordo de acionistas") : null] },
      { k: "dt", label: "Posição de", cell: (x) => h("span.mono.dim", date(x.dt)), val: (x) => x.dt },
    ], { rows: o.h, label: "Acionistas com participação relevante" }));
  }
  return out;
}

/** Termos da oferta em uma linha: troca, preço em dinheiro ou o preço pago pelo controle. */
export function opaTerms(o, short) {
  if (o.ratio) {
    const pairs = Object.entries(o.ratio).filter(([k]) => k !== "em");
    if (short) return `${num(pairs[0][1], 4)} ${o.ratio.em} por ${pairs[0][0]}` + (pairs.length > 1 ? ` e mais ${pairs.length - 1} ${pairs.length > 2 ? "classes" : "classe"}` : "");
    return ratioText(o) + (o.px ? ` (referência de ${price(o.px)})` : "");
  }
  return o.px ? `${price(o.px)} por ação` : o.ctl ? `controle vendido a ${price(o.ctl.p)}` : "preço ainda não lido";
}
function opaLine(o) {
  const terms = opaTerms(o);
  return item(() => openPanel(opaPanel(o), { t: "opa", id: `${o.cd}:${o.ini}` }),
    opaPill(o.st), h("span.t", h("b", (o.tipo || []).map((t) => OPA_TIPO[t]).join(", ") || "Oferta pública"), h("span", `${o.of ? o.of + ", " : ""}${terms}`)),
    h("span.mono.dim", date(o.ult)));
}
export const ratioText = (o) => Object.entries(o.ratio).filter(([k]) => k !== "em").map(([k, v]) => `${num(v, 4)} ${o.ratio.em} por ${k}`).join("; ");

export function opaCases(cd) {
  const list = DB.opaByCd.get(cd);
  return list?.length ? h("ul.list", list.map(opaLine)) : null;
}

export function events(cd, { limit = 8, fam = null } = {}) {
  let list = DB.evByCd.get(cd) || [];
  if (fam) list = list.filter((e) => e.c.some((c) => catFam(c) === fam));
  if (!list.length) return null;
  return h("ul.timeline", list.slice(0, limit).map((e) => eventLine(e)));
}

function insiderMonths(cd) {
  const rows = (DB.insByCd.get(cd) || []).filter((r) => r.g !== "TES");
  const months = [...new Set(DB.ins.map((r) => r.m))].sort().slice(-12);
  const buy = months.map((m) => sum(rows.filter((r) => r.m === m), (r) => r.bv));
  const sell = months.map((m) => sum(rows.filter((r) => r.m === m), (r) => r.sv));
  return { months, buy, sell, any: buy.some(Boolean) || sell.some(Boolean) };
}
export function insiders(cd, full) {
  const m = insiderMonths(cd), out = [];
  if (m.any) {
    out.push(columns({
      cats: m.months.map(month), diverging: true, height: 150, fmt: (v) => money(v, false),
      label: "Compras e vendas de administradores e controladores por mês, em reais",
      series: [{ label: "Compras", color: "var(--f-mna)", values: m.buy }, { label: "Vendas", color: "var(--f-deal)", values: m.sell }],
    }));
  }
  const tr = (DB.tradesByCd.get(cd) || []).slice().sort((a, b) => (a.d < b.d ? 1 : -1));
  if (full && tr.length) {
    out.push(table([
      { k: "d", label: "Data", cell: (x) => h("span.mono", date(x.d)), val: (x) => x.d },
      { k: "g", label: "Quem", cell: (x) => DB.manifest.groups[x.g] || x.g },
      { k: "o", label: "Operação", cell: (x) => (x.o === "C" ? "Compra" : "Venda") },
      { k: "a", label: "Classe", cell: (x) => x.a },
      { k: "q", label: "Quantidade", num: true, cell: (x) => qty(x.q), val: (x) => x.q },
      { k: "p", label: "Preço", num: true, cell: (x) => price(x.p), val: (x) => x.p },
      { k: "v", label: "Valor", num: true, cell: (x) => money(x.v), val: (x) => x.v },
    ], { rows: tr, page: 12, label: "Negócios recentes de administradores e controladores" }));
  }
  return out.length ? out : null;
}

export function buybacks(cd) {
  const list = (DB.bbByCd.get(cd) || []).slice().sort((a, b) => (a.ini < b.ini ? 1 : -1));
  const tes = (DB.insByCd.get(cd) || []).filter((r) => r.g === "TES" && r.m >= ago(365).slice(0, 7));
  const bought = sum(tes, (r) => r.bv);
  if (!list.length && !bought) return null;
  return [
    list.length ? h("ul.list", list.slice(0, 4).map((b) => h("li",
      pill(b.st === "A" ? "Em andamento" : "Encerrado", b.st === "A" ? "live" : "done"),
      h("span.t", h("b", `Até ${qty(b.q)} ações${b.pct ? `, ${pct(b.pct)} das ações em circulação` : ""}`), h("span", `${date(b.ini)} a ${date(b.fim)}`)),
      h("span")))) : null,
    bought ? h("p.dim", { style: "font-size:var(--fs-s)" }, `A tesouraria comprou ${money(bought)} nos últimos 12 meses declarados.`) : null,
  ];
}

export function cadeHits(cd) {
  const list = DB.cadeByCd.get(cd);
  if (!list?.length) return null;
  return h("ul.list", list.slice(0, 8).map((r) => item(() => openPanel(cadePanel(r), { t: "cade", id: r.ac }),
    pill(DB.manifest.cade_status[r.st] || r.st, CADE_PILL[r.st]),
    h("span.t", h("b", r.p.slice(0, 3).join(" / ") + (r.p.length > 3 ? " e outras" : "")), h("span", DB.manifest.cade_types[r.tc] || r.tt || "")),
    h("span.mono.dim", date(r.d || r.dd)))));
}

// ---------------------------------------------------------------- painel rápido da companhia
export function companyPanel(cd) {
  const c = co(cd);
  return h("div",
    head(cd),
    c?.d ? h("p.dim", { style: "font-size:var(--fs-s)" }, c.d.length > 230 ? c.d.slice(0, 230) + "…" : c.d) : null,
    sec("Por que está no radar", signals(cd, 6)),
    sec("Números", kpis(cd)),
    sec("Oferta pública", opaCases(cd)),
    sec("Quem são os donos", ownership(cd, false)),
    sec("Últimos documentos", events(cd, { limit: 6 })),
    c ? h("p", { style: "margin-top:14px" }, h("a.btn.primary", { href: "#co-" + cd, style: "display:inline-flex;align-items:center;text-decoration:none" }, "Abrir ficha completa")) : null);
}

// ---------------------------------------------------------------- página da companhia
export function companyPage(root, cd) {
  const c = co(cd);
  if (!c) {
    root.append(h("div.empty", "Não encontrei essa companhia no cadastro da CVM. Busque pelo nome ou pelo ticker na linha de comando."));
    return;
  }
  const f = (S.f.co ||= { fam: "" });
  const blk = (cls, title, body, link) => (body && [].concat(body).some(Boolean) ? h(`section.blk${cls}`, h("header", h("h2", title), link || null), h("div.body", body)) : null);
  const evBox = h("div");
  const drawEvents = () => {
    const total = (DB.evByCd.get(cd) || []).length;
    clear(evBox).append(
      h("div.filters", seg([["", "Tudo"], ...FAM_ORDER.map((k) => [k, FAMILY[k]])], f.fam, (v) => { f.fam = v; drawEvents(); }, "Família do evento"),
        h("span.count", `${num(total)} documentos desde ${DB.manifest.years.filter((y) => DB.events[y])[0]}`)),
      events(cd, { limit: f.n || 25, fam: f.fam || null }) || h("div.empty", "Nenhum documento dessa família."),
      h("div", { style: "display:flex;gap:8px;margin-top:8px;flex-wrap:wrap" },
        total > (f.n || 25) ? h("button.btn", { type: "button", onclick: () => { f.n = (f.n || 25) + 50; drawEvents(); } }, "Mostrar mais") : null,
        DB.manifest.years.some((y) => !DB.events[y]) ? h("button.btn", { type: "button", onclick: async (e) => { e.target.disabled = true; e.target.textContent = "Carregando..."; await needYears("2000"); drawEvents(); } }, "Carregar anos anteriores") : null));
  };
  drawEvents();
  add(root, [
    head(cd, { full: true }),
    c.d ? h("p.lede", c.d) : null,
    h("div.grid",
      blk(".w6", "Por que está no radar", signals(cd) || h("div.empty", "Nenhum sinal de situação especial nos últimos meses.")),
      blk(".w6", "Números", kpis(cd) || h("div.empty", "Sem demonstrações financeiras padronizadas na CVM.")),
      blk(".w12", "Oferta pública", opaCases(cd)),
      blk(".w6", "Quem são os donos", ownership(cd, true)),
      blk(".w6", "Administradores e controladores negociando", insiders(cd, true), h("a", { href: "#ins" }, "Ver o mercado todo")),
      blk(".w6", "Recompra de ações", buybacks(cd)),
      blk(".w6", "Atos de concentração no CADE", cadeHits(cd)),
      blk(".w12", "Documentos na CVM", evBox),
      askBlock(cd))]);
}

// ---------------------------------------------------------------- oferta pública
export function opaPanel(o) {
  const c = co(o.cd), items = [];
  const kv = (label, value, small) => items.push(h("div", h("dt", label), h("dd", value, small ? h("small", small) : null)));
  const SRC = { cvm: "registro da oferta na CVM", edital: "lido no edital, confira", manual: "conferido no edital" };
  if (o.px) kv(o.ratio ? "Preço de referência" : "Preço por ação", price(o.px), SRC[o.pxs]);
  if (o.ratio) for (const [k, v] of Object.entries(o.ratio)) if (k !== "em") kv(`Por ${k}`, `${num(v, 4)} ${o.ratio.em}`, "relação de troca");
  if (o.dl) kv("Leilão", dateLong(o.dl), inDays(o.dl));
  if (o.st === "POS" && o.pf) kv("Venda depois do leilão", "até " + date(o.pf), "estimativa pela regra de 30 dias; confira no edital");
  if (o.ed) kv("Edital", date(o.ed), o.ne > 1 ? `${o.ne} versões publicadas` : null);
  if (o.q) kv("Ações visadas", qty(o.q));
  if (o.v) kv("Valor da oferta", money(o.v));
  // Novo Mercado e Nível 2 garantem 100% do preço do controle; fora deles vale o mínimo legal de 80%, salvo estatuto
  const tag100 = /novo mercado|n[ií]vel 2/i.test(c?.seg || "");
  if (o.ctl) {
    kv("Preço pago pelo controle", price(o.ctl.p), `${qty(o.ctl.q)} ${o.ctl.a} em ${date(o.ctl.d)}`);
    kv("Piso do tag along", price(o.ctl.p * (tag100 ? 1 : 0.8)), tag100 ? `100% do preço, regra do ${c.seg}` : `80% do preço (mínimo legal); 100% seria ${price(o.ctl.p)}`);
  }
  // o próprio negócio do controle não serve como preço de mercado
  let ref = c && refPrice(o.cd);
  if (ref && o.ctl && ref.src !== "B3" && ref.d === o.ctl.d) ref = null;
  if (ref) kv("Último preço conhecido", price(ref.p), `${ref.src === "B3" ? "fechamento" : "negócio de insider"} de ${date(ref.d)}`);
  const toCalc = () => {
    const k = (S.calc ||= {});
    if (o.ratio) {
      const [tk, r] = Object.entries(o.ratio).find(([key]) => key !== "em");
      Object.assign(k, { tab: "troca", "x-r": r, "x-alvo": tk, "x-of": o.ratio.em, "x-pa": refPrice(o.cd, tickerClass(tk))?.p ?? "", "x-po": "", "x-data": o.dl || k["x-data"] || "" });
    } else if (o.ctl && !o.px) {
      Object.assign(k, { tab: "tag", "t-pc": o.ctl.p, "t-pct": tag100 ? "100" : "80", "t-m": ref?.p ?? "", "t-dpag": o.ctl.d || today() });
    } else {
      Object.assign(k, { tab: "caixa", "c-p": o.px ?? "", "c-m": ref?.p ?? "", "c-data": o.dl || "" });
    }
    go("calc");
  };
  return h("div",
    h("div.card-head", h("h2", coName(o.cd)), h("span.grow"), c ? star(o.cd) : null, closeBtn()),
    h("div.meta", opaPill(o.st), (o.tk || c?.t || []).length ? h("span.tk", (o.tk || c.t).join(" ")) : null, (o.tipo || []).map((t) => h("span.tag", OPA_TIPO[t]))),
    o.of ? h("p", h("span.dim", "Quem oferta: "), o.of, o.im ? [h("span.dim", ". Intermediária: "), o.im] : null) : null,
    items.length ? h("dl.kv", items) : null,
    o.nota ? h("p.note", o.nota) : null,
    !o.ver && !o.px && !o.ratio && o.pc?.length ? h("p.dim", { style: "font-size:var(--fs-s)" }, "Valores em reais citados no edital, sem confirmação de qual é o preço: " + o.pc.slice(0, 5).map((v) => price(v)).join(", ") + ".") : null,
    !o.ver && o.eu && !o.lido ? h("p.dim", { style: "font-size:var(--fs-s)" }, "O edital ainda não foi lido pelo robô (o servidor de documentos da CVM limita os downloads). Abra o documento para ver preço e datas.") : null,
    h("div", { style: "display:flex;gap:8px;flex-wrap:wrap;margin:10px 0" },
      OPA_OPEN.has(o.st) ? h("button.btn.primary", { type: "button", onclick: toCalc }, "Calcular o retorno") : null,
      o.eu ? h("a.btn", { href: docUrl(o.eu), target: "_blank", rel: "noopener", style: "display:inline-flex;align-items:center;text-decoration:none" }, "Abrir o edital na CVM") : null,
      c ? h("a.btn", { href: "#co-" + o.cd, style: "display:inline-flex;align-items:center;text-decoration:none" }, "Ficha da companhia") : null),
    h("h3", `Linha do tempo (${o.n_ev} documentos desde ${date(o.ini)})`),
    h("ul.timeline", o.ev.map((e) => h("li", h("span.mono.dim", date(e.d)), h("span.tag", DB.manifest.kinds[e.k] || e.k), h("span.s", e.s || ""), e.u ? extLink(docUrl(e.u), "CVM") : h("span")))));
}

// ---------------------------------------------------------------- ato de concentração
export function cadePanel(r) {
  const hist = r.h || [];
  return h("div",
    h("div.card-head", h("h2", "Ato de concentração"), h("span.grow"), closeBtn()),
    h("div.meta", pill(DB.manifest.cade_status[r.st] || r.st, CADE_PILL[r.st]), h("span.mono", r.ac), r.tc ? h("span.tag", DB.manifest.cade_types[r.tc]) : null),
    h("h3", "Partes"),
    h("ul.prose", { style: "padding-left:18px;margin:0 0 8px" }, r.p.map((p) => h("li", p))),
    r.cds?.length ? h("p", h("span.dim", "Companhias abertas envolvidas: "), r.cds.map((cd, i) => [i ? ", " : "", h("a", { href: "#co-" + cd }, coName(cd))])) : null,
    h("dl.kv",
      r.d ? h("div", h("dt", "Edital publicado"), h("dd", date(r.d))) : null,
      r.dd ? h("div", h("dt", "Última decisão"), h("dd", date(r.dd))) : null,
      r.sm ? h("div", h("dt", "Setor"), h("dd", { style: "font:500 13px/1.3 var(--sans)" }, r.sn || r.sm)) : null),
    r.tt ? h("p", h("span.dim", "Operação: "), r.tt) : null,
    r.sec ? h("p", h("span.dim", "Atividade: "), r.sec) : null,
    r.law?.length ? h("p", h("span.dim", "Advogados no edital: "), r.law.join(", ")) : null,
    hist.length ? [h("h3", "Andamento"), h("ul.timeline", hist.map(([d, st]) => h("li", h("span.mono.dim", date(d)), h("span.s", DB.manifest.cade_status[st] || st), h("span"), h("span"))))] : null,
    h("div", { style: "display:flex;gap:8px;flex-wrap:wrap;margin:10px 0" },
      r.u ? h("a.btn", { href: douUrl(r.u), target: "_blank", rel: "noopener", style: "display:inline-flex;align-items:center;text-decoration:none" }, "Edital no Diário Oficial") : null,
      r.du ? h("a.btn", { href: douUrl(r.du), target: "_blank", rel: "noopener", style: "display:inline-flex;align-items:center;text-decoration:none" }, "Decisão no Diário Oficial") : null),
    h("p.faint", { style: "font-size:var(--fs-xs)" }, "Lido automaticamente dos editais e despachos publicados no Diário Oficial da União. A ligação com companhias abertas é feita pelo nome e pode falhar."));
}

export const PANELS = {
  co: (id) => (co(+id) ? companyPanel(+id) : null),
  opa: (id) => { const o = DB.opas.find((x) => `${x.cd}:${x.ini}` === id); return o ? opaPanel(o) : null; },
  cade: (id) => { const r = DB.cade.find((x) => x.ac === id); return r ? cadePanel(r) : null; },
};
export const openCompany = (cd) => openPanel(companyPanel(cd), { t: "co", id: cd });
