// Formatação no padrão de material de banco de investimento brasileiro:
// separador de milhar com ponto, negativos entre parênteses, traço para "não disponível", "x" em múltiplos.

const nf = (d) => new Intl.NumberFormat('pt-BR', { minimumFractionDigits: d, maximumFractionDigits: d });
const NF = [nf(0), nf(1), nf(2), nf(3), nf(4)];
const MESES = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];

export const DASH = '–';

// Preferência de unidade monetária das tabelas (os dados chegam em R$ mil).
export const prefs = { unit: 'mi' };
const DIV = { mil: 1, mi: 1e3, bi: 1e6 };
const UNIT_DEC = { mil: 0, mi: 1, bi: 2 };
export const unitLabel = () => ({ mil: 'R$ mil', mi: 'R$ milhões', bi: 'R$ bilhões' })[prefs.unit];
export const unitShort = () => ({ mil: 'R$ mil', mi: 'R$ mi', bi: 'R$ bi' })[prefs.unit];

export const ok = (x) => x != null && Number.isFinite(x);

export function num(x, dec = 0) {
  if (!ok(x)) return DASH;
  const s = NF[dec].format(Math.abs(x));
  return x < 0 && Number(s.replace(/\D/g, '')) !== 0 ? `(${s})` : s;
}

/** Valor em R$ mil → unidade escolhida. */
export function money(vMil, dec) {
  if (!ok(vMil)) return DASH;
  return num(vMil / DIV[prefs.unit], dec ?? UNIT_DEC[prefs.unit]);
}

/** Razão (0,123) → "12,3%". */
export function pct(x, dec = 1) {
  if (!ok(x)) return DASH;
  const s = NF[dec].format(Math.abs(x * 100)) + '%';
  return x < 0 && Number(s.replace(/\D/g, '')) !== 0 ? `(${s})` : s;
}

/** Variação com sinal explícito: "+12,3%" / "(4,0%)". */
export function delta(x, dec = 1) {
  if (!ok(x)) return DASH;
  return x > 0 ? '+' + NF[dec].format(x * 100) + '%' : pct(x, dec);
}

/** Múltiplo: "8,5x"; negativo ou sem sentido vira "n.s.". */
export function mult(x, dec = 1) {
  if (x == null) return DASH;
  if (!Number.isFinite(x) || x < 0) return 'n.s.';
  if (x >= 1000) return 'n.s.';
  return NF[dec].format(x) + 'x';
}

/** Alavancagem (dívida líquida / EBITDA): caixa maior que a dívida vira "caixa líq.". */
export function lev(x, dec = 1) {
  if (x == null) return DASH;
  if (!Number.isFinite(x)) return 'n.s.';
  return x < 0 ? 'caixa líq.' : mult(x, dec);
}

/** Valor em reais → texto curto: "R$ 1,2 bi", "R$ 350 mi", "R$ 80 mil". */
export function brl(v, withSymbol = true) {
  if (!ok(v)) return DASH;
  const a = Math.abs(v);
  let s;
  if (a >= 1e12) s = NF[2].format(a / 1e12) + ' tri';
  else if (a >= 1e9) s = NF[a >= 1e10 ? 1 : 2].format(a / 1e9) + ' bi';
  else if (a >= 1e6) s = NF[a >= 1e8 ? 0 : 1].format(a / 1e6) + ' mi';
  else if (a >= 1e3) s = NF[0].format(a / 1e3) + ' mil';
  else s = NF[0].format(a);
  s = (withSymbol ? 'R$ ' : '') + s;
  return v < 0 ? `(${s})` : s;
}
/** Valor em R$ mil → texto curto. */
export const brlMil = (vMil, withSymbol = true) => (ok(vMil) ? brl(vMil * 1e3, withSymbol) : DASH);

/** Rótulo de eixo sem símbolo: 1,5 bi / 300 mi. */
export function axis(v) {
  const a = Math.abs(v);
  if (a === 0) return '0';
  let s;
  if (a >= 1e12) s = trim(a / 1e12) + ' tri';
  else if (a >= 1e9) s = trim(a / 1e9) + ' bi';
  else if (a >= 1e6) s = trim(a / 1e6) + ' mi';
  else if (a >= 1e3) s = trim(a / 1e3) + ' mil';
  else s = trim(a);
  return v < 0 ? '-' + s : s;
}
function trim(x) {
  return NF[x >= 100 || Number.isInteger(x) ? 0 : x >= 10 ? 1 : 2].format(x).replace(/,0+$/, '').replace(/(,\d*?)0+$/, '$1');
}

export function int(x) { return ok(x) ? NF[0].format(x) : DASH; }

/** Texto digitado → número. Aceita "1.234,5", "1234,5", "46.98" e "(12,3)". */
export function parse(text) {
  const raw = String(text ?? '').trim();
  let t = raw.replace(/[^\d.,-]/g, '');
  if (!t || !/\d/.test(t)) return null;
  if (t.includes(',')) t = t.replace(/\./g, '').replace(',', '.');
  else if ((t.match(/\./g) || []).length > 1 || /\.\d{3}$/.test(t)) t = t.replace(/\./g, '');
  const x = parseFloat(t);
  if (!Number.isFinite(x)) return null;
  return /^\(.*\)$/.test(raw) ? -Math.abs(x) : x;
}

export function date(iso) {
  if (!iso) return DASH;
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}`;
}
export function dshort(iso) {
  if (!iso) return DASH;
  return `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}`;
}
export function mon(iso) {
  if (!iso) return DASH;
  return `${MESES[+iso.slice(5, 7) - 1]}/${iso.slice(2, 4)}`;
}
export function quarter(iso) {
  if (!iso) return DASH;
  return `${Math.ceil(+iso.slice(5, 7) / 3)}T${iso.slice(2, 4)}`;
}
/** Exercício social: "2025" ou "mar/25" quando não fecha em dezembro. */
export function fy(iso, meses) {
  if (!iso) return DASH;
  const base = iso.slice(5, 7) === '12' ? iso.slice(0, 4) : mon(iso);
  return meses && meses !== 12 ? `${base} (${meses}m)` : base;
}
export const year = (iso) => (iso ? iso.slice(0, 4) : DASH);

export function cnpj(v) {
  const d = String(v ?? '').replace(/\D/g, '');
  if (d.length !== 14) return v || DASH;
  return `${d.slice(0, 2)}.${d.slice(2, 5)}.${d.slice(5, 8)}/${d.slice(8, 12)}-${d.slice(12)}`;
}
export const digits = (v) => String(v ?? '').replace(/\D/g, '');

export function norm(s) {
  return String(s ?? '').normalize('NFD').replace(/[\u0300-\u036f]/g, '').toLowerCase();
}

export function plural(n, um, varios) { return `${int(n)} ${n === 1 ? um : varios}`; }
/** Enumeração em português: "a", "a e b", "a, b e c". */
export function enumera(parts) {
  return parts.length <= 1 ? (parts[0] ?? '') : `${parts.slice(0, -1).join(', ')} e ${parts[parts.length - 1]}`;
}

/** "PETRÓLEO BRASILEIRO S.A." → "Petróleo Brasileiro S.A." (bases públicas vêm em maiúsculas). */
const MINUSCULAS = new Set(['de', 'da', 'do', 'das', 'dos', 'e', 'em', 'para', 'com', 'a', 'o', 'por', 'no', 'na']);
const SIGLAS = /^(s\.?a\.?|s\/a|ltda\.?|fip|fii|fidc|fiagro|me|epp|eireli|cia\.?|ii|iii|iv|vi|vii|viii|ix|xi|xii|btg|xp|bb|bba|bbi|ubs|hsbc|bnp|abc|bmg|brb|bv|cef|dtvm|ccvm|ctvm|cctvm|bndes|bndespar|cvm|cade|rj|sp|mg|rs|pr|sc|ba|pe|ce|df|go|es|usa|llc|lp|inc\.?|n\.?v\.?|plc|ag|gmbh|spa|bv|sarl)$/i;
export function title(s) {
  if (!s) return '';
  if (s !== s.toUpperCase()) return s;
  return s.toLowerCase().split(/(\s+|-|\/|\(|\))/).map((w, i) => {
    if (!w.trim() || w === '-' || w === '/' || w === '(' || w === ')') return w;
    if (SIGLAS.test(w)) return w.toUpperCase();
    if (i > 0 && MINUSCULAS.has(w)) return w;
    return w.charAt(0).toUpperCase() + w.slice(1);
  }).join('').replace(/\bS a\b/g, 'S.A.').replace(/\bS\/a\b/g, 'S/A').replace(/\bdo para\b/g, 'do Para');
}

export const sum = (a) => a.reduce((s, x) => s + (ok(x) ? x : 0), 0);

/** Estatísticas de uma coluna de comps (ignora vazios). */
export function stats(values) {
  const v = values.filter(ok).sort((a, b) => a - b);
  if (!v.length) return null;
  const q = (p) => {
    const i = (v.length - 1) * p, lo = Math.floor(i), hi = Math.ceil(i);
    return v[lo] + (v[hi] - v[lo]) * (i - lo);
  };
  return { n: v.length, min: v[0], q1: q(0.25), med: q(0.5), mean: v.reduce((s, x) => s + x, 0) / v.length, q3: q(0.75), max: v[v.length - 1] };
}

/* ------------------------------------------------------------------ instantes (cotações do dia), no fuso de São Paulo */

const SP = 'America/Sao_Paulo';
const HM = new Intl.DateTimeFormat('pt-BR', { timeZone: SP, hour: '2-digit', minute: '2-digit', hourCycle: 'h23' });
const DM = new Intl.DateTimeFormat('pt-BR', { timeZone: SP, day: '2-digit', month: '2-digit' });
const YMD = new Intl.DateTimeFormat('en-CA', { timeZone: SP, year: 'numeric', month: '2-digit', day: '2-digit' });

/** Hora e minuto: 17:13. */
export const hm = (ms) => (ok(ms) ? HM.format(new Date(ms)) : DASH);
/** Dia (aaaa-mm-dd) em São Paulo. */
export const spDay = (ms) => (ok(ms) ? YMD.format(new Date(ms)) : null);
/** Dia e hora curtos: "hoje 17:13" quando o instante é de hoje, senão "29/12 17:13". */
export function dhm(ms) {
  if (!ok(ms)) return DASH;
  return (spDay(ms) === spDay(Date.now()) ? 'hoje' : DM.format(new Date(ms))) + ' ' + hm(ms);
}
