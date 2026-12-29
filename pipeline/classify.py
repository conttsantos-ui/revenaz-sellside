"""Taxonomia de eventos societários e classificador por regras.

Entrada: categoria/tipo/espécie/assunto de um documento IPE da CVM.
Saída: lista ordenada de categorias (a primeira é a principal) e marcadores.

As regras operam sobre o assunto normalizado (minúsculas, sem acento). São
deliberadamente conservadoras: melhor deixar um comunicado em "Outros" do que
chamar de M&A algo que não é. Os casos reais usados para calibrar estão em
tests/test_classify.py.
"""
from __future__ import annotations

import re

from .common import norm

# código -> (rótulo, descrição curta). A ordem é a prioridade para escolher a categoria principal.
CATS: dict[str, tuple[str, str]] = {
    "OPA": ("OPA", "Oferta pública de aquisição de ações: edital, lançamento, leilão, resultado, aquisições supervenientes"),
    "DISTRESS": ("Reestruturação", "Recuperação judicial/extrajudicial, falência, reperfilamento, waiver, vencimento antecipado"),
    "MNA": ("M&A", "Aquisição, venda de ativo ou participação, combinação de negócios, proposta"),
    "CTRL": ("Controle", "Mudança de controle, acordo de acionistas, bloco de controle"),
    "DELIST": ("Fechamento de capital", "Cancelamento ou conversão de registro, saída de segmento, resgate de ações"),
    "ACTIV": ("Ativismo", "Pedido de convocação de assembleia, voto múltiplo, eleição em separado, pedido público de procuração"),
    "REORG": ("Reorganização", "Incorporação, fusão, cisão, migração de segmento, conversão de classes, direito de recesso"),
    "RUMOR": ("Esclarecimento", "Resposta a notícia na imprensa ou a questionamento da CVM/B3"),
    "STAKE": ("Participação relevante", "Aquisição ou alienação de participação relevante (art. 12)"),
    "CAPITAL": ("Capital", "Aumento de capital, subscrição, oferta de ações, bônus de subscrição"),
    "SPLIT": ("Grupamento/desdobramento", "Grupamento, desdobramento, leilão de frações, reenquadramento de cotação"),
    "BUYBACK": ("Recompra", "Programa de recompra, cancelamento de ações em tesouraria"),
    "ACCT": ("Alerta contábil", "Atraso ou reapresentação de demonstrações, troca de auditor, suspensão de registro"),
    "PAYOUT": ("Proventos", "Dividendos, JCP, redução de capital com restituição"),
    "DEBT": ("Dívida", "Emissão, resgate, recompra de dívida, liability management"),
    "RATING": ("Rating", "Ação ou relatório de agência de rating"),
    "LEGAL": ("Litígio/regulatório", "Arbitragem, processo, decisão judicial ou regulatória"),
    "RPT": ("Partes relacionadas", "Transação com parte relacionada"),
    "MGMT": ("Administração", "Mudança de administradores"),
    "GUID": ("Projeções", "Guidance e projeções"),
    "OTHER": ("Outros", "Demais comunicados"),
}
PRIORITY = list(CATS)

# categorias que contam como "situação especial" para a triagem
SPECIAL = {"OPA", "DISTRESS", "MNA", "CTRL", "DELIST", "ACTIV", "REORG", "RUMOR", "STAKE", "CAPITAL", "SPLIT", "BUYBACK", "ACCT"}


def _rx(p: str) -> re.Pattern:
    return re.compile(p)


# ---- padrões por categoria (texto normalizado) -------------------------------------------------
P_OPA = _rx(
    r"\bopa\b|oferta publica (unificada |voluntaria |obrigatoria |concorrente )?(de |para |para a )?(aquisicao|permuta)"
    r"|oferta publica.{0,30}(cancelamento de registro|alienacao de controle|aumento de participacao|saida do novo mercado)"
    r"|leilao d[ae] (opa|oferta publica de aquisicao)|edital d[ae] (opa|oferta publica de aquisicao)|oferta de permuta|oferta de troca de acoes"
    r"|tender offer.{0,30}(acoes|shares)|laudo de avaliacao.{0,40}(opa|oferta publica)|\btag[- ]along\b"
    r"|aquisic(ao|oes) supervenientes?|acoes supervenientes|periodo de aquisicao de acoes remanescentes|dispensa d[ae] (obrigacao de )?(realizacao d[ae] )?(opa|oferta publica)|(resolucao|res\.?|rcvm) ?(cvm )?(n[oº.]* ?)?(215|85)\b|art\.? ?51\b.{0,25}(215|res)"
)
# "oferta pública de ações" é ambíguo (follow-on); só vira OPA se o contexto disser aquisição (ver events.py)
P_OFERTA_AMBIGUA = _rx(r"oferta publica(?! (de |para )?(aquisicao|permuta))(?!.{0,60}(distribuicao|primaria|secundaria|subsequente|debenture|notas|inicial|restrita|cotas))")

P_DISTRESS = _rx(
    r"recuperacao (judicial|extrajudicial)|\bfalencia|autofalencia|reperfilamento|standstill|\bwaivers?\b|\bcovenants?\b"
    r"|vencimento antecipado|inadimpl|\bdefault\b|chapter (11|15)|tutela (cautelar|de urgencia|antecipada)"
    r"|plano de recuperacao|assembleia[- ]geral de credores|\bagc\b|quadro geral de credores|administrador[a]? judicial"
    r"|reestruturacao (d[aeo]s? )?(divida|dividas|financeira|passivo|endividamento|capital)|alongamento (d[aeo]s? )?(divida|dividas|passivo)"
    r"|renegociacao (d[aeo]s? )?(divida|dividas|passivo)|moratoria|dip financing|financiamento dip|stay period|suspensao de pagamento"
    r"|liquidacao (judicial|extrajudicial)|intervencao|regime de administracao especial|\braet\b|medida cautelar.{0,30}credores"
    r"|mediacao.{0,30}credores|protecao contra credores|pedido de recuperacao|nao pagamento|atraso no pagamento|cross[- ]default"
    r"|continuidade operacional|aceleracao d[ae] divida|conversao de divida em (acoes|capital)|capitalizacao de (creditos|dividas)"
    r"|\bupis?\b|unidades? produtivas? isoladas?|leilao reverso de creditos|creditos (concursais|extraconcursais)|descumprimento de (covenant|indice)"
    r"|judicial (reorganization|recovery)|debt restructuring|extraconcursa|suspensao da exigibilidade|plano d[ae] (re|rj)\b"
)

P_MNA = _rx(
    r"\baquisic(ao|oes)\b|\badquir(e|iu|ir|ida)\b|\balienac(ao|oes)\b|\bvenda\b|\bvende\b|desinvestimento"
    r"|combinacao de negocios|business combination|conclusao d[ae] (operacao|transacao|combinacao)|fechamento d[ae] (operacao|transacao)|closing"
    r"|contrato de compra e venda|compra e venda de (acoes|quotas|participacao|ativos)|\bspa\b|share purchase|purchase agreement|investment agreement"
    r"|proposta (vinculante|nao[- ]vinculante|de aquisicao|de combinacao|de fusao|para aquisicao)|oferta (vinculante|nao[- ]vinculante)"
    r"|memorand(o|um) de entendimentos?|\bmou\b|term sheet|\bmoas?\b|joint[- ]venture|parceria estrategica|associacao (com|entre)"
    r"|negociacoes? (para|com|visando|em andamento|preliminares)|tratativas|exclusividade|carta de intencoes|acordo de (investimento|associacao)"
    r"|investimento (em|na|no) [a-z]|aprovacao (d[ao] )?cade|cade aprova"
    r"|aprovacao (pel[ao]|d[ao]) (cade|aneel|anatel|ans|bacen|banco central|susep|antt|antaq|anp).{0,40}(operacao|transferencia)"
    r"|fusao|\bmerger|acquisition|divestment|sale of|assessor(es)? financeir|contratacao de (assessor|banco)|alternativas estrategicas|revisao estrategica"
    r"|processo competitivo|drag[- ]along|earn[- ]?out|compra d[aeo]s? [a-z]|descruzamento|permuta de (ativos|participac)|swap de ativos"
    r"|transac(ao|oes) estrategicas?|potencial (operacao|transacao)|operacao societaria|\bupis?\b|transacao (de |com )?ativos"
    r"|proposta recebida|aceite de proposta|recebimento de proposta"
)
# falsos positivos conhecidos: o termo de M&A aparece, mas o assunto é outro
N_MNA = _rx(
    r"alienacao fiduciaria|propria emissao|emissao (da )?propria|tesouraria|plano de (opcao|opcoes|incentivo|remuneracao|outorga)|programa (executivo )?de opc"
    r"|opcoes de (compra|venda)|stock options?|aquisicao/alienacao de participacao acionaria|art\.? ?12\b|participacao acionaria relevante"
    r"|recompra|aquisicao (de|das) debentures|aquisicao facultativa|oferta de aquisicao (de |das )?(debentures|notas|bonds)"
    r"|(compra|venda)( e venda)? de (energia|petroleo|gas|combustive|aco\b|minerio|celulose|acucar|etanol|graos|soja|milho)"
    r"|leilao de (energia|reserva|transmissao|capacidade)|contratos? de (compra|venda) de|aeronave|kc-390|\bjatos?\b"
    r"|frac(ao|oes) de acoes|leilao de frac|supervenient|bitcoin|aquisicao de (veiculos|equipamentos|maquinas|caminhoes|onibus|vagoes|locomotivas)"
    r"|programa de aquisicao|oferta publica de aquisicao|intencao de (compra|venda) de acoes"
    r"|securitizac|recebiveis|pro[- ]soluto|venda de carteira|cessao de (creditos|carteira|recebiveis)|carteira de credito"
)
P_MNA_FORTE = _rx(
    r"aquisicao d[aeo] (empresa|sociedade|controle|totalidade)|combinacao de negocios|fusao|\d{1,3}(,\d+)? ?% d[aeo]s? (quotas|cotas|capital)"
    r"|contrato de compra e venda de (acoes|quotas)"
)

P_CTRL = _rx(
    r"controle acionario|troca de controle|(mudanca|alteracao) (de|do|no) control|alienacao (de|do) controle|transferencia (de|do) controle"
    r"|venda (de|do) controle|aquisicao (de|do) controle|acordos? de acionistas|bloco de controle|novo(s)? controlador|poison pill"
    r"|controle (difuso|pulverizado)|acordo de voto|grupo de controle|change of control|co[- ]?controle|compartilhamento de controle"
    r"|acionistas? controlador(es|a)?.{0,50}(alien|vend|transfer|oferta|proposta|negocia|aquisi)|saida d[eo] controlador"
)
P_DELIST = _rx(
    r"cancelamento (voluntario )?(d[eo] )?registro|pedido de cancelamento|fechamento de capital|saida d[eo] (novo mercado|nivel [12]|segmento)"
    r"|deslistagem|delistagem|delisting|deregistration|descontinuidade.{0,20}(novo mercado|nivel)|conversao d[eo] re[gs]{1,2}istro"
    r"|conversao de categoria|categoria a para (a )?categoria b|cancelamento de listagem|resgate compulsorio|resgate d[ae]s acoes(?! pn| preferenc)|squeeze[- ]out"
)
N_DELIST = _rx(r"para (a )?categoria a\b|reversao")
P_ACTIV = _rx(
    r"(pedido|solicitacao|requerimento|requisicao) (de|para|da) (a )?(convocacao|instalacao|adocao|inclusao)"
    r"|convocacao.{0,30}(a pedido|por acionistas?|solicitada por)|voto multiplo|(eleicao|votacao) em separado|pedido publico de procuracao"
    r"|acionistas? convocantes?|acao de responsabilidade|inclusao de (materia|candidato)|solicitacao de (acionista|minoritarios)"
    r"|indicac(ao|oes) de (candidatos?|membros?).{0,60}(por|pel[oa]s?) (acionistas?|minoritari)|carta (de|do|da|dos|aberta) (aos? )?acionistas?"
    r"|carta aberta|minoritarios|proxy (fight|contest)|interrupcao d[ae] assembleia|art\.? ?123\b"
)
P_REORG = _rx(
    r"incorporac(ao|oes)\b|\bcisao\b|reorganizacao (societaria|interna)|reestruturacao societaria|protocolo e justificacao"
    r"|drop[- ]?down|spin[- ]?off|segregacao d[ae]|direito de (recesso|retirada)|relacao de (troca|substituicao)"
    r"|conversao (de|das|e resgate d[ae]s) acoes|conversao e (do )?resgate|unificacao (de|das) (classes|acoes)|migracao.{0,30}(novo mercado|nivel [12]|acoes)"
    r"|simplificacao (da )?estrutura|transformacao (de|em) (tipo|sociedade)|redomicili|dupla listagem|criacao de (nova )?classe"
    r"|listagem (na|em|nos) (nyse|nasdaq|estados unidos|eua|bolsa de nova)|programa de (units|adrs?|adss?|bdrs?)|corporate reorganization"
)
N_REORG = _rx(r"incorporacao imobiliaria|incorporacao de (empreendimento|imove|terreno)|incorporadora")
P_RUMOR = _rx(
    r"oscilac(ao|oes) atipica|movimentac(ao|oes) atipica"
    r"|esclarecimentos? (sobre|a respeito|acerca|quanto|referente|de|em resposta|solicitados?).{0,50}(noticia|materia|reportagem|imprensa|midia|veiculad|divulgad|consulta|questionamento|oficio)"
    r"|noticias? (veiculada|divulgada|publicada|de imprensa|na imprensa|na midia)|resposta (ao|a) oficio|oficio (n|b3|cvm|sep|sls)"
    r"|esclarecimentos? (sobre )?consulta|consulta (cvm|b3)|questionamento (cvm|b3|da b3|da cvm)|esclarece (sobre )?(noticia|materia)"
    r"|materia (jornalistica|veiculada|publicada|divulgada)|rumores|especulac|reportagem"
)
P_STAKE = _rx(
    r"participacao acionaria relevante|participacao relevante|art\.? ?12\b|aquisicao/alienacao de participacao|alteracao (de|na) participacao"
    r"|aumento de participacao acionaria|reducao de participacao acionaria|posicao acionaria"
    r"|acionista.{0,80}(adquiriu|alienou|atingiu|passou a deter|reduziu|aumentou).{0,60}(%|participacao|acoes)"
)
P_CAPITAL = _rx(
    r"aumento d[eo] capital|subscricao|homologacao.{0,25}capital|oferta (publica )?(primaria|secundaria|subsequente|de distribuicao|restrita|de acoes)"
    r"|follow[- ]?on|\bipo\b|oferta publica inicial|bookbuilding|direito de preferencia|direitos de subscricao|bonus de subscricao|capitalizacao"
    r"|emissao de (acoes|novas acoes)|oferta de acoes|lancamento d[ae] oferta|precificacao d[ae] oferta|sobras|rateio|aporte de capital"
    r"|capital autorizado|pedido de registro.{0,25}oferta|adiantamento para futuro aumento|\bafac\b|capital increase"
)
P_SPLIT = _rx(
    r"grupamento|desdobramento|\binplit\b|stock split|frac(ao|oes) de acoes|leilao de frac|reenquadramento|bonificacao"
    r"|cotacao (das acoes )?(abaixo|inferior)|cotacao minima|penny stocks?"
)
# eventos que mudam o preço por ação sem mudar o valor da companhia; "desdobramento da ação de indenização" não é um deles
P_SHARE_BASE = _rx(r"grupamento|desdobramento (da totalidade )?(de|das|dos) (acoes|units|certificados)|\binplit\b|stock split|bonificac")


def changes_share_base(assunto: str) -> bool:
    """Grupamento, desdobramento ou bonificação em ações: quebra a comparação de preços de antes e depois."""
    a = norm(assunto)
    if not P_SHARE_BASE.search(a):
        return False
    return not ("sem bonificac" in a and not re.search(r"grupamento|desdobramento", a))


P_BUYBACK = _rx(
    r"recompra de acoes|(programa|plano) de recompra|recompra\b.{0,20}(acoes|units|proprias)|aquisicao de acoes de (sua )?propria emissao"
    r"|acoes de propria emissao|acoes de emissao (da )?propria|cancelamento de acoes|acoes (mantidas )?em tesouraria|programa de aquisicao de acoes|treasury shares"
    r"|buy ?back|share repurchase|equity swap|total return swap"
)
N_BUYBACK = _rx(r"recompra de (debentures|bonds|notes|notas|titulos|cri|cra|cotas)")
P_ACCT = _rx(
    r"(adiamento|postergacao|atraso|prorrogacao|alteracao (da|na|de) data).{0,60}(demonstrac|\bdfs?\b|\bitr\b|\bdfp\b|resultados?|informacoes (financeiras|trimestrais))"
    r"|reapresentac(ao|oes).{0,40}(demonstrac|\bdfs?\b|\bitr\b|\bdfp\b|informacoes (financeiras|trimestrais))|republicacao d[ae]s? demonstrac"
    r"|refazimento|ressalva|abstencao de opiniao|opiniao adversa|(mudanca|troca|substituicao|substitucao) d[eo] auditor"
    r"|auditor(es)? independentes?.{0,30}(substitu|renuncia|mudanca)|suspensao d[eo] registro|erro contabil|inconsistencias? contabe"
    r"|fraude|investigacao (interna|independente)|comite (independente|de investigacao)|deficiencias? (significativas?|de controle)"
)
P_PAYOUT = _rx(
    r"dividendo|juros sobre (o )?capital|\bjcp\b|\bjscp\b|proventos|reducao d[eo] capital|restituicao de capital"
    r"|distribuicao de (lucros|resultado|proventos)|remuneracao (complementar |adicional )?aos acionistas|interest on (own )?(capital|equity)"
    r"|oposicao de credores"
)
P_DEBT = _rx(
    r"debentures?|emissao de (notas|bonds|titulos|cra|cri|letras)|notas? comercia(l|is)|nota promissoria|\bbonds?\b|senior notes|captacao"
    r"|financiamento|emprestimo|resgate antecipado|recompra de (debentures|bonds|notes|notas|titulos)|oferta de recompra|liability management"
    r"|exchange offer|\bnotes\b|bridge loan|\bloan\b|pre[- ]?pagamento|amortizacao extraordinaria|\bcra\b|\bcri\b|\bccb\b|linha de credito|agdeb|debenturistas|securitizacao|refinanciamento|rolagem"
)
P_RATING = _rx(r"rating|ratting|classificacao de risco|agencia de (rating|classificacao)|moody|fitch|standard & poor|s&p global")
P_LEGAL = _rx(
    r"arbitragem|arbitra(l|is)|\barbitro|\bcam \d|acao judicial|medidas? judicia(l|is)|processo (judicial|administrativo|sancionador)"
    r"|decisao (judicial|liminar|do stf|do stj|do tribunal)|liminar|sentenca|acordao|\bcade\b|aneel|anatel|\bans\b|\banp\b|antt|antaq"
    r"|auto de infracao|multa|acordo de leniencia|termo de compromisso|investigacao|operacao da policia|busca e apreensao|denuncia"
    r"|acao civil publica|acao coletiva|class action|transacao tributaria|contencioso|autuacao|concessao|contrato de concessao|reequilibrio"
    r"|revisao tarifaria|reajuste tarifario|interdicao|\bpgfn\b|demandas? societarias?|bloqueio de (recursos|bens)|ministerio publico|\bmpf\b|\btcu\b"
)
P_MGMT = _rx(
    r"renuncia|eleicao\b|destituicao|substituicao d[eo]|novo (diretor|presidente|ceo|cfo)|diretor[- ]presidente|diretor de relacoes|\bdri\b|\bceo\b|\bcfo\b"
    r"|conselho de administracao|membro do conselho|conselheiro|diretoria|alteracao (na|no|de|do|da) (administracao|diretor|composicao|vice|presiden|conselh)"
    r"|composicao d[ao] (conselho|diretoria)|sucessao|afastamento|licenca d[eo]|falecimento|diretor financeiro|vice[- ]presiden|nomeacao|recomposicao"
    r"|mudanca (na|no|de) (diretoria|conselho|administracao|presiden)|lideranca|resignation|appointment of"
)
N_OPA = _rx(r"aquisicao de (titulos|notes|bonds|debentures|senior notes|cri\b|cra\b)|tender offer.{0,30}(notes|bonds)|titulos emitidos")
_ROTULO_REORG = _rx(r"incorporacao, cisao ou fusao( da companhia)?")
_ADR = _rx(r"\badrs?\b|\badss?\b|\bbdrs?\b|depositary|nyse|nasdaq|\bsec\b|securities and exchange|form(ulario)? 15|deregistro")
P_GUID = _rx(r"projec(ao|oes)|guidance|estimativas?|perspectivas|previsao de resultado|outlook")
P_RPT = _rx(r"partes? relacionadas?")

# marcadores (detalhe dentro da categoria)
FLAGS = {
    "recesso": _rx(r"direito de (recesso|retirada)"),
    "preferencia": _rx(r"direito de preferencia|direitos de subscricao|sobras|bonus de subscricao"),
    "conclusao": _rx(r"conclusao|concluid|conclui\b|fechamento d[ae]|fechamento (aquisicao|venda|alienacao)|closing|consumac|liquidacao d[ae] (oferta|operacao)"),
    "rescisao": _rx(
        r"rescisao|recisao|distrato|desistencia|nao (conclusao|consumacao|realizacao)|cancelamento d[ae] (operacao|transacao|oferta|aquisicao|venda)"
        r"|(termino|encerramento) d[ae]s (negociacoes|tratativas)|revogacao d[ae] (oferta|opa)"
    ),
    "extraordinario": _rx(
        r"(dividendos?|proventos?|distribuicao|remuneracao|jcp) (extraordinari|adiciona)|reducao d[eo] capital|restituicao de capital|extraordinary dividend"
        r"|oposicao de credores"
    ),
    "edital": _rx(r"\bedital\b"),
    "leilao": _rx(r"\bleilao\b"),
    "superveniente": _rx(r"supervenient"),
    "cade": _rx(r"\bcade\b"),
    "nao_vinculante": _rx(r"nao[- ]vinculante"),
    "vinculante": _rx(r"(?<!nao )(?<!nao-)\bvinculante"),
    "rj": _rx(r"recuperacao judicial|judicial (reorganization|recovery)"),
    "re": _rx(r"recuperacao extrajudicial"),
    "waiver": _rx(r"\bwaivers?\b|vencimento antecipado|\bcovenants?\b"),
    "pilula": _rx(r"atingimento de participacao|poison pill|dispensa d[ae] (obrigacao de )?(realizacao d[ae] )?(opa|oferta publica)|protecao (a|da) dispersao"),
    "upi": _rx(r"\bupis?\b|unidades? produtivas? isoladas?"),
    "auditor": _rx(r"auditor"),
    "atraso": _rx(r"adiamento|postergacao|atraso|prorrogacao"),
}


def is_english(assunto: str) -> bool:
    n = norm(assunto)
    if not n:
        return False
    if re.match(r"^(material fact|notice to|minutes of|call notice)", n):
        return True
    words = n.split()
    en = sum(1 for w in words if w in {"the", "of", "and", "to", "for", "on", "with", "shareholders", "board", "company", "notice", "approval", "shares"})
    pt = sum(1 for w in words if w in {"de", "da", "do", "das", "dos", "e", "para", "em", "com", "sobre", "ao", "aos"})
    return en >= 2 and en > pt


def classify(categoria: str, tipo: str, especie: str, assunto: str) -> tuple[list[str], list[str]]:
    """-> (categorias em ordem de prioridade, marcadores)."""
    cat, tp, esp = norm(categoria), norm(tipo), norm(especie)
    a = norm(assunto)
    hit: set[str] = set()

    # --- o próprio tipo de documento já decide alguns casos
    if cat.startswith("opa"):
        hit.add("OPA")
    if "recuperacao judicial ou extrajudicial" in cat or "falencia" in cat or "em liquidacao" in cat:
        hit.add("DISTRESS")
    if cat == "acordo de acionistas" or "acordos de acionistas" in cat:
        hit.add("CTRL")
    if "participacao acionaria" in tp or "participacao acionaria" in esp:
        hit.add("STAKE")
    if "protocolo e justificacao" in esp:
        hit.add("REORG")
    if "aumento de capital" in tp:
        hit.add("CAPITAL")
    if "partes relacionadas" in cat:
        hit.add("RPT")
    if "rating" in tp:
        hit.add("RATING")
    if "esclarecimentos sobre questionamentos" in tp:
        hit.add("RUMOR")
    if "mudanca de auditor" in tp:
        hit.add("ACCT")
    if "voto multiplo" in tp or "solicitacao de acionista" in tp or "pedidos publicos de procuracao" in esp:
        hit.add("ACTIV")
    if "demandas societarias" in cat:
        hit.add("LEGAL")
    if "debenturistas" in cat or tp == "agdeb":
        hit.add("DEBT")
    if "ato homologatorio" in cat:
        hit.add("CAPITAL" if re.search(r"capital", a) else "CTRL" if re.search(r"control|participacao", a) else "MGMT" if P_MGMT.search(a) else "OTHER")
    if tp == "laudo de avaliacao" and not P_OPA.search(a):
        hit.add("REORG")

    # --- assunto
    if a:
        if P_OPA.search(a):
            # "oferta pública de aquisição de títulos/notes/debêntures" é recompra de dívida
            hit.add("DEBT" if N_OPA.search(a) else "OPA")
        if P_DISTRESS.search(a):
            hit.add("DISTRESS")
        if P_STAKE.search(a):
            hit.add("STAKE")
        if P_BUYBACK.search(a) and not N_BUYBACK.search(a):
            hit.add("BUYBACK")
        m = _ROTULO_REORG.sub(" ", a)
        if P_MNA.search(m) and (P_MNA_FORTE.search(m) or not N_MNA.search(m)):
            hit.add("MNA")
        if P_CTRL.search(a):
            hit.add("CTRL")
        if P_DELIST.search(a) and not N_DELIST.search(a):
            # deslistagem no exterior (ADR, SEC) é reorganização da listagem, não fechamento de capital no Brasil
            hit.add("REORG" if _ADR.search(a) and not re.search(r"companhia aberta|categoria a\b|\bcvm\b", a) else "DELIST")
        if P_ACTIV.search(a):
            hit.add("ACTIV")
        if P_REORG.search(a) and not N_REORG.search(a):
            hit.add("REORG")
        if P_RUMOR.search(a):
            hit.add("RUMOR")
        if P_CAPITAL.search(a):
            hit.add("CAPITAL")
        if P_SPLIT.search(a):
            hit.add("SPLIT")
        if P_ACCT.search(a):
            hit.add("ACCT")
        if P_PAYOUT.search(a):
            hit.add("PAYOUT")
        if P_DEBT.search(a):
            hit.add("DEBT")
        if P_RATING.search(a):
            hit.add("RATING")
        if P_LEGAL.search(a):
            hit.add("LEGAL")
        if P_RPT.search(a):
            hit.add("RPT")
        if P_GUID.search(a):
            hit.add("GUID")
        if P_MGMT.search(a):
            hit.add("MGMT")

    # --- desambiguação
    forte = bool(a and P_MNA_FORTE.search(_ROTULO_REORG.sub(" ", a)))
    if "STAKE" in hit and "MNA" in hit and not forte and not re.search(r"controle|totalidade|100%", a):
        hit.discard("MNA")  # art. 12 não é M&A da companhia
    if "BUYBACK" in hit and "MNA" in hit and not forte:
        hit.discard("MNA")
    if "OPA" in hit and "MNA" in hit and not forte and not re.search(r"proposta|combinacao|contrato|controle", a):
        hit.discard("MNA")  # "aquisição" já está no nome da oferta
    if "OPA" in hit and "CAPITAL" in hit and not re.search(r"aumento d[eo] capital|subscricao", a):
        hit.discard("CAPITAL")  # "oferta pública" de aquisição, não de distribuição
    if "DEBT" in hit and "CAPITAL" in hit and re.search(r"debentures?|notas|bonds|cra\b|cri\b", a) and not re.search(r"\bacoes|aumento d[eo] capital", a):
        hit.discard("CAPITAL")
    if "DEBT" in hit and "MNA" in hit and not forte and re.search(r"debentures?|notas comerciais|bonds", a) and not re.search(r"aquisicao d[aeo]|venda d[aeo]|alienacao d[aeo]", a):
        hit.discard("MNA")
    if "PAYOUT" in hit and "SPLIT" in hit and not re.search(r"grupamento|desdobramento|frac|bonificacao", a):
        hit.discard("SPLIT")
    if "DISTRESS" in hit:
        hit.discard("LEGAL")  # processo de RJ já está dito
    if "RUMOR" in hit and "ACCT" in hit and not re.search(r"auditor|demonstrac|ressalva|fraude", a):
        hit.discard("ACCT")
    if hit - {"MGMT", "GUID", "OTHER"}:
        hit.discard("OTHER")
    if not hit:
        hit.add("OTHER")

    cats = [c for c in PRIORITY if c in hit]
    flags = [k for k, rx in FLAGS.items() if a and rx.search(a)]
    if "participacao acionaria" in esp:
        flags.append("compra" if "aquisicao" in esp else "venda")
    if "mudanca de auditor" in tp and "auditor" not in flags:
        flags.append("auditor")
    return cats, flags


def importance(kind: str, cats: list[str], flags: list[str]) -> int:
    """3 = evento de situação especial de primeira linha; 2 = relevante; 1 = rotina."""
    main = cats[0]
    if main == "OPA":
        return 2 if "superveniente" in flags and kind != "OPA" else 3
    if main == "DELIST":
        return 3
    if main in ("MNA", "CTRL", "DISTRESS", "ACTIV") and kind in ("FR", "OPA", "RJ", "PP"):
        return 3
    if main in SPECIAL:
        return 2
    if "extraordinario" in flags:
        return 2
    return 1
