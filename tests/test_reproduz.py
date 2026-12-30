"""A comparação entre duas gerações: o que conta como diferença."""
import json

from pipeline import reproduz


def _gera(pasta, hora, extra=None):
    (pasta / "empresa").mkdir(parents=True)
    (pasta / "meta.json").write_text(json.dumps({"gerado_em": hora, "contagens": {"empresas": 3}}), encoding="utf-8")
    (pasta / "empresas.json").write_text('[["A", 1], ["B", 2]]', encoding="utf-8")
    (pasta / "empresa" / "p000.json").write_text('{"1": {"nome": "A"}}', encoding="utf-8")
    for nome, texto in (extra or {}).items():
        (pasta / nome).write_text(texto, encoding="utf-8")
    return reproduz.resumo(pasta)


def test_so_a_hora_da_geracao_pode_mudar(tmp_path):
    a = _gera(tmp_path / "a", "2026-12-30T01:00:00")
    b = _gera(tmp_path / "b", "2026-12-30T02:30:00")
    assert sorted(a) == ["empresa/p000.json", "empresas.json", "meta.json"]
    assert reproduz.diferencas(a, b) == []


def test_qualquer_outro_byte_e_diferenca(tmp_path):
    a = _gera(tmp_path / "a", "2026-12-30T01:00:00")
    # a mesma lista em outra ordem é diferença: quem lê o arquivo vê outra coisa
    b = _gera(tmp_path / "b", "2026-12-30T01:00:00", {"empresas.json": '[["B", 2], ["A", 1]]'})
    assert reproduz.diferencas(a, b) == ["empresas.json"]
    # o resto de meta.json conta
    c = tmp_path / "c"
    _gera(c, "2026-12-30T01:00:00")
    (c / "meta.json").write_text(json.dumps({"gerado_em": "x", "contagens": {"empresas": 4}}), encoding="utf-8")
    assert reproduz.diferencas(a, reproduz.resumo(c)) == ["meta.json"]


def test_arquivo_que_so_existe_numa_geracao(tmp_path):
    a = _gera(tmp_path / "a", "2026-12-30T01:00:00")
    b = _gera(tmp_path / "b", "2026-12-30T01:00:00", {"empresa/p001.json": "{}"})
    assert reproduz.diferencas(a, b) == ["empresa/p001.json"]
    # um meta.json fora da raiz é um arquivo como os outros
    d = _gera(tmp_path / "d", "2026-12-30T01:00:00", {"empresa/meta.json": '{"gerado_em": 1}'})
    e = _gera(tmp_path / "e", "2026-12-30T01:00:00", {"empresa/meta.json": '{"gerado_em": 2}'})
    assert reproduz.diferencas(d, e) == ["empresa/meta.json"]


def test_carga_embaralhada_tem_as_mesmas_linhas_em_outra_ordem(tmp_path):
    import duckdb

    origem, destino = tmp_path / "carga", tmp_path / "embaralhada"
    (origem / "cvm").mkdir(parents=True)
    (origem / "tmp").mkdir()
    (origem / "reproduz-abc").mkdir()
    con = duckdb.connect()
    con.execute(f"COPY (SELECT i, 'linha ' || i AS texto FROM range(5000) t(i)) TO '{origem}/cvm/a.parquet' (FORMAT parquet)")
    con.execute(f"COPY (SELECT 1 AS x) TO '{origem}/tmp/resto.parquet' (FORMAT parquet)")
    con.execute(f"COPY (SELECT 1 AS x) TO '{origem}/reproduz-abc/outra.parquet' (FORMAT parquet)")
    (origem / "cvm" / "snapshot.txt").write_text("2026-12", encoding="utf-8")
    (origem / "terminal.duckdb").write_bytes(b"banco")
    assert reproduz.embaralha(origem, destino) == 1
    # só a carga é copiada: nem o banco, nem pastas de trabalho
    assert sorted(str(p.relative_to(destino)) for p in destino.rglob("*") if p.is_file()) == ["cvm/a.parquet", "cvm/snapshot.txt"]
    assert (destino / "cvm" / "snapshot.txt").read_text(encoding="utf-8") == "2026-12"
    antes = con.execute(f"SELECT i FROM read_parquet('{origem}/cvm/a.parquet', file_row_number = true) ORDER BY file_row_number").fetchall()
    depois = con.execute(f"SELECT i FROM read_parquet('{destino}/cvm/a.parquet', file_row_number = true) ORDER BY file_row_number").fetchall()
    assert depois != antes and sorted(depois) == sorted(antes)
    assert con.execute(f"SELECT count(*) FROM (SELECT * FROM '{origem}/cvm/a.parquet' EXCEPT SELECT * FROM '{destino}/cvm/a.parquet')").fetchone() == (0,)
    # a mesma semente dá a mesma ordem; outra semente, outra ordem
    outra, igual = tmp_path / "outra", tmp_path / "igual"
    reproduz.embaralha(origem, igual)
    reproduz.embaralha(origem, outra, semente=11)
    ordem = lambda pasta: duckdb.connect().execute(
        f"SELECT i FROM read_parquet('{pasta}/cvm/a.parquet', file_row_number = true) ORDER BY file_row_number").fetchall()
    assert ordem(igual) == depois and ordem(outra) != depois


def test_tabelas_do_banco_embaralhadas(tmp_path):
    import duckdb

    base = tmp_path / "terminal.duckdb"
    con = duckdb.connect(str(base))
    con.execute("CREATE TABLE macro_ponto AS SELECT i AS id, i * 1.5 AS valor FROM range(4000) t(i)")
    con.execute("CREATE TABLE vazia (x INTEGER)")
    con.close()
    assert reproduz.embaralha_tabelas(base) == 2
    con = duckdb.connect(str(base), read_only=True)
    ids = [r[0] for r in con.execute("SELECT id FROM macro_ponto ORDER BY rowid").fetchall()]
    assert ids != sorted(ids) and sorted(ids) == list(range(4000))
    assert con.execute("SELECT sum(valor), count(*) FROM macro_ponto").fetchone() == (sum(i * 1.5 for i in range(4000)), 4000)
    assert con.execute("SELECT count(*) FROM vazia").fetchone() == (0,)
