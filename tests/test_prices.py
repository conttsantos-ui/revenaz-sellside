"""Preços: fechamento mensal pelas carteiras de fundos (CVM) e leitura dos arquivos COTAHIST da B3.

Os registros da B3 usados aqui são montados conforme o layout publicado pela bolsa; o teste garante
que leitura e montagem concordam, não substitui a conferência com um arquivo real."""
import datetime as dt
import tempfile
import unittest
import zipfile
from pathlib import Path

from pipeline import fundpx, prices


def linha(data, ticker, ult, bdi="02", mercado="010", maxima=None, minima=None, qtd=1000, fator=1):
    n = lambda v, w: str(int(round(v * 100))).zfill(w)
    s = "01" + data.replace("-", "") + bdi + ticker.ljust(12) + mercado + "NOME".ljust(12) + "ON".ljust(10) + "   " + "R$  "
    s += n(ult, 13) + n(maxima or ult, 13) + n(minima or ult, 13) + n(ult, 13) + n(ult, 13) + n(ult, 13) + n(ult, 13)
    s += "00010" + str(qtd).zfill(18) + n(ult * qtd / fator, 18)
    s += n(0, 13) + "0" + "99991231" + str(fator).zfill(7) + "0" * 13 + "BRXPTOACNOR0" + "100"
    assert len(s) == 245
    return s


class CotahistTest(unittest.TestCase):
    def test_registro_do_mercado_a_vista(self):
        r = prices.parse_line(linha("2026-12-28", "XPTO3", 12.34, maxima=12.5, minima=12.0, qtd=2000))
        self.assertEqual((r["d"], r["t"], r["bdi"]), ("2026-12-28", "XPTO3", "02"))
        self.assertEqual((r["c"], r["h"], r["l"]), (12.34, 12.5, 12.0))
        self.assertEqual((r["q"], r["v"]), (2000, 24680.0))

    def test_ignora_outros_mercados_e_cabecalho(self):
        self.assertIsNone(prices.parse_line(linha("2026-12-28", "XPTOA120", 0.5, bdi="78", mercado="070")))
        self.assertIsNone(prices.parse_line("00COTAHIST.2026BOVESPA 20261228".ljust(245)))
        self.assertIsNone(prices.parse_line("99COTAHIST.2026BOVESPA 2026122800000000123".ljust(245)))

    def test_fator_de_cotacao(self):
        r = prices.parse_line(linha("2026-12-28", "VELH4", 15.0, fator=1000))
        self.assertEqual(r["c"], 0.015)

    def _zip(self, pasta, nome, linhas):
        p = Path(pasta) / nome
        with zipfile.ZipFile(p, "w") as z:
            z.writestr(nome.replace(".ZIP", ".TXT"), "\n".join(linhas) + "\n")
        return p

    def test_anual_e_diario_nao_contam_o_pregao_duas_vezes(self):
        with tempfile.TemporaryDirectory() as d:
            anual = self._zip(d, "COTAHIST_A2026.ZIP", [linha("2026-12-23", "XPTO3", 10.0), linha("2026-12-28", "XPTO3", 11.0)])
            diario = self._zip(d, "COTAHIST_D29122026.ZIP", [linha("2026-12-28", "XPTO3", 11.0), linha("2026-12-29", "XPTO3", 12.1)])
            s = prices.load([anual, diario])
        self.assertEqual([x[0] for x in s["XPTO3"]], ["2026-12-23", "2026-12-28", "2026-12-29"])
        q = prices.summarize(s)[0]
        self.assertEqual((q["p"], q["d"], q["d1"], q["vn"]), (12.1, "2026-12-29", 10.0, 3))

    def test_serie_curta_nao_inventa_variacao_nem_faixa_de_52_semanas(self):
        q = prices.summarize({"XPTO3": [("2026-12-29", 12.1, 5e6, 12.3, 11.9)]})[0]
        self.assertEqual(set(q), {"t", "d", "p", "vol", "vn"})

    def test_serie_de_um_ano_traz_variacoes_e_faixa(self):
        d0 = dt.date(2025, 12, 1)
        s = [((d0 + dt.timedelta(days=7 * i)).isoformat(), 10.0 + i * 0.1, 1e6, 10.2 + i * 0.1, 9.9 + i * 0.1) for i in range(57)]
        q = prices.summarize({"XPTO3": s})[0]
        self.assertEqual(q["d"], "2026-12-28")
        self.assertIn("m12", q)
        self.assertAlmostEqual(q["hi"], 15.8)   # máxima do último pregão
        self.assertAlmostEqual(q["lo"], 10.3)   # mínima de 52 semanas atrás, não do começo da série
        self.assertNotIn("d1", q)               # o registro anterior é de uma semana antes, não do pregão anterior


class FundosTest(unittest.TestCase):
    def test_meses_fechados(self):
        self.assertEqual(fundpx.months_back(dt.date(2026, 12, 29), 3), ["202609", "202610", "202611"])
        self.assertEqual(fundpx.months_back(dt.date(2026, 1, 15), 2), ["202511", "202512"])

    def test_ultimo_pregao_do_mes(self):
        self.assertEqual(fundpx.last_session("202610"), "2026-10-30")                  # dia 31 é sábado
        self.assertEqual(fundpx.last_session("202612"), "2026-12-30")                  # a B3 não abre em 31/12
        self.assertEqual(fundpx.last_session("202605", {"2026-05-29"}), "2026-05-28")  # feriado na sexta

    def test_preco_so_sai_com_acordo_entre_os_fundos(self):
        self.assertIsNone(fundpx.consensus([]))
        self.assertEqual(fundpx.consensus([10.0]), 10.0)
        self.assertEqual(fundpx.consensus([10.0, 10.0, 10.0, 5.0]), 10.0)   # um fundo fora não muda a mediana
        self.assertIsNone(fundpx.consensus([10.0, 5.0]))                    # dois que discordam: sem preço
        self.assertIsNone(fundpx.consensus([10.0, 5.0, 7.0]))

    def test_le_o_bloco_de_acoes_do_arquivo_mensal(self):
        head = "TP_FUNDO_CLASSE;CNPJ_FUNDO_CLASSE;DENOM_SOCIAL;DT_COMPTC;TP_APLIC;TP_ATIVO;QT_POS_FINAL;VL_MERC_POS_FINAL;CD_ATIVO"
        linhas = [
            head,
            "FIF;1;A;2026-11-30;Ações;Ação ordinária;1000.000000;41830.00;PETR4",
            "FIF;2;B;2026-11-30;Ações;Ação ordinária;10.000000;418.30;petr4 ",
            "FIF;3;C;2026-11-30;Debêntures;Debênture simples;5.000000;5000.00;PETR16",
            "FIF;4;D;2026-11-30;Opções - Posições titulares;Opção de compra;100.000000;50.00;PETRA450",
            "FIF;5;E;2026-11-30;Ações;Ação ordinária;0.000000;0.00;VALE3",
            "FIF;6;F;2026-11-30;Certificado ou recibo de depósito de valores mobiliários;Certificado de depósito de ações;200.000000;5500.00;SANB11",
        ]
        with tempfile.TemporaryDirectory() as d:
            p = Path(d) / "cda_fi_202611.zip"
            with zipfile.ZipFile(p, "w") as z:
                z.writestr("cda_fi_BLC_4_202611.csv", "\n".join(linhas).encode("latin-1"))
                z.writestr("cda_fi_BLC_1_202611.csv", head + "\nFIF;9;Z;2026-11-30;Ações;x;1;999;XXXX3\n")
            got = fundpx.read_month(p)
        self.assertEqual({k: [round(x, 2) for x in v] for k, v in got.items()}, {"PETR4": [41.83, 41.83], "SANB11": [27.5]})

    FPX = {
        "months": ["2026-08", "2026-09", "2026-10", "2026-11"],
        "dates": ["2026-08-31", "2026-09-30", "2026-10-30", "2026-11-30"],
        "px": {
            "XPTO3": {"h": [10.0, 11.0, 12.0, 15.0], "n": 20},
            "XPTO4": {"h": [9.0, None, None, None], "n": 2},
            "GRUP3": {"h": [0.05, 0.04, 0.04, 6.0], "n": 5},
            "VELH3": {"h": [3.0, 3.3, None, None], "n": 1},
        },
    }
    COS = [{"cd": 1, "t": ["XPTO3", "XPTO4"]}, {"cd": 2, "t": ["GRUP3"]}, {"cd": 3, "t": ["VELH3"]}, {"cd": 4}]

    def _merge(self, insiders=(), splits=None):
        return {(r["cd"], r["a"]): r for r in fundpx.merge(self.COS, self.FPX, list(insiders), splits)}

    def test_preco_do_ultimo_mes_leva_variacoes(self):
        r = self._merge()[(1, "ON")]
        self.assertEqual((r["p"], r["d"], r["s"], r["t"]), (15.0, "2026-11-30", "F", "XPTO3"))
        self.assertEqual((r["m1"], r["m3"]), (25.0, 50.0))
        self.assertNotIn("m12", r)   # a série não chega a 12 meses

    def test_fica_o_preco_mais_recente_entre_fundos_e_insiders(self):
        ins = [{"cd": 1, "a": "ON", "d": "2026-03-01", "p": 7.0}, {"cd": 3, "a": "ON", "d": "2026-10-20", "p": 3.5}, {"cd": 4, "a": "ON", "d": "2026-11-10", "p": 1.0}]
        got = self._merge(ins)
        self.assertEqual((got[(1, "ON")]["p"], got[(1, "ON")]["s"]), (15.0, "F"))   # fundos de novembro ganham do insider de março
        self.assertEqual((got[(3, "ON")]["p"], got[(3, "ON")]["s"]), (3.5, "I"))    # insider de outubro ganha dos fundos de setembro
        self.assertEqual(got[(3, "ON")]["h"], [3.0, 3.3, None, None])               # a série continua disponível para o gráfico
        self.assertNotIn("m1", got[(3, "ON")])
        self.assertEqual(got[(4, "ON")]["s"], "I")                                   # sem ticker: só o preço de insider

    def test_grupamento_nao_vira_alta(self):
        r = self._merge()[(2, "ON")]
        self.assertEqual((r["p"], r.get("bk")), (6.0, "2026-11-30"))
        self.assertNotIn("m1", r)
        self.assertNotIn("m3", r)

    def test_documento_de_grupamento_suspende_a_variacao(self):
        r = self._merge(splits={1: "2026-10-05"})[(1, "ON")]
        self.assertEqual(r["sp"], "2026-10-05")
        self.assertNotIn("m1", r)
        self.assertNotIn("m3", r)
        antigo = self._merge(splits={1: "2025-01-10"})[(1, "ON")]
        self.assertEqual(antigo["m1"], 25.0)
        self.assertNotIn("sp", antigo)


class DocumentoDeGrupamentoTest(unittest.TestCase):
    def test_so_conta_o_que_muda_o_preco_por_acao(self):
        from pipeline.classify import changes_share_base as f
        for s in ("Grupamento de Ações", "Resultado de Leilão de frações após grupamento", "Desdobramento das ações ordinárias",
                  "Desdobramento de Units", "Leilão de Frações de Ações Oriundas de Bonificação", "Stock split"):
            self.assertTrue(f(s), s)
        for s in ("Desdobramento da Ação de Indenização movida pela Litel", "Prorrogação do Reenquadramento da Cotação das Ações Ordinárias",
                  "Leilão das frações de ações resultantes da incorporação da EMAE", "Cotação Mínima",
                  "Aumento do Capital Social mediante Capitalização de Reservas de Lucros sem bonificação de ações"):
            self.assertFalse(f(s), s)


if __name__ == "__main__":
    unittest.main()
