"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import { hora } from "@/lib/formato";
import type { EstadoFonte, MapaLinha } from "@/lib/tipos";

/** O que mais está acontecendo em volta do caso, e se as fontes de dados estão confiáveis agora. */
export function Contexto({ mapa }: { mapa: MapaLinha | null }) {
  const [fontes, setFontes] = useState<EstadoFonte[]>([]);

  useEffect(() => {
    const carregar = () => api.fontes().then(setFontes).catch(() => setFontes([]));
    carregar();
    const t = setInterval(carregar, 30000);
    return () => clearInterval(t);
  }, []);

  return (
    <section className="cartao" aria-label="Contexto">
      <div className="cartao-cab">
        <h2>Contexto</h2>
      </div>
      <div className="cartao-corpo">
        <div>
          <span className="rotulo-secao">Chuva perto do ponto (Alerta Rio)</span>
          {mapa?.chuva_proxima.length ? (
            <ul className="lista-simples">
              {mapa.chuva_proxima.map((e) => (
                <li key={e.nome}>
                  <span>
                    <b>{e.nome}</b> <span className="terciario">a {e.distancia_km?.toLocaleString("pt-BR")} km</span>
                  </span>
                  <span className={(e.mm_1h ?? 0) > 5 ? "etiqueta media" : "etiqueta"}>
                    {e.intensidade} · {(e.mm_1h ?? 0).toLocaleString("pt-BR")} mm/h
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="secundario">Sem leitura de chuva agora.</p>
          )}
        </div>
        <div>
          <span className="rotulo-secao">Fontes de dados</span>
          <ul className="lista-simples">
            {fontes.map((f) => (
              <li key={f.id} title={f.detalhe}>
                <span>{f.nome}</span>
                <span className={f.disponivel ? "etiqueta ok" : "etiqueta alta"}>
                  {f.disponivel ? `ok · ${f.ultimo_ok ? hora(f.ultimo_ok) : ""}` : "indisponível"}
                </span>
              </li>
            ))}
          </ul>
        </div>
      </div>
    </section>
  );
}
