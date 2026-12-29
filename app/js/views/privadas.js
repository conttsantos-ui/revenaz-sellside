// Privadas: empresas fechadas do cadastro da Receita, para achar alvos e compradores fora da bolsa,
// e as empresas financiadas pelo BNDES.
import { h, set, C, Table, multiFilter, rangeFilter, toggle, drawer, facts, debounce, note, empty, copyText } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import { exportButtons } from '../caps.js';
import { addBuyerButton } from '../mandatos.js';
import { dealsTable } from '../deals.js';

const UFS = ['AC', 'AL', 'AM', 'AP', 'BA', 'CE', 'DF', 'ES', 'GO', 'MA', 'MG', 'MS', 'MT', 'PA', 'PB', 'PE', 'PI', 'PR', 'RJ', 'RN', 'RO', 'RR', 'RS', 'SC', 'SE', 'SP', 'TO'];
const TIPO_SOCIO = { 1: 'Pessoa jurídica', 2: 'Pessoa física', 3: 'No exterior' };
const snapshotLabel = (s) => (s ? F.mon(`${s}-01`) : 'data não informada');
const h3 = (text) => h('h3', { style: { margin: '18px 0 8px', fontSize: '12.5px' } }, text);

/** Índice para a barra de comando: busca por nome ou CNPJ. */
export async function index() {
  const ix = await S.privadas();
  return { search: (text, limit) => ix.search(text, limit).map((p) => ({ id: p.r, nome: F.title(p.n), sub: [ix.divisao(p.div), p.uf].filter(Boolean).join(', ') })) };
}

/** Contratos do BNDES de uma empresa, como tabela (os `limit` mais recentes, se houver limite); null se não houver. */
export async function bndesTable(raiz, limit = 0) {
  const all = await S.bndesContracts(raiz);
  if (!all.length) return null;
  const rows = limit ? all.slice(0, limit) : all;
  return h('div', null,
    h('table', { class: 't wrap' },
      h('thead', null, h('tr', null, h('th', null, 'Contratado em'), h('th', { class: 'num' }, 'Valor, R$ mi'), h('th', { class: 'num' }, 'Desembolsado'), h('th', null, 'Produto e projeto'))),
      h('tbody', null, rows.map((c) => h('tr', null,
        h('td', { class: 'muted', style: { whiteSpace: 'nowrap', verticalAlign: 'top' } }, F.date(c.dt)),
        h('td', { class: 'num rep', style: { verticalAlign: 'top' } }, F.num(c.valor / 1e6, 1)),
        h('td', { class: 'num rep', style: { verticalAlign: 'top' } }, F.num(c.desembolsado / 1e6, 1)),
        h('td', { style: { whiteSpace: 'normal', lineHeight: 1.4, padding: '5px 8px' } },
          h('div', null, F.title(c.produto || ''), c.ativo ? null : h('span', { class: 'chip', style: { marginLeft: '6px' } }, 'liquidado'), c.inovacao ? h('span', { class: 'chip k', style: { marginLeft: '6px' } }, 'inovação') : null),
          h('div', { class: 'small muted' }, sentence(c.projeto)),
          h('div', { class: 'small faint' }, [c.forma === 'INDIRETA' && c.agente ? `via ${F.title(c.agente)}` : 'operação direta', c.custo ? `${c.custo}${F.ok(c.juros) ? ` + ${F.num(c.juros, 2)}% a.a.` : ''}` : null,
            c.amortizacao ? `${c.amortizacao} meses de amortização` : null].filter(Boolean).join(', '))))))),
    h('p', { class: 'small faint', style: { marginTop: '8px' } }, rows.length < all.length ? `Os ${rows.length} contratos mais recentes de ${all.length}. ` : '', 'Fonte: BNDES, operações diretas e indiretas não automáticas desde 2002.'));
}
const sentence = (s) => { const t = String(s || '').toLowerCase(); return t ? t.charAt(0).toUpperCase() + t.slice(1) : ''; };

/** Ficha de uma empresa fechada numa gaveta lateral. Usada aqui, em Compradores e na página da gestora. */
export async function openProfile(host, ctx, raiz) {
  const ix = await S.privadas();
  const p = ix.byRaiz.get(raiz);
  if (!p) return null;
  const body = h('div', { class: 'pad' }, h('p', { class: 'muted small' }, 'Lendo o quadro societário.'));
  const nome = F.title(p.n);
  const dr = drawer(host, { title: nome, sub: [p.f ? F.title(p.f) : null, ix.divisao(p.div)].filter(Boolean).join(', '), body });
  const [det, inv, idx, funds] = await Promise.all([S.privadaDetail(raiz), S.privadaInv(), S.companies(), S.funds()]);
  if (!dr.isConnected) return dr;
  const contratos = await bndesTable(raiz);
  const atos = p.ac ? (await S.deals()).byRaiz.get(raiz) || [] : [];
  const fundByRaiz = new Map(funds.fips.map((f) => [F.digits(f.cnpj).slice(0, 8), f]));
  const secund = (det?.secundarios || []).map((c) => ix.atividade(c)).filter(Boolean);
  const open = (r) => (ev) => { ev.preventDefault(); openProfile(host, ctx, r); };

  const who = (s) => {
    if (s.tipo !== 1 || !s.raiz) return F.title(s.nome);
    if (ix.byRaiz.has(s.raiz)) return h('a', { href: '#privadas', onclick: open(s.raiz) }, F.title(s.nome));
    const e = idx.byRaiz?.get(s.raiz);
    if (e) return h('a', { href: `#empresa-${e.cd}` }, F.title(s.nome));
    const f = fundByRaiz.get(s.raiz);
    if (f) { const g = funds.gById.get(f.gid); return g ? h('a', { href: `#gestora-${g.slug}`, title: `Fundo gerido por ${F.title(f.gestor)}` }, F.title(s.nome)) : F.title(s.nome); }
    return F.title(s.nome);
  };
  const socios = det?.socios || [];
  const investidas = (inv.get(raiz)?.raizes || []).map((r) => ix.byRaiz.get(r)).filter(Boolean);
  const anonima = p.nj === 2046 || p.nj === 2054;

  set(body,
    h('div', { style: { display: 'flex', flexWrap: 'wrap', gap: '6px', marginBottom: '14px' } },
      h('button', { class: 'btn', type: 'button', onclick: () => { ctx.session.alvo = { tipo: 'privada', raiz, nome, div: p.div, uf: p.uf }; ctx.go('compradores'); } }, 'Usar como alvo de um mandato'),
      addBuyerButton(ctx, { tipo: 'privada', ref: raiz, nome, sub: [ix.divisao(p.div), p.uf].filter(Boolean).join(', ') }),
      det ? h('button', { class: 'btn bare', type: 'button', onclick: () => copyText(F.cnpj(det.cnpj), 'CNPJ copiado.') }, 'Copiar CNPJ') : null),
    p.esp ? note(`Situação especial no cadastro: ${p.esp.toLowerCase()}.`) : null,
    facts([
      ['CNPJ', det ? F.cnpj(det.cnpj) : `raiz ${raiz}`],
      ['Natureza jurídica', S.NATUREZA[p.nj] || ix.naturezas[String(p.nj)]],
      ['Atividade principal', p.cnae ? `${ix.atividade(p.cnae) || 'Não informada'} (${S.cnaeCode(p.cnae)})` : null],
      ['Outras atividades', secund.length ? secund.slice(0, 5).join('; ') + (secund.length > 5 ? `; e mais ${secund.length - 5}` : '') : null],
      ['Sede', [p.mun ? F.title(p.mun) : null, p.uf].filter(Boolean).join(', ')],
      ['Fundação', p.ano],
      ['Capital social', p.cap ? F.brl(p.cap) : 'Não informado ou fora do plausível'],
      ['Filiais ativas', p.fil ? `${F.int(p.fil)}, em ${F.plural(p.ufs, 'estado', 'estados')} com a matriz` : 'Nenhuma além da matriz'],
      ['Regime de tributação', p.lr ? 'Lucro real' : 'Não consta entre as empresas do lucro real'],
      ['Controle', p.ct ? S.CONTROLE[p.ct] : null],
      ['Companhia aberta', p.cd && idx.byCd.get(p.cd) ? h('a', { href: `#empresa-${p.cd}` }, `Registro CVM ${p.cd}: ver demonstrações`) : null],
      ['BNDES', p.bn ? `${F.brl(p.bn)} contratados` : null],
      ['CADE', p.ac ? `Requerente em ${F.plural(p.ac, 'ato de concentração', 'atos de concentração')}` : null],
    ]),
    h3(anonima ? 'Administradores e sócios no cadastro' : 'Sócios e administradores'),
    socios.length ? h('table', { class: 't wrap' },
      h('thead', null, h('tr', null, h('th', null, 'Nome'), h('th', null, 'Qualificação'), h('th', null, 'Desde'))),
      h('tbody', null, socios.map((s) => h('tr', null,
        h('td', { style: { whiteSpace: 'normal' } }, who(s), s.fundo ? h('span', { class: 'chip k', style: { marginLeft: '6px' } }, 'fundo') : null,
          s.tipo === 3 || s.pais ? h('span', { class: 'chip', style: { marginLeft: '6px' } }, s.pais ? F.title(s.pais) : 'exterior') : null),
        h('td', { class: 'muted', style: { whiteSpace: 'normal' } }, ix.qualificacoes[String(s.qualif)] || TIPO_SOCIO[s.tipo] || ''),
        h('td', { class: 'muted' }, s.desde ? F.mon(`${s.desde}-01`) : F.DASH)))))
      : h('p', { class: 'small muted' }, 'O cadastro não traz quadro societário para esta empresa.'),
    p.ns > socios.length ? h('p', { class: 'small faint', style: { marginTop: '6px' } }, `Mostrando ${socios.length} de ${F.int(p.ns)} nomes: pessoas jurídicas primeiro, depois os mais antigos.`) : null,
    anonima ? h('p', { class: 'small faint', style: { marginTop: '6px' } }, 'Numa sociedade anônima o cadastro lista diretores e conselheiros; os acionistas ficam no livro de ações, que não é público.') : null,
    investidas.length ? [h3(`Sócia de ${F.plural(investidas.length, 'empresa', 'empresas')} desta base`),
      h('table', { class: 't wrap' }, h('tbody', null, investidas.slice(0, 40).map((q) => h('tr', null,
        h('td', { style: { whiteSpace: 'normal' } }, h('a', { href: '#privadas', onclick: open(q.r) }, F.title(q.n))),
        h('td', { class: 'muted', style: { whiteSpace: 'normal' } }, ix.divisao(q.div) || ''), h('td', { class: 'muted' }, q.uf || '')))))] : null,
    atos.length ? [h3('Operações notificadas ao CADE'), dealsTable(host, ctx, atos, (x) => x.raiz === raiz)] : null,
    contratos ? [h3('Financiamentos do BNDES'), contratos] : null,
    h('p', { class: 'small faint', style: { marginTop: '18px' } }, `Fonte: Receita Federal, cadastro de ${snapshotLabel(ix.snapshot)}. Capital social é o declarado no contrato ou estatuto e não mede o tamanho da operação.`));
  return dr;
}

export async function mount(el, ctx, route) {
  if (!(await S.has('privadas'))) {
    set(el, h('header', { class: 'vh' }, h('h1', null, 'Privadas')),
      empty('O cadastro de empresas fechadas ainda não foi carregado.', 'Rode o pipeline com a fonte rfb (Receita Federal) e o estágio privadas para preencher esta página.'));
    return {};
  }
  const [ix, meta, hasBndes] = await Promise.all([S.privadas(), S.meta(), S.has('bndes')]);
  const bn = hasBndes ? await S.bndes() : null;
  const SUBS = [['empresas', 'Empresas'], ...(bn ? [['bndes', 'Financiadas pelo BNDES']] : [])];
  const st = { sub: 'empresas', q: '', sec: new Set(), div: new Set(), uf: new Set(), ct: new Set(), cap: {}, fil: {}, ano: {}, lr: false, cade: false, veic: true, bq: '', bsetor: new Set(), buf: new Set(), bval: {}, bativo: false };
  const subtabs = h('div', { class: 'subtabs', role: 'tablist', 'aria-label': 'Visões de empresas fechadas' });
  const tools = h('div', { class: 'vtools' });
  const body = h('div', { style: { flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column', position: 'relative' } });
  const countEl = h('span', { class: 'count' });
  const foot = h('div', { class: 'blk-f', style: { borderTop: '1px solid var(--grid)' } });
  let table = null;

  const secName = new Map(ix.cnae.secoes.map(([l, nome]) => [l, nome]));
  const count = (key) => { const n = new Map(); for (const p of ix.list) n.set(p[key], (n.get(p[key]) || 0) + 1); return n; };
  const nSec = count('sec'), nDiv = count('div'), nUf = count('uf'), nCt = count('ct');

  const COLS = {
    empresas: [
      C.text('n', 'Empresa', (p) => p.n, { width: 330, text: (p) => F.title(p.n), cell: (p) => [h('a', { href: '#privadas', title: p.n, onclick: (ev) => { ev.preventDefault(); openProfile(body, ctx, p.r); } }, F.title(p.n)),
        p.esp ? h('span', { class: 'chip warn', style: { marginLeft: '6px' } }, p.esp) : null] }),
      C.text('f', 'Nome fantasia', (p) => p.f || '', { width: 170, text: (p) => (p.f ? F.title(p.f) : '') }),
      C.text('div', 'Setor', (p) => ix.divisao(p.div) || '', { width: 210 }),
      C.text('atv', 'Atividade principal', (p) => ix.atividade(p.cnae) || '', { width: 280 }),
      C.text('uf', 'UF', (p) => p.uf || '', { width: 44 }),
      C.text('mun', 'Município', (p) => p.mun || '', { width: 150, text: (p) => (p.mun ? F.title(p.mun) : '') }),
      C.brl('cap', 'Capital social', (p) => p.cap, { rep: true, width: 104 }),
      C.int('ano', 'Fundação', (p) => p.ano, { rep: true, width: 76, text: (p) => p.ano ?? F.DASH, exp: (p) => p.ano }),
      C.int('fil', 'Filiais', (p) => p.fil, { rep: true, width: 62 }),
      C.text('lr', 'Lucro real', (p) => (p.lr ? 'Sim' : ''), { width: 78 }),
      C.text('ct', 'Controle', (p) => (p.ct ? S.CONTROLE[p.ct] : ''), { width: 210 }),
      C.text('nj', 'Tipo', (p) => S.NATUREZA[p.nj] || '', { width: 96 }),
      C.brl('bn', 'BNDES', (p) => p.bn, { rep: true, width: 88, title: 'Total contratado com o BNDES desde 2002' }),
      C.int('ac', 'Atos no CADE', (p) => p.ac || null, { rep: true, width: 96, title: 'Atos de concentração desde 2015 em que a empresa aparece como requerente' }),
      C.text('r', 'CNPJ (raiz)', (p) => p.r, { width: 86, cls: () => 'muted' }),
    ],
    bndes: [
      C.text('cliente', 'Cliente', (c) => c.cliente, { width: 340, text: (c) => F.title(c.cliente), cell: (c) => h('a', { href: '#privadas-bndes', title: c.cliente, onclick: (ev) => { ev.preventDefault(); openClient(c); } }, F.title(c.cliente)) }),
      C.text('setor', 'Setor', (c) => c.setor || '', { width: 210, text: (c) => F.title(c.setor || '') }),
      C.text('uf', 'UF', (c) => c.uf || '', { width: 58, text: (c) => (c.uf === 'IE' ? 'vários' : c.uf || ''), title: 'Estado do projeto; "vários" quando o financiamento cobre mais de um' }),
      C.text('porte', 'Porte', (c) => c.porte || '', { width: 80, text: (c) => F.title(c.porte || '') }),
      C.int('contratos', 'Contratos', (c) => c.contratos, { rep: true, width: 80 }),
      C.brl('valor', 'Contratado', (c) => c.valor, { rep: true, width: 104 }),
      C.brl('desembolsado', 'Desembolsado', (c) => c.desembolsado, { rep: true, width: 110 }),
      C.date('primeiro', 'Primeiro', (c) => c.primeiro, { width: 86 }),
      C.date('ultimo', 'Último', (c) => c.ultimo, { width: 86 }),
      C.text('ativo', 'Contrato ativo', (c) => (c.ativo ? 'Sim' : ''), { width: 100 }),
      C.text('cia', 'Companhia aberta', (c) => (c.e ? c.e.nome : ''), { width: 170, cell: (c) => (c.e ? h('a', { href: `#empresa-${c.e.cd}` }, c.e.nome) : '') }),
    ],
  };

  async function openClient(c) {
    if (ix.byRaiz.has(c.raiz)) { openProfile(body, ctx, c.raiz); return; }
    const inner = h('div', { class: 'pad' }, h('p', { class: 'muted small' }, 'Lendo os contratos.'));
    const dr = drawer(body, { title: F.title(c.cliente), sub: [F.title(c.setor || ''), c.uf].filter(Boolean).join(', '), body: inner });
    const tbl = await bndesTable(c.raiz);
    if (!dr.isConnected) return;
    set(inner,
      facts([['CNPJ (raiz)', c.raiz], ['Porte', F.title(c.porte || '')], ['Contratos', F.int(c.contratos)], ['Contratado', F.brl(c.valor)], ['Desembolsado', F.brl(c.desembolsado)],
        ['Companhia aberta', c.e ? h('a', { href: `#empresa-${c.e.cd}` }, c.e.nome) : null]]),
      h3('Contratos'), tbl || h('p', { class: 'small muted' }, 'Sem contratos detalhados.'));
  }

  const inRange = (v, r, k = 1) => (r.min == null || (F.ok(v) && v / k >= r.min)) && (r.max == null || (F.ok(v) && v / k <= r.max));
  function apply() {
    let rows;
    if (st.sub === 'empresas') {
      const q = F.norm(st.q).trim(), dg = F.digits(st.q);
      const words = q.split(/\s+/).filter(Boolean);
      if (words.length) ix.keys();
      rows = ix.list.filter((p) => (!st.veic || !p.veic || words.length > 0) && (!st.lr || p.lr) && (!st.cade || p.ac) && (!st.sec.size || st.sec.has(p.sec)) && (!st.div.size || st.div.has(p.div)) && (!st.uf.size || st.uf.has(p.uf))
        && (!st.ct.size || st.ct.has(p.ct)) && inRange(p.cap, st.cap, 1e6) && inRange(p.fil, st.fil) && inRange(p.ano, st.ano)
        && (!words.length || (dg.length >= 8 ? p.r === dg.slice(0, 8) : words.every((w) => p.k.includes(w)))));
      countEl.textContent = F.plural(rows.length, 'empresa', 'empresas');
    } else {
      const q = F.norm(st.bq).trim();
      rows = bn.clientes.filter((c) => (!st.bativo || c.ativo) && (!st.bsetor.size || st.bsetor.has(c.setor)) && (!st.buf.size || st.buf.has(c.uf)) && inRange(c.valor, st.bval, 1e6)
        && (!q || c.k.includes(q) || c.raiz.startsWith(F.digits(q) || '#')));
      countEl.textContent = `${F.plural(rows.length, 'cliente', 'clientes')}, ${F.brl(F.sum(rows.map((c) => c.valor)))} contratados`;
    }
    table.setRows(rows);
  }
  const applyLater = debounce(apply, 160);

  const c = ix.cortes || {};
  const NOTES = {
    empresas: `Fonte: Receita Federal, cadastro de ${snapshotLabel(ix.snapshot)}. Sociedades com matriz ativa e ao menos um destes: lucro real com capital de ${F.brl(c.capital_lucro_real)} ou mais (ou com ${c.filiais_lucro_real} filiais, sem ser micro ou pequena empresa), `
      + `S.A. com capital de ${F.brl(c.capital_sa)} ou mais, capital de ${F.brl(c.capital)} ou mais, ${c.filiais} filiais ou mais, fundo no quadro societário, contrato com o BNDES, registro na CVM ou participação em ato de concentração no CADE. Capital social e BNDES em R$ milhões; capital declarado acima de R$ 1 bilhão só aparece quando há outra evidência de porte. A busca por nome ou CNPJ inclui holdings e patrimoniais.`,
    bndes: 'Fonte: BNDES, operações diretas e indiretas não automáticas contratadas desde 2002, sem estados, municípios e União. Valores em R$ milhões, por raiz de CNPJ.',
  };

  function show(sub) {
    st.sub = SUBS.some((x) => x[0] === sub) ? sub : 'empresas';
    set(subtabs, SUBS.map(([id, label]) => h('button', { class: 'subtab', type: 'button', role: 'tab', 'aria-selected': String(st.sub === id),
      onclick: () => ctx.go(id === 'empresas' ? 'privadas' : `privadas-${id}`) }, label)));
    subtabs.hidden = SUBS.length < 2;
    foot.textContent = NOTES[st.sub];
    if (st.sub === 'empresas') {
      const search = h('input', { class: 'inp', type: 'search', value: st.q, placeholder: 'Razão social, nome fantasia ou CNPJ', 'aria-label': 'Filtrar empresas', style: { width: '250px' },
        oninput: () => { st.q = search.value; applyLater(); } });
      const divFilter = multiFilter({ label: 'Atividade', selected: st.div, onChange: apply,
        options: () => Object.entries(ix.cnae.divisoes).filter(([d]) => nDiv.has(d) && (!st.sec.size || st.sec.has(ix.secOf.get(d)))).map(([d, nome]) => ({ value: d, label: nome, count: nDiv.get(d) })) });
      set(tools, search,
        multiFilter({ label: 'Setor', selected: st.sec, options: ix.cnae.secoes.filter(([l]) => nSec.has(l)).map(([l, nome]) => ({ value: l, label: nome, count: nSec.get(l) })),
          onChange: () => { for (const d of [...st.div]) if (st.sec.size && !st.sec.has(ix.secOf.get(d))) st.div.delete(d); divFilter.repaint(); apply(); } }),
        divFilter,
        multiFilter({ label: 'UF', selected: st.uf, options: UFS.filter((u) => nUf.has(u)).map((u) => ({ value: u, label: u, count: nUf.get(u) })), onChange: apply }),
        rangeFilter({ label: 'Capital', unit: 'R$ mi', state: st.cap, onChange: apply }),
        rangeFilter({ label: 'Filiais', unit: 'filiais', state: st.fil, onChange: apply }),
        rangeFilter({ label: 'Fundação', unit: 'ano', state: st.ano, onChange: apply }),
        multiFilter({ label: 'Controle', selected: st.ct, options: Object.entries(S.CONTROLE).filter(([k]) => nCt.has(k)).map(([k, label]) => ({ value: k, label, count: nCt.get(k) })), onChange: apply }),
        toggle('Lucro real', st.lr, (v) => { st.lr = v; apply(); }),
        toggle('Com operação no CADE', st.cade, (v) => { st.cade = v; apply(); }),
        toggle('Sem holdings e patrimoniais', st.veic, (v) => { st.veic = v; apply(); }),
        h('span', { class: 'grow' }), countEl);
      table = new Table({ columns: COLS.empresas, rows: [], sort: { id: 'cap', dir: -1 }, label: 'Empresas fechadas', onOpen: (p) => openProfile(body, ctx, p.r) });
    } else {
      const search = h('input', { class: 'inp', type: 'search', value: st.bq, placeholder: 'Cliente ou CNPJ', 'aria-label': 'Filtrar clientes', style: { width: '240px' },
        oninput: () => { st.bq = search.value; applyLater(); } });
      const setores = [...new Set(bn.clientes.map((x) => x.setor).filter(Boolean))].sort();
      set(tools, search,
        multiFilter({ label: 'Setor', selected: st.bsetor, options: setores.map((s) => ({ value: s, label: F.title(s) })), onChange: apply }),
        multiFilter({ label: 'UF', selected: st.buf, options: UFS.map((u) => ({ value: u, label: u })), onChange: apply }),
        rangeFilter({ label: 'Contratado', unit: 'R$ mi', state: st.bval, onChange: apply }),
        toggle('Só com contrato ativo', st.bativo, (v) => { st.bativo = v; apply(); }),
        h('span', { class: 'grow' }), countEl);
      table = new Table({ columns: COLS.bndes, rows: [], sort: { id: 'valor', dir: -1 }, label: 'Clientes do BNDES', onOpen: openClient });
    }
    set(body, table.el);
    apply();
  }

  set(el,
    h('header', { class: 'vh' }, h('h1', null, 'Privadas'),
      h('span', { class: 'meta' }, `${F.int(meta.contagens.privadas)} empresas fechadas de porte médio e grande, do cadastro da Receita Federal.`),
      h('div', { class: 'act' }, exportButtons(() => ({ matrix: table.matrix(), kinds: table.kinds(), name: st.sub === 'empresas' ? 'Empresas fechadas' : 'Clientes do BNDES', notes: [NOTES[st.sub]] })))),
    subtabs, tools, body, foot);
  show(route.sub);
  if (ctx.session.privada) { const r = ctx.session.privada; ctx.session.privada = null; openProfile(body, ctx, r); }

  return {
    open(raiz) { ctx.session.privada = null; if (st.sub !== 'empresas') show('empresas'); openProfile(body, ctx, raiz); },
    onRoute(r) { if ((r.sub || 'empresas') !== st.sub) show(r.sub); },
    refresh() { table?.draw(true); },
    onShow() { table?.draw(true); },
  };
}
