// Mandatos e listas de compradores: o modelo que as telas compartilham.
// Cada mandato e cada comprador é um documento pequeno nas listas privadas de quem usa o terminal.
import { list, newId } from './caps.js';
import { h, popover, toast } from './ui.js';

export const STATUS = [['novo', 'A contatar'], ['contato', 'Contatado'], ['nda', 'NDA assinado'], ['analise', 'Em análise'], ['proposta', 'Proposta'], ['declinou', 'Declinou']];
export const STATUS_LABEL = Object.fromEntries(STATUS);
export const TIPO_LABEL = { cvm: 'Companhia aberta', privada: 'Empresa fechada', gestora: 'Gestora de fundos', livre: 'Incluído à mão' };

export const mandatos = () => list('mandatos');
export const compradores = () => list('compradores');
const today = () => new Date().toISOString().slice(0, 10);
const safe = (x) => String(x).replace(/[^A-Za-z0-9]/g, '');
export const buyerId = (mid, tipo, ref) => `${mid}_${tipo}_${safe(ref)}`;

/** Cria um mandato e devolve o id. `alvo` descreve a empresa à venda, se já houver uma. */
export function createMandate({ nome, alvo = null, setor = null, div = null }) {
  const id = newId('m');
  mandatos().put(id, { nome, alvo, setor, div, em: today() });
  return id;
}

export function removeMandate(id) {
  for (const b of compradores().values()) if (b.m === id) compradores().remove(b.id);
  mandatos().remove(id);
}

/** Põe um nome na lista de compradores do mandato. Devolve false se já estava lá. */
export function addBuyer(mid, { tipo, ref, nome, sub = '', motivo = '' }) {
  const id = buyerId(mid, tipo, ref);
  if (compradores().has(id)) return false;
  compradores().put(id, { m: mid, tipo, ref: String(ref), nome, sub, motivo, st: 'novo', nota: '', em: today() });
  return true;
}

export const inMandate = (mid, tipo, ref) => compradores().has(buyerId(mid, tipo, ref));

/**
 * Botão "Adicionar a compradores" para usar fora da tela de mandatos. Com um mandato só, adiciona direto;
 * com vários, pergunta em qual; sem nenhum, leva à tela para criar o primeiro.
 */
export function addBuyerButton(ctx, item, label = 'Adicionar a compradores') {
  const btn = h('button', { class: 'btn', type: 'button' }, label);
  const add = (m) => {
    const fresh = addBuyer(m.id, item);
    toast(fresh ? `${item.nome} entrou nos compradores de ${m.nome}.` : `${item.nome} já está nos compradores de ${m.nome}.`);
  };
  mandatos().start();
  compradores().start();
  btn.addEventListener('click', () => {
    const all = mandatos().values().sort((a, b) => String(b.em).localeCompare(String(a.em)));
    if (!all.length) { toast('Crie um mandato primeiro: é nele que a lista de compradores fica.'); ctx.go('compradores'); return; }
    const current = all.find((m) => m.id === ctx.session.mandato);
    if (all.length === 1 || current) { add(current || all[0]); return; }
    popover(btn, (pop, close) => {
      pop.append(h('div', { class: 'small muted', style: { padding: '6px 10px 2px' } }, 'Em qual mandato?'),
        ...all.map((m) => h('button', { class: 'opt', type: 'button', onclick: () => { close(); add(m); } }, m.nome)));
    });
  });
  return btn;
}
