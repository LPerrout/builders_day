"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useState } from "react";
import { api } from "@/lib/api";
import type { LinhaDemo } from "@/lib/tipos";

function distancia(la1: number, lo1: number, la2: number, lo2: number) {
  const k = Math.PI / 180;
  const x = (lo2 - lo1) * k * Math.cos(((la1 + la2) * k) / 2);
  const y = (la2 - la1) * k;
  return 6371000 * Math.hypot(x, y);
}

/** Tela 1: escolher linha (com autocompletar), sentido e ponto. */
export function Consulta({ linhaInicial }: { linhaInicial: string }) {
  const router = useRouter();
  const [linhas, setLinhas] = useState<LinhaDemo[]>([]);
  const [texto, setTexto] = useState(linhaInicial);
  const [detalhe, setDetalhe] = useState<LinhaDemo | null>(null);
  const [sentido, setSentido] = useState("");
  const [ponto, setPonto] = useState("");
  const [aviso, setAviso] = useState<string | null>(null);
  const [localizando, setLocalizando] = useState(false);

  useEffect(() => {
    api.linhas().then(setLinhas).catch(() => setAviso("Não foi possível carregar as linhas. Tentando de novo…"));
  }, []);

  // aceita "483" ou "483 · Penha - General Osório"
  const linhaEscolhida = useMemo(() => {
    const numero = texto.split("·")[0].trim().toUpperCase();
    return linhas.find((l) => l.linha.toUpperCase() === numero) ?? null;
  }, [texto, linhas]);

  useEffect(() => {
    setDetalhe(null);
    setSentido("");
    setPonto("");
    if (!linhaEscolhida) return;
    api
      .linha(linhaEscolhida.linha)
      .then((d) => {
        setDetalhe(d);
        const sentidos = [...new Set(d.pontos.map((p) => p.sentido))];
        setSentido(sentidos[0] ?? "");
      })
      .catch(() => setAviso("Não foi possível carregar os pontos desta linha."));
  }, [linhaEscolhida]);

  const sentidos = useMemo(() => [...new Set(detalhe?.pontos.map((p) => p.sentido) ?? [])], [detalhe]);
  const pontos = useMemo(() => detalhe?.pontos.filter((p) => p.sentido === sentido) ?? [], [detalhe, sentido]);

  useEffect(() => {
    if (pontos.length && !pontos.some((p) => p.stop_id === ponto)) setPonto(pontos[0].stop_id);
  }, [pontos, ponto]);

  function usarLocalizacao() {
    if (!("geolocation" in navigator)) {
      setAviso("Seu navegador não informa a localização. Escolha o ponto na lista.");
      return;
    }
    setLocalizando(true);
    navigator.geolocation.getCurrentPosition(
      (pos) => {
        setLocalizando(false);
        const { latitude, longitude } = pos.coords;
        const candidatos = pontos.filter((p) => p.lat != null && p.lon != null);
        if (!candidatos.length) return;
        const perto = candidatos.reduce((a, b) =>
          distancia(latitude, longitude, a.lat!, a.lon!) <= distancia(latitude, longitude, b.lat!, b.lon!) ? a : b,
        );
        setPonto(perto.stop_id);
        const m = Math.round(distancia(latitude, longitude, perto.lat!, perto.lon!));
        setAviso(m > 2000 ? `O ponto desta linha mais perto de você fica a ${(m / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} km.` : null);
      },
      () => {
        setLocalizando(false);
        setAviso("Não deu para saber sua localização. Escolha o ponto na lista.");
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  function verQuandoChega(e: React.FormEvent) {
    e.preventDefault();
    if (linhaEscolhida && ponto) router.push(`/passageiro?linha=${encodeURIComponent(linhaEscolhida.linha)}&ponto=${encodeURIComponent(ponto)}`);
  }

  return (
    <form className="consulta" onSubmit={verQuandoChega}>
      <h1>Quando meu ônibus chega?</h1>

      <div className="campo">
        <label htmlFor="linha">Linha</label>
        <input
          id="linha"
          list="lista-linhas"
          inputMode="search"
          autoComplete="off"
          placeholder="Número ou nome, ex.: 483 ou Penha"
          value={texto}
          onChange={(e) => setTexto(e.target.value)}
        />
        <datalist id="lista-linhas">
          {linhas.map((l) => (
            <option key={l.linha} value={`${l.linha} · ${l.nome}`} />
          ))}
        </datalist>
        {texto && !linhaEscolhida && linhas.length > 0 && <span className="terciario">Escolha uma linha da lista.</span>}
      </div>

      {sentidos.length > 0 && (
        <fieldset className="opcoes">
          <legend>Sentido</legend>
          {sentidos.map((s) => (
            <label key={s} className={sentido === s ? "marcada" : ""}>
              <input type="radio" name="sentido" value={s} checked={sentido === s} onChange={() => setSentido(s)} />
              <b>Para {s}</b>
            </label>
          ))}
        </fieldset>
      )}

      {pontos.length > 0 && (
        <div className="campo">
          <label htmlFor="ponto">Ponto</label>
          <select id="ponto" value={ponto} onChange={(e) => setPonto(e.target.value)}>
            {pontos.map((p) => (
              <option key={p.stop_id} value={p.stop_id}>
                {p.stop_name}
              </option>
            ))}
          </select>
          <button type="button" className="botao" onClick={usarLocalizacao} disabled={localizando}>
            {localizando ? "Procurando o ponto mais perto…" : "Usar minha localização"}
          </button>
        </div>
      )}

      {aviso && <p className="secundario">{aviso}</p>}

      <button className="botao principal grande" type="submit" disabled={!linhaEscolhida || !ponto}>
        Ver quando chega
      </button>
    </form>
  );
}
