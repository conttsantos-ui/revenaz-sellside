// Impacto de uma aquisição numa compradora listada: porte relativo, alavancagem, lucro por ação, preço máximo que
// não dilui e gatilhos societários. Funções puras, sem tela: valores em R$ mil (como o restante do terminal) e
// taxas em fração (0,34 = 34%). O que não dá para calcular com os dados volta null, nunca um palpite.

const ok = (x) => x != null && Number.isFinite(x);
const pos = (x) => ok(x) && x > 0;

/** Premissas de partida. Custo da dívida e rendimento do caixa vêm da tela (CDI do dia mais o spread digitado). */
export const DEFAULTS = { stake: 1, fCash: 0.5, fShares: 0, debtCost: null, cashYield: null, tax: 0.34, syn: 0, ceiling: 3 };

/** Pisos de faturamento para notificação obrigatória ao CADE (Lei 12.529/2011, art. 88; Portaria Interministerial 994/2012), em R$ mil. */
export const CADE_MAIOR = 750e3, CADE_MENOR = 75e3;
/** Art. 247, parágrafo único, a, da Lei 6.404/1976: investimento relevante a partir de 10% do patrimônio líquido. */
export const RELEVANTE = 0.10;
/** Art. 256, II, da Lei 6.404/1976: uma vez e meia o maior dos valores de referência; lucro capitalizado a no máximo 15 vezes. */
export const VEZ_E_MEIA = 1.5, LUCRO_VEZES = 15;

/**
 * Preço e forma de pagamento.
 * target: { rec, ebitda, ll, dl, pl } do alvo (dl = dívida líquida; null conta como zero e fica avisado em `semDivida`).
 * terms: { ev, stake, fCash, fShares } — valor da firma de 100% do alvo, fatia comprada e frações pagas em caixa e em
 * ações; o que sobra é dívida nova.
 * Devolve null quando não há preço positivo a pagar.
 */
export function deal(target, terms) {
  const stake = Math.min(1, Math.max(0, terms.stake ?? 1));
  if (!pos(terms.ev) || !(stake > 0)) return null;
  const eq100 = terms.ev - (ok(target.dl) ? target.dl : 0);
  if (!(eq100 > 0)) return null;
  const fCash = Math.min(1, Math.max(0, terms.fCash ?? 0));
  const fShares = Math.min(1 - fCash, Math.max(0, terms.fShares ?? 0));
  const rest = 1 - fCash - fShares, fDebt = rest > 1e-9 ? rest : 0;   // sobra de arredondamento não vira dívida
  const price = stake * eq100;
  const cash = price * fCash, shares = price * fShares;
  return {
    ev: terms.ev, eq100, stake, price, cash, shares, debt: price * fDebt, fCash, fShares, fDebt,
    consol: stake > 0.5, mult: pos(target.ebitda) ? terms.ev / target.ebitda : null, semDivida: !ok(target.dl),
  };
}

/**
 * Impacto da operação numa compradora.
 * buyer: { cap, ev, rec, ebitda, ll, dl, pl, cx, geral } — valor de mercado, valor da firma, receita, EBITDA, lucro dos
 * controladores, dívida líquida, patrimônio dos controladores, caixa; `geral` falso para bancos e seguradoras (sem
 * EBITDA nem dívida líquida).
 * Acima de 50% a compradora consolida o alvo (EBITDA e dívida inteiros); até 50%, só a fatia do lucro entra.
 * Alavancagem depois da compra não conta sinergias. Lucro depois da compra = lucro da compradora + fatia do lucro do
 * alvo + sinergias depois do imposto − juros da dívida nova e rendimento perdido do caixa, ambos depois do imposto;
 * não considera a alocação do preço (mais-valia de ativos) nem o ágio fiscal. Ações novas saem ao preço de mercado.
 */
export function impact(buyer, target, terms) {
  const d = deal(target, terms);
  if (!d) return null;
  const t = terms.tax ?? DEFAULTS.tax, syn = ok(terms.syn) ? terms.syn : 0, ceiling = terms.ceiling ?? DEFAULTS.ceiling;
  const out = { ...d };

  // Porte relativo
  out.pCap = pos(buyer.cap) ? d.price / buyer.cap : null;
  out.pPl = pos(buyer.pl) ? d.price / buyer.pl : null;
  out.recRel = pos(target.rec) && pos(buyer.rec) ? target.rec / buyer.rec : null;
  out.ebitdaRel = buyer.geral && pos(target.ebitda) && pos(buyer.ebitda) ? target.ebitda / buyer.ebitda : null;
  out.cashShort = ok(buyer.cx) && d.cash > buyer.cx ? d.cash - buyer.cx : 0;

  // Alavancagem
  if (buyer.geral && ok(buyer.dl) && pos(buyer.ebitda)) {
    const ebitdaA = d.consol && ok(target.ebitda) ? target.ebitda : 0, dlA = d.consol && ok(target.dl) ? target.dl : 0;
    out.lev0 = buyer.dl / buyer.ebitda;
    out.dlPf = buyer.dl + d.cash + d.debt + dlA;
    out.ebitdaPf = buyer.ebitda + ebitdaA;
    out.levPf = out.ebitdaPf > 0 ? out.dlPf / out.ebitdaPf : null;
    out.maxDebtPrice = ceiling * out.ebitdaPf - buyer.dl - dlA;       // o que cabe pagar em caixa e dívida até o teto
    out.room = ceiling * out.ebitdaPf - out.dlPf;                      // folga que sobra depois desta operação
  } else {
    out.lev0 = out.dlPf = out.ebitdaPf = out.levPf = out.maxDebtPrice = out.room = null;
  }

  // Lucro por ação
  const rates = (d.fDebt === 0 || ok(terms.debtCost)) && (d.fCash === 0 || ok(terms.cashYield));
  const finRate = rates ? ((d.fDebt ? d.fDebt * terms.debtCost : 0) + (d.fCash ? d.fCash * terms.cashYield : 0)) * (1 - t) : null;
  const gain = ok(target.ll) ? d.stake * target.ll + syn * (1 - t) : null;
  out.dil = d.shares > 0 ? (pos(buyer.cap) ? d.shares / buyer.cap : null) : 0;
  out.llPf = ok(buyer.ll) && gain != null && finRate != null ? buyer.ll + gain - finRate * d.price : null;
  out.eps = out.llPf != null && pos(buyer.ll) && out.dil != null ? (out.llPf / buyer.ll) / (1 + out.dil) - 1 : null;

  // Preço máximo que não dilui o lucro por ação, mantida a forma de pagamento
  out.pMax = out.evMax = out.multMax = null;
  if (gain != null && finRate != null && pos(buyer.ll) && (d.fShares === 0 || pos(buyer.cap))) {
    const den = finRate + (d.fShares ? d.fShares * buyer.ll / buyer.cap : 0);
    if (den > 0) {
      out.pMax = Math.max(0, gain / den);
      out.evMax = out.pMax / d.stake + (ok(target.dl) ? target.dl : 0);
      out.multMax = pos(target.ebitda) ? out.evMax / target.ebitda : null;
    }
  }

  // Arbitragem de múltiplo: o EBITDA comprado, avaliado ao múltiplo em que a compradora negocia, menos o que se pagou
  out.multB = buyer.geral && pos(buyer.ev) && pos(buyer.ebitda) ? buyer.ev / buyer.ebitda : null;
  out.arb = out.multB != null && d.mult != null ? (out.multB - d.mult) * target.ebitda * d.stake : null;
  out.arbCap = out.arb != null && pos(buyer.cap) ? out.arb / buyer.cap : null;
  return out;
}

/**
 * Gatilhos societários e concorrenciais, como triagem. Cada item: { id, on, why } com on = true (aplica pelos números
 * informados), false (não aplica) ou null (faltam dados). O texto para a tela fica na página.
 *  - 'age':     Lei 6.404, art. 256, I — compra de controle por companhia aberta cujo preço é investimento relevante
 *               (10% do patrimônio líquido da compradora): assembleia da compradora.
 *  - 'recesso': art. 256, II e § 2º — preço acima de uma vez e meia o maior entre patrimônio líquido e lucro
 *               capitalizado (no máximo 15 vezes) do alvo: assembleia e direito de retirada. Alvo fechado não tem
 *               cotação; no listado, `target.cap90` (valor do capital pela cotação média de 90 dias, em R$ mil) entra
 *               como terceira referência e `cotacao` diz que entrou. O patrimônio a preços de mercado depende de
 *               laudo, e o contábil entra como aproximação. `parcial` avisa que só uma das duas referências
 *               contábeis foi informada.
 *  - 'cade':    Lei 12.529, art. 88 — um grupo com R$ 750 milhões e outro com R$ 75 milhões de faturamento bruto no
 *               Brasil (pisos em terms.cadeMaior e terms.cadeMenor); a receita líquida consolidada entra como aproximação.
 */
export function triggers(buyer, target, terms) {
  const d = deal(target, terms);
  if (!d) return [];
  const out = [];
  if (!d.consol) {
    out.push({ id: 'age', on: false, why: 'minoritaria' }, { id: 'recesso', on: false, why: 'minoritaria' });
  } else {
    const share = pos(buyer.pl) ? d.price / buyer.pl : null;
    out.push({ id: 'age', on: share == null ? null : share >= RELEVANTE, share, why: share == null ? 'sem_pl' : null });
    const refPl = ok(target.pl) ? Math.max(0, target.pl) : null, refLl = ok(target.ll) ? Math.max(0, LUCRO_VEZES * target.ll) : null;
    // Alvo listado: o valor do capital pela cotação média de 90 dias (art. 256, II, a) entra como terceira referência.
    const refCot = pos(target.cap90) ? target.cap90 : null;
    if (refPl == null && refLl == null && refCot == null) out.push({ id: 'recesso', on: null, why: 'sem_base' });
    else {
      const base = Math.max(refPl ?? 0, refLl ?? 0, refCot ?? 0);
      out.push({ id: 'recesso', on: d.eq100 > VEZ_E_MEIA * base, base, ratio: base > 0 ? d.eq100 / base : null,
        por: base === 0 ? 'nenhum' : base === refCot ? 'cotacao' : base === refPl ? 'pl' : 'lucro',
        parcial: refPl == null || refLl == null, cotacao: refCot != null });
    }
  }
  const big = terms.cadeMaior ?? CADE_MAIOR, small = terms.cadeMenor ?? CADE_MENOR;
  const rb = buyer.rec, ra = target.rec;
  const cade = !ok(rb) || !ok(ra) ? null : (rb >= big && ra >= small) || (ra >= big && rb >= small);
  out.push({ id: 'cade', on: cade, why: cade == null ? 'sem_receita' : null });
  return out;
}

/**
 * Ágio e mais-valia pagos: o preço menos a fatia comprada do patrimônio contábil do alvo. `shield` é o teto da economia
 * de imposto por ano, durante cinco anos, se tudo for ágio por rentabilidade futura e a compradora incorporar o alvo
 * (ou o inverso): a exclusão é de 1/60 ao mês, no máximo (Lei 12.973/2014, art. 22). Não entra no lucro por ação.
 */
export function goodwill(target, terms) {
  const d = deal(target, terms);
  if (!d || !ok(target.pl)) return null;
  const excess = d.price - d.stake * target.pl;
  if (!(excess > 0) || !d.consol) return { excess, year: 0, shield: 0, total: 0 };
  const year = excess / 5, shield = year * (terms.tax ?? DEFAULTS.tax);
  return { excess, year, shield, total: shield * 5 };
}

/**
 * Sensibilidade do lucro por ação: uma linha por múltiplo de entrada (valor da firma ÷ EBITDA do alvo) e uma coluna por
 * fração paga em ações; o que não é ação mantém a proporção entre caixa e dívida do cenário base.
 */
export function grid(buyer, target, terms, mults, shareFracs) {
  if (!pos(target.ebitda)) return null;
  const rest = 1 - (terms.fShares ?? 0), cashOfRest = rest > 0 ? (terms.fCash ?? 0) / rest : 0.5;
  return mults.map((m) => shareFracs.map((fs) => {
    const r = impact(buyer, target, { ...terms, ev: m * target.ebitda, fShares: fs, fCash: (1 - fs) * cashOfRest });
    return r ? r.eps : null;
  }));
}

/** Pregões para o mercado absorver um valor em ações, a uma fração do giro médio diário (ambos na mesma moeda). */
export function daysToPlace(value, adtv, part = 0.2) {
  return pos(value) && pos(adtv) && pos(part) ? value / (adtv * part) : null;
}

/** Compradora no formato de `impact`, a partir da linha do índice de companhias (store.companies). */
export function buyerOf(e) {
  const geral = e.tpl === 'g';
  return { cap: e.v?.cap ?? null, ev: e.v?.ev ?? null, rec: e.rec, ebitda: geral ? e.ebitda : null, ll: e.llc, dl: geral ? e.dl : null,
    pl: e.plc, cx: e.cx, geral };
}
