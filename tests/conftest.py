import os

# Os testes do painel rodam no modo local (sem JWT); os de acesso o desligam por conta própria.
os.environ.setdefault("HUGGSOS_ACESSO_LOCAL", "mantenedor")
os.environ.pop("PAINEL_UDS", None)
