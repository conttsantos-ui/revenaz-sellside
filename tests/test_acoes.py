"""Quantidade de ações: a regra que escolhe entre o formulário de referência e a composição do capital do balanço.

Os casos são reais (dados públicos da CVM em dezembro de 2026) e foram escolhidos porque cada um quebra uma regra
ingênua diferente.
"""
from datetime import date as D

import pytest

from pipeline.acoes import (Count, Eps, count_on, count_reflects, describe_stale, event_start, mark_window, marked_basis, pick_fre,
                            price_basis, resolve, split_factor)

HOJE = D(2026, 12, 29)
JAN = D(2026, 1, 1)


def test_fontes_iguais():
    r = resolve(Count(56_058_315, 0, 56_058_315, dt=D(2026, 12, 4)), Count(56_058_315, 0, 56_058_315, 0, D(2026, 9, 30)))
    assert (r.estado, r.fonte, r.total, r.tes) == ("ok", "FRE", 56_058_315, 0)


def test_balanco_em_milhares_arredonda():
    # Minasmáquinas: 36.724 ações; o balanço informa 37 (mil).
    r = resolve(Count(19_997, 16_727, 36_724, dt=D(2025, 4, 22)), Count(20, 17, 37, 0, D(2026, 9, 30)))
    assert (r.estado, r.total) == ("ok", 36_724)


def test_balanco_liquido_de_tesouraria():
    # Vale: o balanço informa 4.255.762 mil ações e 183.396 mil em tesouraria; o FRE, 4.439.159.764.
    r = resolve(Count(4_439_159_752, 12, 4_439_159_764, dt=D(2026, 4, 30)), Count(4_255_762, 0, 4_255_762, 183_396, D(2026, 9, 30)),
                Eps(5.45298, None, 23_236_000, JAN))
    assert (r.estado, r.fonte, r.total, r.tes) == ("liquido", "FRE", 4_439_159_764, 183_396_000)


def test_tesouraria_cancelada():
    # Mater Dei: o FRE traz exatamente o total do balanço menos a tesouraria.
    r = resolve(Count(330_115_825, 0, 330_115_825, dt=D(2021, 10, 29)), Count(333_548_825, 0, 333_548_825, 3_433_000, D(2026, 9, 30)))
    assert (r.estado, r.total, r.tes) == ("cancelada", 330_115_825, 0)


def test_cancelamento_depois_do_balanco_sai_da_tesouraria():
    # PRIO: 872,5 mi no balanço de setembro, com 80,4 mi em tesouraria; em dezembro o FRE registra 790,0 mi.
    r = resolve(Count(789_970_701, 0, 789_970_701, dt=D(2026, 12, 23)), Count(872_495_263, 0, 872_495_263, 80_384_057, D(2026, 9, 30)),
                Eps(8.7250950424, None, 7_006_801, JAN))
    assert (r.estado, r.fonte, r.total, r.tes) == ("fre_posterior", "FRE", 789_970_701, 0)
    assert r.alt_total == 872_495_263


def test_aumento_de_capital_depois_do_balanco_mantem_a_tesouraria():
    # HBR Realty: de 103,2 mi para 200,6 mi em outubro; não é desdobramento (a razão não é inteira).
    r = resolve(Count(200_621_625, 0, 200_621_625, dt=D(2026, 10, 29)), Count(103_188_981, 0, 103_188_981, 202_885, D(2026, 9, 30)))
    assert (r.estado, r.total, r.tes, r.fator) == ("fre_posterior", 200_621_625, 202_885, None)


def test_fre_parado_e_lucro_por_acao_confirma_o_balanco():
    # Marcopolo: bonificação de 10% que o FRE não registrou; o lucro por ação bate com o balanço.
    hist = [(D(2025, 12, 31), 1_249_898_603), (D(2025, 9, 30), 1_136_271_458), (D(2024, 3, 31), 1_136_271_458)]
    r = resolve(Count(409_950_893, 726_320_565, 1_136_271_458, dt=D(2024, 2, 22)),
                Count(450_945_982, 798_952_621, 1_249_898_603, 11_186_358, D(2026, 9, 30)),
                Eps(0.58449, 0.58449, 725_491, JAN), hist)
    assert (r.estado, r.fonte, r.total) == ("dem_posterior", "DEM", 1_249_898_603)


def test_capital_aprovado_que_o_balanco_ainda_nao_mostra():
    # Bradesco: aumento aprovado em julho; o balanço de setembro (e os anteriores) seguem com a contagem antiga.
    hist = [(D(2026, 6, 30), 10_592_012_028), (D(2026, 3, 31), 10_592_012_028), (D(2025, 12, 31), 10_592_012_028)]
    r = resolve(Count(5_606_747_177, 5_590_117_604, 11_196_864_781, dt=D(2026, 7, 29)),
                Count(5_303_870_781, 5_288_141_247, 10_592_012_028, 21_300_000, D(2026, 9, 30)),
                Eps(1.77, 1.95, 19_647_948, JAN), hist)
    assert (r.estado, r.fonte, r.total, r.tes) == ("fre_pendente", "FRE", 11_196_864_781, 21_300_000)


def test_cancelamento_registrado_no_fre_que_o_balanco_nao_acompanhou():
    # Positivo: o balanço repete 141,8 mi há anos; o FRE registra 139,8 mi desde dezembro de 2025.
    hist = [(D(2026, 6, 30), 141_800), (D(2025, 12, 31), 141_800), (D(2025, 9, 30), 141_800)]
    r = resolve(Count(139_800_000, 0, 139_800_000, dt=D(2025, 12, 30)), Count(141_800, 0, 141_800, 3_329, D(2026, 9, 30)), None, hist)
    assert (r.estado, r.total, r.tes) == ("fre_pendente", 139_800_000, 1_329_000)


def test_linha_do_fre_ja_superada_pelo_balanco():
    # Trisul: o FRE (abril) traz a contagem de março; em junho a tesouraria foi cancelada e o balanço mudou.
    hist = [(D(2026, 6, 30), 233_517), (D(2026, 3, 31), 242_618), (D(2025, 12, 31), 242_618)]
    r = resolve(Count(242_617_538, 0, 242_617_538, dt=D(2026, 4, 16)), Count(233_517, 0, 233_517, 0, D(2026, 9, 30)),
                Eps(0.51372, None, 119_962, JAN), hist)
    assert (r.estado, r.fonte, r.total) == ("dem_posterior", "DEM", 233_517_000)


def test_lucro_por_acao_exato_decide_quando_o_balanco_mudou_na_data_do_fre():
    # Cyrela: o balanço mudou ao atravessar a data de aprovação do FRE, e o lucro por ação bate com ele ao centavo.
    hist = [(D(2026, 6, 30), 453_446), (D(2026, 3, 31), 456_800), (D(2025, 12, 31), 384_000)]
    r = resolve(Count(356_672_839, 64_761_650, 421_434_489, dt=D(2026, 6, 5)), Count(384_000, 69_446, 453_446, 24_282, D(2026, 9, 30)),
                Eps(2.86558, None, 1_229_804, JAN), hist)
    assert (r.estado, r.fonte, r.total, r.tes) == ("dem_posterior", "DEM", 453_446_000, 24_282_000)


def test_balanco_digitado_errado_perde_para_o_lucro_por_acao():
    # IMC: o balanço traz 28,7 bilhões de ordinárias e preferenciais que não existem.
    hist = [(D(2026, 6, 30), 286_676_540)]
    r = resolve(Count(286_676_540, 0, 286_676_540, dt=D(2025, 4, 17)),
                Count(28_667_654_000, 2_866_765_400, 31_534_419_400, 0, D(2026, 9, 30)), Eps(-0.32053, None, -91_888, JAN), hist)
    assert (r.estado, r.fonte, r.total) == ("dem_incoerente", "FRE", 286_676_540)


def test_digito_a_mais_no_balanco_nao_vira_desdobramento():
    # CR2: o balanço alterna entre 2.422.153 e 24.221.530; sem lucro por ação que confirme, vale o FRE.
    hist = [(D(2026, 6, 30), 24_221_530), (D(2025, 12, 31), 2_422_153), (D(2025, 9, 30), 24_221_530), (D(2025, 6, 30), 2_422_153)]
    r = resolve(Count(2_422_153, 0, 2_422_153, dt=D(2022, 4, 29)), Count(24_221_530, 0, 24_221_530, 0, D(2026, 9, 30)), Eps(None, None, -1_667, JAN), hist)
    assert (r.estado, r.fonte, r.total, r.fator) == ("divergente", "FRE", 2_422_153, None)


def test_diferenca_grande_sem_arbitro_fica_com_o_fre():
    # EMAE: o último balanço soma o total na coluna das preferenciais.
    hist = [(D(2026, 6, 30), 36_924), (D(2025, 3, 31), 36_947)]
    r = resolve(Count(14_705_350, 22_241_700, 36_947_050, dt=D(1999, 4, 26)), Count(14_705, 36_924, 51_629, 22, D(2026, 9, 30)), None, hist)
    assert (r.estado, r.fonte, r.total) == ("divergente", "FRE", 36_947_050)


def test_diferenca_pequena_com_fre_antigo_fica_com_o_balanco():
    # C&A: FRE de 2019; o balanço traz 2% a mais (planos de ações).
    r = resolve(Count(301_938_481, 0, 301_938_481, dt=D(2019, 10, 24)), Count(308_245_068, 0, 308_245_068, 12_181_945, D(2026, 9, 30)),
                Eps(1.1637, None, 349_849, JAN), [(D(2026, 6, 30), 308_245_068), (D(2023, 6, 30), 308_245_068)])
    assert (r.estado, r.fonte, r.total) == ("divergente", "DEM", 308_245_068)


def test_grupamento_aprovado_e_ainda_fora_do_balanco():
    # Tecnisa: 10 para 1 aprovado em 30/09/2026; o balanço da mesma data ainda traz 73.619 mil.
    r = resolve(Count(7_361_923, 0, 7_361_923, dt=D(2026, 9, 30)), Count(73_619, 0, 73_619, 0, D(2026, 9, 30)), Eps(-0.66416, None, -48_318, JAN))
    assert (r.estado, r.fonte, r.total, r.t0) == ("evento", "FRE", 7_361_923, D(2026, 9, 30))
    assert r.fator == pytest.approx(10, rel=1e-4)


def test_desdobramento_leva_a_tesouraria_junto():
    # Ambipar: 1 para 10 em agosto de 2025; último balanço entregue é o de junho.
    r = resolve(Count(1_670_418_690, 0, 1_670_418_690, dt=D(2025, 8, 4)), Count(167_041_869, 0, 167_041_869, 357_398, D(2025, 6, 30)))
    assert (r.estado, r.total) == ("evento", 1_670_418_690)
    assert r.fator == pytest.approx(0.1) and r.tes == pytest.approx(3_573_980)


def test_grupamento_com_fre_parado_precisa_do_lucro_por_acao():
    # Coteminas: FRE de 2015 com 30,6 mi; balanço com 6,1 mi (5 para 1), confirmado pelo lucro por ação.
    r = resolve(Count(13_912_800, 16_723_657, 30_636_457, dt=D(2015, 9, 4)), Count(2_782_560, 3_344_731, 6_127_291, 0, D(2024, 12, 31)),
                Eps(-68.7921, None, -421_509, D(2024, 1, 1)))
    assert (r.estado, r.fonte, r.total) == ("evento", "DEM", 6_127_291)
    assert r.fator == pytest.approx(5, rel=1e-4)


def test_grupamento_com_emissao_no_meio():
    # Sequoia: de 6,37 bilhões para 42,8 milhões (a razão não é inteira, mas a contagem caiu a menos de 1%).
    r = resolve(Count(42_840_688, 0, 42_840_688, dt=D(2026, 11, 10)), Count(6_370_488_672, 0, 6_370_488_672, 0, D(2026, 9, 30)))
    assert r.estado == "evento" and r.fator == pytest.approx(148.7, rel=1e-3)


def test_sem_formulario_ou_sem_balanco():
    assert resolve(None, Count(1, 0, 1, 0, D(2026, 9, 30))) is None
    r = resolve(Count(10, 0, 10, dt=D(2026, 1, 1)), None)
    assert (r.estado, r.tes) == ("so_fre", None)


def test_linha_do_fre_que_vale():
    linhas = [("Capital Integralizado", D(2015, 10, 21), 50_000_000, 0, 50_000_000),
              ("Capital Emitido", D(2024, 5, 29), 10_000_000, 0, 10_000_000),
              ("Capital Autorizado", D(2025, 1, 1), 99, 0, 99)]
    assert pick_fre(linhas, HOJE).total == 10_000_000           # a aprovação mais recente; autorizado não conta
    # Mesma data, totais diferentes: fica a que bate com o balanço (Recrusul); sem balanço, o capital emitido.
    mesma = [("Capital Integralizado", D(2026, 10, 2), 0, 0, 28_946_021), ("Capital Emitido", D(2026, 10, 2), 0, 0, 31_822_294)]
    assert pick_fre(mesma, HOJE, 31_822).total == 31_822_294
    assert pick_fre(mesma, HOJE, 28_946).total == 28_946_021
    assert pick_fre(mesma, HOJE).total == 31_822_294
    # Data no futuro é erro de digitação: perde para qualquer data válida.
    futuro = [("Capital Subscrito", D(2926, 9, 30), 0, 0, 1), ("Capital Integralizado", D(2026, 9, 30), 0, 0, 57_019_156)]
    assert pick_fre(futuro, HOJE).total == 57_019_156
    assert pick_fre([("Capital Autorizado", None, 0, 0, 5)], HOJE) is None


def test_fator_inteiro():
    assert split_factor(73_619_000, 7_361_923) == 10
    assert split_factor(167_041_869, 1_670_418_690) == pytest.approx(0.1)
    assert split_factor(1_286_324_129, 322_820_608) is None      # 3,98: aumento de capital, não desdobramento
    assert split_factor(31_534_419_400, 286_676_540) is None     # 110: dígitos a mais
    assert split_factor(100, 100) is None


def test_base_da_cotacao_depois_de_um_evento():
    # Enjoei: 0,71 em setembro, 6,26 em outubro (grupamento de 10 para 1 aprovado em 08/09).
    enjoei = [(D(2026, 7, 31), 0.70), (D(2026, 8, 31), 0.78), (D(2026, 9, 30), 0.71), (D(2026, 10, 31), 6.26), (D(2026, 11, 30), 6.60)]
    assert price_basis(enjoei, D(2026, 9, 8), 10) == "depois"
    # Tecnisa: a última cotação é da própria data de aprovação: ainda é a de antes.
    tecnisa = [(D(2026, 7, 31), 0.77), (D(2026, 8, 31), 0.63), (D(2026, 9, 30), 0.63)]
    assert price_basis(tecnisa, D(2026, 9, 30), 10) == "antes"
    # Cotação posterior à aprovação, mas ainda sem o salto: o grupamento não chegou à bolsa.
    assert price_basis(tecnisa + [(D(2026, 10, 31), 0.60)], D(2026, 9, 30), 10) == "antes"
    # Desdobramento de 1 para 10 seguido de queda forte: o passo do mês do evento decide, não a variação total.
    ambipar = [(D(2025, 6, 30), 164.0), (D(2025, 7, 31), 130.86), (D(2025, 8, 31), 13.35), (D(2025, 10, 31), 0.35), (D(2026, 11, 30), 0.11)]
    assert price_basis(ambipar, D(2025, 8, 4), 0.1) == "depois"
    # Evento mais antigo que os dados, ou variação que não é de grupamento: nada a ajustar.
    assert price_basis(tecnisa, None, 10) == "depois"
    assert price_basis(tecnisa, D(2026, 9, 30), 1.1) == "depois"
    # Sem salto visível muito tempo depois da aprovação: presume-se a base nova.
    assert price_basis([(D(2025, 1, 31), 1.0), (D(2026, 11, 30), 1.1)], D(2025, 2, 1), 10) == "depois"


def test_quando_o_balanco_passou_a_mostrar_a_contagem_nova():
    hist = [(D(2024, 12, 31), 6_127_291), (D(2024, 9, 30), 30_636_457), (D(2024, 6, 30), 30_636_457)]
    assert event_start(hist, 6_127_291) == D(2024, 9, 30)
    assert event_start(hist[:1], 6_127_291) is None


# --------------------------------------------------------------------------- lucro por ação × ações = lucro

from pipeline.acoes import EpsCheck, describe, eps_check, eps_margin, event_name  # noqa: E402


def test_margem_de_arredondamento_do_lucro_por_acao():
    assert eps_margin(Eps(0.46, None, 1.0, None)) == pytest.approx(0.005 / 0.46)
    assert eps_margin(Eps(2.86558, None, 1.0, None)) == pytest.approx(0.000005 / 2.86558)
    assert eps_margin(Eps(-0.05, 0.0019, 1.0, None)) == pytest.approx(0.005 / 0.05)      # vale a pior das classes
    assert eps_margin(Eps(None, None, 1.0, None)) is None


def test_lucro_por_acao_confere_quando_um_dos_periodos_fecha():
    # Romi: o acumulado veio com lucro por ação que não fecha (0,18), o trimestre fecha (0,46 × 93,2 mi = 42,9 mi).
    c = Count(93_170_747, 0, 93_170_747)
    k = eps_check(c, 0, [Eps(0.18, None, 58_908.0, D(2026, 1, 1)), Eps(0.46, None, 42_677.0, D(2026, 7, 1))], "ok", [])
    assert k.motivo == "confere" and k.erro < 0.011
    # Azevedo & Travassos: só a linha das ordinárias vem preenchida e vale para as duas classes.
    c = Count(37_899_482, 73_325_735, 111_225_217)
    assert eps_check(c, 0, [Eps(-2.79, None, -310_312.0, D(2026, 7, 1))], "ok", []).motivo == "confere"


def test_quantidade_que_mudou_no_periodo_explica_o_lucro_por_acao():
    # OceanPact: 200 mi de ações até setembro, 474,5 mi depois da incorporação; a média do período é 213,7 mi.
    c = Count(474_511_000, 0, 474_511_000)
    hist = [(D(2026, 9, 30), 474_511_000), (D(2026, 6, 30), 199_959_554), (D(2025, 12, 31), 199_959_554)]
    k = eps_check(c, 790_312, [Eps(0.5477, None, 117_048.0, D(2026, 1, 1))], "ok", hist)
    assert k.motivo == "media" and k.de == 199_959_554 and k.media == pytest.approx(213.7e6, rel=0.01)
    # Sem mudança no histórico não há média que explique.
    k = eps_check(c, 790_312, [Eps(0.5477, None, 117_048.0, D(2026, 1, 1))], "ok", [(D(2025, 12, 31), 474_511_000)])
    assert k.motivo == "fontes" and k.media == pytest.approx(213.7e6, rel=0.01)


def test_fator_inteiro_entre_lucro_por_acao_e_quantidade_pede_conferencia():
    # Lucro por ação de quem tem dez vezes menos ações: cara de grupamento ainda não refletido na contagem.
    c = Count(10_171_150, 0, 10_171_150)
    k = eps_check(c, 0, [Eps(-48.1352, None, -48_959.0, D(2026, 1, 1))], "divergente", [])
    assert k.motivo == "fator" and k.media == pytest.approx(1_017_115, rel=1e-3)
    # Recrusul: cada classe divide o prejuízo inteiro pela sua quantidade; não há quantidade implícita a comparar.
    c = Count(10_663_876, 21_158_418, 31_822_294)
    k = eps_check(c, 0, [Eps(-2.31377, -1.16618, -24_674.0, D(2026, 1, 1))], "ok", [])
    assert k.motivo == "fontes"
    # Lucro por ação muito arredondado não sustenta a leitura de fator inteiro.
    k = eps_check(Count(100e6, 0, 100e6), 0, [Eps(0.2, None, 10_000.0, D(2026, 1, 1))], "divergente", [])
    assert k.motivo == "nao_confere"


def test_mudanca_depois_do_balanco_e_falta_de_dados():
    c = Count(73_619_230, 0, 73_619_230)
    assert eps_check(c, 0, [Eps(-0.05, None, -40_000.0, D(2026, 1, 1))], "evento", []).motivo == "depois"
    assert eps_check(c, 0, [], "ok", []) is None
    assert eps_check(c, 0, [Eps(1.0, None, None, D(2026, 1, 1))], "ok", []) is None     # lucro dos controladores não informado
    assert isinstance(eps_check(c, 0, [Eps(1.0, None, 73_619.23, None)], "ok", []), EpsCheck)


def test_frase_de_cada_estado_da_contagem():
    nivel, texto = describe("ok", "FRE", 1_000_000, 0, D(2026, 9, 30), None, None, None, None)
    assert nivel == "ok" and "1.000.000" in texto
    nivel, texto = describe("divergente", "DEM", 308_245_068, 0, D(2026, 9, 30), 301_938_481, D(2026, 3, 1), None, None)
    assert nivel == "atencao" and "301.938.481" in texto and "do balanço" in texto
    nivel, texto = describe("evento", "FRE", 7_361_923, 0, D(2026, 10, 15), 73_619_230, D(2026, 9, 30), 10.0, D(2026, 10, 15))
    assert nivel == "nota" and "grupamento de 10 para 1" in texto and "15/10/2026" in texto
    assert event_name(0.25) == "desdobramento de 1 para 4"
    assert event_name(148.7) == "redução de 148,7 vezes na quantidade de ações"
    for estado in ("liquido", "cancelada", "fre_posterior", "fre_pendente", "dem_posterior", "dem_incoerente", "so_fre"):
        nivel, texto = describe(estado, "FRE", 5_000_000, 100_000, D(2026, 9, 30), 4_900_000, D(2026, 6, 30), None, None)
        assert nivel in ("ok", "nota") and texto.endswith(".") and "5.000.000" in texto


def test_base_da_cotacao_pela_marca_da_bolsa():
    # Sequoia: a B3 marcou o grupamento em 03/11/2026, mas o formulário de referência traz a aprovação de 10/11 (a de
    # uma alteração posterior). Procurar o salto só depois de 10/11 dava a cotação de dezembro por anterior ao evento
    # e multiplicava R$ 5,00 por 6,4 bilhões de ações: R$ 31,9 bilhões em vez de R$ 214 milhões.
    diaria = [(D(2026, 10, 30), 0.04), (D(2026, 11, 3), 4.09), (D(2026, 11, 10), 12.30), (D(2026, 12, 29), 5.00)]
    assert price_basis(diaria, D(2026, 11, 10), 148.7) == "antes"            # a regra antiga, sozinha, errava
    marca = [(D(2026, 11, 3), "G", 102.25)]
    desde = mark_window("FRE", D(2026, 11, 10), D(2026, 9, 30))
    assert desde == D(2026, 7, 2)
    assert marked_basis(marca, 148.7, desde, D(2026, 12, 29)) == "depois"
    # cotação de antes do pregão marcado (carteira de fundos de outubro): ainda é a base antiga
    assert marked_basis(marca, 148.7, desde, D(2026, 10, 30)) == "antes"
    # a marca precisa ser do sentido da mudança: bonificação não explica uma contagem que caiu
    assert marked_basis([(D(2026, 11, 3), "B", 0.5)], 148.7, desde, D(2026, 12, 29)) is None
    # evento antigo, fora da janela, ou variação que não é de grupamento: quem decide é a série de preços
    assert marked_basis([(D(2026, 3, 2), "G", 10.0)], 148.7, desde, D(2026, 12, 29)) is None
    assert marked_basis(marca, 1.2, desde, D(2026, 12, 29)) is None
    assert marked_basis([], 148.7, desde, D(2026, 12, 29)) is None
    # desdobramento: a contagem subiu, a marca é de bonificação ou desdobramento
    assert marked_basis([(D(2026, 4, 29), "B", 0.198)], 0.2, None, D(2026, 12, 29)) == "depois"
    # contagem que veio do balanço: a janela começa no último balanço que ainda mostrava a anterior
    assert mark_window("DEM", D(2026, 6, 30), D(2021, 12, 15)) == D(2026, 4, 1)
    assert mark_window("DEM", None, D(2021, 12, 15)) is None


def test_contagem_anterior_a_evento_marcado_pela_bolsa():
    # FASA: grupamento marcado em 24/11/2026 (o preço foi de R$ 0,22 a R$ 6,51) e contagem de 31/03/2026, igual desde 2025.
    fasa = [(D(2026, 3, 31), 43_862_205), (D(2025, 12, 31), 43_862_205), (D(2025, 9, 30), 43_862_205), (D(2025, 6, 30), 23_804_898)]
    assert not count_reflects(D(2026, 11, 24), 29.59, 43_862_205, D(2026, 3, 31), fasa)
    # Recrusul: grupamento marcado em 05/10/2026, capital aprovado em 02/10; o balanço de junho ainda tinha o quádruplo.
    recrusul = [(D(2026, 9, 30), 31_822_000), (D(2026, 6, 30), 127_290_000), (D(2026, 3, 31), 127_290_000), (D(2025, 12, 31), 31_821_000)]
    assert count_reflects(D(2026, 10, 5), 3.8, 31_822_294, D(2026, 10, 2), recrusul)
    # ... e o desdobramento de março, desfeito pelo grupamento de outubro: a contagem voltou ao número de partida,
    # mas os balanços do meio registraram a mudança
    assert count_reflects(D(2026, 3, 3), 1 / 3.4, 31_822_294, D(2026, 10, 2), recrusul)
    # contagem de data posterior ao evento, sem balanço anterior para comparar: vale a data
    assert count_reflects(D(2026, 8, 28), 21.2, 2_709_837, D(2026, 9, 30), [(D(2026, 9, 30), 2_709_837)])
    # contagem de data posterior, mas idêntica à de antes do evento: a companhia repetiu o número antigo
    repetida = [(D(2026, 9, 30), 43_862_205), (D(2026, 6, 30), 43_862_205)]
    assert not count_reflects(D(2026, 8, 3), 30.0, 43_862_205, D(2026, 9, 30), repetida)
    # reestruturação: grupamento de 10 para 1 junto com aumento de capital; a proporção não fecha, mas a mudança está lá
    assert count_reflects(D(2026, 8, 3), 10.0, 40_000_000, D(2026, 7, 15), [(D(2026, 6, 30), 100_000_000)])
    # bonificação pequena e dividendo não mudam a conta a ponto de bloquear
    assert count_reflects(D(2026, 1, 6), 0.78, 179_393_939, D(2025, 9, 30), [(D(2025, 9, 30), 179_393_939)])
    # balanço velho demais não serve de prova
    assert not count_reflects(D(2026, 11, 24), 29.59, 1_462_073, D(2026, 3, 31), [(D(2024, 12, 31), 43_862_205)])
    nivel, frase = describe_stale(43_862_205, D(2026, 3, 31), D(2026, 11, 24), 29.59)
    assert nivel == "atencao" and "A B3 marcou grupamento das ações em 24/11/2026" in frase
    assert "29,6 vezes acima" in frase and "43.862.205 em 31/03/2026" in frase
    assert "bonificação ou desdobramento" in describe_stale(1e6, D(2026, 3, 31), D(2026, 4, 29), 0.198)[1]
    assert "5,1 vezes abaixo" in describe_stale(1e6, D(2026, 3, 31), D(2026, 4, 29), 0.198)[1]


def test_contagem_de_acoes_na_data_das_carteiras_de_fundos():
    # As posições de fundos são de 31/05/2026. Divididas pela contagem de hoje, as do Grupo Toky somavam 836% do capital.
    maio = D(2026, 5, 31)
    # Grupo Toky: dois grupamentos depois de maio; vale o balanço de março, que vem em milhares
    toky = [(D(2026, 9, 30), 2_709), (D(2026, 6, 30), 54_197), (D(2026, 3, 31), 216_786), (D(2025, 12, 31), 216_786)]
    assert count_on(maio, [(D(2026, 6, 5), 3.43), (D(2026, 8, 28), 21.15)], 2_709_837, toky) == (D(2026, 3, 31), 216_786_000)
    # Lupatech: o balanço de junho já trazia a contagem nova, mesmo anterior ao pregão marcado (14/08): vale o de março
    lupatech = [(D(2026, 9, 30), 4_731_810), (D(2026, 6, 30), 4_731_810), (D(2026, 3, 31), 47_318_103)]
    assert count_on(maio, [(D(2026, 8, 14), 9.82)], 4_760_268, lupatech) == (D(2026, 3, 31), 47_318_103)
    # Orizon: desdobramento em agosto; o balanço de junho, em milhares, está mais perto de maio que o de março
    orizon = [(D(2026, 9, 30), 549_296_404), (D(2026, 6, 30), 137_324), (D(2026, 3, 31), 96_127)]
    assert count_on(maio, [(D(2026, 8, 11), 0.24)], 549_296_404, orizon) == (D(2026, 6, 30), 137_324_000)
    # Recrusul: o desdobramento de março é anterior às carteiras; só o grupamento de outubro muda a base
    recrusul = [(D(2026, 9, 30), 31_822), (D(2026, 6, 30), 127_290), (D(2026, 3, 31), 127_290), (D(2025, 12, 31), 31_821)]
    assert count_on(maio, [(D(2026, 3, 3), 0.29), (D(2026, 10, 5), 3.8)], 31_822_294, recrusul) == (D(2026, 6, 30), 127_290_000)
    # Azevedo & Travassos: grupamento de 20 para 1 com a contagem caindo só 5,3 vezes (o capital mudou junto): em branco
    azevedo = [(D(2026, 9, 30), 111_225_217), (D(2026, 6, 30), 111_225_145), (D(2026, 3, 31), 592_755_600), (D(2025, 12, 31), 592_755_600)]
    assert count_on(maio, [(D(2026, 6, 26), 19.2)], 111_225_217, azevedo) is None
    # sem evento depois das carteiras, sem contagem de hoje para conferir, ou balanço longe demais: nada a trocar
    assert count_on(maio, [(D(2026, 3, 3), 0.29)], 31_822_294, recrusul) is None
    assert count_on(maio, [(D(2026, 11, 24), 29.59)], None, [(D(2026, 3, 31), 43_862_205)]) is None
    assert count_on(maio, [(D(2026, 8, 14), 9.82)], 4_760_268, [(D(2025, 9, 30), 47_318_103)]) is None

