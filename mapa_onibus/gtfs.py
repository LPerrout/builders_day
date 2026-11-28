"""GTFS planejado da SMTR: traçados (shapes) e pontos de cada linha.

Baixa o zip de https://dados.mobilidade.rio/gtfs/schedule, guarda em dados/gtfs.zip e
renova quando a cópia tem mais de 24 horas. Se o download falhar, usa a cópia que já existe.

A ligação com o GPS é o shape_id, que vem em cada registro da API de frota.
Um mesmo shape_id serve a várias viagens com a mesma sequência de pontos, então
basta uma viagem por traçado para saber a ordem dos pontos.
"""
import csv, io, os, sys, threading, time, urllib.request, zipfile

URL_GTFS = "https://dados.mobilidade.rio/gtfs/schedule"
PASTA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "dados")
ARQUIVO = os.path.join(PASTA, "gtfs.zip")
VALIDADE = 24 * 3600


def _baixa():
    os.makedirs(PASTA, exist_ok=True)
    if os.path.exists(ARQUIVO) and time.time() - os.path.getmtime(ARQUIVO) < VALIDADE:
        return
    tmp = ARQUIVO + ".parcial"
    try:
        print("Baixando o GTFS da SMTR…", flush=True)
        req = urllib.request.Request(URL_GTFS, headers={"User-Agent": "mapa-onibus/1.0"})
        with urllib.request.urlopen(req, timeout=120) as r, open(tmp, "wb") as f:
            while bloco := r.read(1 << 20):
                f.write(bloco)
        zipfile.ZipFile(tmp).testzip()  # garante que o zip veio inteiro
        os.replace(tmp, ARQUIVO)
    except Exception as e:
        if os.path.exists(tmp):
            os.remove(tmp)
        if not os.path.exists(ARQUIVO):
            raise RuntimeError(f"não foi possível baixar o GTFS: {e}")
        print(f"Falha ao renovar o GTFS ({e}). Usando a cópia local.", file=sys.stderr, flush=True)


def _linhas(z, nome):
    with z.open(nome) as f:
        yield from csv.DictReader(io.TextIOWrapper(f, "utf-8-sig"))


class GTFS:
    def __init__(self):
        self.pronto = threading.Event()
        self.erro = None
        self.shapes = {}        # shape_id -> [[lat, lon], ...]
        self.info_shape = {}    # shape_id -> dados da linha e do sentido
        self.paradas_shape = {} # shape_id -> [{stop_id, nome, lat, lon}, ...] em ordem
        self.shapes_servico = {}  # route_short_name -> [shape_id, ...]

    def carrega_em_segundo_plano(self):
        threading.Thread(target=self._carrega, daemon=True).start()

    def _carrega(self):
        try:
            t0 = time.time()
            _baixa()
            with zipfile.ZipFile(ARQUIVO) as z:
                rotas = {r["route_id"]: r for r in _linhas(z, "routes.txt")}

                viagem_do_shape = {}
                for t in _linhas(z, "trips.txt"):
                    s = t["shape_id"]
                    if not s or s in self.info_shape:
                        continue
                    rota = rotas.get(t["route_id"], {})
                    servico = rota.get("route_short_name", "")
                    self.info_shape[s] = {
                        "shape_id": s,
                        "route_id": t["route_id"],
                        "servico": servico,
                        "nome_linha": rota.get("route_long_name", ""),
                        "destino": t.get("trip_headsign", ""),
                        "direction_id": t.get("direction_id", ""),
                        "cor": "#" + (rota.get("route_color") or "0b5cad"),
                    }
                    viagem_do_shape[t["trip_id"]] = s
                    self.shapes_servico.setdefault(servico, []).append(s)

                pontos = {}
                for r in _linhas(z, "shapes.txt"):
                    pontos.setdefault(r["shape_id"], []).append(
                        (int(r["shape_pt_sequence"]), round(float(r["shape_pt_lat"]), 6), round(float(r["shape_pt_lon"]), 6)))
                self.shapes = {s: [[la, lo] for _, la, lo in sorted(p)] for s, p in pontos.items()}

                paradas = {r["stop_id"]: r for r in _linhas(z, "stops.txt")}
                seq = {}
                for st in _linhas(z, "stop_times.txt"):
                    s = viagem_do_shape.get(st["trip_id"])
                    if s:
                        seq.setdefault(s, []).append((int(st["stop_sequence"]), st["stop_id"]))
                for s, lista in seq.items():
                    self.paradas_shape[s] = [
                        {"stop_id": sid, "nome": paradas[sid]["stop_name"],
                         "lat": float(paradas[sid]["stop_lat"]), "lon": float(paradas[sid]["stop_lon"])}
                        for _, sid in sorted(lista) if sid in paradas]
            print(f"GTFS carregado em {time.time() - t0:.1f} s: {len(self.shapes)} traçados, "
                  f"{len(self.shapes_servico)} linhas.", flush=True)
        except Exception as e:
            self.erro = str(e)
            print(f"Erro ao carregar o GTFS: {e}", file=sys.stderr, flush=True)
        finally:
            self.pronto.set()

    def _traçado(self, s):
        return {**self.info_shape.get(s, {"shape_id": s}),
                "pontos": self.shapes[s], "paradas": self.paradas_shape.get(s, [])}

    def rota(self, shape_id=None, servico=None):
        """O traçado do shape_id, ou, se ele não existir no GTFS, todos os traçados da linha."""
        if shape_id and shape_id in self.shapes:
            return {"origem": "shape_id", "tracados": [self._traçado(shape_id)]}
        if servico and servico in self.shapes_servico:
            return {"origem": "servico",
                    "tracados": [self._traçado(s) for s in self.shapes_servico[servico] if s in self.shapes]}
        return {"origem": None, "tracados": []}
