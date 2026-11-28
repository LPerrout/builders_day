import os

# testes não acessam a internet: sem GTFS/GTFS-RT/Alerta Rio, previsão de exemplo
os.environ.setdefault("FONTES_AO_VIVO", "false")
os.environ.setdefault("OPERADOR_DEMO_USUARIO", "teste")
os.environ.setdefault("OPERADOR_DEMO_SENHA", "senha-de-teste")
os.environ.setdefault("MOCK", "true")  # só nos testes: casos de exemplo fixos; rodando, MOCK=false
os.environ["TELEGRAM_BOT_TOKEN"] = ""  # o token do backend/.env não pode ligar o bot nos testes
