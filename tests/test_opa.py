import os
import unittest

from pipeline import opa


def ev(d, s, k="FR", f=None):
    e = {"d": d, "cd": 1, "k": k, "c": ["OPA"], "s": s, "i": 3}
    if f:
        e["f"] = f
    return e


class PutWindowTest(unittest.TestCase):
    """Depois do leilão, o caso só fica aberto enquanto a janela de venda ao ofertante pode estar valendo."""

    def setUp(self):
        self._old = os.environ.get("RVZ_TODAY")

    def tearDown(self):
        if self._old is None:
            os.environ.pop("RVZ_TODAY", None)
        else:
            os.environ["RVZ_TODAY"] = self._old

    def status(self, today, events):
        os.environ["RVZ_TODAY"] = today
        cases = opa.build(events, read_docs=False)
        self.assertEqual(len(cases), 1)
        return cases[0]

    BASE = [
        ev("2026-07-31", "Oferta Pública de Aquisição de Ações"),
        ev("2026-10-23", "", k="OPA"),
        ev("2026-11-16", "Resultado do Leilão da Oferta Pública de Aquisição de Ações"),
        ev("2026-11-16", "Início do Período de Aquisição de Ações Remanescentes", k="AV"),
    ]

    def test_open_inside_30_days(self):
        c = self.status("2026-12-01", self.BASE)
        self.assertEqual(c["st"], "POS")
        self.assertEqual(c["pf"], "2026-12-16")

    def test_closed_after_30_days(self):
        self.assertEqual(self.status("2026-12-29", self.BASE)["st"], "ENC")

    def test_result_of_put_closes(self):
        events = self.BASE + [ev("2026-11-30", "Resultado da Opção de Venda da OPA", k="CM")]
        self.assertEqual(self.status("2026-12-01", events)["st"], "ENC")

    def test_old_rule_three_months(self):
        events = [
            ev("2025-03-10", "Oferta Pública de Aquisição de Ações"),
            ev("2025-06-02", "", k="OPA"),
            ev("2025-07-01", "Resultado do Leilão da OPA"),
            ev("2025-07-01", "Aquisições Supervenientes", k="AV", f=["superveniente"]),
        ]
        self.assertEqual(self.status("2025-09-15", events)["st"], "POS")
        self.assertEqual(self.status("2025-10-15", events)["st"], "ENC")


if __name__ == "__main__":
    unittest.main()
