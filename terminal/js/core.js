// Estado, dados e utilitários comuns do terminal. Sem dependências externas.

export const DB = { ready: false, events: {}, evAll: [] };

// Estado que sobrevive a uma nova versão da página (claude.hot) e ao recarregar a rota.
export const S = { f: {}, calc: {}, ask: { q: "" } };

// ---------------------------------------------------------------- DOM
/** h("div.a.b#id", {attrs}, ...filhos) — texto sempre entra como nó de texto. */
export function h(spec, attrs, ...kids) {
  const m = spec.match(/^([a-z0-9-]+)?((?:[.#][^.#]+)*)$/i);
  const el = document.createElement(m[1] || "div");
  for (const part of m[2].match(/[.#][^.#]+/g) || []) {
    if (part[0] === "#") el.id = part.slice(1);
    else el.classList.add(part.slice(1));
  }
  if (attrs && (typeof attrs !== "object" || attrs instanceof Node || Array.isArray(attrs))) {
    kids.unshift(attrs);
    attrs = null;
  }
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "class") el.classList.add(...String(v).split(/\s+/).filter(Boolean));
    else if (k === "style") el.style.cssText = v;
    else if (k === "dataset") Object.assign(el.dataset, v);
    else if (k in el && !["list", "form"].includes(k) && typeof v !== "string") el[k] = v;
    else el.setAttribute(k, v === true ? "" : v);
  }
  add(el, kids);
  return el;
}
export function add(el, kids) {
  for (const k of [].concat(kids)) {
    if (k == null || k === false) continue;
    if (Array.isArray(k)) add(el, k);
    else el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  }
  return el;
}
export const clear = (el) => (el.replaceChildren(), el);
const SVG = "http://www.w3.org/2000/svg";
export function s(tag, attrs, ...kids) {
  const el = document.createElementNS(SVG, tag);
  for (const [k, v] of Object.entries(attrs || {})) {
    if (v == null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else el.setAttribute(k, v);
  }
  for (const k of kids.flat()) if (k != null) el.append(k instanceof Node ? k : document.createTextNode(String(k)));
  return el;
}

// ---------------------------------------------------------------- formatos (pt-BR)
const nf = (d) => new Intl.NumberFormat("pt-BR", { minimumFractionDigits: d, maximumFractionDigits: d });
const NF = [nf(0), nf(1), nf(2), nf(3), nf(4)];
export const num = (v, d = 0) => (v == null || !isFinite(v) ? "–" : NF[d].format(v));
export const pct = (v, d = 1) => (v == null || !isFinite(v) ? "–" : NF[d].format(v) + "%");
export const mult = (v, d = 1) => (v == null || !isFinite(v) ? "–" : NF[d].format(v) + "x");
/** Valor em R$ (unidades) -> "R$ 1,2 bi". */
export function money(v, unit = true) {
  if (v == null || !isFinite(v)) return "–";
  const a = Math.abs(v), p = unit ? "R$ " : "";
  if (a >= 1e9) return p + NF[a >= 1e10 ? 1 : 2].format(v / 1e9) + " bi";
  if (a >= 1e6) return p + NF[a >= 1e8 ? 0 : 1].format(v / 1e6) + " mi";
  if (a >= 1e3) return p + NF[0].format(v / 1e3) + " mil";
  return p + NF[0].format(v);
}
/** Valor já em R$ milhões -> "1.234" ou "12,3 bi". */
export const mi = (v) => (v == null || !isFinite(v) ? "–" : Math.abs(v) >= 1e4 ? NF[1].format(v / 1e3) + " bi" : NF[Math.abs(v) < 100 ? 1 : 0].format(v));
/** Valor em R$ milhões com unidade: "R$ 1.289 mi" ou "R$ 12,3 bi". */
export const brl = (v) => (v == null || !isFinite(v) ? "–" : "R$ " + mi(v) + (Math.abs(v) >= 1e4 ? "" : " mi"));
export const price = (v) => (v == null ? "–" : "R$ " + NF[2].format(v));
export const signed = (v, d = 1) => (v == null || !isFinite(v) ? "–" : (v > 0 ? "+" : "") + NF[d].format(v) + "%");
export const qty = (v) => (v == null ? "–" : Math.abs(v) >= 1e6 ? NF[1].format(v / 1e6) + " mi" : NF[0].format(v));
const MES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
export const date = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}` : "–");
export const dateLong = (iso) => (iso ? `${+iso.slice(8, 10)} ${MES[+iso.slice(5, 7) - 1]} ${iso.slice(0, 4)}` : "–");
export const month = (ym) => `${MES[+ym.slice(5, 7) - 1]}/${ym.slice(2, 4)}`;
export const today = () => DB.manifest?.today || new Date().toISOString().slice(0, 10);
export const days = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);
export const addDays = (iso, n) => new Date(Date.parse(iso) + n * 864e5).toISOString().slice(0, 10);
export const ago = (n) => addDays(today(), -n);
export function inDays(iso) {
  const n = days(today(), iso);
  return n === 0 ? "hoje" : n > 0 ? `em ${n} d` : `há ${-n} d`;
}
export const norm = (t) => (t || "").normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

// ---------------------------------------------------------------- vocabulário
export const FAMILY = {
  deal: "Oferta e controle",
  mna: "M&A",
  flow: "Fluxo e preço",
  cap: "Capital e reorganização",
  dist: "Crédito e alertas",
};
export const FAM_COLOR = { mna: "var(--f-mna)", deal: "var(--f-deal)", flow: "var(--f-flow)", cap: "var(--f-cap)", dist: "var(--f-dist)", other: "var(--f-other)" };
export const FAM_ORDER = ["mna", "deal", "flow", "cap", "dist"];
const T2F = {
  OPA: "deal", PUT: "deal", TAG: "deal", DELIST: "deal", PILL: "deal",
  MNA: "mna", RUMOR: "mna", CADE: "mna",
  STAKE: "flow", SELLDOWN: "flow", INSIDER: "flow", INSIDER_V: "flow", BUYBACK: "flow", ACTIV: "flow", PX_UP: "flow", PX_DOWN: "flow",
  RIGHTS: "cap", RECESSO: "cap", EXTRA: "cap", SPLIT: "cap",
  DISTRESS: "dist", LEVER: "dist", ACCT: "dist",
};
const C2F = {
  OPA: "deal", CTRL: "deal", DELIST: "deal", MNA: "mna", RUMOR: "mna", STAKE: "flow", BUYBACK: "flow", ACTIV: "flow",
  CAPITAL: "cap", REORG: "cap", SPLIT: "cap", DISTRESS: "dist", ACCT: "dist",
};
// rótulo curto para as marcas; o nome completo fica na dica
const T_SHORT = {
  OPA: "OPA", PUT: "Put pós-leilão", TAG: "Tag along", DELIST: "Fechamento de capital", PILL: "Poison pill", MNA: "M&A", RUMOR: "Rumor", CADE: "CADE",
  STAKE: "Acúmulo de posição", SELLDOWN: "Redução de posição", INSIDER: "Insiders compram", INSIDER_V: "Insiders vendem", BUYBACK: "Recompra", ACTIV: "Ativismo",
  RIGHTS: "Direitos", RECESSO: "Recesso", EXTRA: "Provento extra", SPLIT: "Grupamento", DISTRESS: "Reestruturação", LEVER: "Alavancagem", ACCT: "Alerta contábil",
  PX_UP: "Alta forte", PX_DOWN: "Queda forte",
};
export const thesisShort = (t) => T_SHORT[t] || DB.manifest.theses[t] || t;
export const thesisFam = (t) => T2F[t] || "other";
export const catLabel = (c) => DB.manifest.cats[c]?.[0] || c;
export const thesisLabel = (t) => DB.manifest.theses[t] || t;
export const CADE_PILL = { NOTIFICADO: "wait", APROVADO: "live", RESTRICOES: "wait", REPROVADO: "off", COMPLEXO: "off", IMPUGNADO: "off", TRIBUNAL: "off", AVOCADO: "off", NAO_CONHECIDO: "done", ARQUIVADO: "done" };
export const OPA_OPEN = new Set(["EDIT", "ANUN", "DISC", "DATA", "POS"]);
export const OPA_ORDER = ["EDIT", "POS", "ANUN", "DISC", "DATA", "LEIL", "CANC", "ENC"];
export const catFam = (c) => C2F[c] || "other";
export const FLAG = {
  recesso: "recesso", preferencia: "direito de preferência", conclusao: "conclusão", rescisao: "desfeita", extraordinario: "extraordinário",
  edital: "edital", leilao: "leilão", superveniente: "aquisição superveniente", cade: "CADE", nao_vinculante: "não vinculante",
  vinculante: "vinculante", rj: "RJ", re: "RE", waiver: "waiver", upi: "UPI", auditor: "auditor", atraso: "atraso", pilula: "poison pill",
  compra: "compra", venda: "venda",
};
export const OPA_TIPO = {
  controle: "alienação de controle", cancel: "cancelamento de registro", conversao: "conversão de registro", saida_nm: "saída de segmento",
  voluntaria: "voluntária", parcial: "parcial", aumento: "aumento de participação", permuta: "permuta", unificada: "unificada", concorrente: "concorrente",
};
export const OPA_PILL = { EDIT: "live", ANUN: "wait", DISC: "wait", DATA: "wait", POS: "live", LEIL: "done", CANC: "off", ENC: "done" };
export const OPA_SHORT = { EDIT: "Edital publicado", ANUN: "Anunciada", DISC: "Em discussão", DATA: "Sem resultado", POS: "Período de put", LEIL: "Leilão realizado", CANC: "Cancelada", ENC: "Encerrada" };
export const SIT_EMISSOR = { RJ: "Recuperação judicial", RE: "Recuperação extrajudicial", FAL: "Falência", LIQJ: "Liquidação judicial", LIQE: "Liquidação extrajudicial", PRE: "Pré-operacional", PAR: "Paralisada" };

export const docUrl = (u) => {
  const [p, q, v] = String(u).split(".");
  return `https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?Tela=ext&descTipo=IPE&CodigoInstituicao=1&numProtocolo=${p}&numSequencia=${q}&numVersao=${v}`;
};
export const douUrl = (u) => "https://www.in.gov.br/web/dou/-/" + encodeURIComponent(u);
export const extLink = (href, text, title) => h("a.doc", { href, target: "_blank", rel: "noopener", title: title || "Abre o documento original em outra aba", onclick: (e) => e.stopPropagation() }, text);

// ---------------------------------------------------------------- dados
async function getJSON(name) {
  const r = await fetch("data/" + name);
  if (!r.ok) throw new Error(`${name}: HTTP ${r.status}`);
  return r.json();
}
const groupBy = (rows, key) => {
  const m = new Map();
  for (const r of rows) {
    const k = typeof key === "function" ? key(r) : r[key];
    if (k == null) continue;
    (m.get(k) || m.set(k, []).get(k)).push(r);
  }
  return m;
};

export async function loadAll() {
  const mf = (DB.manifest = await getJSON("manifest.json"));
  const y = mf.years[mf.years.length - 1];
  const files = ["companies", "opas", "situations", "insiders", "trades", "buybacks", "fundamentals", "ownership", "offerings", "cade", "lastpx"];
  const names = files.map((f) => f + ".json").concat(`events_${y}.json`, mf.files["quotes.json"] ? ["quotes.json"] : []);
  const got = await Promise.all(names.map((n) => getJSON(n).catch((e) => (console.warn(e), []))));
  const D = Object.fromEntries(names.map((n, i) => [n.replace(".json", ""), got[i]]));
  DB.companies = D.companies;
  DB.byCd = new Map(D.companies.map((c) => [c.cd, c]));
  DB.byTicker = new Map();
  for (const c of D.companies) for (const t of c.t || []) DB.byTicker.set(t, c);
  DB.opas = D.opas;
  DB.opaByCd = groupBy(D.opas, "cd");
  DB.sit = D.situations;
  DB.sitByCd = new Map(D.situations.map((x) => [x.cd, x]));
  DB.ins = D.insiders;
  DB.insByCd = groupBy(D.insiders, "cd");
  DB.trades = D.trades;
  DB.tradesByCd = groupBy(D.trades, "cd");
  DB.bb = D.buybacks;
  DB.bbByCd = groupBy(D.buybacks, "cd");
  DB.fund = D.fundamentals;
  DB.fundByCd = new Map(D.fundamentals.map((x) => [x.cd, x]));
  DB.own = D.ownership;
  DB.ownByCd = new Map(D.ownership.map((x) => [x.cd, x]));
  DB.offers = D.offerings;
  DB.cade = D.cade;
  DB.cadeByCd = new Map();
  for (const r of D.cade) for (const cd of r.cds || []) (DB.cadeByCd.get(cd) || DB.cadeByCd.set(cd, []).get(cd)).push(r);
  DB.pxByCd = groupBy(D.lastpx, "cd");
  DB.quotes = D.quotes || null;
  DB.qByT = new Map((D.quotes || []).map((q) => [q.t, q]));
  addYear(y, D[`events_${y}`]);
  DB.ready = true;
  return DB;
}
function addYear(y, rows) {
  DB.events[y] = rows;
  DB.evAll = Object.keys(DB.events).sort().reverse().flatMap((k) => DB.events[k]);
  DB.evAll.sort((a, b) => (a.d < b.d ? 1 : a.d > b.d ? -1 : b.i - a.i));
  DB.evByCd = groupBy(DB.evAll, "cd");
}
/** Carrega anos anteriores sob demanda; devolve true se algo novo entrou. */
export async function needYears(sinceIso) {
  const want = DB.manifest.years.filter((y) => String(y) >= sinceIso.slice(0, 4) && !DB.events[y]);
  if (!want.length) return false;
  const got = await Promise.all(want.map((y) => getJSON(`events_${y}.json`).catch(() => [])));
  want.forEach((y, i) => addYear(y, got[i]));
  return true;
}

// ---------------------------------------------------------------- companhias e preços
export const co = (cd) => DB.byCd.get(cd);
export const coName = (cd, e) => co(cd)?.n || e?.n || `CVM ${cd}`;
export const tickers = (cd) => (co(cd)?.t || []).join(" ");
export function findCompanies(q, limit = 8) {
  const n = norm(q).trim();
  if (!n) return [];
  const out = [];
  for (const c of DB.companies) {
    const tk = (c.t || []).map((t) => t.toLowerCase());
    const name = norm(c.n);
    let score = 0;
    if (tk.includes(n)) score = 100;
    else if (tk.some((t) => t.startsWith(n))) score = 80;
    else if (name.startsWith(n)) score = 60;
    else if (name.includes(" " + n)) score = 40;
    else if (n.length >= 3 && name.includes(n)) score = 20;
    if (score) out.push([score + (c.t ? 5 : 0) + (c.r === "A" ? 2 : 0), c]);
  }
  return out.sort((a, b) => b[0] - a[0] || a[1].n.length - b[1].n.length).slice(0, limit).map((x) => x[1]);
}
/**
 * Preço de referência de uma companhia (ou de uma classe de ação). Em ordem de preferência:
 * cotação da B3, quando o pipeline recebeu o arquivo; fechamento de fim de mês tirado das carteiras
 * de fundos (CVM); último negócio declarado por insiders. Sem classe, vale o papel mais negociado.
 */
export function refPrice(cd, cls) {
  const c = co(cd);
  const q = (c?.t || []).map((t) => DB.qByT.get(t)).filter((x) => x && (!cls || tickerClass(x.t) === cls)).sort((a, b) => (b.vol || 0) - (a.vol || 0))[0];
  const px = (DB.pxByCd.get(cd) || []).filter((x) => !cls || x.a === cls).sort((a, b) => (a.d < b.d ? 1 : a.d > b.d ? -1 : (b.n || 0) - (a.n || 0)))[0];
  if (q) return { p: q.p, d: q.d, src: "B3", t: q.t, a: tickerClass(q.t), q, row: (DB.pxByCd.get(cd) || []).find((x) => x.t === q.t) };
  return px ? { p: px.p, d: px.d, src: px.s === "F" ? "fundos" : "insiders", a: px.a, t: px.t, row: px } : null;
}
export const SRC_LONG = { B3: "fechamento da B3", fundos: "fechamento de fim de mês, tirado das carteiras de fundos publicadas pela CVM", insiders: "último negócio declarado por administradores e controladores" };
export const SRC_SHORT = { B3: "fechamento", fundos: "fechamento do mês", insiders: "negócio de insider" };
/** Preço principal com variações e série mensal. As variações vêm da B3 quando há cotação; senão, dos fechamentos mensais. */
export function priceInfo(cd, cls) {
  const r = refPrice(cd, cls);
  if (!r) return null;
  const row = r.row || {}, q = r.q || {};
  const pick = (k) => (r.src === "B3" ? q[k] : r.src === "fundos" ? row[k] : null) ?? null;
  return { ...r, d1: q.d1 ?? null, m1: pick("m1"), m3: pick("m3"), m6: r.src === "fundos" ? row.m6 ?? null : null, m12: pick("m12"), hi: q.hi ?? null, lo: q.lo ?? null, vol: q.vol ?? null, vn: q.vn, h: row.h || null, n: row.n, sp: row.sp, bk: row.bk };
}
export const tickerClass = (t) => ({ 3: "ON", 4: "PN", 5: "PNA", 6: "PNB", 7: "PNC", 8: "PND", 11: "UNT" }[+t.replace(/^[A-Z0-9]{4}/, "").replace(/\D/g, "")] || "?");
/** Valor de mercado aproximado em R$ milhões (null quando só há preço de unit). */
export function marketCap(cd) {
  const f = DB.fundByCd.get(cd);
  if (!f || !(f.on || f.pn)) return null;
  const on = refPrice(cd, "ON"), pn = refPrice(cd, "PN") || refPrice(cd, "PNA") || refPrice(cd, "PNB");
  const p1 = on || pn, p2 = pn || on;
  if (!p1) return null;
  const sh = (f.on || 0) - (f.tes || 0);
  const v = (sh * p1.p + (f.pn || 0) * p2.p) / 1e6;
  // menos de 2% do patrimônio é sinal de número de ações ou preço em unidade errada: melhor não mostrar
  if (f.pl > 20 && v / f.pl < 0.02) return null;
  const d = p1.d < p2.d ? p1.d : p2.d;
  // grupamento, desdobramento ou bonificação recente: o número de ações e o preço podem estar em bases diferentes
  const late = (k) => [p1.row?.[k], p2.row?.[k]].filter(Boolean).sort().pop();
  const bk = late("bk"), sp = late("sp");
  const base = (bk && days(bk, today()) <= 75) || (sp && sp >= addDays(d, -30));
  return { v, d, src: p1.src, base: !!base };
}
/** Preço que não é da B3 e tem mais de 120 dias: tratamos como defasado. */
export const stalePx = (mc) => !!mc && mc.src !== "B3" && days(mc.d, today()) > 120;
/** Motivo para desconfiar do valor de mercado, em palavras; null quando não há. */
export const capWarn = (mc) => (!mc ? null : mc.base ? "grupamento, desdobramento ou bonificação recente: o número de ações e o preço podem não estar na mesma base" : stalePx(mc) ? "preço com mais de 4 meses" : null);
export function metrics(cd) {
  const f = DB.fundByCd.get(cd);
  if (!f) return null;
  const mc = marketCap(cd);
  const m = { f, mc, margin: f.ebitda != null && f.rec ? (100 * f.ebitda) / f.rec : null, lev: f.dl != null && f.ebitda > 0 ? f.dl / f.ebitda : null };
  if (mc && !f.fin) {
    m.ev = mc.v + (f.dl || 0);
    m.evEbitda = f.ebitda > 0 ? m.ev / f.ebitda : null;
  }
  if (mc) {
    m.pvp = f.pl > 0 ? mc.v / f.pl : null;
    m.pl = f.ll > 0 ? mc.v / f.ll : null;
  }
  return m;
}

// ---------------------------------------------------------------- lista pessoal (só neste navegador)
const WKEY = "mesa.watch.v1";
export const watch = {
  list() {
    try { return JSON.parse(localStorage.getItem(WKEY) || "[]").filter((x) => Number.isInteger(x)); } catch { return []; }
  },
  has(cd) { return this.list().includes(cd); },
  toggle(cd) {
    const l = this.list(), i = l.indexOf(cd);
    i >= 0 ? l.splice(i, 1) : l.push(cd);
    try { localStorage.setItem(WKEY, JSON.stringify(l)); } catch { /* sem armazenamento: vale só nesta visita */ }
    return i < 0;
  },
};

// ---------------------------------------------------------------- navegação
export const go = (hash) => { if (location.hash !== "#" + hash) location.hash = hash; else dispatchEvent(new HashChangeEvent("hashchange")); };
export const bus = new EventTarget();
export const emit = (name, detail) => bus.dispatchEvent(new CustomEvent(name, { detail }));
