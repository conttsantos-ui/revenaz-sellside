"""Leitores de formato fixo, nomes e textos."""
import unittest

from pipeline import prices, sectors
from pipeline.cade import split_parties
from pipeline.common import fix_text
from pipeline.events import clean_subject, decaps
from pipeline.match import Matcher, core


def cotahist_line(date="20261228", bdi="02", ticker="PETR4", market="010", open_=3812, high=3850, low=3790, close=3841, trades=41234, qty=31250000, volume=119876543210):
    """Monta uma linha do COTAHIST (245 colunas) com os campos que o leitor usa."""
    s = "01" + date + bdi + ticker.ljust(12) + market + "PETROBRAS".ljust(12) + "PN      N2".ljust(10) + "   " + "R$  "
    s += f"{open_:013d}{high:013d}{low:013d}{close:013d}{close:013d}{close:013d}{close:013d}"
    s += f"{trades:05d}{qty:018d}{volume:018d}"
    return s.ljust(245)


class CotahistTest(unittest.TestCase):
    def test_parse_line(self):
        r = prices.parse_line(cotahist_line())
        self.assertIsNotNone(r)
        self.assertEqual(r["t"], "PETR4")
        self.assertEqual(r["d"], "2026-12-28")
        self.assertAlmostEqual(r["c"], 38.41)
        self.assertAlmostEqual(r["o"], 38.12)
        self.assertEqual(r["n"], 41234)
        self.assertAlmostEqual(r["v"], 1198765432.10)

    def test_ignores_other_records_and_markets(self):
        self.assertIsNone(prices.parse_line("00COTAHIST.2026BOVESPA 20261228".ljust(245)))
        self.assertIsNone(prices.parse_line(cotahist_line(market="070")))  # opções


class TextTest(unittest.TestCase):
    def test_fix_text(self):
        self.assertEqual(fix_text("Aquisic¸a~o Ligga"), "Aquisição Ligga")
        self.assertEqual(fix_text("Rating S&amp;P"), "Rating S&P")

    def test_decaps(self):
        self.assertEqual(decaps("SUSPENSÃO DA ASSEMBLEIA GERAL DE CREDORES"), "Suspensão da assembleia geral de credores")
        self.assertEqual(decaps("Fato relevante normal"), "Fato relevante normal")
        self.assertIn("OPA", decaps("RESULTADO DO LEILÃO DA OPA DA COMPANHIA"))

    def test_clean_subject(self):
        self.assertEqual(clean_subject("Fato Relevante - Aquisição da XPTO||Conclusão"), "Aquisição da XPTO; Conclusão")


class MatchTest(unittest.TestCase):
    COS = [
        {"cd": 1, "n": "Petróleo Brasileiro S.A. - Petrobras", "nc": "Petrobras", "t": ["PETR3", "PETR4"]},
        {"cd": 2, "n": "Vale S.A.", "t": ["VALE3"]},
        {"cd": 3, "n": "Kepler Weber SA", "t": ["KEPL3"]},
        {"cd": 4, "n": "Equatorial S.A.", "nc": "Equatorial Energia", "t": ["EQTL3"]},
    ]

    def test_core(self):
        self.assertEqual(core("Kepler Weber S.A."), ("kepler", "weber"))
        self.assertEqual(core("Companhia Siderúrgica Nacional"), ("siderurgica", "nacional"))

    def test_find(self):
        m = Matcher(self.COS, big={1})
        self.assertEqual(m.find("Petrobras Transporte S.A. - Transpetro")["cd"], 1)
        self.assertIsNone(Matcher(self.COS).find("Petrobras Transporte S.A."))  # sem a lista de grandes, uma palavra não vale
        self.assertIsNone(m.find("Vale Participações Ltda."))  # limitada de mesmo nome não é a companhia aberta
        m2 = Matcher([{"cd": 5, "n": "Lojas Renner SA", "nc": "Renner", "t": ["LREN3"]},
                      {"cd": 6, "n": "Parana Banco S.A.", "nc": "Parana"},
                      {"cd": 7, "n": "Energisa SA", "t": ["ENGI11"]}], big={5, 6, 7})
        self.assertIsNone(m2.find("Renner Herrmann S.A."))       # tintas, não a varejista
        self.assertIsNone(m2.find("Paraná Xisto S.A."))
        self.assertEqual(m2.find("Lojas Renner S.A.")["cd"], 5)
        self.assertEqual(m2.find("Energisa Distribuição de Gás S.A.")["cd"], 7)
        self.assertEqual(m.find("Vale S.A.")["cd"], 2)
        self.assertIsNone(m.find("Vale Verde Empreendimentos Agrícolas Ltda."))  # palavra comum não basta
        self.assertEqual(m.find("Kepler Weber Industrial S.A.")["cd"], 3)
        self.assertIsNone(m.find("Fundo de Investimento em Participações XYZ"))


class CadeTest(unittest.TestCase):
    def test_split_parties(self):
        ps = split_parties("Alfa Participações S.A., Beta Energia Ltda. e Gama Holding Inc.")
        self.assertEqual(len(ps), 3)
        self.assertTrue(ps[0].startswith("Alfa"))

    def test_sectors(self):
        self.assertEqual(sectors.cnae_label("6110-8/01"), "Telecomunicações")
        self.assertEqual(sectors.cnae_macro("47.11-3"), "Comércio")
        self.assertIsNone(sectors.cnae_macro(None))


if __name__ == "__main__":
    unittest.main()
