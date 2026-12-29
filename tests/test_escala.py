"""Escala declarada errada nas demonstrações: a conferência pelo comparativo do exercício anterior."""
from datetime import date as D

from pipeline.escala import Filing, fix


def cadeia(*itens):
    """(doc, data, declarou em reais, ativo, ativo do comparativo, data do comparativo) → entregas com uma só visão."""
    return [Filing(doc, dt, unit, {"con": ativo}, {"con": ant} if ant else {}, dt_ant) for doc, dt, unit, ativo, ant, dt_ant in itens]


def test_entregas_coerentes_ficam_como_estao():
    f = cadeia(("DFP", D(2023, 12, 31), False, 500_000, 480_000, D(2022, 12, 31)),
               ("ITR", D(2024, 3, 31), False, 510_000, 500_000, D(2023, 12, 31)),
               ("DFP", D(2024, 12, 31), False, 530_000, 500_000, D(2023, 12, 31)))
    assert fix(f) == {}


def test_quem_entrega_em_reais_de_verdade_nao_e_corrigido():
    # Sempre em reais, e de fato em reais: o comparativo bate com a entrega anterior na mesma escala.
    f = cadeia(("DFP", D(2023, 12, 31), True, 500_000_000, None, None),
               ("DFP", D(2024, 12, 31), True, 530_000_000, 500_000_000, D(2023, 12, 31)))
    assert fix(f) == {}
    # Passou de milhares para reais, corretamente: o comparativo em reais é mil vezes o número antigo em milhares.
    f = cadeia(("DFP", D(2023, 12, 31), False, 500_000, None, None),
               ("DFP", D(2024, 12, 31), True, 530_000_000, 500_000_000, D(2023, 12, 31)))
    assert fix(f) == {}


def test_declarou_reais_e_entregou_em_milhares():
    # Padtec: as DFP de 2024 e 2025 dizem "reais", com números em milhares; os ITR de antes e depois estão certos.
    f = cadeia(("DFP", D(2023, 12, 31), False, 516_506, 496_619, D(2022, 12, 31)),
               ("ITR", D(2024, 9, 30), False, 713_476, 516_506, D(2023, 12, 31)),
               ("DFP", D(2024, 12, 31), True, 719_682, 516_506, D(2023, 12, 31)),
               ("ITR", D(2025, 3, 31), False, 689_156, 719_682, D(2024, 12, 31)),
               ("ITR", D(2025, 9, 30), False, 650_000, 719_682, D(2024, 12, 31)),
               ("DFP", D(2025, 12, 31), True, 653_086, 719_682, D(2024, 12, 31)),
               ("ITR", D(2026, 3, 31), False, 643_555, 653_086, D(2025, 12, 31)),
               ("ITR", D(2026, 9, 30), False, 669_554, 653_086, D(2025, 12, 31)))
    assert fix(f) == {("DFP", D(2024, 12, 31)): 1, ("DFP", D(2025, 12, 31)): 1}


def test_uma_entrega_isolada_no_meio_da_cadeia():
    # Celpe: só a DFP de 2019 declara reais; 2018 e 2020 estão em milhares.
    f = cadeia(("DFP", D(2018, 12, 31), False, 7_763_425, 6_676_000, D(2017, 12, 31)),
               ("DFP", D(2019, 12, 31), True, 7_940_904, 7_763_425, D(2018, 12, 31)),
               ("DFP", D(2020, 12, 31), False, 11_423_000, 7_940_904, D(2019, 12, 31)))
    assert fix(f) == {("DFP", D(2019, 12, 31)): 1}


def test_declarou_milhares_e_entregou_em_reais():
    f = cadeia(("DFP", D(2022, 12, 31), False, 80_000, None, None),
               ("DFP", D(2023, 12, 31), False, 90_000_000, 80_000_000, D(2022, 12, 31)),
               ("DFP", D(2024, 12, 31), False, 95_000, 90_000, D(2023, 12, 31)))
    assert fix(f) == {("DFP", D(2023, 12, 31)): -1}


def test_crescimento_de_verdade_nao_e_erro_de_escala():
    # Holding recém-criada que recebe os ativos: o comparativo confirma o número pequeno do ano anterior.
    f = cadeia(("DFP", D(2019, 12, 31), False, 1_002, None, None),
               ("DFP", D(2020, 12, 31), False, 15_027_676, 1_002, D(2019, 12, 31)))
    assert fix(f) == {}


def test_sem_ancora_vale_a_escala_de_quem_declarou_milhares():
    f = cadeia(("DFP", D(2023, 12, 31), False, 500_000, None, None),
               ("DFP", D(2024, 12, 31), True, 530_000, 500_000, D(2023, 12, 31)))
    assert fix(f) == {("DFP", D(2024, 12, 31)): 1}
    # Mesmo quando quem declara reais é maioria: três trimestres "em reais" contra duas anuais em milhares.
    f = cadeia(("DFP", D(2023, 12, 31), False, 9_000_000, None, None),
               ("ITR", D(2024, 3, 31), True, 9_100_000, 9_000_000, D(2023, 12, 31)),
               ("ITR", D(2024, 6, 30), True, 9_200_000, 9_000_000, D(2023, 12, 31)),
               ("ITR", D(2024, 9, 30), True, 9_300_000, 9_000_000, D(2023, 12, 31)),
               ("DFP", D(2024, 12, 31), False, 9_400_000, 9_000_000, D(2023, 12, 31)))
    assert fix(f) == {("ITR", D(2024, 3, 31)): 1, ("ITR", D(2024, 6, 30)): 1, ("ITR", D(2024, 9, 30)): 1}


def test_capital_social_do_formulario_de_referencia_ancora_a_cadeia():
    def com_capital(itens, capitais):
        return [Filing(f.doc, f.dt, f.unidade, f.ativo, f.ativo_ant, f.dt_ant, c) for f, c in zip(cadeia(*itens), capitais)]
    itens = (("DFP", D(2023, 12, 31), True, 500_000, None, None),
             ("DFP", D(2024, 12, 31), True, 530_000, 500_000, D(2023, 12, 31)),
             ("DFP", D(2025, 12, 31), True, 560_000, 530_000, D(2024, 12, 31)))
    # Sempre "em reais", sempre em milhares: a cadeia é coerente, e só o capital social mostra o erro.
    # Capital de R$ 200 milhões; a carga dividiu por mil o que já estava em milhares e deixou 200.
    assert fix(com_capital(itens, [200.0, 200.0, 200.0]), capital_reais=200_000_000) == {
        ("DFP", D(2023, 12, 31)): 1, ("DFP", D(2024, 12, 31)): 1, ("DFP", D(2025, 12, 31)): 1}
    # Quem está de fato em reais tem o capital no lugar depois da carga: nada a corrigir.
    assert fix(com_capital(itens, [200_000.0] * 3), capital_reais=200_000_000) == {}
    # Capital que mudou muito (aqui, 40 vezes) não ancora nada; e sem capital no balanço também não.
    assert fix(com_capital(itens, [5.0] * 3), capital_reais=200_000_000) == {}
    assert fix(com_capital(itens, [None] * 3), capital_reais=200_000_000) == {}
    # A âncora vence a maioria: aqui as anuais em milhares são minoria e estão certas.
    misto = (("DFP", D(2023, 12, 31), False, 9_000_000, None, None),
             ("ITR", D(2024, 3, 31), True, 9_100_000_000, 9_000_000_000, D(2023, 12, 31)),
             ("ITR", D(2024, 6, 30), True, 9_200_000_000, 9_000_000_000, D(2023, 12, 31)),
             ("ITR", D(2024, 9, 30), True, 9_300_000_000, 9_000_000_000, D(2023, 12, 31)))
    assert fix(com_capital(misto, [3_000_000.0] * 4), capital_reais=3_000_000_000) == {}


def test_sem_comparativo_ou_com_visoes_que_discordam_nao_conclui():
    solta = cadeia(("DFP", D(2023, 12, 31), False, 500_000, None, None),
                   ("DFP", D(2024, 12, 31), True, 530_000, None, None))
    assert fix(solta) == {}
    a = Filing("DFP", D(2023, 12, 31), False, {"con": 500_000, "ind": 300_000}, {}, None)
    b = Filing("DFP", D(2024, 12, 31), False, {"con": 510_000, "ind": 310_000}, {"con": 500_000, "ind": 300_000_000}, D(2023, 12, 31))
    assert fix([a, b]) == {}
    # Reapresentação que muda o número (aqui, 40%) continua sendo o mesmo número para efeito de escala.
    c = cadeia(("DFP", D(2023, 12, 31), False, 500_000, None, None), ("DFP", D(2024, 12, 31), False, 600_000, 700_000, D(2023, 12, 31)))
    assert fix(c) == {}


def test_reapresentacao_gigante_nao_e_erro_de_escala():
    # Ybyra: a DFP de 2024 reapresenta 2023 com ativos que a entrega original não tinha (milhões de vezes maior).
    f = cadeia(("DFP", D(2023, 12, 31), True, 2_118, None, None),
               ("DFP", D(2024, 12, 31), True, 4_663_342_715, 4_662_704_750, D(2023, 12, 31)))
    assert fix(f) == {}


def test_entrega_com_colunas_em_escalas_diferentes_fica_como_esta():
    # B100: o ITR de março de 2025 traz o corrente em milhares e o comparativo em reais; "corrigir" pioraria o corrente.
    f = cadeia(("DFP", D(2023, 12, 31), False, 30_000, None, None),
               ("DFP", D(2024, 12, 31), False, 29_082, 30_000, D(2023, 12, 31)),
               ("ITR", D(2025, 3, 31), False, 43_393, 29_082_000, D(2024, 12, 31)),
               ("ITR", D(2025, 6, 30), False, 477_235, 29_082, D(2024, 12, 31)))
    assert fix(f) == {}


def test_primeira_entrega_da_cadeia_errada():
    # Travessia: a primeira DFP declara milhares e está em reais; as seguintes, em reais de verdade.
    f = cadeia(("DFP", D(2021, 12, 31), False, 2_024_391, None, None),
               ("ITR", D(2022, 3, 31), True, 1_724_106, 2_024_391, D(2021, 12, 31)),
               ("ITR", D(2022, 6, 30), True, 7_938_130, 2_024_391, D(2021, 12, 31)),
               ("DFP", D(2022, 12, 31), True, 17_282_278, 2_024_391, D(2021, 12, 31)),
               ("ITR", D(2023, 3, 31), False, 17_253, 17_282, D(2022, 12, 31)),
               ("DFP", D(2023, 12, 31), False, 21_340, 17_282, D(2022, 12, 31)))
    assert fix(f) == {("DFP", D(2021, 12, 31)): -1}
