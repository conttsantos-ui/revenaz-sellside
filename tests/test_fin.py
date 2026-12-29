"""Padronização das demonstrações em um warehouse de mentira: lucro dos controladores, troca de visão e escala."""
from __future__ import annotations

from datetime import date as D

import duckdb
import pytest

from pipeline import fin

Q_END = {1: (3, 31), 2: (6, 30), 3: (9, 30)}


class Books:
    """Monta as linhas dos arquivos de demonstrações (como a carga os deixa) e os de escala (valores brutos)."""

    def __init__(self):
        self.fin, self.esc = [], []

    def filing(self, cd, doc, dt, views, *, scale="MIL", prev=None, dt_prev=None):
        """views = {visão: (ativo, [(dt_ini, receita, lucro, lucro_controlador, lucro_minoritarios, lpa)])}"""
        k = 0.001 if scale == "UNIDADE" else 1          # a carga divide por mil o que vem declarado em reais
        for consol, (ativo, periods) in views.items():
            con = consol == "con"
            rows = [("BPA", None, "1", "Ativo Total", ativo), ("BPP", None, "2", "Passivo Total", ativo),
                    ("BPP", None, "2.03", "Patrimônio Líquido Consolidado" if con else "Patrimônio Líquido", ativo / 2)]
            for ini, receita, lucro, lucro_c, lucro_m, lpa in periods:
                rows += [("DRE", ini, "3.01", "Receita de Venda de Bens e/ou Serviços", receita),
                         ("DRE", ini, "3.11", "Lucro/Prejuízo Consolidado do Período" if con else "Lucro/Prejuízo do Período", lucro)]
                if con:
                    rows += [("DRE", ini, "3.11.01", "Atribuído a Sócios da Empresa Controladora", lucro_c),
                             ("DRE", ini, "3.11.02", "Atribuído a Sócios Não Controladores", lucro_m)]
                if lpa is not None:
                    rows.append(("DRE", ini, "3.99.01.01", "ON", lpa))
            self.fin += [(cd, doc, consol, stmt, dt, ini, dt, conta, ds, vl * k, True) for stmt, ini, conta, ds, vl in rows]
            self.esc.append((cd, doc, consol, dt, 1, scale, float(ativo), (prev or {}).get(consol), dt_prev))

    def year(self, cd, year, *, view, ativo, receita, lucro, split=lambda q: (None, None), both=False, prev=None, annual=True):
        """Três ITR e (se annual) a DFP de um exercício com trimestres iguais. ``split(q)`` = (controladores, minoritários)
        do trimestre q (4 = exercício); ``both`` acrescenta a visão individual, 10% menor."""
        jan1 = D(year, 1, 1)
        def views(n, ini_q, q):
            c, m = split(q)
            acc_c, acc_m = (None if c is None else c * n), (None if m is None else m * n)
            periods = [(jan1, receita * n, lucro * n, acc_c or 0, acc_m or 0, None)]
            if ini_q != jan1:
                periods.append((ini_q, receita, lucro, c or 0, m or 0, None))
            out = {view: (ativo, periods)}
            if both:
                out["ind"] = (ativo * 0.9, [(i, r * 0.9, l, 0, 0, None) for i, r, l, *_ in periods])
            return out
        for q, (m, d) in Q_END.items():
            self.filing(cd, "ITR", D(year, m, d), views(q, D(year, m - 2, 1), q), prev=prev, dt_prev=D(year - 1, 12, 31))
        if annual:
            self.filing(cd, "DFP", D(year, 12, 31), views(4, jan1, 4), prev=prev, dt_prev=D(year - 1, 12, 31))

    def write(self, folder):
        con = duckdb.connect()
        con.execute("""CREATE TABLE f (cd_cvm INTEGER, doc VARCHAR, consol VARCHAR, stmt VARCHAR, dt_refer DATE, dt_ini DATE,
                       dt_fim DATE, cd_conta VARCHAR, ds_conta VARCHAR, vl DOUBLE, fixed BOOLEAN)""")
        con.executemany("INSERT INTO f VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)", self.fin)
        con.execute("""CREATE TABLE e (cd_cvm INTEGER, doc VARCHAR, consol VARCHAR, dt_refer DATE, versao INTEGER, escala VARCHAR,
                       ativo DOUBLE, ativo_ant DOUBLE, dt_ant DATE)""")
        con.executemany("INSERT INTO e VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)", self.esc)
        for doc in ("DFP", "ITR"):
            con.execute(f"COPY (SELECT * FROM f WHERE doc = '{doc}') TO '{folder}/{doc.lower()}_2025.parquet' (FORMAT parquet)")
            con.execute(f"COPY (SELECT * FROM e WHERE doc = '{doc}') TO '{folder}/esc_{doc.lower()}_2025.parquet' (FORMAT parquet)")


@pytest.fixture()
def built(tmp_path, monkeypatch):
    def run(books: Books) -> duckdb.DuckDBPyConnection:
        folder = tmp_path / "cvm" / "fin"
        folder.mkdir(parents=True)
        books.write(folder)
        monkeypatch.setattr(fin, "FIN_GLOB", str(folder))
        con = duckdb.connect()
        fin.build(con)
        return con
    return run


def ltm(con, cd):
    cols = "base, dt_fim, consol, visoes, receita, lucro_liquido, lucro_controlador"
    return dict(zip(cols.split(", "), con.execute(f"SELECT {cols} FROM fin_ltm WHERE cd_cvm = {cd}").fetchone()))


def test_companhia_que_passa_a_consolidar_continua_com_os_ultimos_12_meses(built):
    b = Books()
    # 2025 só individual; em 2026 a companhia apresenta consolidado pela primeira vez, sem comparativo consolidado.
    b.year(1, 2025, view="ind", ativo=1_000, receita=100, lucro=10)
    b.year(1, 2026, view="con", ativo=1_050, receita=110, lucro=12, split=lambda q: (9, 3), both=True,
           prev={"con": 0.0, "ind": 1_000.0}, annual=False)
    r = ltm(built(b), 1)
    assert (r["base"], r["dt_fim"], r["consol"], r["visoes"]) == ("LTM", D(2026, 9, 30), "con", 2)
    assert r["receita"] == 100 + 3 * 110 and r["lucro_liquido"] == 10 + 3 * 12
    assert r["lucro_controlador"] == 10 + 3 * 9            # no trimestre individual, o lucro é todo dos controladores


def test_troca_de_visao_sem_prova_de_que_a_empresa_e_a_mesma_fica_no_exercicio(built):
    b = Books()
    b.year(3, 2025, view="ind", ativo=1_000, receita=100, lucro=10)
    # O consolidado de 2026 traz comparativo de 2025 com o dobro do ativo individual: já havia controladas antes.
    b.year(3, 2026, view="con", ativo=2_100, receita=250, lucro=12, split=lambda q: (9, 3), both=True,
           prev={"con": 2_000.0, "ind": 1_000.0}, annual=False)
    r = ltm(built(b), 3)
    assert (r["base"], r["dt_fim"], r["consol"]) == ("Exercício", D(2025, 12, 31), "ind") and r["receita"] == 400


def test_lucro_dos_controladores_zerado_na_entrega_e_nao_informado(built):
    b = Books()
    # Em 2025 a companhia preenche a divisão do lucro até o 2º trimestre; depois entrega a linha zerada.
    b.year(2, 2025, view="con", ativo=5_000, receita=300, lucro=40, split=lambda q: (30, 10) if q <= 2 else (None, None))
    b.year(2, 2026, view="con", ativo=5_200, receita=320, lucro=50, split=lambda q: (35, 15) if q == 1 else (None, None),
           prev={"con": 5_000.0}, annual=False)
    con = built(b)
    r = ltm(con, 2)
    assert (r["base"], r["visoes"]) == ("LTM", 1) and r["lucro_liquido"] == 40 + 3 * 50
    assert r["lucro_controlador"] is None                  # antes: soma parcial dos trimestres preenchidos
    tri = dict(con.execute("SELECT dt_fim, lucro_controlador FROM fin_tri WHERE cd_cvm = 2").fetchall())
    assert tri[D(2025, 6, 30)] == 30 and tri[D(2026, 3, 31)] == 35
    assert tri[D(2025, 9, 30)] is None and tri[D(2025, 12, 31)] is None and tri[D(2026, 9, 30)] is None
    assert con.execute("SELECT lucro_controlador FROM fin_anual WHERE cd_cvm = 2").fetchone()[0] is None


def test_entrega_com_escala_declarada_errada_volta_ao_lugar(built):
    b = Books()
    b.filing(4, "DFP", D(2024, 12, 31), {"con": (500_000, [(D(2024, 1, 1), 90_000, 9_000, 9_000, 0, 1.10)])})
    # 2025 declara "reais" com números em milhares: a carga divide por mil; o comparativo denuncia.
    b.filing(4, "DFP", D(2025, 12, 31), {"con": (530_000, [(D(2025, 1, 1), 95_000, 9_500, 9_500, 0, 1.23)])},
             scale="UNIDADE", prev={"con": 500_000.0}, dt_prev=D(2024, 12, 31))
    con = built(b)
    assert con.execute("SELECT doc, dt_refer, unidade, expoente FROM fin_escala WHERE expoente <> 0").fetchall() == [
        ("DFP", D(2025, 12, 31), True, 1)]
    anual = con.execute("SELECT dt_fim, ativo_total, receita, lucro_liquido FROM fin_anual WHERE cd_cvm = 4 ORDER BY 1").fetchall()
    assert anual == [(D(2024, 12, 31), 500_000, 90_000, 9_000), (D(2025, 12, 31), pytest.approx(530_000), pytest.approx(95_000), pytest.approx(9_500))]
    # O lucro por ação é sempre em reais por ação: não leva a correção de escala, só volta ao valor entregue.
    lpa = con.execute("SELECT vl FROM fin_raw WHERE cd_cvm = 4 AND cd_conta = '3.99.01.01' ORDER BY dt_refer").fetchall()
    assert [round(v, 4) for v, in lpa] == [1.10, 1.23]


def test_inicio_do_exercicio_declarado_errado_no_dfp_segue_o_exercicio_anterior(built):
    b = Books()
    b.year(5, 2024, view="con", ativo=900, receita=80, lucro=8, split=lambda q: (8, 0))
    # 2025: os três ITR dizem que o exercício começou em 01/01; o DFP declara 01/12 (um mês), com números do ano.
    b.year(5, 2025, view="con", ativo=1_000, receita=100, lucro=10, split=lambda q: (10, 0), annual=False, prev={"con": 900.0})
    b.filing(5, "DFP", D(2025, 12, 31), {"con": (1_000, [(D(2025, 12, 1), 400, 40, 40, 0, None)])},
             prev={"con": 900.0}, dt_prev=D(2024, 12, 31))
    b.year(5, 2026, view="con", ativo=1_100, receita=120, lucro=12, split=lambda q: (12, 0), annual=False, prev={"con": 1_000.0})
    # Exercício curto de verdade (companhia constituída em maio, sem DFP um ano antes): fica como foi declarado.
    b.filing(6, "ITR", D(2025, 9, 30), {"ind": (50, [(D(2025, 5, 20), 30, 3, 0, 0, None), (D(2025, 7, 1), 20, 2, 0, 0, None)])})
    b.filing(6, "DFP", D(2025, 12, 31), {"ind": (60, [(D(2025, 5, 20), 55, 6, 0, 0, None)])})
    # Exercício encerrado em fevereiro, depois de um ano bissexto: um dia de diferença é calendário, não erro.
    b.filing(7, "DFP", D(2024, 2, 28), {"ind": (70, [(D(2023, 3, 1), 90, 9, 0, 0, None)])})
    b.filing(7, "DFP", D(2025, 2, 28), {"ind": (75, [(D(2024, 3, 1), 95, 9, 0, 0, None)])})
    con = built(b)
    assert con.execute("SELECT cd_cvm, dt_refer, declarado, dt_ini, regra FROM fin_periodo").fetchall() == [
        (5, D(2025, 12, 31), D(2025, 12, 1), D(2025, 1, 1), "anterior")]
    assert con.execute("SELECT meses FROM fin_anual WHERE cd_cvm = 5 ORDER BY dt_fim").fetchall() == [(12,), (12,)]
    assert con.execute("SELECT meses FROM fin_anual WHERE cd_cvm = 6").fetchall() == [(7,)]
    # com o exercício no lugar, o 4º trimestre de 2025 existe e os doze meses fecham em set/2026
    r = ltm(con, 5)
    assert (r["base"], r["dt_fim"]) == ("LTM", D(2026, 9, 30)) and r["receita"] == 100 + 3 * 120
    tri = dict(con.execute("SELECT dt_fim, receita FROM fin_tri WHERE cd_cvm = 5").fetchall())
    assert tri[D(2025, 12, 31)] == 400 - 300
