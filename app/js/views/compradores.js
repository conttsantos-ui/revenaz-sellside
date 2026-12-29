// Compradores: a lista de potenciais compradores de cada mandato, com sugestões tiradas das bases do terminal
// (companhias abertas do setor, empresas fechadas da mesma atividade, gestoras de fundos e quem notificou operações ao CADE).
import { h, set, C, Table, toggle, empty, debounce, toast, audMark } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import { exportButtons, storageNote } from '../caps.js';
import { STATUS, STATUS_LABEL, TIPO_LABEL, mandatos, compradores, createMandate, removeMandate, addBuyer, inMandate } from '../mandatos.js';
import { openProfile } from './privadas.js';
import { openDeal } from '../deals.js';

const ALAVANCAGEM = 3; // teto de dívida líquida sobre EBITDA usado para estimar quanto um comprador ainda pode tomar
const MESES = 36;
const ORDEM = Object.fromEntries(STATUS.map(([k], i) => [k, i]));

export async function mount(el, ctx) {
  const [idx, events, funds, hasPriv, hasDeals] = await Promise.all([S.companies(), S.events(), S.funds(), S.has('privadas'), S.has('deals')]);
  const ix = hasPriv ? await S.privadas() : null;
  const inv = hasPriv ? await S.privadaInv() : new Map();
  const dealsDb = hasDeals ? await S.deals() : null;
  const deals = dealsDb?.list || null;
  const atos = (map, key) => dealsDb?.[map].get(key)?.length || 0;   // atos de concentração em que a entidade é requerente
  const M = mandatos(), B = compradores();
  const st = { mid: ctx.session.mandato || null, pending: null, novo: false, tab: 'lista', amplo: false, lr: false, uf: false, comInvestida: false, q: '' };
  const TABS = [['lista', 'Lista'], ['listadas', 'Companhias abertas'], ...(ix ? [['fechadas', 'Empresas fechadas']] : []), ['fundos', 'Fundos'], ...(deals ? [['cade', 'Quem comprou no setor']] : [])];

  const bar = h('div', { class: 'setbar' });
  const brief = h('div');
  const subtabs = h('div', { class: 'subtabs', role: 'tablist', 'aria-label': 'Lista e sugestões' });
  const tools = h('div', { class: 'vtools' });
  const body = h('div', { style: { flex: '1 1 auto', minHeight: 0, display: 'flex', flexDirection: 'column', position: 'relative' } });
  const foot = h('div', { class: 'blk-f', style: { borderTop: '1px solid var(--grid)' } });
  const where = h('span', { class: 'small faint', style: { marginLeft: 'auto' } });
  storageNote().then((t) => { where.textContent = t; });
  let table = null;

  // Aquisições anunciadas por companhia aberta nos últimos 36 meses.
  const since = new Date(Date.now() - MESES * 30.44 * 864e5).toISOString().slice(0, 10);
  const acq = new Map();
  for (const ev of events) if (ev.e && ev.dt >= since && (ev.classe === 'FR' || ev.classe === 'CM') && ev.tags.includes('aquisicao')) acq.set(ev.e.cd, (acq.get(ev.e.cd) || 0) + 1);
  // Empresas fechadas em que os fundos de cada gestora aparecem como sócios.
  const investidas = new Map();
  if (ix) for (const f of funds.fips) {
    const hit = inv.get(F.digits(f.cnpj).slice(0, 8));
    if (!hit) continue;
    const arr = investidas.get(f.gid) || [];
    for (const r of hit.raizes) { const p = ix.byRaiz.get(r); if (p && !arr.includes(p)) arr.push(p); }
    investidas.set(f.gid, arr);
  }

  const current = () => (st.mid ? M.get(st.mid) : null);
  const mine = () => B.values().filter((b) => b.m === st.mid);
  const secOf = (div) => (ix && div ? ix.secOf.get(div) : null);
  const divName = (div) => (ix && div ? ix.divisao(div) : null);
  // Atividade (divisão CNAE) de uma companhia aberta, pelo cadastro da Receita.
  const cvmDiv = (cd) => { const e = idx.byCd.get(+cd); return (e && ix?.byRaiz.get(F.digits(e.cnpj).slice(0, 8))?.div) || null; };

  /* ---------------------------------------------------------------- mandato */

  function select(label, value, options, onChange, width = '230px') {
    const sel = h('select', { class: 'inp', 'aria-label': label, style: { width }, onchange: () => onChange(sel.value || null) },
      h('option', { value: '' }, 'Qualquer'), options.map(([v, text]) => h('option', { value: v }, text)));
    sel.value = value || '';
    return sel;
  }
  const field = (label, control) => h('label', { style: { display: 'grid', gap: '3px', fontSize: '11px', color: 'var(--ink-2)' } }, label, control);
  const sectorOptions = () => idx.setores.map((s) => [s, s]);
  const divOptions = () => (ix ? Object.entries(ix.cnae.divisoes).map(([d, nome]) => [d, nome]).sort((a, b) => a[1].localeCompare(b[1], 'pt-BR')) : []);

  function drawBar() {
    const all = M.values().sort((a, b) => String(b.em).localeCompare(String(a.em)) || String(a.nome).localeCompare(String(b.nome)));
    if (st.pending && M.has(st.pending)) st.pending = null;
    if (st.mid && !M.has(st.mid) && st.mid !== st.pending) st.mid = null;
    if (!st.mid && all.length && !st.novo) st.mid = all[0].id;
    ctx.session.mandato = st.mid;
    const sel = h('select', { class: 'inp', 'aria-label': 'Mandato', style: { minWidth: '260px' }, onchange: () => { st.mid = sel.value; st.novo = false; st.tab = 'lista'; drawAll(); } },
      all.map((m) => h('option', { value: m.id }, m.nome || 'Sem nome')));
    if (st.mid) sel.value = st.mid;
    const del = h('button', { class: 'btn bare', type: 'button' }, 'Excluir mandato');
    let armed = null;
    del.addEventListener('click', () => {
      if (!armed) { del.textContent = 'Confirmar exclusão'; del.classList.add('on'); armed = setTimeout(() => { armed = null; del.textContent = 'Excluir mandato'; del.classList.remove('on'); }, 4000); return; }
      clearTimeout(armed);
      const m = current();
      removeMandate(st.mid);
      st.mid = null;
      toast(`Mandato ${m?.nome || ''} excluído.`);
    });
    set(bar, h('span', { class: 'small muted' }, 'Mandato'), all.length ? sel : h('span', { class: 'small' }, 'nenhum ainda'),
      h('button', { class: 'btn', type: 'button', onclick: () => { st.novo = true; drawAll(); } }, 'Novo mandato'), st.mid && !st.novo ? del : null, where);
  }

  function newForm() {
    const a = ctx.session.alvo;
    const guess = a ? (a.tipo === 'privada' ? { alvo: { tipo: 'privada', ref: a.raiz, nome: a.nome }, div: a.div || null, setor: null }
      : { alvo: { tipo: 'cvm', ref: a.cd, nome: a.nome }, setor: a.setor || null, div: cvmDiv(a.cd) }) : { alvo: null, setor: null, div: null };
    const d = { nome: a ? `Venda de ${a.nome}` : '', alvoNome: a?.nome || '', setor: guess.setor, div: guess.div };
    const nome = h('input', { class: 'inp', type: 'text', value: d.nome, placeholder: 'Projeto Atlas, venda da Empresa X', style: { width: '280px' }, oninput: () => { d.nome = nome.value; } });
    const alvo = h('input', { class: 'inp', type: 'text', value: d.alvoNome, placeholder: 'Nome da empresa à venda', style: { width: '240px' }, oninput: () => { d.alvoNome = alvo.value; } });
    const create = () => {
      if (!d.nome.trim()) { toast('Dê um nome ao mandato.'); nome.focus(); return; }
      const alvoDoc = guess.alvo && guess.alvo.nome === d.alvoNome ? guess.alvo : d.alvoNome.trim() ? { tipo: 'livre', ref: '', nome: d.alvoNome.trim() } : null;
      st.mid = st.pending = createMandate({ nome: d.nome.trim(), alvo: alvoDoc, setor: d.setor, div: d.div });
      st.novo = false; st.tab = 'listadas';
      ctx.session.alvo = null;   // a gravação avisa a lista, que redesenha a tela já com o mandato novo
    };
    return h('form', { class: 'pad', style: { borderBottom: '1px solid var(--grid)', display: 'flex', flexWrap: 'wrap', gap: '10px 14px', alignItems: 'end' }, onsubmit: (ev) => { ev.preventDefault(); create(); } },
      field('Nome do mandato', nome), field('Empresa à venda', alvo),
      field('Setor na bolsa', select('Setor na bolsa', d.setor, sectorOptions(), (v) => { d.setor = v; })),
      ix ? field('Atividade (CNAE)', select('Atividade', d.div, divOptions(), (v) => { d.div = v; }, '260px')) : null,
      h('button', { class: 'btn on', type: 'submit' }, 'Criar mandato'),
      M.values().length ? h('button', { class: 'btn bare', type: 'button', onclick: () => { st.novo = false; drawAll(); } }, 'Cancelar') : null);
  }

  function briefing(m) {
    const save = (patch) => { const { id, ...rest } = m; M.put(id, { ...rest, ...patch }); };
    const a = m.alvo;
    const alvo = !a ? h('span', { class: 'muted' }, 'não informada')
      : a.tipo === 'cvm' && idx.byCd.get(+a.ref) ? h('a', { href: `#empresa-${a.ref}` }, a.nome)
        : a.tipo === 'privada' && ix?.byRaiz.has(a.ref) ? h('a', { href: '#compradores', onclick: (ev) => { ev.preventDefault(); openProfile(body, ctx, a.ref); } }, a.nome)
          : a.nome;
    return h('div', { class: 'pad', style: { borderBottom: '1px solid var(--grid)', display: 'flex', flexWrap: 'wrap', gap: '10px 18px', alignItems: 'end', paddingTop: '10px', paddingBottom: '10px' } },
      h('div', { style: { display: 'grid', gap: '3px', fontSize: '11px', color: 'var(--ink-2)' } }, 'Empresa à venda', h('div', { style: { fontSize: '13px', color: 'var(--ink)', lineHeight: '26px', fontWeight: 600 } }, alvo)),
      field('Setor na bolsa', select('Setor na bolsa', m.setor, sectorOptions(), (v) => save({ setor: v }))),
      ix ? field('Atividade (CNAE)', select('Atividade', m.div, divOptions(), (v) => save({ div: v }), '260px')) : null,
      h('span', { class: 'small faint', style: { maxWidth: '46ch', lineHeight: 1.4 } }, 'Setor e atividade definem as sugestões das abas ao lado. A lista é sua: você decide quem entra.'));
  }

  /* ---------------------------------------------------------------- sugestões */

  const addCol = (item) => ({ id: 'add', label: '', width: 92, sortable: false, get: () => null, exp: () => null, cell: (r) => {
    const it = item(r), on = inMandate(st.mid, it.tipo, it.ref);
    return h('button', { class: 'btn sm' + (on ? ' on' : ''), type: 'button', disabled: on, onclick: (ev) => { ev.stopPropagation(); addBuyer(st.mid, it); } }, on ? 'Na lista' : 'Adicionar');
  } });

  function listadas(m) {
    const rows = idx.list.filter((e) => e.sit === 'A' && e.rec > 0 && (st.amplo || !m.setor || e.setor === m.setor) && !(m.alvo?.tipo === 'cvm' && e.cd === +m.alvo.ref)
      && (!st.q || e.k.includes(st.q)))
      .map((e) => ({ e, acq: acq.get(e.cd) || 0, atos: atos('byCd', e.cd), folego: e.tpl === 'g' && F.ok(e.ebitda) && e.ebitda > 0 && F.ok(e.dl) ? Math.max(0, ALAVANCAGEM * e.ebitda - e.dl) : null }));
    const why = (r) => [r.e.setor === m.setor ? 'mesmo setor na bolsa' : null, r.acq ? `${F.plural(r.acq, 'aquisição anunciada', 'aquisições anunciadas')} em ${MESES} meses` : null,
      r.atos ? `requerente em ${F.plural(r.atos, 'ato de concentração', 'atos de concentração')} no CADE` : null,
      r.folego ? `fôlego de ${F.brlMil(r.folego)} a ${ALAVANCAGEM}x` : null].filter(Boolean).join('; ');
    table = new Table({ rows, sort: { id: 'folego', dir: -1 }, label: 'Companhias abertas sugeridas', onOpen: (r) => ctx.go(`empresa-${r.e.cd}`), columns: [
      C.text('nome', 'Companhia', (r) => r.e.nome, { width: 250, cell: (r) => [h('a', { href: `#empresa-${r.e.cd}`, title: r.e.razao }, r.e.nome), audMark(r.e), ' ', h('span', { class: 'tk' }, r.e.tks[0] || '')] }),
      C.text('setor', 'Setor', (r) => r.e.setor || '', { width: 190 }),
      C.money('cap', 'Valor de mercado', (r) => r.e.v?.cap, { width: 112 }),
      C.money('rec', 'Receita', (r) => r.e.rec, { rep: true, width: 96 }),
      C.money('ebitda', 'EBITDA', (r) => (r.e.tpl === 'g' ? r.e.ebitda : null), { width: 92 }),
      C.money('cx', 'Caixa', (r) => r.e.cx, { rep: true, width: 92 }),
      C.lev('alav', 'DL/EBITDA', (r) => r.e.alav, { width: 84 }),
      C.money('folego', `Fôlego a ${ALAVANCAGEM}x`, (r) => r.folego, { width: 104, title: `Quanto de dívida líquida ainda cabe até ${ALAVANCAGEM}x o EBITDA dos últimos doze meses` }),
      C.int('acq', 'Aquisições', (r) => r.acq, { width: 84, title: `Fatos relevantes e comunicados sobre aquisições nos últimos ${MESES} meses`, text: (r) => (r.acq ? F.int(r.acq) : F.DASH) }),
      ...(dealsDb ? [C.int('atos', 'Atos no CADE', (r) => r.atos, { width: 96, title: 'Atos de concentração desde 2015 em que a companhia aparece como requerente', text: (r) => (r.atos ? F.int(r.atos) : F.DASH) })] : []),
      addCol((r) => ({ tipo: 'cvm', ref: r.e.cd, nome: r.e.nome, sub: r.e.setor || '', motivo: why(r) })),
    ] });
    return { n: rows.length, word: ['companhia', 'companhias'],
      note: `Companhias abertas ativas${m.setor && !st.amplo ? ` do setor ${m.setor}` : ''}. Fôlego: dívida líquida que ainda cabe até ${ALAVANCAGEM}x o EBITDA dos últimos doze meses; não se calcula para bancos e seguradoras. Fonte: CVM.` };
  }

  function fechadas(m) {
    const sec = secOf(m.div), alvoRaiz = m.alvo?.tipo === 'privada' ? m.alvo.ref : null, alvoUf = alvoRaiz ? ix.byRaiz.get(alvoRaiz)?.uf : null;
    if (st.q) ix.keys();
    const rows = !m.div ? [] : ix.list.filter((p) => !p.veic && p.r !== alvoRaiz && !p.cd && (st.amplo ? p.sec === sec : p.div === m.div) && (!st.lr || p.lr) && (!st.uf || !alvoUf || p.uf === alvoUf)
      && (!st.q || p.k.includes(st.q)));
    const why = (p) => [p.div === m.div ? `mesma atividade (${divName(p.div)})` : 'mesmo setor', p.lr ? 'lucro real' : null, p.fil ? F.plural(p.fil, 'filial', 'filiais') : null,
      p.ac ? `requerente em ${F.plural(p.ac, 'ato de concentração', 'atos de concentração')} no CADE` : null,
      p.ct === 'F' ? 'fundo no quadro societário' : p.ct === 'E' ? 'sócio no exterior' : null].filter(Boolean).join('; ');
    table = new Table({ rows, sort: { id: 'cap', dir: -1 }, label: 'Empresas fechadas sugeridas', onOpen: (p) => openProfile(body, ctx, p.r), columns: [
      C.text('n', 'Empresa', (p) => p.n, { width: 310, text: (p) => F.title(p.n), cell: (p) => h('a', { href: '#compradores', title: p.n, onclick: (ev) => { ev.preventDefault(); openProfile(body, ctx, p.r); } }, F.title(p.n)) }),
      C.text('atv', 'Atividade principal', (p) => ix.atividade(p.cnae) || '', { width: 280 }),
      C.text('uf', 'UF', (p) => p.uf || '', { width: 44 }),
      C.brl('cap', 'Capital social', (p) => p.cap, { rep: true, width: 104 }),
      C.int('fil', 'Filiais', (p) => p.fil, { rep: true, width: 62 }),
      C.text('lr', 'Lucro real', (p) => (p.lr ? 'Sim' : ''), { width: 78 }),
      C.text('ct', 'Controle', (p) => (p.ct ? S.CONTROLE[p.ct] : ''), { width: 200 }),
      C.int('ac', 'Atos no CADE', (p) => p.ac || null, { rep: true, width: 96, title: 'Atos de concentração desde 2015 em que a empresa aparece como requerente' }),
      C.int('ano', 'Fundação', (p) => p.ano, { rep: true, width: 76, text: (p) => p.ano ?? F.DASH }),
      addCol((p) => ({ tipo: 'privada', ref: p.r, nome: F.title(p.n), sub: [divName(p.div), p.uf].filter(Boolean).join(', '), motivo: why(p) })),
    ] });
    return { n: rows.length, word: ['empresa', 'empresas'],
      note: m.div ? `Empresas fechadas com ${st.amplo ? 'atividade no mesmo setor' : `a mesma atividade principal (${divName(m.div)})`}, sem holdings e patrimoniais. Capital social em R$ milhões. Fonte: Receita Federal.`
        : 'Escolha a atividade (CNAE) do mandato para ver as empresas fechadas do mesmo ramo.' };
  }

  function fundos(m) {
    const sec = secOf(m.div);
    const rows = funds.gestoras.filter((g) => g.fundos > 0 && (!st.q || g.k.includes(st.q))).map((g) => {
      const all = investidas.get(g.id) || [];
      const perto = m.div ? all.filter((p) => p.div === m.div || (sec && p.sec === sec)) : [];
      return { g, inv: all.length, perto, atos: atos('byGestora', g.slug) };
    }).filter((r) => !st.comInvestida || r.perto.length);
    const why = (r) => [r.perto.length ? `sócia de ${F.plural(r.perto.length, 'empresa', 'empresas')} do setor (${r.perto.slice(0, 2).map((p) => F.title(p.n)).join(', ')})` : null,
      r.atos ? `fundos da casa em ${F.plural(r.atos, 'ato de concentração', 'atos de concentração')} no CADE` : null,
      r.g.chamar > 0 ? `${F.brl(r.g.chamar)} a chamar` : null, `${F.plural(r.g.fundos, 'fundo ativo', 'fundos ativos')}`].filter(Boolean).join('; ');
    table = new Table({ rows, sort: { id: m.div && ix ? 'perto' : 'chamar', dir: -1 }, label: 'Gestoras sugeridas', onOpen: (r) => ctx.go(`gestora-${r.g.slug}`), columns: [
      C.text('nome', 'Gestora', (r) => F.title(r.g.nome), { width: 300, cell: (r) => h('a', { href: `#gestora-${r.g.slug}`, title: r.g.nome }, F.title(r.g.nome)) }),
      C.text('tipo', 'Tipo predominante', (r) => r.g.tipo || '', { width: 150 }),
      C.int('fundos', 'Fundos ativos', (r) => r.g.fundos, { rep: true, width: 92 }),
      C.brl('pl', 'Patrimônio', (r) => r.g.pl, { rep: true, width: 100 }),
      C.brl('chamar', 'A chamar', (r) => r.g.chamar, { rep: true, width: 96, title: 'Capital comprometido pelos cotistas e ainda não integralizado' }),
      ...(ix ? [C.int('perto', 'Investidas no setor', (r) => r.perto.length, { width: 128, title: 'Empresas fechadas do setor do mandato em que um fundo da casa aparece como sócio na Receita', text: (r) => (r.perto.length ? F.int(r.perto.length) : F.DASH) }),
        C.text('quais', 'Quais', (r) => r.perto.map((p) => F.title(p.n)).join('; '), { width: 320 }),
        C.int('inv', 'Investidas na base', (r) => r.inv, { width: 124, text: (r) => (r.inv ? F.int(r.inv) : F.DASH) })] : []),
      ...(dealsDb ? [C.int('atos', 'Atos no CADE', (r) => r.atos, { width: 96, title: 'Atos de concentração desde 2015 em que um fundo da casa aparece como requerente', text: (r) => (r.atos ? F.int(r.atos) : F.DASH) })] : []),
      addCol((r) => ({ tipo: 'gestora', ref: r.g.slug, nome: F.title(r.g.nome), sub: r.g.tipo || '', motivo: why(r) })),
    ] });
    return { n: rows.length, word: ['gestora', 'gestoras'],
      note: 'Gestoras com FIPs em funcionamento. "A chamar" é o capital comprometido e ainda não investido. Investidas: empresas fechadas em que um fundo da casa consta como sócio no cadastro da Receita (S.A. não lista acionistas, então a cobertura é parcial). Fontes: CVM e Receita Federal.' };
  }

  // Quem comprou no setor: um comprador por grupo econômico (ou pelo nome, quando o processo não diz o grupo),
  // com quantas operações notificou, a última e o que comprou.
  function cade(m) {
    const words = [m.setor, divName(m.div)].filter(Boolean).flatMap((x) => F.norm(x).split(/[^a-z0-9]+/)).filter((w) => w.length > 4);
    const inSector = (d) => (m.div ? d.div.includes(m.div) : !words.length || words.some((w) => d.ks.includes(w)));
    const hits = deals.filter(inSector);
    const by = new Map();
    const chave = (nome) => F.norm(nome).replace(/[^a-z0-9]+/g, ' ').trim();   // "Rede D’Or" e "Rede D'Or" são o mesmo grupo
    let semPapel = 0;
    for (const d of hits) {
      const buyers = d.ps.filter((x) => x.papel === 1);
      if (!buyers.length) { semPapel++; continue; }
      const alvo = d.alvo || d.ps.filter((x) => x.papel !== 1).slice(0, 2).map((x) => x.nome).join('; ');
      const seen = new Set();
      for (const x of buyers) {
        const key = chave(x.grupo || x.nome);
        if (seen.has(key)) continue;
        seen.add(key);
        let b = by.get(key);
        if (!b) by.set(key, b = { key, nome: x.grupo || x.nome, n: 0, ult: '', alvos: [], paises: new Set(), cds: new Set(), gids: new Set(), raiz: null, last: null, porGrupo: !!x.grupo });
        b.n++;
        if (d.dt > b.ult) { b.ult = d.dt; b.last = d; }
        if (alvo && b.alvos.length < 4 && !b.alvos.includes(alvo)) b.alvos.push(alvo);
        for (const y of buyers) if (chave(y.grupo || y.nome) === key) {
          if (y.pais && y.pais !== 'Brasil') b.paises.add(y.pais);
          if (y.cd) b.cds.add(y.cd);
          if (y.gid) b.gids.add(y.gid);
          if (!x.grupo) b.raiz ??= y.raiz;   // um grupo não se resume a uma das suas sociedades
        }
      }
    }
    const rows = [...by.values()].map((b) => ({ ...b, k: F.norm(`${b.nome} ${b.alvos.join(' ')}`), quem: b.alvos.join(' | '), origem: [...b.paises].join(', ') }))
      .filter((b) => !st.q || b.k.includes(st.q));
    // Companhia aberta do comprador: a própria requerente ou, num grupo, a que leva o nome do grupo
    // (uma controlada com outro nome não representa o grupo).
    const e = (b) => {
      if (b.e !== undefined) return b.e;
      const base = F.norm(b.nome).replace(/^(grupo|conglomerado)\s+/, '').trim();
      const cands = [...b.cds].map((cd) => idx.byCd.get(cd)).filter(Boolean);
      return (b.e = (b.porGrupo ? cands.find((c) => base.length >= 3 && (F.norm(c.nome).includes(base) || F.norm(c.razao || '').includes(base))) : cands[0]) || null);
    };
    // Gestora do comprador: a do próprio fundo ou, num grupo, a que tem uma palavra do nome do grupo.
    const g = (b) => {
      if (b.g !== undefined) return b.g;
      const words = new Set(F.norm(b.nome).split(/[^a-z0-9]+/).filter((w) => w.length >= 5));
      const cands = [...b.gids].map((id) => funds.gBySlug.get(S.gestoraSlug(id))).filter(Boolean);
      return (b.g = (b.porGrupo ? cands.find((c) => F.norm(c.nome).split(/[^a-z0-9]+/).some((w) => words.has(w))) : cands[0]) || null);
    };
    const item = (b) => {
      const motivo = `${F.plural(b.n, 'operação notificada', 'operações notificadas')} ao CADE no setor, a última em ${F.date(b.ult)}`;
      if (e(b)) return { tipo: 'cvm', ref: e(b).cd, nome: e(b).nome, sub: e(b).setor || '', motivo };
      if (g(b)) return { tipo: 'gestora', ref: g(b).slug, nome: F.title(g(b).nome), sub: g(b).tipo || '', motivo: `${b.nome}: ${motivo}` };
      if (b.raiz && ix?.byRaiz.has(b.raiz)) { const q = ix.byRaiz.get(b.raiz); return { tipo: 'privada', ref: b.raiz, nome: F.title(q.n), sub: [divName(q.div), q.uf].filter(Boolean).join(', '), motivo }; }
      return { tipo: 'livre', ref: `cade-${b.key.replace(/ /g, '-').slice(0, 60)}`, nome: b.nome.slice(0, 80), sub: b.porGrupo ? 'Grupo econômico em ato de concentração' : 'Compradora em ato de concentração', motivo };
    };
    const nameCell = (b) => (e(b) ? h('a', { href: `#empresa-${e(b).cd}`, title: e(b).razao }, b.nome)
      : g(b) ? h('a', { href: `#gestora-${g(b).slug}`, title: g(b).nome }, b.nome)
      : b.raiz && ix?.byRaiz.has(b.raiz) ? h('a', { href: '#compradores', onclick: (ev) => { ev.preventDefault(); openProfile(body, ctx, b.raiz); } }, b.nome) : b.nome);
    table = new Table({ rows, sort: { id: 'n', dir: -1 }, label: 'Compradores em atos de concentração do setor', onOpen: (b) => openDeal(body, ctx, b.last), columns: [
      C.text('nome', 'Comprador', (b) => b.nome, { width: 290, cell: nameCell }),
      C.int('n', 'Operações', (b) => b.n, { rep: true, width: 84, title: 'Atos de concentração no setor em que aparece como compradora, desde 2015' }),
      C.date('ult', 'Última', (b) => b.ult, { width: 88, cell: (b) => h('a', { href: '#compradores', title: 'Abrir a operação mais recente', onclick: (ev) => { ev.preventDefault(); openDeal(body, ctx, b.last); } }, F.date(b.ult)) }),
      C.text('quem', 'O que comprou', (b) => b.quem, { width: 470 }),
      C.text('origem', 'Origem', (b) => b.origem, { width: 130 }),
      addCol(item),
    ] });
    const criterio = m.div ? `atividade ${divName(m.div) || m.div} entre os CNAEs do processo` : words.length ? `setor informado com as palavras ${words.slice(0, 5).join(', ')}` : 'todos os setores';
    return { n: rows.length, word: ['comprador', 'compradores'],
      note: `${F.plural(hits.length, 'ato de concentração', 'atos de concentração')} desde 2015 (${criterio})${semPapel ? `; ${F.int(semPapel)} sem compradora apontada no processo ficaram de fora` : ''}. `
        + 'Quem compra uma vez num setor costuma olhar a próxima. Agrupado pelo grupo econômico declarado ao CADE; sem valor da operação, que o CADE não divulga. Fonte: CADE.' };
  }

  /* ---------------------------------------------------------------- lista */

  function lista() {
    table = null;
    const rows = mine().sort((a, b) => (ORDEM[a.st] ?? 9) - (ORDEM[b.st] ?? 9) || String(a.nome).localeCompare(String(b.nome), 'pt-BR'));
    const manual = h('input', { class: 'inp', type: 'text', placeholder: 'Incluir um nome à mão', 'aria-label': 'Incluir um nome à mão', style: { width: '260px' } });
    const addManual = () => { const nome = manual.value.trim(); if (!nome) return; addBuyer(st.mid, { tipo: 'livre', ref: 'm' + Date.now().toString(36), nome, sub: '' }); manual.value = ''; };
    const counts = STATUS.map(([k, label]) => [label, rows.filter((r) => r.st === k).length]).filter((x) => x[1]);
    set(tools, h('form', { style: { display: 'flex', gap: '6px' }, onsubmit: (ev) => { ev.preventDefault(); addManual(); } }, manual, h('button', { class: 'btn', type: 'submit' }, 'Incluir')),
      h('span', { class: 'chips' }, counts.map(([label, n]) => h('span', { class: 'chip k' }, `${label}: ${n}`))),
      h('span', { class: 'grow' }), h('span', { class: 'count' }, F.plural(rows.length, 'nome', 'nomes')));
    if (!rows.length) {
      set(body, empty('A lista deste mandato está vazia.', 'Use as abas ao lado para escolher entre companhias abertas do setor, empresas fechadas da mesma atividade e gestoras de fundos, ou inclua um nome à mão.'));
      return { note: '' };
    }
    const link = (b) => (b.tipo === 'cvm' ? h('a', { href: `#empresa-${b.ref}` }, b.nome) : b.tipo === 'gestora' ? h('a', { href: `#gestora-${b.ref}` }, b.nome)
      : b.tipo === 'privada' && ix?.byRaiz.has(b.ref) ? h('a', { href: '#compradores', onclick: (ev) => { ev.preventDefault(); openProfile(body, ctx, b.ref); } }, b.nome) : b.nome);
    const save = (b, patch) => { const { id, ...rest } = b; B.put(id, { ...rest, ...patch }); };
    set(body, h('div', { class: 'scroll' }, h('table', { class: 't wrap', 'aria-label': 'Compradores do mandato' },
      h('thead', null, h('tr', null, h('th', { style: { width: '24%' } }, 'Nome'), h('th', { style: { width: '120px' } }, 'Tipo'), h('th', null, 'Por que está na lista'),
        h('th', { style: { width: '140px' } }, 'Situação'), h('th', { style: { width: '26%' } }, 'Anotação'), h('th', { style: { width: '34px' } }, ''))),
      h('tbody', null, rows.map((b) => {
        const stSel = h('select', { class: 'inp', 'aria-label': `Situação de ${b.nome}`, style: { width: '100%' }, onchange: () => save(b, { st: stSel.value }) }, STATUS.map(([k, label]) => h('option', { value: k }, label)));
        stSel.value = b.st || 'novo';
        const nota = h('input', { class: 'cellin', type: 'text', value: b.nota || '', 'aria-label': `Anotação sobre ${b.nome}`, placeholder: 'contato, conflito, próximo passo', style: { width: '100%', textAlign: 'left' },
          onchange: () => save(b, { nota: nota.value.trim() }) });
        return h('tr', null,
          h('td', { style: { whiteSpace: 'normal', fontWeight: 600 } }, link(b), b.sub ? h('div', { class: 'small muted', style: { fontWeight: 400 } }, b.sub) : null),
          h('td', { class: 'muted' }, TIPO_LABEL[b.tipo] || ''),
          h('td', { class: 'small', style: { whiteSpace: 'normal', lineHeight: 1.4, padding: '5px 8px' } }, b.motivo || ''),
          h('td', null, stSel), h('td', null, nota),
          h('td', null, h('button', { class: 'tb', type: 'button', title: 'Tirar da lista', 'aria-label': `Tirar ${b.nome} da lista`, onclick: () => B.remove(b.id) }, '×')));
      })))));
    return { note: 'Situação e anotações ficam salvas com o mandato. Exporte para Excel para circular a lista.' };
  }

  /* ---------------------------------------------------------------- desenho */

  const search = h('input', { class: 'inp', type: 'search', placeholder: 'Filtrar por nome', 'aria-label': 'Filtrar sugestões', style: { width: '220px' } });
  search.addEventListener('input', debounce(() => { st.q = F.norm(search.value).trim(); drawTab(); }, 160));

  function drawTab() {
    const m = current();
    if (!m) return;
    const n = mine().length;
    set(subtabs, TABS.map(([id, label]) => h('button', { class: 'subtab', type: 'button', role: 'tab', 'aria-selected': String(st.tab === id),
      onclick: () => { st.tab = id; st.q = ''; search.value = ''; drawTab(); } }, id === 'lista' ? `Lista (${n})` : label)));
    let out;
    if (st.tab === 'lista') out = lista();
    else {
      out = st.tab === 'listadas' ? listadas(m) : st.tab === 'fechadas' ? fechadas(m) : st.tab === 'fundos' ? fundos(m) : cade(m);
      const opts = st.tab === 'listadas' ? [toggle('Todos os setores', st.amplo, (v) => { st.amplo = v; drawTab(); })]
        : st.tab === 'fechadas' ? [toggle('Setor inteiro', st.amplo, (v) => { st.amplo = v; drawTab(); }), toggle('Só lucro real', st.lr, (v) => { st.lr = v; drawTab(); }),
          m.alvo?.tipo === 'privada' ? toggle('Mesmo estado do alvo', st.uf, (v) => { st.uf = v; drawTab(); }) : null]
          : st.tab === 'fundos' && ix && m.div ? [toggle('Só com investida no setor', st.comInvestida, (v) => { st.comInvestida = v; drawTab(); })] : [];
      set(tools, search, opts, h('span', { class: 'grow' }), h('span', { class: 'count' }, F.plural(out.n, out.word[0], out.word[1])));
      set(body, table.el);
    }
    foot.textContent = out.note || '';
    foot.hidden = !out.note;
  }

  function drawAll() {
    if (st.pending && !M.has(st.pending)) return;
    drawBar();
    const m = current();
    const showForm = st.novo || !m;
    subtabs.hidden = tools.hidden = showForm;
    if (showForm) {
      table = null;
      set(brief, newForm());
      set(body, M.ready || M.items.size ? empty(M.values().length ? 'Novo mandato.' : 'Comece pelo mandato.',
        'Um mandato guarda a empresa à venda, o setor e a lista de compradores com a situação de cada conversa. Preencha acima e crie; as sugestões aparecem em seguida.') : h('p', { class: 'pad muted small' }, 'Lendo seus mandatos.'));
      foot.hidden = true;
      return;
    }
    set(brief, briefing(m));
    drawTab();
  }

  const offM = M.onChange(() => drawAll());
  const offB = B.onChange(() => { if (current() && !st.novo) { if (st.tab === 'lista') drawTab(); else { table?.draw(true); drawTabsOnly(); } } });
  function drawTabsOnly() {
    const n = mine().length;
    const first = subtabs.querySelector('.subtab');
    if (first) first.textContent = `Lista (${n})`;
  }

  set(el,
    h('header', { class: 'vh' }, h('h1', null, 'Compradores'),
      h('span', { class: 'meta' }, 'A lista de potenciais compradores de cada mandato, com sugestões das bases do terminal.'),
      h('div', { class: 'act' }, exportButtons(() => {
        const m = current();
        if (st.tab !== 'lista' && table) return { matrix: table.matrix(), kinds: table.kinds(), name: `Sugestões ${st.tab}`, notes: [foot.textContent] };
        const rows = mine().sort((a, b) => (ORDEM[a.st] ?? 9) - (ORDEM[b.st] ?? 9) || String(a.nome).localeCompare(String(b.nome), 'pt-BR'));
        return { name: `Compradores ${m?.nome || ''}`.trim(), matrix: [['Nome', 'Tipo', 'Descrição', 'Por que está na lista', 'Situação', 'Anotação', 'Incluído em'],
          ...rows.map((b) => [b.nome, TIPO_LABEL[b.tipo] || '', b.sub || '', b.motivo || '', STATUS_LABEL[b.st] || '', b.nota || '', F.date(b.em)])],
          notes: [`Mandato: ${m?.nome || ''}${m?.alvo?.nome ? `; empresa à venda: ${m.alvo.nome}` : ''}.`] };
      }))),
    bar, brief, subtabs, tools, body, foot);
  if (ctx.session.alvo) st.novo = true;
  drawAll();

  return {
    onShow() { if (ctx.session.alvo) { st.novo = true; drawAll(); } else if (ctx.session.mandato && ctx.session.mandato !== st.mid && M.has(ctx.session.mandato)) { st.mid = ctx.session.mandato; drawAll(); } else table?.draw(true); },
    refresh() { table?.draw(true); },
    destroy() { offM(); offB(); },
  };
}
