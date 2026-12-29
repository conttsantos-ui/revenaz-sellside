"""Divisões da CNAE 2.0 (dois primeiros dígitos) -> nome curto e setor agregado."""
from __future__ import annotations

import re

DIVISAO = {
    "01": "Agricultura e pecuária", "02": "Produção florestal", "03": "Pesca e aquicultura",
    "05": "Carvão mineral", "06": "Petróleo e gás natural", "07": "Minerais metálicos", "08": "Minerais não metálicos",
    "09": "Apoio à extração mineral", "10": "Alimentos", "11": "Bebidas", "12": "Fumo", "13": "Têxteis",
    "14": "Vestuário", "15": "Couro e calçados", "16": "Produtos de madeira", "17": "Celulose e papel",
    "18": "Impressão", "19": "Derivados de petróleo e biocombustíveis", "20": "Químicos", "21": "Farmacêuticos",
    "22": "Borracha e plástico", "23": "Cimento, vidro e cerâmica", "24": "Metalurgia", "25": "Produtos de metal",
    "26": "Eletrônicos e informática", "27": "Materiais elétricos", "28": "Máquinas e equipamentos",
    "29": "Veículos e autopeças", "30": "Outros equipamentos de transporte", "31": "Móveis", "32": "Produtos diversos",
    "33": "Manutenção industrial", "35": "Energia elétrica e gás", "36": "Água", "37": "Esgoto", "38": "Resíduos",
    "39": "Descontaminação", "41": "Construção de edifícios", "42": "Obras de infraestrutura",
    "43": "Serviços para construção", "45": "Comércio de veículos", "46": "Atacado", "47": "Varejo",
    "49": "Transporte terrestre", "50": "Transporte aquaviário", "51": "Transporte aéreo",
    "52": "Armazenagem e apoio ao transporte", "53": "Entregas e correio", "55": "Hotelaria", "56": "Alimentação fora do lar",
    "58": "Edição", "59": "Cinema e vídeo", "60": "Rádio e televisão", "61": "Telecomunicações",
    "62": "Tecnologia da informação", "63": "Serviços de informação", "64": "Serviços financeiros",
    "65": "Seguros, previdência e planos de saúde", "66": "Auxiliares financeiros", "68": "Imobiliário",
    "69": "Jurídico e contabilidade", "70": "Holdings e consultoria", "71": "Engenharia e testes técnicos",
    "72": "Pesquisa e desenvolvimento", "73": "Publicidade", "74": "Outros serviços profissionais", "75": "Veterinária",
    "77": "Locação e licenciamento", "78": "Mão de obra", "79": "Turismo", "80": "Segurança", "81": "Serviços prediais",
    "82": "Apoio administrativo", "84": "Administração pública", "85": "Educação", "86": "Saúde",
    "87": "Saúde com assistência social", "88": "Assistência social", "90": "Artes e espetáculos", "91": "Patrimônio cultural",
    "92": "Jogos e apostas", "93": "Esporte e lazer", "94": "Associações", "95": "Reparação de equipamentos",
    "96": "Serviços pessoais",
}

_MACRO = [
    ("Agro", ("01", "02", "03")),
    ("Mineração", ("05", "07", "08", "09")),
    ("Óleo e gás", ("06", "19")),
    ("Alimentos e bebidas", ("10", "11", "12")),
    ("Química e farma", ("20", "21")),
    ("Indústria", tuple(f"{i:02d}" for i in list(range(13, 19)) + list(range(22, 34)))),
    ("Energia e saneamento", ("35", "36", "37", "38", "39")),
    ("Construção e imobiliário", ("41", "42", "43", "68")),
    ("Comércio", ("45", "46", "47")),
    ("Transporte e logística", ("49", "50", "51", "52", "53")),
    ("Tecnologia, mídia e telecom", ("58", "59", "60", "61", "62", "63")),
    ("Financeiro", ("64", "65", "66")),
    ("Saúde", ("86", "87", "88", "75")),
    ("Educação", ("85",)),
]
MACRO = {d: name for name, ds in _MACRO for d in ds}
_DIV = re.compile(r"(\d{2})")


def _div(cnae) -> str | None:
    """Aceita '6110-8/01', '61.10-8', ['4711-3', ...] e devolve a divisão do primeiro código."""
    if isinstance(cnae, (list, tuple)):
        cnae = cnae[0] if cnae else ""
    m = _DIV.search(str(cnae or ""))
    return m.group(1) if m else None


def cnae_label(cnae) -> str | None:
    return DIVISAO.get(_div(cnae) or "")


def cnae_macro(cnae) -> str | None:
    d = _div(cnae)
    if not d:
        return None
    return MACRO.get(d, "Serviços" if d in DIVISAO else None)
