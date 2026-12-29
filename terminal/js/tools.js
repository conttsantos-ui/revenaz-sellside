// Calculadoras de retorno e roteiros de estratégia.
import { DB, S, h, clear, num, pct, price, date, today, addDays } from "./core.js";
import { seg, viewHead } from "./widgets.js";

// ---------------------------------------------------------------- contas
const n = (v) => (v === "" || v == null ? NaN : +String(v).replace(",", "."));
/** Dias úteis depois de `a` até `b`, inclusive (fins de semana e feriados nacionais fora). */
export function du(a, b) {
  if (!a || !b || b <= a) return 0;
  const hol = new Set(DB.manifest.macro?.feriados || []);
  let k = 0;
  for (let d = addDays(a, 1), i = 0; d <= b && i < 2600; d = addDays(d, 1), i++) {
    const w = new Date(d + "T00:00:00Z").getUTCDay();
    if (w !== 0 && w !== 6 && !hol.has(d)) k++;
  }
  return k;
}
const ann = (r, days) => (1 + r) ** (252 / days) - 1;
const acc = (rate, days) => (1 + rate) ** (days / 252) - 1;
const sp = (v) => (isFinite(v) ? (v >= 0 ? "+" : "") + pct(100 * v, 2) : "–");

function result(big, label, rows, notes) {
  return h("div.result", { "aria-live": "polite" },
    h("div.dim", label), h("div.big", big),
    rows?.length ? h("table", h("tbody", rows.map(([a, b]) => h("tr", h("td", a), h("td", b))))) : null,
    (notes || []).map((t) => h("p.dim", { style: "margin:8px 0 0;font-size:var(--fs-s)" }, t)));
}
const need = (text) => h("div.result", h("div.dim", text));

const CALCS = {
  caixa: {
    label: "OPA em dinheiro",
    intro: "Compra a ação no mercado, entrega no leilão e recebe o preço da oferta. O ganho é a diferença, medida contra o que o mesmo dinheiro renderia no CDI.",
    fields: [
      ["c-p", "Preço da oferta, R$ por ação"], ["c-m", "Preço de mercado hoje, R$"], ["c-data", "Liquidação esperada", "date"],
      ["c-corr", "O edital corrige o preço pela Selic até a liquidação", "check"], ["c-queda", "Preço se a oferta cair, R$ (opcional)"], ["c-cdi", "CDI, % ao ano"], ["c-selic", "Selic, % ao ano"],
    ],
    out(k) {
      const P = n(k["c-p"]), M = n(k["c-m"]), D = n(k["c-queda"]), cdi = n(k["c-cdi"]) / 100, selic = n(k["c-selic"]) / 100, days = du(today(), k["c-data"]);
      if (!(P > 0 && M > 0)) return need("Informe o preço da oferta e o preço de mercado.");
      if (!days) return need("Informe uma data de liquidação no futuro.");
      const Pe = k["c-corr"] ? P * (1 + acc(selic, days)) : P, s = Pe / M - 1, a = ann(s, days), c = acc(cdi, days);
      const rows = [["Spread até a liquidação", sp(s)], ["Dias úteis até a liquidação", num(days)], ["CDI no mesmo período", sp(c)], ["Spread como múltiplo do CDI", c > 0 ? num(s / c, 2) + "x" : "–"], ["Retorno anualizado acima do CDI", sp((1 + a) / (1 + cdi) - 1)]];
      if (k["c-corr"]) rows.unshift(["Preço corrigido na liquidação", price(Pe)]);
      const notes = [];
      if (D > 0 && D < Pe) {
        const p = (M * (1 + c) - D) / (Pe - D);
        rows.push(["Perda se a oferta cair", sp(D / M - 1)], ["Chance de sucesso que o preço embute", pct(100 * Math.min(1, Math.max(0, p)), 0)]);
        notes.push("A chance embutida é a probabilidade de sucesso que faz a aposta empatar com o CDI. Se a sua estimativa é maior, o spread paga pelo risco.");
      }
      if (s < 0) notes.push("O mercado está acima da oferta: ou espera aumento de preço ou oferta concorrente, ou o preço informado está defasado.");
      return result(sp(a), "Retorno anualizado se a oferta liquidar", rows, notes);
    },
  },
  troca: {
    label: "OPA por permuta",
    intro: "O pagamento vem em ações ou BDRs de quem oferta. O valor da oferta muda todo dia com o preço do papel recebido.",
    fields: [["x-r", "Papéis recebidos por ação entregue"], ["x-po", "Preço do papel recebido, R$"], ["x-pa", "Preço da ação entregue, R$"], ["x-cx", "Parcela em dinheiro por ação, R$ (opcional)"], ["x-data", "Liquidação esperada", "date"], ["x-cdi", "CDI, % ao ano"]],
    out(k) {
      const r = n(k["x-r"]), po = n(k["x-po"]), pa = n(k["x-pa"]), cx = n(k["x-cx"]) || 0, cdi = n(k["x-cdi"]) / 100, days = du(today(), k["x-data"]);
      if (!(r > 0 && po > 0 && pa > 0)) return need("Informe a relação de troca e os dois preços.");
      const val = r * po + cx, s = val / pa - 1;
      const rows = [["Valor recebido por ação entregue", price(val)], ["Preço de empate do papel recebido", price((pa - cx) / r)]];
      if (days) rows.push(["Dias úteis até a liquidação", num(days)], ["CDI no mesmo período", sp(acc(cdi, days))], ["Spread anualizado", sp(ann(s, days))]);
      rows.push(["Papéis a vender para travar 1.000 ações entregues", num(1000 * r, 0)]);
      return result(sp(s), "Spread da troca aos preços informados", rows, ["A trava só funciona se der para alugar e vender o papel recebido. Sem ela, você fica exposto à variação do papel de quem oferta, ao câmbio (se for BDR) e à diferença de liquidez entre os dois."]);
    },
  },
  tag: {
    label: "Tag along",
    intro: "Depois da venda do controle, o comprador deve fazer oferta aos demais acionistas com direito a voto. O piso é uma fração do preço pago ao controlador, corrigida pela Selic.",
    fields: [["t-pc", "Preço pago por ação do controle, R$"], ["t-pct", "Percentual do tag along", "select", [["80", "80% (mínimo da lei)"], ["100", "100% (Novo Mercado e estatutos)"]]], ["t-m", "Preço de mercado hoje, R$"],
      ["t-dpag", "Data do pagamento ao controlador", "date"], ["t-data", "Liquidação esperada da oferta", "date"], ["t-selic", "Selic, % ao ano"], ["t-cdi", "CDI, % ao ano"]],
    out(k) {
      const pc = n(k["t-pc"]), f = n(k["t-pct"] || 80) / 100, M = n(k["t-m"]), selic = n(k["t-selic"]) / 100, cdi = n(k["t-cdi"]) / 100;
      if (!(pc > 0)) return need("Informe o preço pago por ação do bloco de controle.");
      const floor = pc * f, dCorr = du(k["t-dpag"], k["t-data"]), corr = floor * (1 + acc(selic, dCorr)), days = du(today(), k["t-data"]);
      const rows = [["Piso sem correção", price(floor)], ["Piso corrigido pela Selic até a liquidação", price(corr)]];
      if (!(M > 0)) return result(price(corr), "Preço mínimo da oferta", rows, ["Informe o preço de mercado para ver o spread."]);
      const s = corr / M - 1;
      rows.push(["Spread sobre o mercado", sp(s)]);
      if (days) rows.push(["Dias úteis até a liquidação", num(days)], ["CDI no mesmo período", sp(acc(cdi, days))], ["Retorno anualizado acima do CDI", sp((1 + ann(s, days)) / (1 + cdi) - 1)]);
      return result(days ? sp(ann(s, days)) : sp(s), days ? "Retorno anualizado até a liquidação" : "Spread sobre o mercado", rows,
        ["Confira no estatuto e no regulamento do segmento qual percentual vale e para quais classes de ação. Preço com parcelas futuras, ajustes ou earn-out muda a conta: o edital traz o cálculo."]);
    },
  },
  subs: {
    label: "Subscrição",
    intro: "Em aumento de capital com direito de preferência, o direito de subscrever tem valor quando a emissão sai abaixo do mercado. Quem não subscreve nem vende o direito perde esse valor.",
    fields: [["s-m", "Preço de mercado com direito, R$"], ["s-ps", "Preço de emissão, R$"], ["s-n", "Ações novas"], ["s-a", "Para cada tantas ações antigas"]],
    out(k) {
      const M = n(k["s-m"]), ps = n(k["s-ps"]), kk = n(k["s-n"]) / n(k["s-a"]);
      if (!(M > 0 && ps > 0 && kk > 0)) return need("Informe os dois preços e a proporção da emissão.");
      const terp = (M + kk * ps) / (1 + kk), right = M - terp;
      return result(price(terp), "Preço teórico depois da emissão", [
        ["Valor teórico do direito por ação antiga", price(right)], ["Desconto da emissão sobre o mercado", sp(ps / M - 1)], ["Desconto da emissão sobre o preço teórico", sp(ps / terp - 1)],
        ["Queda da participação de quem não subscreve", pct((100 * kk) / (1 + kk), 1)], ["Dinheiro novo por 1.000 ações antigas", price(1000 * kk * ps)],
      ], [right <= 0 ? "A emissão está acima do mercado: o direito não tem valor e as sobras tendem a ficar com quem garante a operação." : "O direito negocia em bolsa durante o prazo de preferência. Se ele negociar abaixo do valor teórico, comprar o direito e subscrever sai mais barato do que comprar a ação."]);
    },
  },
  recesso: {
    label: "Recesso",
    intro: "Quem discorda de certas deliberações pode sair recebendo o valor de reembolso. Quando esse valor supera o preço de mercado, há um ganho para quem já era acionista na data de corte.",
    fields: [["r-vr", "Valor de reembolso por ação, R$"], ["r-m", "Preço de mercado hoje, R$"], ["r-data", "Pagamento esperado", "date"], ["r-cdi", "CDI, % ao ano"]],
    out(k) {
      const R = n(k["r-vr"]), M = n(k["r-m"]), cdi = n(k["r-cdi"]) / 100, days = du(today(), k["r-data"]);
      if (!(R > 0 && M > 0)) return need("Informe o valor de reembolso e o preço de mercado.");
      const s = R / M - 1, rows = [["Reembolso sobre o mercado", sp(s)]];
      if (days) rows.push(["Dias úteis até o pagamento", num(days)], ["CDI no mesmo período", sp(acc(cdi, days))], ["Retorno anualizado acima do CDI", sp((1 + ann(s, days)) / (1 + cdi) - 1)]);
      return result(days ? sp(ann(s, days)) : sp(s), days ? "Retorno anualizado até o pagamento" : "Reembolso sobre o mercado", rows,
        ["Só tem direito quem já era acionista na data do primeiro edital de convocação ou do fato relevante, o que vier antes: comprar depois não dá recesso. A companhia pode desistir da operação se o custo do reembolso ficar alto demais."]);
    },
  },
};

export function calc(root) {
  const mf = DB.manifest, tx = mf.macro?.taxas || {};
  const k = (S.calc ||= {});
  const defaults = { "c-cdi": tx.CDI, "c-selic": tx.SELIC, "x-cdi": tx.CDI, "t-cdi": tx.CDI, "t-selic": tx.SELIC, "r-cdi": tx.CDI, "t-pct": "80", "t-dpag": today(), "s-a": 1 };
  for (const [id, v] of Object.entries(defaults)) if (k[id] == null || k[id] === "") k[id] = v ?? "";
  for (const id of ["c-data", "x-data", "t-data", "r-data"]) if (!k[id]) k[id] = addDays(today(), 45);
  k.tab = CALCS[k.tab] ? k.tab : "caixa";
  const box = h("div");
  const draw = () => {
    const c = CALCS[k.tab], out = h("div");
    const upd = () => clear(out).append(c.out(k));
    const names = k.tab === "troca" && k["x-of"] && k["x-alvo"] ? { "x-po": `Preço de ${k["x-of"]}, R$`, "x-pa": `Preço de ${k["x-alvo"]}, R$`, "x-r": `${k["x-of"]} recebidos por ${k["x-alvo"]}` } : {};
    const form = h("form", { onsubmit: (e) => e.preventDefault() }, c.fields.map(([id, label, type, opts]) => {
      if (type === "check") return h("div.field", { style: "grid-template-columns:auto minmax(0,1fr)" }, h("input", { type: "checkbox", id, checked: !!k[id], style: "width:auto", onchange: (e) => { k[id] = e.target.checked; upd(); } }), h("label", { for: id }, label));
      if (type === "select") {
        const sel = h("select", { id, onchange: (e) => { k[id] = e.target.value; upd(); } }, opts.map(([v, t]) => h("option", { value: v, selected: String(k[id]) === v }, t)));
        return h("div.field", h("label", { for: id }, label), sel);
      }
      const inp = h("input", { id, type: type === "date" ? "date" : "number", step: type === "date" ? null : "any", inputmode: type === "date" ? null : "decimal", oninput: (e) => { k[id] = e.target.value; upd(); } });
      inp.value = k[id] ?? "";
      return h("div.field", h("label", { for: id }, names[id] || label), inp);
    }));
    upd();
    // preços trazidos de uma oferta não são de hoje: dizer de quando são, só na calculadora que os recebeu
    const from = k.from && k.from.tab === k.tab ? h("p.note", k.from.text) : null;
    clear(box).append(h("p.lede", c.intro), from, h("div.calc", form, out));
  };
  root.append(
    viewHead("Calculadoras", `Contas em dias úteis (base 252), com os feriados nacionais. CDI de ${num(tx.CDI, 2)}% e Selic de ${num(tx.SELIC, 2)}% ao ano vêm do Banco Central; troque se quiser. Sem cotação ao vivo, informe o preço de mercado.`),
    h("div.filters", seg(Object.entries(CALCS).map(([id, c]) => [id, c.label]), k.tab, (v) => { k.tab = v; draw(); }, "Calculadora")),
    box);
  draw();
}

// ---------------------------------------------------------------- roteiros
const PLAY = [
  { fam: "deal", t: "OPA em dinheiro", tela: ["opa", "OPA"],
    que: "Alguém oferece comprar as ações em circulação por um preço fixo, em leilão na B3. Entre o anúncio e a liquidação, a ação negocia um pouco abaixo desse preço.",
    ganho: "A diferença entre o preço de mercado e o preço da oferta, recebida na liquidação. Compare o retorno anualizado com o CDI: o excesso é o prêmio pelo risco de a oferta não sair.",
    risco: "Condição não cumprida (adesão mínima, aprovações), revisão de preço que leve o ofertante a desistir, atraso no registro e queda da ação se a oferta cair. Oferta concorrente e aumento de preço jogam a favor.",
    regra: "Depois de lançada, a oferta é imutável e irrevogável, salvo as exceções da norma (Resolução CVM 215, art. 6º, VIII, e art. 9º). O leilão acontece entre 20 e 45 dias depois do lançamento (art. 25, § 5º)." },
  { fam: "deal", t: "OPA por permuta", tela: ["opa", "OPA"],
    que: "O pagamento vem em ações ou BDRs do ofertante, numa relação de troca fixa. O valor da oferta sobe e desce com o papel recebido.",
    ganho: "Comprar a ação alvo e vender a descoberto o papel recebido, na proporção da troca, trava o spread. Sem a venda, a posição vira aposta no papel de quem oferta.",
    risco: "Falta de aluguel para a venda, custo do aluguel, câmbio e tributação quando o papel é BDR, e a liquidez menor do papel recebido. A relação de troca pode ter ajustes por dividendos.",
    regra: "Vale a mesma norma das demais ofertas. Em oferta de permuta, o ofertante pode fixar até três datas para o prazo de pagamento da compra das ações remanescentes (Resolução CVM 215, art. 29, § 4º)." },
  { fam: "deal", t: "Venda de controle e tag along", tela: ["ma", "MA"],
    que: "Quem compra o controle de uma companhia aberta é obrigado a fazer oferta pelas ações com direito a voto dos demais acionistas.",
    ganho: "A ação dos minoritários converge para o piso da oferta: uma fração do preço pago ao controlador, corrigida pela Selic. O ganho existe quando o mercado demora a incorporar o preço do negócio.",
    risco: "Discussão sobre se houve mesmo venda de controle, preço com parcelas futuras ou ajustes, demora do CADE e de outros reguladores, e classes de ação sem direito à oferta.",
    regra: "Lei 6.404, art. 254-A: mínimo de 80% do preço pago por ação com voto do bloco de controle. O Novo Mercado e muitos estatutos garantem 100%. O pedido de registro sai em até 30 dias da assinatura do contrato definitivo, e o preço é corrigido pela Selic do pagamento ao controlador até a liquidação (Resolução CVM 215, art. 45)." },
  { fam: "deal", t: "Fechamento de capital", tela: ["opa", "OPA"],
    que: "O controlador ou a própria companhia oferece comprar todas as ações em circulação para cancelar o registro na CVM.",
    ganho: "O preço precisa ser justo, apoiado em laudo, e os minoritários têm poder de veto. Posições relevantes em circulação conseguem negociar preço maior.",
    risco: "A oferta só fecha com adesão de mais de dois terços das ações habilitadas. Se o laudo novo sair acima do preço, o ofertante pode desistir. Quem fica de fora pode acabar com ação sem liquidez ou ser resgatado.",
    regra: "Preço justo (Lei 6.404, art. 4º, § 4º). Aceite ou concordância de mais de 2/3 das ações em circulação habilitadas ao leilão, ou maioria simples quando há menos de 5% do capital em circulação (Resolução CVM 215, art. 33). Titulares de 10% das ações em circulação podem pedir nova avaliação em 15 dias (Lei 6.404, art. 4º-A; Resolução, art. 40). Sobrando menos de 5% das ações, a assembleia pode resgatá-las pelo preço da oferta (art. 4º, § 5º; Resolução, art. 41)." },
  { fam: "deal", t: "Depois do leilão: a janela de 30 dias", tela: ["opa", "OPA"],
    que: "Em vários casos, quem não vendeu no leilão ainda pode vender ao ofertante pelo mesmo preço, corrigido pela Selic, nos 30 dias seguintes.",
    ganho: "A ação que continua negociando abaixo do preço final dá um retorno curto e quase certo, limitado ao prazo e ao crédito do ofertante, que é garantido por instituição financeira.",
    risco: "A janela só existe nas hipóteses da norma. Ofertas pedidas antes de outubro de 2025 seguem a regra anterior, com prazo de três meses. Fora da janela, a liquidez some.",
    regra: "Resolução CVM 215, art. 29: compra obrigatória por 30 dias quando a oferta é da companhia ou do controlador e sobram menos de 15% das ações da classe em circulação, e na oferta para aquisição de controle da totalidade das ações com voto; pagamento em até 15 dias do exercício. No fechamento de capital, vale sempre que o quórum é atingido (art. 38). Em oferta da companhia ou do controlador, se em um ano houver nova oferta a preço maior, quem vendeu recebe a diferença (art. 28)." },
  { fam: "mna", t: "Compra anunciada, à espera do CADE", tela: ["cade", "CADE"],
    que: "O contrato está assinado, mas o fechamento depende da aprovação do CADE e de outras condições. A tela CADE mostra em que pé está cada caso.",
    ganho: "O preço do alvo embute a chance de o negócio fechar e o tempo até lá. Casos simples são aprovados em poucas semanas; os que vão ao Tribunal levam meses e podem sair com remédios.",
    risco: "Reprovação ou restrições que mudem o negócio, recurso de concorrentes, condições não cumpridas e cláusulas de saída. Em operação entre empresas fechadas, o efeito é sobre concorrentes e fornecedores listados.",
    regra: "Lei 12.529, art. 88: notificação obrigatória quando um grupo fatura R$ 750 milhões ou mais no Brasil e outro, R$ 75 milhões ou mais (Portaria Interministerial 994/2012). O negócio não pode ser fechado antes da decisão. Prazo de 240 dias, prorrogável por 60 a pedido das partes ou 90 por decisão do Tribunal. Depois da aprovação pela Superintendência-Geral, terceiros podem recorrer e o Tribunal pode avocar em 15 dias (art. 65)." },
  { fam: "mna", t: "Proposta não vinculante e rumor", tela: ["ma", "MA"],
    que: "A companhia confirma que recebeu proposta, que negocia um ativo ou responde a uma notícia a pedido da CVM. Ainda não há contrato.",
    ganho: "Quem acompanha os documentos em sequência enxerga quando a conversa avança: exclusividade, auditoria, proposta vinculante, contrato. Cada passo reduz a incerteza antes de o preço refletir tudo.",
    risco: "A maior parte das conversas não vira negócio. A resposta a ofício costuma ser evasiva, e o preço pode já embutir o rumor.",
    regra: "A companhia deve divulgar fato relevante quando a informação escapa ao controle ou há oscilação atípica, e responder a questionamentos da CVM e da B3 (Resolução CVM 44)." },
  { fam: "deal", t: "Poison pill e oferta estatutária", tela: ["sit", "SIT"],
    que: "Muitos estatutos obrigam quem ultrapassa certa participação a fazer oferta por todas as ações, em geral com prêmio sobre a cotação. A assembleia pode dispensar a oferta.",
    ganho: "Um acionista que se aproxima do gatilho, ou uma assembleia chamada para dispensar a cláusula, costuma anteceder uma tomada de controle ou uma disputa.",
    risco: "A dispensa pode ser aprovada sem prêmio algum. As cláusulas variam muito: percentual do gatilho, fórmula do preço e quem pode votar.",
    regra: "Não está na lei: é regra do estatuto de cada companhia. Mudanças de participação acima de 5% são comunicadas ao mercado (Resolução CVM 44, art. 12)." },
  { fam: "dist", t: "Recuperação judicial e extrajudicial", tela: ["dist", "DIST"],
    que: "A companhia renegocia a dívida sob proteção da Justiça ou fecha acordo com a maioria dos credores e pede homologação.",
    ganho: "Na dívida, comprar com desconto créditos que serão pagos ou convertidos. Na ação, o ganho só existe quando o plano preserva valor para o acionista, o que é raro: a conversão de dívida em capital dilui muito.",
    risco: "Diluição quase total do acionista, venda dos melhores ativos em unidades isoladas, convolação em falência e anos de processo. Aumento de capital com preferência exige dinheiro novo para não ser diluído.",
    regra: "Lei 11.101: suspensão das execuções por 180 dias, prorrogável uma vez (art. 6º, § 4º). O plano pode prever conversão de dívida em capital (art. 50) e venda de unidades produtivas sem sucessão do comprador nas dívidas (art. 60). Rejeitado o plano, os credores podem apresentar o seu (art. 56). Na extrajudicial, a adesão de mais da metade dos créditos de cada espécie vincula os demais (art. 163)." },
  { fam: "cap", t: "Direito de recesso", tela: ["evt", "DOC"],
    que: "Incorporação, fusão, mudança de objeto e outras deliberações dão ao acionista que discorda o direito de sair recebendo o valor de reembolso.",
    ganho: "Quando o reembolso supera o preço de mercado, quem já era acionista na data de corte recebe a diferença. O sinal aparece no fato relevante que anuncia a operação.",
    risco: "Comprar depois do anúncio não dá direito. Ações com liquidez e dispersão não têm recesso em fusão e incorporação. A companhia pode cancelar a operação se o reembolso pesar.",
    regra: "Lei 6.404, art. 137: pedido em 30 dias da publicação da ata; vale para as ações detidas na data do primeiro edital ou do fato relevante, se anterior (§ 1º); a administração pode rever a deliberação nos 10 dias seguintes (§ 3º). O valor é, em regra, o patrimonial do último balanço, salvo estatuto que adote valor econômico (art. 45)." },
  { fam: "cap", t: "Aumento de capital com preferência", tela: ["evt", "DOC"],
    que: "A companhia emite ações e dá aos acionistas o direito de subscrever na proporção do que têm. O direito negocia em bolsa durante o prazo.",
    ganho: "Comprar o direito abaixo do valor teórico e subscrever, ou vender o direito em vez de deixá-lo vencer. Em emissão com grande desconto, as sobras rendem para quem pede.",
    risco: "Emissão acima do mercado não tem valor. Aumento para converter dívida ou com controlador garantindo as sobras dilui quem não acompanha.",
    regra: "Lei 6.404, art. 171: preferência na proporção das ações, com prazo de no mínimo 30 dias, e o direito pode ser cedido. Companhias com capital autorizado podem excluir a preferência em oferta pública (art. 172). O preço de emissão não pode diluir sem justificativa os antigos acionistas (art. 170, § 1º)." },
  { fam: "flow", t: "Insiders e recompra como sinal", tela: ["ins", "INS"],
    que: "Controladores e administradores declaram todo mês o que negociaram. A companhia declara o que a tesouraria comprou dentro do programa de recompra.",
    ganho: "Compra relevante e repetida de quem conhece o negócio, somada a recompra de fato executada, é um dos poucos sinais públicos de convicção interna.",
    risco: "O dado chega com um mês de atraso. Vendas têm muitos motivos (impostos, garantias, planos de ações). Programa aprovado não é programa executado.",
    regra: "Resolução CVM 44, art. 11: administradores e controladores informam suas negociações, e a companhia envia a posição consolidada à CVM. Recompras seguem a Resolução CVM 77: o programa dura no máximo 18 meses e a tesouraria não pode passar de 10% das ações em circulação de cada classe." },
  { fam: "flow", t: "Ativismo e disputa societária", tela: ["sit", "SIT"],
    que: "Acionistas minoritários pedem assembleia, voto múltiplo, eleição em separado de conselheiro ou instalação do conselho fiscal.",
    ganho: "A disputa costuma anteceder mudança de gestão, venda de ativos, distribuição de caixa ou oferta pelo controle. Pedidos públicos de procuração mostram quem está de cada lado.",
    risco: "Disputas longas, arbitragens sigilosas e desfecho binário. O controlador definido quase sempre vence a votação.",
    regra: "Lei 6.404: voto múltiplo e eleição em separado (art. 141), convocação de assembleia por acionistas (art. 123), conselho fiscal a pedido de minoritários (art. 161). Os percentuais mínimos caem conforme o capital da companhia, em tabelas da CVM." },
];

export function play(root) {
  root.append(
    viewHead("Roteiros", "Como cada situação costuma dar dinheiro, o que costuma dar errado e qual regra sustenta a tese. As regras de OPA foram conferidas no texto da Resolução CVM 215 publicado no Diário Oficial; cada oferta tem edital próprio e cada companhia, estatuto próprio."),
    h("div.play", PLAY.map((p) => h(`article.${p.fam}`,
      h("h2", p.t),
      h("dl",
        h("dt", "O que é"), h("dd", p.que),
        h("dt", "De onde vem o ganho"), h("dd", p.ganho),
        h("dt", "O que dá errado"), h("dd", p.risco),
        h("dt", "Regra"), h("dd", p.regra)),
      h("p", { style: "margin:10px 0 0" }, h("a", { href: "#" + p.tela[0] }, `Abrir a tela ${p.tela[1]}`))))),
    h("p.faint", { style: "margin-top:14px;max-width:80ch" }, "Material de estudo. Não é recomendação de investimento nem parecer jurídico."));
}
