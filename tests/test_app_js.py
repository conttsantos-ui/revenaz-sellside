"""O que o terminal (JavaScript) e o pipeline (Python) precisam calcular igual, e os formatos de saída do terminal."""
import json
import shutil
import subprocess
import zipfile
from pathlib import Path
from xml.etree import ElementTree

import pytest

from pipeline import util

APP = Path(__file__).resolve().parents[1] / "app" / "js"
pytestmark = pytest.mark.skipif(shutil.which("node") is None, reason="node não instalado")


def node(code: str, *args: str) -> str:
    out = subprocess.run(["node", "--input-type=module", "-e", code, *args], capture_output=True, text=True, timeout=60, cwd=APP)
    assert out.returncode == 0, out.stderr
    return out.stdout


def test_shard_do_terminal_igual_ao_do_pipeline():
    keys = ["16404287", "00000000", "33000167", "12ABC345", "99999999", "07526557"]
    js = json.loads(node(
        "import { shard } from './store.js';"
        "const keys = JSON.parse(process.argv[1]);"
        "console.log(JSON.stringify(keys.map((k) => [shard(k, 16), shard(k, 128)])));", json.dumps(keys)))
    assert js == [[util.shard(k, 16), util.shard(k, 128)] for k in keys]


def test_formatos_de_numero():
    got = json.loads(node(
        "import * as F from './fmt.js';"
        "console.log(JSON.stringify([F.num(-1234.5, 1), F.pct(0.1234), F.pct(-0.04), F.mult(8.46), F.mult(-2), F.lev(-0.3), F.lev(2.04),"
        " F.brl(1.2e9), F.brl(350e6), F.brl(-80e3), F.cnpj('16404287000155'), F.stats([1, 2, 3, 4]).med, F.title('BANCO BTG PACTUAL S/A'),"
        " F.title('LENOVO TECNOLOGIA (BRASIL) LIMITADA')]));"))
    assert got == ["(1.234,5)", "12,3%", "(4,0%)", "8,5x", "n.s.", "caixa líq.", "2,0x", "R$ 1,20 bi", "R$ 350 mi", "(R$ 80 mil)",
                   "16.404.287/0001-55", 2.5, "Banco BTG Pactual S/A", "Lenovo Tecnologia (Brasil) Limitada"]


def test_leitura_de_numero_digitado():
    got = json.loads(node(
        "import { parse } from './fmt.js';"
        "console.log(JSON.stringify(['1.234,5', '1234,5', '46.98', '1.234', '(12,3)', 'R$ 10', 'abc', ''].map(parse)));"))
    assert got == [1234.5, 1234.5, 46.98, 1234, -12.3, 10, None, None]


def test_planilha_exportada_abre_como_xlsx(tmp_path):
    target = tmp_path / "saida.xlsx"
    node(
        "import { writeFileSync } from 'node:fs';"
        "import { workbook } from './xlsx.js';"
        "const matrix = [['Companhia', 'Receita', 'Margem'], ['A & B <S.A.>', 1234.5, 0.123], ['Ç', null, -0.04]];"
        "const kinds = [null, { kind: 'money', rep: true }, { kind: 'pct' }];"
        "const out = workbook({ matrix, kinds, sheet: 'Teste', notes: ['Fonte: teste.'] });"
        "writeFileSync(process.argv[1], out instanceof Blob ? Buffer.from(await out.arrayBuffer()) : out);", str(target))
    with zipfile.ZipFile(target) as z:
        assert z.testzip() is None
        names = set(z.namelist())
        assert {"[Content_Types].xml", "xl/workbook.xml", "xl/worksheets/sheet1.xml", "xl/styles.xml"} <= names
        sheet = z.read("xl/worksheets/sheet1.xml").decode("utf-8")
        for name in names:
            if name.endswith((".xml", ".rels")):
                ElementTree.fromstring(z.read(name))     # todo XML é bem formado
    assert "A &amp; B &lt;S.A.&gt;" in sheet and "1234.5" in sheet and "Fonte: teste." in sheet
