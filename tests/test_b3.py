"""Cotações diárias da B3 (pipeline/b3.py) e a sua entrada no valor de mercado (pipeline/mercado.py).

Os registros são montados aqui, posição por posição, no leiaute do arquivo COTAHIST: nenhum arquivo da B3
entra no repositório.
"""
from __future__ import annotations

import zipfile
from datetime import date as D
from datetime import timedelta

import duckdb
import pytest

from pipeline import auditoria, b3, mercado


def linha(dia: D, ticker: str, fech: float, *, bdi="02", merc="010", nome="EMPRESA", espec="ON      NM", maxi=None, mini=None,
          media=None, abe=None, neg=10, qt=1000, vol=None, fator=1, isin="BRXXXXACNOR0") -> str:
    """Um registro de cotação (tipo 01) de 245 posições."""
    p = lambda x: f"{round(x * 100 * fator):013d}"
    vol = qt * fech if vol is None else vol
    s = ("01" + dia.strftime("%Y%m%d") + bdi + ticker.ljust(12) + merc + nome.ljust(12)[:12] + espec.ljust(10)[:10] + "   " + "R$  "
         + p(abe or fech) + p(maxi or fech) + p(mini or fech) + p(media or fech) + p(fech) + p(fech) + p(fech)
         + f"{neg:05d}" + f"{qt:018d}" + f"{round(vol * 100):018d}" + "0" * 13 + "0" + "99991231" + f"{fator:07d}" + "0" * 13
         + isin.ljust(12) + "100")
    assert len(s) == 245
    return s


def arquivo(path, linhas: list[str], total: int | None = None):
    """COTAHIST compactado, com cabeçalho e rodapé."""
    head = ("00COTAHIST.2026BOVESPA 20261228").ljust(245)
    tail = ("99COTAHIST.2026BOVESPA 20261228" + f"{len(linhas) + 2 if total is None else total:011d}").ljust(245)
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("COTAHIST_A2026.TXT", "\r\n".join([head, *linhas, tail]) + "\r\n")
    return path


def pregoes(inicio: D, fim: D) -> list[D]:
    out, d = [], inicio
    while d <= fim:
        if d.weekday() < 5:
            out.append(d)
        d += timedelta(days=1)
    return out


FIM = D(2026, 12, 28)


# ---------------------------------------------------------------- leitura do registro

def test_registro_do_lote_padrao():
    row = b3.parse_line(linha(D(2026, 12, 28), "PETR4", 31.47, maxi=31.9, mini=31.1, media=31.52, abe=31.2, neg=45123,
                              qt=38_500_000, vol=1_213_520_000.5, nome="PETROBRAS", espec="PN      N2", isin="BRPETRACNPR6"))
    assert row == (D(2026, 12, 28), "PETR4", "PETROBRAS", "PN      N2", 31.2, 31.9, 31.1, 31.52, 31.47, 45123, 38_500_000,
                   1_213_520_000.5, "BRPETRACNPR6", "02")


def test_preco_por_lote_de_mil_vira_preco_por_acao():
    row = b3.parse_line(linha(D(2026, 3, 2), "ABCD3", 0.0123, fator=1000))
    assert row[8] == pytest.approx(0.0123) and row[5] == pytest.approx(0.0123)


@pytest.mark.parametrize("kw, entra", [
    ({}, True),
    ({"bdi": "08"}, True),             # companhia em recuperação judicial: a ação é a mesma
    ({"bdi": "96"}, False),            # fracionário
    ({"bdi": "12"}, False),            # fundo imobiliário
    ({"bdi": "78"}, False),            # opção de compra
    ({"merc": "030"}, False),          # termo
    ({"merc": "020"}, False),          # fracionário
])
def test_so_entra_acao_a_vista_em_lote_padrao(kw, entra):
    assert (b3.parse_line(linha(D(2026, 12, 28), "OIBR3", 1.5, **kw)) is not None) is entra


def test_registro_torto_nao_entra():
    boa = linha(D(2026, 12, 28), "VALE3", 60.0)
    assert b3.parse_line(boa[:-1]) is None                                  # tamanho errado
    assert b3.parse_line("00" + boa[2:]) is None                            # cabeçalho
    assert b3.parse_line(boa[:108] + "ABCDEFGHIJKLM" + boa[121:]) is None   # fechamento ilegível
    assert b3.parse_line(boa[:2] + "20261340" + boa[10:]) is None           # data impossível
    assert b3.parse_line(linha(D(2026, 12, 28), "VALE3", 0.0)) is None      # sem preço
    assert b3.parse_line(boa + "\r\n") is not None


def test_arquivo_compactado_confere_o_rodape(tmp_path):
    linhas = [linha(D(2026, 12, 23), "VALE3", 60.0), linha(D(2026, 12, 28), "VALE3", 61.0),
              linha(D(2026, 12, 28), "VALEA100", 2.0, bdi="78", merc="070"), linha(D(2026, 12, 28), "VALE3F", 61.1, bdi="96", merc="020")]
    rows, trailer, seen = b3.read_cotahist(arquivo(tmp_path / "COTAHIST_A2026.ZIP", linhas))
    assert [(r[0], r[1], r[8]) for r in rows] == [(D(2026, 12, 23), "VALE3", 60.0), (D(2026, 12, 28), "VALE3", 61.0)]
    assert (trailer, seen) == (6, 4)


def test_carga_recusa_arquivo_cortado(tmp_path, monkeypatch):
    monkeypatch.setattr(b3, "RAW", tmp_path / "raw")
    monkeypatch.setattr(b3, "OUT", tmp_path / "out")
    (tmp_path / "raw").mkdir()
    arquivo(tmp_path / "raw" / "COTAHIST_A2026.ZIP", [linha(D(2026, 12, 28), "VALE3", 61.0)], total=900)
    with pytest.raises(RuntimeError, match="rodapé"):
        b3.load(duckdb.connect())


def test_carga_grava_o_parquet(tmp_path, monkeypatch):
    monkeypatch.setattr(b3, "RAW", tmp_path / "raw")
    monkeypatch.setattr(b3, "OUT", tmp_path / "out")
    (tmp_path / "raw").mkdir()
    arquivo(tmp_path / "raw" / "COTAHIST_A2026.ZIP",
            [linha(D(2026, 12, 23), "VALE3", 60.0, qt=10), linha(D(2026, 12, 28), "VALE3", 61.0, qt=20), linha(D(2026, 12, 28), "OIBR3", 1.5, bdi="08")])
    con = duckdb.connect()
    b3.load(con)
    got = con.execute(f"SELECT ticker, dt, fechamento, quantidade, volume, bdi FROM '{tmp_path}/out/cotahist_2026.parquet' ORDER BY 1, 2").fetchall()
    assert got == [("OIBR3", D(2026, 12, 28), 1.5, 1000, 1500.0, "08"), ("VALE3", D(2026, 12, 23), 60.0, 10, 600.0, "02"),
                   ("VALE3", D(2026, 12, 28), 61.0, 20, 1220.0, "02")]


@pytest.mark.parametrize("hoje, esperado", [
    (D(2026, 12, 29), [2026]),             # o arquivo do ano cobre a janela de 52 semanas quase inteira
    (D(2027, 1, 15), [2026, 2027]),
    (D(2027, 7, 1), [2026, 2027]),
])
def test_arquivos_anuais_necessarios(hoje, esperado):
    assert b3.anos(hoje) == esperado


# ---------------------------------------------------------------- resumo por papel

def serie(dias: list[D], px: float = 10.0, qt: int = 1000) -> list[tuple]:
    return [(d, px, px * 1.02, px * 0.98, qt, px * qt) for d in dias]


def test_resumo_de_papel_negociado_todo_dia():
    dias = pregoes(D(2026, 1, 2), FIM)
    r = b3.resumo(serie(dias), dias)
    assert (r["dt"], r["px"], r["px_ant"], r["dt_ant"]) == (FIM, 10.0, 10.0, dias[-2])
    assert r["media90"] == pytest.approx(10.0) and r["dias90"] == len([d for d in dias if d > FIM - timedelta(days=90)])
    assert r["giro21"] == pytest.approx(10_000) and r["giro63"] == pytest.approx(10_000)
    assert (r["dias63"], r["pregoes63"]) == (63, 63)
    assert (r["max52"], r["min52"], r["desde"], r["quebra"]) == (pytest.approx(10.2), pytest.approx(9.8), dias[0], None)


def test_media_de_90_dias_pondera_pelo_volume_e_respeita_a_janela():
    dias = pregoes(D(2026, 1, 2), FIM)
    fora, dentro = FIM - timedelta(days=90), FIM - timedelta(days=89)
    while fora.weekday() > 4:
        fora -= timedelta(days=1)
    while dentro.weekday() > 4:
        dentro += timedelta(days=1)
    pts = [(fora, 13.0, 13.0, 13.0, 10_000, 130_000.0),        # fora da janela: não entra na média
           (dentro, 10.0, 10.0, 10.0, 100, 1_000.0), (FIM, 12.0, 12.0, 12.0, 300, 3_600.0)]
    r = b3.resumo(pts, dias)
    assert r["media90"] == pytest.approx(4_600 / 400) and r["dias90"] == 2 and r["quebra"] is None
    # a faixa de 52 semanas alcança o negócio antigo
    assert (r["max52"], r["min52"]) == (13.0, 10.0)


def test_dia_sem_negocio_conta_como_zero_no_giro():
    dias = pregoes(D(2026, 1, 2), FIM)
    r = b3.resumo(serie(dias[::2]), dias)                      # negocia um pregão sim, um não
    ultimos = dias[-63:]
    com = [d for d in ultimos if d in set(dias[::2])]
    assert r["dias63"] == len(com) and r["giro63"] == pytest.approx(10_000 * len(com) / 63)
    assert r["giro21"] == pytest.approx(10_000 * len([d for d in dias[-21:] if d in set(dias[::2])]) / 21)


def test_janelas_terminam_no_ultimo_pregao_do_mercado():
    dias = pregoes(D(2026, 1, 2), FIM)
    r = b3.resumo(serie(dias[:-30]), dias)                     # o papel parou de negociar há 30 pregões
    assert r["dt"] == dias[-31] and r["giro21"] == 0 and r["dias63"] == 33
    assert r["giro63"] == pytest.approx(10_000 * 33 / 63)


def test_arquivo_curto_nao_inventa_giro_de_63_pregoes():
    dias = pregoes(D(2026, 11, 2), FIM)
    assert 21 <= len(dias) < 63
    r = b3.resumo(serie(dias), dias)
    assert r["giro63"] is None and r["giro21"] == pytest.approx(10_000) and r["pregoes63"] == len(dias)


def test_grupamento_corta_a_media_e_a_faixa():
    dias = pregoes(D(2026, 1, 2), FIM)
    corte = D(2026, 11, 16)
    pts = serie([d for d in dias if d < corte], px=1.0, qt=50_000) + serie([d for d in dias if d >= corte], px=10.0, qt=5_000)
    r = b3.resumo(pts, dias)
    assert r["quebra"] == corte and r["px"] == 10.0
    assert r["media90"] == pytest.approx(10.0) and r["dias90"] == len([d for d in dias if d >= corte])
    assert (r["max52"], r["min52"], r["desde"]) == (pytest.approx(10.2), pytest.approx(9.8), corte)
    # o giro é em reais: não depende da base das ações
    assert r["giro63"] == pytest.approx(50_000)


def test_sem_negocio_nao_ha_resumo():
    assert b3.resumo([], pregoes(D(2026, 12, 1), FIM)) is None and b3.resumo(serie([FIM]), []) is None


# ---------------------------------------------------------------- entrada no valor de mercado

def _mercado(tmp_path, cot: list[tuple], cvm: list[tuple]):
    """Warehouse mínimo: três companhias, uma delas com código trocado no meio do ano."""
    con = duckdb.connect()
    con.execute("CREATE TABLE raiz (raiz VARCHAR, cd_cvm INTEGER)")
    con.execute("INSERT INTO raiz VALUES ('ELET', 1), ('AXIA', 1), ('LIQD', 2), ('PARA', 3), ('SOCV', 4)")
    con.execute("CREATE TABLE empresa_ticker (cd_cvm INTEGER, ticker VARCHAR, classe VARCHAR)")
    con.execute("INSERT INTO empresa_ticker VALUES (1, 'AXIA3', 'ON'), (1, 'AXIA6', 'PN'), (2, 'LIQD3', 'ON'), (3, 'PARA3', 'ON'), (4, 'SOCV3', 'ON')")
    con.execute("CREATE TABLE cotacao_cvm (cd_cvm INTEGER, ticker VARCHAR, classe VARCHAR, preco DOUBLE, dt DATE, fundos INTEGER)")
    if cvm:
        con.executemany("INSERT INTO cotacao_cvm VALUES (?, ?, ?, ?, ?, ?)", cvm)
    con.execute("""CREATE TABLE d (dt DATE, ticker VARCHAR, nome VARCHAR, especi VARCHAR, abertura DOUBLE, maxima DOUBLE,
        minima DOUBLE, media DOUBLE, fechamento DOUBLE, negocios BIGINT, quantidade BIGINT, volume DOUBLE, isin VARCHAR, bdi VARCHAR)""")
    glob = str(tmp_path / "cotahist_*.parquet")
    if cot:
        con.executemany("INSERT INTO d VALUES (?, ?, 'X', 'ON', ?, ?, ?, ?, ?, 10, ?, ?, 'BR', ?)",
                        [(d, tk, px, px, px, px, px, qt, px * qt, bdi) for d, tk, px, qt, bdi in cot])
        con.execute(f"COPY d TO '{tmp_path}/cotahist_2026.parquet' (FORMAT parquet)")
    return con, glob


def test_fechamento_da_b3_substitui_o_de_fim_de_mes(tmp_path):
    dias = pregoes(D(2026, 6, 1), FIM)
    troca = D(2026, 9, 1)
    cot = ([(d, "ELET3" if d < troca else "AXIA3", 40.0 if d < D(2026, 12, 1) else 44.0, 1000, "02") for d in dias]       # código trocado
           + [(d, "AXIA6", 45.0, 10, "02") for d in dias]
           + [(d, "LIQD3", 5.0, 100, "08") for d in dias if d <= D(2026, 11, 30)] + [(FIM, "LIQD3", 6.0, 100, "08")]
           + [(d, "PARA3", 2.0, 100, "02") for d in dias if d < D(2026, 7, 1)]                                            # parou há meses
           + [(d, "AXIA11", 99.0, 100, "02") for d in dias])                                                               # código que a companhia não declara
    cvm = [(1, "AXIA3", "ON", 40.0, D(2026, 11, 30), 120), (2, "LIQD3", "ON", 5.5, D(2026, 11, 30), 8),
           (3, "PARA3", "ON", 2.0, D(2026, 11, 30), 4), (4, "SOCV3", "ON", 7.0, D(2026, 11, 30), 3)]
    con, glob = _mercado(tmp_path, cot, cvm)
    assert mercado.b3_cotacoes(con, glob) == 3
    got = {r[1]: r for r in con.execute("SELECT cd_cvm, ticker, classe, preco, dt, fundos, fonte, giro FROM cotacao").fetchall()}
    assert got["AXIA3"] == (1, "AXIA3", "ON", 44.0, FIM, 120, "b3", pytest.approx(con.execute(
        "SELECT giro63 FROM b3_resumo WHERE ticker = 'AXIA3'").fetchone()[0]))
    assert got["AXIA6"][3:7] == (45.0, FIM, 0, "b3")                       # sem fundos: só a B3 tem o preço
    assert got["LIQD3"][3:7] == (6.0, FIM, 8, "b3")
    # sem negócio há mais de cem dias, vale o preço que os fundos informam (o do último negócio); sem B3, idem
    assert got["PARA3"][3:7] == (2.0, D(2026, 11, 30), 4, "cvm") and got["PARA3"][7] is None
    assert got["SOCV3"][3:7] == (7.0, D(2026, 11, 30), 3, "cvm")
    assert "AXIA11" not in got
    # a série continua sob o código atual
    n, primeiro = con.execute("SELECT count(*), min(dt) FROM b3_fechamento WHERE ticker = 'AXIA3'").fetchone()
    assert (n, primeiro) == (len(dias), dias[0])
    assert con.execute("SELECT bdi FROM b3_resumo WHERE ticker = 'LIQD3'").fetchone()[0] == "08"
    # conferência no fim do mês: AXIA3 bate, LIQD3 difere 9,1% do preço dos fundos
    conf = {r[0]: r[1:] for r in con.execute("SELECT ticker, dt_cvm, px_cvm, dt_b3, px_b3, dif FROM b3_confere").fetchall()}
    assert conf["AXIA3"] == (D(2026, 11, 30), 40.0, D(2026, 11, 30), 40.0, pytest.approx(0.0))
    assert conf["LIQD3"][4] == pytest.approx(5.0 / 5.5 - 1) and "AXIA6" not in conf


def test_sem_arquivo_da_b3_vale_a_cvm(tmp_path):
    con, glob = _mercado(tmp_path, [], [(1, "AXIA3", "ON", 40.0, D(2026, 11, 30), 120)])
    assert mercado.b3_cotacoes(con, glob) == 0
    assert con.execute("SELECT ticker, preco, dt, fundos, fonte, giro FROM cotacao").fetchall() == [("AXIA3", 40.0, D(2026, 11, 30), 120, "cvm", None)]
    assert con.execute("SELECT count(*) FROM b3_resumo").fetchone()[0] == 0


def test_arquivo_da_b3_mais_velho_que_a_cvm_nao_passa_na_frente(tmp_path):
    dias = pregoes(D(2026, 6, 1), D(2026, 10, 15))
    con, glob = _mercado(tmp_path, [(d, "AXIA3", 38.0, 1000, "02") for d in dias], [(1, "AXIA3", "ON", 40.0, D(2026, 11, 30), 120)])
    assert mercado.b3_cotacoes(con, glob) == 0
    assert con.execute("SELECT preco, dt, fonte FROM cotacao").fetchall() == [(40.0, D(2026, 11, 30), "cvm")]


def test_peso_e_frescor_da_cotacao():
    assert mercado.peso("b3", 0, 2_500_000.0) > mercado.peso("b3", 300, 10.0) > mercado.peso("cvm", 900, None)
    assert mercado.peso("cvm", 12, None) == 12 and mercado.peso(None, None, None) == 0
    assert mercado.recente(D(2026, 12, 23), FIM) and not mercado.recente(D(2026, 11, 30), FIM) and not mercado.recente(None, FIM)
    # só com fins de mês, "recente" continua sendo o último fim de mês
    assert mercado.recente(D(2026, 11, 30), D(2026, 11, 30)) and not mercado.recente(D(2026, 10, 31), D(2026, 11, 30))


# ---------------------------------------------------------------- conferências

def test_veredito_da_cotacao_da_b3():
    v = auditoria.b3_verdict
    ok = v("ABCD3", FIM, 40, FIM, (D(2026, 11, 30), 10.02, D(2026, 11, 30), 10.0, 10.0 / 10.02 - 1))
    assert ok[0] == "ok" and "28/12/2026" in ok[1] and "R$ 10,00" in ok[1] and "40 fundos informaram R$ 10,02" in ok[1]
    ruim = v("ABCD3", FIM, 40, FIM, (D(2026, 11, 30), 12.0, D(2026, 11, 27), 10.0, 10.0 / 12.0 - 1))
    assert ruim[0] == "atencao" and "16,7% de diferença" in ruim[1]
    assert v("ABCD3", FIM, 0, FIM, None) == ("ok", "Fechamento de 28/12/2026 na B3 (ABCD3). Sem preço de fundos na CVM para conferir: "
                                                   "menos de três fundos informam o papel.")
    parada = v("ABCD3", D(2026, 12, 1), 5, FIM, None)
    assert parada[0] == "nota" and "Último negócio na B3 em 01/12/2026" in parada[1]
    extra = v("ABCD3", FIM, 0, FIM, None, D(2026, 11, 16), "08")[1]
    assert "16/11/2026" in extra and "recuperação judicial" in extra


def test_base_da_cotacao_usa_a_serie_diaria_quando_o_fechamento_e_da_b3():
    con = duckdb.connect()
    con.execute("CREATE TABLE empresa (cd_cvm INTEGER, acoes_fator DOUBLE, acoes_t0 DATE)")
    con.execute("INSERT INTO empresa VALUES (1, 10, DATE '2026-09-30'), (2, NULL, NULL)")
    con.execute("CREATE TABLE preco_mensal (cd_cvm INTEGER, ticker VARCHAR, dt DATE, preco DOUBLE, fundos INTEGER)")
    con.executemany("INSERT INTO preco_mensal VALUES (1, 'GRUP3', ?, 1.0, 9)", [(d,) for d in (D(2026, 8, 31), D(2026, 9, 30), D(2026, 10, 31), D(2026, 11, 30))])
    # só com a série mensal, a cotação de novembro ainda é de antes do grupamento
    assert auditoria.price_bases(con) == {"GRUP3": "antes"}
    con.execute("CREATE TABLE cotacao (cd_cvm INTEGER, ticker VARCHAR, classe VARCHAR, preco DOUBLE, dt DATE, fundos INTEGER, fonte VARCHAR, giro DOUBLE)")
    con.execute("INSERT INTO cotacao VALUES (1, 'GRUP3', 'ON', 10.0, DATE '2026-12-28', 9, 'b3', 1000)")
    con.execute("CREATE TABLE b3_fechamento (cd_cvm INTEGER, ticker VARCHAR, dt DATE, preco DOUBLE, volume DOUBLE)")
    dias = pregoes(D(2026, 11, 2), FIM)
    con.executemany("INSERT INTO b3_fechamento VALUES (1, 'GRUP3', ?, ?, 100)", [(d, 1.0 if d < D(2026, 12, 11) else 10.0) for d in dias])
    # a série diária mostra o salto de dezembro: o fechamento em uso já é da base nova
    assert auditoria.price_bases(con) == {}
    # as carteiras de fundos são de fim de mês: a base delas continua a da série mensal
    assert auditoria.price_bases(con, fonte="cvm") == {"GRUP3": "antes"}


def test_numero_de_pacotes_e_sempre_primo():
    """Os códigos CVM andam em passos regulares: com divisor composto (81) sobram pacotes vazios e outros triplicam."""
    from pipeline import export

    for total in (0, 1, 33_000_000, 34_000_000, 81 * export.TARGET_PACK_BYTES, 500_000_000):
        n = export.pack_count(total)
        assert n >= 11 and all(n % k for k in range(2, n)), (total, n)
        assert n * export.TARGET_PACK_BYTES >= total
    assert export.pack_count(81 * export.TARGET_PACK_BYTES) == 83
    # a progressão dos códigos (dígito verificador) não deixa pacote vazio com divisor primo
    codigos = [c for c in range(94, 28_200) if c % 9 in (1, 4, 6)]
    assert len({c % export.pack_count(34_000_000) for c in codigos}) == export.pack_count(34_000_000)


def test_arquivo_da_b3_que_nao_confere_com_os_fundos_fica_fora(tmp_path):
    """Leitura errada do arquivo (preço cem vezes maior, por exemplo) não pode virar valor de mercado."""
    dias = pregoes(D(2026, 10, 1), FIM)
    nomes = [f"T{chr(65 + i // 26)}{chr(65 + i % 26)}X" for i in range(40)]

    def cenario(pasta, fator, errados=0):
        pasta.mkdir()
        con, glob = _mercado(pasta, [(d, f"{n}3", (10.0 + i) * (fator if i >= errados else 100), 1000, "02") for i, n in enumerate(nomes) for d in dias],
                             [(100 + i, f"{n}3", "ON", 10.0 + i, D(2026, 11, 30), 9) for i, n in enumerate(nomes)])
        con.executemany("INSERT INTO raiz VALUES (?, ?)", [(n, 100 + i) for i, n in enumerate(nomes)])
        con.executemany("INSERT INTO empresa_ticker VALUES (?, ?, 'ON')", [(100 + i, f"{n}3") for i, n in enumerate(nomes)])
        return con, glob

    con, glob = cenario(tmp_path / "ruim", 100)
    assert mercado.b3_cotacoes(con, glob) == 0
    assert con.execute("SELECT count(*), count(*) FILTER (fonte = 'cvm') FROM cotacao").fetchone() == (40, 40)
    assert con.execute("SELECT (SELECT count(*) FROM b3_resumo) + (SELECT count(*) FROM b3_fechamento) + (SELECT count(*) FROM b3_confere)").fetchone()[0] == 0
    # o mesmo arquivo lido direito entra inteiro, e um punhado de divergências (proventos, eventos) não derruba a rodada
    con, glob = cenario(tmp_path / "bom", 1)
    assert mercado.b3_cotacoes(con, glob) == 40
    con, glob = cenario(tmp_path / "quase", 1, errados=5)
    assert mercado.b3_cotacoes(con, glob) == 40 and con.execute("SELECT count(*) FROM b3_confere WHERE abs(dif) > 0.05").fetchone()[0] == 5
