// Telas principais: painel do dia, situações, ofertas públicas, M&A, documentos, crédito e CADE.
import {
  DB, S, h, clear, num, pct, mult, money, brl, price, date, dateLong, month, today, addDays, ago, inDays, norm,
  FAMILY, FAM_COLOR, FAM_ORDER, thesisFam, catFam, catLabel, OPA_TIPO, OPA_OPEN, OPA_ORDER, CADE_PILL, SIT_EMISSOR,
  co, coName, marketCap, metrics, refPrice, priceInfo, tickerClass, signed, SRC_SHORT, docUrl, extLink, needYears,
} from "./core.js";
import { thesisChip, catChip, flagTags, opaPill, pill, imp, meter, star, tkCell, mcCell, chg, item, seg, search, select, viewHead, table, columns, hbars, eventLine } from "./widgets.js";
import { openPanel, filters, PERIODS } from "./shell.js";
import { openCompany, opaPanel, cadePanel, opaTerms } from "./company.js";

const check = (id, label, value, onChange) => h("label", h("input", { type: "checkbox", id, checked: !!value, onchange: (e) => onChange(e.target.checked) }), label);
const nameCell = (cd, e) => {
  const c = co(cd);
  return [c?.n || e?.n || `CVM ${cd}`, c && SIT_EMISSOR[c.e] && c.e !== "PRE" ? [" ", h("span.tag", c.e)] : null];
};
const evText = (e) => (e._q ||= norm(`${coName(e.cd, e)} ${(co(e.cd)?.t || []).join(" ")} ${e.s || ""}`));
const chipsShort = (list, make, max = 3) => h("span.chips", list.slice(0, max).map(make), list.length > max ? h("span.tag", { title: list.slice(max).map((t) => DB.manifest.theses[t] || catLabel(t)).join(", ") }, `+${list.length - max}`) : null);
const blk = (cls, title, link, body) => h(`section.blk${cls}`, h("header", h("h2", title), link ? h("a", { href: "#" + link[0] }, link[1]) : null), h("div.body", body));
const opaSort = (a, b) => OPA_ORDER.indexOf(a.st) - OPA_ORDER.indexOf(b.st) || (a.ult < b.ult ? 1 : -1);

// ---------------------------------------------------------------- painel do dia
export function home(root) {
  const mf = DB.manifest, ref = mf.asof.events, from7 = addDays(ref, -7);
  const hot = DB.evAll.filter((e) => e.d >= from7 && e.i === 3);
  const open = DB.opas.filter((o) => OPA_OPEN.has(o.st)).sort(opaSort);
  const cadeOpen = DB.cade.filter((r) => r.st === "NOTIFICADO").length;
  root.append(
    viewHead("Mesa de situações especiais"),
    h("p.lede", "Documentos públicos lidos até ", h("b", dateLong(ref)), ". Hoje há ", h("b", `${open.length} ofertas públicas em aberto`), ", ",
      h("b", `${num(cadeOpen)} atos de concentração em análise no CADE`), " e ", h("b", `${num(DB.sit.length)} companhias com algum sinal`),
      ` de situação especial. Na última semana saíram ${num(hot.length)} documentos de alta relevância.`));

  const top = DB.sit.filter((x) => co(x.cd)?.t).slice(0, 10);
  const sitTbl = h("ul.list", top.map((x) => item(() => openCompany(x.cd),
    meter(x.sc),
    h("div.t", h("b", nameCell(x.cd), " ", tkCell(x.cd)), h("div.chips", { style: "margin-top:3px" }, x.tg.slice(0, 5).map(thesisChip), x.tg.length > 5 ? h("span.tag", `+${x.tg.length - 5}`) : null)),
    h("span.mono.dim", date(x.ult)))));

  const opaList = h("ul.list", open.slice(0, 9).map((o) => item(() => openPanel(opaPanel(o), { t: "opa", id: `${o.cd}:${o.ini}` }),
    opaPill(o.st), h("span.t", h("b", coName(o.cd)), h("span", o.dl ? `Leilão em ${date(o.dl)} (${inDays(o.dl)}). ` : "", opaTerms(o, true))), h("span"))));

  const hotList = hot.length
    ? h("ul.timeline", hot.slice(0, 9).map((e) => eventLine(e, { withCo: true })))
    : h("div.empty", "Nenhum documento de alta relevância nos últimos 7 dias.");

  const cadeList = h("ul.list", DB.cade.filter((r) => r.cds?.length && (r.d || r.dd)).sort((a, b) => ((a.d || a.dd) < (b.d || b.dd) ? 1 : -1)).slice(0, 7).map((r) => item(() => openPanel(cadePanel(r), { t: "cade", id: r.ac }),
    pill(mf.cade_status[r.st] || r.st, CADE_PILL[r.st]),
    h("span.t", h("b", r.cds.map((cd) => coName(cd)).join(", ")), h("span", r.p.slice(0, 3).join(" / "))),
    h("span.mono.dim", date(r.d || r.dd)))));

  // documentos por semana, por família (26 semanas)
  const refD = new Date(ref + "T00:00:00Z"), monday = addDays(ref, -((refD.getUTCDay() + 6) % 7)), start = addDays(monday, -25 * 7);
  const weeks = Array.from({ length: 26 }, (_, i) => addDays(start, i * 7));
  const counts = Object.fromEntries(FAM_ORDER.map((k) => [k, weeks.map(() => 0)]));
  for (const e of DB.evAll) {
    if (e.d < start) break;
    const fam = catFam(e.c[0]);
    if (fam !== "other") counts[fam][Math.min(25, Math.floor((Date.parse(e.d) - Date.parse(start)) / 6048e5))]++;
  }
  const chart = columns({
    cats: weeks.map((w) => `${w.slice(8, 10)}/${w.slice(5, 7)}`), height: 190, label: "Documentos de situações especiais por semana, por família",
    series: FAM_ORDER.map((k) => ({ label: FAMILY[k], color: FAM_COLOR[k], values: counts[k] })),
  });

  // insiders no último mês declarado
  const m = mf.asof.insiders, net = new Map();
  for (const r of DB.ins) if (r.m === m && r.g !== "TES") net.set(r.cd, (net.get(r.cd) || 0) + (r.bv || 0) - (r.sv || 0));
  const ranked = [...net].filter(([cd]) => co(cd)?.t).sort((a, b) => b[1] - a[1]);
  const bar = ([cd, v]) => ({ label: co(cd).n, value: v, text: money(Math.abs(v), false), color: v > 0 ? "var(--f-mna)" : "var(--f-deal)", onClick: () => openCompany(cd) });
  const insBody = [
    h("h3", { style: "margin-top:2px" }, "Maiores compras líquidas"), hbars(ranked.filter((x) => x[1] > 0).slice(0, 5).map(bar)),
    h("h3", "Maiores vendas líquidas"), hbars(ranked.filter((x) => x[1] < 0).slice(-5).reverse().map(bar)),
  ];

  // preço: quem mais andou entre os dois últimos fechamentos de mês (só papéis que vários fundos carregam)
  const pm = mf.px_months || [];
  const moved = DB.companies.filter((c) => c.t).map((c) => ({ c, p: priceInfo(c.cd) })).filter((x) => x.p && x.p.src !== "insiders" && x.p.m1 != null && (x.p.src === "B3" || x.p.n >= 5));
  moved.sort((a, b) => b.p.m1 - a.p.m1);
  const mv = (x) => ({ label: x.c.n, title: `${x.c.n} (${x.p.t}): ${price(x.p.p)} em ${date(x.p.d)}`, value: x.p.m1, text: signed(x.p.m1), color: x.p.m1 > 0 ? "var(--f-mna)" : "var(--f-deal)", onClick: () => openCompany(x.c.cd) });
  const ups = moved.filter((x) => x.p.m1 > 0).slice(0, 6), downs = moved.filter((x) => x.p.m1 < 0).slice(-6).reverse();
  const quando = mf.asof.quotes ? `em um mês, até ${date(mf.asof.quotes)}` : pm.length > 1 ? `em ${month(pm[pm.length - 1])}` : "";

  root.append(h("div.grid",
    blk(".w8", "Onde há mais sinais agora", ["sit", "Todas as situações"], sitTbl),
    blk(".w4", "Ofertas públicas em aberto", ["opa", "Todas as ofertas"], opaList),
    blk(".w6", "Alta relevância nos últimos 7 dias", ["evt", "Todos os documentos"], hotList),
    blk(".w6", "CADE com companhia aberta", ["cade", "Todos os atos"], cadeList),
    blk(".w8", "Documentos por semana, por família", null, chart),
    blk(".w4", `Insiders em ${month(m)}`, ["ins", "Ver o mercado"], insBody),
    ups.length ? blk(".w6", `Maiores altas ${quando}`, ["scr", "Triagem"], hbars(ups.map(mv))) : null,
    downs.length ? blk(".w6", `Maiores quedas ${quando}`, ["scr", "Triagem"], hbars(downs.map(mv))) : null));
}

// ---------------------------------------------------------------- situações
export function sit(root) {
  const f = filters("sit", { fam: "", q: "", listed: true });
  const count = h("span.count");
  const rows = () => {
    const q = norm(f.q).trim();
    return DB.sit.filter((x) => {
      const c = co(x.cd);
      if (!c || (f.listed && !c.t)) return false;
      if (f.fam && !x.tg.some((t) => thesisFam(t) === f.fam)) return false;
      return !q || norm(c.n + " " + (c.t || []).join(" ")).includes(q);
    });
  };
  const tbl = table([
    { k: "sc", label: "Sinais", title: "Intensidade dos sinais recentes, de 0 a 100", cell: (x) => meter(x.sc), val: (x) => x.sc },
    { k: "n", label: "Companhia", cls: "name", cell: (x) => nameCell(x.cd), val: (x) => norm(co(x.cd).n) },
    { k: "t", label: "Ticker", cell: (x) => tkCell(x.cd) },
    { k: "tg", label: "Teses", cell: (x) => chipsShort(x.tg, thesisChip, 4) },
    { k: "ult", label: "Último sinal", cell: (x) => h("span.mono.dim", date(x.ult)), val: (x) => x.ult },
    { k: "m1", label: "Em 1 mês", num: true, title: "Variação do preço da ação em um mês, sem ajuste por proventos", cell: (x) => chg(priceInfo(x.cd)?.m1), val: (x) => priceInfo(x.cd)?.m1 },
    { k: "mc", label: "Valor de mercado", num: true, title: "Aproximado: ações emitidas vezes o último preço conhecido. Com asterisco, o preço tem mais de 4 meses ou houve grupamento, desdobramento ou bonificação recente", cell: (x) => mcCell(x.cd), val: (x) => marketCap(x.cd)?.v },
    { k: "w", label: "", cell: (x) => star(x.cd) },
  ], { rows: rows(), onRow: (x) => openCompany(x.cd), selected: (x) => S.sel?.t === "co" && S.sel.id === x.cd, label: "Situações especiais" });
  const apply = () => { const r = rows(); tbl.update(r); count.textContent = `${num(r.length)} companhias`; };
  root.append(
    viewHead("Situações especiais", "Companhias ordenadas pela intensidade dos sinais recentes em documentos públicos. O número aponta onde olhar primeiro; não é recomendação. Valor de mercado com asterisco pede conferência: o preço é antigo ou o número de ações mudou há pouco."),
    h("div.filters",
      seg([["", "Todas"], ...FAM_ORDER.map((k) => [k, FAMILY[k]])], f.fam, (v) => { f.fam = v; apply(); }, "Família de tese"),
      search("sit-q", f.q, (v) => { f.q = v; apply(); }),
      check("sit-listed", "Só com ação negociada", f.listed, (v) => { f.listed = v; apply(); }),
      count),
    tbl);
  apply();
}

// ---------------------------------------------------------------- ofertas públicas
export function opa(root) {
  const f = filters("opa", { st: "open", q: "" });
  const count = h("span.count");
  const rows = () => {
    const q = norm(f.q).trim();
    return DB.opas.filter((o) => (f.st === "open" ? OPA_OPEN.has(o.st) : f.st === "closed" ? !OPA_OPEN.has(o.st) : true)
      && (!q || norm(`${coName(o.cd)} ${(o.tk || co(o.cd)?.t || []).join(" ")} ${o.of || ""}`).includes(q))).sort(opaSort);
  };
  const SRC = { cvm: "CVM", edital: "edital", manual: "conferido" };
  // preço de mercado do papel visado; negócio de insider no dia da venda do controle não conta
  const mkt = (o) => {
    if (!co(o.cd) || !OPA_OPEN.has(o.st)) return null;
    const r = refPrice(o.cd, o.tk?.length ? tickerClass(o.tk[0]) : undefined);
    return r && !(o.ctl && r.src === "insiders" && r.d === o.ctl.d) ? r : null;
  };
  const tbl = table([
    { k: "st", label: "Situação", cell: (o) => opaPill(o.st), val: (o) => OPA_ORDER.indexOf(o.st) },
    { k: "n", label: "Companhia", cls: "name", cell: (o) => coName(o.cd), val: (o) => norm(coName(o.cd)) },
    { k: "t", label: "Ticker", cell: (o) => h("span.tk", (o.tk || co(o.cd)?.t || []).slice(0, 2).join(" ") || "–") },
    { k: "px", label: "Preço ou troca", cls: "terms", cell: (o) => [opaTerms(o, true), o.pxs ? [" ", h("span.tag", { title: "De onde veio o preço" }, SRC[o.pxs])] : null], val: (o) => o.px },
    { k: "ref", label: "Preço de mercado", num: true, title: "Último preço conhecido do papel visado, com a data", cell: (o) => { const r = mkt(o); return r ? [price(r.p), " ", h("span.dim", { title: SRC_SHORT[r.src] }, date(r.d).slice(0, 5))] : "–"; }, val: (o) => mkt(o)?.p },
    { k: "dl", label: "Leilão", cell: (o) => (o.dl ? [h("span.mono", date(o.dl)), " ", h("span.dim", inDays(o.dl))] : "–"), val: (o) => o.dl },
    { k: "of", label: "Quem oferta", cls: "name", cell: (o) => o.of || h("span.faint", "não identificado") },
    { k: "tipo", label: "Tipo", cell: (o) => h("span.chips", (o.tipo || []).slice(0, 2).map((t) => h("span.tag", OPA_TIPO[t]))) },
    { k: "ult", label: "Último documento", cell: (o) => h("span.mono.dim", date(o.ult)), val: (o) => o.ult },
    { k: "eu", label: "Edital", cell: (o) => (o.eu ? extLink(docUrl(o.eu), "CVM") : "–") },
  ], { rows: rows(), onRow: (o) => openPanel(opaPanel(o), { t: "opa", id: `${o.cd}:${o.ini}` }), selected: (o) => S.sel?.t === "opa" && S.sel.id === `${o.cd}:${o.ini}`, label: "Ofertas públicas de aquisição" });
  const apply = () => { const r = rows(); tbl.update(r); count.textContent = `${num(r.length)} ofertas`; };
  root.append(
    viewHead("Ofertas públicas de aquisição", "Casos montados a partir dos fatos relevantes, editais e registros da CVM desde 2024. Preço e datas vêm do edital quando ele pôde ser lido; confira sempre no documento."),
    h("div.filters",
      seg([["open", "Em aberto"], ["closed", "Encerradas"], ["", "Todas"]], f.st, (v) => { f.st = v; apply(); }, "Situação da oferta"),
      search("opa-q", f.q, (v) => { f.q = v; apply(); }, "Filtrar por companhia ou ofertante"),
      count),
    tbl);
  apply();
}

// ---------------------------------------------------------------- documentos (base de M&A, feed geral e crédito)
function eventsBody(box, { name, base, subs, cats, defaults }) {
  const f = filters(name, { per: "90", imp: "1", cat: "", sub: "", q: "", ...defaults });
  const count = h("span.count");
  const since = () => (f.per === "all" ? "0000" : ago(+f.per));
  const rows = () => {
    const s = since(), q = norm(f.q).trim(), sub = subs?.find((x) => x[0] === f.sub)?.[2], out = [];
    for (const e of DB.evAll) {
      if (e.d < s) break; // DB.evAll vem do mais recente para o mais antigo
      if (e.i >= +f.imp && base(e) && (!f.cat || e.c.includes(f.cat)) && (!sub || sub(e)) && (!q || evText(e).includes(q))) out.push(e);
    }
    return out;
  };
  const tbl = table([
    { k: "i", label: "", cell: (e) => imp(e.i) },
    { k: "d", label: "Data", cell: (e) => h("span.mono", date(e.d)), val: (e) => e.d },
    { k: "n", label: "Companhia", cls: "name", cell: (e) => nameCell(e.cd, e), val: (e) => norm(coName(e.cd, e)) },
    { k: "t", label: "Ticker", cell: (e) => tkCell(e.cd) },
    { k: "c", label: "Categoria", cell: (e) => h("span.chips", e.c.slice(0, 2).map(catChip)) },
    { k: "s", label: "Assunto", cls: "wrap", cell: (e) => [e.s || DB.manifest.kinds[e.k] || "", " ", flagTags(e.f)] },
    { k: "k", label: "Documento", cell: (e) => (e.u ? extLink(docUrl(e.u), e.k, DB.manifest.kinds[e.k]) : e.k) },
  ], { rows: [], onRow: (e) => co(e.cd) && openCompany(e.cd), label: "Documentos" });
  const apply = async () => {
    if (await needYearsFor(since(), count)) { /* anos anteriores carregados agora */ }
    const r = rows();
    tbl.update(r);
    count.textContent = `${num(r.length)} documentos`;
  };
  box.append(
    h("div.filters",
      subs ? seg(subs.map(([v, t]) => [v, t]), f.sub, (v) => { f.sub = v; apply(); }, "Recorte") : null,
      cats ? select(name + "-cat", [["", "Todas as categorias"], ...cats.map((c) => [c, catLabel(c)])], f.cat, (v) => { f.cat = v; apply(); }, "Categoria") : null,
      seg(PERIODS, f.per, (v) => { f.per = v; apply(); }, "Período"),
      seg([["1", "Todos"], ["2", "Sem rotina"], ["3", "Só alta relevância"]], f.imp, (v) => { f.imp = v; apply(); }, "Relevância"),
      search(name + "-q", f.q, (v) => { f.q = v; apply(); }, "Filtrar por companhia, ticker ou assunto"),
      count),
    tbl);
  apply();
}
async function needYearsFor(sinceIso, count) {
  const first = String(DB.manifest.years[0]);
  const from = sinceIso < first ? first : sinceIso;
  if (!DB.manifest.years.some((y) => String(y) >= from.slice(0, 4) && !DB.events[y])) return false;
  count.textContent = "Carregando anos anteriores...";
  return needYears(from);
}

export function ma(root) {
  root.append(viewHead("Fusões, aquisições e controle", "Fatos relevantes e comunicados sobre compra e venda de empresas e ativos, propostas, rumores respondidos à CVM e mudanças de controle."));
  const has = (e, ...fl) => e.f?.some((x) => fl.includes(x));
  eventsBody(root, {
    name: "ma",
    base: (e) => e.c.some((c) => c === "MNA" || c === "CTRL" || c === "RUMOR"),
    subs: [["", "Tudo"], ["firme", "Assinado ou concluído", (e) => has(e, "vinculante", "conclusao")], ["nv", "Proposta e rumor", (e) => has(e, "nao_vinculante") || e.c.includes("RUMOR")],
      ["ctrl", "Controle", (e) => e.c.includes("CTRL")], ["cade", "Depende do CADE", (e) => has(e, "cade")], ["fim", "Desfeito", (e) => has(e, "rescisao")]],
  });
}

export function evt(root) {
  root.append(viewHead("Todos os documentos", "Fatos relevantes, comunicados, avisos, editais e atas que as companhias abertas enviaram à CVM, classificados por assunto."));
  eventsBody(root, { name: "evt", base: () => true, cats: Object.keys(DB.manifest.cats), defaults: { per: "30", imp: "2" } });
}

export function dist(root) {
  const f = filters("dist", { mode: "cos", grp: "rj", q: "" });
  const box = h("div");
  const draw = () => {
    clear(box);
    if (f.mode === "docs") {
      eventsBody(box, { name: "distdocs", base: (e) => e.c.some((c) => c === "DISTRESS" || c === "DEBT" || c === "RATING" || c === "ACCT"), cats: ["DISTRESS", "DEBT", "RATING", "ACCT"] });
      return;
    }
    const count = h("span.count");
    const lastDoc = (cd) => (DB.evByCd.get(cd) || []).find((e) => e.c.includes("DISTRESS"));
    const all = DB.companies.filter((c) => c.r !== "C").map((c) => ({ c, m: metrics(c.cd), s: DB.sitByCd.get(c.cd) }))
      .filter((x) => ["RJ", "RE", "FAL", "LIQJ", "LIQE"].includes(x.c.e) || x.m?.lev >= 4 || x.m?.f.pl < 0);
    const rows = () => {
      const q = norm(f.q).trim();
      return all.filter((x) => (f.grp === "rj" ? ["RJ", "RE", "FAL", "LIQJ", "LIQE"].includes(x.c.e) : f.grp === "lev" ? x.m?.lev >= 4 : f.grp === "pl" ? x.m?.f.pl < 0 : true)
        && (!q || norm(x.c.n + " " + (x.c.t || []).join(" ")).includes(q)));
    };
    const tbl = table([
      { k: "n", label: "Companhia", cls: "name", cell: (x) => x.c.n, val: (x) => norm(x.c.n) },
      { k: "t", label: "Ticker", cell: (x) => tkCell(x.c.cd) },
      { k: "e", label: "Situação na CVM", cell: (x) => (SIT_EMISSOR[x.c.e] ? pill(SIT_EMISSOR[x.c.e], "off") : "–"), val: (x) => (SIT_EMISSOR[x.c.e] ? x.c.e : null) },
      { k: "ed", label: "Desde", cell: (x) => (SIT_EMISSOR[x.c.e] && x.c.ed ? h("span.mono.dim", date(x.c.ed)) : "–"), val: (x) => (SIT_EMISSOR[x.c.e] ? x.c.ed : null) },
      { k: "lev", label: "Dívida líq./EBITDA", num: true, cell: (x) => mult(x.m?.lev), val: (x) => x.m?.lev },
      { k: "cp", label: "Curto prazo/caixa", num: true, title: "Dívida que vence em 12 meses dividida pelo caixa", cell: (x) => { const v = x.m?.f.cx > 0 ? x.m.f.dcp / x.m.f.cx : null; return v > 99 ? "mais de 99x" : mult(v); }, val: (x) => (x.m?.f.cx > 0 ? x.m.f.dcp / x.m.f.cx : null) },
      { k: "pl", label: "Patrimônio líquido", num: true, cell: (x) => brl(x.m?.f.pl), val: (x) => x.m?.f.pl },
      { k: "sc", label: "Sinais", cell: (x) => (x.s ? meter(x.s.sc) : "–"), val: (x) => x.s?.sc },
      { k: "doc", label: "Último documento de reestruturação", cls: "wrap", cell: (x) => { const e = lastDoc(x.c.cd); return e ? [h("span.mono.dim", date(e.d)), " ", e.s || ""] : "–"; }, val: (x) => lastDoc(x.c.cd)?.d },
    ], { rows: rows(), sort: { k: "sc", dir: -1 }, onRow: (x) => openCompany(x.c.cd), label: "Companhias em dificuldade" });
    const apply = () => { const r = rows(); tbl.update(r); count.textContent = `${num(r.length)} companhias`; };
    box.append(h("div.filters",
      seg([["rj", "Em recuperação ou falência"], ["lev", "Dívida de 4x o EBITDA ou mais"], ["pl", "Patrimônio negativo"], ["", "Todas"]], f.grp, (v) => { f.grp = v; apply(); }, "Grupo"),
      search("dist-q", f.q, (v) => { f.q = v; apply(); }), count), tbl);
    apply();
  };
  root.append(
    viewHead("Crédito e reestruturação", "Companhias em recuperação judicial ou extrajudicial, muito alavancadas ou com patrimônio negativo, e os documentos sobre dívida, waiver, rating e auditoria."),
    h("div.filters", seg([["cos", "Companhias"], ["docs", "Documentos"]], f.mode, (v) => { f.mode = v; draw(); }, "O que mostrar")),
    box);
  draw();
}

// ---------------------------------------------------------------- CADE
export function cade(root) {
  const mf = DB.manifest;
  const f = filters("cade", { st: "open", tc: "", sm: "", listed: false, q: "", per: "365" });
  const count = h("span.count");
  const GROUP = { open: ["NOTIFICADO"], risk: ["COMPLEXO", "IMPUGNADO", "TRIBUNAL", "AVOCADO", "RESTRICOES", "REPROVADO"], ok: ["APROVADO"] };
  const text = (r) => (r._q ||= norm(`${r.p.join(" ")} ${(r.law || []).join(" ")} ${r.ac}`));
  const when = (r) => r.d || r.dd;
  const rows = () => {
    const s = f.per === "all" ? "0000" : ago(+f.per), q = norm(f.q).trim();
    return DB.cade.filter((r) => when(r) >= s && (!f.st || GROUP[f.st].includes(r.st)) && (!f.tc || r.tc === f.tc) && (!f.sm || r.sm === f.sm) && (!f.listed || r.cds?.length) && (!q || text(r).includes(q)));
  };
  const tbl = table([
    { k: "d", label: "Edital", cell: (r) => h("span.mono", date(r.d)), val: (r) => when(r) },
    { k: "p", label: "Partes", cls: "wrap", cell: (r) => [r.p.slice(0, 4).join(" / "), r.p.length > 4 ? ` e outras ${r.p.length - 4}` : "", r.cds?.length ? [" ", r.cds.slice(0, 3).map((cd) => h("span.tk", { style: "color:var(--brass)" }, (co(cd)?.t || [])[0] || "aberta"))] : null] },
    { k: "tc", label: "Operação", cell: (r) => mf.cade_types[r.tc] || "–", val: (r) => r.tc },
    { k: "sn", label: "Setor", cell: (r) => r.sn || "–", val: (r) => r.sn },
    { k: "st", label: "Situação", cell: (r) => pill(mf.cade_status[r.st] || r.st, CADE_PILL[r.st]), val: (r) => r.st },
    { k: "dd", label: "Decisão", cell: (r) => (r.dd ? h("span.mono.dim", date(r.dd)) : "–"), val: (r) => r.dd },
  ], { rows: rows(), sort: { k: "d", dir: -1 }, onRow: (r) => openPanel(cadePanel(r), { t: "cade", id: r.ac }), selected: (r) => S.sel?.t === "cade" && S.sel.id === r.ac, label: "Atos de concentração" });
  const apply = () => { const r = rows(); tbl.update(r); count.textContent = `${num(r.length)} atos`; };

  // atos notificados por mês (24 meses)
  const months = [];
  for (let d = new Date(today().slice(0, 7) + "-01T00:00:00Z"), i = 0; i < 24; i++, d.setUTCMonth(d.getUTCMonth() - 1)) months.unshift(d.toISOString().slice(0, 7));
  const byMonth = new Map(months.map((m) => [m, 0]));
  for (const r of DB.cade) if (r.d && byMonth.has(r.d.slice(0, 7))) byMonth.set(r.d.slice(0, 7), byMonth.get(r.d.slice(0, 7)) + 1);
  const sectors = [...new Set(DB.cade.map((r) => r.sm).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt-BR"));

  root.append(
    viewHead("Atos de concentração no CADE", "Operações notificadas ao CADE desde 2024, lidas dos editais e despachos do Diário Oficial. É o mapa de quem está comprando quem, inclusive entre empresas fechadas."),
    h("div.grid", { style: "margin-bottom:12px" }, h("section.blk.w12", h("header", h("h2", "Atos notificados por mês")), h("div.body",
      columns({ cats: months.map(month), height: 130, label: "Atos de concentração notificados por mês", series: [{ label: "Atos notificados", color: FAM_COLOR.mna, values: months.map((m) => byMonth.get(m)) }] })))),
    h("div.filters",
      seg([["open", "Em análise"], ["risk", "Tribunal ou restrições"], ["ok", "Aprovados"], ["", "Todos"]], f.st, (v) => { f.st = v; apply(); }, "Situação"),
      select("cade-tc", [["", "Qualquer operação"], ...Object.entries(mf.cade_types)], f.tc, (v) => { f.tc = v; apply(); }, "Tipo de operação"),
      select("cade-sm", [["", "Qualquer setor"], ...sectors.map((x) => [x, x])], f.sm, (v) => { f.sm = v; apply(); }, "Setor"),
      seg(PERIODS, f.per, (v) => { f.per = v; apply(); }, "Período"),
      check("cade-listed", "Só com companhia aberta", f.listed, (v) => { f.listed = v; apply(); }),
      search("cade-q", f.q, (v) => { f.q = v; apply(); }, "Filtrar por parte, advogado ou número"),
      count),
    tbl);
  apply();
}
