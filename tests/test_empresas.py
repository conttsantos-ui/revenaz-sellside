"""Nome de exibição e setor das companhias (pipeline/empresas.py) e períodos do IBGE (pipeline/macro.py)."""
import datetime as dt

from pipeline import empresas, macro


def test_display_name_prefere_a_razao_social_curta():
    assert empresas.display_name("BANCO BTG PACTUAL S.A.", "BANCO UBS PACTUAL") == "BANCO BTG PACTUAL"
    assert empresas.display_name("WEG S.A.", "WEG") == "WEG"


def test_display_name_usa_o_comercial_quando_a_razao_e_longa():
    longa = "COMPANHIA DE SANEAMENTO BASICO DO ESTADO DE SAO PAULO - SABESP"
    assert empresas.display_name(longa, "SABESP") == "SABESP"


def test_display_name_tira_a_situacao_do_fim():
    assert empresas.display_name("OI S.A. - EM RECUPERAÇÃO JUDICIAL", None) == "OI"


def test_setor_normalizado():
    assert empresas.setor_normalizado("Emp. Adm. Part. - Energia Elétrica") == ("Energia Elétrica", True)
    assert empresas.setor_normalizado("Emp. Adm. Participações") == ("Holdings Diversificadas", True)
    assert empresas.setor_normalizado("Serviços médicos") == ("Serviços Médicos", False)
    assert empresas.setor_normalizado(None) == ("Não classificado", False)


def test_periodo_do_sidra():
    assert macro._period("202611", "M") == dt.date(2026, 11, 1)
    assert macro._period("202603", "T") == dt.date(2026, 9, 1)   # 3º trimestre termina em setembro
