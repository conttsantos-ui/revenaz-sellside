"""Entregas que a base da CVM traz em mais de uma cópia: cada conta vale uma vez, e o que não dá para decidir fica dito.

Os casos têm o formato dos que existem na base (os valores são inventados): cópias iguais, cópia em branco, duas
versões que a soma separa, duas versões que só o comparativo da entrega seguinte ou outra demonstração separam,
e duas versões inteiras sem desempate.
"""
from __future__ import annotations

import random
from datetime import date as D

import duckdb
import pytest

from pipeline import auditoria, copias, fin


def _valores(escolhas):
    return {c: e.valor for c, e in escolhas.items()}


def _como(escolhas):
    return {c: e.como for c, e in escolhas.items()}


# duas versões inteiras do resultado: um custo diferente muda todos os subtotais, e as duas fecham
DUAS_DRE = {"3.01": [2536.0, 2536.0], "3.02": [-2411.0, -2144.0], "3.03": [125.0, 392.0], "3.04": [-337.0, -337.0],
            "3.05": [-212.0, 55.0], "3.06": [-94.0, -94.0], "3.07": [-306.0, -39.0], "3.08": [128.0, 128.0],
            "3.09": [-178.0, 89.0], "3.10": [0.0, 0.0], "3.11": [-178.0, 89.0], "3.11.01": [0.0, 0.0], "3.11.02": [0.0, 0.0]}
MAIOR = {"3.02": -2144.0, "3.03": 392.0, "3.05": 55.0, "3.07": -39.0, "3.09": 89.0, "3.11": 89.0}
MENOR = {"3.02": -2411.0, "3.03": 125.0, "3.05": -212.0, "3.07": -306.0, "3.09": -178.0, "3.11": -178.0}


def test_copias_iguais_contam_uma_vez():
    got = copias.resolve("BPA", 3, {"1": [900.0] * 3, "1.01": [400.0] * 3, "1.02": [500.0] * 3})
    assert _valores(got) == {"1": 900.0, "1.01": 400.0, "1.02": 500.0}
    assert set(_como(got).values()) == {"iguais"}


def test_linha_zerada_numa_copia_e_ausente_na_outra_nao_e_divergencia():
    got = copias.resolve("DFC", 2, {"6.01": [10.0, 10.0], "6.02": [-4.0, -4.0], "6.02.09": [0.0]})
    assert got["6.02.09"].valor == 0.0 and got["6.02.09"].como == "iguais"


def test_soma_das_subcontas_decide_quando_so_um_valor_fecha():
    got = copias.resolve("DRE", 2, {"3.01": [10.0, 10.0], "3.08": [-7090.0, -7090.0], "3.08.01": [-21170.0, 0.0],
                                   "3.08.02": [0.0, 14080.0]})
    assert _valores(got)["3.08.01"] == -21170.0 and _valores(got)["3.08.02"] == 14080.0
    assert got["3.08.01"].como == got["3.08.02"].como == "soma"


def test_subtotal_do_resultado_decide_a_copia_em_branco():
    got = copias.resolve("DRE", 2, {"3.01": [100.0, 100.0], "3.02": [-60.0, -60.0], "3.03": [40.0, 40.0],
                                   "3.04": [-15.0, -15.0], "3.05": [0.0, 25.0]})
    assert got["3.05"].valor == 25.0 and got["3.05"].como == "soma"
    # no plano dos bancos o lucro (3.11) não é 3.09 + 3.10: sem soma que decida, sobra a aposta na cópia preenchida
    got = copias.resolve("DRE", 2, {"3.01": [100.0, 100.0], "3.09": [70.0, 70.0], "3.10": [0.0, 0.0], "3.11": [0.0, 70.0]},
                         tpl="banco")
    assert got["3.11"].valor == 70.0 and got["3.11"].como == "preenchida"


def test_total_preenchido_sem_o_detalhe_nao_perde_para_zero_igual_a_zero():
    """Total preenchido com as parcelas em branco é comum em entrega normal: "0 = 0" não prova que o total está errado."""
    got = copias.resolve("BPA", 2, {"1": [50.0, 50.0], "1.01.08": [0.0, 6.0], "1.01.08.01": [0.0, 0.0], "1.01.08.03": [0.0, 0.0]})
    assert got["1.01.08"].valor == 6.0 and got["1.01.08"].como == "preenchida"
    # com o detalhe preenchido a soma decide, para um lado ou para o outro
    got = copias.resolve("BPA", 2, {"1": [50.0, 50.0], "1.01.08": [0.0, 6.0], "1.01.08.01": [0.0, 0.0], "1.01.08.03": [6.0, 6.0]})
    assert got["1.01.08"].valor == 6.0 and got["1.01.08"].como == "soma"
    got = copias.resolve("BPA", 2, {"1": [50.0, 50.0], "1.01.08": [4.0, 6.0], "1.01.08.01": [1.0, 1.0], "1.01.08.03": [3.0, 3.0]})
    assert got["1.01.08"].valor == 4.0 and got["1.01.08"].como == "soma"


def test_soma_exata_vence_a_que_so_fecha_por_arredondamento():
    got = copias.resolve("BPP", 2, {"2": [500.0, 500.0], "2.03": [10919081.0, 10919082.0], "2.03.01": [1000370.0, 1000370.0],
                                   "2.03.02": [9799984.0, 9799984.0], "2.03.04": [118727.0, 118727.0]})
    assert got["2.03"].valor == 10919081.0 and got["2.03"].como == "soma"


def test_comparativo_da_entrega_seguinte_decide_entre_duas_versoes_inteiras():
    got = copias.resolve("DRE", 2, DUAS_DRE, comparativo={"3.11": -178.0})
    assert _valores(got) == {**{c: v[0] for c, v in DUAS_DRE.items()}, **MENOR}
    assert {got[c].como for c in MENOR} == {"comparativo"}
    # comparativo que não é nenhum dos valores (reapresentação) não decide nada
    got = copias.resolve("DRE", 2, DUAS_DRE, comparativo={"3.11": 134.0, "3.02": -8085.0})
    assert {got[c].como for c in MENOR} == {"indefinida"}
    # entre dois valores vizinhos, vale o que o comparativo repete exatamente
    got = copias.resolve("BPP", 2, {"2": [9.0, 9.0], "2.03.04": [118727.0, 118728.0]}, comparativo={"2.03.04": 118727.0})
    assert got["2.03.04"].valor == 118727.0 and got["2.03.04"].como == "comparativo"


def test_outra_demonstracao_da_mesma_entrega_decide():
    got = copias.resolve("DRE", 2, DUAS_DRE, outra={"3.11": 89.0})
    assert _valores(got) == {**{c: v[0] for c, v in DUAS_DRE.items()}, **MAIOR}
    assert {got[c].como for c in MAIOR} == {"outra"}
    # o comparativo vem antes
    got = copias.resolve("DRE", 2, DUAS_DRE, comparativo={"3.11": -178.0}, outra={"3.11": 89.0})
    assert got["3.11"].valor == -178.0 and got["3.11"].como == "comparativo"


def test_duas_versoes_inteiras_sem_evidencia_ficam_indefinidas_e_a_demonstracao_continua_fechando():
    got = copias.resolve("DRE", 2, DUAS_DRE)
    assert {got[c].como for c in MAIOR} == {"indefinida"}
    assert {c: got[c].valor for c in MAIOR} == MAIOR            # uma versão por inteiro, nunca a mistura das duas
    assert got["3.11"].candidatos == (-178.0, 89.0)


def test_reclassificacao_entre_duas_linhas_nao_e_copia_em_branco():
    """Numa cópia a receita está na linha padrão; na outra, numa linha criada pela companhia. O total é o mesmo."""
    dva = {"7.01": [119031.0, 119031.0], "7.01.01": [0.0, 125327.0], "7.01.02": [-6296.0, 119031.0],
           "7.01.02.01": [0.0, 125327.0], "7.01.02.02": [-6296.0, -6296.0]}
    got = copias.resolve("DVA", 2, dva)
    assert {got[c].como for c in ("7.01.01", "7.01.02", "7.01.02.01")} == {"indefinida"}
    v = _valores(got)
    assert v["7.01.01"] + v["7.01.02"] == v["7.01"] and v["7.01.02.01"] + v["7.01.02.02"] == v["7.01.02"]
    # o comparativo da entrega seguinte mostra a linha padrão zerada: vale a outra versão, inteira
    got = copias.resolve("DVA", 2, dva, comparativo={"7.01.01": 0.0})
    assert _valores(got) == {"7.01": 119031.0, "7.01.01": 0.0, "7.01.02": 119031.0, "7.01.02.01": 125327.0, "7.01.02.02": -6296.0}
    assert {got[c].como for c in ("7.01.01", "7.01.02", "7.01.02.01")} == {"comparativo"}


def test_valor_que_passa_do_circulante_para_o_nao_circulante():
    """As duas versões fecham o total do passivo: a soma não escolhe, e a conta zerada não é cópia por preencher."""
    bpp = {"2": [300.0, 300.0], "2.01": [112.0, 100.0], "2.01.06": [12.0, 0.0], "2.01.01": [100.0, 100.0],
           "2.02": [88.0, 100.0], "2.02.04": [0.0, 12.0], "2.02.01": [88.0, 88.0], "2.03": [100.0, 100.0]}
    got = copias.resolve("BPP", 2, bpp)
    assert {got[c].como for c in ("2.01", "2.01.06", "2.02", "2.02.04")} == {"indefinida"}
    v = _valores(got)
    assert v["2.01"] + v["2.02"] + v["2.03"] == v["2"] and v["2.02.01"] + v["2.02.04"] == v["2.02"]
    got = copias.resolve("BPP", 2, bpp, comparativo={"2.02": 100.0, "2.01": 100.0})
    assert _valores(got) == {**{c: x[0] for c, x in bpp.items()}, "2.01": 100.0, "2.01.06": 0.0, "2.02": 100.0, "2.02.04": 12.0}


def test_maioria_das_copias_e_aposta_que_vem_depois_da_evidencia():
    bpp = {"2": [50.0] * 3, "2.02": [30.0, 30.0, 20.0], "2.03": [20.0, 20.0, 30.0]}
    got = copias.resolve("BPP", 3, bpp)
    assert _valores(got) == {"2": 50.0, "2.02": 30.0, "2.03": 20.0} and got["2.02"].como == got["2.03"].como == "maioria"
    got = copias.resolve("BPP", 3, bpp, comparativo={"2.03": 30.0})
    assert _valores(got) == {"2": 50.0, "2.02": 20.0, "2.03": 30.0} and got["2.02"].como == got["2.03"].como == "comparativo"


def test_linha_livre_que_so_existe_numa_minoria_das_copias_sai():
    got = copias.resolve("BPP", 3, {"2": [10.0] * 3, "2.03.04.11": [685.0], "2.03.04.12": [7.0, 7.0]})
    assert got["2.03.04.11"].valor is None and got["2.03.04.11"].como == "maioria"
    assert got["2.03.04.11"].candidatos == (None, 685.0)
    assert got["2.03.04.12"].valor == 7.0            # está em duas das três cópias: fica


def test_copia_em_branco_perde_para_a_preenchida():
    got = copias.resolve("DFC", 2, {"6.01": [485857.0, 0.0], "6.01.01": [0.0, 12154.0], "6.01.02": [473703.0, 0.0],
                                   "6.02": [0.0, -689725.0], "6.05": [-203868.0, 0.0],
                                   "6.05.01": [300.0, 300.0], "6.05.02": [100.0, 100.0]})
    assert _valores(got) == {"6.01": 485857.0, "6.01.01": 12154.0, "6.01.02": 473703.0, "6.02": -689725.0,
                             "6.05": -203868.0, "6.05.01": 300.0, "6.05.02": 100.0}
    assert {got[c].como for c in ("6.01", "6.01.01", "6.01.02", "6.02", "6.05")} == {"preenchida"}


def test_lucro_por_acao_nao_e_soma_das_classes():
    got = copias.resolve("DRE", 2, {"3.01": [5.0, 5.0], "3.99": [0.0, 0.0], "3.99.01": [0.0, 0.0],
                                   "3.99.01.01": [4.06, 0.0], "3.99.02": [0.0, 0.0], "3.99.02.01": [0.0, 4.02]})
    assert got["3.99.01.01"].valor == 4.06 and got["3.99.02.01"].valor == 4.02
    assert got["3.99.01.01"].como == "preenchida"


def test_modelo_e_conta_par():
    assert copias.modelo(["receita de venda de bens e/ou servicos"]) == "geral"
    assert copias.modelo(["receitas da intermediacao financeira"]) == copias.modelo(["receitas de intermediacao financeira"]) == "banco"
    assert copias.modelo(["receitas das operacoes"]) == copias.modelo([None, "receitas das atividades seguradoras"]) == "seguradora"
    assert copias.ancora("BPA", {"1": "ativo total"}) == "1" and copias.ancora("BPP", {"2.01": "x"}) is None
    dre = {"3.09": "resultado liquido das operacoes continuadas", "3.11": "lucro/prejuizo consolidado do periodo",
           "3.11.01": "atribuido a socios da empresa controladora"}
    assert copias.ancora("DRE", dre) == "3.11"
    assert copias.ancora("DRE", {"3.09": "lucro ou prejuizo liquido do periodo"}) == "3.09"
    assert copias.ancora("DVA", {"7.08": "distribuicao do valor adicionado", "7.08.04": "remuneracao de capitais proprios"}) == "7.08.04"
    assert copias.ancora("DVA", {"7.09.04": "remuneracao de capitais proprios"}) == "7.09.04"
    assert copias.ancora("DFC", {"6.01": "caixa liquido atividades operacionais"}) is None


@pytest.mark.parametrize("semente", range(40))
def test_escolha_nao_depende_da_ordem_das_linhas(semente):
    rng = random.Random(semente)
    n = rng.choice([2, 3, 4])
    contas = {}
    for conta in ("1", "1.01", "1.02", "1.01.01", "1.01.02", "1.02.01"):
        base = float(rng.randrange(0, 5) * 100)
        contas[conta] = [base if rng.random() < 0.6 else float(rng.randrange(0, 9) * 50) for _ in range(rng.randint(1, n))]
    contas["1"] = (contas["1"] * n)[:n]
    comparativo = {"1.01": contas["1.01"][0]} if semente % 3 == 0 else None
    esperado = copias.resolve("BPA", n, contas, comparativo=comparativo)
    for _ in range(6):
        outra = {c: rng.sample(v, len(v)) for c, v in rng.sample(sorted(contas.items()), len(contas))}
        assert copias.resolve("BPA", n, outra, comparativo=comparativo) == esperado
    for conta, e in esperado.items():
        assert e.valor in contas[conta] or (e.valor is None and len(contas[conta]) < n)   # nunca um valor que não veio


# --------------------------------------------------------------------------- na leitura das demonstrações


def _lidas(con, linhas):
    con.execute("""CREATE TABLE bruto (cd_cvm INTEGER, doc VARCHAR, consol VARCHAR, stmt VARCHAR, dt_refer DATE, dt_ini DATE,
        dt_fim DATE, cd_conta VARCHAR, ds_conta VARCHAR, vl DOUBLE, fixed BOOLEAN)""")
    con.executemany("INSERT INTO bruto VALUES (?, 'DFP', 'con', ?, ?, ?, ?, ?, ?, ?, ?)", linhas)
    return "SELECT *, lower(strip_accents(ds_conta)) AS ds_norm FROM bruto"


FIM, INI = D(2025, 12, 31), D(2025, 1, 1)


def _dre(cd, custo, bruto, lucro):
    return [(cd, "DRE", FIM, INI, FIM, "3.01", "Receita de Venda de Bens e/ou Serviços", 100.0, True),
            (cd, "DRE", FIM, INI, FIM, "3.02", "Custo dos Bens e/ou Serviços Vendidos", custo, True),
            (cd, "DRE", FIM, INI, FIM, "3.03", "Resultado Bruto", bruto, True),
            (cd, "DRE", FIM, INI, FIM, "3.04", "Despesas/Receitas Operacionais", -10.0, True),
            (cd, "DRE", FIM, INI, FIM, "3.05", "Resultado Antes do Resultado Financeiro e dos Tributos", bruto - 10.0, True),
            (cd, "DRE", FIM, INI, FIM, "3.06", "Resultado Financeiro", 0.0, True),
            (cd, "DRE", FIM, INI, FIM, "3.07", "Resultado Antes dos Tributos sobre o Lucro", bruto - 10.0, True),
            (cd, "DRE", FIM, INI, FIM, "3.08", "Imposto de Renda e Contribuição Social sobre o Lucro", 0.0, True),
            (cd, "DRE", FIM, INI, FIM, "3.09", "Resultado Líquido das Operações Continuadas", lucro, True),
            (cd, "DRE", FIM, INI, FIM, "3.10", "Resultado Líquido de Operações Descontinuadas", 0.0, True),
            (cd, "DRE", FIM, INI, FIM, "3.11", "Lucro/Prejuízo Consolidado do Período", lucro, True)]


@pytest.mark.parametrize("inverte", [False, True])
def test_demonstracao_em_copias_entra_uma_vez_e_codigo_repetido_continua_sendo_duas_linhas(inverte):
    linhas = []
    for _ in range(3):                                            # companhia 1: balanço em três cópias iguais
        linhas += [(1, "BPA", FIM, None, FIM, "1", "Ativo Total", 900.0, True), (1, "BPA", FIM, None, FIM, "1.01", "Circulante", 400.0, True),
                   (1, "BPA", FIM, None, FIM, "1.02", "Não Circulante", 500.0, True)]
    linhas += _dre(1, -70.0, 30.0, 20.0) + _dre(1, -40.0, 60.0, 50.0)   # e resultado em duas, que divergem no custo
    linhas += [(1, "DVA", FIM, INI, FIM, "7.01", "Receitas", 100.0, True),   # o valor adicionado veio uma vez só
               (1, "DVA", FIM, INI, FIM, "7.08.04", "Remuneração de Capitais Próprios", 50.0, True)]
    linhas += [(2, "DFC", FIM, INI, FIM, "6.01", "Operações", 50.0, True),      # companhia 2: uma cópia, código repetido
               (2, "DFC", FIM, INI, FIM, "6.01.01", "Gerado", 50.0, True),
               (2, "DFC", FIM, INI, FIM, "6.01.01.15", "Atualizações", 20.0, False),
               (2, "DFC", FIM, INI, FIM, "6.01.01.15", "Câmbio", 30.0, False)]
    con = duckdb.connect()
    fin.sem_copias(con, _lidas(con, linhas[::-1] if inverte else linhas))
    got = con.execute("SELECT cd_cvm, stmt, cd_conta, vl, ds_norm FROM all_fin WHERE stmt <> 'DVA' ORDER BY ALL").fetchall()
    assert got == [(1, "BPA", "1", 900.0, "ativo total"), (1, "BPA", "1.01", 400.0, "circulante"),
                   (1, "BPA", "1.02", 500.0, "nao circulante"),
                   (1, "DRE", "3.01", 100.0, "receita de venda de bens e/ou servicos"),
                   (1, "DRE", "3.02", -40.0, "custo dos bens e/ou servicos vendidos"), (1, "DRE", "3.03", 60.0, "resultado bruto"),
                   (1, "DRE", "3.04", -10.0, "despesas/receitas operacionais"),
                   (1, "DRE", "3.05", 50.0, "resultado antes do resultado financeiro e dos tributos"),
                   (1, "DRE", "3.06", 0.0, "resultado financeiro"),
                   (1, "DRE", "3.07", 50.0, "resultado antes dos tributos sobre o lucro"),
                   (1, "DRE", "3.08", 0.0, "imposto de renda e contribuicao social sobre o lucro"),
                   (1, "DRE", "3.09", 50.0, "resultado liquido das operacoes continuadas"),
                   (1, "DRE", "3.10", 0.0, "resultado liquido de operacoes descontinuadas"),
                   (1, "DRE", "3.11", 50.0, "lucro/prejuizo consolidado do periodo"),
                   (2, "DFC", "6.01", 50.0, "operacoes"), (2, "DFC", "6.01.01", 50.0, "gerado"),
                   (2, "DFC", "6.01.01.15", 20.0, "atualizacoes"), (2, "DFC", "6.01.01.15", 30.0, "cambio")]
    assert con.execute("SELECT count(*) FROM all_fin WHERE stmt = 'DVA'").fetchone()[0] == 2
    assert con.execute("SELECT cd_cvm, doc, dt_refer, consol, copias, demonstracoes FROM fin_copias").fetchall() == [
        (1, "DFP", FIM, "con", 3, 2)]
    # o lucro é o que o valor adicionado da mesma entrega repete; o resto do resultado segue pelos subtotais
    assert con.execute("SELECT stmt, cd_conta, copias, como, vl, candidatos FROM fin_copia ORDER BY cd_conta").fetchall() == [
        ("DRE", "3.02", 2, "outra", -40.0, [-70.0, -40.0]), ("DRE", "3.03", 2, "outra", 60.0, [30.0, 60.0]),
        ("DRE", "3.05", 2, "outra", 50.0, [20.0, 50.0]), ("DRE", "3.07", 2, "outra", 50.0, [20.0, 50.0]),
        ("DRE", "3.09", 2, "outra", 50.0, [20.0, 50.0]), ("DRE", "3.11", 2, "outra", 50.0, [20.0, 50.0])]


def test_comparativo_da_entrega_seguinte_entra_na_escala_dela(tmp_path):
    con = duckdb.connect()
    linhas = []
    for cd in (1, 2, 3):
        linhas += _dre(cd, -70.0, 30.0, 20.0) + _dre(cd, -40.0, 60.0, 50.0)
    con.execute("CREATE TABLE fin_escala (cd_cvm INTEGER, doc VARCHAR, dt_refer DATE, unidade BOOLEAN, expoente INTEGER)")
    con.execute("INSERT INTO fin_escala VALUES (2, 'DFP', DATE '2026-12-31', false, 1)")    # a entrega seguinte da 2 declarou mil a menos
    con.execute("""CREATE TABLE cmp (cd_cvm INTEGER, doc VARCHAR, consol VARCHAR, stmt VARCHAR, dt_refer DATE, versao INTEGER,
        dt_ini DATE, dt_fim DATE, cd_conta VARCHAR, ds_conta VARCHAR, vl DOUBLE)""")
    con.execute("""INSERT INTO cmp VALUES
        (1, 'DFP', 'con', 'DRE', DATE '2026-12-31', 1, DATE '2025-01-01', DATE '2025-12-31', '3.11', 'Lucro/Prejuízo Consolidado do Período', 20.0),
        (1, 'DFP', 'con', 'DRE', DATE '2027-12-31', 1, DATE '2025-01-01', DATE '2025-12-31', '3.11', 'Lucro/Prejuízo Consolidado do Período', 50.0),
        (1, 'ITR', 'con', 'DRE', DATE '2026-03-31', 1, DATE '2025-01-01', DATE '2025-03-31', '3.11', 'Lucro/Prejuízo Consolidado do Período', 50.0),
        (2, 'DFP', 'con', 'DRE', DATE '2026-12-31', 1, DATE '2025-01-01', DATE '2025-12-31', '3.11', 'Lucro/Prejuízo Consolidado do Período', 0.05),
        (3, 'DFP', 'con', 'DRE', DATE '2026-12-31', 1, DATE '2025-01-01', DATE '2025-12-31', '3.11', 'Lucro/Prejuízo Consolidado do Período', 20.0),
        (3, 'DFP', 'con', 'DRE', DATE '2026-12-31', 1, DATE '2025-01-01', DATE '2025-12-31', '3.11', 'Lucro/Prejuízo Consolidado do Período', 50.0),
        (3, 'DFP', 'con', 'DRE', DATE '2027-12-31', 1, DATE '2025-01-01', DATE '2025-12-31', '3.11', 'Lucro/Prejuízo Consolidado do Período', 50.0)""")
    destino = tmp_path / "comparativo.parquet"
    con.execute(f"COPY cmp TO '{destino}' (FORMAT parquet)")
    fin.sem_copias(con, _lidas(con, linhas), destino)
    assert con.execute("SELECT cd_cvm, cd_conta, como, vl FROM fin_copia WHERE cd_conta IN ('3.02', '3.11') ORDER BY ALL").fetchall() == [
        (1, "3.02", "comparativo", -70.0), (1, "3.11", "comparativo", 20.0),      # a entrega mais próxima, de 2026
        (2, "3.02", "comparativo", -40.0), (2, "3.11", "comparativo", 50.0),     # 0,05 × 1000
        (3, "3.02", "comparativo", -40.0), (3, "3.11", "comparativo", 50.0)]     # a de 2026 também diverge: vale a de 2027


def test_sem_copia_nenhuma_nada_muda():
    con = duckdb.connect()
    fin.sem_copias(con, _lidas(con, [(1, "BPA", FIM, None, FIM, "1", "Ativo Total", 900.0, True),
                                     (1, "BPA", FIM, None, FIM, "1.01", "Circulante", 900.0, True)]))
    assert con.execute("SELECT count(*) FROM all_fin").fetchone()[0] == 2
    assert con.execute("SELECT count(*) FROM fin_copias").fetchone()[0] == con.execute("SELECT count(*) FROM fin_copia").fetchone()[0] == 0


# --------------------------------------------------------------------------- na aba de conferências


def test_frase_da_conferencia():
    dfp, itr = ("DFP", D(2025, 12, 31), 3), ("ITR", D(2026, 3, 31), 4)
    assert auditoria.copias_verdict([], [], 2020) == ("ok", "Cada conta aparece uma só vez nas demonstrações entregues desde 2020.")
    nivel, texto = auditoria.copias_verdict([itr, dfp], [], 2020)
    assert nivel == "ok" and "ITR de mar/2026, DFP de 2025 em até 4 cópias" in texto and "todas iguais" in texto
    soma = ("DFP", D(2025, 12, 31), "3.11", "Lucro", "soma", 89.0, [-178.0, 89.0])
    seguinte = ("DFP", D(2025, 12, 31), "2.02", "Passivo Não Circulante", "comparativo", 3088832.0, [2928832.0, 3088832.0])
    nivel, texto = auditoria.copias_verdict([dfp], [seguinte, soma], 2020)
    assert nivel == "nota" and "divergem em 2 contas" in texto
    assert "Decididas com evidência: 1 pela soma das contas da própria demonstração; 1 pelo comparativo da entrega seguinte." in texto
    maioria = ("DFP", D(2025, 12, 31), "2.03", "Patrimônio Líquido", "maioria", 20.0, [20.0, 30.0])
    aberta = ("DFP", D(2025, 12, 31), "1", "Ativo Total", "indefinida", 16919.0, [16913.0, 16919.0])
    nivel, texto = auditoria.copias_verdict([dfp], [soma, maioria, aberta], 2020)
    assert nivel == "atencao"
    assert "Sem confirmação: 1 pelo valor da maioria das cópias; 1 sem critério que decida" in texto
    assert "(1 Ativo Total no DFP de 2025: 16.913 ou 16.919, ficou 16.919; 2.03 Patrimônio Líquido no DFP de 2025: 20 ou 30, ficou 20)" in texto
    assert "documento original" in texto
    # diferença que cabe no arredondamento não pede conferência; lucro por ação pede sempre
    um_real = ("DFP", D(2025, 12, 31), "3.01", "Receita", "maioria", 0.0, [0.0, 0.001])
    nivel, texto = auditoria.copias_verdict([dfp], [um_real], 2020)
    assert nivel == "nota" and texto.endswith("Sem confirmação: 1 pelo valor da maioria das cópias; a diferença entre as cópias não passa de R$ 1,5 mil.")
    por_acao = ("DFP", D(2025, 12, 31), "3.99.01.01", "ON", "preenchida", 0.47, [0.0, 0.47])
    nivel, texto = auditoria.copias_verdict([dfp], [um_real, por_acao], 2020)
    assert nivel == "atencao" and "(3.99.01.01 ON no DFP de 2025: 0 ou 0,47, ficou 0,47)" in texto
    some = ("DFP", D(2025, 12, 31), "2.03.04.11", "Reserva", "indefinida", 685.5, [None, 685.5])
    assert "ausente ou 685,50, ficou 685,50" in auditoria.copias_verdict([dfp], [some], 2020)[1]
