import { useEffect, useRef, useState } from "react";
import type { Agent } from "./types";
import { character, room, cat, homes, WORLD_W, WORLD_H } from "./pixels";
export function Avatar({ agent, size = 36 }: { agent: Agent; size?: number }) {
  const ref = useRef<HTMLCanvasElement>(null);
  useEffect(() => {
    const c = ref.current?.getContext("2d");
    if (!c) return;
    c.clearRect(0, 0, 32, 40);
    character(c, 16, 35, agent.color, agent.id);
  }, [agent]);
  return (
    <canvas
      className="avatar"
      width={32}
      height={40}
      ref={ref}
      style={{ width: size, height: size * 1.25 }}
      aria-hidden="true"
    />
  );
}
export default function Office({
  agents,
  selected,
  onSelect,
  paused,
  grid,
  zoom,
}: {
  agents: Agent[];
  selected: string | null;
  onSelect: (id: string) => void;
  paused: boolean;
  grid: boolean;
  zoom: number;
}) {
  const ref = useRef<HTMLCanvasElement>(null);
  const hit = useRef<{ id: string; x: number; y: number }[]>([]);
  const sceneTime = useRef(0);
  const [tip, setTip] = useState<string | null>(null);
  useEffect(() => {
    const canvas = ref.current;
    if (!canvas) return;
    const c = canvas.getContext("2d");
    if (!c) return;
    let frame = 0,
      last = performance.now(),
      time = sceneTime.current;
    const render = (now: number) => {
      if (!paused) time += (now - last) / 1000;
      last = now;
      sceneTime.current = time;
      const rect = canvas.getBoundingClientRect(),
        dpr = window.devicePixelRatio || 1;
      const w = Math.round(rect.width * dpr),
        h = Math.round(rect.height * dpr);
      if (canvas.width !== w || canvas.height !== h) {
        canvas.width = w;
        canvas.height = h;
      }
      c.setTransform(1, 0, 0, 1, 0, 0);
      c.clearRect(0, 0, w, h);
      c.imageSmoothingEnabled = false;
      const scale = Math.min(w / WORLD_W, h / WORLD_H) * zoom;
      const ox = (w - WORLD_W * scale) / 2,
        oy = (h - WORLD_H * scale) / 2;
      c.translate(Math.round(ox), Math.round(oy));
      c.scale(scale, scale);
      room(c, grid);
      hit.current = [];
      const positions = agents
        .map((a, index) => {
          const home = homes[a.id] || homes.supervisor;
          // Idle motion is ambience, never shown as execution or fabricated work.
          const phase = time * 0.18 + index * 1.6;
          const walk = a.enabled && Math.sin(phase) > 0.72;
          const progress = walk ? (Math.sin(phase) - 0.72) / 0.28 : 0;
          const excursion = Math.sin(progress * Math.PI);
          const x = home.x + Math.round(excursion * 18 * (index % 2 ? -1 : 1));
          const y = home.y + Math.round(excursion * 4);
          return { a, x, y, step: walk ? Math.floor(time * 5) % 2 : 0 };
        })
        .sort((a, b) => a.y - b.y);
      for (const { a, x, y, step } of positions) {
        character(c, x, y, a.color, a.id, step, selected === a.id);
        hit.current.push({
          id: a.id,
          x: (x * scale) / dpr + ox / dpr,
          y: (y * scale) / dpr + oy / dpr,
        });
        if (selected === a.id || tip === a.id) {
          c.font = "10px monospace";
          const label = a.name,
            tw = c.measureText(label).width;
          c.fillStyle = "#18232c";
          c.fillRect(Math.round(x - tw / 2 - 7), y - 56, tw + 14, 16);
          c.fillStyle = "#d6e4cc";
          c.fillRect(x - 2, y - 40, 4, 3);
          c.fillText(label, Math.round(x - tw / 2), y - 45);
        }
      }
      cat(c, time);
      frame = requestAnimationFrame(render);
    };
    frame = requestAnimationFrame(render);
    return () => cancelAnimationFrame(frame);
  }, [agents, selected, paused, grid, zoom, tip]);
  return (
    <canvas
      ref={ref}
      className="office-canvas"
      role="img"
      aria-label="Besh AI agentli jonli piksel ofis. Agentni tanlash uchun ustiga bosing yoki pastdagi kartalardan foydalaning."
      onPointerMove={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        const h = hit.current.find(
          (p) =>
            Math.abs(p.x - (e.clientX - box.left)) < 22 &&
            Math.abs(p.y - 18 - (e.clientY - box.top)) < 32,
        );
        setTip(h?.id || null);
        e.currentTarget.style.cursor = h ? "pointer" : "default";
      }}
      onPointerLeave={() => setTip(null)}
      onClick={(e) => {
        const box = e.currentTarget.getBoundingClientRect();
        const h = hit.current.find(
          (p) =>
            Math.abs(p.x - (e.clientX - box.left)) < 24 &&
            Math.abs(p.y - 18 - (e.clientY - box.top)) < 34,
        );
        if (h) onSelect(h.id);
      }}
    />
  );
}
