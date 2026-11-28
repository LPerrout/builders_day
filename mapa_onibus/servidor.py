#!/usr/bin/env python3
"""Mapa em tempo real de um ônibus do Rio, com dados da API de frota da SMTR.

A API (https://its.mobilidade.rio/v1/geolocalizacao/veiculos) não envia cabeçalhos CORS,
então o navegador não consegue chamá-la direto. Este servidor entrega a página do mapa
e repassa as consultas para a API.

Uso:
    python3 servidor.py              # abre em http://localhost:8000
    python3 servidor.py --porta 9000

Rotas:
    GET /                                   página do mapa
    GET /api/posicoes?id_veiculo=X&minutos=N  posições do veículo nos últimos N minutos (1 a 30)
    GET /api/veiculos?servico=629           última posição de cada veículo da linha
    GET /api/rota?shape_id=X&servico=629    traçado e pontos do GTFS planejado (veja gtfs.py)

Só usa a biblioteca padrão do Python. Fica abaixo do limite de 5 requisições por segundo da API.
"""
import argparse, datetime as dt, json, os, threading, time, urllib.parse, urllib.request
from concurrent.futures import ThreadPoolExecutor
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from gtfs import GTFS

gtfs = GTFS()

URL = "https://its.mobilidade.rio/v1/geolocalizacao/veiculos"
CAMPOS = ["id_veiculo", "modo", "servico", "sentido", "latitude", "longitude", "velocidade",
          "direcao", "shape_id", "trip_id", "datetime", "datetime_servidor"]
PASTA = os.path.dirname(os.path.abspath(__file__))

# --- acesso à API, com limite de taxa e cache ---------------------------------

_trava_taxa = threading.Lock()
_ultima_req = [0.0]
INTERVALO_MIN = 0.25  # no máximo 4 requisições por segundo

_cache, _trava_cache = {}, threading.Lock()
TTL_MINUTO_ATUAL = 8  # segundos; o minuto corrente ainda está recebendo registros


def _get(params, tentativas=3):
    alvo = URL + "?" + urllib.parse.urlencode(params)
    for i in range(tentativas):
        with _trava_taxa:
            espera = _ultima_req[0] + INTERVALO_MIN - time.monotonic()
            if espera > 0:
                time.sleep(espera)
            _ultima_req[0] = time.monotonic()
        try:
            req = urllib.request.Request(alvo, headers={"User-Agent": "mapa-onibus/1.0"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read().decode("utf-8"))
        except Exception:
            if i == tentativas - 1:
                raise
            time.sleep(1.5 * (i + 1))


def busca_minuto(minuto, filtro):
    """Todos os registros recebidos pelo servidor no minuto, com o filtro dado, seguindo a paginação."""
    chave = (minuto, tuple(sorted(filtro.items())))
    agora = time.time()
    minuto_atual = dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:00Z")
    with _trava_cache:
        hit = _cache.get(chave)
        if hit and (minuto != minuto_atual or agora - hit[0] < TTL_MINUTO_ATUAL):
            return hit[1]

    registros, pendentes, cursor = [], set(), None
    for _ in range(20):
        p = {"minuto_utc": minuto, "limit": 5000, **filtro}
        if cursor:
            p["cursor"] = cursor
        j = _get(p)
        registros += [{k: r.get(k) for k in CAMPOS} for r in j.get("data", [])]
        pendentes |= {k for k, v in (j.get("providers_status") or {}).items() if v != "ok"}
        cursor = j.get("next_cursor")
        if not cursor:
            break
    res = (registros, sorted(pendentes))

    with _trava_cache:
        _cache[chave] = (agora, res)
        if len(_cache) > 2000:  # descarta as entradas mais antigas
            for k in sorted(_cache, key=lambda k: _cache[k][0])[:500]:
                del _cache[k]
    return res


def minutos_recentes(n):
    """Os n minutos UTC mais recentes, do mais antigo ao corrente."""
    t = dt.datetime.now(dt.timezone.utc).replace(second=0, microsecond=0)
    return [(t - dt.timedelta(minutes=i)).strftime("%Y-%m-%dT%H:%M:00Z") for i in range(n - 1, -1, -1)]


def valido(r):
    """Descarta posição vazia, fora do município do Rio ou com relógio muito errado."""
    la, lo = r.get("latitude"), r.get("longitude")
    if la is None or lo is None or not r.get("datetime"):
        return False
    if not (-23.15 < la < -22.70 and -43.85 < lo < -43.05):
        return False
    try:
        t = dt.datetime.fromisoformat(r["datetime"].replace("Z", "+00:00"))
    except ValueError:
        return False
    agora = dt.datetime.now(dt.timezone.utc)
    return agora - dt.timedelta(hours=2) < t < agora + dt.timedelta(minutes=5)


_pool = ThreadPoolExecutor(max_workers=4)  # as consultas saem em paralelo; o limite de taxa continua valendo


def posicoes(id_veiculo, n):
    vistos, saida, pend = set(), [], set()
    resultados = _pool.map(lambda m: busca_minuto(m, {"id_veiculo": id_veiculo}), minutos_recentes(n))
    for regs, p in resultados:
        pend |= set(p)
        for r in regs:
            chave = (r["datetime"], r["latitude"], r["longitude"])
            if chave in vistos or not valido(r):
                continue
            vistos.add(chave)
            saida.append(r)
    saida.sort(key=lambda r: r["datetime"])
    return {"agora_utc": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "id_veiculo": id_veiculo, "registros": saida, "fornecedores_pendentes": sorted(pend)}


def veiculos_da_linha(servico):
    ultimo = {}
    for regs, _ in _pool.map(lambda m: busca_minuto(m, {"servico": servico}), minutos_recentes(3)):
        for r in regs:
            if not valido(r):
                continue
            atual = ultimo.get(r["id_veiculo"])
            if atual is None or r["datetime"] > atual["datetime"]:
                ultimo[r["id_veiculo"]] = r
    lista = sorted(ultimo.values(), key=lambda r: r["datetime"], reverse=True)
    return {"servico": servico, "veiculos": lista}


# --- servidor HTTP -------------------------------------------------------------

class Handler(BaseHTTPRequestHandler):
    def _json(self, obj, status=200):
        corpo = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(corpo)))
        self.end_headers()
        self.wfile.write(corpo)

    def do_GET(self):
        u = urllib.parse.urlparse(self.path)
        q = {k: v[0].strip() for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if u.path in ("/", "/index.html"):
                with open(os.path.join(PASTA, "index.html"), "rb") as f:
                    corpo = f.read()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(corpo)))
                self.end_headers()
                self.wfile.write(corpo)
            elif u.path == "/api/posicoes":
                if not q.get("id_veiculo"):
                    return self._json({"erro": "informe id_veiculo"}, 400)
                n = min(max(int(q.get("minutos", "2") or 2), 1), 30)
                self._json(posicoes(q["id_veiculo"], n))
            elif u.path == "/api/veiculos":
                if not q.get("servico"):
                    return self._json({"erro": "informe servico"}, 400)
                self._json(veiculos_da_linha(q["servico"]))
            elif u.path == "/api/rota":
                if not gtfs.pronto.is_set():
                    return self._json({"erro": "GTFS ainda carregando, tente em alguns segundos"}, 503)
                if gtfs.erro:
                    return self._json({"erro": gtfs.erro}, 503)
                self._json(gtfs.rota(q.get("shape_id"), q.get("servico")))
            else:
                self._json({"erro": "rota não encontrada"}, 404)
        except ValueError:
            self._json({"erro": "parâmetro inválido"}, 400)
        except Exception as e:
            self._json({"erro": f"falha ao consultar a API da SMTR: {e}"}, 502)

    def log_message(self, fmt, *args):
        print(f"{self.log_date_time_string()} {fmt % args}", flush=True)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--porta", type=int, default=int(os.environ.get("PORT", 8000)))
    ap.add_argument("--host", default="0.0.0.0")
    a = ap.parse_args()
    gtfs.carrega_em_segundo_plano()
    print(f"Mapa em http://localhost:{a.porta}", flush=True)
    ThreadingHTTPServer((a.host, a.porta), Handler).serve_forever()


if __name__ == "__main__":
    main()
