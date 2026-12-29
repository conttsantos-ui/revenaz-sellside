"""Exemplos reais de assuntos de documentos da CVM e a categoria esperada."""
import unittest

from pipeline.classify import classify, importance

FR = ("Fato Relevante", "", "")
CM = ("Comunicado ao Mercado", "Outros Comunicados Não Considerados Fatos Relevantes", "")
AGE = ("Assembleia", "AGE", "Edital de Convocação")

CASES = [
    # (documento, assunto, categoria principal esperada)
    (FR, "Assinatura de Contrato de Compra e Venda de ações (SPA) da SWT", "MNA"),
    (FR, "Proposta Não Vinculante para Aquisição do Controle Acionário", "MNA"),
    (FR, "Alienação de SPE voltada ao desenvolvimento de data center", "MNA"),
    (FR, "Lançamento da Oferta Pública de Ações", None),  # ambíguo: decidido pelo contexto em events.py
    (FR, "Resultado do Leilão da Oferta Pública de Aquisição de Ações", "OPA"),
    (FR, "Não realização do leilão da OPA voluntária parcial", "OPA"),
    (CM, "1ª Liquidação Aquisição Supervenientes", "OPA"),
    (("Aviso aos Acionistas", "Outros avisos", ""), "Início do Período de Aquisição de Ações Remanescentes", "OPA"),
    (AGE, "Deliberar sobre a dispensa da obrigação de realização de OPA", "OPA"),
    (FR, "Procedimento de Oferta Pública de Aquisição de Títulos Emitidos por Lupatech Finance Limited", "DEBT"),
    (FR, "Cancelamento de registro de companhia aberta", "DELIST"),
    (FR, "Cancelamento de listagem na B3", "DELIST"),
    (FR, "Cancelamento do registro perante a SEC", "REORG"),
    (FR, "Deslistagem das ADRs da NYSE", "REORG"),
    (FR, "Implementação do Plano de Recuperação Extrajudicial", "DISTRESS"),
    (FR, "Edital de Alienação Judicial da UPI Tahto", "DISTRESS"),
    (FR, "Pedido de convocação de AGE", "ACTIV"),
    (CM, "Notícia Veiculada na Mídia", "RUMOR"),
    (FR, "Programa de Recompra de Ações", "BUYBACK"),
    (FR, "Aquisição de Ações de Emissão da Própria Companhia", "BUYBACK"),
    (FR, "Operação de venda de carteira pró-soluto, a ser realizada no âmbito de operação de securitização", "DEBT"),
    (FR, "Reorganização Societária - Incorporação, Cisão ou Fusão da Companhia", "REORG"),
    (FR, "Grupamento de ações", "SPLIT"),
]

NOT_MNA = [
    "Programa Executivo de Opções de Compra de Ações",
    "Alienação fiduciária de ações em garantia",
    "Contrato de compra e venda de energia",
    "Aquisição de aeronaves KC-390",
    "Leilão de frações de ações",
]


class ClassifyTest(unittest.TestCase):
    def test_main_category(self):
        for doc, subject, want in CASES:
            cats, _ = classify(*doc, subject)
            if want is None:
                self.assertNotEqual(cats[0], "OPA", subject)
            else:
                self.assertEqual(cats[0], want, f"{subject!r} -> {cats}")

    def test_not_mna(self):
        for subject in NOT_MNA:
            cats, _ = classify(*FR, subject)
            self.assertNotIn("MNA", cats, subject)

    def test_document_type_decides(self):
        self.assertEqual(classify("Acordo de Acionistas", "", "", "")[0][0], "CTRL")
        self.assertEqual(classify("Comunicado ao Mercado", "Mudança de Auditor", "", "")[0][0], "ACCT")
        cats, flags = classify("Comunicado ao Mercado", "Aquisição/Alienação de Participação Acionária (art. 12 da Res. CVM 44)", "", "")
        self.assertEqual(cats[0], "STAKE")

    def test_flags(self):
        _, f = classify(*FR, "Exercício do direito de recesso na incorporação de ações")
        self.assertIn("recesso", f)
        _, f = classify(*FR, "Pagamento de dividendos extraordinários")
        self.assertIn("extraordinario", f)
        _, f = classify(*AGE, "Assembleia Geral Extraordinária para eleição de conselheiro")
        self.assertNotIn("extraordinario", f)
        _, f = classify(*AGE, "Dispensa prévia da obrigação de realização de oferta pública de aquisição de ações por atingimento de participação relevante")
        self.assertIn("pilula", f)

    def test_importance(self):
        self.assertEqual(importance("FR", ["MNA"], []), 3)
        self.assertEqual(importance("CM", ["MGMT"], []), 1)
        self.assertEqual(importance("AV", ["PAYOUT"], ["extraordinario"]), 2)


if __name__ == "__main__":
    unittest.main()
