// "Perguntar ao Claude": resumo de uma companhia a partir dos dados que a página já tem.
// Só aparece para quem pode usar o recurso; a primeira pergunta pede consentimento.
import { DB, S, h, add, clear, co, coName, metrics, priceInfo, date, brl, mult, pct, price, qty, signed, OPA_TIPO, SIT_EMISSOR, SRC_LONG, thesisLabel, catLabel } from "./core.js";

let cap;
const capability = () => (cap ||= window.claude?.use ? window.claude.use("sample").catch(() => null) : Promise.resolve(null));

const DEFAULT_Q = "O que está acontecendo com esta companhia e o que devo conferir nos documentos antes de montar uma posição?";

/** Dossiê em texto simples: só dados públicos que já estão na página. */
function dossier(cd) {
  const c = co(cd), L = [];
  L.push(`Companhia: ${coName(cd)}${c.t ? ` (${c.t.join(", ")})` : ""}. Setor: ${c.s || "n/d"}. Segmento de listagem: ${c.seg || "n/d"}. Controle: ${c.c || "n/d"}.`);
  if (SIT_EMISSOR[c.e]) L.push(`Situação no cadastro da CVM: ${SIT_EMISSOR[c.e]}${c.ed ? " desde " + date(c.ed) : ""}.`);
  const m = metrics(cd);
  if (m) {
    const f = m.f;
    L.push(`Demonstrações até ${date(f.yd)} (12 meses): receita ${brl(f.rec)}, EBITDA ${brl(f.ebitda)}, lucro líquido ${brl(f.ll)}, dívida líquida ${brl(f.dl)}${m.lev != null ? ` (${mult(m.lev)} o EBITDA)` : ""}, caixa ${brl(f.cx)}, dívida de curto prazo ${brl(f.dcp)}, patrimônio líquido ${brl(f.pl)}.`);
    if (m.mc) L.push(`Valor de mercado aproximado: ${brl(m.mc.v)} (preço de ${date(m.mc.d)}, fonte: ${SRC_LONG[m.mc.src]}).`);
    const pi = priceInfo(cd);
    if (pi) L.push(`Preço de ${pi.t || "ação " + pi.a}: ${price(pi.p)} em ${date(pi.d)} (${SRC_LONG[pi.src]})${pi.m1 != null ? `; variação em 1 mês ${signed(pi.m1)}` : ""}${pi.m12 != null ? `; em 12 meses ${signed(pi.m12)}` : ""}. Preços sem ajuste por proventos.`);
  }
  const o = DB.ownByCd.get(cd);
  if (o) L.push(`Acionistas relevantes: ${o.h.slice(0, 6).map((x) => `${x.n} ${pct(x.t, 1)}${x.c ? " (controlador)" : ""}`).join("; ") || "nenhum identificado"}. Ações em circulação: ${pct(o.ff, 1)}.`);
  for (const x of DB.opaByCd.get(cd) || []) {
    L.push(`Oferta pública (${(x.tipo || []).map((t) => OPA_TIPO[t]).join(", ") || "tipo não identificado"}): situação "${DB.manifest.opa_status[x.st]}"; ofertante ${x.of || "n/d"}; preço ${x.px ? price(x.px) : "não lido"}; ${x.ratio ? "relação de troca " + JSON.stringify(x.ratio) + "; " : ""}${x.ctl ? `controle vendido a ${price(x.ctl.p)} em ${date(x.ctl.d)} (${qty(x.ctl.q)} ações); ` : ""}leilão ${x.dl ? date(x.dl) : "sem data"}. ${x.nota || ""}`);
  }
  const st = DB.sitByCd.get(cd);
  if (st) L.push("Sinais detectados: " + st.sg.map((g) => `[${thesisLabel(g.t)}, ${date(g.d)}] ${g.x}`).join(" | "));
  const bb = (DB.bbByCd.get(cd) || []).filter((b) => b.st === "A");
  if (bb.length) L.push("Recompra em andamento: " + bb.map((b) => `até ${qty(b.q)} ações (${pct(b.pct)} das ações em circulação), ${date(b.ini)} a ${date(b.fim)}`).join("; ") + ".");
  const ca = DB.cadeByCd.get(cd) || [];
  if (ca.length) L.push("Atos de concentração no CADE: " + ca.slice(0, 5).map((r) => `${date(r.d || r.dd)} ${r.p.slice(0, 3).join(" / ")} (${DB.manifest.cade_status[r.st]})`).join("; ") + ".");
  const ev = (DB.evByCd.get(cd) || []).filter((e) => e.i >= 2).slice(0, 30);
  if (ev.length) L.push("Documentos relevantes na CVM, do mais recente ao mais antigo:\n" + ev.map((e) => `- ${date(e.d)} [${e.c.map(catLabel).join(", ")}] ${e.s || DB.manifest.kinds[e.k] || ""}`).join("\n"));
  return L.join("\n");
}

function prompt(cd, question, web) {
  return [
    "Você é analista de situações especiais em ações brasileiras (OPAs, fusões e aquisições, reestruturações, eventos societários).",
    "Responda à pergunta usando os dados abaixo, que vêm de documentos públicos da CVM, do CADE e das demonstrações financeiras.",
    "Diga o que os dados mostram, o que ainda precisa ser conferido nos documentos originais e quais são os principais riscos.",
    "Não recomende compra nem venda. Não invente números: se um dado não estiver abaixo, diga que falta.",
    web ? "Você pode buscar notícias recentes na web para completar o quadro; separe o que veio da busca do que veio dos dados." : "",
    "Responda em português do Brasil, em texto simples, sem markdown, em até 250 palavras.",
    "",
    "Pergunta: " + question,
    "",
    `Dados (documentos até ${date(DB.manifest.asof.events)}):`,
    dossier(cd),
  ].filter((x) => x !== "").join("\n");
}

export function askBlock(cd) {
  const ask = (S.ask ||= { q: "" });
  const q = h("textarea", { id: "ask-q", "aria-label": "Pergunta para o Claude", oninput: (e) => { ask.q = e.target.value; } });
  q.value = ask.q || DEFAULT_Q;
  const web = h("input", { type: "checkbox", id: "ask-web" });
  const webRow = h("label", { hidden: true, style: "display:inline-flex;gap:6px;align-items:center;color:var(--ink-2)" }, web, "Buscar notícias na web");
  const btn = h("button.btn.primary", { type: "button" }, "Perguntar");
  const answer = h("div.answer", { "aria-live": "polite" });
  const sources = h("p.dim", { hidden: true, style: "font-size:var(--fs-s);margin-top:6px" });
  const box = h("section.blk.w12.ask", { hidden: true },
    h("header", h("h2", "Perguntar ao Claude sobre esta companhia")),
    h("div.body", q, h("div", { style: "display:flex;gap:12px;align-items:center;flex-wrap:wrap;margin-top:6px" }, btn, webRow,
      h("span.faint", { style: "font-size:var(--fs-xs)" }, "A resposta usa os dados desta ficha. É apoio à leitura, não recomendação de investimento.")), answer, sources));

  capability().then(async (sample) => {
    if (!sample) return;
    box.hidden = false;
    const lim = await Promise.resolve(sample.limits?.()).catch(() => null);
    if (lim?.webSearch) webRow.hidden = false;
    let ctrl;
    btn.addEventListener("click", async () => {
      ctrl?.abort();
      ctrl = new AbortController();
      btn.disabled = true;
      sources.hidden = true;
      answer.textContent = "Lendo a ficha...";
      const useWeb = !webRow.hidden && web.checked;
      try {
        const res = await sample(prompt(cd, q.value.trim() || DEFAULT_Q, useWeb), {
          onText: ({ text }) => { answer.textContent = text; },
          signal: ctrl.signal,
          ...(useWeb ? { webSearch: true } : {}),
        });
        answer.textContent = res.text + (res.truncated ? "\n\n(A resposta foi cortada.)" : "");
        const links = (res.sources || []).filter((s) => /^https?:\/\//.test(s.url));
        if (links.length) {
          add(clear(sources), ["Fontes da busca: ", links.map((s, i) => [i ? ", " : "", h("a", { href: s.url, target: "_blank", rel: "noopener" }, s.title || s.url)])]);
          sources.hidden = false;
        }
      } catch (e) {
        if (e?.name === "AbortError") return;
        if (e?.code === "not_granted") box.hidden = true;
        else answer.textContent = e?.code === "rate_limited" ? "O limite de uso foi atingido. Tente de novo mais tarde." : "Não foi possível obter a resposta agora.";
      } finally {
        btn.disabled = false;
      }
    });
  });
  return box;
}
