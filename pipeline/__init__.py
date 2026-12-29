"""Pipeline de dados do Revenaz Terminal.

Baixa dados públicos (CVM, Diário Oficial/CADE, B3, BrasilAPI), normaliza,
classifica eventos societários e grava os arquivos JSON que a interface em
`terminal/` consome. Só usa a biblioteca padrão do Python.

    python -m pipeline.build            # tudo
    python -m pipeline.build --only cade,events
"""
