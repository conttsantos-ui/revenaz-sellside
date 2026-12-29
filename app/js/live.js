// Cotações do dia. A página lê, pelo conector Google Sheets de quem a abre, uma planilha cujas fórmulas
// GOOGLEFINANCE trazem a B3 com atraso (15 minutos). Nada disso passa pelos arquivos do terminal: os preços vêm
// da conta Google de cada pessoa, na hora, e valem enquanto a página está aberta. Sem o conector, o terminal
// segue com as cotações de fim de mês da CVM e com as digitadas.
import { use, list } from './caps.js';
import * as S from './store.js';
import * as F from './fmt.js';
import { parseQuoteSheet, sheetId } from './valor.js';

const SERVER = 'Google Sheets', TOOL = 'get_values', RANGE = 'cotacoes!A1:Q1000';
const POLL_MS = 60_000, STALE_MS = 45_000, GC_MS = 600_000;

/**
 * phase: 'idle' (ainda não se sabe), 'unavailable' (esta visualização não tem conectores), 'off', 'starting', 'on', 'error'.
 * error: { code, text, askAgain } quando phase = 'error'; warn: texto de falha passageira com os últimos preços mantidos.
 */
export const state = { phase: 'idle', planilha: null, error: null, warn: null };

const subs = new Set();
export function subscribe(cb) { subs.add(cb); return () => subs.delete(cb); }
const emit = (why) => { for (const cb of subs) { try { cb(why); } catch (e) { console.error(e); } } };

const config = list('config');
let mcp = null, stopWatch = null, started = false, retried = false, quiet = false, lastMark = null;

const TEXT = {
  needs_reauth: 'O Google Sheets pede que você entre de novo. Reconecte-o nas configurações de conectores do Claude e ligue outra vez.',
  server_not_connected: 'O conector Google Sheets não está ligado na sua conta do Claude. Ligue-o em Configurações, Conectores, e tente de novo.',
  server_not_found: 'O conector Google Sheets não está ligado na sua conta do Claude. Ligue-o em Configurações, Conectores, e tente de novo.',
  selection_required: 'O conector Google Sheets pede uma escolha sua antes de responder. Abra-o nas configurações do Claude e ligue de novo.',
  not_in_manifest: 'Esta página não tem a sua permissão para ler o Google Sheets. Se você recusou o pedido, ligue de novo para refazê-lo.',
  blocked_by_policy: 'A leitura do Google Sheets não está disponível para você nesta página.',
  self_only: 'A leitura do Google Sheets só está disponível para quem é dono da página.',
  not_granted: 'As cotações do dia não estão liberadas nesta visualização.',
  capability_disabled: 'As cotações do dia não estão disponíveis nesta visualização.',
  capability_removed: 'As cotações do dia deixaram de estar disponíveis nesta página. Recarregue para confirmar.',
  approval_required: 'O Claude pede a sua aprovação antes de ler a planilha.',
  consent_required: 'O Claude pede a sua autorização para esta página usar o Google Sheets.',
  tool_error: 'O Google não entregou a planilha. Confira o link, se a aba se chama cotacoes e se a sua conta Google tem acesso a ela.',
  bad_request: 'O pedido de leitura foi recusado. Confira o link da planilha.',
  response_too_large: 'A planilha devolveu mais dados do que cabem numa leitura. Reduza a lista de códigos.',
  user_changed: 'A conta em uso mudou. Recarregue a página.',
  formato: 'A aba cotacoes não tem as colunas esperadas (codigo e preco na primeira linha). Use o modelo em Fontes e método.',
  sem_precos: 'A planilha respondeu, mas sem nenhum preço. As fórmulas podem estar carregando: tente de novo em um minuto.',
  sem_planilha: 'Informe o link da planilha de cotações.',
};
const TRANSIENT = new Set(['server_unavailable', 'upstream_error', 'rate_limited', 'cancelled', 'transform_error']);
const RETRACT = new Set(['needs_reauth', 'server_not_connected', 'server_not_found', 'not_in_manifest', 'blocked_by_policy', 'self_only',
  'not_granted', 'capability_disabled', 'capability_removed', 'user_changed']);

/** Procura a matriz `values` na resposta do conector, venha ela como objeto, texto JSON ou bloco de texto. */
function matrix(result) {
  const from = (x, depth = 0) => {
    if (x == null || depth > 3) return null;
    if (typeof x === 'string') { try { return from(JSON.parse(x), depth + 1); } catch { return null; } }
    if (typeof x !== 'object') return null;
    if (Array.isArray(x.values) && (x.values.length === 0 || Array.isArray(x.values[0]))) return x.values;
    return from(x.content, depth + 1) || from(x.result, depth + 1) || from(x.data, depth + 1);
  };
  let v = from(result?.payload);
  if (!v && Array.isArray(result?.content)) for (const b of result.content) { v = b && typeof b.text === 'string' ? from(b.text) : null; if (v) break; }
  return v;
}

function clearLive() {
  lastMark = null;
  S.live.rows = new Map();
  S.live.last = S.live.delay = S.live.calc = S.live.at = null;
}

async function apply(why) {
  try { S.revalue(await S.companies()); } catch (e) { console.error(e); }
  emit(why);
}

function accept(result) {
  const values = matrix(result);
  const parsed = values ? parseQuoteSheet(values) : null;
  if (!parsed || parsed.problems.includes('cabecalho') || parsed.problems.includes('vazia')) return fail({ code: 'formato' });
  if (!parsed.rows.size) {
    // Planilha recém-aberta: as fórmulas ainda carregam. Mantém o que havia e avisa.
    if (S.live.rows.size) { state.warn = TEXT.sem_precos; emit('warn'); return true; }
    return fail({ code: 'sem_precos' });
  }
  // Mesmos preços da leitura anterior (pregão fechado, por exemplo): só a hora da leitura muda, nada é redesenhado.
  let mark = parsed.rows.size;
  for (const [tk, q] of parsed.rows) mark = (mark * 31 + Math.round(q.px * 100) + (q.t % 86400e3) / 1e3 + tk.charCodeAt(3)) % 2147483647;
  const same = state.phase === 'on' && mark === lastMark && parsed.last === S.live.last;
  lastMark = mark;
  S.live.rows = parsed.rows;
  S.live.last = parsed.last;
  S.live.delay = parsed.delay;
  S.live.calc = parsed.calc;
  // Resultado servido do cache traz quando foi produzido; sem a marca, acabou de ser lido.
  S.live.at = result?.cache?.storedAt ?? Date.now();
  state.phase = 'on';
  state.error = null;
  state.warn = null;
  retried = false;
  if (same) emit('same'); else apply('data');
  return true;
}

function fail(err) {
  const code = err?.code || 'upstream_error';
  if (quiet) { state.phase = 'off'; state.error = null; emit('phase'); return false; } // religar sozinho não deu: espera o clique
  if (TRANSIENT.has(code) && S.live.rows.size) {
    // Falha passageira: os últimos preços lidos continuam na tela; a próxima leitura corrige.
    state.warn = code === 'rate_limited' ? 'Muitas leituras seguidas; a próxima sai em instantes.' : 'O Google Sheets não respondeu agora. Os últimos preços lidos continuam valendo.';
    emit('warn');
    return false;
  }
  if (code === 'held_export' && err?.message) state.error = { code, text: String(err.message).slice(0, 300) };
  else if (TRANSIENT.has(code)) state.error = { code, text: 'O Google Sheets não respondeu agora. Tente de novo em instantes.', askAgain: true };
  else state.error = { code, text: TEXT[code] || 'Não foi possível ler a planilha agora. Tente de novo em instantes.', askAgain: code === 'approval_required' || code === 'consent_required' || code === 'sem_precos' };
  if (RETRACT.has(code) || !S.live.rows.size) { if (stopWatch) { stopWatch(); stopWatch = null; } }
  const had = S.live.rows.size > 0;
  if (RETRACT.has(code) || code === 'formato') clearLive();
  state.phase = 'error';
  if (had && !S.live.rows.size) apply('error'); else emit('error');
  return false;
}

const input = (id) => ({ spreadsheetId: id, range: RANGE });

function watch(id) {
  if (stopWatch) { stopWatch(); stopWatch = null; }
  let off = null;
  off = mcp.watchTool(SERVER, TOOL, input(id), (ev) => {
    if (stopWatch !== off) return;
    if (ev.type === 'data') accept(ev.result);
    else if (ev.error?.code === 'approval_required' && S.live.rows.size) { state.warn = 'A atualização automática pede aprovação a cada leitura. Use Atualizar agora.'; emit('warn'); }
    else fail(ev.error);
  }, { cache: { staleTime: STALE_MS, gcTime: GC_MS }, refetchInterval: POLL_MS });
  stopWatch = off;
}

/** Uma leitura. `fresh` ignora o que estiver guardado e busca de novo na planilha. */
async function read(id, fresh = false) {
  const options = { cache: { staleTime: STALE_MS, gcTime: GC_MS, ...(fresh ? { refresh: true } : {}) } };
  try {
    return accept(await mcp.callTool(SERVER, TOOL, input(id), options));
  } catch (err) {
    if (err?.retryable && !retried) {
      retried = true; // uma nova tentativa, e só uma, quando a própria falha diz que vale repetir
      await new Promise((r) => setTimeout(r, Math.min(err.retryAfterMs ?? 1500 + Math.random() * 1500, 8000)));
      try { return accept(await mcp.callTool(SERVER, TOOL, input(id), options)); } catch (again) { return fail(again); }
    }
    return fail(err);
  }
}

/** Liga as cotações do dia. Chamar a partir de um clique: a primeira leitura pede a sua autorização. */
export async function turnOn(text) {
  mcp = mcp || await use('mcp');
  if (!mcp) { state.phase = 'unavailable'; emit('phase'); return false; }
  const id = sheetId(text) || state.planilha;
  if (!id) { state.phase = 'error'; state.error = { code: 'sem_planilha', text: TEXT.sem_planilha }; emit('error'); return false; }
  state.planilha = id;
  state.phase = 'starting';
  state.error = null;
  retried = false;
  emit('phase');
  const done = await read(id);
  if (done) {
    config.put('cotacoes', { planilha: id, ativo: true });
    watch(id);
  }
  return done;
}

/** Lê de novo agora (um clique). */
export async function refreshNow() {
  if (!mcp || !state.planilha) return false;
  retried = false;
  const done = await read(state.planilha, true);
  if (done && !stopWatch) watch(state.planilha);
  return done;
}

export function turnOff() {
  if (stopWatch) { stopWatch(); stopWatch = null; }
  const had = S.live.rows.size > 0;
  clearLive();
  state.phase = mcp ? 'off' : 'unavailable';
  state.error = null;
  state.warn = null;
  if (state.planilha) config.put('cotacoes', { planilha: state.planilha, ativo: false });
  if (had) apply('off'); else emit('phase');
}

/**
 * Ao abrir a página: descobre se há conectores nesta visualização, lê a planilha guardada e, se as cotações
 * estavam ligadas e o conector já foi autorizado, religa sem perguntar nada. Fora disso espera o clique.
 */
export async function init() {
  if (started) return;
  started = true;
  mcp = await use('mcp');
  if (!mcp) { state.phase = 'unavailable'; emit('phase'); return; }
  state.phase = 'off';
  emit('phase');
  let resumed = false;
  config.onChange(async (l) => {
    if (!l.ready) return;
    const saved = l.get('cotacoes');
    if (saved && sheetId(saved.planilha) && !state.planilha) { state.planilha = sheetId(saved.planilha); emit('phase'); }
    if (resumed || !saved || !saved.ativo || !state.planilha || state.phase !== 'off') return;
    resumed = true;
    try {
      const { servers } = await mcp.listTools(SERVER);
      const srv = (servers || []).find((x) => x.server === SERVER);
      if (!srv || srv.authStatus !== 'connected' || state.phase !== 'off') return;
      state.phase = 'starting';
      emit('phase');
      quiet = true;
      const done = await read(state.planilha);
      quiet = false;
      if (done) watch(state.planilha);
    } catch { quiet = false; /* fica desligado até o clique */ }
  });
}

/** Frase sobre as cotações em uso, para notas de fonte. `cobertura` vem de meta.json. */
export function stamp(cobertura) {
  const lv = S.live, b3 = cobertura.cotacao_b3;
  if (state.phase === 'on' && lv.last != null) {
    return `Cotações do pregão de ${F.date(F.spDay(lv.last))}, último negócio às ${F.hm(lv.last)}`
      + (lv.delay ? `, com atraso de ${lv.delay} minutos` : '') + ' (Google Finance, pela sua planilha); onde não há negócio recente vale o fechamento de '
      + (b3 ? `${F.date(b3)} da B3` : `${F.date(cobertura.cotacao)} da CVM`);
  }
  return closeStamp(cobertura);
}

/** Frase sobre os fechamentos da base: o oficial da B3 quando o arquivo dela foi carregado, senão o de fim de mês da CVM. */
export function closeStamp(cobertura) {
  return cobertura.cotacao_b3 ? `Cotações de fechamento de ${F.date(cobertura.cotacao_b3)} (B3, fechamento oficial do pregão; papel sem negócio em cem dias usa o fim de mês da CVM)`
    : `Cotações de fechamento de ${F.date(cobertura.cotacao)} (CVM, carteiras de fundos)`;
}

/** De onde vem o valor de mercado de uma companhia (`v` = store.valuation), em uma frase com ponto final. */
export function sourceNote(v) {
  if (!v) return '';
  if (v.manual) return 'Com cotação digitada por você. ';
  if (v.src === 'live') return `Último negócio de ${F.dhm(v.t)}${S.live.delay ? `, com atraso de ${S.live.delay} minutos` : ''} (Google Finance, pela sua planilha). `;
  if (v.src === 'misto') return `Parte das classes pelo pregão do dia, parte pelo fechamento de ${F.date(v.dt)}. `;
  if (v.src === 'b3') return `Fechamento oficial de ${F.date(v.dt)} (B3). `;
  if (v.src === 'fech') return `Fechamento da B3 e, na classe sem negócio recente, preço de fim de mês das carteiras de fundos (CVM); a cotação mais antiga é de ${F.date(v.dt)}. `;
  return `Cotações de fechamento de ${F.date(v.dt)} (CVM, carteiras de fundos). `;
}

/** As cotações do dia estão ligadas e com preços? */
export const isOn = () => state.phase === 'on' && S.live.rows.size > 0;
