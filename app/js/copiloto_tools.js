// Ferramentas do copiloto: funções desta página que o Claude pode chamar para ler as bases já carregadas.
// Cada uma devolve pouco dado, em R$ milhões, com nomes de campo que se explicam sozinhos.
import * as F from './fmt.js';
import * as S from './store.js';
import * as I from './impacto.js';

const r1 = (v) => (F.ok(v) ? Math.round(v * 10) / 10 : null);
const mi = (v) => (F.ok(v) ? r1(v / 1e3) : null);     // demonstrações: R$ mil para R$ milhões
const miR = (v) => (F.ok(v) ? r1(v / 1e6) : null);    // valores em reais para R$ milhões
const pc = (v) => (F.ok(v) ? r1(v * 100) : null);
const num = (x) => { if (x == null || x === '') return null; const n = Number(x); return Number.isFinite(n) ? n : null; };
const str = (x) => (typeof x === 'string' || typeof x === 'number' ? String(x).trim().slice(0, 120) : '');
const clamp = (n, lo, hi, d) => { const x = Math.round(Number(n)); return Number.isFinite(x) ? Math.min(hi, Math.max(lo, x)) : d; };
const compact = (o) => Object.fromEntries(Object.entries(o).filter(([, v]) => v != null && v !== '' && !(Array.isArray(v) && !v.length)));
const MNA = new Set(['aquisicao', 'alienacao', 'fusao', 'controle', 'opa', 'fechamento', 'parceria', 'cade', 'participacao']);

const APELIDOS = {
  saude: 'Serviços Médicos', hospitais: 'Serviços Médicos', varejo: 'Comércio (Atacado e Varejo)', atacado: 'Comércio (Atacado e Varejo)', tecnologia: 'Comunicação e Informática',
  software: 'Comunicação e Informática', ti: 'Comunicação e Informática', logistica: 'Serviços Transporte e Logística', transporte: 'Serviços Transporte e Logística',
  agro: 'Agricultura (Açúcar, Álcool e Cana)', agronegocio: 'Agricultura (Açúcar, Álcool e Cana)', construcao: 'Construção Civil, Mat. Constr. e Decoração',
  incorporadoras: 'Construção Civil, Mat. Constr. e Decoração', imobiliario: 'Construção Civil, Mat. Constr. e Decoração', seguros: 'Seguradoras e Corretoras',
  mineracao: 'Extração Mineral', siderurgia: 'Metalurgia e Siderurgia', quimica: 'Petroquímicos e Borracha', farmaceutico: 'Farmacêutico e Higiene', farma: 'Farmacêutico e Higiene',
  energia: 'Energia Elétrica', eletricas: 'Energia Elétrica', saneamento: 'Saneamento, Serv. Água e Gás', telecom: 'Telecomunicações', educacao: 'Educação',
  autopecas: 'Máquinas, Equipamentos, Veículos e Peças', bens_de_capital: 'Máquinas, Equipamentos, Veículos e Peças', vestuario: 'Têxtil e Vestuário', turismo: 'Hospedagem e Turismo',
};

/** Acha o setor da CVM a partir de um texto livre; se não der, o erro lista os setores válidos para o Claude tentar de novo. */
function sectorOf(idx, text) {
  const s = F.norm(str(text)).trim();
  if (!s) return null;
  const exact = idx.setores.find((x) => F.norm(x) === s);
  if (exact) return exact;
  const alias = APELIDOS[s.replace(/\s+/g, '_')];
  if (alias && idx.setores.includes(alias)) return alias;
  const part = idx.setores.filter((x) => F.norm(x).includes(s));
  if (part.length === 1) return part[0];
  const words = s.split(/[^a-z0-9]+/).filter((w) => w.length > 3);
  const hits = idx.setores.filter((x) => words.some((w) => F.norm(x).includes(w)));
  if (hits.length === 1) return hits[0];
  throw new Error(`Setor "${str(text)}" não identificado. Setores desta base: ${idx.setores.join('; ')}.`);
}

function findCompany(idx, text) {
  const t = str(text);
  if (!t) return null;
  if (/^\d{1,6}$/.test(t) && idx.byCd.has(+t)) return idx.byCd.get(+t);
  return idx.byTicker.get(t.toUpperCase()) || S.searchCompanies(idx, t, 1)[0] || null;
}

const ORIGEM = { live: 'último negócio do dia, com atraso de 15 minutos (Google Finance, pela planilha de quem usa)', cvm: 'fechamento de fim de mês (CVM, carteiras de fundos)',
  b3: 'fechamento oficial do pregão (B3, cotações históricas)', fech: 'fechamento da B3 e, na classe sem negócio recente, preço de fim de mês das carteiras de fundos (CVM)',
  manual: 'digitada por quem usa o terminal', misto: 'parte do dia, parte de fechamento' };
/**
 * Cotação em uso de cada código da companhia, com variação do dia quando as cotações do dia estão ligadas e, quando a
 * base traz o arquivo da B3, a média de 90 dias, o giro médio diário (R$ milhões) e a faixa de 52 semanas. Evento que
 * muda a base das ações (média e faixa contam dele em diante) e variação extrema sem evento vêm junto, para o texto avisar.
 */
const EVENTO_B3 = { G: 'grupamento', B: 'bonificação ou desdobramento', BG: 'bonificação e grupamento' };
const cotacaoDe = (e) => {
  const out = e.tks.map((tk) => {
    const q = S.quote(e, tk), d = S.dayChange(tk), st = e.b3s?.get(tk);
    return q ? compact({ codigo: tk, preco: q.px, data: q.dt, origem: ORIGEM[q.src], variacao_no_dia_pct: pc(d),
      media_90_dias: st?.media90, giro_medio_diario: st && F.ok(st.giro) ? r1(st.giro / 1e6) : null, maxima_52_semanas: st?.max52, minima_52_semanas: st?.min52,
      pregoes_com_negocio_em_63: st?.dias63, sem_negociacao_regular: q.thin ? true : null,
      media_e_faixa_contam_desde: st?.quebra || null, evento_marcado_pela_b3: st?.quebra ? (EVENTO_B3[st.evento] || 'evento societário') : null,
      variacao_extrema_sem_evento: st?.salto && F.ok(st.saltoVar) ? { data: st.salto, variacao_pct: r1(st.saltoVar * 100) } : null }) : null;
  }).filter(Boolean);
  return out.length ? out : null;
};

const linha = (e) => compact({
  cvm: e.cd, nome: e.nome, ticker: S.mainTicker(e), setor: e.setor, base: e.base === 'LTM' ? `doze meses até ${e.dt}` : `exercício encerrado em ${e.dt}`,
  receita: mi(e.rec), ebitda: e.tpl === 'g' ? mi(e.ebitda) : null, margem_ebitda_pct: pc(e.me), lucro_liquido: mi(e.ll),
  divida_liquida: e.tpl === 'g' ? mi(e.dl) : null, dl_ebitda: r1(e.alav), crescimento_receita_pct: pc(e.g),
  valor_de_mercado: mi(e.v?.cap), ev: mi(e.v?.ev), ev_ebitda: r1(e.v?.evebitda), ev_receita: r1(e.v?.evrec), p_l: r1(e.v?.pl), p_vp: r1(e.v?.pvp),
});

const ORDEM = {
  receita: (e) => e.rec, ebitda: (e) => (e.tpl === 'g' ? e.ebitda : null), margem_ebitda: (e) => e.me, crescimento_receita: (e) => e.g, dl_ebitda: (e) => e.alav,
  valor_de_mercado: (e) => e.v?.cap, ev_ebitda: (e) => e.v?.evebitda, p_l: (e) => e.v?.pl, lucro_liquido: (e) => e.ll,
};

/**
 * Monta a lista de ferramentas. `ctx` é o contexto da casca (para mexer no conjunto de comps) e
 * `trace(texto)` avisa a tela do que foi consultado, para a nota de fonte da resposta.
 */
export async function buildTools(ctx, trace) {
  const [hasPriv, hasDeals] = await Promise.all([S.has('privadas'), S.has('deals')]);
  const tools = [];

  tools.push({
    name: 'buscar_companhias',
    description: 'Lista companhias abertas brasileiras (registro ativo na CVM) com receita, EBITDA, margem, alavancagem, valor de mercado e múltiplos. Filtra por nome ou ticker, setor e faixa de receita, e ordena pelo indicador pedido. Devolve até 25 linhas, valores em R$ milhões.',
    inputSchema: { type: 'object', properties: {
      texto: { type: 'string', description: 'Parte do nome ou o ticker' },
      setor: { type: 'string', description: 'Setor na classificação da CVM, por exemplo "Energia Elétrica" ou "Saneamento"' },
      receita_min: { type: 'number', description: 'Receita mínima, R$ milhões' },
      receita_max: { type: 'number', description: 'Receita máxima, R$ milhões' },
      so_com_cotacao: { type: 'boolean', description: 'Só companhias com valor de mercado calculado' },
      ordenar_por: { type: 'string', enum: Object.keys(ORDEM) },
      ordem: { type: 'string', enum: ['maior', 'menor'] },
      limite: { type: 'integer', description: 'De 1 a 25; padrão 12' },
    } },
    async execute(a) {
      const idx = await S.companies();
      const setor = a.setor ? sectorOf(idx, a.setor) : null;
      const texto = str(a.texto), min = num(a.receita_min), max = num(a.receita_max);
      const key = ORDEM[a.ordenar_por] || ORDEM.receita, dir = a.ordem === 'menor' ? 1 : -1;
      const base = texto ? S.searchCompanies(idx, texto, 60) : idx.list;
      const rows = base.filter((e) => e.sit === 'A' && (!setor || e.setor === setor) && (min == null || (F.ok(e.rec) && e.rec / 1e3 >= min)) && (max == null || (F.ok(e.rec) && e.rec / 1e3 <= max))
        && (!a.so_com_cotacao || e.v) && (texto ? true : F.ok(key(e))));
      if (!texto || a.ordenar_por) rows.sort((x, y) => (F.ok(key(x)) ? 0 : 1) - (F.ok(key(y)) ? 0 : 1) || dir * ((key(x) || 0) - (key(y) || 0)));
      trace(`companhias abertas${setor ? `, ${setor}` : ''}${texto ? `, "${texto}"` : ''}`);
      return { total: rows.length, unidade: 'R$ milhões', companhias: rows.slice(0, clamp(a.limite, 1, 25, 12)).map(linha) };
    },
  });

  tools.push({
    name: 'ficha_companhia',
    description: 'Ficha de uma companhia aberta: demonstrações dos últimos doze meses, histórico anual de cinco exercícios, valor de mercado e múltiplos, principais acionistas e anúncios recentes de fusões e aquisições. Use para analisar uma empresa específica. Valores em R$ milhões.',
    inputSchema: { type: 'object', properties: { companhia: { type: 'string', description: 'Ticker (por exemplo WEGE3), nome ou código CVM' } }, required: ['companhia'] },
    async execute(a) {
      const idx = await S.companies();
      const e = findCompany(idx, a.companhia);
      if (!e) throw new Error(`Não há companhia aberta que combine com "${str(a.companhia)}". Tente o ticker ou outro trecho do nome.`);
      const pack = await S.company(e.cd);
      const cad = pack?.cad || {}, an = pack?.anual;
      const n = an ? an.p.length : 0, from = Math.max(0, n - 5);
      const geral = e.tpl === 'g';
      const historico = an ? an.p.slice(from).map((p, i) => compact({ exercicio: p.slice(0, 4), receita: mi(an.v.receita?.[from + i]), ebitda: geral ? mi(an.v.ebitda?.[from + i]) : null,
        lucro_liquido: mi(an.v.lucro_liquido?.[from + i]), divida_liquida: geral ? mi(an.v.divida_liquida?.[from + i]) : null })) : [];
      const acionistas = (pack?.acionistas || []).filter((x) => x[1] == null && F.ok(x[7]) && x[7] > 0 && !/^(outros|a[cç][oõ]es (em )?tesouraria)$/i.test(String(x[2] || '').trim()))
        .sort((x, y) => y[7] - x[7]).slice(0, 6)
        .map((x) => ({ nome: F.title(x[2] || ''), pct_do_capital: x[7] }));
      const anuncios = (pack?.eventos || []).filter((x) => (x[3] || []).some((t) => MNA.has(t))).slice(0, 6)
        .map((x) => compact({ data: x[0], tipo: S.CLASSES[x[1]] || x[1], assunto: x[2], temas: (x[3] || []).map((t) => S.TAGS[t] || t) }));
      trace(`ficha de ${e.nome}`);
      return compact({ ...linha(e), razao_social: e.razao, cnpj: e.cnpj, uf: e.uf, controle: cad.controle ? F.title(cad.controle) : null,
        atividade: cad.atividade ? String(cad.atividade).slice(0, 320) : null, empregados: e.emp, free_float_pct: e.ff,
        caixa: mi(e.cx), divida_bruta: geral ? mi(e.db) : null, patrimonio_liquido: mi(e.pl), capex: mi(e.capex), fluxo_de_caixa_operacional: mi(e.fco),
        data_da_cotacao: e.v?.dt, origem_da_cotacao: ORIGEM[e.v?.src] || null, valor_de_mercado_aproximado: e.v?.approx ? true : null,
        papel_fora_do_valor_de_mercado_por_falta_de_negociacao: e.v?.thinOut?.length ? e.v.thinOut : null, cotacao: cotacaoDe(e), historico_anual: historico, principais_acionistas: acionistas, anuncios_recentes: anuncios, unidade: 'R$ milhões' });
    },
  });

  tools.push({
    name: 'multiplos_por_setor',
    description: 'Múltiplos de mercado das companhias abertas. Sem setor: mediana de EV/EBITDA, EV/Receita, P/L e P/VP de cada setor com três ou mais observações. Com setor: as medianas e as companhias daquele setor, uma a uma. Use para montar comparáveis e referências de valor.',
    inputSchema: { type: 'object', properties: { setor: { type: 'string', description: 'Setor na classificação da CVM; omita para ver todos' } } },
    async execute(a) {
      const idx = await S.companies();
      const cot = idx.list.filter((e) => e.sit === 'A' && e.v);
      const med = (arr, f) => { const s = F.stats(arr.map(f).filter((v) => F.ok(v) && v > 0)); return s && s.n >= 3 ? r1(s.med) : null; };
      const resumo = (nome, arr) => compact({ setor: nome, companhias_com_cotacao: arr.length, ev_ebitda_mediana: med(arr, (e) => e.v.evebitda), ev_receita_mediana: med(arr, (e) => e.v.evrec),
        p_l_mediana: med(arr, (e) => e.v.pl), p_vp_mediana: med(arr, (e) => e.v.pvp), margem_ebitda_mediana_pct: med(arr, (e) => (F.ok(e.me) ? e.me * 100 : null)) });
      const nota = 'Medianas só com três ou mais observações positivas. EV e EBITDA não se aplicam a bancos e seguradoras. Cotações de fechamento mensal.';
      if (a.setor) {
        const setor = sectorOf(idx, a.setor);
        const arr = cot.filter((e) => e.setor === setor).sort((x, y) => y.v.cap - x.v.cap);
        trace(`múltiplos de ${setor}`);
        return { ...resumo(setor, arr), companhias: arr.slice(0, 25).map(linha), nota };
      }
      trace('múltiplos por setor');
      return { setores: idx.setores.map((s) => resumo(s, cot.filter((e) => e.setor === s))).filter((r) => r.companhias_com_cotacao >= 3), nota };
    },
  });

  tools.push({
    name: 'anuncios_de_mna',
    description: 'Fatos relevantes e comunicados ao mercado de companhias abertas sobre fusões e aquisições, do mais recente para o mais antigo: data, companhia, assunto, temas e endereço do documento na CVM. Filtra por texto, setor, tema e data inicial. Devolve até 30.',
    inputSchema: { type: 'object', properties: {
      texto: { type: 'string', description: 'Palavra no nome da companhia ou no assunto' },
      setor: { type: 'string' },
      tema: { type: 'string', enum: [...MNA], description: 'aquisicao, alienacao, fusao, controle, opa, fechamento (de capital), parceria, cade ou participacao' },
      desde: { type: 'string', description: 'Data inicial, AAAA-MM-DD' },
      limite: { type: 'integer', description: 'De 1 a 30; padrão 15' },
    } },
    async execute(a) {
      const [evs, idx] = await Promise.all([S.events(), S.companies()]);
      const setor = a.setor ? sectorOf(idx, a.setor) : null;
      const q = F.norm(str(a.texto)), tema = MNA.has(a.tema) ? a.tema : null;
      const desde = /^\d{4}-\d{2}-\d{2}$/.test(str(a.desde)) ? str(a.desde) : null;
      const rows = evs.filter((ev) => (ev.classe === 'FR' || ev.classe === 'CM') && (tema ? ev.tags.includes(tema) : ev.tags.some((t) => MNA.has(t))) && (!desde || ev.dt >= desde)
        && (!setor || ev.e?.setor === setor) && (!q || F.norm(`${ev.nome} ${ev.assunto || ''}`).includes(q)))
        .sort((x, y) => (x.dt < y.dt ? 1 : x.dt > y.dt ? -1 : 0));
      trace(`anúncios de M&A${setor ? `, ${setor}` : ''}${tema ? `, ${S.TAGS[tema].toLowerCase()}` : ''}`);
      return { total: rows.length, anuncios: rows.slice(0, clamp(a.limite, 1, 30, 15)).map((ev) => compact({ data: ev.dt, companhia: ev.nome, ticker: ev.e?.tks[0], setor: ev.e?.setor,
        tipo: S.CLASSES[ev.classe], assunto: ev.assunto, temas: ev.tags.map((t) => S.TAGS[t] || t), documento: S.ipeUrl(ev.link) })) };
    },
  });

  tools.push({
    name: 'gestoras_de_fundos',
    description: 'Gestoras de fundos de investimento em participações (private equity e venture capital) registradas na CVM: fundos ativos, patrimônio, capital comprometido ainda a chamar e tipo predominante. Use para achar compradores financeiros. Valores em R$ milhões.',
    inputSchema: { type: 'object', properties: {
      texto: { type: 'string', description: 'Parte do nome da gestora' },
      ordenar_por: { type: 'string', enum: ['capital_a_chamar', 'patrimonio', 'fundos'] },
      limite: { type: 'integer', description: 'De 1 a 30; padrão 15' },
    } },
    async execute(a) {
      const db = await S.funds();
      const q = F.norm(str(a.texto));
      const key = { capital_a_chamar: (g) => g.chamar, patrimonio: (g) => g.pl, fundos: (g) => g.fundos }[a.ordenar_por] || ((g) => g.chamar);
      const rows = db.gestoras.filter((g) => g.fundos > 0 && (!q || g.k.includes(q))).sort((x, y) => (key(y) || 0) - (key(x) || 0));
      trace(`gestoras de fundos${q ? `, "${str(a.texto)}"` : ''}`);
      return { total: rows.length, unidade: 'R$ milhões', nota: 'O gestor informado à CVM às vezes é um prestador de serviço fiduciário, não a casa que decide o investimento.',
        gestoras: rows.slice(0, clamp(a.limite, 1, 30, 15)).map((g) => compact({ gestora: F.title(g.nome), fundos_ativos: g.fundos, patrimonio: miR(g.pl), capital_a_chamar: miR(g.chamar),
          tipo_predominante: g.tipo, primeiro_fundo: g.desde })) };
    },
  });

  if (hasPriv) tools.push({
    name: 'empresas_fechadas',
    description: 'Empresas de capital fechado de porte médio e grande, do cadastro da Receita Federal: atividade, sede, capital social, filiais, regime de lucro real, tipo de controle e total contratado com o BNDES. Não há receita nem lucro nesta base. Filtra por nome, atividade, estado e capital mínimo; devolve até 25, das maiores para as menores em capital.',
    inputSchema: { type: 'object', properties: {
      texto: { type: 'string', description: 'Parte da razão social ou do nome fantasia' },
      atividade: { type: 'string', description: 'Palavra da atividade econômica (CNAE), por exemplo "atacadista", "hospitalar" ou "software"' },
      uf: { type: 'string', description: 'Sigla do estado' },
      capital_min: { type: 'number', description: 'Capital social mínimo, R$ milhões' },
      so_lucro_real: { type: 'boolean' },
      controle: { type: 'string', enum: ['fundo', 'exterior', 'pessoa_juridica', 'pessoas_fisicas'], description: 'Tipo de sócio que aparece no quadro societário' },
      limite: { type: 'integer', description: 'De 1 a 25; padrão 15' },
    } },
    async execute(a) {
      const ix = await S.privadas();
      const q = F.norm(str(a.texto)), atv = F.norm(str(a.atividade)), uf = str(a.uf).toUpperCase() || null, cap = num(a.capital_min);
      const ct = { fundo: 'F', exterior: 'E', pessoa_juridica: 'G', pessoas_fisicas: 'P' }[a.controle] || null;
      if (q) ix.keys();
      let divs = null, classes = null;
      if (atv) {
        divs = new Set(Object.entries(ix.cnae.divisoes).filter(([, nome]) => F.norm(nome).includes(atv)).map(([d]) => d));
        classes = new Set(Object.entries(ix.cnae.classes).filter(([, nome]) => F.norm(nome).includes(atv)).map(([c]) => +c));
        if (!divs.size && !classes.size) throw new Error(`Nenhuma atividade combina com "${str(a.atividade)}". Divisões disponíveis: ${Object.values(ix.cnae.divisoes).join('; ')}.`);
      }
      const words = q.split(/\s+/).filter(Boolean);
      const rows = ix.list.filter((p) => !p.veic && (!words.length || words.every((w) => p.k.includes(w))) && (!atv || divs.has(p.div) || classes.has(p.cnae)) && (!uf || p.uf === uf)
        && (cap == null || (p.cap || 0) >= cap * 1e6) && (!a.so_lucro_real || p.lr) && (!ct || p.ct === ct));
      trace(`empresas fechadas${atv ? `, ${str(a.atividade)}` : ''}${uf ? `, ${uf}` : ''}`);
      return { total: rows.length, unidade: 'R$ milhões', nota: 'Capital social é o declarado no contrato ou estatuto; não mede receita nem valor.',
        empresas: rows.slice(0, clamp(a.limite, 1, 25, 15)).map((p) => compact({ cnpj_raiz: p.r, razao_social: F.title(p.n), nome_fantasia: p.f ? F.title(p.f) : null, atividade: ix.atividade(p.cnae),
          uf: p.uf, municipio: p.mun ? F.title(p.mun) : null, capital_social: miR(p.cap), fundacao: p.ano, filiais: p.fil || null, lucro_real: p.lr ? true : null,
          controle: p.ct ? S.CONTROLE[p.ct] : null, bndes_contratado: miR(p.bn), atos_no_cade: p.ac || null })) };
    },
  });

  tools.push({
    name: 'indicadores_macro',
    description: 'Cenário macroeconômico do Brasil. Valores do dia: meta da Selic, CDI, dólar e euro (PTAX), do Banco Central. Séries mensais ou trimestrais com o último valor, o anterior e o de um ano antes: Selic, CDI, câmbio, juros e inadimplência do crédito a empresas, investimento direto no país, IPCA, PIB, produção industrial, varejo, serviços e desocupação.',
    async execute() {
      const m = await S.macro();
      const at = (s, back) => { const p = s.pontos[s.pontos.length - 1 - back]; return p ? { periodo: p[0], valor: p[1] } : null; };
      trace('indicadores macro');
      return { valores_do_dia: m.correntes.map((c) => ({ indicador: c.nome, unidade: c.unidade, valor: c.valor, em: c.em, fonte: c.fonte })),
        nota: 'Séries do Banco Central aparecem pelo valor do fim de cada mês; a soma de 12 meses do investimento direto é cálculo do terminal.',
        series: m.series.map((s) => compact({ indicador: s.nome, unidade: s.unidade, fonte: s.fonte, ultimo: at(s, 0), anterior: at(s, 1), um_ano_antes: at(s, s.freq === 'T' ? 4 : 12) })) };
    },
  });

  tools.push({
    name: 'ofertas_publicas',
    description: 'Ofertas públicas registradas na CVM (ações, debêntures, notas comerciais, CRI, CRA e cotas de fundos). modo "ranking": coordenadores líderes por volume em um ano e classe. modo "ofertas": as ofertas mais recentes, com filtro por emissor e classe. Valores em R$ milhões.',
    inputSchema: { type: 'object', properties: {
      modo: { type: 'string', enum: ['ranking', 'ofertas'] },
      classe: { type: 'string', description: 'Por exemplo "Ações" ou "Debêntures"; omita para todas' },
      ano: { type: 'integer', description: 'Só no ranking; padrão: o ano mais recente' },
      emissor: { type: 'string', description: 'Só em ofertas: parte do nome do emissor ou do coordenador' },
      limite: { type: 'integer', description: 'De 1 a 25; padrão 12' },
    }, required: ['modo'] },
    async execute(a) {
      const db = await S.offers();
      const cq = F.norm(str(a.classe)), lim = clamp(a.limite, 1, 25, 12);
      const classOk = (c) => !cq || F.norm(c || '').includes(cq);
      if (a.modo === 'ranking') {
        const anos = db.ranking.map((r) => r.ano), ano = clamp(a.ano, Math.min(...anos), Math.max(...anos), Math.max(...anos));
        const by = new Map();
        for (const r of db.ranking) if (r.ano === ano && classOk(r.classe)) { const x = by.get(r.lider) || { ofertas: 0, valor: 0 }; x.ofertas += r.ofertas; x.valor += r.valor; by.set(r.lider, x); }
        trace(`ranking de coordenadores, ${ano}`);
        return { ano, classe: str(a.classe) || 'todas, exceto cotas de fundos abertos', unidade: 'R$ milhões',
          ranking: [...by].sort((x, y) => y[1].valor - x[1].valor).slice(0, lim).map(([lider, x], i) => ({ posicao: i + 1, coordenador_lider: F.title(lider), ofertas: x.ofertas, volume: miR(x.valor) })) };
      }
      const q = F.norm(str(a.emissor));
      const rows = db.ofertas.filter((o) => classOk(o.classe) && (!q || o.k.includes(q)));
      trace(`ofertas públicas${q ? `, "${str(a.emissor)}"` : ''}`);
      return { total: rows.length, unidade: 'R$ milhões', ofertas: rows.slice(0, lim).map((o) => compact({ data: o.dt, classe: o.classe, emissor: F.title(o.emissor || ''), coordenador_lider: o.lider ? F.title(o.lider) : null,
        valor: miR(o.valor), status: o.status })) };
    },
  });

  if (hasDeals) tools.push({
    name: 'atos_de_concentracao',
    description: 'Operações de fusão e aquisição notificadas ao CADE desde 2015 (atos de concentração): data, compradora e grupo econômico quando o processo aponta, alvo, demais requerentes, setor, tipo de operação e decisão. O CADE não publica o valor das operações. Filtra por texto (nome de requerente, grupo ou palavra do setor), por país de origem e por data; devolve até 25, das mais recentes para as mais antigas. Com "ranking": true devolve quem mais comprou no recorte.',
    inputSchema: { type: 'object', properties: { texto: { type: 'string', description: 'Nome de uma parte, de um grupo econômico ou palavra do setor' }, pais: { type: 'string', description: 'País de origem de uma requerente estrangeira, por exemplo Japão' },
      desde: { type: 'string', description: 'Data inicial, AAAA-MM-DD' }, ranking: { type: 'boolean', description: 'true para o ranking de compradores do recorte' }, limite: { type: 'integer' } } },
    async execute(a) {
      const db = await S.deals();
      const words = F.norm(str(a.texto)).split(/\s+/).filter(Boolean);
      const pais = F.norm(str(a.pais)).trim();
      const desde = /^\d{4}-\d{2}-\d{2}$/.test(str(a.desde)) ? str(a.desde) : null;
      const rows = db.list.filter((d) => (!desde || d.dt >= desde) && words.every((w) => d.k.includes(w)) && (!pais || d.paises.some((x) => F.norm(x).includes(pais))))
        .sort((x, y) => (x.dt < y.dt ? 1 : x.dt > y.dt ? -1 : 0));
      trace(`atos de concentração no CADE${words.length ? `, "${str(a.texto)}"` : ''}${pais ? `, ${str(a.pais)}` : ''}`);
      if (a.ranking === true) {
        const by = new Map();
        const chave = (nome) => F.norm(nome).replace(/[^a-z0-9]+/g, ' ').trim();
        for (const d of rows) {
          const nomes = new Map(d.ps.filter((x) => x.papel === 1).map((x) => [chave(x.grupo || x.nome), x.grupo || x.nome]));
          for (const [k, nome] of nomes) {
            const b = by.get(k) || { comprador: nome, operacoes: 0, ultima: d.dt };
            b.operacoes++; by.set(k, b);
          }
        }
        return { total_de_operacoes: rows.length, observacao: 'Conta só operações em que o processo aponta a compradora; agrupado pelo grupo econômico declarado.',
          compradores: [...by.values()].sort((x, y) => y.operacoes - x.operacoes).slice(0, clamp(a.limite, 1, 25, 15)) };
      }
      return { total: rows.length, operacoes: rows.slice(0, clamp(a.limite, 1, 25, 12)).map((d) => compact({ data: d.dt, compradora: d.compr || null, grupo_comprador: d.grupo || null, alvo: d.alvo || null,
        demais_requerentes: d.compr ? d.ps.filter((x) => x.papel === 0).map((x) => x.nome).join('; ') || null : null, requerentes: d.compr ? null : d.partes, paises_de_origem: d.paises.length ? d.paises.join(', ') : null, setor: d.setor, operacao: d.tipo, rito: d.rito, decisao: d.decisao,
        resumo: d.resumo ? String(d.resumo).slice(0, 400) : null, processo: d.num, documento: S.https(d.url) })) };
    },
  });

  tools.push({
    name: 'simular_aquisicao',
    description: 'Simula a compra de uma empresa (em geral fechada, de porte médio) por companhias listadas: preço pela fatia, peso no valor de mercado e no patrimônio da compradora, alavancagem depois da compra, variação do lucro por ação, múltiplo máximo que não dilui e gatilhos societários (assembleia e direito de retirada do art. 256 da Lei das S.A.; notificação ao CADE). Informe os números do alvo em R$ milhões e o preço (múltiplo de EBITDA ou valor da firma); escolha as compradoras por ticker ou nome, ou dê o setor. Os gatilhos são triagem pelos números, não parecer jurídico. A mesma conta, editável, está na aba Impacto.',
    inputSchema: { type: 'object', properties: {
      alvo_listado: { type: 'string', description: 'Opcional: ticker ou nome de uma companhia aberta para servir de alvo; os números dela preenchem o que não for informado' },
      receita: { type: 'number', description: 'Receita líquida do alvo em doze meses, R$ milhões' },
      ebitda: { type: 'number', description: 'EBITDA do alvo, R$ milhões' },
      lucro_liquido: { type: 'number', description: 'Lucro líquido do alvo, R$ milhões' },
      divida_liquida: { type: 'number', description: 'Dívida líquida do alvo, R$ milhões; negativa quando o caixa é maior' },
      patrimonio_liquido: { type: 'number', description: 'Patrimônio líquido do alvo, R$ milhões' },
      ev_ebitda: { type: 'number', description: 'Preço: valor da firma sobre EBITDA do alvo' },
      valor_da_firma: { type: 'number', description: 'Preço, em vez do múltiplo: valor da firma de 100% do alvo, R$ milhões' },
      fatia_pct: { type: 'number', description: 'Fatia do capital comprada, em %; padrão 100' },
      pct_em_caixa: { type: 'number', description: 'Parte do preço paga com o caixa da compradora, em %; padrão 50' },
      pct_em_acoes: { type: 'number', description: 'Parte do preço paga em ações da compradora, em %; padrão 0. O que sobra é dívida nova' },
      spread_pp: { type: 'number', description: 'Spread da dívida nova sobre o CDI, em pontos percentuais; padrão 2' },
      sinergias: { type: 'number', description: 'Sinergias anuais antes do imposto, R$ milhões; padrão 0' },
      teto_dl_ebitda: { type: 'number', description: 'Teto de dívida líquida sobre EBITDA depois da compra; padrão 3' },
      compradoras: { type: 'array', items: { type: 'string' }, description: 'Tickers ou nomes das compradoras, até 15' },
      setor: { type: 'string', description: 'Sem lista de compradoras: setor na bolsa de onde tirar as maiores por valor de mercado' },
      limite: { type: 'integer', description: 'De 1 a 20; padrão 10' },
    } },
    async execute(a) {
      const idx = await S.companies();
      const mil = (x) => { const n = num(x); return n == null ? null : n * 1e3; };                 // R$ milhões para R$ mil, a unidade das demonstrações
      const frac = (x, d) => { const n = num(x); return n == null ? d : Math.min(1, Math.max(0, n / 100)); };
      const listado = a.alvo_listado ? findCompany(idx, a.alvo_listado) : null;
      if (a.alvo_listado && !listado) throw new Error(`Não há companhia aberta que combine com "${str(a.alvo_listado)}". Tente o ticker ou outro trecho do nome.`);
      const geral = listado?.tpl === 'g';
      const alvo = { rec: mil(a.receita) ?? listado?.rec ?? null, ebitda: mil(a.ebitda) ?? (geral ? listado.ebitda : null), ll: mil(a.lucro_liquido) ?? listado?.llc ?? null,
        dl: mil(a.divida_liquida) ?? (geral ? listado.dl : null), pl: mil(a.patrimonio_liquido) ?? listado?.plc ?? null,
        cap90: F.ok(listado?.cap90) ? listado.cap90 : null };   // alvo listado: valor pela cotação média de 90 dias (art. 256, II, a)
      const mult = num(a.ev_ebitda);
      const ev = mil(a.valor_da_firma) ?? (mult != null && alvo.ebitda > 0 ? mult * alvo.ebitda : null) ?? (mult == null ? listado?.v?.ev ?? null : null);
      if (!(ev > 0)) throw new Error('Falta o preço: informe ev_ebitda (com o EBITDA do alvo) ou valor_da_firma, em R$ milhões.');
      let cdi = null;
      try { cdi = (await S.macro()).byId.get('cdi')?.ult || null; } catch { /* sem a base macro, a conta do lucro por ação fica em branco */ }
      const taxa = cdi ? cdi[1] / 100 : null, spread = Math.max(0, num(a.spread_pp) ?? 2) / 100;
      const fShares = frac(a.pct_em_acoes, 0), fCash = num(a.pct_em_caixa) != null ? frac(a.pct_em_caixa, 0.5) : Math.min(0.5, 1 - fShares);
      const terms = { ev, stake: Math.max(0.01, frac(a.fatia_pct, 1)), fCash, fShares, debtCost: taxa != null ? taxa + spread : null, cashYield: taxa, tax: 0.34,
        syn: Math.max(0, mil(a.sinergias) ?? 0), ceiling: Math.max(0, num(a.teto_dl_ebitda) ?? 3) };
      const d = I.deal(alvo, terms);
      if (!d) throw new Error('Com esses números o preço pela fatia não é positivo: o valor da firma é menor que a dívida líquida do alvo.');
      let compradoras, setor = null;
      if (Array.isArray(a.compradoras) && a.compradoras.length) compradoras = [...new Set(a.compradoras.slice(0, 15).map((t) => findCompany(idx, t)).filter(Boolean))];
      else {
        setor = a.setor ? sectorOf(idx, a.setor) : listado?.setor || null;
        compradoras = idx.list.filter((e) => e.sit === 'A' && e.tks.length && e.v?.cap > 0 && (!setor || e.setor === setor)).sort((x, y) => y.v.cap - x.v.cap);
      }
      compradoras = compradoras.filter((e) => e.cd !== listado?.cd).slice(0, clamp(a.limite, 1, 20, 10));
      if (!compradoras.length) throw new Error('Nenhuma compradora listada encontrada: informe tickers em compradoras ou um setor.');
      const NOMES = { age: 'assembleia da compradora (preço a partir de 10% do patrimônio dela; Lei 6.404, art. 256, I)', recesso: 'preço acima de 1,5 vez as referências do alvo (assembleia e direito de retirada; Lei 6.404, art. 256, II e § 2º)',
        cade: 'notificação ao CADE (pisos de faturamento de R$ 750 milhões e R$ 75 milhões; Lei 12.529, art. 88)' };
      const CURTO = { age: 'assembleia da compradora (patrimônio líquido dela não é positivo)', recesso: 'preço acima das referências (faltam patrimônio e lucro do alvo)', cade: 'CADE (falta receita)' };
      const linhas = compradoras.map((e) => {
        const b = I.buyerOf(e), x = I.impact(b, alvo, terms), g = I.triggers(b, alvo, terms);
        return compact({ nome: e.nome, ticker: S.mainTicker(e), setor: e.setor, valor_de_mercado: mi(b.cap), ev_ebitda_da_compradora: r1(x.multB), p_l_da_compradora: r1(e.v?.pl),
          preco_sobre_valor_de_mercado_pct: pc(x.pCap), preco_sobre_patrimonio_pct: pc(x.pPl), dl_ebitda_hoje: r1(x.lev0), dl_ebitda_depois: r1(x.levPf), folga_ate_o_teto: mi(x.room),
          cabe_em_caixa_e_divida_ate: mi(x.maxDebtPrice), variacao_do_lucro_por_acao_pct: x.eps != null ? Math.round(x.eps * 1e4) / 100 : null,
          lucro_por_acao: x.eps == null && F.ok(b.ll) && b.ll <= 0 ? 'não se aplica: a compradora teve prejuízo em doze meses' : null,
          ev_ebitda_maximo_sem_diluir: r1(x.multMax), preco_maximo_sem_diluir: mi(x.pMax), arbitragem_de_multiplo: mi(x.arb),
          giro_medio_diario_na_b3: F.ok(e.giro) ? r1(e.giro / 1e6) : null,
          pregoes_para_colocar_as_acoes_a_20pct_do_giro: d.shares > 0 && e.giro > 0 ? r1(I.daysToPlace(d.shares, e.giro / 1e3)) : null,
          gatilhos: g.filter((t) => t.on).map((t) => NOMES[t.id]), sem_dado_para_avaliar: g.filter((t) => t.on == null).map((t) => CURTO[t.id]) });
      });
      trace(`simulação de aquisição${setor ? `, ${setor}` : ''}`);
      return compact({ unidade: 'R$ milhões',
        alvo: compact({ nome: listado?.nome, receita: mi(alvo.rec), ebitda: mi(alvo.ebitda), lucro_liquido: mi(alvo.ll), divida_liquida: mi(alvo.dl), patrimonio_liquido: mi(alvo.pl),
          valor_de_mercado_pela_media_de_90_dias: mi(alvo.cap90) }),
        negocio: compact({ valor_da_firma: mi(d.ev), ev_ebitda: r1(d.mult), valor_do_capital_100: mi(d.eq100), fatia_pct: pc(d.stake), preco_pela_fatia: mi(d.price),
          em_caixa: mi(d.cash), em_acoes: mi(d.shares), em_divida_nova: mi(d.debt), consolida: d.consol }),
        premissas: compact({ cdi_pct: cdi ? cdi[1] : null, data_do_cdi: cdi ? cdi[0] : null, custo_da_divida_nova_pct: terms.debtCost != null ? Math.round(terms.debtCost * 1e4) / 100 : null,
          caixa_rende: taxa != null ? '100% do CDI' : null, imposto_pct: 34, sinergias_por_ano: mi(terms.syn), teto_dl_ebitda: terms.ceiling }),
        compradoras: linhas,
        como_ler: 'DL/EBITDA depois: dívida líquida da compradora mais caixa usado, dívida nova e dívida do alvo, sobre o EBITDA somado, sem sinergias. Lucro por ação: lucro dos controladores mais a fatia do lucro do alvo e as sinergias, menos juros da dívida nova e rendimento perdido do caixa, depois do imposto; ações novas ao preço de mercado; sem alocação do preço nem ágio fiscal. Gatilhos: triagem pelos números, não parecer jurídico; a lei compara com o patrimônio do alvo a preços de mercado e, no CADE, com o faturamento bruto do grupo.',
        onde: 'aba Impacto do terminal' });
    },
  });

  tools.push({
    name: 'montar_comps',
    description: 'Coloca companhias abertas no conjunto de comparáveis da aba Comps do terminal, onde a pessoa vê os múltiplos lado a lado e a faixa de valor. Use quando pedirem para montar ou abrir um conjunto de comparáveis. Devolve quais entraram.',
    inputSchema: { type: 'object', properties: { companhias: { type: 'array', items: { type: 'string' }, description: 'Tickers ou nomes, até 15' } }, required: ['companhias'] },
    async execute(a) {
      const idx = await S.companies();
      const itens = Array.isArray(a.companhias) ? a.companhias.slice(0, 15) : [];
      const dentro = [], fora = [];
      for (const t of itens) { const e = findCompany(idx, t); if (e) { ctx.addComp(e.cd); dentro.push(`${e.nome} (${e.code})`); } else fora.push(str(t)); }
      trace('conjunto de comparáveis');
      return compact({ adicionadas: dentro, nao_encontradas: fora, onde: 'aba Comps do terminal' });
    },
  });

  return tools;
}

/**
 * Contexto compacto para quando o Claude responde sem ferramentas (busca na web, ou visão que não as oferece):
 * as companhias citadas na pergunta, os múltiplos do setor citado e o quadro macro.
 */
export async function digest(question) {
  const idx = await S.companies();
  const out = {};
  const q = F.norm(question);
  const cited = new Map();
  for (const t of question.toUpperCase().match(/\b[A-Z]{4}\d{1,2}\b/g) || []) { const e = idx.byTicker.get(t); if (e) cited.set(e.cd, e); }
  for (const e of idx.list) {
    if (cited.size >= 8) break;
    const nome = F.norm(e.nome);
    if (e.sit === 'A' && nome.length >= 5 && new RegExp(`(^|[^a-z0-9])${nome.replace(/[^a-z0-9 ]/g, '.')}([^a-z0-9]|$)`).test(q)) cited.set(e.cd, e);
  }
  if (cited.size) out.companhias_citadas = [...cited.values()].map(linha);
  const setor = idx.setores.find((s) => F.norm(s).split(/[^a-z0-9]+/).some((w) => w.length > 5 && q.includes(w)));
  if (setor) {
    const arr = idx.list.filter((e) => e.sit === 'A' && e.setor === setor && F.ok(e.rec)).sort((x, y) => y.rec - x.rec).slice(0, 12);
    out.maiores_do_setor = { setor, companhias: arr.map(linha) };
  }
  try {
    const m = await S.macro();
    out.macro = { valores_do_dia: m.correntes.map((c) => `${c.nome}: ${c.valor} ${c.unidade} (${c.em})`),
      series: m.series.filter((s) => ['ipca_12m', 'pib_4t', 'desemprego', 'juros_pj'].includes(s.id)).map((s) => `${s.nome}: ${s.pontos[s.pontos.length - 1][1]} ${s.unidade} (${s.pontos[s.pontos.length - 1][0]})`) };
  } catch { /* sem macro */ }
  out.unidade = 'R$ milhões';
  return out;
}
