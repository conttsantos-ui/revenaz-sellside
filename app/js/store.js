// Acesso aos arquivos estáticos de app/data. Tudo é carregado sob demanda e fica em memória.
import { norm, digits, ok, title } from './fmt.js';
import { classOf, capRecipe, basisFactor } from './valor.js';

const cache = new Map();

export function load(name) {
  if (!cache.has(name)) {
    const p = fetch(`data/${name}.json`).then((r) => {
      if (!r.ok) throw new Error(`Não foi possível ler data/${name}.json (HTTP ${r.status}).`);
      return r.json();
    });
    p.catch(() => cache.delete(name));
    cache.set(name, p);
  }
  return cache.get(name);
}

/** Fatia estável de uma chave de texto: a mesma conta de pipeline/util.py (shard). */
export function shard(key, n) {
  let x = 0;
  for (const ch of String(key)) x = (x * 31 + ch.charCodeAt(0)) % 1000003;
  return x % n;
}

/** {cols, rows} → objetos. */
export function objects(tbl) {
  const { cols, rows } = tbl;
  const n = cols.length;
  return rows.map((r) => {
    const o = {};
    for (let i = 0; i < n; i++) o[cols[i]] = r[i];
    return o;
  });
}

const ratio = (a, b) => (ok(a) && ok(b) && b > 0 ? a / b : null);
const growth = (a, b) => (ok(a) && ok(b) && a > 0 && b > 0 ? a / b - 1 : null);

let metaP, companiesP;

export function meta() { return (metaP ??= load('meta')); }

/** Tem a base opcional? (deals, privadas, macro, bndes) */
export async function has(key) {
  const m = await meta();
  return !!(m.contagens && m.contagens[key]);
}

/**
 * Índice de companhias com indicadores derivados.
 * Valores monetários em R$ mil. Derivados (margens, crescimento, alavancagem) são cálculo do terminal.
 */
export function companies() {
  return (companiesP ??= load('empresas').then((tbl) => {
    const list = objects(tbl);
    const byCd = new Map(), byTicker = new Map(), byCnpj = new Map(), byRaiz = new Map();
    for (const e of list) {
      e.tks = e.tk ? e.tk.split(' ') : [];
      e.code = e.tks[0] || `CVM ${e.cd}`;
      e.mb = ratio(e.lb, e.rec);
      e.me = e.tpl === 'g' ? ratio(e.ebitda, e.rec) : null;
      e.mebit = ratio(e.ebit, e.rec);
      e.ml = ratio(e.ll, e.rec);
      e.g = e.base === 'LTM' ? growth(e.rec, e.rec_ant) ?? growth(e.rec0, e.rec1) : growth(e.rec0, e.rec1);
      e.cagr = ok(e.rec0) && ok(e.rec3) && e.rec0 > 0 && e.rec3 > 0 ? Math.pow(e.rec0 / e.rec3, 1 / 3) - 1 : null;
      e.gebitda = e.base === 'LTM' ? growth(e.ebitda, e.ebitda_ant) : growth(e.ebitda0, e.ebitda1);
      e.alav = e.tpl === 'g' && ok(e.dl) && ok(e.ebitda) && e.ebitda > 0 ? e.dl / e.ebitda : null;
      e.plc = ok(e.pl) ? e.pl - (e.mino || 0) : null;
      e.roe = ok(e.llc) && ok(e.plc) && e.plc > 0 ? e.llc / e.plc : null;
      e.capexrec = ratio(e.capex, e.rec);
      e.circ = ok(e.acoes) ? e.acoes - (e.tes || 0) : null;
      e.k = norm(`${e.nome} ${e.razao} ${e.ali || ''}`);
      e.kt = e.tks.map((t) => t.toLowerCase());
      e.kc = digits(e.cnpj);
      byCd.set(e.cd, e);
      for (const t of e.tks) if (!byTicker.has(t) || e.sit === 'A') byTicker.set(t, e);
      byCnpj.set(e.kc, e);
      const raiz = e.kc.slice(0, 8);
      if (!byRaiz.has(raiz) || e.sit === 'A') byRaiz.set(raiz, e);
    }
    for (const e of list) for (const c of e.cot || []) { if (!lastBase || c[3] > lastBase) lastBase = c[3]; if (c[6] === 'b3') hasB3 = true; }
    for (const e of list) {
      e.b3s = e.b3 ? new Map(e.b3.map((r) => [r[0], b3Stats(r)])) : null;
      e.giro = e.b3s ? sum([...e.b3s].filter(([tk]) => classOf(tk) !== 'BDR').map(([, x]) => x.giro)) : null;
      e.v = valuation(e);
      e.cap90 = cap90(e);
    }
    const setores = [...new Set(list.map((e) => e.setor).filter(Boolean))].sort((a, b) => a.localeCompare(b, 'pt-BR'));
    return { list, byCd, byTicker, byCnpj, byRaiz, setores };
  }));
}

/** Cotações digitadas no terminal (código → R$ por ação). Têm precedência sobre todas as outras. */
export const overrides = new Map();

/**
 * Cotações do dia, lidas da planilha de quem abre a página (ver live.js). `rows` é um Map(código → { px, t, d, prev,
 * vol, volavg, hi, lo, sh, eps }); vazio enquanto estão desligadas. `last` é o negócio mais recente entre todos os
 * códigos, `delay` o atraso informado pela fonte (minutos) e `at` quando a leitura foi feita.
 */
export const live = { rows: new Map(), last: null, delay: null, calc: null, at: null };

let lastBase = null; // data do fechamento mais recente da base (último pregão da B3 ou último fim de mês da CVM)
/** A base desta página traz fechamentos oficiais da B3? (falso: só os de fim de mês das carteiras de fundos) */
export let hasB3 = false;
const LIVE_FRESH_MS = 7 * 864e5; // negócio a até uma semana do último pregão lido conta como cotação recente
const FRESH_DAYS = 7; // fechamento a até uma semana do mais recente da base conta como atual (pipeline/mercado.py, recente)

const sum = (xs) => { let t = null; for (const x of xs) if (ok(x)) t = (t || 0) + x; return t; };
const daysBetween = (a, b) => Math.round((Date.parse(b) - Date.parse(a)) / 864e5);

/**
 * Estatísticas do pregão de um código, do arquivo de cotações históricas da B3 (ver pipeline/b3.py, resumo):
 * média de 90 dias ponderada pelo volume, giro financeiro médio diário, faixa de 52 semanas e fechamento anterior.
 * Preços em R$ por ação, sem ajuste por proventos; giro em R$ por dia. `quebra` é o dia em que a B3 marcou um evento que
 * muda a quantidade de ações (`evento`: G grupamento, B bonificação ou desdobramento) e de onde média e faixa passam a
 * contar; `salto` e `saltoVar` são a última variação extrema entre dois fechamentos sem evento marcado.
 */
function b3Stats(r) {
  return {
    media90: r[1], dias90: r[2], giro21: r[3], giro63: r[4], giro: r[4] ?? r[3], dias63: r[5], pregoes63: r[6],
    max52: r[7], min52: r[8], desde: r[9], quebra: r[10], prev: r[11], dtPrev: r[12], bdi: r[13],
    evento: r[14] ?? null, salto: r[15] ?? null, saltoVar: r[16] ?? null,
  };
}

/** O fechamento é o de base (B3 ou fim de mês da CVM), e não o do dia nem o digitado? */
export const isClose = (q) => !!q && (q.src === 'b3' || q.src === 'cvm');

/** Fechamento da base, sem a cotação do dia nem a digitada: o oficial da B3 ou, na falta dele, o de fim de mês da CVM. */
export function closeQuote(e, ticker) {
  const q = e.cot && e.cot.find((c) => c[0] === ticker);
  if (!q) return null;
  const src = q[6] === 'b3' ? 'b3' : 'cvm';
  return { px: q[2], dt: q[3], manual: false, fundos: q[4], src, giro: src === 'b3' ? e.b3s?.get(ticker)?.giro ?? null : null, thin: !!q[7] };
}

/**
 * O papel não tem negociação regular? O pipeline marca no fechamento da base (cot[7]: negócio em menos de 10% dos
 * últimos 63 pregões, ver pipeline/mercado.py, rara) e a marca é do papel, não da cotação: vale também para a cotação
 * do dia. Papel sem fechamento na base, numa base com o arquivo da B3, não negocia há mais de cem dias, a não ser
 * que o negócio lido seja posterior ao último pregão da base. Cotação digitada nunca é rara: é escolha de quem digita.
 */
function thinPaper(e, ticker, day) {
  const c = e.cot && e.cot.find((x) => x[0] === ticker);
  if (c) return !!c[7];
  return hasB3 && lastBase != null && day != null && day <= lastBase;
}

/** Cotação sem a digitada: a do dia, se ligada, ou o fechamento da base. */
export function baseQuote(e, ticker) {
  const l = live.rows.get(ticker);
  if (l) return { px: l.px, dt: l.d, t: l.t, prev: l.prev, volavg: l.volavg, manual: false, src: 'live', thin: thinPaper(e, ticker, l.d) };
  return closeQuote(e, ticker);
}

/** Cotação em uso para um código: { px, dt, manual, src: 'manual' | 'live' | 'b3' | 'cvm', ... } ou null. */
export function quote(e, ticker) {
  if (overrides.has(ticker)) return { px: overrides.get(ticker), dt: null, manual: true, src: 'manual' };
  return baseQuote(e, ticker);
}

/** Variação do dia de um código (último negócio contra o fechamento anterior), só com a cotação do dia ligada. */
export function dayChange(ticker) {
  const l = live.rows.get(ticker);
  return l && l.prev > 0 ? l.px / l.prev - 1 : null;
}

/**
 * Quando a quantidade de ações já reflete um grupamento ou desdobramento (`q_k` = ações de antes ÷ ações de agora),
 * a cotação precisa ser da mesma base. O fechamento da base vem marcado pelo pipeline (cot[5] = 1: anterior ao
 * evento); a do dia e a digitada são comparadas com ele. Devolve o que multiplica as ações de hoje para a cotação
 * em uso: `q_k` se ela é da base antiga, 1 se já é da nova.
 */
function basis(e, ticker, q) {
  if (!ok(e.q_k) || e.q_k === 1 || !e.cot) return 1;
  const c = e.cot.find((x) => x[0] === ticker);
  if (!c || !c[5]) return 1;
  return isClose(q) ? e.q_k : basisFactor(q.px, c[2], e.q_k);
}

/**
 * Valor de mercado pela cotação média de 90 dias (R$ mil): a mesma receita do valor de mercado do pipeline, com a
 * média ponderada da B3 no lugar do fechamento. É a referência da alínea a do inciso II do art. 256 da Lei das S.A.
 * Só existe quando todas as classes da receita têm fechamento e média da B3.
 */
function cap90(e) {
  if (!e.capr || !e.b3s) return null;
  let total = 0;
  for (const [tk, mult] of e.capr) {
    const c = e.cot && e.cot.find((x) => x[0] === tk), st = e.b3s.get(tk);
    if (!c || c[6] !== 'b3' || !st || !(st.media90 > 0)) return null;
    total += st.media90 * mult * (c[5] && ok(e.q_k) ? e.q_k : 1);
  }
  return total / 1e3;
}

/**
 * Valor de mercado, valor da firma e múltiplos (valores em R$ mil).
 * Valor de mercado = Σ cotação × ações da classe, sem as ações em tesouraria; a receita (que código avalia que
 * quantidade) é montada aqui com as cotações disponíveis no momento — digitada, do dia ou o fechamento da base
 * (B3 ou, na falta, fim de mês da CVM) — pela mesma regra do pipeline (valor.js, capRecipe). Cotação anterior a um grupamento ou desdobramento multiplica a
 * quantidade anterior, nunca a nova (`pre` lista os códigos nessa situação). Valor da firma = valor de mercado +
 * dívida líquida + participação de não controladores; não se aplica a bancos e seguradoras. P/L usa o lucro dos
 * controladores e fica em branco quando a companhia não o informa e tem não controladores relevantes.
 * Papel sem negociação regular: `thinOut` lista os que ficaram fora da conta porque outra classe tem preço de mercado
 * (a cotação dela vale para todas as ações) e `thinUsed` os que entraram por falta de outro.
 */
export function valuation(e) {
  if (!e.tks.length) return null;
  const quotes = new Map(), used = new Map();
  for (const tk of e.tks) {
    const kind = classOf(tk);
    if (kind === 'BDR') continue;
    const q = quote(e, tk);
    if (!q || !ok(q.px) || q.px <= 0) continue;
    const fresh = q.src === 'manual' || (q.src === 'live' ? live.last != null && q.t >= live.last - LIVE_FRESH_MS
      : lastBase != null && daysBetween(q.dt, lastBase) <= FRESH_DAYS);
    // Desempate entre códigos da mesma classe: digitada, depois a do dia, depois o fechamento da B3 (pelo giro), depois o da CVM.
    const weight = q.src === 'manual' ? 3e15 : q.src === 'live' ? 1e12 + (q.volavg || 0) * q.px
      : q.src === 'b3' ? 1e6 + (q.giro || 0) : (q.fundos || 0);
    quotes.set(tk, { kind, weight, fresh, thin: !!q.thin });
    used.set(tk, q);
  }
  let r = quotes.size ? capRecipe(e.q_on, e.q_pn, e.acoes, e.tes, quotes, e.un) : null;
  // A receita do pipeline vale quando a montada aqui é só aproximação e ninguém digitou cotação (a digitada muda
  // quais classes têm preço, e a receita tem de ser a daqui).
  const typed = [...used.values()].some((q) => q.src === 'manual');
  if (e.capr && !typed && (!r || r.approx) && e.capr.every(([tk]) => used.has(tk))) r = { recipe: e.capr, approx: !!e.capx };
  if (!r) return null;
  const kinds = new Set(r.recipe.map(([tk]) => classOf(tk)));
  const thinUsed = r.recipe.map(([tk]) => tk).filter((tk) => quotes.get(tk)?.thin);
  const thinOut = r.recipe.length === 1 && !thinUsed.length
    ? [...quotes].filter(([tk, q]) => q.thin && !kinds.has(q.kind) && !r.recipe.some(([x]) => x === tk)).map(([tk]) => tk) : [];
  let cap = 0, dt = null, t = null, manual = false, nLive = 0, nB3 = 0;
  const recipe = [], pre = [];
  for (const [tk, mult] of r.recipe) {
    const q = used.get(tk);
    if (!q) return null;
    if (q.src === 'manual') manual = true;
    else {
      if (!dt || q.dt < dt) dt = q.dt;
      if (q.src === 'live') { nLive++; if (t == null || q.t < t) t = q.t; }
      if (q.src === 'b3') nB3++;
    }
    const k = basis(e, tk, q);
    if (k !== 1) pre.push(tk);
    recipe.push([tk, mult * k]);
    cap += q.px * mult * k;
  }
  cap /= 1e3;
  // 'misto' = parte do dia, parte de fechamento; 'fech' = fechamentos da B3 e da CVM misturados
  const src = manual ? 'manual' : nLive === recipe.length ? 'live' : nLive ? 'misto' : nB3 === recipe.length ? 'b3' : nB3 ? 'fech' : 'cvm';
  const ev = e.tpl === 'g' && ok(e.dl) ? cap + e.dl + (e.mino || 0) : null;
  const over = (a, b) => (a != null && ok(b) && b > 0 ? a / b : null);
  return {
    cap, ev, dt, t: src === 'live' ? t : null, manual, src, approx: r.approx, recipe, pre, thinOut, thinUsed,
    evrec: over(ev, e.rec), evebitda: over(ev, e.ebitda), evebit: over(ev, e.ebit),
    pl: over(cap, e.llc), pvp: over(cap, e.plc),
  };
}

/**
 * Código que representa a companhia nas tabelas: o primeiro da lista de códigos (o mais carregado pelos fundos) que
 * entra na conta do valor de mercado; sem valor de mercado, o primeiro da lista.
 */
export function mainTicker(e) {
  const recipe = e.v?.recipe;
  if (recipe) return e.tks.find((tk) => recipe.some(([r]) => r === tk)) || recipe[0][0];
  return e.tks[0] || null;
}

/** Recalcula os múltiplos depois de mudar cotações (digitadas ou do dia). */
export function revalue(idx, cds) {
  for (const e of cds ? cds.map((cd) => idx.byCd.get(cd)).filter(Boolean) : idx.list) e.v = valuation(e);
}

/** Busca por ticker, nome ou CNPJ. A lista já vem ordenada por receita, o que desempata. */
export function searchCompanies(idx, q, limit = 8) {
  const s = norm(q).trim();
  if (!s) return [];
  const d = digits(q);
  const out = [];
  const seen = new Set();
  const push = (e, rank) => { if (!seen.has(e.cd)) { seen.add(e.cd); out.push([rank + (e.sit === 'A' ? 0 : 5), e]); } };
  for (const e of idx.list) {
    if (e.kt.includes(s)) push(e, 0);
    else if (e.kt.some((t) => t.startsWith(s))) push(e, 1);
    else if (e.k.startsWith(s)) push(e, 2);
    else if (s.length >= 2 && e.k.includes(' ' + s)) push(e, 3);
    else if (s.length >= 3 && e.k.includes(s)) push(e, 4);
    else if (d.length >= 4 && (e.kc.startsWith(d) || String(e.cd) === d)) push(e, 2);
  }
  out.sort((a, b) => a[0] - b[0]);
  return out.slice(0, limit).map((x) => x[1]);
}

/** Detalhe de uma companhia (pacote empresa/pNNN.json). */
export async function company(cd) {
  const m = await meta();
  const n = m.contagens.pacotes;
  const pack = await load(`empresa/p${String(cd % n).padStart(3, '0')}`);
  return pack[String(cd)] ?? null;
}

/** Link de documento do sistema ENET da CVM a partir da forma compacta [protocolo, sequência, versão]. */
export function ipeUrl(link) {
  if (Array.isArray(link)) {
    return 'https://www.rad.cvm.gov.br/ENET/frmDownloadDocumento.aspx?Tela=ext&descTipo=IPE&CodigoInstituicao=1'
      + `&numProtocolo=${link[0]}&numSequencia=${link[1]}&numVersao=${link[2]}`;
  }
  return typeof link === 'string' && link.startsWith('https://') ? link : null;
}

/** Endereço público seguro para abrir em nova aba: só https (os links da CVM vêm em http, no mesmo servidor). */
export function https(url) {
  if (typeof url !== 'string') return null;
  let u = url.trim();
  if (!u) return null;
  if (/^http:\/\//i.test(u)) u = 'https://' + u.slice(7);
  else if (!/^https:\/\//i.test(u)) { if (/^[\w-]+(\.[\w-]+)+(\/\S*)?$/.test(u)) u = 'https://' + u; else return null; }
  try { return new URL(u).href; } catch { return null; }
}

export const TAGS = {
  aquisicao: 'Aquisição', alienacao: 'Alienação', fusao: 'Fusão ou incorporação', controle: 'Controle', opa: 'OPA',
  fechamento: 'Fechamento de capital', parceria: 'Parceria ou JV', cade: 'CADE', participacao: 'Participação relevante',
  reestruturacao: 'Reestruturação de dívida', capital: 'Captação', recompra: 'Recompra', proventos: 'Proventos',
  projecoes: 'Projeções', compra_participacao: 'Compra', venda_participacao: 'Venda',
};
export const CLASSES = {
  FR: 'Fato relevante', CM: 'Comunicado ao mercado', LAUDO: 'Laudo de avaliação', ACORDO: 'Acordo de acionistas',
  OPA: 'OPA', PART: 'Participação relevante',
};

// Documentos de emissores fora do índice (estrangeiros com BDR, registros antigos) trazem só o nome.
const named = (list, idx, nomes) => {
  for (const ev of list) { ev.e = idx.byCd.get(ev.cd) || null; ev.nome = ev.e ? ev.e.nome : title(nomes[ev.cd]) || `CVM ${ev.cd}`; }
  return list;
};

let eventsP;
export function events() {
  return (eventsP ??= Promise.all([load('eventos'), companies()]).then(([tbl, idx]) => named(objects(tbl), idx, tbl.nomes || {})));
}

let stakesP;
export function stakes() {
  return (stakesP ??= Promise.all([load('participacoes'), load('eventos'), companies()]).then(([tbl, ev, idx]) => named(objects(tbl), idx, ev.nomes || {})));
}

let dealsP;
/**
 * Atos de concentração notificados ao CADE. Cada operação leva as requerentes em `ps`
 * ({nome, papel: 1 compradora | 2 alvo | 0, grupo, pais, cd, raiz, gid}) e os índices por companhia aberta,
 * empresa fechada e gestora dizem em que operações cada uma aparece.
 */
export function deals() {
  return (dealsP ??= load('deals').then((tbl) => {
    const list = objects(tbl);
    const byCd = new Map(), byRaiz = new Map(), byGestora = new Map();
    const push = (m, key, d) => { const a = m.get(key); if (!a) m.set(key, [d]); else if (a[a.length - 1] !== d) a.push(d); };
    for (const d of list) {
      d.ps = (d.ps || []).map(([nome, papel, grupo, pais, cd, raiz, gid]) => ({ nome, papel, grupo: grupo || null, pais: pais || null, cd: cd || null, raiz: raiz || null, gid: gid || null }));
      d.div = d.div || [];
      d.partes = d.ps.map((p) => p.nome).join('; ');
      const compr = d.ps.filter((p) => p.papel === 1);
      d.compr = compr.map((p) => p.nome).join('; ');
      d.grupo = [...new Set(compr.map((p) => p.grupo).filter(Boolean))].join('; ');
      d.alvo = d.ps.filter((p) => p.papel === 2).map((p) => p.nome).join('; ');
      d.paises = [...new Set(d.ps.map((p) => p.pais).filter((x) => x && x !== 'Brasil'))];
      d.cds = [...new Set(d.ps.map((p) => p.cd).filter(Boolean))];
      d.k = norm(`${d.partes} ${d.ps.map((p) => p.grupo || '').join(' ')} ${d.setor || ''} ${d.num}`);
      d.ks = norm(d.setor || '');
      for (const p of d.ps) {
        if (p.cd) push(byCd, p.cd, d);
        if (p.raiz) push(byRaiz, p.raiz, d);
        if (p.gid) push(byGestora, gestoraSlug(p.gid), d);
      }
    }
    return { list, byCd, byRaiz, byGestora };
  }));
}

/** Identificador de gestora em forma aceita no endereço da página (letras, dígitos e hífens). */
export const gestoraSlug = (id) => String(id).normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase().replace(/[^a-z0-9]+/g, '-').replace(/^-|-$/g, '');

let fundsP;
export function funds() {
  return (fundsP ??= load('fundos').then((d) => {
    const fips = objects(d.fips), gestoras = objects(d.gestoras), historico = objects(d.historico);
    const byGestora = new Map();
    for (const f of fips) {
      f.k = norm(f.nome);
      if (!byGestora.has(f.gid)) byGestora.set(f.gid, []);
      byGestora.get(f.gid).push(f);
    }
    for (const g of gestoras) { g.k = norm(g.nome); g.slug = gestoraSlug(g.id); }
    return { fips, gestoras, historico, byGestora, gById: new Map(gestoras.map((g) => [g.id, g])), gBySlug: new Map(gestoras.map((g) => [g.slug, g])) };
  }));
}

let offersP;
export function offers() {
  return (offersP ??= Promise.all([load('ofertas'), companies()]).then(([d, idx]) => {
    const ofertas = objects(d.ofertas);
    for (const o of ofertas) { o.e = o.cd ? idx.byCd.get(o.cd) || null : null; o.k = norm(`${o.emissor} ${o.lider || ''}`); }
    return { ofertas, ranking: objects(d.ranking), volume: objects(d.volume) };
  }));
}

/* ------------------------------------------------------------------ macro e BNDES */

let macroP;
/**
 * Séries macroeconômicas: {series: [{id, nome, unidade, grupo, freq, fonte, pontos: [[aaaa-mm, valor]], ult?: [aaaa-mm-dd, valor]}],
 * byId, taxas, correntes}. `correntes` são os valores do dia: a última observação das séries diárias do Banco Central
 * (Selic, CDI, dólar, euro) ou, se elas não foram carregadas, as taxas da BrasilAPI.
 */
export function macro() {
  return (macroP ??= load('macro').then((m) => {
    const taxas = m.taxas || [];
    let correntes = m.series.filter((x) => x.ult).map((x) => ({ id: x.id, nome: x.nome, unidade: x.unidade, valor: x.ult[1], em: x.ult[0], fonte: x.fonte }));
    if (!correntes.length) correntes = taxas.map((t) => ({ id: String(t.nome).toLowerCase(), nome: t.nome, unidade: '% a.a.', valor: t.valor, em: t.em, fonte: 'BrasilAPI' }));
    return { series: m.series, byId: new Map(m.series.map((x) => [x.id, x])), taxas, correntes };
  }));
}

let bndesP;
/** Clientes do BNDES (por raiz do CNPJ), volume anual e a carteira da BNDESPAR. Valores em R$. */
export function bndes() {
  return (bndesP ??= Promise.all([load('bndes'), companies()]).then(([b, idx]) => {
    const link = (list) => { for (const x of list) x.e = x.cd != null ? idx.byCd.get(x.cd) || null : null; return list; };
    const clientes = link(objects(b.clientes));
    for (const c of clientes) c.k = norm(c.cliente);
    return { clientes, byRaiz: new Map(clientes.map((c) => [c.raiz, c])), anual: objects(b.anual), par: link(objects(b.par)),
      parFundos: objects(b.par_fundos), parDesemb: link(objects(b.par_desemb)), parAno: b.par_ano, fatias: b.fatias };
  }));
}

const CONTRATO = ['dt', 'contrato', 'valor', 'desembolsado', 'projeto', 'produto', 'forma', 'custo', 'juros', 'carencia', 'amortizacao', 'ativo', 'agente', 'inovacao', 'cnpj'];
/** Contratos do BNDES de uma empresa (raiz do CNPJ, 8 dígitos); lista vazia se não houver. */
export async function bndesContracts(raiz) {
  if (!(await has('bndes'))) return [];
  const b = await bndes();
  if (!b.byRaiz.has(raiz)) return [];
  const part = await load(`bndes/c${String(shard(raiz, b.fatias)).padStart(2, '0')}`);
  return (part[raiz] || []).map((r) => Object.fromEntries(CONTRATO.map((k, i) => [k, r[i]])));
}

/* ------------------------------------------------------------------ empresas fechadas (Receita) */

export const CONTROLE = { F: 'Fundo no quadro societário', E: 'Sócio no exterior', G: 'Sócia pessoa jurídica', P: 'Pessoas físicas',
  A: 'S.A. (acionistas fora do cadastro)', U: 'Estatal', C: 'Cooperativa' };
export const NATUREZA = { 2046: 'S.A. aberta', 2054: 'S.A. fechada', 2062: 'Ltda.', 2038: 'Economia mista', 2011: 'Empresa pública', 2143: 'Cooperativa',
  2178: 'Filial de estrangeira', 2232: 'Sociedade simples', 2240: 'Simples ltda.', 2305: 'Eireli', 2313: 'Eireli' };
// Holdings puras e sociedades que só administram imóveis próprios: donas de empresas, raramente o alvo.
const VEICULOS = new Set([6461100, 6462000, 6463800, 6810201, 6810202, 6810203]);
export const cnaeCode = (c) => { const s = String(c).padStart(7, '0'); return `${s.slice(0, 4)}-${s[4]}/${s.slice(5)}`; };

let privP;
/**
 * Índice das empresas fechadas. Cada item: r (raiz do CNPJ), n (razão social), f (nome fantasia), nj (natureza jurídica),
 * cap (capital social, R$), cnae, div (divisão CNAE), sec (seção), uf, mun, ano (fundação), fil (filiais ativas), ufs,
 * lr (lucro real), ct (controle), bn (BNDES contratado, R$), cd (código CVM), esp (situação especial), ns (sócios), veic.
 */
export function privadas() {
  return (privP ??= Promise.all([load('privadas'), load('cnae')]).then(([t, cnae]) => {
    const secOf = new Map();
    for (const [letra, , divs] of cnae.secoes) for (const d of divs) secOf.set(d, letra);
    const list = objects(t);
    const byRaiz = new Map();
    for (const p of list) {
      p.f = p.f || null; p.cap = p.cap || null; p.cnae = p.cnae || null; p.uf = p.uf || null; p.ano = p.ano || null;
      p.bn = p.bn || null; p.cd = p.cd || null; p.esp = p.esp || null; p.ct = p.ct || null;
      p.mun = p.m >= 0 ? t.municipios[p.m] : null;
      p.div = p.cnae ? String(p.cnae).padStart(7, '0').slice(0, 2) : null;
      p.sec = p.div ? secOf.get(p.div) || null : null;
      p.veic = VEICULOS.has(p.cnae);
      byRaiz.set(p.r, p);
    }
    let keyed = false;
    const keys = () => { if (!keyed) { for (const p of list) p.k = norm(p.f ? `${p.n} ${p.f}` : p.n); keyed = true; } };
    return {
      list, byRaiz, keys, cnae, secOf, naturezas: t.naturezas, qualificacoes: t.qualificacoes, paises: t.paises, fatias: t.fatias,
      snapshot: t.snapshot, cortes: t.cortes, sociosMax: t.socios_por_empresa,
      atividade: (code) => (code ? cnae.classes[String(code)] || null : null),
      divisao: (d) => (d ? cnae.divisoes[d] || null : null),
      /** Busca por nome, nome fantasia ou CNPJ (raiz); devolve os maiores por capital. */
      search(text, limit = 8) {
        const q = norm(text).trim(), dg = digits(text);
        if (q.length < 3 && dg.length < 8) return [];
        keys();
        const out = [];
        if (dg.length >= 8 && byRaiz.has(dg.slice(0, 8))) out.push(byRaiz.get(dg.slice(0, 8)));
        const words = q.split(/\s+/).filter(Boolean);
        if (words.length) for (const p of list) { if (words.every((w) => p.k.includes(w))) { out.push(p); if (out.length >= limit) break; } }
        return out.slice(0, limit);
      },
    };
  }));
}

/** Detalhe de uma empresa fechada: {c: CNPJ da matriz, s: [CNAEs secundários], q: [sócios]}. */
export async function privadaDetail(raiz) {
  const ix = await privadas();
  const part = await load(`privadas/s${String(shard(raiz, ix.fatias)).padStart(3, '0')}`);
  const d = part[raiz];
  if (!d) return null;
  return { cnpj: d.c, secundarios: d.s, socios: d.q.map((q) => ({ nome: q[0], tipo: q[1], raiz: q[2] || null, qualif: q[3] || null, desde: q[4] || null,
    pais: q[5] ? ix.paises[String(q[5])] || null : null, fundo: !!q[6] })) };
}

let invP;
/** Em que empresas do universo cada pessoa jurídica é sócia: Map(raiz da sócia → {nome, raizes}). */
export function privadaInv() {
  return (invP ??= load('privadas/inv').then((o) => new Map(Object.entries(o).map(([k, v]) => [k, { nome: v[0], raizes: v[1] }]))));
}
