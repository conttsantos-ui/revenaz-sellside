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
