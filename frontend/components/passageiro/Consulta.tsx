"use client";

import { useRouter } from "next/navigation";
import { useEffect, useMemo, useRef, useState } from "react";
import { api } from "@/lib/api";
import type { LinhaDemo, Ponto } from "@/lib/tipos";

function distancia(la1: number, lo1: number, la2: number, lo2: number) {
  const k = Math.PI / 180;
  const x = (lo2 - lo1) * k * Math.cos(((la1 + la2) * k) / 2);
  const y = (la2 - la1) * k;
  return 6371000 * Math.hypot(x, y);
}

/** Compara sem acento e sem diferença de maiúsculas: "irajá" acha "Irajá". */
const normalizar = (s: string) =>
  s
    .normalize("NFD")
    .replace(/[̀-ͯ]/g, "")
    .toLowerCase()
    .trim();

/** Tela 1: escolher linha (busca por número ou nome), sentido e ponto. */
export function Consulta({ linhaInicial }: { linhaInicial: string }) {
  const router = useRouter();
  const [linhas, setLinhas] = useState<LinhaDemo[]>([]);
  const [busca, setBusca] = useState("");
  const [abertas, setAbertas] = useState(false);
  const [destaque, setDestaque] = useState(0);
  const [escolhida, setEscolhida] = useState<LinhaDemo | null>(null);
  const [detalhe, setDetalhe] = useState<LinhaDemo | null>(null);
  const [sentido, setSentido] = useState("");
  const [ponto, setPonto] = useState("");
  const [aviso, setAviso] = useState<string | null>(null);
  const [localizando, setLocalizando] = useState(false);
  const pedido = useRef(0);

  useEffect(() => {
    api
      .linhas()
      .then((ls) => {
        setLinhas(ls);
        const inicial = ls.find((l) => l.linha === linhaInicial);
        if (inicial) escolher(inicial);
      })
      .catch(() => setAviso("Não foi possível carregar as linhas. Recarregue a página."));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const sugestoes = useMemo(() => {
    const q = normalizar(busca);
    if (!q) return [];
    const porNumero = linhas.filter((l) => normalizar(l.linha).startsWith(q));
    const porNome = linhas.filter((l) => !porNumero.includes(l) && normalizar(l.nome).includes(q));
    return [...porNumero, ...porNome].slice(0, 8);
  }, [busca, linhas]);

  function escolher(l: LinhaDemo) {
    setEscolhida(l);
    setBusca(`${l.linha} · ${l.nome}`);
    setAbertas(false);
    setDetalhe(null);
    setSentido("");
    setPonto("");
    setAviso(null);
    const meu = ++pedido.current; // ignora respostas de linhas escolhidas antes
    api
      .linha(l.linha)
      .then((d) => {
        if (meu !== pedido.current) return;
        setDetalhe(d);
        const sentidos = [...new Set(d.pontos.map((p) => p.sentido))];
        if (sentidos.length === 1) setSentido(sentidos[0]);
      })
      .catch(() => meu === pedido.current && setAviso("Não foi possível carregar os pontos desta linha."));
  }

  const sentidos = useMemo(() => [...new Set(detalhe?.pontos.map((p) => p.sentido) ?? [])], [detalhe]);
  const pontos = useMemo(() => {
    const vistos = new Set<string>();
    return (detalhe?.pontos ?? []).filter((p) => p.sentido === sentido && !vistos.has(p.stop_id) && vistos.add(p.stop_id));
  }, [detalhe, sentido]);

  function trocarSentido(s: string) {
    setSentido(s);
    setPonto("");
    setAviso(null);
  }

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
        const candidatos = pontos.filter((p): p is Ponto & { lat: number; lon: number } => p.lat != null && p.lon != null);
        if (!candidatos.length) return;
        const perto = candidatos.reduce((a, b) => (distancia(latitude, longitude, a.lat, a.lon) <= distancia(latitude, longitude, b.lat, b.lon) ? a : b));
        setPonto(perto.stop_id);
        const m = Math.round(distancia(latitude, longitude, perto.lat, perto.lon));
        setAviso(
          m > 1500
            ? `O ponto desta linha mais perto de você é ${perto.stop_name}, a ${(m / 1000).toLocaleString("pt-BR", { maximumFractionDigits: 1 })} km.`
            : `Ponto mais perto de você: ${perto.stop_name}, a ${m} m.`,
        );
      },
      () => {
        setLocalizando(false);
        setAviso("Não deu para saber sua localização. Escolha o ponto na lista.");
      },
      { enableHighAccuracy: true, timeout: 10000 },
    );
  }

  function teclas(e: React.KeyboardEvent<HTMLInputElement>) {
    if (!abertas || sugestoes.length === 0) return;
    if (e.key === "ArrowDown") {
      e.preventDefault();
      setDestaque((d) => Math.min(d + 1, sugestoes.length - 1));
    } else if (e.key === "ArrowUp") {
      e.preventDefault();
      setDestaque((d) => Math.max(d - 1, 0));
    } else if (e.key === "Enter") {
      e.preventDefault();
      escolher(sugestoes[destaque]);
    } else if (e.key === "Escape") {
      setAbertas(false);
    }
  }

  function verQuandoChega(e: React.FormEvent) {
    e.preventDefault();
    if (escolhida && ponto)
      router.push(`/passageiro?linha=${encodeURIComponent(escolhida.linha)}&ponto=${encodeURIComponent(ponto)}&sentido=${encodeURIComponent(sentido)}`);
  }

  return (
    <form className="consulta" onSubmit={verQuandoChega}>
      <h1>Quando meu ônibus chega?</h1>

      <div className="campo busca-linha">
        <label htmlFor="linha">1. Linha</label>
        <input
          id="linha"
          type="search"
          role="combobox"
          aria-expanded={abertas && sugestoes.length > 0}
          aria-controls="sugestoes-linha"
          aria-autocomplete="list"
          autoComplete="off"
          enterKeyHint="search"
          placeholder="Número ou nome, ex.: 483 ou Penha"
          value={busca}
          onChange={(e) => {
            setBusca(e.target.value);
            setAbertas(true);
            setDestaque(0);
            if (escolhida) {
              setEscolhida(null);
              setDetalhe(null);
              setSentido("");
              setPonto("");
            }
          }}
          onFocus={() => busca && !escolhida && setAbertas(true)}
          onKeyDown={teclas}
        />
        {abertas && sugestoes.length > 0 && (
          <ul id="sugestoes-linha" className="sugestoes" role="listbox">
            {sugestoes.map((l, i) => (
              <li key={l.linha} role="option" aria-selected={i === destaque}>
                <button type="button" onMouseDown={(e) => e.preventDefault()} onClick={() => escolher(l)}>
                  <span className="letreiro-linha pequeno">{l.linha}</span>
                  <span>{l.nome}</span>
                </button>
              </li>
            ))}
          </ul>
        )}
        {busca && !escolhida && linhas.length > 0 && sugestoes.length === 0 && <span className="terciario">Nenhuma linha encontrada com “{busca}”.</span>}
      </div>

      {escolhida && !detalhe && !aviso && <p className="terciario">Carregando os pontos da linha…</p>}

      {sentidos.length > 0 && (
        <fieldset className="opcoes">
          <legend>2. Para onde você vai?</legend>
          {sentidos.map((s) => (
            <label key={s} className={sentido === s ? "marcada" : ""}>
              <input type="radio" name="sentido" value={s} checked={sentido === s} onChange={() => trocarSentido(s)} />
              <b>Para {s}</b>
            </label>
          ))}
        </fieldset>
      )}

      {sentido && pontos.length > 0 && (
        <div className="campo">
          <label htmlFor="ponto">3. Em qual ponto você está?</label>
          <select id="ponto" value={ponto} onChange={(e) => setPonto(e.target.value)}>
            <option value="" disabled>
              Escolha o ponto
            </option>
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

      {aviso && <p className="secundario" role="status">{aviso}</p>}

      <button className="botao principal grande" type="submit" disabled={!escolhida || !sentido || !ponto}>
        Ver quando chega
      </button>
    </form>
  );
}
