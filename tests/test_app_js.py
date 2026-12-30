"""O que o terminal (JavaScript) e o pipeline (Python) precisam calcular igual, e os formatos de saída do terminal."""
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from pipeline import util

APP = Path(__file__).resolve().parents[1] / "app" / "js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")


def node(code: str, *args: str) -> str:
    out = subprocess.run(["node", "--input-type=module", "-e", code, *args], capture_output=True, text=True, timeout=60, cwd=APP)
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_shard_do_terminal_igual_ao_do_pipeline():
    keys = ["16404287", "00000000", "33000167", "12ABC345", "99999999", "07526557"]
    js = json.loads(node(
        "import { shard } from './store.js';"
        "const keys = JSON.parse(process.argv[1]);"
        "console.log(JSON.stringify(keys.map((k) => [shard(k, 16), shard(k, 128)])));", json.dumps(keys)))
    assert js == [[util.shard(k, 16), util.shard(k, 128)] for k in keys]


def test_formatos_de_numero():
    got = json.loads(node(
        "import * as F from './fmt.js';"
        "console.log(JSON.stringify([F.num(-1234.5, 1), F.pct(0.1234), F.pct(-0.04), F.mult(8.46), F.mult(-2), F.lev(-0.3), F.lev(2.04),"
        " F.brl(1.2e9), F.brl(350e6), F.brl(-80e3), F.cnpj('16404287000155'), F.stats([1, 2, 3, 4]).med, F.title('BANCO BTG PACTUAL S/A'),"
        " F.title('LENOVO TECNOLOGIA (BRASIL) LIMITADA')]));"))
    assert got == ["(1.234,5)", "12,3%", "(4,0%)", "8,5x", "n.s.", "caixa líq.", "2,0x", "R$ 1,20 bi", "R$ 350 mi", "(R$ 80 mil)",
                   "16.404.287/0001-55", 2.5, "Banco BTG Pactual S/A", "Lenovo Tecnologia (Brasil) Limitada"]


def test_leitura_de_numero_digitado():
    got = json.loads(node(
        "import { parse } from './fmt.js';"
        "console.log(JSON.stringify(['1.234,5', '1234,5', '46.98', '1.234', '(12,3)', 'R$ 10', 'abc', ''].map(parse)));"))
    assert got == [1234.5, 1234.5, 46.98, 1234, -12.3, 10, None, None]


def test_planilha_exportada_abre_como_xlsx(tmp_path):
    target = tmp_path / "saida.xlsx"
    node(
        "import { writeFileSync } from 'node:fs';"
        "import { workbook } from './xlsx.js';"
        "const matrix = [['Companhia', 'Receita', 'Margem'], ['A & B <S.A.>', 1234.5, 0.123], ['Ç', null, -0.04]];"
        "const kinds = [null, { kind: 'money', rep: true }, { kind: 'pct' }];"
        "const out = workbook({ matrix, kinds, sheet: 'Teste', notes: ['Fonte: teste.'] });"
        "writeFileSync(process.argv[1], out instanceof Blob ? Buffer.from(await out.arrayBuffer()) : out);", str(target))
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None
        names = set(z.namelist())
        assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/styles.xml"} <= names
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        for name in names:
            if name.endswith((".xml", ".rels")):
                ElementTree.fromstring(z.read(name))     # todo XML é bem formado
    assert "A &amp; B &lt;S.A.&gt;" in sheet and "1234.5" in sheet and "Fonte: teste." in sheet


# ---------------------------------------------------------------- cotações do dia e valor de mercado (valor.js, store.js)

def _casos_de_receita(n=400, seed=7):
    """Casos sorteados (com semente fixa): uma e duas classes, unit, tesouraria, classe residual, cotação antiga e papel sem negociação regular."""
    import random
    rnd = random.Random(seed)
    casos = []
    for _ in range(n):
        on = rnd.choice([0, 0, 1_000, 250_000, 1_000_000])
        pn = rnd.choice([0, 0, 500, 300_000, 2_000_000])
        total = rnd.choice([0, on + pn, on + pn + 10])
        tes = rnd.choice([0, 0, 100, 50_000, 5_000_000])
        cotacoes = {}
        for tk in rnd.sample(["ABCD3", "ABCD4", "ABCD5", "ABCD6", "ABCD11", "ABCD34"], rnd.randint(0, 4)):
            cotacoes[tk] = (rnd.choice([0, 3, 3, 40]), rnd.random() < 0.7, rnd.random() < 0.3)
        unit = rnd.choice([None, None, (1, 4), (1, 2), (0, 0)])
        casos.append({"on": on, "pn": pn, "total": total, "tes": tes, "cot": cotacoes, "unit": unit})
    return casos


def test_receita_do_valor_de_mercado_igual_a_do_pipeline():
    from pipeline import mercado
    casos = _casos_de_receita()
    esperado = []
    for c in casos:
        quotes = {tk: (mercado.classe(tk), fundos, recente, rara) for tk, (fundos, recente, rara) in c["cot"].items()}
        r = mercado.cap_recipe(c["on"], c["pn"], c["total"], c["tes"], quotes, unit=tuple(c["unit"]) if c["unit"] else None)
        esperado.append(None if r is None else {"recipe": [[tk, mult] for tk, mult in r[0]], "approx": bool(r[1])})
    js = json.loads(node(
        "import { classOf, capRecipe } from './valor.js';"
        "const casos = JSON.parse(process.argv[1]);"
        "console.log(JSON.stringify(casos.map((c) => {"
        "  const quotes = new Map(Object.entries(c.cot).map(([tk, [fundos, recente, rara]]) => [tk, { kind: classOf(tk), weight: fundos, fresh: recente, thin: rara }]));"
        "  return capRecipe(c.on, c.pn, c.total, c.tes, quotes, c.unit);"
        "})));", json.dumps(casos)))
    assert len(js) == len(esperado)
    com_valor = 0
    for caso, a, b in zip(casos, js, esperado):
        if b is None:
            assert a is None, caso
            continue
        com_valor += 1
        assert a["approx"] == b["approx"], caso
        assert [tk for tk, _ in a["recipe"]] == [tk for tk, _ in b["recipe"]], caso
        for (_, x), (_, y) in zip(a["recipe"], b["recipe"]):
            assert x == pytest.approx(y, rel=1e-12), caso
    assert com_valor > 100  # o sorteio precisa exercitar a conta, não só os casos sem cotação


def test_classe_pelo_codigo_igual_a_do_pipeline():
    from pipeline import mercado
    codigos = ["PETR3", "PETR4", "SAPR11", "AAPL34", "BRKM5", "ELET6", "BPAC11", "MSFT34", "A1AP34", "TAEE11", "USIM5", "CMIG4"]
    js = json.loads(node("import { classOf } from './valor.js'; console.log(JSON.stringify(JSON.parse(process.argv[1]).map(classOf)));", json.dumps(codigos)))
    assert js == [mercado.classe(c) for c in codigos]


PLANILHA = [
    ["codigo", "preco", "hora_negocio", "fechamento_anterior", "volume_dia", "volume_medio", "max_52s", "atraso_min", "planilha_calculada_em",
     "min_52s", "acoes", "lucro_por_acao_12m", "", "", "com_preco", "calculada_em_texto", "decimal"],
    ["PETR4", "42.14", "46385.72115", "41.63", "43299700", "52390432", "56.43", "15", "12/29/2026 17:33:39", "26.22", "5446501379", "10.89", "", "",
     "432", "2026-12-29 17:33:39", "1.5"],
    ["VALE3", "54.89", "46385.71933", "55.22", "7409000", "21151687", "89.13", "", "", "54.19", "4255762795", "0.51"],
    ["BPAC11", "55.16", "46385.71898", "54.56", "2644100", "14001010", "84.59", "", "", "48.15", "0", "1.63"],
    ["SALT3", "0", "", "", "", "", "", "", "", "", "", ""],          # sem negócio: fica fora
    ["RAIZ4", "", "", "", "", "", "", "", "", "", "", ""],           # o Google não tem o código
    ["AMBP3", "0.11", "46345.5", "0.12", "", "1,234,567", "", "", "", "", "", ""],  # último negócio antigo, milhar com vírgula
    ["nota", "1", "46385.7", "", "", "", "", "", "", "", "", ""],     # linha que não é código de negociação
    ["WEGE3", "#N/A", "46385.7", "", "", "", "", "", "", "", "", ""],  # erro da fórmula não vira preço
]


def test_leitura_da_planilha_de_cotacoes():
    got = json.loads(node(
        "import { parseQuoteSheet } from './valor.js';"
        "const r = parseQuoteSheet(JSON.parse(process.argv[1]));"
        "console.log(JSON.stringify({ rows: [...r.rows], delay: r.delay, calc: r.calc, last: r.last, problems: r.problems }));", json.dumps(PLANILHA)))
    rows = dict(got["rows"])
    assert list(rows) == ["PETR4", "VALE3", "BPAC11", "AMBP3"]
    petr = rows["PETR4"]
    assert (petr["px"], petr["prev"], petr["vol"], petr["volavg"], petr["hi"], petr["lo"], petr["sh"], petr["eps"]) == (
        42.14, 41.63, 43299700, 52390432, 56.43, 26.22, 5446501379, 10.89)
    # 46385 = 29/12/2026; 0,72115 do dia = 17:18:27 em São Paulo = 20:18:27 UTC
    from datetime import datetime, timezone
    assert datetime.fromtimestamp(petr["t"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S") == "2026-12-29 20:18:27"
    assert petr["d"] == "2026-12-29"
    assert rows["BPAC11"]["sh"] is None            # quantidade zero não é dado
    assert rows["AMBP3"]["d"] == "2026-11-19" and rows["AMBP3"]["volavg"] == 1234567
    assert got["delay"] == 15 and got["problems"] == []
    assert datetime.fromtimestamp(got["calc"] / 1000, tz=timezone.utc).strftime("%Y-%m-%d %H:%M:%S") == "2026-12-29 20:33:39"
    assert got["last"] == petr["t"]


def test_planilha_com_virgula_decimal_e_sem_cabecalho():
    br = [["codigo", "preco", "hora_negocio", "fechamento_anterior", "volume_medio", "atraso_min", "calculada_em_texto", "decimal"],
          ["PETR4", "42,14", "46385,72115", "41,63", "52.390.432", "15", "2026-12-29 17:33:39", "1,5"],
          ["VALE3", "1.054,89", "29/12/2026 17:15:50", "55,22", "21.151.687"]]
    got = json.loads(node(
        "import { parseQuoteSheet } from './valor.js';"
        "const out = JSON.parse(process.argv[1]).map((m) => { const r = parseQuoteSheet(m); return { rows: [...r.rows], problems: r.problems }; });"
        "console.log(JSON.stringify(out));", json.dumps([br, [["a", "b"], ["PETR4", "1"]], [], "texto"])))
    rows = dict(got[0]["rows"])
    assert rows["PETR4"]["px"] == 42.14 and rows["PETR4"]["volavg"] == 52390432 and rows["PETR4"]["d"] == "2026-12-29"
    assert rows["VALE3"]["px"] == 1054.89 and rows["VALE3"]["d"] == "2026-12-29"
    assert [g["problems"] for g in got[1:]] == [["cabecalho"], ["vazia"], ["vazia"]]


def test_link_da_planilha_e_modelo():
    got = json.loads(node(
        "import { sheetId, sheetTemplate } from './valor.js';"
        "const ids = JSON.parse(process.argv[1]).map(sheetId);"
        "console.log(JSON.stringify({ ids, modelo: sheetTemplate(['PETR4', 'VALE3', 'ITUB4']) }));",
        json.dumps(["https://docs.google.com/spreadsheets/d/1AbC_def-GHIjklMNOpqrSTUvwxYZ0123456789abcdEF/edit#gid=0",
                    "1AbC_def-GHIjklMNOpqrSTUvwxYZ0123456789abcdEF", "https://exemplo.com/outra", "curto", "", None])))
    assert got["ids"] == ["1AbC_def-GHIjklMNOpqrSTUvwxYZ0123456789abcdEF", "1AbC_def-GHIjklMNOpqrSTUvwxYZ0123456789abcdEF", None, None, None, None]
    modelo = got["modelo"]
    assert [r[0] for r in modelo] == ["codigo", "PETR4", "VALE3", "ITUB4"]
    assert modelo[1][1] == '=MAP($A$2:$A$4;LAMBDA(t;IFNA(GOOGLEFINANCE("BVMF:"&t;"price");"")))'
    assert len(modelo[0]) == len(modelo[1]) and all(len(r) == 1 for r in modelo[2:])
    # Nenhuma fórmula usa vírgula como separador nem número com casa decimal: vale em qualquer configuração regional.
    assert not any("," in c or "1.5" in c for c in modelo[1][1:])


def test_valor_de_mercado_troca_de_cotacao_na_ordem_certa():
    """Digitada > do dia > fim de mês da CVM; o valor de mercado segue a cotação em uso, classe por classe."""
    got = json.loads(node(
        "import * as S from './store.js';"
        "const e = { tks: ['ABCD3', 'ABCD4'], tpl: 'g', q_on: 1000, q_pn: 3000, acoes: 4000, tes: 400, dl: 50, mino: 5, ebitda: 20, rec: 100, ebit: 10, llc: 8, plc: 40,"
        "  cot: [['ABCD3', 'ON', 10, '2026-11-30', 12], ['ABCD4', 'PN', 8, '2026-11-30', 30]] };"
        "const snap = () => { const v = S.valuation(e); return v && { cap: v.cap, ev: v.ev, src: v.src, manual: v.manual, dt: v.dt, t: v.t, recipe: v.recipe, evebitda: v.evebitda, px: S.quote(e, 'ABCD4').px, base: S.baseQuote(e, 'ABCD4').px }; };"
        "const out = [snap()];"
        "const t = Date.UTC(2026, 11, 29, 20, 0, 0);"
        "S.live.rows = new Map([['ABCD4', { px: 9, t, d: '2026-12-29', prev: 8.5, volavg: 1e6 }]]); S.live.last = t; out.push(snap());"
        "S.live.rows.set('ABCD3', { px: 11, t, d: '2026-12-29', prev: 11, volavg: 5e5 }); out.push(snap()); out.push(S.dayChange('ABCD4'));"
        "S.overrides.set('ABCD4', 7); out.push(snap());"
        "S.overrides.clear(); S.live.rows = new Map(); S.live.last = null; out.push(snap());"
        "console.log(JSON.stringify(out));"))
    cvm, misto, dia, variacao, digitada, de_volta = got
    fora = 1 - 400 / 4000  # fração fora da tesouraria
    assert cvm["src"] == "cvm" and cvm["cap"] == pytest.approx((10 * 1000 + 8 * 3000) * fora / 1e3)
    assert cvm["ev"] == pytest.approx(cvm["cap"] + 50 + 5) and cvm["evebitda"] == pytest.approx(cvm["ev"] / 20)
    assert misto["src"] == "misto" and misto["cap"] == pytest.approx((10 * 1000 + 9 * 3000) * fora / 1e3) and misto["t"] is None
    assert dia["src"] == "live" and dia["cap"] == pytest.approx((11 * 1000 + 9 * 3000) * fora / 1e3) and dia["dt"] == "2026-12-29" and dia["t"] is not None
    assert variacao == pytest.approx(9 / 8.5 - 1)
    assert digitada["src"] == "manual" and digitada["manual"] and digitada["px"] == 7 and digitada["base"] == 9
    assert digitada["cap"] == pytest.approx((11 * 1000 + 7 * 3000) * fora / 1e3)
    assert de_volta == cvm


def test_papel_sem_negociacao_regular_fica_fora_do_valor_de_mercado():
    """Um lote isolado de ordinárias a R$ 30 não avalia a classe: vale a preferencial, até alguém digitar outro preço (cot[7] = 1)."""
    got = json.loads(node(
        "import * as S from './store.js';"
        "const e = { tks: ['SHUL4', 'SHUL3'], tpl: 'g', q_on: 1000, q_pn: 3000, acoes: 4000, tes: 0, dl: 0, mino: 0, ebitda: 20, rec: 100, ebit: 10, llc: 8, plc: 40,"
        "  cot: [['SHUL4', 'PN', 4, '2026-12-29', 16, 0, 'b3', 0], ['SHUL3', 'ON', 30, '2026-10-27', 0, 0, 'b3', 1]], capr: [['SHUL4', 4000]], capx: 1 };"
        "const snap = () => { const v = S.valuation(e); return { cap: v.cap, approx: v.approx, recipe: v.recipe, fora: v.thinOut, usadas: v.thinUsed, src: v.src }; };"
        "const out = [snap()];"
        "S.overrides.set('SHUL3', 5); out.push(snap()); S.overrides.clear();"
        "const t = Date.UTC(2026, 11, 30, 15, 0, 0);"
        "S.live.rows = new Map([['SHUL3', { px: 30, t: Date.UTC(2026, 9, 27, 15), d: '2026-10-27', prev: 30, volavg: 1 }], ['SHUL4', { px: 4.1, t, d: '2026-12-30', prev: 4, volavg: 1e6 }]]);"
        "S.live.last = t; out.push(snap()); S.live.rows = new Map(); S.live.last = null;"
        "e.cot = [e.cot[1]]; e.capr = [['SHUL3', 4000]]; out.push(snap());"
        "console.log(JSON.stringify(out));"))
    base, digitada, do_dia, so_rara = got
    assert base["recipe"] == [["SHUL4", 4000]] and base["cap"] == pytest.approx(4 * 4000 / 1e3) and base["approx"] and base["fora"] == ["SHUL3"] and base["usadas"] == []
    # cotação digitada para a classe rara é escolha de quem digita: a classe volta à conta pela cotação digitada
    assert digitada["recipe"] == [["SHUL3", 1000], ["SHUL4", 3000]] and digitada["cap"] == pytest.approx((5 * 1000 + 4 * 3000) / 1e3) and digitada["fora"] == []
    # a marca é do papel, não da cotação: o "último negócio" do dia continua sendo o mesmo lote isolado
    assert do_dia["recipe"] == [["SHUL4", 4000]] and do_dia["cap"] == pytest.approx(4.1 * 4000 / 1e3) and do_dia["fora"] == ["SHUL3"] and do_dia["src"] == "live"
    # sem outra cotação, vale a rara, marcada
    assert so_rara["recipe"] == [["SHUL3", 4000]] and so_rara["approx"] and so_rara["usadas"] == ["SHUL3"] and so_rara["fora"] == []


def test_cotacao_anterior_ao_grupamento_multiplica_a_quantidade_anterior():
    """Grupamento de 10 para 1 já refletido na quantidade: a cotação de fim de mês ainda é da base antiga (cot[5] = 1)."""
    got = json.loads(node(
        "import * as S from './store.js';"
        "const e = { tks: ['ABCD3'], tpl: 'g', q_on: 1000, q_pn: 0, acoes: 1000, tes: 0, q_k: 10, dl: 0, mino: 0, ebitda: 20, rec: 100, ebit: 10, llc: null, plc: 40,"
        "  cot: [['ABCD3', 'ON', 2, '2026-11-30', 12, 1]] };"
        "const snap = () => { const v = S.valuation(e); return { cap: v.cap, pre: v.pre, recipe: v.recipe, pl: v.pl, pvp: v.pvp, src: v.src }; };"
        "const out = [snap()];"
        "const t = Date.UTC(2026, 11, 29, 20, 0, 0);"
        "S.live.rows = new Map([['ABCD3', { px: 21, t, d: '2026-12-29', prev: 20, volavg: 1e6 }]]); S.live.last = t; out.push(snap());"
        "S.live.rows.set('ABCD3', { px: 2.1, t, d: '2026-12-29', prev: 2, volavg: 1e6 }); out.push(snap());"
        "S.overrides.set('ABCD3', 19); out.push(snap());"
        "S.overrides.clear(); S.live.rows = new Map(); S.live.last = null;"
        "e.cot[0][5] = 0; out.push(snap());"
        "console.log(JSON.stringify(out));"))
    antiga, dia_nova, dia_antiga, digitada, sem_marca = got
    # 2,00 antes do grupamento × 10.000 ações de antes = o mesmo que 20,00 × 1.000 ações de hoje
    assert antiga["cap"] == pytest.approx(2 * 1000 * 10 / 1e3) and antiga["pre"] == ["ABCD3"] and antiga["recipe"] == [["ABCD3", 10000]]
    assert antiga["pl"] is None and antiga["pvp"] == pytest.approx(20 / 40)       # sem lucro dos controladores não há P/L
    assert dia_nova["cap"] == pytest.approx(21 * 1000 / 1e3) and dia_nova["pre"] == [] and dia_nova["src"] == "live"
    assert dia_antiga["cap"] == pytest.approx(2.1 * 10000 / 1e3) and dia_antiga["pre"] == ["ABCD3"]
    assert digitada["cap"] == pytest.approx(19 * 1000 / 1e3) and digitada["pre"] == []
    assert sem_marca["cap"] == pytest.approx(2 * 1000 / 1e3) and sem_marca["pre"] == []


def test_base_da_cotacao_tem_a_mesma_regra_na_pagina_e_no_pipeline():
    from pipeline.acoes import basis_factor
    cases = [(21, 2, 10), (2.1, 2, 10), (6.4, 2, 10), (6.2, 2, 10), (0.52, 5, 0.1), (4.8, 5, 0.1), (1.7, 5, 0.1),
             (3, 3, 1), (0, 2, 10), (2, 0, 10), (2, 2, 0), (None, 2, 10), (148.0, 1.02, 148.7), (1.3, 1.02, 148.7)]
    got = json.loads(node(
        "import { basisFactor } from './valor.js';"
        "const cases = JSON.parse(process.argv[1]);"
        "console.log(JSON.stringify(cases.map(([px, ref, k]) => basisFactor(px, ref, k))));", json.dumps(cases)))
    assert got == [basis_factor(*c) for c in cases]
    assert got[:5] == [1, 10, 1, 10, 1]
