"""Valor de mercado a partir das cotações implícitas nas carteiras de fundos (pipeline/mercado.py)."""
import pytest

from pipeline import mercado


@pytest.mark.parametrize("text, expected", [
    ("1 ON + 2 PN", (1, 2)),
    ("Cada unit representa 1 ação ordinária e 4 ações preferenciais", (1, 4)),
    ("1 TAEE3 + 2 TAEE4", (1, 2)),
    ("2 PNA e 1 PNB", (0, 3)),
    ("certificado de depósito", None),
    (None, None),
])
def test_unit_comp(text, expected):
    assert mercado.unit_comp(text) == expected


@pytest.mark.parametrize("ticker, expected", [("PETR3", "ON"), ("PETR4", "PN"), ("SAPR11", "UNT"), ("AAPL34", "BDR"), ("BRKM5", "PN")])
def test_classe(ticker, expected):
    assert mercado.classe(ticker) == expected


def test_cap_recipe_uma_classe():
    recipe, approx = mercado.cap_recipe(1000, 0, 1000, 0, {"WEGE3": ("ON", 50, True)})
    assert recipe == [("WEGE3", 1000)] and approx is False


def test_cap_recipe_duas_classes_cada_uma_com_sua_cotacao():
    quotes = {"PETR3": ("ON", 80, True), "PETR4": ("PN", 120, True)}
    recipe, approx = mercado.cap_recipe(600, 400, 1000, 0, quotes)
    assert recipe == [("PETR3", 600), ("PETR4", 400)] and approx is False


def test_cap_recipe_desconta_tesouraria():
    recipe, _ = mercado.cap_recipe(1000, 0, 1000, 100, {"ABCD3": ("ON", 10, True)})
    assert recipe[0][1] == pytest.approx(900)


def test_cap_recipe_cai_para_a_unit_quando_falta_uma_classe():
    quotes = {"SAPR11": ("UNT", 40, True), "SAPR4": ("PN", 30, True)}
    recipe, approx = mercado.cap_recipe(500, 1000, 1500, 0, quotes, unit=(1, 4))
    assert recipe == [("SAPR11", 1500 / 5)] and approx is True


def test_cap_recipe_classe_residual_segue_a_principal():
    # uma "golden share" preferencial não pede cotação própria
    recipe, approx = mercado.cap_recipe(1_000_000, 1, 1_000_001, 0, {"VALE3": ("ON", 200, True)})
    assert recipe == [("VALE3", 1_000_001)] and approx is False


def test_cap_recipe_cotacao_antiga_e_aproximacao():
    recipe, approx = mercado.cap_recipe(1000, 0, 1000, 0, {"XYZW3": ("ON", 4, False)})
    assert recipe == [("XYZW3", 1000)] and approx is True


def test_cap_recipe_sem_cotacao_ou_sem_acoes():
    assert mercado.cap_recipe(1000, 0, 1000, 0, {}) is None
    assert mercado.cap_recipe(0, 0, 0, 0, {"ABCD3": ("ON", 10, True)}) is None


def test_papel_sem_negociacao_regular():
    # menos de 10% dos últimos 63 pregões: até 6 dias com negócio
    assert mercado.rara(0, 63) and mercado.rara(1, 63) and mercado.rara(6, 63) and not mercado.rara(7, 63)
    assert not mercado.rara(None, 63) and not mercado.rara(0, 0) and not mercado.rara(3, None)   # sem contagem, nada é raro
    assert mercado.rara(1, 20) and not mercado.rara(2, 20)                                       # janela curta: a régua é proporcional


def test_cap_recipe_cotacao_rara_fica_fora_quando_ha_classe_negociada():
    # 100 ações ordinárias a R$ 30 num único pregão não avaliam as 152 milhões da classe: vale a preferencial, que negocia todo dia
    quotes = {"SHUL3": ("ON", 1e6 + 48, False, True), "SHUL4": ("PN", 1e6 + 3e6, True, False)}
    assert mercado.cap_recipe(152_692_764, 204_682_016, 357_374_780, 0, quotes) == ([("SHUL4", 357_374_780)], True)
    quotes["SHUL3"] = ("ON", 1e6 + 48, True, True)          # nem que o negócio isolado seja de ontem
    assert mercado.cap_recipe(152_692_764, 204_682_016, 357_374_780, 0, quotes) == ([("SHUL4", 357_374_780)], True)
    quotes["SHUL3"] = ("ON", 1e6 + 48, True, False)         # com negociação regular, cada classe pela própria cotação
    assert mercado.cap_recipe(100, 200, 300, 0, quotes) == ([("SHUL3", 100), ("SHUL4", 200)], False)
    quotes["SHUL3"] = ("ON", 1e6 + 48, True)                # a marca é opcional: quem não a passa não muda de resultado
    assert mercado.cap_recipe(100, 200, 300, 0, quotes) == ([("SHUL3", 100), ("SHUL4", 200)], False)


def test_cap_recipe_so_com_cotacao_rara_usa_a_que_ha_e_marca_aproximacao():
    assert mercado.cap_recipe(1000, 0, 1000, 0, {"FIGE3": ("ON", 1e6, True, True)}) == ([("FIGE3", 1000)], True)
    quotes = {"JOPA3": ("ON", 1e6 + 300, False, True), "JOPA4": ("PN", 1e6 + 170, True, True)}
    assert mercado.cap_recipe(600, 400, 1000, 0, quotes) == ([("JOPA3", 600), ("JOPA4", 400)], True)


def test_cap_recipe_rara_de_classe_que_tem_outro_codigo_nao_muda_nada():
    # a preferencial B quase não negocia (e teria o maior peso), mas a classe tem a preferencial A: receita exata
    quotes = {"RPAD3": ("ON", 1e6 + 384, True, False), "RPAD5": ("PN", 1e6 + 3843, True, False), "RPAD6": ("PN", 9e9, True, True)}
    assert mercado.cap_recipe(460, 387, 847, 0, quotes) == ([("RPAD3", 460), ("RPAD5", 387)], False)


def test_cap_recipe_unit_negociada_com_classes_raras():
    quotes = {"ABCD11": ("UNT", 1e6 + 5e6, True, False), "ABCD3": ("ON", 1e6 + 10, True, True), "ABCD4": ("PN", 1e6 + 20, True, True)}
    assert mercado.cap_recipe(500, 1000, 1500, 0, quotes, unit=(1, 2)) == ([("ABCD11", 500)], True)
    # sem a composição da unit não há como dividir a cotação dela: entram as raras, e o resultado é aproximação
    assert mercado.cap_recipe(500, 1000, 1500, 0, quotes) == ([("ABCD3", 500), ("ABCD4", 1000)], True)
    # e, sem cotação de papel negociado que sirva nem rara, não há conta
    assert mercado.cap_recipe(500, 1000, 1500, 0, {"ABCD11": ("UNT", 1e6, True, False)}) is None

