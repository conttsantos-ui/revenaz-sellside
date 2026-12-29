// Atos de concentração do CADE: o que várias telas mostram do mesmo jeito — a ficha de uma operação
// e a lista de operações de uma companhia aberta, de uma empresa fechada ou de uma gestora.
import { h, drawer, facts } from './ui.js';
import * as F from './fmt.js';
import * as S from './store.js';

export const PAPEL = ['', 'Compradora', 'Alvo'];
const NOTA = 'Fonte: CADE. Papel e grupo econômico são os do registro público do processo; o vínculo de cada requerente com as outras bases é feito pela razão social. O CADE não divulga o valor das operações.';

/** Nome de uma requerente, com vínculo para a ficha quando a base a identifica. */
export function partyLink(host, ctx, p, idx) {
  if (p.cd && idx.byCd.get(p.cd)) return h('a', { href: `#empresa-${p.cd}`, title: 'Abrir a ficha da companhia aberta' }, p.nome);
  if (p.raiz) {
    return h('a', { href: '#privadas', title: 'Abrir a ficha da empresa',
      onclick: async (ev) => { ev.preventDefault(); (await import('./views/privadas.js')).openProfile(host, ctx, p.raiz); } }, p.nome);
  }
  if (p.gid) return h('a', { href: `#gestora-${S.gestoraSlug(p.gid)}`, title: 'Fundo de participações: abrir a página da gestora' }, p.nome);
  return p.nome;
}

/** Título curto de uma operação: a primeira requerente e quantas mais há. */
export function dealTitle(d) {
  const first = d.ps[0]?.nome || 'Ato de concentração';
  return d.ps.length > 1 ? `${first} e mais ${d.ps.length - 1}` : first;
}

/** Ficha de uma operação, em gaveta sobre `host`. */
export async function openDeal(host, ctx, d) {
  const idx = await S.companies();
  const url = S.https(d.url);
  return drawer(host, {
    title: dealTitle(d), sub: `Ato de concentração ${d.num}`,
    body: h('div', { class: 'pad' },
      facts([
        ['Notificação', F.date(d.dt)], ['Operação', d.tipo], ['Setor', d.setor], ['Rito', d.rito],
        ['Decisão', d.decisao || 'Em análise'], ['Decidido em', d.dtd ? F.date(d.dtd) : null],
        ['Origem estrangeira', d.paises.length ? d.paises.join(', ') : null],
        ['Processo', url ? h('a', { href: url, target: '_blank', rel: 'noopener noreferrer' }, 'Abrir o edital no CADE') : null],
      ]),
      h('h3', { class: 'sec' }, 'Requerentes'),
      h('table', { class: 't wrap' },
        h('thead', null, h('tr', null, h('th', null, 'Nome'), h('th', { style: { width: '92px' } }, 'Papel'), h('th', null, 'Grupo econômico'), h('th', { style: { width: '96px' } }, 'País'))),
        h('tbody', null, d.ps.map((p) => h('tr', null,
          h('td', { style: { whiteSpace: 'normal' } }, partyLink(host, ctx, p, idx)),
          h('td', { class: 'muted' }, PAPEL[p.papel] || ''),
          h('td', { class: 'muted', style: { whiteSpace: 'normal' } }, p.grupo || ''),
          h('td', { class: 'muted' }, p.pais || ''))))),
      d.resumo ? [h('h3', { class: 'sec' }, 'O que o processo diz'), h('p', { class: 'about' }, d.resumo)] : null,
      h('p', { class: 'small faint', style: { marginTop: '14px' } }, NOTA)),
  });
}

/**
 * Operações de uma entidade, como tabela curta. `mine(p)` diz qual requerente é a entidade;
 * as outras entram como contrapartes. Devolve null se não houver operação.
 */
export function dealsTable(host, ctx, rows, mine, limit = 12) {
  if (!rows?.length) return null;
  const shown = rows.slice(0, limit);
  return h('div', null,
    h('table', { class: 't wrap' },
      h('thead', null, h('tr', null, h('th', { style: { width: '84px' } }, 'Notificação'), h('th', { style: { width: '88px' } }, 'Papel'), h('th', null, 'Com quem, em que setor'),
        h('th', { style: { width: '132px' } }, 'Decisão'))),
      h('tbody', null, shown.map((d) => {
        const me = d.ps.find(mine);
        const others = d.ps.filter((p) => !mine(p)).map((p) => p.nome);
        const com = others.slice(0, 3).join('; ') + (others.length > 3 ? `; e mais ${others.length - 3}` : '');
        return h('tr', null,
          h('td', { class: 'muted' }, F.date(d.dt)),
          h('td', { class: 'muted' }, PAPEL[me?.papel || 0] || 'Requerente'),
          h('td', { style: { whiteSpace: 'normal' } },
            h('a', { href: '#operacoes-cade', title: 'Abrir a ficha da operação', onclick: (ev) => { ev.preventDefault(); openDeal(host, ctx, d); } }, com || d.partes),
            d.setor ? h('div', { class: 'small muted' }, d.setor) : null),
          h('td', { class: 'muted', style: { whiteSpace: 'normal' } }, d.decisao || 'Em análise'));
      }))),
    h('p', { class: 'small faint', style: { marginTop: '8px' } },
      rows.length > shown.length ? `As ${shown.length} operações mais recentes de ${rows.length}. ` : '', 'Fonte: CADE, atos de concentração desde 2015; a requerente é reconhecida pela razão social.'));
}
