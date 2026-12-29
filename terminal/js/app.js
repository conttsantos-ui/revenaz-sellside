// Arranque, rotas, linha de comando e rodapé.
import { DB, S, h, add, clear, loadAll, findCompanies, norm, num, date, month, go } from "./core.js";
import { ui, openPanel, closePanel } from "./shell.js";
import { home, sit, opa, ma, evt, dist, cade } from "./views.js";
import { ins, rec, ecm, scr, lista, ajuda } from "./views2.js";
import { calc, play } from "./tools.js";
import { companyPage, PANELS } from "./company.js";

// [rota, código, nome, o que mostra]
const FN = [
  ["home", "MESA", "Painel do dia", "Onde há mais sinais, ofertas em aberto, documentos da semana, CADE e insiders."],
  ["sit", "SIT", "Situações", "Companhias ordenadas pela intensidade dos sinais, com as teses detectadas."],
  ["opa", "OPA", "Ofertas públicas", "Casos de OPA com situação, preço, leilão e linha do tempo."],
  ["ma", "MA", "Fusões e aquisições", "Compras, vendas, propostas, rumores e mudanças de controle."],
  ["cade", "CADE", "Concentrações", "Atos de concentração notificados ao CADE, inclusive entre empresas fechadas."],
  ["dist", "DIST", "Crédito", "Recuperações, alavancagem alta e documentos de dívida."],
  ["ins", "INS", "Insiders", "Negócios de controladores e administradores com ações da própria companhia."],
  ["rec", "REC", "Recompras", "Programas de recompra e o que a tesouraria comprou."],
  ["ecm", "ECM", "Ofertas de ações", "Ofertas de distribuição de ações registradas na CVM."],
  ["scr", "TRI", "Triagem", "Filtro por números das demonstrações e estrutura acionária."],
  ["evt", "DOC", "Documentos", "Tudo o que as companhias enviaram à CVM, por categoria."],
  ["calc", "CALC", "Calculadoras", "Retorno de OPA, tag along, subscrição e recesso."],
  ["play", "ROT", "Roteiros", "Como cada situação dá dinheiro, o que dá errado e qual é a regra."],
  ["lista", "LISTA", "Minha lista", "As companhias que você marcou com a estrela."],
  ["ajuda", "AJUDA", "Ajuda", "Comandos, fontes dos dados e limites."],
];
const ROUTES = { home, sit, opa, ma, cade, dist, ins, rec, ecm, scr, evt, calc, play, lista, ajuda };

// ---------------------------------------------------------------- rotas
let first = true;
function route() {
  const name = location.hash.slice(1) || "home";
  const keep = first && S.sel; // painel aberto antes de uma nova versão da página
  if (!first) closePanel();
  clear(ui.view);
  ui.view.scrollTop = 0;
  try {
    if (name.startsWith("co-")) companyPage(ui.view, +name.slice(3));
    else (ROUTES[name] || home)(ui.view, FN);
  } catch (e) {
    console.error(e);
    ui.view.append(h("div.boot", h("b", "Esta tela falhou ao montar. "), "Recarregue a página; se continuar, os dados podem estar incompletos."));
  }
  for (const a of document.querySelectorAll("#fn a")) {
    if (a.hash === "#" + (ROUTES[name] ? name : name.startsWith("co-") ? "" : "home")) a.setAttribute("aria-current", "page");
    else a.removeAttribute("aria-current");
  }
  document.querySelector('#fn a[aria-current="page"]')?.scrollIntoView({ block: "nearest", inline: "nearest" });
  if (keep) {
    const node = PANELS[keep.t]?.(keep.id);
    if (node) openPanel(node, keep);
    else S.sel = null;
  }
  first = false;
}

// ---------------------------------------------------------------- linha de comando
function commandLine() {
  const input = document.getElementById("cmd"), list = document.getElementById("cmd-list");
  let items = [], sel = 0;
  const close = () => { list.hidden = true; input.setAttribute("aria-expanded", "false"); input.removeAttribute("aria-activedescendant"); };
  const pick = (it) => { if (!it) return; input.value = ""; close(); input.blur(); go(it.hash); };
  const draw = () => {
    clear(list);
    items.forEach((it, i) => list.append(h("li", { id: "cmd-opt-" + i, role: "option", "aria-selected": String(i === sel), onmousedown: (e) => { e.preventDefault(); pick(it); } },
      h("span.key", it.key), h("span.grow", it.label), h("span.dim", it.hint || ""))));
    list.hidden = !items.length;
    input.setAttribute("aria-expanded", String(items.length > 0));
    if (items.length) input.setAttribute("aria-activedescendant", "cmd-opt-" + sel);
  };
  const suggest = () => {
    const q = norm(input.value).trim();
    sel = 0;
    if (!q) { items = []; return draw(); }
    const fns = FN.filter(([, key, label]) => norm(key).startsWith(q) || norm(label).includes(q)).map(([hash, key, label]) => ({ hash, key, label, hint: "tela" }));
    const cos = findCompanies(q, 8).map((c) => ({ hash: "co-" + c.cd, key: (c.t || [])[0] || "–", label: c.n, hint: DB.sitByCd.get(c.cd) ? `sinais ${DB.sitByCd.get(c.cd).sc}` : c.s || "" }));
    const exact = cos.length && (cos[0].key || "").toLowerCase() === q;
    items = exact ? [...cos, ...fns] : [...fns, ...cos];
    draw();
  };
  input.addEventListener("input", suggest);
  input.addEventListener("focus", suggest);
  input.addEventListener("blur", close);
  input.addEventListener("keydown", (e) => {
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      if (!items.length) return;
      e.preventDefault();
      sel = (sel + (e.key === "ArrowDown" ? 1 : items.length - 1)) % items.length;
      draw();
      list.children[sel]?.scrollIntoView({ block: "nearest" });
    } else if (e.key === "Enter") {
      e.preventDefault();
      pick(items[sel]);
    } else if (e.key === "Escape") {
      input.value = "";
      close();
      input.blur();
    }
  });
  addEventListener("keydown", (e) => {
    const typing = /^(INPUT|TEXTAREA|SELECT)$/.test(document.activeElement?.tagName || "");
    if (e.key === "/" && !typing && !e.ctrlKey && !e.metaKey) { e.preventDefault(); input.focus(); }
    else if (e.key === "Escape" && !typing) closePanel();
  });
}

function chrome() {
  const mf = DB.manifest, tx = mf.macro?.taxas || {}, fx = mf.macro?.cambio || {};
  add(clear(document.getElementById("fn")), FN.map(([hash, key, label, desc]) => h("a", { href: "#" + hash, title: desc }, h("b", key), label)));
  document.getElementById("asof").textContent = `Documentos até ${date(mf.asof.events)}`;
  const kv = (label, value) => h("span", label, h("b", value));
  add(clear(document.getElementById("status")), [
    tx.SELIC != null ? kv("Selic", num(tx.SELIC, 2) + "%") : null,
    tx.CDI != null ? kv("CDI", num(tx.CDI, 2) + "%") : null,
    tx.IPCA != null ? kv("IPCA 12 meses", num(tx.IPCA, 2) + "%") : null,
    fx.USD ? kv("Dólar Ptax", "R$ " + num(fx.USD.v, 4)) : null,
    fx.EUR ? kv("Euro Ptax", "R$ " + num(fx.EUR.v, 4)) : null,
    h("span.sp", `CVM até ${date(mf.asof.events)}`), h("span", `CADE até ${date(mf.asof.cade)}`), h("span", `insiders até ${month(mf.asof.insiders)}`),
    h("a", { href: "#ajuda" }, "Fontes e limites")]);
}

// ---------------------------------------------------------------- arranque
async function start(saved) {
  if (saved && typeof saved === "object") Object.assign(S, saved);
  S.f ||= {}; S.calc ||= {}; S.ask ||= { q: "" };
  window.claude?.hot?.snapshot?.(() => S); // o estado volta depois de uma nova versão da página
  Object.assign(ui, { view: document.getElementById("view"), panel: document.getElementById("panel"), work: document.getElementById("work") });
  try {
    await loadAll();
  } catch (e) {
    console.error(e);
    clear(ui.view).append(h("div.boot", h("b", "Não foi possível carregar os dados. "), "Verifique a conexão e recarregue a página."));
    return;
  }
  chrome();
  commandLine();
  addEventListener("hashchange", route);
  route();
}
const hot = window.claude?.hot;
if (hot?.ready) hot.ready(start);
else start(hot?.data ?? {});
