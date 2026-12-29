"""Séries do Banco Central no módulo macro: janelas de consulta, leitura, fim de mês, soma móvel e carga."""
import datetime as dt
import json

import duckdb
import pytest

from pipeline import export, macro

D = dt.date


@pytest.fixture()
def con():
    c = duckdb.connect()
    yield c
    c.close()


@pytest.fixture()
def raw(tmp_path, monkeypatch):
    """Pasta de brutos vazia no lugar de data/raw/macro; a saída do export também vai para lá."""
    monkeypatch.setattr(macro, "RAW", tmp_path / "raw")
    monkeypatch.setattr(export, "OUT", tmp_path / "out")
    (tmp_path / "raw").mkdir()
    return tmp_path / "raw"


def grava(raw, codigo, ate, obs):
    linhas = [{"data": dia.strftime("%d/%m/%Y"), "valor": str(valor)} for dia, valor in obs]
    (raw / f"bcb_{codigo}.json").write_text(json.dumps({"codigo": codigo, "ate": ate.isoformat(), "obs": linhas}))


# --------------------------------------------------------------------------- funções puras


def test_janelas_cobrem_o_periodo_sem_passar_de_dez_anos():
    js = macro.janelas(D(2010, 1, 1), D(2026, 12, 29))
    assert js == [(D(2010, 1, 1), D(2019, 12, 31)), (D(2020, 1, 1), D(2026, 12, 29))]
    for ini, fim in js:
        assert fim < ini.replace(year=ini.year + 10)


def test_janelas_periodo_curto_e_bissexto():
    assert macro.janelas(D(2024, 3, 1), D(2026, 12, 29)) == [(D(2024, 3, 1), D(2026, 12, 29))]
    js = macro.janelas(D(2012, 2, 29), D(2023, 1, 10))
    assert js[0] == (D(2012, 2, 29), D(2022, 2, 27)) and js[1] == (D(2022, 2, 28), D(2023, 1, 10))
    assert macro.janelas(D(2026, 1, 2), D(2026, 1, 1)) == []


def test_ler_sgs_ordena_e_ignora_linhas_sem_valor():
    linhas = [{"data": "02/01/2024", "valor": "4.8910"}, {"data": "29/12/2023", "valor": "4.8413"},
              {"data": "03/01/2024", "valor": ""}, {"data": "data ruim", "valor": "1"}, {"valor": "2"}]
    assert macro.ler_sgs(linhas) == [(D(2023, 12, 29), 4.8413), (D(2024, 1, 2), 4.891)]


def test_fim_de_mes_fica_com_a_ultima_observacao_e_corta_o_futuro():
    obs = [(D(2026, 11, 27), 5.50), (D(2026, 11, 30), 5.55), (D(2026, 12, 28), 5.67),
           (D(2026, 12, 30), 9.99), (D(2027, 1, 27), 9.99)]      # meta da Selic vem com datas futuras
    assert macro.fim_de_mes(obs, D(2026, 12, 29)) == [(D(2026, 11, 1), 5.55), (D(2026, 12, 1), 5.67)]


def test_soma_movel_so_onde_os_meses_sao_consecutivos():
    meses = [(D(2025, m, 1), 10.0) for m in range(1, 13)] + [(D(2026, 1, 1), 22.0), (D(2026, 3, 1), 5.0)]
    soma = macro.soma_movel(meses)
    assert soma[0] == (D(2025, 12, 1), 120.0)
    assert soma[1] == (D(2026, 1, 1), 132.0)
    assert len(soma) == 2                                            # falta fev/26: mar/26 não fecha 12 meses
    assert macro.soma_movel(meses[:11]) == []


# --------------------------------------------------------------------------- download


class Resposta:
    def __init__(self, status, corpo):
        self.status_code, self._corpo = status, corpo
        self.text = corpo if isinstance(corpo, str) else json.dumps(corpo)

    def json(self):
        if isinstance(self._corpo, str):
            raise ValueError("não é JSON")
        return self._corpo


class Sessao:
    """Devolve as respostas na ordem e guarda os parâmetros de cada chamada."""

    def __init__(self, respostas):
        self.respostas, self.chamadas = list(respostas), []

    def get(self, url, params=None, timeout=None):
        self.chamadas.append((url, params))
        return self.respostas.pop(0)


VAZIO = Resposta(404, '{"erro":{"statusCode":404,"detail":"SGSNegocioException: Value(s) not found"}}')


@pytest.fixture()
def sem_espera(monkeypatch):
    monkeypatch.setattr(macro.time, "sleep", lambda s: None)


def usa(monkeypatch, respostas):
    sessao = Sessao(respostas)
    monkeypatch.setattr(macro, "session", lambda: sessao)
    return sessao


def test_serie_diaria_vai_em_janelas_de_dez_anos(monkeypatch, sem_espera):
    s = usa(monkeypatch, [Resposta(200, [{"data": "04/01/2010", "valor": "1.72"}]),
                          Resposta(200, [{"data": "28/12/2026", "valor": "5.67"}])])
    obs = macro._baixa_sgs(1, D(2026, 12, 29), diaria=True)
    assert [o["valor"] for o in obs] == ["1.72", "5.67"]
    assert [c[1]["dataInicial"] for c in s.chamadas] == ["01/01/2010", "01/01/2020"]
    assert [c[1]["dataFinal"] for c in s.chamadas] == ["31/12/2019", "29/12/2026"]
    assert s.chamadas[0][0].endswith("bcdata.sgs.1/dados")


def test_serie_mensal_vai_numa_consulta_so(monkeypatch, sem_espera):
    s = usa(monkeypatch, [Resposta(200, [{"data": "01/11/2026", "valor": "11270.5"}])])
    assert len(macro._baixa_sgs(22885, D(2026, 12, 29), diaria=False)) == 1
    assert len(s.chamadas) == 1 and s.chamadas[0][1]["dataInicial"] == "01/01/2010"


def test_janela_sem_observacoes_nao_derruba_a_serie(monkeypatch, sem_espera):
    usa(monkeypatch, [VAZIO, Resposta(200, [{"data": "28/12/2026", "valor": "6.05"}])])
    assert len(macro._baixa_sgs(21619, D(2026, 12, 29), diaria=True)) == 1


def test_recusa_passageira_tem_uma_segunda_tentativa_e_so(monkeypatch, sem_espera):
    s = usa(monkeypatch, [Resposta(403, "<html>recusado</html>"), Resposta(200, [{"data": "01/11/2026", "valor": "3.35"}])])
    assert len(macro._baixa_sgs(21083, D(2026, 12, 29), diaria=False)) == 1
    assert len(s.chamadas) == 2
    s = usa(monkeypatch, [Resposta(403, "<html>recusado</html>")] * 3)
    assert macro._baixa_sgs(21083, D(2026, 12, 29), diaria=False) is None
    assert len(s.chamadas) == 2                                     # não insiste além da segunda


def test_serie_toda_vazia_e_indisponivel(monkeypatch, sem_espera):
    usa(monkeypatch, [VAZIO])
    assert macro._baixa_sgs(23080, D(2026, 12, 29), diaria=False) is None


# --------------------------------------------------------------------------- carga e exportação


def test_carga_do_banco_central(con, raw):
    ate = D(2026, 12, 29)
    grava(raw, 432, ate, [(D(2026, 11, 30), 13.75), (D(2026, 12, 29), 13.75), (D(2027, 1, 27), 13.25)])
    grava(raw, 4389, ate, [(D(2026, 11, 30), 13.65), (D(2026, 12, 24), 13.65)])
    grava(raw, 1, ate, [(D(2026, 11, 27), 5.5400), (D(2026, 11, 30), 5.5501), (D(2026, 12, 28), 5.6691)])
    grava(raw, 22885, ate, [(D(2025, m, 1), 1000.0) for m in range(10, 13)] + [(D(2026, m, 1), 2000.0) for m in range(1, 12)])
    (raw / "taxas.json").write_text(json.dumps({"em": "2026-12-29", "taxas": [{"nome": "Selic", "valor": 13.75}]}))
    macro.load(con)

    series = dict(con.execute("SELECT id, fonte FROM macro_serie").fetchall())
    assert series == {"selic": "Banco Central", "cdi": "Banco Central", "dolar": "Banco Central",
                      "idp": "Banco Central", "idp_12m": "Banco Central"}
    ponto = lambda sid: con.execute("SELECT dt, valor FROM macro_ponto WHERE id = ? ORDER BY dt", [sid]).fetchall()
    assert ponto("dolar") == [(D(2026, 11, 1), 5.5501), (D(2026, 12, 1), 5.6691)]
    assert ponto("selic") == [(D(2026, 11, 1), 13.75), (D(2026, 12, 1), 13.75)]          # jan/27 fica de fora
    assert ponto("idp_12m") == [(D(2026, 9, 1), 21000.0), (D(2026, 10, 1), 22000.0), (D(2026, 11, 1), 23000.0)]
    ultimos = {sid: (d, v) for sid, d, v in con.execute("SELECT id, dt, valor FROM macro_ultimo").fetchall()}
    assert ultimos == {"selic": (D(2026, 12, 29), 13.75), "cdi": (D(2026, 12, 24), 13.65), "dolar": (D(2026, 12, 28), 5.6691)}
    # com Selic e CDI do Banco Central, a reserva da BrasilAPI não entra
    assert con.execute("SELECT count(*) FROM macro_taxa").fetchone()[0] == 0

    assert macro.export(con) == {"macro": 5}
    saida = json.loads((export.OUT / "macro.json").read_text())
    por_id = {s["id"]: s for s in saida["series"]}
    assert por_id["dolar"]["ult"] == ["2026-12-28", 5.6691]                              # quatro casas, como a PTAX
    assert por_id["dolar"]["pontos"][-1] == ["2026-12", 5.6691]
    assert "ult" not in por_id["idp"] and saida["taxas"] == []


def test_sem_banco_central_valem_as_taxas_de_reserva(con, raw):
    (raw / "taxas.json").write_text(json.dumps({"em": "2026-12-29", "taxas": [
        {"nome": "Selic", "valor": 13.75}, {"nome": "CDI", "valor": 13.65}, {"nome": "IPCA", "valor": None}]}))
    macro.load(con)
    assert con.execute("SELECT count(*) FROM macro_serie").fetchone()[0] == 0
    assert con.execute("SELECT nome, valor FROM macro_taxa ORDER BY nome").fetchall() == [("CDI", 13.65), ("Selic", 13.75)]
    assert con.execute("SELECT count(*) FROM macro_ultimo").fetchone()[0] == 0
