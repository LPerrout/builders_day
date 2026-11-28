"use client";

import type * as Leaflet from "leaflet";
import { useEffect, useRef } from "react";
import type { EstacaoChuva, ParadaMapa, Situacao, VeiculoAoVivo } from "@/lib/tipos";

export interface CamadaTracado {
  pontos: [number, number][];
  destaque: boolean;
  rotulo: string;
}

export interface PropsMapa {
  tracados: CamadaTracado[];
  paradas: ParadaMapa[];
  veiculos: VeiculoAoVivo[];
  chuva?: EstacaoChuva[];
  foco?: ParadaMapa | null;
  rotuloFoco?: string;
  /** muda quando o assunto do mapa muda (outra linha/ponto): reenquadra a vista */
  chaveVista: string;
  /** "linha": mostra o trajeto inteiro (operador). "foco": o ponto e os ônibus chegando (passageiro). */
  enquadrar?: "linha" | "foco";
  altura?: number;
}

const COR_SITUACAO: Record<Situacao, string> = {
  movimento: "#0B4EA2",
  parado: "#B42318",
  ponto_final: "#7E8792",
  indefinido: "#4F5862",
};

function iconeOnibus(L: typeof Leaflet, v: VeiculoAoVivo) {
  const cor = COR_SITUACAO[v.situacao];
  const rumo = v.rumo ?? 0;
  const seta = v.rumo == null
    ? `<circle cx="12" cy="12" r="6" fill="${cor}" stroke="#fff" stroke-width="2"/>`
    : `<g transform="rotate(${rumo} 12 12)"><path d="M12 2.5 20 20.5 12 16 4 20.5Z" fill="${cor}" stroke="#fff" stroke-width="1.8" stroke-linejoin="round"/></g>`;
  return L.divIcon({
    className: "",
    iconSize: [24, 24],
    iconAnchor: [12, 12],
    html: `<svg width="24" height="24" viewBox="0 0 24 24" aria-hidden="true">${seta}</svg>`,
  });
}

function iconeChuva(L: typeof Leaflet, e: EstacaoChuva) {
  const mm = e.mm_1h ?? 0;
  const cor = mm > 25 ? "#B42318" : mm > 5 ? "#A64B00" : mm > 0 ? "#0B6A87" : "#7E8792";
  return L.divIcon({
    className: "",
    iconSize: [70, 22],
    iconAnchor: [11, 11],
    html: `<div style="display:flex;align-items:center;gap:4px;font:600 11px 'Public Sans',sans-serif;color:${cor};white-space:nowrap">
      <svg width="18" height="18" viewBox="0 0 24 24"><path d="M12 3s6 7 6 11a6 6 0 0 1-12 0c0-4 6-11 6-11z" fill="${cor}" opacity=".9"/></svg>${mm.toLocaleString("pt-BR")} mm/h</div>`,
  });
}

/** Mapa do Leaflet carregado só no navegador. Redesenha as camadas quando os dados mudam. */
export function Mapa({ tracados, paradas, veiculos, chuva = [], foco, rotuloFoco, chaveVista, altura = 420, enquadrar = "linha" }: PropsMapa) {
  const elemento = useRef<HTMLDivElement>(null);
  const mapa = useRef<Leaflet.Map | null>(null);
  const camadas = useRef<Leaflet.LayerGroup | null>(null);
  const leaflet = useRef<typeof Leaflet | null>(null);
  const vista = useRef<string | null>(null);
  // o desenho sempre lê as props mais recentes: os dados podem chegar antes do Leaflet terminar de carregar
  const props = useRef({ tracados, paradas, veiculos, chuva, foco, rotuloFoco, chaveVista, enquadrar });
  props.current = { tracados, paradas, veiculos, chuva, foco, rotuloFoco, chaveVista, enquadrar };

  useEffect(() => {
    let cancelado = false;
    (async () => {
      const L = (await import("leaflet")).default;
      if (cancelado || !elemento.current || mapa.current) return;
      leaflet.current = L;
      const m = L.map(elemento.current, { zoomControl: true, attributionControl: true, zoomSnap: 0.25 }).setView([-22.9, -43.3], 11);
      // OpenStreetMap: aberto, com atribuição. O CSS deixa o fundo em cinza para os dados se destacarem.
      L.tileLayer("https://tile.openstreetmap.org/{z}/{x}/{y}.png", {
        maxZoom: 19,
        attribution: '&copy; <a href="https://www.openstreetmap.org/copyright">colaboradores do OpenStreetMap</a>',
      }).addTo(m);
      mapa.current = m;
      camadas.current = L.layerGroup().addTo(m);
      desenhar();
    })();
    return () => {
      cancelado = true;
      mapa.current?.remove();
      mapa.current = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  useEffect(() => {
    desenhar();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [tracados, paradas, veiculos, chuva, foco, chaveVista]);

  function desenhar() {
    const L = leaflet.current;
    const m = mapa.current;
    const g = camadas.current;
    if (!L || !m || !g) return;
    const { tracados, paradas, veiculos, chuva, foco, rotuloFoco, chaveVista, enquadrar } = props.current;
    g.clearLayers();

    for (const t of [...tracados].sort((a, b) => Number(a.destaque) - Number(b.destaque))) {
      L.polyline(t.pontos, {
        color: t.destaque ? "#0B4EA2" : "#9AA3AD",
        weight: t.destaque ? 5 : 3,
        opacity: t.destaque ? 0.9 : 0.7,
      })
        .bindTooltip(t.rotulo, { sticky: true })
        .addTo(g);
    }
    for (const p of paradas) {
      L.circleMarker([p.lat, p.lon], { radius: 3.5, color: "#4F5862", weight: 1.5, fillColor: "#fff", fillOpacity: 1 })
        .bindTooltip(p.nome)
        .addTo(g);
    }
    for (const e of chuva) {
      L.marker([e.lat, e.lon], { icon: iconeChuva(L, e), interactive: true })
        .bindTooltip(`Pluviômetro ${e.nome} (Alerta Rio): ${e.intensidade}`)
        .addTo(g);
    }
    if (foco) {
      L.circleMarker([foco.lat, foco.lon], { radius: 13, color: "#B42318", weight: 3, fillColor: "#B42318", fillOpacity: 0.15 })
        .bindTooltip(rotuloFoco ?? foco.nome, { permanent: true, direction: "top", offset: [0, -12] })
        .addTo(g);
    }
    for (const v of veiculos) {
      const vel = v.velocidade_kmh == null ? "" : ` · ${Math.round(v.velocidade_kmh)} km/h`;
      L.marker([v.lat, v.lon], { icon: iconeOnibus(L, v), zIndexOffset: 500 })
        .bindTooltip(`${v.id_veiculo} → ${v.destino ?? "?"} · ${v.situacao_texto}${vel} · posição de ${v.idade_s} s atrás`)
        .addTo(g);
    }

    if (vista.current !== chaveVista) {
      const limites = L.latLngBounds([]);
      if (enquadrar === "foco" && foco) {
        limites.extend([foco.lat, foco.lon]);
        veiculos.forEach((v) => limites.extend([v.lat, v.lon]));
        if (veiculos.length === 0) limites.extend(L.latLng(foco.lat, foco.lon).toBounds(1500));
      } else {
        tracados.filter((t) => t.destaque).forEach((t) => t.pontos.forEach((p) => limites.extend(p)));
        if (!limites.isValid()) tracados.forEach((t) => t.pontos.forEach((p) => limites.extend(p)));
      }
      if (limites.isValid()) {
        m.invalidateSize();
        m.fitBounds(limites, { maxZoom: 16, paddingTopLeft: [40, 56], paddingBottomRight: [40, 24] });
        vista.current = chaveVista;
      }
    }
  }

  return <div ref={elemento} className="mapa" style={{ height: altura }} role="region" aria-label="Mapa da linha" />;
}
