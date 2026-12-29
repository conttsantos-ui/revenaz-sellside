"""Simulador de aquisição do terminal (app/js/impacto.js): contas conferidas à mão."""
import json
import shutil
import subprocess
from pathlib import Path

import pytest

APP = Path(__file__).resolve().parents[1] / "app" / "js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")

# Compradora: vale R$ 10 bi, lucra R$ 800 mi (P/L de 12,5x), deve 1,33x o EBITDA. Alvo de middle market a 7x o EBITDA.
BUYER = dict(cap=10_000_000, ev=12_000_000, rec=8_000_000, ebitda=1_500_000, ll=800_000, dl=2_000_000, pl=5_000_000, cx=1_000_000, geral=True)
TARGET = dict(rec=300_000, ebitda=60_000, ll=30_000, dl=40_000, pl=100_000)
TERMS = dict(ev=420_000, stake=1, fCash=0.5, fShares=0.25, debtCost=0.16, cashYield=0.13, tax=0.34, syn=0, ceiling=3)


def run(expr: str, **over):
    code = ("import * as I from './impacto.js';"
            "const [B, T, K] = JSON.parse(process.argv[1]);"
            f"console.log(JSON.stringify({expr}));")
    args = json.dumps([{**BUYER, **over.get("buyer", {})}, {**TARGET, **over.get("target", {})}, {**TERMS, **over.get("terms", {})}])
    out = subprocess.run(["node", "--input-type=module", "-e", code, args], capture_output=True, text=True, timeout=60, cwd=APP)
    assert out.returncode == 0, out.stderr
    return json.loads(out.stdout)


def test_preco_e_forma_de_pagamento():
    d = run("I.deal(T, K)")
    assert (d["eq100"], d["price"], d["cash"], d["shares"], d["debt"], d["mult"], d["consol"]) == (380_000, 380_000, 190_000, 95_000, 95_000, 7, True)
    # valor da firma menor que a dívida do alvo não deixa preço a pagar
    assert run("I.deal(T, K)", terms={"ev": 30_000}) is None
    # as frações nunca passam de 100%: o que excede em ações é cortado
    d = run("I.deal(T, K)", terms={"fCash": 0.8, "fShares": 0.5})
    assert d["fShares"] == pytest.approx(0.2) and d["debt"] == pytest.approx(0)


def test_impacto_completo_confere_com_a_conta_a_mao():
    r = run("I.impact(B, T, K)")
    assert r["pCap"] == pytest.approx(0.038) and r["pPl"] == pytest.approx(0.076)
    assert r["recRel"] == pytest.approx(0.0375) and r["ebitdaRel"] == pytest.approx(0.04) and r["cashShort"] == 0
    # alavancagem: dívida da compradora + caixa usado + dívida nova + dívida do alvo, sobre o EBITDA somado
    assert r["lev0"] == pytest.approx(4 / 3) and r["dlPf"] == 2_325_000 and r["ebitdaPf"] == 1_560_000
    assert r["levPf"] == pytest.approx(2_325_000 / 1_560_000)
    assert r["maxDebtPrice"] == 2_640_000 and r["room"] == 2_355_000
    # lucro: 800.000 + 30.000 − 380.000 × (25% × 16% + 50% × 13%) × 66% = 803.666; ações novas = 0,95% das atuais
    assert r["llPf"] == pytest.approx(803_666) and r["dil"] == pytest.approx(0.0095)
    assert r["eps"] == pytest.approx(803_666 / 800_000 / 1.0095 - 1)
    # preço que zera a variação do lucro por ação: 30.000 ÷ (6,93% + 25% × 8%) = 335.946
    assert r["pMax"] == pytest.approx(30_000 / 0.0893) and r["evMax"] == pytest.approx(30_000 / 0.0893 + 40_000)
    assert r["multMax"] == pytest.approx((30_000 / 0.0893 + 40_000) / 60_000)
    # a compradora negocia a 8x; pagou 7x por R$ 60 mi de EBITDA
    assert r["multB"] == 8 and r["arb"] == pytest.approx(60_000) and r["arbCap"] == pytest.approx(0.006)


def test_no_preco_maximo_o_lucro_por_acao_nao_muda():
    p_max = run("I.impact(B, T, K)")["pMax"]
    again = run("I.impact(B, T, K)", terms={"ev": p_max + 40_000})
    assert again["eps"] == pytest.approx(0, abs=1e-12) and again["price"] == pytest.approx(p_max)


def test_regras_classicas_de_acrescimo_e_diluicao():
    # só ações: o preço máximo é o lucro do alvo ao P/L da compradora (12,5x)
    assert run("I.impact(B, T, K)", terms={"fCash": 0, "fShares": 1})["pMax"] == pytest.approx(30_000 * 12.5)
    # só dívida: o lucro do alvo dividido pelo custo da dívida depois do imposto
    assert run("I.impact(B, T, K)", terms={"fCash": 0, "fShares": 0})["pMax"] == pytest.approx(30_000 / (0.16 * 0.66))
    # sinergias contam depois do imposto
    com = run("I.impact(B, T, K)", terms={"syn": 10_000})
    assert com["llPf"] == pytest.approx(803_666 + 6_600)
    # alvo com prejuízo: qualquer preço dilui
    r = run("I.impact(B, T, K)", target={"ll": -5_000})
    assert r["pMax"] == 0 and r["eps"] < 0


def test_fatia_minoritaria_nao_consolida():
    r = run("I.impact(B, T, K)", terms={"stake": 0.3})
    assert r["consol"] is False and r["price"] == pytest.approx(114_000)
    assert r["ebitdaPf"] == 1_500_000 and r["dlPf"] == pytest.approx(2_000_000 + 114_000 * 0.75)
    assert r["llPf"] == pytest.approx(800_000 + 9_000 - 114_000 * 0.0693)
    assert r["arb"] == pytest.approx(60_000 * 0.3)
    t = {x["id"]: x for x in run("I.triggers(B, T, K)", terms={"stake": 0.3})}
    assert t["age"]["on"] is False and t["age"]["why"] == "minoritaria" and t["recesso"]["on"] is False


def test_o_que_falta_fica_em_branco():
    # banco ou seguradora: sem EBITDA e sem dívida líquida, não há alavancagem nem arbitragem de múltiplo
    r = run("I.impact(B, T, K)", buyer={"geral": False, "ebitda": None, "dl": None})
    assert r["lev0"] is None and r["levPf"] is None and r["room"] is None and r["multB"] is None and r["arb"] is None
    assert r["eps"] is not None
    # compradora com prejuízo: variação do lucro por ação não se aplica
    assert run("I.impact(B, T, K)", buyer={"ll": -10})["eps"] is None
    # sem valor de mercado não dá para emitir ações; pagando sem ações, a conta sai
    assert run("I.impact(B, T, K)", buyer={"cap": None})["eps"] is None
    assert run("I.impact(B, T, K)", buyer={"cap": None}, terms={"fShares": 0})["eps"] is not None
    # sem o custo da dívida, nada de lucro por ação
    assert run("I.impact(B, T, K)", terms={"debtCost": None})["eps"] is None
    # lucro do alvo não informado
    r = run("I.impact(B, T, K)", target={"ll": None})
    assert r["eps"] is None and r["pMax"] is None and r["levPf"] is not None
    # caixa menor que a parcela em dinheiro
    assert run("I.impact(B, T, K)", buyer={"cx": 100_000})["cashShort"] == 90_000


def test_gatilhos():
    t = {x["id"]: x for x in run("I.triggers(B, T, K)")}
    # 7,6% do patrimônio da compradora: abaixo dos 10% do investimento relevante
    assert t["age"]["on"] is False and t["age"]["share"] == pytest.approx(0.076)
    # preço de 380.000 contra 1,5 × maior(patrimônio 100.000, 15 × lucro 30.000 = 450.000)
    assert t["recesso"]["on"] is False and t["recesso"]["base"] == 450_000 and t["recesso"]["por"] == "lucro"
    assert t["cade"]["on"] is True
    small = {x["id"]: x for x in run("I.triggers(B, T, K)", buyer={"pl": 3_000_000, "rec": 700_000}, target={"ll": 10_000})}
    assert small["age"]["on"] is True                    # 12,7% do patrimônio
    assert small["recesso"]["on"] is True and small["recesso"]["base"] == 150_000 and small["recesso"]["ratio"] == pytest.approx(380 / 150)
    assert small["cade"]["on"] is False                  # nenhum dos dois grupos chega a R$ 750 milhões
    # alvo grande e compradora acima do piso menor também notifica
    assert {x["id"]: x for x in run("I.triggers(B, T, K)", buyer={"rec": 80_000}, target={"rec": 900_000})}["cade"]["on"] is True
    vazio = {x["id"]: x for x in run("I.triggers(B, T, K)", buyer={"pl": None, "rec": None}, target={"ll": None, "pl": None})}
    assert vazio["age"]["on"] is None and vazio["recesso"]["on"] is None and vazio["cade"]["on"] is None
    # patrimônio é a maior referência quando o lucro é pequeno
    assert {x["id"]: x for x in run("I.triggers(B, T, K)", target={"ll": 1_000})}["recesso"]["por"] == "pl"
    # só uma das duas referências informada: a conta sai, marcada como parcial
    meio = {x["id"]: x for x in run("I.triggers(B, T, K)", target={"ll": None})}["recesso"]
    assert meio["parcial"] is True and meio["base"] == 100_000 and meio["on"] is True
    assert {x["id"]: x for x in run("I.triggers(B, T, K)")}["recesso"]["parcial"] is False
    # alvo sem patrimônio nem lucro positivos: qualquer preço passa da referência
    nada = {x["id"]: x for x in run("I.triggers(B, T, K)", target={"ll": -5, "pl": -10})}["recesso"]
    assert nada["on"] is True and nada["por"] == "nenhum" and nada["ratio"] is None
    # pisos do CADE trocados na tela (proposta de R$ 2 bilhões e R$ 200 milhões)
    novo = {x["id"]: x for x in run("I.triggers(B, T, K)", terms={"cadeMaior": 2_000_000, "cadeMenor": 200_000})}
    assert novo["cade"]["on"] is True
    assert {x["id"]: x for x in run("I.triggers(B, T, K)", terms={"cadeMaior": 2_000_000, "cadeMenor": 400_000})}["cade"]["on"] is False


def test_agio_pago_e_teto_da_economia_de_imposto():
    g = run("I.goodwill(T, K)")
    # preço de 380.000 por um patrimônio de 100.000: 280.000 de ágio e mais-valia; 56.000 por ano; 34% disso
    assert g["excess"] == 280_000 and g["year"] == 56_000 and g["shield"] == pytest.approx(19_040) and g["total"] == pytest.approx(95_200)
    # fatia minoritária não leva a incorporação: sem economia
    assert run("I.goodwill(T, K)", terms={"stake": 0.3})["shield"] == 0
    # preço abaixo do patrimônio: não há ágio
    assert run("I.goodwill(T, K)", target={"pl": 500_000})["shield"] == 0
    assert run("I.goodwill(T, K)", target={"pl": None}) is None


def test_sensibilidade_e_liquidez():
    g = run("I.grid(B, T, K, [5, 6, 7, 8], [0, 0.5, 1])")
    assert len(g) == 4 and all(len(row) == 3 for row in g)
    assert all(g[i][j] > g[i + 1][j] for i in range(3) for j in range(3))      # pagar mais sempre piora
    # a coluna de 25% em ações, no múltiplo base, é o próprio cenário
    base = run("I.grid(B, T, K, [7], [0.25])")[0][0]
    assert base == pytest.approx(run("I.impact(B, T, K)")["eps"])
    assert run("I.grid(B, T, K, [7], [0])", target={"ebitda": None}) is None
    assert run("I.daysToPlace(95000, 50000, 0.2)") == pytest.approx(9.5) and run("I.daysToPlace(95000, null)") is None


def test_compradora_a_partir_do_indice():
    b = run("I.buyerOf({ tpl: 'g', v: { cap: 10, ev: 12 }, rec: 8, ebitda: 2, llc: 1, dl: 3, plc: 5, cx: 4 })")
    assert b == dict(cap=10, ev=12, rec=8, ebitda=2, ll=1, dl=3, pl=5, cx=4, geral=True)
    f = run("I.buyerOf({ tpl: 'f', v: null, rec: 8, ebitda: 2, llc: 1, dl: 3, plc: 5, cx: 4 })")
    assert f["cap"] is None and f["ebitda"] is None and f["dl"] is None and f["geral"] is False


def test_alvo_listado_compara_com_a_cotacao_media_de_90_dias():
    # valor do capital pela média de 90 dias acima das referências contábeis: é ele que decide
    com = {x["id"]: x for x in run("I.triggers(B, T, K)", target={"cap90": 600_000})}["recesso"]
    assert com["por"] == "cotacao" and com["base"] == 600_000 and com["cotacao"] is True and com["on"] is False
    # abaixo das referências contábeis não muda a base, mas fica dito que entrou na comparação
    baixo = {x["id"]: x for x in run("I.triggers(B, T, K)", target={"cap90": 100_000})}["recesso"]
    assert baixo["por"] == "lucro" and baixo["base"] == 450_000 and baixo["cotacao"] is True
    # alvo fechado: sem cotação
    assert {x["id"]: x for x in run("I.triggers(B, T, K)")}["recesso"]["cotacao"] is False
    # só a cotação já permite a comparação
    so = {x["id"]: x for x in run("I.triggers(B, T, K)", target={"ll": None, "pl": None, "cap90": 200_000})}["recesso"]
    assert so["on"] is True and so["por"] == "cotacao" and so["ratio"] == pytest.approx(380 / 200) and so["parcial"] is True
