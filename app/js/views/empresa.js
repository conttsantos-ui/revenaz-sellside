// Ficha da companhia: resumo, demonstrações, acionistas, administração, grupo, eventos e pares.
import { h, set, C, Table, block, vizBlock, miniTable, sheet, facts, extLink, icon, segmented, toggle, note, empty, nivel } from '../ui.js';
import * as F from '../fmt.js';
import * as S from '../store.js';
import * as L from '../live.js';
import * as G from '../charts.js';
import { exportButtons, list } from '../caps.js';
import { CTRL } from './screener.js';
import { addBuyerButton } from '../mandatos.js';
import { dealsTable } from '../deals.js';

const SUBS = [['resumo', 'Resumo'], ['demonstracoes', 'Demonstrações'], ['acionistas', 'Acionistas'], ['administracao', 'Administração'],
  ['grupo', 'Grupo'], ['eventos', 'Eventos'], ['pares', 'Pares'], ['conferencias', 'Conferências']];
const AUD_LABEL = { acoes: 'Quantidade de ações', lpa: 'Lucro por ação', lucro: 'Lucro dos controladores', ebitda: 'EBITDA', escala: 'Escala e período das entregas',
  copias: 'Cópias da entrega', formulario: 'Formulário de referência', balanco: 'Balanço fecha', resultado: 'Resultado soma', prazo: 'Demonstrações em dia', cotacao: 'Cotação' };
const MNA = new Set(['aquisicao', 'alienacao', 'fusao', 'controle', 'opa', 'fechamento', 'parceria', 'cade', 'participacao', 'compra_participacao', 'venda_participacao']);
export const isMna = (classe, tags) => classe === 'LAUDO' || classe === 'ACORDO' || classe === 'OPA' || classe === 'PART' || (tags || []).some((t) => MNA.has(t));

const FLOW = new Set(['receita', 'custo', 'lucro_bruto', 'desp_vendas', 'desp_ga', 'outras_op', 'equivalencia', 'ebit', 'res_financeiro',
  'rec_financeiras', 'desp_financeiras', 'lair', 'ir_csll', 'lucro_liquido', 'lucro_controlador', 'da', 'fco', 'fci', 'fcf', 'capex', 'dividendos_pagos', 'ebitda']);

// [chave, rótulo, tipo, classe da linha]. '#' abre um grupo; 'g:' crescimento; 'm:' margem sobre a receita; 'x:' indicador.
const MODEL = {
  g: [
    ['#', 'Resultado'],
    ['receita', 'Receita líquida', 'rep'], ['g:receita', 'Crescimento', 'delta', 'dim'],
    ['custo', 'Custo dos produtos e serviços', 'rep'],
    ['lucro_bruto', 'Lucro bruto', 'rep', 'sub'], ['m:lucro_bruto', 'Margem bruta', 'pct', 'dim'],
    ['desp_vendas', 'Despesas com vendas', 'rep'], ['desp_ga', 'Despesas gerais e administrativas', 'rep'],
    ['outras_op', 'Outras receitas e despesas operacionais', 'calc'], ['equivalencia', 'Equivalência patrimonial', 'rep'],
    ['ebit', 'EBIT', 'rep', 'sub'], ['m:ebit', 'Margem EBIT', 'pct', 'dim'],
    ['da', 'Depreciação e amortização', 'rep'],
    ['ebitda', 'EBITDA', 'calc', 'sub'], ['m:ebitda', 'Margem EBITDA', 'pct', 'dim'],
    ['res_financeiro', 'Resultado financeiro', 'rep'], ['lair', 'Lucro antes dos tributos', 'rep'], ['ir_csll', 'Imposto de renda e contribuição social', 'rep'],
    ['lucro_liquido', 'Lucro líquido', 'rep', 'tot'], ['m:lucro_liquido', 'Margem líquida', 'pct', 'dim'],
    ['lucro_controlador', 'Lucro atribuído ao controlador', 'rep'],
    ['#', 'Fluxo de caixa'],
    ['fco', 'Caixa das atividades operacionais', 'rep'], ['capex', 'Investimento em imobilizado e intangível (capex)', 'calc'],
    ['x:fcl', 'Caixa operacional menos capex', 'calc', 'sub'],
    ['fci', 'Caixa das atividades de investimento', 'rep'], ['fcf', 'Caixa das atividades de financiamento', 'rep'],
    ['dividendos_pagos', 'Dividendos e juros sobre capital pagos', 'calc'],
    ['#', 'Balanço'],
    ['caixa', 'Caixa e equivalentes', 'rep'], ['aplicacoes', 'Aplicações financeiras', 'rep'], ['contas_receber', 'Contas a receber', 'rep'],
    ['estoques', 'Estoques', 'rep'], ['ativo_circulante', 'Ativo circulante', 'rep', 'sub'],
    ['investimentos', 'Investimentos', 'rep'], ['imobilizado', 'Imobilizado', 'rep'], ['intangivel', 'Intangível', 'rep'],
    ['ativo_total', 'Ativo total', 'rep', 'tot'],
    ['fornecedores', 'Fornecedores', 'rep'], ['divida_cp', 'Empréstimos e financiamentos, curto prazo', 'rep'],
    ['passivo_circulante', 'Passivo circulante', 'rep', 'sub'],
    ['divida_lp', 'Empréstimos e financiamentos, longo prazo', 'rep'], ['passivo_nao_circulante', 'Passivo não circulante', 'rep', 'sub'],
    ['patrimonio_liquido', 'Patrimônio líquido', 'rep', 'sub'], ['minoritarios', 'Participação de não controladores', 'rep'],
    ['#', 'Endividamento e retorno'],
    ['divida_bruta', 'Dívida bruta', 'calc'], ['x:caixa', 'Caixa e aplicações', 'calc'], ['divida_liquida', 'Dívida líquida', 'calc', 'sub'],
    ['x:alav', 'Dívida líquida / EBITDA', 'lev'], ['x:roe', 'Retorno sobre o patrimônio (ROE)', 'pct'], ['x:capexrec', 'Capex / receita', 'pct'],
  ],
  b: [
    ['#', 'Resultado'],
    ['receita', 'Receitas da intermediação financeira', 'rep'], ['g:receita', 'Crescimento', 'delta', 'dim'],
    ['custo', 'Despesas da intermediação financeira', 'rep'], ['lucro_bruto', 'Resultado bruto da intermediação', 'rep', 'sub'],
    ['equivalencia', 'Equivalência patrimonial', 'rep'], ['lair', 'Resultado antes dos tributos', 'rep'], ['ir_csll', 'Imposto de renda e contribuição social', 'rep'],
    ['lucro_liquido', 'Lucro líquido', 'rep', 'tot'], ['lucro_controlador', 'Lucro atribuído ao controlador', 'rep'],
    ['#', 'Fluxo de caixa'],
    ['fco', 'Caixa das atividades operacionais', 'rep'], ['fci', 'Caixa das atividades de investimento', 'rep'],
    ['fcf', 'Caixa das atividades de financiamento', 'rep'], ['dividendos_pagos', 'Dividendos e juros sobre capital pagos', 'calc'],
    ['#', 'Balanço'],
    ['caixa', 'Caixa e equivalentes', 'rep'], ['investimentos', 'Investimentos', 'rep'], ['imobilizado', 'Imobilizado', 'rep'], ['intangivel', 'Intangível', 'rep'],
    ['ativo_total', 'Ativo total', 'rep', 'tot'], ['patrimonio_liquido', 'Patrimônio líquido', 'rep', 'sub'], ['minoritarios', 'Participação de não controladores', 'rep'],
    ['#', 'Retorno'],
    ['x:roe', 'Retorno sobre o patrimônio (ROE)', 'pct'], ['x:roa', 'Retorno sobre o ativo (ROA)', 'pct', null, 2],
  ],
};
MODEL.s = MODEL.b.map((r) => (r[0] === 'receita' ? ['receita', 'Receitas das operações', 'rep'] : r[0] === 'custo' ? ['custo', 'Sinistros e despesas das operações', 'rep']
  : r[0] === 'lucro_bruto' ? ['lucro_bruto', 'Resultado bruto', 'rep', 'sub'] : r));

const days = (a, b) => (new Date(b) - new Date(a)) / 864e5;
const yearApart = (a, b) => { const d = days(a, b); return d > 350 && d < 380; };

/** Séries completas, anuais (com a coluna LTM quando houver trimestres mais novos) ou trimestrais. */
function frame(pack, mode) {
  if (mode === 'tri') {
    const { p, v } = pack.tri;
    return { p, labels: p.map(F.quarter), v, lag: 4, ttm: true, ltm: false };
  }
  const { p, m, v } = pack.anual;
  const fr = { p: [...p], m: [...m], labels: p.map((d, i) => F.fy(d, m[i])), v: {}, lag: 1, ttm: false, ltm: false };
  for (const k of Object.keys(v)) fr.v[k] = [...v[k]];
  const t = pack.tri, n = t ? t.p.length : 0;
  if (pack.cad.base === 'LTM' && n >= 4 && (!p.length || t.p[n - 1] > p[p.length - 1])) {
    const whole = Math.abs(days(t.p[n - 4], t.p[n - 1]) - 273) < 12;
    fr.p.push(t.p[n - 1]); fr.m.push(12); fr.labels.push('LTM ' + F.mon(t.p[n - 1])); fr.ltm = true;
    for (const k of Object.keys(fr.v)) {
      const a = t.v[k];
      let val = null;
      if (a) {
        if (FLOW.has(k)) { const last = a.slice(n - 4); val = whole && last.every(F.ok) ? F.sum(last) : null; } else val = a[n - 1] ?? null;
      }
      fr.v[k].push(val);
    }
  }
  return fr;
}

function derive(fr, key, e) {
  const v = fr.v, n = fr.p.length, out = new Array(n).fill(null);
  const [op, k] = key.split(':');
  const roll = (a, i) => {
    if (!a) return null;
    if (!fr.ttm) return a[i];
    if (i < 3) return null;
    let sum = 0;
    for (let j = i - 3; j <= i; j++) { if (!F.ok(a[j])) return null; sum += a[j]; }
    return sum;
  };
  const at = (name, i) => (v[name] ? v[name][i] : null);
  for (let i = 0; i < n; i++) {
    if (op === 'g') {
      if (fr.ltm && i === n - 1) { out[i] = k === 'receita' && e.base === 'LTM' ? e.g : null; continue; }
      const a = v[k], j = i - fr.lag;
      if (a && j >= 0 && F.ok(a[i]) && F.ok(a[j]) && a[i] > 0 && a[j] > 0 && yearApart(fr.p[j], fr.p[i]) && (!fr.m || (fr.m[i] === 12 && fr.m[j] === 12))) out[i] = a[i] / a[j] - 1;
    } else if (op === 'm') {
      const a = at(k, i), r = at('receita', i);
      if (F.ok(a) && F.ok(r) && r > 0) out[i] = a / r;
    } else if (k === 'fcl') {
      if (F.ok(at('fco', i)) && F.ok(at('capex', i))) out[i] = at('fco', i) - at('capex', i);
    } else if (k === 'caixa') {
      if (F.ok(at('caixa', i)) || F.ok(at('aplicacoes', i))) out[i] = (at('caixa', i) || 0) + (at('aplicacoes', i) || 0);
    } else if (k === 'alav') {
      const eb = roll(v.ebitda, i), dl = at('divida_liquida', i);
      if (F.ok(dl) && F.ok(eb) && eb > 0) out[i] = dl / eb;
    } else if (k === 'roe' || k === 'roa') {
      const l = roll(v.lucro_controlador, i) ?? roll(v.lucro_liquido, i);
      const base = k === 'roe' ? (F.ok(at('patrimonio_liquido', i)) ? at('patrimonio_liquido', i) - (at('minoritarios', i) || 0) : null) : at('ativo_total', i);
      if (F.ok(l) && F.ok(base) && base > 0) out[i] = l / base;
    } else if (k === 'capexrec') {
      if (F.ok(at('capex', i)) && F.ok(at('receita', i)) && at('receita', i) > 0) out[i] = at('capex', i) / at('receita', i);
    }
  }
  return out;
}

const ORGAO = [[/diretoria e (ao|do) conselho/i, 'Diretoria e conselho'], [/apenas .* diretoria/i, 'Diretoria'], [/conselho de administra/i, 'Conselho de administração'], [/fiscal/i, 'Conselho fiscal']];
const orgao = (x) => (ORGAO.find(([re]) => re.test(x || '')) || [null, x || ''])[1];

export async function mount(el, ctx, route) {
  const cd = route.cd;
  const [idx, meta, pack] = await Promise.all([S.companies(), S.meta(), S.company(cd)]);
  const e = idx.byCd.get(cd);
  if (!e || !pack) {
    set(el, empty('Companhia não encontrada.', `Não há companhia com o código CVM ${cd} nesta base. Procure pelo nome ou código na barra acima.`));
    ctx.name(route.key, `CVM ${cd}`, '');
    return {};
  }
  const cad = pack.cad, tpl = e.tpl || 'g';
  ctx.name(route.key, e.code, e.nome);
  const watch = list('watch'), precos = list('precos');
  const st = { sub: 'resumo', fin: { view: 'std', mode: 'anual', stmt: 'dre', full: false }, ev: 'mna' };
  const body = h('div', { class: 'scroll' });
  const subtabs = h('div', { class: 'subtabs', role: 'tablist', 'aria-label': 'Seções da companhia' });

  /* ---------------------------------------------------------------- cabeçalho */

  const star = h('button', { class: 'btn', type: 'button' });
  const paintStar = () => {
    const on = watch.has(String(cd));
    set(star, icon(on ? 'starOn' : 'star', 14), on ? 'Acompanhando' : 'Acompanhar');
    star.classList.toggle('on', on);
    star.setAttribute('aria-pressed', String(on));
  };
  star.addEventListener('click', () => {
    if (watch.has(String(cd))) watch.remove(String(cd));
    else watch.put(String(cd), { cd, nome: e.nome, code: e.code, em: new Date().toISOString().slice(0, 10) });
  });
  const offWatch = watch.onChange(paintStar);
  paintStar();

  const docLink = (label, url) => { const u = S.https(url); return u ? h('a', { class: 'btn', href: u, target: '_blank', rel: 'noopener noreferrer' }, label, icon('ext', 12)) : null; };
  const sit = e.sit === 'A' ? null : h('span', { class: 'chip warn' }, e.sit === 'C' ? `Registro cancelado${e.canc ? ' em ' + e.canc : ''}` : 'Registro suspenso');
  const head = h('header', { class: 'eh' },
    h('div', { class: 'r1' },
      h('div', null, h('h1', null, e.nome), h('div', { class: 'razao' }, F.title(cad.razao_social), e.ali && F.norm(e.ali) !== F.norm(e.nome) ? `, também ${F.title(e.ali)}` : '')),
      h('div', { class: 'act' }, star,
        h('button', { class: 'btn', type: 'button', onclick: () => { const n = ctx.addComp(cd); ctx.toast(`${e.code} nos comps (${n}).`); } }, icon('plus', 12), 'Comps'),
        h('button', { class: 'btn', type: 'button', title: 'Montar a lista de potenciais compradores desta companhia',
          onclick: () => { ctx.session.alvo = { tipo: 'cvm', cd, nome: e.nome, setor: e.setor }; ctx.go('compradores'); } }, 'Alvo de mandato'),
        (() => { const b = addBuyerButton(ctx, { tipo: 'cvm', ref: cd, nome: e.nome, sub: e.setor || '', motivo: 'incluída pela ficha da companhia' }, 'Comprador em mandato');
          b.title = 'Incluir esta companhia na lista de compradores de um mandato'; return b; })(),
        docLink('Formulário de referência', cad.fre_link))),
    h('div', { class: 'r2' },
      (cad.tickers || []).slice(0, 4).map(([tk, cl]) => h('span', null, h('span', { class: 'tk' }, tk), ' ', cl)),
      h('span', null, e.setor || 'Setor não informado'),
      cad.municipio ? h('span', null, `${F.title(cad.municipio)}${cad.uf ? ', ' + cad.uf : ''}`) : null,
      h('span', null, 'CNPJ ', cad.cnpj),
      cad.segmento ? h('span', null, cad.segmento) : null,
      sit));

  // Conferências automáticas desta companhia: [item, nível, frase], na ordem do pipeline (pipeline/auditoria.py).
  const aud = cad.aud || [];
  const audN = { ok: 0, nota: 0, atencao: 0 };
  for (const a of aud) audN[a[1]] = (audN[a[1]] || 0) + 1;
  const audOf = (item) => aud.find((a) => a[0] === item) || null;

  const drawSubs = () => set(subtabs, SUBS.filter(([id]) => id !== 'conferencias' || aud.length).map(([id, label]) => h('button', {
    class: 'subtab', type: 'button', role: 'tab', 'aria-selected': String(st.sub === id),
    onclick: () => ctx.go(id === 'resumo' ? route.key : `${route.key}-${id}`) }, label,
  id === 'conferencias' && audN.atencao ? h('span', { class: 'chip warn', style: { marginLeft: '6px' }, title: `${F.plural(audN.atencao, 'ponto', 'pontos')} de atenção` }, String(audN.atencao)) : null)));

  /* ---------------------------------------------------------------- resumo */

  const baseTxt = e.base === 'LTM' ? `últimos doze meses até ${F.mon(e.dt)}` : e.dt ? `exercício de ${F.fy(e.dt)}` : 'sem demonstrações';
  const kpi = (label, value, cls, sub) => h('div', { class: 'kpi' }, h('div', { class: 'l' }, label), h('div', { class: 'v ' + cls }, value), h('div', { class: 'd' }, sub || '\u00a0'));

  // Lucro dos controladores não informado e não controladores relevantes: P/L e ROE ficam em branco (ver auditoria, item lucro).
  const semLlc = F.ok(e.ll) && !F.ok(e.llc);

  function kpis() {
    const v = e.v;
    const quoteNote = v ? (v.manual ? 'cotação digitada' : v.src === 'live' ? `último negócio ${F.dhm(v.t)}` : v.src === 'b3' ? `fechamento de ${F.date(v.dt)} (B3)`
      : `cotação de ${F.date(v.dt)}`) + (v.approx ? ', aproximado' : '') : semAcoes() ? 'sem quantidade de ações' : 'sem cotação';
    const out = [kpi('Valor de mercado', v ? F.brlMil(v.cap) : F.DASH, 'calc', quoteNote)];
    if (tpl === 'g') {
      out.push(
        kpi('Valor da firma', v && v.ev != null ? F.brlMil(v.ev) : F.DASH, 'calc', v && v.evebitda != null ? `${F.mult(v.evebitda)} EBITDA` : null),
        kpi('Receita líquida', F.brlMil(e.rec), 'rep', F.ok(e.g) ? `${F.delta(e.g)} em doze meses` : null),
        kpi('EBITDA', F.brlMil(e.ebitda), 'calc', F.ok(e.me) ? `margem de ${F.pct(e.me)}` : null),
        kpi('Lucro líquido', F.brlMil(e.ll), 'rep', v && v.pl != null ? `P/L de ${F.mult(v.pl)}` : semLlc ? 'P/L em branco: ver conferências' : F.ok(e.ml) ? `margem de ${F.pct(e.ml)}` : null),
        kpi('Dívida líquida', F.brlMil(e.dl), 'calc', e.alav != null ? (e.alav < 0 ? 'caixa líquido' : `${F.mult(e.alav)} EBITDA`) : null),
        kpi('ROE', F.pct(e.roe), 'calc', v && v.pvp != null ? `P/VP de ${F.mult(v.pvp)}` : null));
    } else {
      out.push(
        kpi(tpl === 'b' ? 'Receita da intermediação' : 'Receita das operações', F.brlMil(e.rec), 'rep', F.ok(e.g) ? `${F.delta(e.g)} em doze meses` : null),
        kpi('Lucro líquido', F.brlMil(e.ll), 'rep', v && v.pl != null ? `P/L de ${F.mult(v.pl)}` : null),
        kpi('Patrimônio líquido', F.brlMil(e.pl), 'rep', v && v.pvp != null ? `P/VP de ${F.mult(v.pvp)}` : null),
        kpi('Ativo total', F.brlMil(e.at), 'rep'),
        kpi('ROE', F.pct(e.roe), 'calc'));
    }
    return h('div', { class: 'kpis' }, out);
  }

  const fin = { anual: frame(pack, 'anual'), tri: frame(pack, 'tri') };
  const lastN = (a, n) => a.slice(Math.max(0, a.length - n));
  const toBRL = (a) => a.map((x) => (F.ok(x) ? x * 1e3 : null));
  const srcFin = `Fonte: CVM, demonstrações financeiras padronizadas (DFP) e informações trimestrais (ITR)${cad.consol === 'con' ? ', consolidado' : ', individual'}.`;

  function chartHistory() {
    const fr = fin.anual, n = Math.min(fr.p.length, 11);
    const labels = lastN(fr.labels, n);
    const series = tpl === 'g'
      ? [{ name: 'Receita líquida', values: toBRL(lastN(fr.v.receita || [], n)) }, { name: 'EBITDA', values: toBRL(lastN(fr.v.ebitda || [], n)) }]
      : [{ name: tpl === 'b' ? 'Receita da intermediação' : 'Receita das operações', values: toBRL(lastN(fr.v.receita || [], n)) }, { name: 'Lucro líquido', values: toBRL(lastN(fr.v.lucro_liquido || [], n)) }];
    return vizBlock({
      title: tpl === 'g' ? 'Receita líquida e EBITDA' : 'Receita e lucro líquido', unit: 'R$, por exercício', foot: srcFin + (tpl === 'g' ? ' EBITDA = EBIT + depreciação e amortização, sem ajustes.' : ''),
      chart: () => G.columns({ labels, series, tipFmt: (x) => F.brl(x), label: 'Receita e resultado por exercício' }),
      table: () => miniTable(['Exercício', ...series.map((x) => x.name)], labels.map((l, i) => [l, ...series.map((x) => F.brl(x.values[i]))])),
    });
  }

  function chartMargins() {
    const fr = fin.anual, n = Math.min(fr.p.length, 11);
    const labels = lastN(fr.labels, n);
    const mk = (name, key) => ({ name, values: lastN(derive(fr, key, e), n) });
    const series = tpl === 'g' ? [mk('Margem bruta', 'm:lucro_bruto'), mk('Margem EBITDA', 'm:ebitda'), mk('Margem líquida', 'm:lucro_liquido')]
      : [mk('ROE', 'x:roe'), mk('Margem líquida', 'm:lucro_liquido')];
    return vizBlock({
      title: tpl === 'g' ? 'Margens' : 'Retorno e margem', unit: '% por exercício', foot: srcFin,
      chart: () => G.lines({ labels, series, fmt: (x) => F.pct(x, 0), tipFmt: (x) => F.pct(x, 1), label: 'Margens por exercício' }),
      table: () => miniTable(['Exercício', ...series.map((x) => x.name)], labels.map((l, i) => [l, ...series.map((x) => F.pct(x.values[i]))])),
    });
  }

  function chartQuarters() {
    const fr = fin.tri, n = Math.min(fr.p.length, 12);
    if (n < 2) return null;
    const labels = lastN(fr.labels, n);
    const second = tpl === 'g' ? ['EBITDA', 'ebitda'] : ['Lucro líquido', 'lucro_liquido'];
    const series = [{ name: 'Receita', values: toBRL(lastN(fr.v.receita || [], n)) }, { name: second[0], values: toBRL(lastN(fr.v[second[1]] || [], n)) }];
    return vizBlock({
      title: 'Trimestres', unit: 'R$, trimestre isolado', foot: srcFin + ' O quarto trimestre é o exercício menos os nove meses.',
      chart: () => G.columns({ labels, series, tipFmt: (x) => F.brl(x), label: 'Receita e resultado por trimestre' }),
      table: () => miniTable(['Trimestre', ...series.map((x) => x.name)], labels.map((l, i) => [l, ...series.map((x) => F.brl(x.values[i]))])),
    });
  }

  function chartPrice() {
    // Mesma ordem e mesma cor por código nas duas séries: a cor acompanha o papel, não a posição na lista.
    const rank = (tk) => { const i = e.tks.indexOf(tk); return i < 0 ? 99 : i; };
    const sorted = (rows) => [...(rows || [])].sort((a, b) => rank(a[0]) - rank(b[0]) || (a[0] < b[0] ? -1 : 1)).slice(0, 3);
    const px = sorted(pack.px), pxd = sorted(pack.pxd);
    if (!px.length && !pxd.length) return null;
    const codes = [...new Set([...pxd, ...px].map((r) => r[0]))].sort((a, b) => rank(a) - rank(b) || (a < b ? -1 : 1));
    const hue = (tk) => `var(--s${(codes.indexOf(tk) % 8) + 1})`;
    const monthly = () => {
      const months = [...new Set(px.flatMap(([, a]) => a.map((r) => r[0])))].sort();
      return {
        labels: months.map((m) => F.mon(m + '-01')), full: null, head: 'Mês', label: 'Cotação de fechamento mensal',
        series: px.map(([tk, a]) => { const map = new Map(a); return { name: tk, color: hue(tk), values: months.map((m) => map.get(m) ?? null) }; }),
      };
    };
    // pxd = [código, primeira data, dias corridos desde ela, fechamentos]: dia sem negócio fica sem ponto e a linha passa direto
    const daily = () => {
      const maps = pxd.map(([tk, d0, offs, vals]) => [tk, new Map(offs.map((o, i) => [new Date(Date.parse(d0) + o * 864e5).toISOString().slice(0, 10), vals[i]]))]);
      const days = [...new Set(maps.flatMap(([, m]) => [...m.keys()]))].sort();
      return {
        labels: days.map((d) => `${d.slice(8)}/${d.slice(5, 7)}`), full: days.map((d) => F.date(d)), head: 'Pregão', label: 'Cotação de fechamento diário',
        series: maps.map(([tk, m]) => ({ name: tk, color: hue(tk), values: days.map((d) => m.get(d) ?? null) })),
      };
    };
    let range = pxd.length ? 'dia' : 'mes', mode = 'chart';
    const body = h('div');
    const btn = h('button', { class: 'btn sm bare', type: 'button', title: 'Alternar entre gráfico e tabela' });
    const draw = () => {
      const d = range === 'dia' ? daily() : monthly();
      set(body, mode === 'chart'
        ? G.lines({ labels: d.labels, series: d.series, connect: true, fmt: (x) => F.num(x, x < 10 ? 1 : 0), tipFmt: (x) => 'R$ ' + F.num(x, 2), label: d.label,
          tipTitle: d.full ? (_, i) => d.full[i] : null })
        : h('div', { style: { overflow: 'auto', maxHeight: '300px' } },
          miniTable([d.head, ...d.series.map((x) => x.name)], (d.full || d.labels).map((l, i) => [l, ...d.series.map((x) => F.num(x.values[i], 2))]).reverse())));
      set(btn, icon(mode === 'chart' ? 'table' : 'chart', 14), mode === 'chart' ? 'Tabela' : 'Gráfico');
    };
    btn.addEventListener('click', () => { mode = mode === 'chart' ? 'table' : 'chart'; draw(); });
    const seg = pxd.length && px.length ? segmented([['dia', 'Diário (B3)'], ['mes', 'Mensal (CVM)']], range, (v) => { range = v; draw(); }, 'Série de cotações') : null;
    draw();
    return block({
      title: 'Cotação', unit: pxd.length ? 'R$ por ação, fechamento' : 'R$ por ação, fechamento do mês', actions: [seg, btn], body,
      foot: (pxd.length ? 'Fonte: B3, cotações históricas do mercado à vista (fechamento de cada pregão)' + (px.length ? '; a série mensal vem da CVM, do preço que os fundos informam para a posição de fim de mês. ' : '. ')
        : 'Fonte: CVM, composição das carteiras de fundos (preço que os fundos informam para a posição de fim de mês). ')
        + 'Séries sem ajuste por proventos, desdobramentos ou grupamentos.',
    });
  }

  /** Evento que muda a quantidade de ações, como a B3 marca na especificação do papel. */
  const EVENTO_B3 = { G: 'grupamento', B: 'bonificação ou desdobramento', BG: 'bonificação e grupamento' };
  /** Categorias especiais de negociação no arquivo da B3 (código BDI); o lote-padrão (02) não leva nota. */
  const SITUACAO_B3 = { '05': 'sancionada', '06': 'concordatária', '07': 'em recuperação extrajudicial', '08': 'em recuperação judicial',
    '09': 'em regime de administração especial temporária', '11': 'sob intervenção' };

  /** Faixa de 52 semanas com a posição do preço: mínima, régua e máxima. */
  const rangeBar = (px, lo, hi) => {
    if (!(hi > 0) || !(lo > 0) || hi <= lo) return F.DASH;
    const pos = Math.max(0, Math.min(1, (px - lo) / (hi - lo)));
    return h('span', { class: 'rng', title: `Mínima de R$ ${F.num(lo, 2)} e máxima de R$ ${F.num(hi, 2)} em 52 semanas; o preço está a ${F.pct(pos, 0)} do caminho` },
      F.num(lo, 2), h('i', null, h('b', { style: { left: `${(pos * 100).toFixed(1)}%` } })), F.num(hi, 2));
  };

  /** O pregão oficial: fechamento, média de 90 dias, faixa de 52 semanas e giro, do arquivo de cotações históricas da B3. */
  function b3Block() {
    if (!e.b3s) return null;
    const rows = e.tks.map((tk) => [tk, e.b3s.get(tk), S.closeQuote(e, tk)]).filter(([, st, q]) => st && q && q.src === 'b3');
    if (!rows.length) return null;
    const last = rows.reduce((m, [, , q]) => (q.dt > m ? q.dt : m), '');
    const table = h('table', { class: 't' },
      h('thead', null, h('tr', null, h('th', null, 'Código'), h('th', { class: 'num' }, 'Fechamento (R$)'), h('th', null, 'Pregão'), h('th', { class: 'num' }, 'No pregão'),
        h('th', { class: 'num', title: 'Volume financeiro dividido pela quantidade negociada nos 90 dias corridos até o último pregão' }, 'Média de 90 dias'),
        h('th', { class: 'num' }, 'Contra a média'), h('th', null, 'Faixa de 52 semanas'),
        h('th', { class: 'num', title: 'Volume financeiro médio por pregão nos últimos 21 pregões; dia sem negócio conta como zero' }, 'Giro médio, 21 pregões'),
        h('th', { class: 'num', title: 'Volume financeiro médio por pregão nos últimos 63 pregões; dia sem negócio conta como zero' }, '63 pregões'),
        h('th', { class: 'num', title: 'Pregões em que o papel teve negócio, entre os últimos 63' }, 'Dias com negócio'))),
      h('tbody', null, rows.map(([tk, st, q]) => h('tr', null,
        h('td', { class: 'tk' }, tk),
        h('td', { class: 'num rep' }, F.num(q.px, 2)),
        h('td', { class: q.dt < last ? 'muted' : null, title: q.dt < last ? 'Sem negócio no pregão mais recente' : null }, F.date(q.dt)),
        h('td', { class: 'num ' + (st.prev && q.px < st.prev ? 'neg' : 'calc'), title: st.prev ? `Contra o fechamento de ${F.date(st.dtPrev)}, de R$ ${F.num(st.prev, 2)}` : null },
          st.prev ? F.delta(q.px / st.prev - 1) : F.DASH),
        h('td', { class: 'num calc', title: st.dias90 ? `${F.plural(st.dias90, 'pregão', 'pregões')} com negócio na janela` : null }, F.ok(st.media90) ? F.num(st.media90, 2) : F.DASH),
        h('td', { class: 'num ' + (F.ok(st.media90) && q.px < st.media90 ? 'neg' : 'calc') }, F.ok(st.media90) ? F.delta(q.px / st.media90 - 1) : F.DASH),
        h('td', null, rangeBar(q.px, st.min52, st.max52)),
        h('td', { class: 'num calc' }, F.ok(st.giro21) ? F.brl(st.giro21, false) : F.DASH),
        h('td', { class: 'num calc' }, F.ok(st.giro63) ? F.brl(st.giro63, false) : F.DASH),
        h('td', { class: 'num calc' }, st.pregoes63 ? `${st.dias63} de ${st.pregoes63}` : F.DASH)))));
    // Notas por papel: faixa com menos de 52 semanas de dados, evento que muda a base das ações, variação extrema
    // sem evento e categoria especial de negociação.
    const day = (d) => Date.parse(d) / 864e5;
    const curta = rows.filter(([, st, q]) => st.desde && !st.quebra && day(q.dt) - day(st.desde) < 350).map(([tk, st]) => `${tk} desde ${F.date(st.desde)}`);
    const eventos = rows.filter(([, st]) => st.quebra).map(([tk, st]) => `A B3 marcou ${EVENTO_B3[st.evento] || 'evento societário'} de ${tk} em ${F.date(st.quebra)}: `
      + 'média e faixa contam só os pregões a partir dessa data.');
    const saltos = rows.filter(([, st]) => st.salto && F.ok(st.saltoVar)).map(([tk, st]) => `${tk} ${st.saltoVar > 0 ? 'subiu' : 'caiu'} ${F.pct(Math.abs(st.saltoVar))} de um pregão para o outro em `
      + `${F.date(st.salto)}, sem evento societário marcado pela B3` + (day(last) - day(st.salto) < 90 ? ': a média de 90 dias junta preços de antes e de depois.' : '.'));
    const especiais = rows.filter(([, st]) => SITUACAO_B3[st.bdi]).map(([tk, st]) => `A B3 negocia ${tk} na categoria de companhia ${SITUACAO_B3[st.bdi]}.`);
    const raros = rows.filter(([, , q]) => q.thin).map(([tk]) => `${thinTxt(tk)}: sem negociação regular, o fechamento não é preço de mercado da classe`
      + (e.v && e.v.thinOut.includes(tk) ? ' e fica fora do valor de mercado.' : '.'));
    return block({ title: 'Negociação na B3', unit: 'R$ por ação; giro em R$ por pregão', flush: true, scrollX: true, body: table,
      foot: 'Fonte: B3, cotações históricas do mercado à vista (lote-padrão), sem ajuste por proventos. Média de 90 dias: volume financeiro dividido pela quantidade negociada nos 90 dias '
        + 'corridos até o último pregão. Giro médio: volume financeiro por pregão; dia sem negócio conta como zero.'
        + (curta.length ? ` A base tem menos de 52 semanas de pregões: a faixa conta ${curta.join(', ')}.` : '')
        + [...eventos, ...saltos, ...especiais, ...raros].map((x) => ' ' + x).join('') });
  }

  /** O pregão do dia para os códigos da companhia (só com as cotações do dia ligadas). */
  function pregao() {
    if (!L.isOn()) return null;
    const rows = e.tks.map((tk) => [tk, S.live.rows.get(tk)]).filter(([, q]) => q);
    if (!rows.length) return null;
    const range = (q) => rangeBar(q.px, q.lo, q.hi);
    const table = h('table', { class: 't' },
      h('thead', null, h('tr', null, h('th', null, 'Código'), h('th', { class: 'num' }, 'Último (R$)'), h('th', { class: 'num' }, 'Dia'), h('th', { class: 'num' }, 'Fech. anterior'),
        h('th', { class: 'num' }, 'Contra a máxima'), h('th', null, 'Faixa de 52 semanas'), h('th', { class: 'num' }, 'Giro médio'), h('th', null, 'Negócio'))),
      h('tbody', null, rows.map(([tk, q]) => h('tr', null,
        h('td', { class: 'tk' }, tk),
        h('td', { class: 'num rep' }, F.num(q.px, 2)),
        h('td', { class: 'num ' + (q.prev && q.px < q.prev ? 'neg' : 'calc') }, q.prev ? F.delta(q.px / q.prev - 1) : F.DASH),
        h('td', { class: 'num rep' }, q.prev ? F.num(q.prev, 2) : F.DASH),
        h('td', { class: 'num ' + (q.hi && q.px < q.hi ? 'neg' : 'calc') }, q.hi ? F.delta(q.px / q.hi - 1) : F.DASH),
        h('td', null, range(q)),
        h('td', { class: 'num calc', title: 'Quantidade média negociada por dia vezes o último preço' }, q.volavg ? F.brl(q.volavg * q.px, false) : F.DASH),
        h('td', { class: 'muted' }, F.dhm(q.t))))));
    return block({ title: 'Pregão', unit: 'R$ por ação', flush: true, scrollX: true, body: table,
      foot: `Fonte: Google Finance, pela sua planilha${S.live.delay ? `; atraso de ${S.live.delay} minutos` : ''}. Giro médio em R$ por dia: a quantidade média que a fonte informa vezes o último preço.` });
  }

  /** Há cotação, mas não quantidade de ações conferida: é isso, e não a cotação, que impede o valor de mercado. */
  const semAcoes = () => !e.v && !(e.acoes > 0) && !((e.q_on || 0) + (e.q_pn || 0) > 0) && e.tks.some((tk) => S.quote(e, tk));

  /** O que se sabe da negociação de um papel sem negociação regular (ver store.js, thinPaper). */
  const thinTxt = (tk) => {
    const st = e.b3s?.get(tk);
    return st && st.pregoes63 && S.closeQuote(e, tk)?.src === 'b3'
      ? (st.dias63 ? `${tk} teve negócio em ${st.dias63} dos últimos ${st.pregoes63} pregões` : `${tk} não teve negócio nos últimos ${st.pregoes63} pregões`)
      : `${tk} não tem negócio na B3 há mais de cem dias`;
  };
  /** Por que o valor de mercado é aproximado, quando é. */
  const approxNote = (v) => {
    if (!v || !v.approx) return '';
    if (v.thinUsed.length) return ` Valor aproximado: ${F.enumera(v.thinUsed.map(thinTxt))}; é papel sem negociação regular e, na falta de outra cotação, vale essa.`;
    if (v.thinOut.length) {
      const tk = v.recipe[0][0];
      return ` Valor aproximado: ${F.enumera(v.thinOut.map(thinTxt))}; preço de papel sem negociação regular fica fora da conta, e `
        + (tk.slice(4) === '11' ? `todas as ações são avaliadas pela unit ${tk}, dividida pela sua composição.` : `a cotação de ${tk} vale para todas as ações.`)
        + ' Para avaliar a classe por outro preço, digite a cotação dela.';
    }
    return ' Valor aproximado: nem todas as classes de ação têm cotação própria.';
  };

  /** Do valor de mercado ao valor da firma, com as cotações editáveis. */
  function bridge() {
    if (!e.tks.length) return null;
    const v = e.v;
    const cls = new Map((cad.tickers || []).map((t) => [t[0], t[1]]));
    const lines = v ? v.recipe.map(([tk, mult]) => ({ tk, mult })) : e.tks.slice(0, 3).map((tk) => ({ tk, mult: null }));
    // Papel sem negociação regular, fora da conta: a linha fica para quem quiser avaliar a classe por um preço digitado.
    if (v) for (const tk of v.thinOut) lines.push({ tk, mult: null, out: true });
    // `out`: papel fora da conta. A célula fica vazia, com o preço do negócio isolado só como referência, e aceita até esse mesmo preço.
    const cell = (tk, out) => {
      const q = S.quote(e, tk), base = S.baseQuote(e, tk)?.px;
      const inp = h('input', { class: 'cellin', inputmode: 'decimal', value: q && !out ? F.num(q.px, 2) : '', placeholder: base != null ? F.num(base, 2) : 'digite',
        title: out ? `Fora da conta. Último negócio a R$ ${base != null ? F.num(base, 2) : '–'}: digite um preço para avaliar a classe por ele`
          : q?.src === 'live' ? `Último negócio de ${F.dhm(q.t)}` : q?.src === 'b3' ? `Fechamento de ${F.date(q.dt)} na B3`
          : q?.src === 'cvm' ? `Fechamento de ${F.date(q.dt)}, pelo preço que os fundos informaram à CVM` : q ? 'Cotação digitada por você' : 'Sem cotação: digite',
        'aria-label': `Cotação de ${tk}, em reais por ação` });
      inp.addEventListener('change', () => {
        const x = F.parse(inp.value);
        if (x == null || x <= 0 || (!out && base != null && Math.abs(x - base) < 0.005)) precos.remove(tk);
        else precos.put(tk, { px: x, em: new Date().toISOString().slice(0, 10) });
      });
      inp.addEventListener('keydown', (ev) => { if (ev.key === 'Enter') inp.blur(); });
      return inp;
    };
    const tr = (label, value, kind, o = {}) => h('tr', { class: o.cls || null },
      h('th', { class: 'lbl', scope: 'row', colspan: o.span ? null : 3 }, label), o.span || null,
      h('td', { class: 'num ' + (F.ok(value) && value < 0 ? 'neg' : o.rep ? 'rep' : 'calc') }, kind === 'mult' ? F.mult(value) : F.money(value)));
    const pre = new Set(v ? v.pre : []);
    const rows = lines.map(({ tk, mult, out }) => h('tr', null,
      h('th', { class: 'lbl', scope: 'row' }, h('span', { class: 'tk' }, tk), ' ', h('span', { class: 'muted' }, cls.get(tk) || ''),
        out ? h('span', { class: 'chip warn', style: { marginLeft: '6px' }, title: `${thinTxt(tk)}: sem negociação regular, o preço não entra no valor de mercado. Digite uma cotação para avaliar a classe por ela.` }, 'fora da conta') : null,
        pre.has(tk) ? h('span', { class: 'chip warn', style: { marginLeft: '6px' }, title: 'Cotação anterior ao grupamento ou desdobramento: multiplica a quantidade de ações de antes do evento' }, 'base anterior') : null,
        S.dayChange(tk) != null && !S.overrides.has(tk) ? h('span', { class: 'daychg ' + (S.dayChange(tk) < 0 ? 'neg' : 'calc'), title: 'Variação do dia, contra o fechamento anterior' }, F.delta(S.dayChange(tk))) : null),
      h('td', { class: 'num calc', title: pre.has(tk) ? 'Ações de antes do grupamento ou desdobramento, na mesma base da cotação, sem as mantidas em tesouraria' : 'Ações consideradas, sem as mantidas em tesouraria' }, mult != null ? F.int(Math.round(mult)) : F.DASH),
      h('td', { style: { padding: 0 } }, cell(tk, out)),
      h('td', { class: 'num calc' }, mult != null && S.quote(e, tk) ? F.money((S.quote(e, tk).px * mult) / 1e3) : F.DASH)));
    rows.push(tr('Valor de mercado', v ? v.cap : null, 'money', { cls: 'sub' }));
    if (tpl === 'g') {
      rows.push(tr('(+) Dívida bruta', e.db, 'money'), tr('(−) Caixa e aplicações', F.ok(e.cx) ? -e.cx : null, 'money'),
        tr('(+) Participação de não controladores', e.mino, 'money', { rep: true }),
        tr('Valor da firma', v ? v.ev : null, 'money', { cls: 'tot' }),
        tr('Valor da firma / receita', v ? v.evrec : null, 'mult'), tr('Valor da firma / EBITDA', v ? v.evebitda : null, 'mult'),
        tr('Valor da firma / EBIT', v ? v.evebit : null, 'mult'));
    }
    rows.push(tr('Preço / lucro', v ? v.pl : null, 'mult'), tr('Preço / valor patrimonial', v ? v.pvp : null, 'mult'));
    const table = h('table', { class: 't model', style: { tableLayout: 'fixed' } },
      h('colgroup', null, h('col'), h('col', { style: { width: '112px' } }), h('col', { style: { width: '84px' } }), h('col', { style: { width: '104px' } })),
      h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Classe'), h('th', { class: 'num', scope: 'col' }, 'Ações'), h('th', { class: 'num', scope: 'col' }, 'Cotação (R$)'), h('th', { class: 'num', scope: 'col' }, 'Valor'))),
      h('tbody', null, rows));
    const semBase = S.hasB3 ? 'sem negócio na B3 nos últimos cem dias e sem preço nas carteiras de fundos (CVM)' : 'sem fechamento na CVM';
    const dtq = semAcoes() ? 'Há cotação, mas não quantidade de ações conferida: sem ela não há valor de mercado, e outra cotação não muda isso. '
      : !v ? (L.state.phase === 'on' ? `Sem negócio recente na planilha de cotações e ${semBase}. Digite a cotação para calcular. `
      : S.hasB3 ? 'Sem negócio na B3 nos últimos cem dias e sem preço nas carteiras de fundos (CVM). Ligue as cotações do dia ou digite a cotação para calcular. '
        : 'A CVM não tem cotação recente desta ação: poucos fundos a carregam. Ligue as cotações do dia ou digite a cotação para calcular. ')
      : L.sourceNote(v);
    return block({
      title: 'Do valor de mercado ao valor da firma', unit: F.unitLabel(), flush: true, scrollX: true, body: table,
      foot: dtq + (semAcoes() ? '' : 'Células amarelas aceitam outra cotação e recalculam tudo. ')
        + (audOf('acoes') ? audOf('acoes')[2] : 'Ações conforme o formulário de referência' + (cad.dt_acoes ? ` de ${F.date(cad.dt_acoes)}` : '') + '.')
        + ' Balanço de ' + F.mon(e.dt) + '.'
        + (pre.size ? ' A cotação marcada como base anterior é de antes do grupamento ou desdobramento e multiplica a quantidade de ações de antes do evento.' : '')
        + (semLlc ? ' Preço / lucro em branco: a companhia não informa o lucro dos controladores e tem não controladores relevantes.' : '')
        + approxNote(v),
    });
  }

  function about() {
    const site = S.https(cad.site);
    return block({
      title: 'Sobre', body: [
        cad.atividade ? h('p', { class: 'about', style: { marginBottom: '12px' } }, cad.atividade) : null,
        facts([
          ['Sede', cad.municipio ? `${F.title(cad.municipio)}${cad.uf ? ', ' + cad.uf : ''}` : null],
          ['Controle', CTRL[cad.controle] || F.title(cad.controle || '')],
          ['Registro na CVM', cad.dt_registro ? `${F.date(cad.dt_registro)}, ${cad.categoria || ''}` : null],
          ['Constituição', cad.dt_constituicao ? F.date(cad.dt_constituicao) : null],
          ['Listagem', cad.segmento],
          ['Empregados', F.ok(cad.empregados) ? F.int(cad.empregados) : null],
          ['Ações em circulação', F.ok(cad.free_float) ? F.pct(cad.free_float / 100, 1) + ' do capital' : null],
          ['Acionistas', F.ok(cad.acionistas_pf) ? `${F.int(cad.acionistas_pf)} pessoas físicas, ${F.int(cad.acionistas_pj)} jurídicas, ${F.int(cad.acionistas_inst)} institucionais` : null],
          ['Auditor', F.title(cad.auditor || '')],
          ['Relações com investidores', [F.title(cad.dri_nome || ''), cad.dri_email ? `, ${cad.dri_email}` : '']],
          ['Site', site ? h('a', { href: site, target: '_blank', rel: 'noopener noreferrer' }, site.replace(/^https:\/\/(www\.)?/, '').replace(/\/$/, '')) : null],
        ])],
      foot: `Fonte: CVM, formulário cadastral e formulário de referência${cad.fre_dt ? ' de ' + F.year(cad.fre_dt) : ''}.`,
    });
  }

  function topHolders() {
    const direct = (pack.acionistas || []).filter((a) => a[1] == null && F.ok(a[7]) && a[7] > 0).sort((a, b) => b[7] - a[7]).slice(0, 7);
    if (!direct.length) return null;
    return block({
      title: 'Principais acionistas', unit: '% do capital total',
      body: G.hbars({ rows: direct.map((a) => ({ label: F.title(a[2]), value: a[7], sub: a[8] ? 'controlador' : '' })), fmt: (x) => F.pct(x / 100, 1), max: Math.max(...direct.map((a) => a[7])) }),
      foot: ['Fonte: CVM, formulário de referência. ', h('a', { href: `#${route.key}-acionistas` }, 'Ver a cadeia societária e os fundos detentores')],
    });
  }

  function recentEvents() {
    const all = pack.eventos || [];
    const pickd = all.filter((x) => isMna(x[1], x[3])).slice(0, 7);
    const rows = pickd.length ? pickd : all.slice(0, 7);
    if (!rows.length) return null;
    return block({
      title: pickd.length ? 'Movimentos societários recentes' : 'Últimos comunicados', flush: true,
      body: h('table', { class: 't feed' }, h('tbody', null, rows.map((x) => h('tr', null,
        h('td', { class: 'd' }, F.dshort(x[0])),
        h('td', { class: 'what' }, x[2] || S.CLASSES[x[1]] || x[1], ' ', h('span', { class: 'chips' }, (x[3] || []).slice(0, 2).map((t) => h('span', { class: 'chip' }, S.TAGS[t] || t)))),
        h('td', { style: { width: '30px' } }, extLink(S.ipeUrl(x[4]), 'Abrir o documento na CVM')))))),
      foot: ['Fonte: CVM, documentos eventuais. ', h('a', { href: `#${route.key}-eventos` }, 'Ver todos')],
    });
  }

  function resumo() {
    const noFin = !fin.anual.p.length;
    return [
      kpis(),
      h('div', { class: 'small faint', style: { padding: '5px 12px 6px', borderBottom: '1px solid var(--grid)' } },
        `Resultado dos ${baseTxt}; balanço de ${F.date(e.dt)}. `, cad.consol === 'con' ? 'Demonstrações consolidadas.' : 'Demonstrações individuais.',
        aud.length ? [' ', h('a', { href: `#${route.key}-conferencias`, title: 'O que o terminal conferiu nos números desta companhia' }, audLine())] : null),
      noFin ? note('Esta companhia não tem demonstrações financeiras na base da CVM desde 2010.') : null,
      pregao(),
      b3Block(),
      h('div', { class: 'cells c2' }, noFin ? null : chartHistory(), about()),
      h('div', { class: 'cells c11' }, chartPrice(), noFin ? null : chartMargins()),
      h('div', { class: 'cells c11' }, bridge(), noFin ? null : chartQuarters()),
      h('div', { class: 'cells c11' }, recentEvents(), topHolders()),
      cadeBlock(6),
      bndesBlock(),
    ];
  }

  // Financiamentos do BNDES ao mesmo CNPJ (raiz); o bloco só aparece se houver contrato.
  function bndesBlock() {
    const slot = h('div');
    S.has('bndes').then(async (yes) => {
      if (!yes) return;
      const raiz = F.digits(e.cnpj).slice(0, 8);
      const c = (await S.bndes()).byRaiz.get(raiz);
      if (!c) return;
      const { bndesTable } = await import('./privadas.js');
      const tbl = await bndesTable(raiz, 8);
      if (tbl) set(slot, block({ title: 'Financiamentos do BNDES', unit: `${F.plural(c.contratos, 'contrato', 'contratos')} desde 2002, ${F.brl(c.valor)} contratados`, body: tbl }));
    }).catch((err) => console.error(err));
    return slot;
  }

  /* ---------------------------------------------------------------- demonstrações */

  function statements() {
    const f = st.fin;
    let table, name, unitNote;
    if (f.view === 'std') {
      const fr = fin[f.mode];
      const n = f.full ? fr.p.length : Math.min(fr.p.length, f.mode === 'tri' ? 10 : 9);
      const rows = [];
      let pending = null;
      for (const [key, label, kind, cls, dec] of MODEL[tpl] || MODEL.g) {
        if (key === '#') { pending = { cls: 'grp', label }; continue; }
        const full = key.includes(':') ? derive(fr, key, e) : fr.v[key];
        if (!full) continue;
        const values = lastN(full, n);
        if (!values.some(F.ok)) continue;
        if (pending) { rows.push(pending); pending = null; }
        const k = kind === 'rep' || kind === 'calc' ? 'money' : kind;
        rows.push({ label, values, kind: k, rep: kind === 'rep', cls, dec, indent: k !== 'money' && cls === 'dim' ? 1 : 0 });
      }
      table = sheet({ corner: F.unitLabel(), head: lastN(fr.labels, n), rows });
      name = `${e.code} ${f.mode === 'tri' ? 'trimestral' : 'anual'}`;
      unitNote = 'Contas padronizadas pelo terminal a partir do plano de contas da CVM. Azul é dado reportado; preto é cálculo do terminal.';
    } else {
      const rep = pack.rep || { p: [] };
      const list_ = rep[f.stmt] || [];
      const bal = f.stmt === 'bpa' || f.stmt === 'bpp';
      const rows = list_.map(([conta, ds, values]) => {
        const depth = (conta.match(/\./g) || []).length;
        const strong = bal ? depth <= 1 : depth === 1 && /^(resultado|lucro|caixa l[ií]quido)/i.test(ds);
        return { label: `${conta}  ${ds}`, title: ds, values, kind: 'money', rep: true, indent: Math.min(4, Math.max(0, depth - 1)), cls: bal && depth === 0 ? 'tot' : strong ? 'sub' : null };
      });
      table = sheet({ corner: F.unitLabel(), head: rep.p.map((d) => F.fy(d)), rows, labelWidth: 380 });
      name = `${e.code} ${{ dre: 'resultado', bpa: 'ativo', bpp: 'passivo', dfc: 'fluxo de caixa' }[f.stmt]}`;
      unitNote = 'Contas exatamente como a companhia informou à CVM, nos seis últimos exercícios.';
    }
    const redraw = () => show('demonstracoes', true);
    const tools = h('div', { class: 'vtools' },
      segmented([['std', 'Padronizado'], ['rep', 'Como reportado']], f.view, (x) => { f.view = x; redraw(); }, 'Formato'),
      f.view === 'std'
        ? [segmented([['anual', 'Anual'], ['tri', 'Trimestral']], f.mode, (x) => { f.mode = x; redraw(); }, 'Periodicidade'),
          toggle('Histórico completo', f.full, (x) => { f.full = x; redraw(); })]
        : segmented([['dre', 'Resultado'], ['bpa', 'Ativo'], ['bpp', 'Passivo'], ['dfc', 'Fluxo de caixa']], f.stmt, (x) => { f.stmt = x; redraw(); }, 'Demonstração'),
      h('span', { class: 'grow' }),
      docLink('DFP na CVM', cad.docs?.dfp?.[1]), docLink('ITR na CVM', cad.docs?.itr?.[1]),
      exportButtons(() => ({ matrix: table.matrix(), rowKinds: table.rowKinds(), kinds: [], name,
        notes: [`${e.nome} (${cad.cnpj}). ${srcFin} Valores em ${F.unitLabel()}.`, `Gerado pelo Revenaz Terminal em ${F.date(new Date().toISOString())}.`] })));
    queueMicrotask(() => table.scrollEnd());
    return [tools, table, h('div', { class: 'blk-f' }, unitNote + ' ' + srcFin)];
  }

  /* ---------------------------------------------------------------- acionistas */

  function holders() {
    const all = pack.acionistas || [];
    const kids = new Map();
    for (const a of all) { const k = a[1] ?? ''; if (!kids.has(k)) kids.set(k, []); kids.get(k).push(a); }
    const last = (a) => (/^(outros|a[cç][oõ]es (em )?tesouraria)/i.test(a[2]) ? 1 : 0);
    const flat = [];
    // Linhas de preenchimento do formulário ("Outros" 0% ou 100%, tesouraria zerada) não informam nada.
    const filler = (a, depth) => last(a) && (depth > 0 ? !(a[7] > 0 && a[7] < 100) : /tesouraria/i.test(a[2]) && !(a[7] > 0));
    const walk = (parent, depth, seen) => {
      for (const a of (kids.get(parent) || []).sort((x, y) => last(x) - last(y) || (y[7] || 0) - (x[7] || 0))) {
        if (filler(a, depth)) continue;
        flat.push({ a, depth });
        if (depth < 4 && !seen.has(a[0])) walk(a[0], depth + 1, new Set([...seen, a[0]]));
      }
    };
    walk('', 0, new Set());
    const pc = (x) => (F.ok(x) ? F.pct(x / 100, 2) : F.DASH);
    const tree = flat.length ? h('table', { class: 't model' },
      h('thead', null, h('tr', null, ['Acionista', 'Tipo', 'CNPJ', 'País'].map((x) => h('th', { scope: 'col' }, x)),
        ['Ordinárias', 'Preferenciais', 'Capital total'].map((x) => h('th', { class: 'num', scope: 'col' }, x)), h('th', { scope: 'col' }, 'Atualizado'))),
      h('tbody', null, flat.map(({ a, depth }) => {
        const inv = a[4] ? idx.byCnpj.get(F.digits(a[4])) : null;
        return h('tr', { class: depth ? 'dim' : null },
          h('td', { class: 'lbl' + (depth ? ' i' + depth : ''), title: a[2] }, inv ? h('a', { href: `#empresa-${inv.cd}` }, F.title(a[2])) : F.title(a[2]), ' ',
            a[8] ? h('span', { class: 'chip' }, 'controlador') : null, a[9] ? h('span', { class: 'chip k' }, 'acordo') : null),
          h('td', null, a[3] === 'PJ' ? 'Jurídica' : a[3] === 'PF' ? 'Física' : ''), h('td', { class: 'muted' }, a[4] && /[1-9]/.test(a[4]) ? a[4] : ''), h('td', null, a[10] || ''),
          h('td', { class: 'num rep' }, pc(a[5])), h('td', { class: 'num rep' }, pc(a[6])), h('td', { class: 'num rep' }, pc(a[7])),
          h('td', { class: 'muted' }, a[11] ? F.date(a[11]) : ''));
      }))) : empty('Sem posição acionária.', 'O formulário de referência desta companhia não traz a distribuição do capital.');
    const cap = block({
      title: 'Capital social', body: facts([
        ['Ações ordinárias', F.ok(cad.on_total) ? F.int(cad.on_total) : null], ['Ações preferenciais', cad.pn_total ? F.int(cad.pn_total) : null],
        ['Total', F.ok(cad.acoes_total) ? F.int(cad.acoes_total) : null], ['Em tesouraria', cad.acoes_tesouraria ? F.int(cad.acoes_tesouraria) : null],
        ['Em circulação', F.ok(cad.free_float) ? F.pct(cad.free_float / 100, 1) : null], ['Posição de', cad.dt_acoes ? F.date(cad.dt_acoes) : null]]),
      foot: (audOf('acoes') ? audOf('acoes')[2] + ' ' : '') + 'Fonte: CVM, formulário de referência (capital social) e DFP/ITR (composição do capital e tesouraria).',
    });
    const hd = pack.hold;
    // O % do capital usa as ações da data das carteiras: depois de grupamento ou desdobramento, as do balanço mais próximo dela.
    const holdBase = !hd ? '' : Array.isArray(hd.base)
      ? ` As participações são medidas sobre as ${F.int(hd.base[1])} ações do balanço de ${F.date(hd.base[0])}: a B3 marcou grupamento, bonificação ou desdobramento depois da data das carteiras.`
      : hd.base === 0 ? ' Participações em branco: a B3 marcou grupamento, bonificação ou desdobramento depois da data das carteiras, e não há quantidade de ações conferida para aquela data.'
      : hd.over ? ' Participações em branco: a soma das posições passa do total de ações informado à CVM.' : '';
    const funds = hd ? [
      block({ title: 'Gestoras com maior posição', unit: `${F.date(hd.dt)}, R$ e % do capital`, flush: true, scrollX: true,
        body: h('table', { class: 't model' }, h('thead', null, h('tr', null, h('th', { scope: 'col' }, 'Gestora'), ['Fundos', 'Posição', '% do capital'].map((x) => h('th', { class: 'num', scope: 'col' }, x)))),
          h('tbody', null, hd.g.map((g) => h('tr', null, h('td', { class: 'lbl', title: g[0] }, F.title(g[0] || 'Gestora não identificada')), h('td', { class: 'num rep' }, F.int(g[1])),
            h('td', { class: 'num rep' }, F.brl(g[2], false)), h('td', { class: 'num calc' }, F.ok(g[3]) ? F.pct(g[3] / 100, 2) : F.DASH))))),
        foot: `Fonte: CVM, composição das carteiras de fundos (CDA). ${F.int(hd.n)} fundos brasileiros somavam ${F.brl(hd.vl)}${F.ok(hd.pct) ? `, ${F.pct(hd.pct / 100, 1)} do capital` : ''}. Não inclui investidores estrangeiros nem carteiras administradas.${holdBase}` }),
      block({ title: 'Maiores fundos detentores', unit: `${F.date(hd.dt)}`, flush: true, scrollX: true,
        body: h('table', { class: 't model' }, h('thead', null, h('tr', null, ['Fundo', 'Gestora', 'Ação'].map((x) => h('th', { scope: 'col' }, x)), ['Posição', '% do capital'].map((x) => h('th', { class: 'num', scope: 'col' }, x)))),
          h('tbody', null, hd.f.map((x) => h('tr', null, h('td', { class: 'lbl', title: x[0], style: { maxWidth: '320px' } }, F.title(x[0])), h('td', { title: x[1], style: { maxWidth: '200px' } }, F.title(x[1] || '')),
            h('td', { class: 'tk' }, x[2]), h('td', { class: 'num rep' }, F.brl(x[3], false)), h('td', { class: 'num calc' }, F.ok(x[4]) ? F.pct(x[4] / 100, 2) : F.DASH))))),
        foot: 'A CVM divulga a carteira completa dos fundos com até seis meses de defasagem; por isso a data é anterior à das cotações.' }),
    ] : null;
    return [
      block({ title: 'Posição acionária', unit: '% de cada classe', flush: true, scrollX: true, body: tree,
        foot: 'Fonte: CVM, formulário de referência. Linhas recuadas são os sócios do acionista da linha acima (cadeia de controle). Pessoas físicas aparecem só pelo nome que a companhia divulga.' }),
      h('div', { class: 'cells c11' }, funds),
      h('div', { class: 'cells c11' }, cap, null),
    ];
  }

  /* ---------------------------------------------------------------- administração, grupo, eventos, pares */

  function board() {
    const rows = (pack.admins || []).map((a) => ({ nome: F.title(a[0]), orgao: orgao(a[1]), cargo: a[3] || a[2] || '', eleito: a[4], mandato: a[5] || '' }));
    if (!rows.length) return empty('Sem administradores informados.', 'O formulário de referência desta companhia não traz a composição da administração.');
    const rank = { 'Diretoria': 0, 'Diretoria e conselho': 1, 'Conselho de administração': 2, 'Conselho fiscal': 3 };
    rows.sort((a, b) => (rank[a.orgao] ?? 9) - (rank[b.orgao] ?? 9) || a.nome.localeCompare(b.nome, 'pt-BR'));
    const t = new Table({ virtual: false, stick: false, label: 'Administradores', rows, columns: [
      C.text('nome', 'Nome', (r) => r.nome, { width: 260 }), C.text('orgao', 'Órgão', (r) => r.orgao, { width: 190 }),
      C.text('cargo', 'Cargo', (r) => r.cargo, { width: 320 }), C.date('eleito', 'Eleição', (r) => r.eleito, { width: 90 }),
      C.text('mandato', 'Mandato', (r) => r.mandato, { width: 130 })] });
    return [h('div', { class: 'vtools' }, h('span', { class: 'count' }, F.plural(rows.length, 'administrador', 'administradores')), h('span', { class: 'grow' }),
      exportButtons(() => ({ matrix: t.matrix(), kinds: t.kinds(), name: `${e.code} administradores`, notes: ['Fonte: CVM, formulário de referência.'] }))),
    t.el, h('div', { class: 'blk-f' }, `Fonte: CVM, formulário de referência${cad.fre_dt ? ' de ' + F.year(cad.fre_dt) : ''}.`)];
  }

  function group() {
    const rows = (pack.part || []).map((p) => ({ nome: F.title(p[0]), cnpj: p[1] && !/^0+$/.test(p[1]) ? F.cnpj(p[1]) : '', pct: p[2], tipo: p[3] || '', local: [p[4], p[5] && !/brasil/i.test(p[5]) ? F.title(p[5]) : null].filter(Boolean).join(', '),
      valor: p[6], cd: p[7] || (p[1] ? idx.byCnpj.get(F.digits(p[1]))?.cd : null), ativ: p[8] || '' }));
    if (!rows.length) return empty('Sem participações informadas.', 'O formulário de referência desta companhia não lista controladas ou coligadas.');
    const t = new Table({ virtual: false, stick: false, label: 'Participações societárias', rows, sort: { id: 'pct', dir: -1 }, columns: [
      C.text('nome', 'Sociedade', (r) => r.nome, { width: 300, cell: (r) => (r.cd ? h('a', { href: `#empresa-${r.cd}` }, r.nome) : r.nome) }),
      C.text('cnpj', 'CNPJ', (r) => r.cnpj, { width: 140, cls: () => 'muted' }),
      { id: 'pct', label: 'Participação', align: 'r', width: 92, kind: 'pct', rep: true, get: (r) => r.pct, exp: (r) => (F.ok(r.pct) ? r.pct / 100 : null), text: (r) => (F.ok(r.pct) ? F.pct(r.pct / 100, 2) : F.DASH), cls: () => 'rep' },
      C.text('tipo', 'Vínculo', (r) => r.tipo, { width: 110 }), C.text('local', 'Local', (r) => r.local, { width: 110 }),
      C.money('valor', 'Valor contábil', (r) => r.valor, { rep: true, width: 104 }), C.text('ativ', 'Atividade', (r) => r.ativ, { width: 360 })] });
    return [h('div', { class: 'vtools' }, h('span', { class: 'count' }, F.plural(rows.length, 'sociedade', 'sociedades')), h('span', { class: 'grow' }),
      exportButtons(() => ({ matrix: t.matrix(), kinds: t.kinds(), name: `${e.code} grupo`, notes: ['Fonte: CVM, formulário de referência.'] }))),
    t.el, h('div', { class: 'blk-f' }, 'Fonte: CVM, formulário de referência (participações em sociedades). Valor contábil em ' + F.unitLabel() + ', quando informado.')];
  }

  function eventsTab() {
    const all = (pack.eventos || []).map((x) => ({ dt: x[0], classe: x[1], assunto: x[2] || '', tags: x[3] || [], link: x[4] }));
    const rows = st.ev === 'mna' ? all.filter((x) => isMna(x.classe, x.tags)) : all;
    const t = new Table({ virtual: false, stick: false, className: 'wrap', label: 'Eventos', rows, empty: 'Nenhum documento deste tipo no período.', columns: [
      C.date('dt', 'Data', (r) => r.dt, { width: 84 }), C.text('classe', 'Documento', (r) => S.CLASSES[r.classe] || r.classe, { width: 170 }),
      C.text('assunto', 'Assunto', (r) => r.assunto, { width: 560 }),
      C.text('tags', 'Tema', (r) => r.tags.map((x) => S.TAGS[x] || x).join(', '), { width: 220, cell: (r) => h('span', { class: 'chips' }, r.tags.map((x) => h('span', { class: 'chip' }, S.TAGS[x] || x))) }),
      { id: 'doc', label: '', width: 36, sortable: false, get: () => null, exp: (r) => S.ipeUrl(r.link), cell: (r) => extLink(S.ipeUrl(r.link), 'Abrir o documento na CVM') }] });
    return [h('div', { class: 'vtools' },
      segmented([['mna', 'Societários e M&A'], ['all', 'Todos']], st.ev, (x) => { st.ev = x; show('eventos', true); }, 'Filtro'),
      h('span', { class: 'count' }, F.plural(rows.length, 'documento', 'documentos')), h('span', { class: 'grow' }),
      exportButtons(() => ({ matrix: t.matrix(), kinds: t.kinds(), name: `${e.code} eventos`, notes: ['Fonte: CVM, documentos eventuais (IPE).'] }))),
    t.el, h('div', { class: 'blk-f' }, 'Fonte: CVM, documentos eventuais (fatos relevantes, comunicados, laudos, acordos de acionistas e OPAs). Até 80 documentos mais recentes; o tema é classificado pelo assunto, por regras de texto.'),
    cadeBlock()];
  }

  // Atos de concentração em que a companhia aparece como requerente; o bloco só existe se houver algum.
  function cadeBlock(limit = 40) {
    const slot = h('div');
    S.has('deals').then(async (yes) => {
      if (!yes) return;
      const rows = (await S.deals()).byCd.get(cd) || [];
      const tbl = dealsTable(el, ctx, rows, (p) => p.cd === cd, limit);
      if (tbl) set(slot, block({ title: 'Operações notificadas ao CADE', unit: F.plural(rows.length, 'ato de concentração', 'atos de concentração'), body: tbl }));
    }).catch((err) => console.error(err));
    return slot;
  }

  function peers() {
    const same = idx.list.filter((x) => x.setor === e.setor && x.sit === 'A' && F.ok(x.rec));
    if (!same.some((x) => x.cd === cd)) same.push(e);
    const t = new Table({ virtual: false, label: 'Pares do setor', rows: same, sort: { id: 'rec', dir: -1 }, rowClass: (r) => (r.cd === cd ? 'stat' : ''), onOpen: (r) => ctx.go(`empresa-${r.cd}`), columns: [
      C.text('nome', 'Companhia', (r) => r.nome, { width: 230, cell: (r) => (r.cd === cd ? h('b', null, r.nome) : h('a', { href: `#empresa-${r.cd}` }, r.nome)) }),
      C.text('tk', 'Código', (r) => r.tks[0] || '', { width: 70, cls: () => 'tk' }),
      C.money('rec', 'Receita', (r) => r.rec, { rep: true }), C.pct('g', 'Cresc.', (r) => r.g),
      C.pct('mb', 'Mg. bruta', (r) => r.mb, { width: 78 }), C.pct('me', 'Mg. EBITDA', (r) => r.me, { width: 84 }), C.pct('ml', 'Mg. líq.', (r) => r.ml),
      C.lev('alav', 'DL/EBITDA', (r) => r.alav), C.pct('roe', 'ROE', (r) => r.roe, { width: 64 }),
      C.money('cap', 'Valor de mercado', (r) => r.v?.cap ?? null, { width: 112 }), C.mult('evebitda', 'EV/EBITDA', (r) => r.v?.evebitda ?? null, { width: 80 }),
      C.mult('pe', 'P/L', (r) => r.v?.pl ?? null, { width: 60 })] });
    const near = () => {
      const base = Math.log(Math.max(1, e.rec || 1));
      return same.filter((x) => x.cd !== cd && x.rec > 0).sort((a, b) => Math.abs(Math.log(a.rec) - base) - Math.abs(Math.log(b.rec) - base)).slice(0, 8);
    };
    return [h('div', { class: 'vtools' },
      h('span', { class: 'count' }, `${F.plural(same.length, 'companhia ativa', 'companhias ativas')} em ${e.setor || 'setor não informado'}`), h('span', { class: 'grow' }),
      h('button', { class: 'btn', type: 'button', title: 'Leva esta companhia e as oito de receita mais próxima para a página de comps',
        onclick: () => { ctx.addComp(cd); for (const x of near()) ctx.addComp(x.cd); ctx.go('comps'); } }, 'Comparar com as 8 de porte mais próximo'),
      exportButtons(() => ({ matrix: t.matrix(), kinds: t.kinds(), name: `${e.code} pares`, notes: [`Fonte: CVM. Valores em ${F.unitLabel()}.`] }))),
    t.el, h('div', { class: 'blk-f' }, 'Setor conforme a classificação de atividade da CVM. Indicadores dos últimos doze meses ou do último exercício de cada companhia.')];
  }

  /* ---------------------------------------------------------------- montagem */

  /* ---------------------------------------------------------------- conferências */

  const audLine = () => {
    const parts = [`${audN.ok} de ${aud.length} conferências em ordem`];
    if (audN.nota) parts.push(F.plural(audN.nota, 'nota', 'notas'));
    if (audN.atencao) parts.push(`${F.plural(audN.atencao, 'ponto', 'pontos')} de atenção`);
    return parts.join(', ') + '.';
  };

  function checks() {
    if (!aud.length) return [empty('Sem conferências.', 'Esta base não traz as conferências automáticas. Rode o pipeline completo (make dados) para gerá-las.')];
    const table = h('table', { class: 't wrap aud' },
      h('thead', null, h('tr', null, h('th', { scope: 'col', style: { width: '190px' } }, 'Conferência'), h('th', { scope: 'col', style: { width: '104px' } }, 'Situação'), h('th', { scope: 'col' }, 'O que o terminal verificou'))),
      h('tbody', null, aud.map(([item, lv, texto]) => h('tr', null,
        h('td', { class: 'k' }, AUD_LABEL[item] || item), h('td', { class: 's' }, nivel(lv)), h('td', { class: 'x' }, texto)))));
    return [
      block({ title: 'Conferências dos números', unit: audLine(), flush: true, scrollX: true, body: table,
        foot: ['Conferências automáticas do terminal sobre as entregas da companhia à CVM, refeitas a cada atualização da base. ',
          'Nota explica uma particularidade que não muda o número; atenção pede conferência na fonte antes de usar. ',
          h('a', { href: '#fontes-qualidade' }, 'Como cada conferência é feita e o quadro de todas as companhias')] }),
    ];
  }

  const RENDER = { resumo, demonstracoes: statements, acionistas: holders, administracao: board, grupo: group, eventos: eventsTab, pares: peers, conferencias: checks };
  function show(sub, force) {
    const id = RENDER[sub] ? sub : 'resumo';
    if (id === st.sub && !force && body.firstChild) return;
    st.sub = id;
    drawSubs();
    body.scrollTop = 0;
    set(body, RENDER[id]());
  }

  set(el, head, subtabs, body);
  show(route.sub || 'resumo', true);

  return {
    onRoute(r) { show(r.sub || 'resumo'); },
    refresh() { show(st.sub, true); },
    destroy() { offWatch(); },
  };
}
