"""Conferências automáticas num warehouse de mentira: cada verificação com um caso que fecha e um que não fecha."""
from __future__ import annotations

from datetime import date as D

import duckdb
import pytest

from pipeline import auditoria


def _warehouse():
    con = duckdb.connect()
    con.execute("""CREATE TABLE empresa (cd_cvm INTEGER, nome VARCHAR, tickers VARCHAR[], situacao VARCHAR, dt_cancelamento DATE,
        acoes_estado VARCHAR, acoes_fonte VARCHAR, acoes_total DOUBLE, acoes_tesouraria DOUBLE, dt_acoes DATE, acoes_alt DOUBLE,
        acoes_alt_dt DATE, acoes_fator DOUBLE, acoes_t0 DATE, lpa_motivo VARCHAR, lpa_erro DOUBLE, lpa_margem DOUBLE,
        lpa_media DOUBLE, lpa_de DOUBLE, lucro_c_fonte VARCHAR, minoritarios DOUBLE, patrimonio_liquido DOUBLE, tpl VARCHAR,
        ebit DOUBLE, da DOUBLE, ativo_total DOUBLE, receita DOUBLE, base VARCHAR, dt_base DATE, visoes INTEGER,
        fre_dt DATE)""")
    row = dict(situacao="ATIVO", dt_cancelamento=None, acoes_estado="ok", acoes_fonte="FRE", acoes_total=1e6, acoes_tesouraria=0.0,
               dt_acoes=D(2026, 9, 30), acoes_alt=None, acoes_alt_dt=None, acoes_fator=None, acoes_t0=None, lpa_motivo="confere",
               lpa_erro=0.001, lpa_margem=0.002, lpa_media=None, lpa_de=None, lucro_c_fonte="informado", minoritarios=0.0,
               patrimonio_liquido=500.0, tpl="geral", ebit=50.0, da=10.0, ativo_total=1000.0, receita=400.0, base="LTM",
               dt_base=D(2026, 9, 30), visoes=1, fre_dt=D(2026, 12, 31))
    cos = [
        dict(row, cd_cvm=1, nome="LIMPA", tickers=["LIMP3"]),
        dict(row, cd_cvm=2, nome="TORTA", tickers=["TORT3"], acoes_estado="divergente", acoes_alt=1.2e6, acoes_alt_dt=D(2026, 3, 1),
             lpa_motivo="fator", lpa_media=1e5, lucro_c_fonte="falta", minoritarios=200.0, da=None, base="Exercício",
             dt_base=D(2025, 12, 31)),
        dict(row, cd_cvm=3, nome="FECHADA", tickers=None, lpa_motivo=None, lucro_c_fonte="total", fre_dt=None),
        dict(row, cd_cvm=4, nome="REGRAVADA", tickers=None, lpa_motivo=None, lucro_c_fonte="total"),
        dict(row, cd_cvm=5, nome="INCOMPLETA", tickers=None, lpa_motivo=None, lucro_c_fonte="total"),
    ]
    cols = list(cos[0])
    con.executemany(f"INSERT INTO empresa ({', '.join(cols)}) VALUES ({', '.join('?' * len(cols))})", [[c[k] for k in cols] for c in cos])
    con.execute("CREATE TABLE fin_ltm (cd_cvm INTEGER, imobilizado DOUBLE, intangivel DOUBLE)")
    con.execute("INSERT INTO fin_ltm VALUES (1, 300, 50), (2, 300, 50), (3, 0, 0)")
    con.execute("CREATE TABLE fin_tri (cd_cvm INTEGER, dt_fim DATE)")
    con.execute("INSERT INTO fin_tri VALUES (1, DATE '2026-09-30'), (3, DATE '2026-09-30')")
    con.execute("CREATE TABLE fin_anual (cd_cvm INTEGER, dt_fim DATE, receita DOUBLE, ativo_total DOUBLE)")
    con.execute("INSERT INTO fin_anual VALUES (1, DATE '2024-12-31', 380, 950), (1, DATE '2025-12-31', 400, 1000), "
                "(2, DATE '2024-12-31', 380, 950000), (2, DATE '2025-12-31', 400, 1000)")
    con.execute("CREATE TABLE fin_escala (cd_cvm INTEGER, doc VARCHAR, dt_refer DATE, unidade BOOLEAN, expoente INTEGER)")
    con.execute("INSERT INTO fin_escala VALUES (1, 'DFP', DATE '2025-12-31', false, 0), (3, 'DFP', DATE '2024-12-31', true, 1)")
    con.execute("""CREATE TABLE fin_raw (cd_cvm INTEGER, doc VARCHAR, consol VARCHAR, stmt VARCHAR, dt_refer DATE, dt_ini DATE,
        dt_fim DATE, cd_conta VARCHAR, ds_conta VARCHAR, vl DOUBLE, tpl VARCHAR)""")
    def filing(cd, doc, dt, ativo, passivo, lucro):
        ini = D(dt.year, 1, 1)
        rows = [("BPA", None, "1", ativo), ("BPA", None, "1.01", ativo * 0.4), ("BPA", None, "1.02", ativo * 0.6),
                ("BPP", None, "2", passivo), ("BPP", None, "2.01", passivo * 0.3), ("BPP", None, "2.02", passivo * 0.2),
                ("BPP", None, "2.03", passivo * 0.5),
                ("DRE", ini, "3.01", 100.0), ("DRE", ini, "3.02", -60.0), ("DRE", ini, "3.03", 40.0), ("DRE", ini, "3.04", -15.0),
                ("DRE", ini, "3.05", 25.0), ("DRE", ini, "3.06", -5.0), ("DRE", ini, "3.07", 20.0), ("DRE", ini, "3.08", -6.0),
                ("DRE", ini, "3.09", 14.0), ("DRE", ini, "3.10", 0.0), ("DRE", ini, "3.11", lucro)]
        con.executemany("INSERT INTO fin_raw VALUES (?, ?, 'con', ?, ?, ?, ?, ?, '', ?, 'geral')",
                        [(cd, doc, stmt, dt, i, dt, conta, vl) for stmt, i, conta, vl in rows])
    filing(1, "DFP", D(2025, 12, 31), 1000.0, 1000.0, 14.0)
    filing(1, "ITR", D(2026, 9, 30), 1000.0, 1000.0, 14.0)
    filing(2, "DFP", D(2025, 12, 31), 1000.0, 990.0, 19.0)          # balanço não fecha e o lucro não soma, na entrega mais recente
    filing(3, "DFP", D(2025, 12, 31), 1000.0, 1000.0, 14.0)
    filing(3, "ITR", D(2026, 9, 30), 1000.0, 1000.0, 14.0)
    # formulário de referência: a 2 soma 300% nos acionistas diretos; a 4 veio com seções gravadas mais de uma vez
    con.execute("CREATE TABLE empresa_acionista (cd_cvm INTEGER, id VARCHAR, id_pai VARCHAR, pct_total DOUBLE)")
    con.execute("""INSERT INTO empresa_acionista VALUES (1, 'a', NULL, 60), (1, 'b', NULL, 40), (1, 'c', 'a', 100),
                   (2, 'a', NULL, 100), (2, 'b', NULL, 100), (2, 'c', NULL, 100), (4, 'a', NULL, 100),
                   (5, 'a', NULL, 37.5), (5, 'b', 'a', 100)""")
    con.execute("""CREATE TABLE fre_gravacao (cd_cvm INTEGER, secao VARCHAR, gravacoes INTEGER, linhas INTEGER, usadas INTEGER,
                                               seguro BOOLEAN)""")
    con.execute("INSERT INTO fre_gravacao VALUES (4, 'acionistas', 3, 15, 5, true), (4, 'administradores', 3, 35, 11, true)")
    con.execute("CREATE TABLE cotacao (cd_cvm INTEGER, ticker VARCHAR, classe VARCHAR, preco DOUBLE, dt DATE, fundos INTEGER)")
    con.execute("INSERT INTO cotacao VALUES (1, 'LIMP3', 'ON', 10, DATE '2026-11-30', 40)")
    return con


def test_resumo_das_entregas_em_copias():
    con = _warehouse()
    assert auditoria.copias_resumo(con) is None                     # base gerada antes de existir a conferência
    con.execute("CREATE TABLE fin_copias (cd_cvm INTEGER, doc VARCHAR, dt_refer DATE, consol VARCHAR, copias INTEGER, demonstracoes VARCHAR)")
    con.execute("CREATE TABLE fin_copia (cd_cvm INTEGER, doc VARCHAR, dt_refer DATE, cd_conta VARCHAR, como VARCHAR)")
    assert auditoria.copias_resumo(con) == {"entregas": 0, "contas": 0, "com_evidencia": 0, "sem_confirmacao": 0}
    # uma entrega com as duas visões em cópias conta uma vez
    con.execute("""INSERT INTO fin_copias VALUES (1, 'DFP', DATE '2025-12-31', 'con', 2, 'BPA'), (1, 'DFP', DATE '2025-12-31', 'ind', 2, 'BPA'),
                                                 (3, 'ITR', DATE '2026-03-31', 'con', 3, 'DRE')""")
    con.execute("""INSERT INTO fin_copia VALUES (1, 'DFP', DATE '2025-12-31', '1.01', 'soma'), (1, 'DFP', DATE '2025-12-31', '1.02', 'comparativo'),
        (1, 'DFP', DATE '2025-12-31', '2.03', 'outra'), (3, 'ITR', DATE '2026-03-31', '3.01', 'maioria'),
        (3, 'ITR', DATE '2026-03-31', '3.02', 'preenchida'), (3, 'ITR', DATE '2026-03-31', '3.03', 'indefinida')""")
    assert auditoria.copias_resumo(con) == {"entregas": 2, "contas": 6, "com_evidencia": 3, "sem_confirmacao": 3}


def test_cada_conferencia_tem_o_seu_veredito():
    con = _warehouse()
    auditoria.build(con)
    got = {(cd, item): (nivel, texto) for cd, item, nivel, texto in con.execute("SELECT * FROM auditoria").fetchall()}
    # companhia limpa: tudo em ordem
    assert {item: got[1, item][0] for item in auditoria.ITEMS} == dict.fromkeys(auditoria.ITEMS, "ok")
    assert "1.000.000" in got[1, "acoes"][1] and "40 fundos" in got[1, "cotacao"][1]
    # companhia torta: cada problema no seu item, com a frase que diz o que fazer
    assert got[2, "acoes"][0] == "atencao" and "1.200.000" in got[2, "acoes"][1]
    assert got[2, "lpa"][0] == "atencao" and "100.000 ações" in got[2, "lpa"][1]
    assert got[2, "lucro"][0] == "nota" and "P/L" in got[2, "lucro"][1] and "40,0% do patrimônio" in got[2, "lucro"][1]
    assert got[2, "ebitda"][0] == "atencao" and "subestimado" in got[2, "ebitda"][1]
    assert got[2, "escala"][0] == "atencao" and "R$ 950,0 mi" in got[2, "escala"][1]
    assert got[2, "balanco"][0] == "atencao" and got[2, "resultado"][0] == "atencao"
    assert got[2, "cotacao"][0] == "nota" and "Sem cotação" in got[2, "cotacao"][1]
    assert got[2, "prazo"][0] == "atencao"
    # acionistas diretos acima de 100% do capital: a lista tem linha a mais
    assert got[2, "formulario"][0] == "atencao" and "somam 300,0% do capital" in got[2, "formulario"][1]
    # e abaixo de 100%: falta acionista na lista (um corte errado apareceria aqui)
    assert got[5, "formulario"][0] == "atencao" and "somam 37,5% do capital, e deveriam somar 100%" in got[5, "formulario"][1]
    # seções gravadas mais de uma vez: fica a última gravação, e a conferência diz quantas linhas ficaram
    assert got[4, "formulario"][0] == "nota"
    assert "acionistas 3 vezes (5 de 15 linhas ficam); administradores 3 vezes (11 de 35 linhas ficam)" in got[4, "formulario"][1]
    assert (3, "formulario") not in got          # sem formulário na base, não há o que conferir
    # sem ações negociadas não há conferência de cotação; a escala corrigida vira nota
    assert (3, "cotacao") not in got and (3, "lpa") not in got
    assert got[3, "escala"][0] == "nota" and "DFP de 2024" in got[3, "escala"][1]


def test_frases_do_lucro_por_acao():
    f = auditoria.lpa_verdict
    assert f(None, None, None, None, None, 1e6) is None
    assert f("confere", 0.004, 0.001, None, None, 1e6)[0] == "ok"
    assert "arredondado" in f("confere", 0.2, 0.25, None, None, 1e6)[1]
    nivel, texto = f("media", 0.5, 0.001, 213_708_234, 199_959_554, 474_511_000)
    assert nivel == "nota" and "de 199.959.554 para 474.511.000" in texto and "213.708.234" in texto
    assert f("fator", 0.9, 0.001, 1_017_114, None, 10_171_150)[0] == "atencao"
    assert f("fontes", 0.3, 0.001, None, None, 1e6)[0] == "nota" and f("nao_confere", 0.3, 0.001, None, None, 1e6)[0] == "atencao"
    assert f("depois", 0.3, 0.001, None, None, 1e6)[0] == "nota" and f("sem_controlador", 0, 0, None, None, 1e6)[0] == "nota"


def test_frases_do_valor_de_mercado_aproximado():
    fim = D(2026, 12, 29)
    q = lambda dt, rara=False, px=10.0, presenca=(63, 63), fonte="b3": {"dt": dt, "fonte": fonte, "rara": rara, "px": px, "presenca": presenca}
    # lote isolado de uma classe, com outra classe negociada: fica fora, e a frase diz o que se sabe dele
    schulz = {"SHUL4": q(fim, px=3.85), "SHUL3": q(D(2026, 10, 27), True, 30.0, (1, 63))}
    assert auditoria.cap_note(["SHUL4"], schulz, fim) == (
        " SHUL3 teve negócio em 1 dos últimos 63 pregões (o último em 27/10/2026, a R$ 30,00): preço de papel sem negociação regular fica "
        "fora do valor de mercado. O valor de mercado aplica a cotação de SHUL4 a todas as ações e é uma aproximação.")
    # a classe negociada também está sem preço recente
    casan = {"CASN3": q(D(2026, 11, 23), presenca=(7, 63)), "CASN4": q(D(2026, 11, 9), True, 5.01, (2, 63))}
    assert auditoria.cap_note(["CASN3"], casan, fim).endswith(
        "O valor de mercado aplica a cotação de CASN3, que não tem preço desde 23/11/2026, a todas as ações e é uma aproximação.")
    # só há cotação de papel sem negociação regular: é usada, e a frase avisa
    so = {"FIGE3": q(D(2026, 10, 14), True, 32.94, (1, 63))}
    assert auditoria.cap_note(["FIGE3"], so, fim) == (
        " FIGE3 teve negócio em 1 dos últimos 63 pregões (o último em 14/10/2026, a R$ 32,94): é papel sem negociação regular e, na falta "
        "de outra cotação, o valor de mercado usa essa e é uma aproximação.")
    parado = {"OIBR3": q(D(2026, 9, 30), True, 0.10, None, "cvm")}
    assert auditoria.cap_note(["OIBR3"], parado, fim).startswith(" OIBR3 não tem negócio na B3 há mais de cem dias (o preço de 30/09/2026 é o que os fundos")
    sem_negocio = {"ABCD3": q(D(2026, 9, 25), True, 2.0, (0, 63))}
    assert auditoria.cap_note(["ABCD3"], sem_negocio, fim).startswith(" ABCD3 não teve negócio nos últimos 63 pregões (o último em 25/09/2026, a R$ 2,00)")
    # a classe rara que tem outro código negociado não entra na frase; unit negociada com classes raras
    alfa = {"RPAD3": q(fim), "RPAD5": q(D(2026, 12, 10)), "RPAD6": q(D(2026, 11, 26), True, 7.5, (5, 63))}
    assert auditoria.cap_note(["RPAD3", "RPAD5"], alfa, fim) == " RPAD5 não tem preço desde 10/12/2026: o valor de mercado usa essa cotação antiga e é uma aproximação."
    unit = {"ABCD11": q(fim), "ABCD3": q(fim, True, 4.0, (2, 63)), "ABCD4": q(fim)}
    assert auditoria.cap_note(["ABCD11"], unit, fim).endswith(
        "fica fora do valor de mercado. O valor de mercado avalia todas as ações pela unit (ABCD11), dividida pela sua composição, e é uma aproximação.")
    # sem papel raro, as frases de antes
    assert auditoria.cap_note(["ABCD11"], {"ABCD11": q(fim), "ABCD4": q(fim)}, fim).startswith(" Falta preço recente de uma das classes de ação: o valor de mercado avalia todas pela unit")
    assert auditoria.cap_note(["ABCD4"], {"ABCD4": q(fim)}, fim).startswith(" Falta preço recente de uma das classes de ação: o valor de mercado aplica a cotação de ABCD4")

