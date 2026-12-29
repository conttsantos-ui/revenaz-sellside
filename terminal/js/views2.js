// Telas de fluxo e triagem: insiders, recompras, ofertas de ações, triagem, lista pessoal e ajuda.
import {
  DB, S, h, clear, num, pct, mult, money, brl, price, qty, date, dateLong, month, today, ago, norm, SIT_EMISSOR, FAM_COLOR,
  co, coName, marketCap, metrics, priceInfo, capWarn, watch,
} from "./core.js";
import { thesisChip, pill, meter, star, tkCell, mcCell, chg, seg, search, select, viewHead, table, columns, eventLine } from "./widgets.js";
import { filters } from "./shell.js";
import { openCompany } from "./company.js";

const check = (id, label, value, onChange) => h("label", h("input", { type: "checkbox", id, checked: !!value, onchange: (e) => onChange(e.target.checked) }), label);
const sentence = (t) => (t && t === t.toUpperCase() ? t.charAt(0) + t.slice(1).toLowerCase() : t || "");
const nameOf = (cd) => co(cd)?.n || `CVM ${cd}`;
const inGroup = (g, sel) => (sel === "CTRL" ? g === "CTRL" : sel === "ADM" ? g !== "CTRL" && g !== "TES" : g !== "TES");

// ---------------------------------------------------------------- insiders
export function ins(root) {
  const f = filters("ins", { mode: "cos", per: "3", grp: "", side: "", q: "" });
  const months = [...new Set(DB.ins.map((r) => r.m))].sort();
  const box = h("div"), chartBox = h("div.body");
  const drawChart = () => {
    const last = months.slice(-12);
    const tot = (key) => last.map((m) => DB.ins.reduce((a, r) => a + (r.m === m && inGroup(r.g, f.grp) ? r[key] || 0 : 0), 0));
    clear(chartBox).append(columns({
      cats: last.map(month), diverging: true, height: 170, fmt: (v) => money(v, false), label: "Compras e vendas declaradas por mês, em reais",
      series: [{ label: "Compras", color: FAM_COLOR.mna, values: tot("bv") }, { label: "Vendas", color: FAM_COLOR.deal, values: tot("sv") }],
    }));
  };
  const draw = () => {
    clear(box);
    const count = h("span.count");
    if (f.mode === "cos") {
      const since = months.slice(-+f.per)[0];
      const agg = new Map();
      for (const r of DB.ins) {
        if (r.m < since || !inGroup(r.g, f.grp)) continue;
        const a = agg.get(r.cd) || agg.set(r.cd, { cd: r.cd, b: 0, s: 0, n: 0 }).get(r.cd);
        a.b += r.bv || 0; a.s += r.sv || 0; a.n += (r.bn || 0) + (r.sn || 0);
      }
      const all = [...agg.values()].filter((a) => co(a.cd)).map((a) => ({ ...a, net: a.b - a.s, mc: marketCap(a.cd)?.v }));
      const rows = () => {
        const q = norm(f.q).trim();
        return all.filter((a) => (f.side === "C" ? a.net > 0 : f.side === "V" ? a.net < 0 : true) && (!q || norm(nameOf(a.cd) + " " + (co(a.cd).t || []).join(" ")).includes(q)));
      };
      const tbl = table([
        { k: "n", label: "Companhia", cls: "name", cell: (a) => nameOf(a.cd), val: (a) => norm(nameOf(a.cd)) },
        { k: "t", label: "Ticker", cell: (a) => tkCell(a.cd) },
        { k: "b", label: "Compras", num: true, cell: (a) => money(a.b), val: (a) => a.b },
        { k: "s", label: "Vendas", num: true, cell: (a) => money(a.s), val: (a) => a.s },
        { k: "net", label: "Saldo", num: true, cell: (a) => h(`span.${a.net >= 0 ? "up" : "down"}`, (a.net >= 0 ? "+" : "−") + money(Math.abs(a.net), false)), val: (a) => a.net },
        { k: "rel", label: "Saldo/valor de mercado", num: true, title: "Saldo dividido pelo valor de mercado aproximado", cell: (a) => (a.mc ? pct((100 * a.net) / (a.mc * 1e6), 2) : "–"), val: (a) => (a.mc ? a.net / a.mc : null) },
        { k: "cnt", label: "Negócios", num: true, cell: (a) => num(a.n), val: (a) => a.n },
        { k: "w", label: "", cell: (a) => star(a.cd) },
      ], { rows: rows(), sort: { k: "net", dir: -1 }, onRow: (a) => openCompany(a.cd), label: "Saldo de insiders por companhia" });
      const apply = () => { const r = rows(); tbl.update(r); count.textContent = `${num(r.length)} companhias, ${month(since)} a ${month(months[months.length - 1])}`; };
      box.append(h("div.filters",
        seg([["1", "Último mês"], ["3", "3 meses"], ["6", "6 meses"], ["12", "12 meses"]], f.per, (v) => { f.per = v; draw(); }, "Período"),
        seg([["", "Compradores e vendedores"], ["C", "Saldo comprador"], ["V", "Saldo vendedor"]], f.side, (v) => { f.side = v; apply(); }, "Lado"),
        search("ins-q", f.q, (v) => { f.q = v; apply(); }), count), tbl);
      apply();
    } else {
      const rows = () => {
        const q = norm(f.q).trim();
        return DB.trades.filter((t) => inGroup(t.g, f.grp) && (!f.side || t.o === f.side) && (!q || norm(nameOf(t.cd) + " " + (co(t.cd)?.t || []).join(" ")).includes(q)));
      };
      const tbl = table([
        { k: "d", label: "Data", cell: (t) => h("span.mono", date(t.d)), val: (t) => t.d },
        { k: "n", label: "Companhia", cls: "name", cell: (t) => nameOf(t.cd), val: (t) => norm(nameOf(t.cd)) },
        { k: "t", label: "Ticker", cell: (t) => tkCell(t.cd) },
        { k: "g", label: "Quem", cell: (t) => DB.manifest.groups[t.g] || t.g, val: (t) => t.g },
        { k: "o", label: "Operação", cell: (t) => h(`span.${t.o === "C" ? "up" : "down"}`, t.o === "C" ? "Compra" : "Venda"), val: (t) => t.o },
        { k: "a", label: "Classe", cell: (t) => t.a },
        { k: "q", label: "Quantidade", num: true, cell: (t) => qty(t.q), val: (t) => t.q },
        { k: "p", label: "Preço", num: true, cell: (t) => price(t.p), val: (t) => t.p },
        { k: "v", label: "Valor", num: true, cell: (t) => money(t.v), val: (t) => t.v },
      ], { rows: rows(), sort: { k: "v", dir: -1 }, onRow: (t) => co(t.cd) && openCompany(t.cd), label: "Maiores negócios de insiders" });
      const apply = () => { const r = rows(); tbl.update(r); count.textContent = `${num(r.length)} negócios`; };
      box.append(h("div.filters",
        seg([["", "Compras e vendas"], ["C", "Compras"], ["V", "Vendas"]], f.side, (v) => { f.side = v; apply(); }, "Operação"),
        search("ins-q", f.q, (v) => { f.q = v; apply(); }), count), tbl);
      apply();
    }
  };
  root.append(
    viewHead("Insiders", `O que controladores, conselheiros e diretores declararam ter negociado com ações da própria companhia. A CVM publica com um mês de atraso: o dado vai até ${month(months[months.length - 1])}.`),
    h("div.filters",
      seg([["cos", "Saldo por companhia"], ["trades", "Maiores negócios"]], f.mode, (v) => { f.mode = v; f.side = ""; draw(); }, "O que mostrar"),
      seg([["", "Todos"], ["CTRL", "Só controladores"], ["ADM", "Só administradores"]], f.grp, (v) => { f.grp = v; drawChart(); draw(); }, "Quem negociou")),
    h("div.grid", { style: "margin-bottom:12px" }, h("section.blk.w12", h("header", h("h2", "Mercado todo, por mês")), chartBox)),
    box);
  drawChart();
  draw();
}

// ---------------------------------------------------------------- recompras
export function rec(root) {
  const f = filters("rec", { st: "A", min: "0", q: "" });
  const count = h("span.count");
  const from = ago(365).slice(0, 7);
  const tes = new Map();
  for (const r of DB.ins) if (r.g === "TES" && r.m >= from) tes.set(r.cd, (tes.get(r.cd) || 0) + (r.bv || 0));
  const rows = () => {
    const q = norm(f.q).trim();
    return DB.bb.filter((b) => co(b.cd) && (!f.st || b.st === f.st) && (b.pct || 0) >= +f.min && (!q || norm(nameOf(b.cd) + " " + (co(b.cd).t || []).join(" ")).includes(q)));
  };
  const tbl = table([
    { k: "n", label: "Companhia", cls: "name", cell: (b) => nameOf(b.cd), val: (b) => norm(nameOf(b.cd)) },
    { k: "t", label: "Ticker", cell: (b) => tkCell(b.cd) },
    { k: "st", label: "Situação", cell: (b) => pill(b.st === "A" ? "Em andamento" : "Encerrado", b.st === "A" ? "live" : "done") },
    { k: "ini", label: "Início", cell: (b) => h("span.mono", date(b.ini)), val: (b) => b.ini },
    { k: "fim", label: "Fim", cell: (b) => h("span.mono.dim", date(b.fim)), val: (b) => b.fim },
    { k: "q", label: "Ações autorizadas", num: true, cell: (b) => qty(b.q), val: (b) => b.q },
    { k: "pct", label: "% em circulação", num: true, title: "Quantidade autorizada sobre as ações em circulação", cell: (b) => pct(b.pct), val: (b) => b.pct },
    { k: "tes", label: "Tesouraria comprou, 12 meses", num: true, cell: (b) => money(tes.get(b.cd)), val: (b) => tes.get(b.cd) },
    { k: "fin", label: "Finalidade", cls: "wrap", cell: (b) => sentence(b.fin) },
  ], { rows: rows(), sort: { k: "ini", dir: -1 }, onRow: (b) => openCompany(b.cd), label: "Programas de recompra" });
  const apply = () => { const r = rows(); tbl.update(r); count.textContent = `${num(r.length)} programas`; };
  root.append(
    viewHead("Recompra de ações", "Programas aprovados pelos conselhos e informados à CVM. A coluna da tesouraria mostra quanto a companhia de fato comprou, pelo que declarou mês a mês."),
    h("div.filters",
      seg([["A", "Em andamento"], ["E", "Encerrados"], ["", "Todos"]], f.st, (v) => { f.st = v; apply(); }, "Situação"),
      seg([["0", "Qualquer tamanho"], ["5", "5% ou mais"], ["10", "10% ou mais"]], f.min, (v) => { f.min = v; apply(); }, "Tamanho sobre as ações em circulação"),
      search("rec-q", f.q, (v) => { f.q = v; apply(); }), count),
    tbl);
  apply();
}

// ---------------------------------------------------------------- ofertas de ações
export function ecm(root) {
  const ST = { ENC: ["Encerrada", "done"], REG: ["Registrada", "live"], BOOK: ["Em andamento", "live"], CAD: ["Caducou", "off"], REV: ["Revogada", "off"], EXP: ["Expirada", "off"], SUSP: ["Suspensa", "wait"] };
  const TP = { P: "Primária", S: "Secundária", M: "Primária e secundária" };
  const tbl = table([
    { k: "d", label: "Data", cell: (o) => h("span.mono", date(o.d)), val: (o) => o.d },
    { k: "n", label: "Companhia", cls: "name", cell: (o) => co(o.cd)?.n || o.n, val: (o) => norm(co(o.cd)?.n || o.n) },
    { k: "t", label: "Ticker", cell: (o) => tkCell(o.cd) },
    { k: "tp", label: "Tipo", cell: (o) => [TP[o.tp] || "–", o.ipo ? [" ", h("span.tag", "IPO")] : null] },
    { k: "v", label: "Volume", num: true, cell: (o) => money(o.v), val: (o) => o.v },
    { k: "px", label: "Preço", num: true, cell: (o) => price(o.px), val: (o) => o.px },
    { k: "lead", label: "Coordenador líder", cell: (o) => o.lead || "–", val: (o) => o.lead },
    { k: "st", label: "Situação", cell: (o) => (ST[o.st] ? pill(...ST[o.st]) : "–") },
    { k: "pub", label: "Público", cell: (o) => o.pub || "–" },
    { k: "uso", label: "Destino dos recursos", cls: "wrap", cell: (o) => sentence(o.uso) || "–" },
  ], { rows: DB.offers, sort: { k: "d", dir: -1 }, onRow: (o) => co(o.cd) && openCompany(o.cd), label: "Ofertas de ações" });
  root.append(
    viewHead("Ofertas de ações", "Ofertas públicas de distribuição de ações registradas na CVM pelo rito da Resolução 160. Uma oferta grande muda o preço de referência, dilui quem não acompanha e costuma vir com período de restrição de venda."),
    h("div.filters", h("span.count", `${num(DB.offers.length)} ofertas`)),
    tbl);
}

// ---------------------------------------------------------------- triagem
export function scr(root) {
  const f = filters("scr", { pre: "", sec: "", listed: true, q: "" });
  const count = h("span.count");
  const all = DB.fund.filter((x) => co(x.cd) && co(x.cd).r !== "C").map((x) => ({ cd: x.cd, c: co(x.cd), m: metrics(x.cd), o: DB.ownByCd.get(x.cd), s: DB.sitByCd.get(x.cd), p: priceInfo(x.cd) }));
  const sectors = [...new Set(all.map((x) => x.c.s).filter(Boolean))].sort((a, b) => a.localeCompare(b, "pt-BR"));
  const PRE = {
    lev: (x) => x.m.lev >= 4, cash: (x) => !x.m.f.fin && x.m.f.dl < 0, disp: (x) => x.o && !x.o.ctl, ff: (x) => x.o?.ff != null && x.o.ff < 25,
    barata: (x) => x.m.evEbitda != null && x.m.evEbitda < 5, pvp: (x) => x.m.pvp != null && x.m.pvp < 1,
    caiu: (x) => x.p?.m12 != null && x.p.m12 <= -40,
  };
  const old = (x, text) => (capWarn(x.m.mc) && text !== "–" ? h("span.faint", { title: "Atenção: " + capWarn(x.m.mc) }, text, "*") : text);
  const rows = () => {
    const q = norm(f.q).trim();
    return all.filter((x) => (!f.listed || x.c.t) && (!f.sec || x.c.s === f.sec) && (!f.pre || PRE[f.pre](x)) && (!q || norm(x.c.n + " " + (x.c.t || []).join(" ")).includes(q)));
  };
  const tbl = table([
    { k: "n", label: "Companhia", cls: "name", cell: (x) => [x.c.n, SIT_EMISSOR[x.c.e] && x.c.e !== "PRE" ? [" ", h("span.tag", x.c.e)] : null], val: (x) => norm(x.c.n) },
    { k: "t", label: "Ticker", cell: (x) => tkCell(x.cd) },
    { k: "sec", label: "Setor", cell: (x) => x.c.s || "–", val: (x) => x.c.s },
    { k: "rec", label: "Receita", num: true, title: "Receita líquida dos últimos 12 meses", cell: (x) => brl(x.m.f.rec), val: (x) => x.m.f.rec },
    { k: "ebitda", label: "EBITDA", num: true, title: "EBITDA dos últimos 12 meses", cell: (x) => brl(x.m.f.ebitda), val: (x) => x.m.f.ebitda },
    { k: "mg", label: "Margem", num: true, cell: (x) => pct(x.m.margin), val: (x) => x.m.margin },
    { k: "lev", label: "Dív. líq./EBITDA", num: true, cell: (x) => mult(x.m.lev), val: (x) => x.m.lev },
    { k: "mc", label: "Valor de mercado", num: true, title: "Aproximado: ações emitidas vezes o último preço conhecido. Com asterisco, o preço tem mais de 4 meses ou houve grupamento, desdobramento ou bonificação recente", cell: (x) => mcCell(x.cd), val: (x) => x.m.mc?.v },
    { k: "m1", label: "Em 1 mês", num: true, title: "Variação do preço da ação em um mês, sem ajuste por proventos", cell: (x) => chg(x.p?.m1), val: (x) => x.p?.m1 },
    { k: "m12", label: "Em 12 meses", num: true, title: "Variação do preço da ação em 12 meses, sem ajuste por proventos; fica em branco quando houve grupamento ou desdobramento", cell: (x) => chg(x.p?.m12), val: (x) => x.p?.m12 },
    { k: "ev", label: "EV/EBITDA", num: true, cell: (x) => old(x, mult(x.m.evEbitda)), val: (x) => x.m.evEbitda },
    { k: "pvp", label: "P/VP", num: true, cell: (x) => old(x, mult(x.m.pvp, 2)), val: (x) => x.m.pvp },
    { k: "ff", label: "Em circulação", num: true, title: "Ações em circulação sobre o total", cell: (x) => pct(x.o?.ff), val: (x) => x.o?.ff },
    { k: "ctl", label: "Controlador", num: true, title: "Participação total dos controladores", cell: (x) => (x.o ? (x.o.ctl ? pct(x.o.ctl) : "sem") : "–"), val: (x) => x.o?.ctl },
    { k: "sc", label: "Sinais", cell: (x) => (x.s ? meter(x.s.sc) : "–"), val: (x) => x.s?.sc },
  ], { rows: rows(), sort: { k: "mc", dir: -1 }, onRow: (x) => openCompany(x.cd), label: "Triagem de companhias" });
  const apply = () => { const r = rows(); tbl.update(r); count.textContent = `${num(r.length)} companhias`; };
  root.append(
    viewHead("Triagem", `Números das demonstrações entregues à CVM (12 meses até ${date(DB.manifest.asof.fundamentals)}) e estrutura acionária do formulário de referência. Clique no título de uma coluna para ordenar. Valores com asterisco pedem conferência: o preço é antigo ou o número de ações mudou há pouco.`),
    h("div.filters",
      seg([["", "Todas"], ["lev", "Dívida de 4x ou mais"], ["cash", "Caixa líquido"], ["barata", "EV/EBITDA abaixo de 5x"], ["pvp", "Abaixo do patrimônio"], ["caiu", "Caiu 40% ou mais em 12 meses"], ["disp", "Sem controlador"], ["ff", "Menos de 25% em circulação"]], f.pre, (v) => { f.pre = v; apply(); }, "Recorte"),
      select("scr-sec", [["", "Qualquer setor"], ...sectors.map((x) => [x, x])], f.sec, (v) => { f.sec = v; apply(); }, "Setor"),
      check("scr-listed", "Só com ação negociada", f.listed, (v) => { f.listed = v; apply(); }),
      search("scr-q", f.q, (v) => { f.q = v; apply(); }), count),
    tbl);
  apply();
}

// ---------------------------------------------------------------- minha lista
export function lista(root) {
  root.append(viewHead("Minha lista", "As companhias que você marcou com a estrela. A lista fica guardada só neste navegador."));
  const box = h("div");
  root.append(box);
  const draw = () => {
    clear(box);
    const cds = watch.list().filter((cd) => co(cd));
    if (!cds.length) {
      box.append(h("div.empty", "Sua lista está vazia. Marque a estrela ao lado de uma companhia em Situações, Triagem ou na ficha para acompanhá-la aqui."),
        h("p", h("a.btn.primary", { href: "#sit", style: "display:inline-flex;align-items:center;text-decoration:none" }, "Ver situações especiais")));
      return;
    }
    const last = (cd) => (DB.evByCd.get(cd) || [])[0];
    const tbl = table([
      { k: "sc", label: "Sinais", cell: (cd) => (DB.sitByCd.get(cd) ? meter(DB.sitByCd.get(cd).sc) : "–"), val: (cd) => DB.sitByCd.get(cd)?.sc },
      { k: "n", label: "Companhia", cls: "name", cell: (cd) => nameOf(cd), val: (cd) => norm(nameOf(cd)) },
      { k: "t", label: "Ticker", cell: (cd) => tkCell(cd) },
      { k: "tg", label: "Teses", cell: (cd) => h("span.chips", (DB.sitByCd.get(cd)?.tg || []).slice(0, 4).map(thesisChip)) },
      { k: "mc", label: "Valor de mercado", num: true, cell: (cd) => mcCell(cd), val: (cd) => marketCap(cd)?.v },
      { k: "doc", label: "Último documento", cls: "wrap", cell: (cd) => { const e = last(cd); return e ? [h("span.mono.dim", date(e.d)), " ", e.s || ""] : "–"; }, val: (cd) => last(cd)?.d },
      { k: "x", label: "", cell: (cd) => h("button.btn.ghost", { type: "button", onclick: (e) => { e.stopPropagation(); watch.toggle(cd); draw(); } }, "Tirar da lista") },
    ], { rows: cds, sort: { k: "sc", dir: -1 }, onRow: (cd) => openCompany(cd), label: "Minha lista" });
    const set = new Set(cds);
    const feed = DB.evAll.filter((e) => set.has(e.cd) && e.i >= 2).slice(0, 30);
    box.append(tbl, h("h2", "Documentos recentes das companhias da lista"),
      feed.length ? h("ul.timeline", feed.map((e) => eventLine(e, { withCo: true }))) : h("div.empty", "Nenhum documento relevante neste ano."));
  };
  draw();
}

// ---------------------------------------------------------------- ajuda
export function ajuda(root, FN) {
  const mf = DB.manifest, a = mf.asof;
  const src = [
    ["Fatos relevantes, comunicados, editais e atas", "CVM, dados abertos (documentos eventuais das companhias)", dateLong(a.events)],
    ["Cadastro, tickers e segmento de listagem", "CVM, cadastro e formulário cadastral", dateLong(mf.today)],
    ["Demonstrações financeiras", "CVM, DFP e ITR", `trimestre de ${dateLong(a.fundamentals)}`],
    ["Acionistas e ações em circulação", "CVM, formulário de referência", String(a.ownership)],
    ["Negócios de administradores e controladores", "CVM, valores mobiliários negociados e detidos", month(a.insiders)],
    ["Programas de recompra e ofertas de ações", "CVM, dados abertos", dateLong(mf.today)],
    ["Atos de concentração", "CADE, editais e despachos no Diário Oficial da União", dateLong(a.cade)],
    ["Selic, CDI, IPCA e câmbio", "Banco Central, via BrasilAPI", dateLong(a.ptax)],
    ["Preços", a.quotes ? "B3, arquivo de cotações históricas (fechamento diário)" : "Fechamento do último pregão de cada mês, calculado das carteiras de fundos publicadas pela CVM; onde nenhum fundo carrega o papel, o último negócio declarado por insiders", a.quotes ? dateLong(a.quotes) : a.px ? dateLong(a.px) : month(a.insiders)],
  ];
  root.append(
    viewHead("Ajuda, fontes e limites"),
    h("div.prose",
      h("h2", "Como usar"),
      h("ul",
        h("li", "Digite na linha de comando o ticker ou o nome de uma companhia para abrir a ficha, ou o código de uma tela (por exemplo ", h("kbd", "OPA"), ")."),
        h("li", h("kbd", "/"), " leva o cursor à linha de comando. ", h("kbd", "Esc"), " fecha o painel lateral. Nas tabelas, ", h("kbd", "↑"), " e ", h("kbd", "↓"), " andam pelas linhas e ", h("kbd", "Enter"), " abre a ficha."),
        h("li", "Clique no título de uma coluna para ordenar. A estrela guarda a companhia em Minha lista."),
        h("li", "Os botões com o rótulo CVM ou Diário Oficial abrem o documento original em outra aba."),
        h("li", "Na coluna Documento das tabelas, a sigla diz o tipo: ", Object.entries(mf.kinds).map(([k, v], i) => [i ? "; " : "", h("span.mono", k), " " + v]), ".")),
      h("h2", "Telas")),
    h("div.tbl-wrap", { style: "max-width:76ch" }, h("table.tbl", h("tbody", FN.map(([hash, key, label, desc]) => h("tr", h("td", h("a.mono", { href: "#" + hash }, key)), h("td", label), h("td.wrap", desc)))))),
    h("div.prose",
      h("h2", "De onde vêm os dados")),
    h("div.tbl-wrap", { style: "max-width:96ch" }, h("table.tbl", h("thead", h("tr", h("th", "Dado"), h("th", "Fonte"), h("th", "Atualizado até"))), h("tbody", src.map((r) => h("tr", r.map((x) => h("td.wrap", x))))))),
    h("div.prose",
      h("h2", "Limites que você precisa conhecer"),
      h("ul",
        h("li", "Tudo aqui vem de documentos públicos lidos por programa. Classificação de assunto, casos de OPA e ligação de nomes do CADE com companhias abertas são automáticos e erram. Abra o documento antes de decidir."),
        h("li", "O número de sinais mede quanto se publicou de relevante sobre a companhia nos últimos meses, com peso maior para o que é recente. Não mede se a ação está barata nem se a tese vai dar certo."),
        h("li", "Preço e data de leilão das OPAs dependem da leitura do edital. O servidor de documentos da CVM limita os downloads, então parte dos editais ainda não foi lida: nesses casos o campo fica vazio."),
        h("li", a.quotes
          ? "Os preços são fechamentos da B3 sem ajuste por proventos, desdobramentos ou grupamentos."
          : "O site da B3 recusa downloads automáticos, então o preço não é o de hoje: é o fechamento do último mês publicado nas carteiras de fundos, sem ajuste por proventos, desdobramentos ou grupamentos. Trate valor de mercado, múltiplos e diferenças de preço como aproximação e informe o preço atual nas calculadoras. Para ter cotações diárias, salve o arquivo de cotações históricas da B3 na pasta indicada no README e rode o pipeline."),
        h("li", "A CVM divulga os negócios de insiders com cerca de um mês de atraso. O CADE aparece quando o edital sai no Diário Oficial, dias depois da notificação."),
        h("li", "Não há notícias, relatórios de corretoras, dívida corporativa em mercado secundário nem dados de empresas fechadas além do que o CADE publica.")),
      h("h2", "Aviso"),
      h("p", "Este terminal é uma ferramenta de pesquisa. Não é recomendação de investimento, oferta de valores mobiliários nem parecer jurídico. Situações especiais concentram risco: ofertas caem, prazos escorregam e reestruturações diluem acionistas.")));
}
