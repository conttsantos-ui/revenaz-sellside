"""Funções puras de pipeline/cade.py e pipeline/cade_texto.py: leitura de editais e despachos do SEI,
normalização de decisões e montagem dos casos.

As listas de requerentes são de editais reais (2015 a 2026), com a contagem conferida à mão; as decisões
são os rótulos do CSV de dados abertos e frases de despachos da Superintendência-Geral. Nada aqui usa a
rede nem os arquivos baixados: as páginas e as linhas de CSV são montadas no próprio teste.
"""
import datetime as dt

import pytest

from pipeline import cade
from pipeline import cade_texto as T

# --------------------------------------------------------------------------- separação de partes

PARTES = [
    ("General Motors Holdings LLC, Comexport Trading Comércio Exterior Ltda. e PACE Planta Automotiva do Ceará Ltda.", 3),
    ("EMSTEEL Building Materials PJSC, ITOCHU Corporation, JFE Steel Corporation, e POSCO Co., LTD.", 4),
    ("Oak Comercializadora de Energia Ltda., Vora Gestão e Consultoria de Energia e Gás S.A. e Santander Corretora de Seguros, "
     "Investimentos e Serviços S.A.", 3),
    ("Bayer Aktiengesellschaft e BASF Agricultural Solutions GmbH.", 2),
    ("APMC MA Holding II B.V., Thaumas NV, ParticipatieMaatschappij Vlaanderen NV, Société Fédérale de Participations et "
     "d'Investissement NV/SA e R-Logitech S.A.", 5),
    ("Itochu Corporation, IINO Kaiun Kaisha, Ltd., STC Shipping Pte. Ltd. e BW Epic Kosan Ltd.", 4),
    ("Sandvik Rock Processing Brasil Ltda, GVLD Participações S.A., Gustavo Rodrigues Madeira da Cruz e Guilherme Rodrigues da Cruz.", 4),
    ("Revita Engenharia S.A., Biotérmica Energia S.A., Cesar Weinschenck de Faria, Carlos Weinschenck de Faria, Fernando Hartmann E "
     "René de Matos Caramez.", 6),
    ("Biapar Bens Imóveis, Administração e Participação LTDA. e Hatiha Comercial Imobiliária LTDA.", 2),
    ("Companhia de Alimentos do Nordeste S.A. - Cialne, G5 Participações S.A. e DT Agroindústria Comércio e Transportes Ltda.", 3),
    ("Group Zaka Ltda., Centro de Conveniências Millennium Ltda., Auto Posto Ferrari Ltda.; Auto Posto Jockey Club Ltda.; "
     "Abastecedora de Combustíveis Castelinho Ltda.; Abastecedora de Combustíveis Vargas Ltda. e Abastecedora de Combustíveis "
     "Itacolomi Ltda.", 7),
    ("Grupo SNF e BASF SE.", 2),
    ("Mitsui Gás e Energia do Brasil Ltda. / Companhia de Gás da Bahia - Bahiagás.", 2),
    ("Associação Congregação de Santa Catarina (ACSC São Paulo) e Associação Congregação de Santa Catarina (ACSC do Sul).", 2),
    ("Laticínios Bela Vista S.A. e Cooperativa Mista dos Produtores de Leite de Morrinhos.", 2),
    ("Goiasminas Indústria de Laticínios Ltda.e A.R.C. Logística e Alimentos Ltda.", 2),
    ("Clariens Educação S.A. e Sociedade Educação e Gestão de Excelência / Vila Velha S.A.", 2),
    ("Rede Bom Comércio Ltda. DMA Distribuidora S.A.", 2),
    ("Companhia Energética de Minas Gerais, Companhia de Desenvolvimento Econômico de Minas Gerais e Imetame Energia S.A.", 3),
    ('Public Investment Fund ("PIF") e Paramount Skydance Corporation ("PSKY").', 2),
    ("Vale S.A. e Mineração Usiminas S.A.", 2),
    ("Lins 07 Energia SPE S.A. e Mineração Vale Verde do Brasil LTDA.", 2),
    ("Kaon Investment Fund ICAV, Elis S.A.", 2),
    ("Companhia AIX de Participações e V.tal - Rede Neutra de Telecomunicações S.A.", 2),
    ("Guerro & Pagnussat Ltda. Supermercado Superpão S.A.", 2),
    ("Projeto Imobiliário 39 Ltda. e Fundo de Investimento Imobiliário Península - Responsabilidade Limitada.", 2),
    ("Companhia Brasileira de Alumínio e Aluminum Corporation of China Limited.", 2),
    ("Darling Ingredients Inc. e Indústria de Rações Patense Ltda.", 2),
    ("Cosan Lubrificantes e Especialidades S.A. e Shell Brasil Petróleo Ltda.", 2),
    ("Petrobras, Shell e TotalEnergies", 3),
    ("Itaú Unibanco, XP Investimentos S.A.", 2),
    ("Fundo de Investimento em Participações Beira-Rio - Multiestratégia Investimento no Exterior e AGC Energia S.A.", 2),
    ("Rio Tinto do Brasil Ltda., LLC, South32 Minerals S.A. e Mineração Rio do Norte S.A.", 3),
    ("Saber Serviços Educacionais Ltda. e Somos Educação S.A.", 2),
    ("MODEC Holdings Netherlands B.V., Mitsubishi Corporation, PRA-1 MV 15 B.V., Tupi Pilot MV22 B.V, e Guara MV23 B.V.", 5),
    ("Banco BTG Pactual S.A.", 1),
    ("Café do Brasil Participações S.A., Gustavo Lopes Gama, Guilherme Lopes Gama, e Maria Cristina Lopes Gama.", 4),
    ("BV Empreendimentos e Participações S/A e ONE DI JV Empreendimentos e Participações S.A.", 2),
    ("Tata Steel Limited e thyssenkrupp AG.", 2),
    ("Votorantim Geração de Energia S.A., Canada Pension Plan Investment Board e CESP - Companhia Energética de São Paulo.", 3),
    ('AKOFS Offshore 1 AS ("AKOFS"); Akastor AS ("Akastor"); Mitsui & Co., Ltd. ("Mitsui") e Mitsui O.S.K. Lines, Ltd. ("MOL").', 4),
    ("Total Lubrificantes do Brasil Ltda., Zema Cia. de Petróleo, Zema Diesel Comércio e Transportes Ltda. e Zema Importação Ltda.", 4),
    ("Telefónica Infra, S.L. e Daytona HolCo, S.L.", 2),
    ("Decolar.com Ltda., Travel Reservations S.R.L., Fidelidade Viagens e Turismo S.A. e TAM Linhas Aéreas S/A.", 4),
    ("Sinqia S.A. Connecting Blocks Consultoria S.A., Pitang Consultoria e Sistemas S.A., André Luiz de Souza Carneiro e Rodrigo "
     "Gonçalves Bueno.", 5),
    ("BM Rio Automóveis Ltda. Luis Fernando Memória Porto, Sergio Augusto Guerra de Resende, Raviera Motors Comércio e Administração "
     "de Veículos Ltda. e Raviera RMJR Comércio de Veículos Ltda.", 5),
    ("BTG Pactual Asset Management S.A. Distribuidora de Títulos e Valores Mobiliários, Clave Gestora de Recursos Ltda., Clave "
     "Alternativos Gestora de Recursos Ltda. CLVC Participações S.A., CLVE Participações Ltda. e Clave Capital Holding Ltda.", 6),
    ("Mubadala Capital IAV Fundo de Investimento em Participações Multiestratégia (Brazil) e Investimentos e Participações em "
     "Infraestrutura S.A. - INVEPAR.", 2),
    ("Green Investment Group Investiments Limited e o Salus – Fundo de Investimento em Participações Multiestratégia.", 2),
    ("Cia de Cimento Itambé e a Engie Brasil Energias Complementares Participações Ltda.", 2),
    ("Brasil Agronegócio - Fundo de Investimento em Participações - Multiestratégia e Indústria de Compensados Guararapes Ltda.", 2),
    ("Grupo SNF e Especialidades Químicas e Materiais de Performance do Brasil Ltda.", 2),
    ("Iharabras S.A. Indústrias Químicas, Agroseiva Comércio Agropecuário Ltda. e SC Tecnologia Agrícola Ltda.", 3),
]


# Aqui quem decide é o léxico (pipeline/ref/cade_lexico.json): a palavra depois do " e " é de meio de razão
# social ("Vigilância e Segurança"), não o começo de outro nome.
PARTES_PELO_LEXICO = [
    ("Sequoia Log S.A., Lotus Logística Integrada Ltda. e Sete Serviços de Entrega de Títulos e Encomendas Ltda.", 3),
    ("WEG-CESTARI Redutores e Motorredutores S.A e Geremia Redutores Ltda.", 2),
    ("CDF Assistência e Suporte Digital S.A. e Inter Partner Assistance Prestadora de Serviços de Assistência 24 Horas Ltda.", 2),
    ("Diagnósticos da América S.A. e Gesto Saúde Sistemas Informatizados, Consultoria Médica e Corretora de Seguros Ltda.", 2),
    ("Graber Sistemas de Segurança Ltda., Sunset Vigilância e Segurança Ltda., Sunset Serviços Patrimoniais Ltda e Sunplus "
     "Sistemas de Serviços Ltda.", 4),
    ("Itaúsa - Investimentos Itaú S.A., Cambuhy I Fundo de Investimentos em Participações, Brasil Warrant Administração de Bens "
     "e Empresas S.A e J&F Investimentos S.A.", 4),
    ("Supermix Vale Distribuidora S.A., Mixpet Comércio e Distribuição de Alimentos e Artigos para Animais Ltda. e Fidélité "
     "Design Ltda.", 3),
]


@pytest.mark.parametrize("texto, quantas", PARTES + PARTES_PELO_LEXICO, ids=lambda valor: str(valor)[:40])
def test_separar_partes_conta(texto, quantas):
    assert len(T.separar_partes(texto)) == quantas


def test_separar_partes_nomes():
    # vírgula e " e " dentro da razão social não separam; o ponto final da lista sai, o da abreviatura fica
    assert T.separar_partes("Oak Comercializadora de Energia Ltda., Vora Gestão e Consultoria de Energia e Gás S.A. e Santander "
                            "Corretora de Seguros, Investimentos e Serviços S.A.") == [
        "Oak Comercializadora de Energia Ltda.", "Vora Gestão e Consultoria de Energia e Gás S.A.",
        "Santander Corretora de Seguros, Investimentos e Serviços S.A."]
    assert T.separar_partes("Green Investment Group Investiments Limited e o Salus – Fundo de Investimento em Participações "
                            "Multiestratégia.") == [
        "Green Investment Group Investiments Limited", "Salus – Fundo de Investimento em Participações Multiestratégia"]
    assert T.separar_partes("B3 S.A. - Brasil, Bolsa, Balcão e Neoway Tecnologia Integrada S.A.") == [
        "B3 S.A. - Brasil, Bolsa, Balcão", "Neoway Tecnologia Integrada S.A."]
    # o ponto que falta na abreviatura é reposto
    assert T.separar_partes("WEG-CESTARI Redutores e Motorredutores S.A e Geremia Redutores Ltda.") == [
        "WEG-CESTARI Redutores e Motorredutores S.A.", "Geremia Redutores Ltda."]
    assert T.separar_partes(None) == [] and T.separar_partes(" . ") == []


def test_campos_do_edital():
    texto = ("Edital nº 997, de 28 de dezembro de 2026. Nos termos do art. 53, § 2º, da Lei nº 12.529/2011, dá-se publicidade ao Ato "
             "de Concentração nº 08700.012485/2026-46. Partes: Minerals Technologies Inc. e Clariant AG. Advogados: Fulano de Tal. "
             "Natureza da Operação: aquisição de controle. Setor econômico envolvido: extração de argila (CNAE 0810-0/07).")
    assert T.campos_edital(texto) == ("Minerals Technologies Inc. e Clariant AG.", "aquisição de controle.",
                                      "extração de argila (CNAE 0810-0/07).")
    # rótulo repetido, rótulo com erro de digitação e "Terceiro Interessado" (que não é o rótulo de partes)
    assert T.campo("Requerentes: Requerentes: Alfa S.A. e Beta Ltda.", "partes") == "Alfa S.A. e Beta Ltda."
    assert T.campo("Ato de Concentração nº 1. Requererentes: Alfa S.A. e Beta Ltda.", "partes") == "Alfa S.A. e Beta Ltda."
    assert T.campo("Terceiro Interessado: Gama S.A. Advogados: Fulano.", "partes") is None
    assert T.campo("Terceiro Interessado: Gama S.A. Advogados: Fulano.", "terceiros") == "Gama S.A."


# --------------------------------------------------------------------------- processo, datas, CNAE, reparo de texto


def test_numero_do_processo():
    assert T.processo_valido("08700.012485/2026-46")
    assert not T.processo_valido("08700.012485/2026-47")          # dígito verificador trocado
    assert not T.processo_valido("53500.022061/2004")             # numeração antiga, sem dígitos
    assert T.processos("AC nº 08700.012293/2026-30 e 08700.012293/2026-31; ver 08700 . 012485 / 2026 - 46 e "
                       "08700.012293/2026-30") == ["08700.012293/2026-30", "08700.012485/2026-46"]


def test_datas():
    assert T.data_extenso("Edital nº 474, de 30 de dezembro de 2015. Nos termos") == dt.date(2015, 12, 30)
    assert T.data_extenso("1º de fevereiro de 2018") == dt.date(2018, 2, 1)
    assert T.data_extenso("31 de fevereiro de 2018") is None and T.data_extenso(None) is None
    assert T.data_br("assinado em 23/02/2015, às 12:03") == dt.date(2015, 2, 23)
    assert T.data_br("31/02/2015") is None and T.data_br("-") is None


@pytest.mark.parametrize("texto, codigos", [
    ("distribuição de energia elétrica (CNAE 3514-0/00)", ["3514-0/00"]),
    ("(CNAE 86.10-1-01) e (CNAE 86.10-1-02)", ["8610-1/01", "8610-1/02"]),            # subclasse com hífen
    ("CNAE 45.11-1 - Comércio a varejo de veículos", ["4511-1"]),                       # só a classe
    ("35.11\u20105/01 e 3511-5/01", ["3511-5/01"]),                                     # hífen tipográfico; sem repetição
    ("(CNAEs 3511-5/01, 3512-3/00 e 3514-0)", ["3511-5/01", "3512-3/00", "3514-0"]),
    ("incorporação de empreendimentos imobiliários (CNAE 41.10- 7/00)", ["4110-7/00"]),
    ("comércio de alimentos, sem código", []),
    (None, []),
])
def test_cnaes(texto, codigos):
    assert T.cnaes(texto) == codigos


@pytest.mark.parametrize("gravado, corrigido", [
    ("A operação ? aquisição de ativos ? envolve", "A operação – aquisição de ativos – envolve"),
    ("detidas pela Rede D?Or São Luiz S.A. (?Rede D?Or?)", "detidas pela Rede D’Or São Luiz S.A. (“Rede D’Or”)"),
    ("(?Compradora?) e (?Vendedora?)", "(“Compradora”) e (“Vendedora”)"),
    ("caixa d?água", "caixa d’água"),
    ("Qual o prazo? Trinta dias.", "Qual o prazo? Trinta dias."),                       # interrogação de verdade fica
    ("Ontario Teachers? Pension Plan", "Ontario Teachers? Pension Plan"),               # ambíguo: não mexe
    ("", ""),
    (None, None),
])
def test_sem_interrogacao(gravado, corrigido):
    assert T.sem_interrogacao(gravado) == corrigido


# --------------------------------------------------------------------------- tipo de operação e decisão


@pytest.mark.parametrize("texto, tipos", [
    # os rótulos de "Natureza da Operacao" do CSV...
    ("Aquisição de controle", ["aquisicao_controle"]),
    ("Aquisição de quotas/ações sem aquisição de controle", ["aquisicao_participacao"]),
    ("Aquisição de ativos", ["aquisicao_ativos"]),
    ("Consolidação de controle", ["consolidacao_controle"]),
    ("Joint-venture clássica", ["joint_venture"]),
    ("Joint-venture concentracionista", ["joint_venture"]),
    ("Contrato associativo", ["contrato_associativo"]),
    ("Incorporação", ["incorporacao"]),
    ("Fusão", ["fusao"]),
    ("Outra  forma  de  operação  não  coberta  pelas  alternativas  anteriores", ["outros"]),
    # ...e o que os editais escrevem
    ("aquisição de participação societária", ["aquisicao_participacao"]),
    ("aquisição de ações", ["aquisicao_participacao"]),
    ("formação de uma joint-venture", ["joint_venture"]),
    ("aquisições de imóveis", ["aquisicao_ativos"]),
    ("constituição de consórcio", ["contrato_associativo"]),
    ("aquisição", ["aquisicao_outros"]),
    ("", []),
    (None, []),
])
def test_tipo_operacao(texto, tipos):
    assert T.tipo_operacao(texto) == tipos


@pytest.mark.parametrize("rotulo, termo", [
    ("Aprovação sem restrições", "aprovacao_sem_restricoes"),
    ("Aprovação com restrições", "aprovacao_com_restricoes"),
    ("Aprovação condicionada à celebração e ao cumprimento de ACC", "aprovacao_com_restricoes"),
    ("Não conhecimento", "nao_conhecimento"),
    ("Reprovação", "reprovacao"),
    ("Arquivamento por perda de objeto", "arquivamento"),
    ("Arquivado por falta de Informações", "arquivamento"),
    ("Impugnação ao Tribunal", "impugnacao_tribunal"),
    ("-", None),
    ("", None),
    (None, None),
])
def test_decisao_dos_rotulos_do_csv(rotulo, termo):
    assert T.decisao(rotulo) == termo
    assert termo is None or termo in T.DECISOES


@pytest.mark.parametrize("teor, termo", [
    ("Decido pela aprovação sem restrições.", "aprovacao_sem_restricoes"),
    ("Decido pelo não conhecimento da operação.", "nao_conhecimento"),
    ("decido pela aprovação condicionada à celebração de Acordo em Controle de Concentrações", "aprovacao_com_restricoes"),
    ("decido pelo arquivamento do presente processo, sem julgamento de mérito, por perda de objeto", "arquivamento"),
    ("homologo a desistência da notificação", "arquivamento"),
    # a SG que impugna recomendando a rejeição impugnou: quem reprova é o Tribunal
    ("decido pela impugnação ao Tribunal do Cade com recomendação de rejeição do presente ato de concentração.",
     "impugnacao_tribunal"),
    # decisão de mérito junto com decisão sobre terceiro interessado
    ("decido pelo indeferimento do pedido de intervenção como terceiro interessado da ICTSI; e, pela aprovação sem restrições.",
     "aprovacao_sem_restricoes"),
    # atos de instrução não encerram o caso
    ("decido pelo não enquadramento do caso como procedimento sumário", None),
    ("declarar o Ato de Concentração complexo, e determinar a realização das diligências", None),
    ("decido pelo deferimento do pedido de habilitação como terceiro interessado, formulado pela CERC", None),
    ("decido pelo não conhecimento do recurso interposto pela terceira interessada", None),
    ("decido pela recomendação de não-cumprimento dos requisitos constantes na Cláusula 3.2.1 do Acordo em Controle de Concentrações",
     None),
    ("Determino a emenda da notificação.", None),
])
def test_decisao_do_teor_dos_despachos(teor, termo):
    assert T.decisao(teor) == termo


def test_categorias_de_instrucao():
    assert T.categorias_decisao("decido pelo não enquadramento do caso como procedimento sumário") == ["rito_ordinario"]
    assert T.categorias_decisao("declarar o Ato de Concentração complexo") == ["complexidade"]
    assert T.categorias_decisao("Junte-se aos autos.") == ["outros"] and T.categorias_decisao("") == []


def _despacho(decisao, dia, retificacao=False):
    data = dt.date(2026, 3, dia)
    return {"decisao": decisao, "dt_decisao": data, "dt_publicacao": data, "retificacao": retificacao, "id": str(dia)}


def test_desfecho_do_caso():
    aprovado, impugnado, instrucao = _despacho("aprovacao_sem_restricoes", 10), _despacho("impugnacao_tribunal", 12), _despacho(None, 20)
    cobertura = dt.date(2025, 1, 1)
    # vale o último despacho que encerra o caso; atos de instrução posteriores não o desfazem
    assert cade._despacho_final([aprovado, instrucao]) is aprovado
    assert cade._despacho_final([instrucao]) is None
    # a retificação que muda a decisão toma o lugar do original; a que só corrige nomes não muda nem a data
    trocado = _despacho("nao_conhecimento", 15, retificacao=True)
    repetido = _despacho("aprovacao_sem_restricoes", 15, retificacao=True)
    assert cade._despacho_final([aprovado, trocado]) is trocado
    assert cade._despacho_final([aprovado, repetido]) is aprovado
    assert cade._despacho_final([repetido]) is repetido             # o original não está no índice
    # caso do CSV: decisão final, já transitada em julgado
    do_csv = {"decisao": "aprovacao_com_restricoes", "dt_decisao": dt.date(2024, 5, 2), "decidido_por": "Tribunal"}
    assert cade._desfecho(do_csv, aprovado, None, cobertura) == ("aprovacao_com_restricoes", dt.date(2024, 5, 2), "Tribunal", "transitado")
    # fora do CSV: decidido pela SG, ainda sem trânsito em julgado
    assert cade._desfecho(None, aprovado, None, cobertura) == ("aprovacao_sem_restricoes", dt.date(2026, 3, 10), "SG", "decidido_sg")
    # impugnado: a decisão final é do Tribunal e ainda não veio
    assert cade._desfecho(None, impugnado, None, cobertura) == ("impugnacao_tribunal", dt.date(2026, 3, 12), "SG", "em_analise")
    # sem despacho: em análise só dentro do período coberto pelo índice de despachos
    assert cade._desfecho(None, None, dt.date(2026, 12, 1), cobertura) == ("em_analise", None, None, "em_analise")
    assert cade._desfecho(None, None, dt.date(2015, 6, 1), cobertura) == (None, None, None, None)
    assert cade._desfecho(None, None, dt.date(2026, 12, 1), None) == (None, None, None, None)


# --------------------------------------------------------------------------- papéis e listas de partes


def test_papeis_pelo_resumo():
    partes = [("Alfa Participações S.A.", "Alfa"), ("Beta Indústria Ltda.", None), ("Gama Holding S.A.", "Gama")]
    resumo = ("Aquisição, pela Alfa Participações S.A., da totalidade das quotas da Beta Indústria Ltda., atualmente detidas "
              "pela Gama Holding S.A.")
    assert T.papeis(partes, resumo) == {0: "adquirente", 1: "alvo", 2: "vendedor"}
    assert T.papeis(partes, "Trata-se de operação no setor de bebidas.") == {}
    assert T.papeis(partes, None) == {}


def test_adquirente_pela_ordem_do_edital():
    edital = {"partes": ["Compradora S.A.", "Alvo Ltda."]}
    nomes = ["ALVO LTDA", "COMPRADORA S/A"]                         # o CSV grafa e ordena de outro jeito
    assert cade._adquirente_pela_ordem(nomes, edital, {}, ["aquisicao_controle"]) == 1
    assert cade._adquirente_pela_ordem(nomes, edital, {0: "adquirente"}, ["aquisicao_controle"]) is None   # o resumo já apontou
    assert cade._adquirente_pela_ordem(nomes, edital, {}, ["joint_venture"]) is None                        # não há adquirente
    assert cade._adquirente_pela_ordem(nomes, edital, {1: "alvo"}, ["aquisicao_ativos"]) is None            # o resumo diz outra coisa
    assert cade._adquirente_pela_ordem(nomes, None, {}, ["aquisicao_controle"]) is None


def test_partes_que_so_o_edital_lista():
    edital = {"partes": ["Acciona Construcción, S.A.", "Linha Universidade Participações S.A.", "Concessionária Move São Paulo S.A."]}
    do_csv = ["Linha Universidade Participações S.A.", "Concessionária Move São Paulo S.A"]
    assert cade._so_no_edital(do_csv, edital) == ["Acciona Construcción, S.A."]
    # se alguma parte do CSV não está no edital, a diferença é de grafia: não completa
    assert cade._so_no_edital(["Super CDMD Comércio de Veículos Ltda.", "Sansul Veículos Ltda."],
                              {"partes": ["CDMD Comércio de Veículos Ltda.", "Sansul Veículos Ltda.", "Outra S.A."]}) == []
    assert cade._so_no_edital(do_csv, None) == []


def test_textos_do_csv():
    assert cade._limpo(" Não  informado ") is None and cade._limpo("-") is None and cade._limpo(" a \r\n b\t") == "a b"
    assert cade._frase("Comércio Atacadista de Gás Liquefeito de Petróleo (Glp)") == (
        "Comércio atacadista de gás liquefeito de petróleo (GLP)")
    assert cade._frase("Serviços de Comunicação Multimídia - SCM") == "Serviços de comunicação multimídia - SCM"
    assert cade._cnaes({"cnaes": {"3511-5/01": "x"}}, {"cnaes": ["3511-5", "4110-7/00"]}) == ["3511-5/01", "4110-7/00"]


# --------------------------------------------------------------------------- download: janelas e páginas do índice


def test_janelas_do_indice():
    hoje = dt.date(2026, 12, 29)
    # primeira vez: tudo desde a data inicial, um ano por consulta
    assert cade._janelas({}, dt.date(2025, 1, 1), hoje) == [
        (dt.date(2025, 1, 1), dt.date(2025, 12, 31)), (dt.date(2026, 1, 1), hoje)]
    # depois: só de 15 dias antes da última publicação indexada até hoje
    indice = {"1": {"publicacao": "2015-01-07"}, "2": {"publicacao": "2026-12-28"}}
    assert cade._janelas(indice, dt.date(2015, 1, 1), hoje) == [(dt.date(2026, 12, 13), hoje)]
    # índice que começa depois da data inicial: busca também o trecho que falta
    indice = {"1": {"publicacao": "2026-01-02"}, "2": {"publicacao": "2026-12-23"}}
    assert cade._janelas(indice, dt.date(2025, 1, 1), hoje) == [
        (dt.date(2025, 1, 1), dt.date(2025, 12, 31)), (dt.date(2026, 1, 1), dt.date(2026, 1, 2)), (dt.date(2026, 12, 8), hoje)]


def _resultado(linhas: int, primeira: int, total: int) -> str:
    """Página de resultados da pesquisa de publicações do SEI, só com o que o leitor usa."""
    trs = "".join(
        f'<tr id="trPublicacaoA{i}" class="pesquisaLinha"><td>x</td><td>18{i:05d}</td><td>Edital {i}</td><td>BSE</td>'
        f'<td>28/12/2026</td><td><a title="Coordenação">CGAA5</a></td><td>x</td><td>Edital do Ato de Concentra&ccedil;&atilde;o</td>'
        f'<td></td><td><a href="controlador_publicacoes.php?acao=publicacao_visualizar&id_documento={2000000 + i}'
        f'&id_orgao_publicacao=0">ver</a></td></tr>\n<tr id="trPublicacaoB{i}"><td colspan="9">Edital n&ordm; {i}, de 28 de '
        f'dezembro de 2026. Nos termos ...</td></tr>' for i in range(primeira, primeira + linhas))
    barra = f"Exibindo {primeira} - {primeira + linhas - 1} de {total}" if total > 20 else f"{total} resultados"
    return f'<form id="frmPublicacaoPesquisa"><div class="pesquisaBarraD">{barra}</div><table>{trs}</table></form>'


class _Resposta:
    def __init__(self, pagina: str):
        self.content = pagina.encode("iso-8859-1")


def test_pagina_do_indice():
    pagina = _resultado(20, 21, 45)
    assert cade._contagem(pagina, 20) == (21, 45)
    assert cade._defeito(_Resposta(pagina), 20) == ""
    assert cade._defeito(_Resposta(pagina), 40)                     # pedida a 41ª linha, veio a 21ª: não serve
    assert cade._defeito(_Resposta(_resultado(5, 41, 45)), 40) == ""
    assert cade._defeito(_Resposta(_resultado(4, 41, 45)), 40)      # faltou linha
    assert cade._defeito(_Resposta("<html>manutenção</html>"), 0)
    assert cade._defeito(_Resposta('<form id="frmPublicacaoPesquisa">Nenhum resultado encontrado.</form>'), 0) == ""
    linhas = cade._linhas(_resultado(8, 1, 8), 68)
    assert len(linhas) == 8
    assert linhas[0] == {"id": "2000001", "serie": 68, "numero_sei": "1800001", "descricao": "Edital 1", "publicacao": "2026-12-28",
                         "unidade": "CGAA5", "resumo": "Edital do Ato de Concentração",
                         "trecho": "Edital nº 1, de 28 de dezembro de 2026. Nos termos…"}


def test_documento_enxuto():
    pagina = ('<html><head><style>p {margin: 0}</style></head><body class="infra-doc"><img src="data:image/png;base64,AAAA" />'
              "<p>Edital n\xba 1</p></body></html>").encode("iso-8859-1")
    assert cade._enxuto(pagina) == '<body class="infra-doc"><img src="" /><p>Edital nº 1</p></body></html>'


# --------------------------------------------------------------------------- documentos do SEI

EDITAL_1 = ("08700.012485/2026-46", "Partes: Minerals Technologies Inc., Companhia Brasileira de Bentonita Ltda., Clariant Brasil Ltda e "
            "Clariant AG. Advogados: Fulano de Tal e Beltrana de Tal. Natureza da Operação: aquisição de controle. Setor econômico "
            "envolvido: extração de argila e processos associados (CNAE 0810-0/07).")
EDITAL_3 = ("08700.009680/2026-99", "Partes: Direcional Engenharia S.A., Un1ca S.A. e Un1ca CE Salinas Construções SPE Ltda. Advogados: "
            "Fulano de Tal. Natureza da operação: aquisição de participação societária. Setor econômico envolvido: incorporação "
            "de empreendimentos imobiliários (CNAE 41.10- 7/00).")


def _pagina_sei(titulo: str, texto: str, processo: str, assinado: str) -> str:
    """Documento publicado no SEI, com a estrutura dos reais: timbre, texto, "Publique-se", assinatura e rodapé."""
    return (
        '<body class="infra-doc">\n<div align="center"><img alt="Timbre" src="" /></div>\n'
        '<p class="Para_Cabe&ccedil;alho"><b>Minist&eacute;rio da Justi&ccedil;a e Seguran&ccedil;a P&uacute;blica - MJSP</b></p>\n'
        '<p class="Para_Cabe&ccedil;alho"><b>Conselho Administrativo de Defesa Econ&ocirc;mica - CADE</b></p>\n'
        '<div><p>SEPN 515, Conjunto D, Lote 4, Bras&iacute;lia/DF, CEP 70770-504<br />\nTelefone: (61) 3221-8438  - www.gov.br/cade<br />'
        '&nbsp;&nbsp;</p></div>\n'
        f'<p class="Texto_Centralizado_Maiusculas"><strong>{titulo}</strong></p>\n'
        f'<p class="Texto_Justificado">{texto}</p><p class="Texto_Justificado">Publique-se.</p>\n'
        '<div unselectable="on" style="user-select:none;"><table><tr><td><p>  Documento assinado eletronicamente por '
        f'<b>Fulana de Tal</b>, <b>Superintendente-Adjunta</b>, em {assinado}, &agrave;s 12:03, conforme hor&aacute;rio oficial de '
        'Bras&iacute;lia.</p></td></tr></table></div>\n'
        f'<table><tr><td><strong>Refer&ecirc;ncia:</strong> Processo n&ordm; {processo}</td><td>SEI n&ordm; 1871144</td></tr></table>'
        '</body>\n</html>')


def _edital(numero: int, dia: str, caso: tuple[str, str], assinado: str = "28/12/2026") -> str:
    processo, campos = caso
    return _pagina_sei(f"Edital n&ordm; {numero}, de {dia}.", "Nos termos do art. 53, &sect; 2&ordm;, da Lei n&ordm; 12.529/2011, "
                       f"d&aacute;-se publicidade ao Ato de Concentra&ccedil;&atilde;o n&ordm;&nbsp;{processo}. {campos}",
                       processo, assinado)


def test_leitura_de_um_edital():
    doc = T.ler_documento(_edital(997, "28 de dezembro de 2026", EDITAL_1))
    assert doc["referencia"] == "08700.012485/2026-46" and doc["dt_assinatura"] == dt.date(2026, 12, 28)
    assert doc["corpo"].startswith("Edital nº 997, de 28 de dezembro de 2026.") and "Publique-se" not in doc["corpo"]
    lido = T.edital(doc, {"id": "2005700", "publicacao": "2026-12-28"})
    assert lido == {
        "processo": "08700.012485/2026-46", "dt_edital": dt.date(2026, 12, 28), "retificacao": False,
        "partes": ["Minerals Technologies Inc.", "Companhia Brasileira de Bentonita Ltda.", "Clariant Brasil Ltda.", "Clariant AG"],
        "operacao_txt": "aquisição de controle", "tipo_operacao": ["aquisicao_controle"],
        "setor_txt": "extração de argila e processos associados (CNAE 0810-0/07)", "cnaes": ["0810-0/07"],
        "fonte": "edital", "id": "2005700", "dt_publicacao": dt.date(2026, 12, 28)}
    # edital de outro assunto (notificação de representados em processo de conduta) não é ato de concentração
    conduta = _pagina_sei("Edital n&ordm; 12, de 5 de janeiro de 2026.", "Edital de notifica&ccedil;&atilde;o dos Representados no "
                          "Processo Administrativo n&ordm; 08700.012485/2026-46.", "08700.012485/2026-46", "05/01/2026")
    assert T.edital(T.ler_documento(conduta), {"id": "1", "publicacao": "2026-01-05"}) is None


def test_edital_pelo_resumo_do_indice():
    linha = {"id": "29370", "publicacao": "2015-02-23", "trecho": "Edital nº 69, de 23 de fevereiro de 2015. Nos termos do art. 53,…",
             "resumo": "Edital de publicidade do Ato de Concentração nº 08700.000763/2015-60. Requererentes: J&F Investimentos S.A., "
                       "Zetta Lighting S.A. e GasOcidente do Mato Grosso Ltda."}
    lido = T.edital_do_indice(linha)
    assert (lido["processo"], lido["dt_edital"], lido["fonte"]) == ("08700.000763/2015-60", dt.date(2015, 2, 23), "indice")
    assert lido["partes"] == ["J&F Investimentos S.A.", "Zetta Lighting S.A.", "GasOcidente do Mato Grosso Ltda."]
    assert T.edital_do_indice({**linha, "resumo": "Edital de notificação dos Representados. Processo Administrativo nº "
                                                  "08700.000763/2015-60."}) is None
    assert T.edital_do_indice({**linha, "resumo": "Edital do Ato de Concentração nº 08700.000763/2015-61."}) is None   # dígito errado
    assert T.edital_do_indice({**linha, "resumo": None}) is None


def test_leitura_de_um_despacho():
    pagina = _pagina_sei("DESPACHO SG N&ordm; 669/2026", "Ato de Concentra&ccedil;&atilde;o n&ordm; 08700.012808/2025-11. Requerentes: "
                         "Unimed Blumenau - Cooperativa de Trabalho M&eacute;dico e Comunidade Evang&eacute;lica de Blumenau. Advogados: "
                         "Fulano de Tal e Beltrana de Tal. Com fulcro no &sect;1&ordm; do art. 50 da Lei 9.784, de 1999, integro as "
                         "raz&otilde;es do Parecer n&ordm; 10/2026 &agrave; presente decis&atilde;o. Nos termos dos arts. 13, XII, e "
                         "57, II, da Lei n&ordm; 12.529, de 2011, decido pela impugna&ccedil;&atilde;o ao Tribunal do Cade com "
                         "recomenda&ccedil;&atilde;o de rejei&ccedil;&atilde;o do presente ato de concentra&ccedil;&atilde;o.",
                         "08700.012808/2025-11", "22/05/2026")
    lido = T.despacho(T.ler_documento(pagina), {"id": "1881686", "publicacao": "2026-05-22"})
    assert lido["processo"] == "08700.012808/2025-11" and lido["dt_decisao"] == dt.date(2026, 5, 22)
    assert lido["decisao"] == "impugnacao_tribunal" and not lido["retificacao"] and not lido["apac"] and not lido["ordinario"]
    # um "Terceiro Interessado:" no cabeçalho não é decisão sobre terceiros
    com_terceiro = _pagina_sei("DESPACHO SG N&ordm; 3/2026", "Ato de Concentra&ccedil;&atilde;o n&ordm; 08700.013390/2025-69. Requerentes: "
                               "Alfa S.A. e Beta Ltda. Terceiro Interessado: Gama S.A. Advogados: Fulano de Tal. Decido pela "
                               "aprova&ccedil;&atilde;o sem restri&ccedil;&otilde;es.", "08700.013390/2025-69", "02/01/2026")
    lido = T.despacho(T.ler_documento(com_terceiro), {"id": "1803605", "publicacao": "2026-01-02"})
    assert lido["categorias"] == ["aprovacao_sem_restricoes"] and lido["decisao"] == "aprovacao_sem_restricoes"
    assert T.despacho(T.ler_documento(_pagina_sei("DESPACHO SG", "Processo Administrativo n&ordm; 08700.013390/2025-69. Arquive-se.",
                                                  "08700.013390/2025-69", "02/01/2026")), {"id": "2", "publicacao": "2026-01-02"}) is None


def _retificacao(onde_se_le: str, leia_se: str) -> dict:
    pagina = _pagina_sei("DESPACHO SG Nº 598/2025", "Ato de Concentração nº 08700.003903/2025-23 No Despacho SG nº 593/2025, de 23 de "
                         "abril de 2025 (SEI nº 1550395), publicado no DOU em 24 de abril de 2025, Edição nº 77, Seção 1, página 212, "
                         f'onde se lê: "{onde_se_le}", leia-se: "{leia_se}".', "08700.003903/2025-23", "25/04/2025")
    return T.despacho(T.ler_documento(pagina), {"id": "1660468", "publicacao": "2025-04-25"})


def test_despacho_de_retificacao():
    # vale o que vem depois de "leia-se", seja qual for a decisão que estava antes
    lido = _retificacao("Decido pela aprovação sem restrições", "Decido pelo não conhecimento da operação")
    assert (lido["decisao"], lido["categorias"], lido["retificacao"]) == ("nao_conhecimento", ["nao_conhecimento"], True)
    assert lido["processo"] == "08700.003903/2025-23" and lido["dt_decisao"] == dt.date(2025, 4, 25)
    lido = _retificacao("Decido pelo não conhecimento da operação", "Decido pela aprovação sem restrições")
    assert (lido["decisao"], lido["categorias"]) == ("aprovacao_sem_restricoes", ["aprovacao_sem_restricoes"])
    # a que só corrige os nomes não decide nada
    lido = _retificacao("Requerentes: Alfa S.A. e Beta Ltda.", "Requerentes: Alfa S.A., Beta Ltda. e Gama S.A.")
    assert lido["decisao"] is None and lido["retificacao"]


def test_arquivamento_de_denuncia_sobre_acc_nao_decide_o_caso():
    # despacho de outro processo (a denúncia), que cita o ato de concentração julgado anos antes
    pagina = _pagina_sei("DESPACHO SG Nº 1422/2025", "Processo nº 08700.004586/2025-62 Tipo de Processo: Finalístico: Denúncia em "
                         "âmbito de acordo Ref.: Ato de Concentração nº 08700.004426/2020-17 e Inquérito Administrativo nº "
                         "08700.004318/2018-11. Compromissárias: Bus Serviços de Agendamento S.A. e J3 Participações Ltda. Advogados "
                         "das Compromissárias: Fulano de Tal e outra. Acolho a Nota Técnica nº 21/2025 e, com fulcro no art. 52 da Lei "
                         "12.529/11, estabeleço como providência o arquivamento das denúncias de possível descumprimento pelas "
                         "Compromissárias do Acordo em Controle de Concentrações (ACC) referente ao Ato de Concentração nº "
                         "08700.004426/2020-17, por inexistência de indícios suficientes.", "08700.004586/2025-62", "22/10/2025")
    lido = T.despacho(T.ler_documento(pagina), {"id": "1758659", "publicacao": "2025-10-24"})
    assert lido["processo"] == "08700.004426/2020-17"
    assert lido["decisao"] is None and set(lido["categorias"]) == {"monitoramento_acc", "arquivamento"}


# --------------------------------------------------------------------------- montagem do caso (CSV + edital + despachos)

LINHA_CSV = {
    "Protocolo": "08700.009680/2026-99", "Data da notificacao": "01/10/2026", "Rito": "Sumário",
    "Razao Social": "Direcional Engenharia S.A.", "Nome Fantasia": "Direcional", "Grupo Economico": "Grupo Direcional",
    "Nacionalidade": "Brasileira", "Natureza da Operacao": "Não informado", "Abrangencia da operacao": "Nacional",
    "Resumo da Operacao": "A operação ? aquisição, pela Direcional Engenharia S.A.,\r\nde participação na Un1ca S.A. (?Un1ca?).",
    "Tipo de julgamento": "SG", "Data da Decisao SG": "20/10/2026", "Teor da Decisao Geral": "Aprovação sem restrições",
    "Data do Transito em julgado": "05/11/2026"}
URL = "https://sei.cade.gov.br/sei/publicacoes/controlador_publicacoes.php?acao=publicacao_visualizar&id_documento={}&id_orgao_publicacao=0"
COBERTURA = dt.date(2025, 1, 1)          # início do índice de despachos


def _do_csv(partes: dict, cnaes: dict | None = None, **outros) -> dict:
    """Caso como a carga o lê do CSV: a linha, mais partes (nome → fantasia, grupo, nacionalidade) e CNAEs."""
    return cade._caso_csv(LINHA_CSV | outros) | {"partes": partes, "cnaes": cnaes or {}}


def _edital_lido(id_: str, publicacao: str, pagina: str) -> dict:
    return T.edital(T.ler_documento(pagina), {"id": id_, "publicacao": publicacao})


def _montado(processo, csv_, editais, despachos, descricoes=None) -> tuple[dict, list[tuple]]:
    caso, partes = cade._caso(processo, csv_, editais, despachos, descricoes or {}, COBERTURA)
    return dict(zip(cade.CASO, caso, strict=True)), partes


def test_caso_lido_do_csv():
    assert cade._COLUNAS <= LINHA_CSV.keys()
    assert cade._caso_csv(LINHA_CSV) == {
        "dt_notificacao": dt.date(2026, 10, 1), "rito": "Sumário", "natureza": None, "abrangencia": "Nacional",
        "resumo": "A operação – aquisição, pela Direcional Engenharia S.A., de participação na Un1ca S.A. (“Un1ca”).",
        "decisao": "aprovacao_sem_restricoes", "dt_decisao": dt.date(2026, 10, 20), "decidido_por": "SG",
        "partes": {}, "cnaes": {}, "mercados": []}
    # o CSV não traz a data do julgamento pelo Tribunal: vale a do trânsito em julgado
    tribunal = cade._caso_csv(LINHA_CSV | {"Tipo de julgamento": "Tribunal", "Data do Transito em julgado": "15/12/2026",
                                           "Teor da Decisao Geral": "Aprovação condicionada à celebração e ao cumprimento de ACC"})
    assert (tribunal["decisao"], tribunal["dt_decisao"], tribunal["decidido_por"]) == (
        "aprovacao_com_restricoes", dt.date(2026, 12, 15), "Tribunal")
    # decisão da SG sem a data: sobra a do trânsito em julgado
    assert cade._caso_csv(LINHA_CSV | {"Data da Decisao SG": "-"})["dt_decisao"] == dt.date(2026, 11, 5)


def test_descricoes_de_cnae():
    casos = {"a": {"cnaes": {"3511-5/01": "Geração de energia elétrica", "4110-7/00": None}},
             "b": {"cnaes": {"3511-5/02": "Geração de energia elétrica", "4711-3/01": "Hipermercados", "4711-3/02": "Supermercados"}}}
    # a classe herda a descrição quando todas as subclasses conhecidas dizem a mesma coisa
    assert cade._descricoes(casos) == {"3511-5/01": "Geração de energia elétrica", "3511-5/02": "Geração de energia elétrica",
                                       "3511-5": "Geração de energia elétrica", "4711-3/01": "Hipermercados",
                                       "4711-3/02": "Supermercados"}


def test_caso_do_csv_completado_pelo_edital():
    csv_ = _do_csv({"Direcional Engenharia S.A.": ("Direcional", "Grupo Direcional", "Brasileira"), "Un1ca S.A.": (None, None, None)},
                   {"4110-7/00": "Incorporação de empreendimentos imobiliários"})
    edital = _edital_lido("1959937", "2026-10-08", _edital(765, "08 de outubro de 2026", EDITAL_3, "08/10/2026"))
    caso, partes = _montado("08700.009680/2026-99", csv_, [edital], [])
    assert caso == {
        "processo": "08700.009680/2026-99", "dt_notificacao": dt.date(2026, 10, 1), "dt_edital": dt.date(2026, 10, 8),
        "dt_publicacao": dt.date(2026, 10, 8), "rito": "Sumário",
        "tipo_operacao": ["aquisicao_participacao"],                # "Não informado" no CSV: vale o que diz o edital
        "operacao_txt": "aquisição de participação societária",
        "setor_txt": "incorporação de empreendimentos imobiliários (CNAE 41.10- 7/00)",
        "cnaes": ["4110-7/00"], "cnae_desc": "Incorporação de empreendimentos imobiliários", "mercados": [],
        "resumo": "A operação – aquisição, pela Direcional Engenharia S.A., de participação na Un1ca S.A. (“Un1ca”).",
        "abrangencia": "Nacional", "decisao": "aprovacao_sem_restricoes", "dt_decisao": dt.date(2026, 10, 20), "decidido_por": "SG",
        "situacao": "transitado", "url_edital": URL.format("1959937"), "url_despacho": None, "fonte_partes": "csv+edital"}
    # papéis pelo resumo do CSV; a terceira requerente só o edital lista
    assert partes == [
        ("08700.009680/2026-99", 1, "Direcional Engenharia S.A.", "Grupo Direcional", "Brasileira", "adquirente", "resumo_csv"),
        ("08700.009680/2026-99", 2, "Un1ca S.A.", None, None, "alvo", "resumo_csv"),
        ("08700.009680/2026-99", 3, "Un1ca CE Salinas Construções SPE Ltda.", None, None, None, None)]
    # sem edital, fica só o que o CSV tem
    caso, partes = _montado("08700.009680/2026-99", csv_, [], [])
    assert (caso["tipo_operacao"], caso["operacao_txt"], caso["dt_edital"], caso["url_edital"], caso["fonte_partes"]) == (
        [], None, None, None, "csv")
    assert len(partes) == 2


def test_caso_so_de_publicacoes_do_sei():
    processo = "08700.012485/2026-46"
    edital = _edital_lido("2005700", "2026-12-28", _edital(997, "28 de dezembro de 2026", EDITAL_1))
    # publicado e ainda sem despacho: em análise; numa aquisição, a primeira parte do edital é a adquirente
    caso, partes = _montado(processo, None, [edital], [], {"0810-0/07": "Extração de argila e beneficiamento associado"})
    assert (caso["decisao"], caso["dt_decisao"], caso["decidido_por"], caso["situacao"]) == ("em_analise", None, None, "em_analise")
    assert (caso["dt_notificacao"], caso["dt_edital"], caso["rito"], caso["resumo"]) == (None, dt.date(2026, 12, 28), None, None)
    assert (caso["tipo_operacao"], caso["cnaes"], caso["fonte_partes"]) == (["aquisicao_controle"], ["0810-0/07"], "edital")
    assert caso["cnae_desc"] == "Extração de argila e beneficiamento associado"         # descrição aprendida de outros casos do CSV
    assert [(nome, papel, base) for _, _, nome, _, _, papel, base in partes] == [
        ("Minerals Technologies Inc.", "adquirente", "ordem_edital"), ("Companhia Brasileira de Bentonita Ltda.", None, None),
        ("Clariant Brasil Ltda.", None, None), ("Clariant AG", None, None)]

    def despacho(id_: str, dia: str, teor: str) -> dict:
        pagina = _pagina_sei(f"DESPACHO SG N&ordm; {id_}/2027", f"Ato de Concentra&ccedil;&atilde;o n&ordm; {processo}. Requerentes: "
                             f"Minerals Technologies Inc. e Clariant AG. Advogados: Fulano de Tal. {teor}", processo, dia)
        return T.despacho(T.ler_documento(pagina), {"id": id_, "publicacao": f"{dia[6:]}-{dia[3:5]}-{dia[:2]}"})

    # declarado complexo: segue em análise, agora no rito ordinário
    complexo = despacho("11", "20/01/2027", "Decido declarar o Ato de Concentra&ccedil;&atilde;o complexo e determinar a "
                        "realiza&ccedil;&atilde;o de dilig&ecirc;ncias.")
    caso, _ = _montado(processo, None, [edital], [complexo])
    assert (caso["decisao"], caso["situacao"], caso["rito"], caso["url_despacho"]) == ("em_analise", "em_analise", "Ordinário", None)
    # decidido pela SG, sem trânsito em julgado ainda
    aprovado = despacho("12", "15/03/2027", "Decido pela aprova&ccedil;&atilde;o sem restri&ccedil;&otilde;es.")
    caso, _ = _montado(processo, None, [edital], [complexo, aprovado])
    assert (caso["decisao"], caso["dt_decisao"], caso["decidido_por"], caso["situacao"]) == (
        "aprovacao_sem_restricoes", dt.date(2027, 3, 15), "SG", "decidido_sg")
    assert caso["url_despacho"] == URL.format("12") and caso["rito"] == "Ordinário"
    # impugnado ao Tribunal: a decisão final ainda não veio
    impugnado = despacho("13", "15/03/2027", "Decido pela impugna&ccedil;&atilde;o ao Tribunal do Cade com recomenda&ccedil;&atilde;o "
                         "de rejei&ccedil;&atilde;o do presente ato de concentra&ccedil;&atilde;o.")
    caso, _ = _montado(processo, None, [edital], [complexo, impugnado])
    assert (caso["decisao"], caso["decidido_por"], caso["situacao"]) == ("impugnacao_tribunal", "SG", "em_analise")


def test_caso_antigo_so_com_o_resumo_do_indice():
    edital = T.edital_do_indice({"id": "29370", "publicacao": "2015-02-23", "trecho": "Edital nº 69, de 23 de fevereiro de 2015.",
                                 "resumo": "Edital de publicidade do Ato de Concentração nº 08700.000763/2015-60. Requerentes: J&F "
                                           "Investimentos S.A. e Zetta Lighting S.A."})
    caso, partes = _montado("08700.000763/2015-60", None, [edital], [])
    # anterior ao índice de despachos: a decisão existe, só não está nas fontes — não é "em análise"
    assert (caso["decisao"], caso["dt_decisao"], caso["situacao"]) == (None, None, None)
    assert (caso["dt_edital"], caso["tipo_operacao"], caso["setor_txt"], caso["fonte_partes"]) == (dt.date(2015, 2, 23), [], None, "indice")
    assert caso["url_edital"] == URL.format("29370")
    assert [(nome, papel) for _, _, nome, _, _, papel, _ in partes] == [("J&F Investimentos S.A.", None), ("Zetta Lighting S.A.", None)]


def test_edital_republicado():
    original = {"partes": ["Alfa S.A.", "Beta Ltda."], "retificacao": False, "id": "1"}
    retificacao = {"partes": ["Alfa S.A.", "Beta Ltda.", "Gama S.A."], "retificacao": True, "id": "2"}
    sem_partes = {"partes": [], "retificacao": False, "id": "3"}
    assert cade._edital_base([original, retificacao]) is original       # a retificação corrige um detalhe; o conteúdo é do original
    assert cade._edital_base([sem_partes, retificacao]) is retificacao  # ...a não ser que só ela liste as partes
    assert cade._edital_base([original, sem_partes]) is original
    assert cade._edital_base([sem_partes]) is sem_partes and cade._edital_base([]) is None
