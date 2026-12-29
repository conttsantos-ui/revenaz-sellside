// Recursos que dependem de onde o terminal está aberto.
// No claude.ai: listas privadas por pessoa (db + user), salvar arquivo (downloads) e perguntas ao Claude (sample).
// Aberto localmente: listas no navegador (localStorage) e download direto. Cada recurso pode faltar; a página segue sem ele.
import { toast, matrixToTSV, copyText, h } from './ui.js';
import { workbook } from './xlsx.js';

const used = new Map();
export const hosted = () => !!(window.claude && typeof window.claude.use === 'function');

/** Namespace de uma capacidade, ou null. Nunca rejeita. */
export function use(name) {
  if (!used.has(name)) {
    used.set(name, hosted() ? Promise.resolve().then(() => window.claude.use(name)).catch(() => null) : Promise.resolve(null));
  }
  return used.get(name);
}

/* ------------------------------------------------------------------ listas persistentes */

let backendP;
/** Onde as listas ficam: { mode: 'remote', db, uid } ou { mode: 'local' }. */
export function backend() {
  return (backendP ??= (async () => {
    if (!hosted()) return { mode: 'local' };
    const [db, user] = await Promise.all([use('db'), use('user')]);
    if (!db || !user) return { mode: 'local' };
    let uid = null;
    try { uid = await user.id(); } catch { uid = null; }
    return uid ? { mode: 'remote', db, uid } : { mode: 'local' };
  })());
}

const mem = new Map();
function lsRead(key) {
  try { const v = localStorage.getItem(key); return v ? JSON.parse(v) : {}; } catch { return mem.get(key) || {}; }
}
function lsWrite(key, obj) {
  mem.set(key, obj);
  try { localStorage.setItem(key, JSON.stringify(obj)); } catch { /* só memória */ }
}

/**
 * Lista de documentos pequenos (favoritos, mandatos, compradores, notas…), um documento por item.
 * No claude.ai cada pessoa tem a sua, invisível para as demais — inclusive para quem é dono da página.
 */
export class List {
  constructor(name) {
    this.name = name;
    this.items = new Map();
    this.ready = false;   // já chegou a primeira leitura confiável
    this.slow = false;    // passou de 10 s sem resposta
    this.error = null;
    this.mode = null;
    this.subs = new Set();
    this.queue = new Map();
    this.started = false;
  }

  start() {
    if (this.started) return;
    this.started = true;
    backend().then((b) => {
      this.mode = b.mode;
      if (b.mode === 'local') {
        const all = lsRead('rvz:list:' + this.name);
        for (const [id, v] of Object.entries(all)) this.items.set(id, v);
        this.ready = true;
        this.emit();
        return;
      }
      this.col = b.db.collection(`data/users/${b.uid}/lists/${this.name}`);
      const timer = setTimeout(() => { if (!this.ready) { this.slow = true; this.emit(); } }, 10_000);
      this.col.onSnapshot((snap) => {
        const next = new Map();
        for (const d of snap.docs) if (d.exists) next.set(d.id, { ...d.data() });
        this.items = next;
        if (!snap.metadata.fromCache) { clearTimeout(timer); this.ready = true; this.slow = false; }
        this.emit();
      }, (e) => {
        clearTimeout(timer);
        this.error = e?.code || 'unavailable';
        this.ready = true;
        this.emit();
      });
    });
  }

  emit() { for (const cb of this.subs) { try { cb(this); } catch (e) { console.error(e); } } }

  /** Avisa a cada mudança; chama uma vez de imediato se já houver dados. */
  onChange(cb) {
    this.start();
    this.subs.add(cb);
    if (this.ready || this.items.size) cb(this);
    return () => this.subs.delete(cb);
  }

  values() { return [...this.items.entries()].map(([id, v]) => ({ id, ...v })); }
  get(id) { const v = this.items.get(id); return v ? { id, ...v } : null; }
  has(id) { return this.items.has(id); }

  // Uma gravação por vez em cada documento.
  chain(id, fn) {
    const prev = this.queue.get(id) || Promise.resolve();
    const next = prev.catch(() => {}).then(fn);
    this.queue.set(id, next);
    return next;
  }

  async put(id, data) {
    this.start();
    const b = await backend();
    const body = JSON.parse(JSON.stringify(data));
    delete body.id;
    this.items.set(id, body);
    this.emit();
    if (b.mode === 'local') { lsWrite('rvz:list:' + this.name, Object.fromEntries(this.items)); return true; }
    try { await this.chain(id, () => this.col.doc(id).set(body)); return true; } catch (e) { this.fail(e); return false; }
  }

  async remove(id) {
    this.start();
    const b = await backend();
    this.items.delete(id);
    this.emit();
    if (b.mode === 'local') { lsWrite('rvz:list:' + this.name, Object.fromEntries(this.items)); return true; }
    try { await this.chain(id, () => this.col.doc(id).delete()); return true; } catch (e) { this.fail(e); return false; }
  }

  fail(e) {
    const code = e?.code;
    toast(code === 'quota_exceeded' ? 'O armazenamento desta página está cheio; apague itens antigos para salvar novos.'
      : code === 'invalid_argument' ? 'Seu nível de acesso a esta página não permite salvar.'
        : 'Não foi possível salvar agora. A alteração vale só para esta sessão.');
  }
}

const lists = new Map();
export function list(name) {
  if (!lists.has(name)) lists.set(name, new List(name));
  return lists.get(name);
}
export const newId = (p = 'i') => p + Date.now().toString(36) + Math.random().toString(36).slice(2, 6);

/** Frase curta sobre onde as listas ficam guardadas, para mostrar junto delas. */
export async function storageNote() {
  const b = await backend();
  return b.mode === 'remote' ? 'Salvo na sua conta; só você vê.' : 'Salvo neste navegador.';
}

/* ------------------------------------------------------------------ exportação */

export async function saveFile(filename, data) {
  if (!hosted()) {
    const blob = data instanceof Blob ? data : new Blob([data]);
    const a = h('a', { href: URL.createObjectURL(blob), download: filename });
    document.body.append(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(a.href), 10_000);
    return true;
  }
  const dl = await use('downloads');
  if (!dl) { toast('Salvar arquivo não está disponível aqui. Use Copiar e cole no Excel.'); return false; }
  try {
    await dl.save({ filename, data });
    return true;
  } catch (e) {
    const code = e?.code;
    if (code === 'declined') return false;
    toast(code === 'rate_limited' ? 'Já há um pedido de download aberto. Responda a ele e tente de novo.'
      : code === 'extension_not_enabled' || code === 'rejected_extension' ? 'Este formato de arquivo não está liberado aqui. Use Copiar e cole no Excel.'
        : 'Não foi possível salvar o arquivo aqui. Use Copiar e cole no Excel.');
    return false;
  }
}

const slug = (s) => String(s).normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/[^A-Za-z0-9]+/g, '-').replace(/^-|-$/g, '').toLowerCase().slice(0, 60) || 'tabela';

/** Botões "Copiar" e "Excel" para uma tabela. `get()` devolve { matrix, kinds, name, notes }. */
export function exportButtons(get) {
  const copy = h('button', { class: 'btn', type: 'button', title: 'Copiar a tabela para colar no Excel',
    onclick: () => { const d = get(); copyText(matrixToTSV(d.matrix), `${Math.max(0, d.matrix.length - 1).toLocaleString('pt-BR')} linhas copiadas.`); } }, 'Copiar');
  const xl = h('button', { class: 'btn', type: 'button', title: 'Salvar a tabela como planilha',
    onclick: async () => {
      const d = get();
      const stamp = new Date().toISOString().slice(0, 10);
      const ok = await saveFile(`${slug(d.name)}-${stamp}.xlsx`, workbook({ matrix: d.matrix, kinds: d.kinds, rowKinds: d.rowKinds, sheet: d.name, notes: d.notes || [] }));
      if (ok) toast('Planilha gerada.');
    } }, 'Excel');
  use('downloads'); // resolve antes do primeiro clique
  return [copy, xl];
}
