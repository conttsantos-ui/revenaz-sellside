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
