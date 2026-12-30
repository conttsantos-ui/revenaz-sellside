// Contas que não dependem da tela nem da rede: classe da ação pelo código de negociação, receita do valor de
// mercado e leitura da planilha de cotações do dia. A receita repete pipeline/mercado.py (cap_recipe), passo a
// passo; tests/test_app_js.py compara as duas com os mesmos casos.

const NEGLIGIBLE_CLASS = 0.001; // classe com menos de 0,1% das ações segue a cotação da principal

/** Classe pelo sufixo do código: 3 = ordinária, 11 = unit, outro dígito = preferencial; o resto é BDR. */
export function classOf(ticker) {
  const suffix = String(ticker).slice(4);
  if (suffix === '3') return 'ON';
  if (suffix === '11') return 'UNT';
  return suffix.length === 1 ? 'PN' : 'BDR';
}

/**
 * Receita do valor de mercado: { recipe: [[código, multiplicador], ...], approx }; valor em reais = Σ cotação × multiplicador.
 *
 * `quotes` é um Map(código → { kind, weight, fresh, thin }) só com os códigos que têm cotação: `kind` é a classe,
 * `weight` desempata entre códigos da mesma classe (liquidez), `fresh` diz se a cotação é do último pregão disponível
 * e `thin` se o papel não tem negociação regular. Cada classe é avaliada pela própria cotação, sobre as ações emitidas
 * menos as em tesouraria. Faltando cotação recente de uma classe, usa a unit dividida pela sua composição (`unit` =
 * [ordinárias, preferenciais] por unit); faltando também, aceita cotações antigas e, por fim, aplica a que houver a
 * todas as ações. Fora do primeiro caso o resultado é aproximação.
 *
 * Cotação de papel sem negociação regular fica fora da conta sempre que a companhia tem cotação de papel negociado
 * (a classe segue a regra acima como se não tivesse cotação); quando as de papel negociado não bastam para a conta
 * (não há nenhuma, ou só a de uma unit sem composição conhecida), as raras entram e o resultado é sempre aproximação.
 * Devolve null sem cotação ou sem quantidade de ações.
 */
export function capRecipe(on, pn, total, treasury, quotes, unit) {
  const shares = [...quotes].filter(([, q]) => q.kind === 'ON' || q.kind === 'PN' || q.kind === 'UNT');
  const solid = shares.filter(([, q]) => !q.thin);
  on = on || 0;
  pn = pn || 0;
  total = total || (on + pn);
  if (on + pn <= 0) {
    if (total <= 0) return null;
    on = total; // capital sem abertura por classe
  }
  if (pn > 0 && pn < NEGLIGIBLE_CLASS * (on + pn)) { on += pn; pn = 0; }
  else if (on > 0 && on < NEGLIGIBLE_CLASS * (on + pn)) { pn += on; on = 0; }
  let out = 1;
  if (treasury && total && treasury > 0 && treasury < total) out = 1 - treasury / total;

  const perUnit = unit ? (unit[0] || 0) + (unit[1] || 0) : 0;
  const solve = (pool) => {
    const best = (kind, freshOnly) => {
      let pick = null;
      for (const [tk, q] of pool) {
        if (q.kind !== kind || (freshOnly && !q.fresh)) continue;
        const w = q.weight || 0;
        if (!pick || w > pick[1] || (w === pick[1] && tk > pick[0])) pick = [tk, w];
      }
      return pick ? pick[0] : null;
    };
    for (const freshOnly of [true, false]) {
      const tOn = best('ON', freshOnly), tPn = best('PN', freshOnly), tUnit = best('UNT', freshOnly);
      const approx = !freshOnly;
      if (pn === 0 && tOn) return { recipe: [[tOn, on * out]], approx };
      if (on === 0 && tPn) return { recipe: [[tPn, pn * out]], approx };
      if (on && pn && tOn && tPn) return { recipe: [[tOn, on * out], [tPn, pn * out]], approx };
      if (tUnit && perUnit > 0) return { recipe: [[tUnit, ((on + pn) * out) / perUnit]], approx: true };
    }
    const single = best('ON', false) || best('PN', false);
    return single ? { recipe: [[single, (on + pn) * out]], approx: true } : null;
  };

  let found = solid.length ? solve(solid) : null;
  if (!found && solid.length < shares.length) {
    found = solve(shares);
    if (found) found.approx = true;
  }
  return found;
}

/* ------------------------------------------------------------------ planilha de cotações do dia */

const SP_OFFSET_MS = 3 * 3600e3; // a planilha modelo fica no fuso de São Paulo (UTC−3, sem horário de verão)

/** Data e hora do Google Sheets como número de série (dias desde 30/12/1899, no fuso da planilha) → milissegundos UTC. */
/**
 * Depois de um grupamento ou desdobramento, de que base é uma cotação? `ref` é uma cotação que se sabe anterior ao
 * evento e `factor` = ações de antes ÷ ações de agora (10 num grupamento de 10 para 1). A cotação nova vale perto de
 * `ref × factor`; a antiga, perto de `ref`. Devolve o que multiplica as ações de hoje para casar com `px`:
 * `factor` se a cotação ainda é da base antiga, 1 se já é da nova. Mesma conta de pipeline/acoes.py (basis_factor).
 */
export function basisFactor(px, ref, factor) {
  if (!(px > 0) || !(ref > 0) || !(factor > 0) || factor === 1) return 1;
  const step = Math.log(px / ref), jump = Math.log(factor);
  return Math.abs(step - jump) < Math.abs(step) ? 1 : factor;
}

export function serialToMs(serial) {
  return Math.round((serial - 25569) * 86400e3) + SP_OFFSET_MS;
}

/** Número como a planilha o mostra. `comma` = a planilha usa vírgula decimal. Texto que não é número → null. */
export function sheetNumber(x, comma = false) {
  if (typeof x === 'number') return Number.isFinite(x) ? x : null;
  if (typeof x !== 'string') return null;
  let s = x.trim();
  if (!s) return null;
  if (comma) s = s.replace(/\./g, '').replace(',', '.');
  else s = s.replace(/,(?=\d{3}(\D|$))/g, '');
  if (!/^-?(\d+\.?\d*|\.\d+)(e[+-]?\d+)?$/i.test(s)) return null;
  const n = Number(s);
  return Number.isFinite(n) ? n : null;
}

/** Hora do último negócio: número de série ou texto "M/D/AAAA H:MM:SS" (ou "D/M/AAAA" com vírgula decimal). */
export function sheetTime(x, comma = false) {
  if (x == null || x === '') return null;
  const n = sheetNumber(x, comma);
  if (n != null) return n > 20000 && n < 80000 ? serialToMs(n) : null;
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})(?:\s+(\d{1,2}):(\d{2})(?::(\d{2}))?)?$/.exec(String(x).trim());
  if (!m) return null;
  const [mo, d] = comma ? [+m[2], +m[1]] : [+m[1], +m[2]];
  if (mo < 1 || mo > 12 || d < 1 || d > 31) return null;
  return Date.UTC(+m[3], mo - 1, d, +(m[4] || 0), +(m[5] || 0), +(m[6] || 0)) + SP_OFFSET_MS;
}

/** Dia (aaaa-mm-dd) de um instante, no fuso de São Paulo. */
export const spDay = (ms) => new Date(ms - SP_OFFSET_MS).toISOString().slice(0, 10);

const TICKER = /^[A-Z][A-Z0-9]{3}([3-8]|11|3[1-5])$/;
const HEAD = {
  codigo: 'tk', preco: 'px', hora_negocio: 't', fechamento_anterior: 'prev', volume_dia: 'vol', volume_medio: 'volavg',
  max_52s: 'hi', min_52s: 'lo', acoes: 'sh', lucro_por_acao_12m: 'eps',
};

/**
 * Lê a aba de cotações (matriz de textos, primeira linha = cabeçalho). As colunas são achadas pelo nome, em
 * qualquer ordem; só `codigo` e `preco` são obrigatórias. Linha sem preço positivo ou sem hora de negócio fica fora.
 * Devolve { rows: Map(código → { px, t, d, prev, vol, volavg, hi, lo, sh, eps }), delay, calc, last, problems }.
 */
export function parseQuoteSheet(values) {
  const out = { rows: new Map(), delay: null, calc: null, last: null, problems: [] };
  if (!Array.isArray(values) || !values.length || !Array.isArray(values[0])) { out.problems.push('vazia'); return out; }
  const head = values[0].map((x) => String(x ?? '').trim().toLowerCase());
  const col = (name) => head.indexOf(name);
  const iTk = col('codigo'), iPx = col('preco');
  if (iTk < 0 || iPx < 0) { out.problems.push('cabecalho'); return out; }
  const first = values[1] || [];
  const comma = String(first[col('decimal')] ?? '').trim() === '1,5';
  const at = (row, name) => { const i = col(name); return i >= 0 ? row[i] : undefined; };
  const delay = sheetNumber(at(first, 'atraso_min'), comma);
  if (delay != null && delay >= 0 && delay <= 120) out.delay = delay;
  const calc = /^(\d{4})-(\d{2})-(\d{2}) (\d{2}):(\d{2}):(\d{2})$/.exec(String(at(first, 'calculada_em_texto') ?? '').trim());
  if (calc) out.calc = Date.UTC(+calc[1], +calc[2] - 1, +calc[3], +calc[4], +calc[5], +calc[6]) + SP_OFFSET_MS;
  const fields = Object.entries(HEAD).filter(([name, key]) => key !== 'tk' && col(name) >= 0).map(([name, key]) => [col(name), key]);
  for (let r = 1; r < values.length; r++) {
    const row = values[r];
    if (!Array.isArray(row)) continue;
    const tk = String(row[iTk] ?? '').trim().toUpperCase();
    if (!TICKER.test(tk)) continue;
    const q = {};
    for (const [i, key] of fields) q[key] = key === 't' ? sheetTime(row[i], comma) : sheetNumber(row[i], comma);
    if (!(q.px > 0) || q.t == null) continue;
    if (!(q.prev > 0)) q.prev = null;
    if (!(q.sh > 0)) q.sh = null;
    if (!(q.hi > 0)) q.hi = null;
    if (!(q.lo > 0)) q.lo = null;
    q.d = spDay(q.t);
    out.rows.set(tk, q);
    if (out.last == null || q.t > out.last) out.last = q.t;
  }
  if (!out.rows.size) out.problems.push('sem_precos');
  return out;
}

/** Extrai o identificador de uma planilha do Google a partir do link ou do próprio identificador. */
export function sheetId(text) {
  const s = String(text ?? '').trim();
  const m = /\/spreadsheets\/d\/([A-Za-z0-9_-]{20,})/.exec(s);
  if (m) return m[1];
  return /^[A-Za-z0-9_-]{20,}$/.test(s) ? s : null;
}

/**
 * Modelo da planilha: matriz para colar na célula A1 de uma aba chamada `cotacoes`. As fórmulas separam os
 * argumentos com ponto e vírgula, que o Google Planilhas aceita em qualquer configuração regional, e não usam
 * número com casa decimal; a coluna `decimal` conta à página se a planilha escreve 1,5 ou 1.5.
 */
export function sheetTemplate(tickers) {
  const n = tickers.length + 1;
  const map = (attr) => `=MAP($A$2:$A$${n};LAMBDA(t;IFNA(GOOGLEFINANCE("BVMF:"&t;"${attr}");"")))`;
  const head = ['codigo', 'preco', 'hora_negocio', 'fechamento_anterior', 'volume_dia', 'volume_medio', 'max_52s', 'min_52s', 'acoes',
    'lucro_por_acao_12m', 'atraso_min', 'calculada_em_texto', 'decimal'];
  const second = [tickers[0], map('price'), map('tradetime'), map('closeyest'), map('volume'), map('volumeavg'), map('high52'), map('low52'),
    map('shares'), map('eps'), '=GOOGLEFINANCE("BVMF:"&$A$2;"datadelay")', '=TEXT(NOW();"yyyy-mm-dd hh:mm:ss")', '=TEXT(3/2;"0.0")'];
  return [head, second, ...tickers.slice(1).map((t) => [t])];
}
