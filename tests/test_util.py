"""Funções puras de pipeline/util.py."""
from pipeline import util


def test_norm_name_tira_acento_sufixo_e_pontuacao():
    assert util.norm_name("Localiza Rent a Car S.A.") == "LOCALIZA RENT A CAR"
    assert util.norm_name("AÇÚCAR GUARANI S/A") == "ACUCAR GUARANI"
    assert util.norm_name("Empresa de Teste Ltda. - Em Recuperação Judicial") == "EMPRESA DE TESTE"
    assert util.norm_name(None) == ""


def test_norm_name_iguala_grafias_da_mesma_empresa():
    a = util.norm_name("WEG EQUIPAMENTOS ELÉTRICOS S.A.")
    b = util.norm_name("Weg Equipamentos Eletricos SA")
    assert a == b


def test_digits_e_fmt_cnpj():
    assert util.digits("16.404.287/0001-55") == "16404287000155"
    assert util.fmt_cnpj("16404287000155") == "16.404.287/0001-55"
    assert util.fmt_cnpj("123") == "123"          # não é CNPJ: devolve como veio
    assert util.fmt_cnpj(None) == ""


def test_shard_e_estavel_e_cabe_no_intervalo():
    assert util.shard("16404287", 16) == util.shard("16404287", 16)
    assert all(0 <= util.shard(str(k).zfill(8), 128) < 128 for k in range(0, 99999999, 1234567))
    # chaves alfanuméricas (o CNPJ passa a ter letras) também funcionam
    assert 0 <= util.shard("12ABC345", 128) < 128


def test_shard_espalha_as_chaves():
    counts = [0] * 16
    for k in range(20000):
        counts[util.shard(f"{k * 4099 % 100000000:08d}", 16)] += 1
    assert min(counts) > 900 and max(counts) < 1600
