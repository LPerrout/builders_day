import os

# testes não acessam a internet: sem GTFS/GTFS-RT/Alerta Rio, previsão de exemplo
os.environ.setdefault("FONTES_AO_VIVO", "false")
os.environ.setdefault("OPERADOR_DEMO_USUARIO", "teste")
os.environ.setdefault("OPERADOR_DEMO_SENHA", "senha-de-teste")
