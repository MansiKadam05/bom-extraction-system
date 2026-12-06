import { Activity, Cog } from "lucide-react";
import { useEffect, useState } from "react";
import { checkHealth } from "../services/api";

function Dot({ ok, label }: { ok: boolean | null; label: string }) {
  const color = ok === null ? "bg-steel-400" : ok ? "bg-emerald-400" : "bg-red-400";
  return (
    <span className="inline-flex items-center gap-1.5 rounded-full bg-steel-800 px-2.5 py-1 text-xs text-steel-200">
      <span className={`h-2 w-2 rounded-full ${color}`} /> {label}
    </span>
  );
}

export default function Header() {
  const [health, setHealth] = useState<{ backend: boolean; documentService: boolean } | null>(null);
  useEffect(() => {
    let live = true;
    const tick = () => checkHealth().then((h) => live && setHealth(h));
    tick();
    const t = setInterval(tick, 15000);
    return () => {
      live = false;
      clearInterval(t);
    };
  }, []);

  return (
    <header className="bg-steel-900 text-white">
      <div className="mx-auto flex max-w-7xl flex-wrap items-center justify-between gap-3 px-4 py-3">
        <div className="flex items-center gap-3">
          <div className="rounded-md bg-safety-500 p-2 text-steel-900">
            <Cog className="h-5 w-5" />
          </div>
          <div>
            <p className="text-sm font-bold leading-tight tracking-wide">BOM EXTRACTOR</p>
            <p className="text-xs text-steel-300">Mechanical drawing automation</p>
          </div>
        </div>
        <div className="flex items-center gap-2" title="Live status of the three services">
          <Activity className="h-4 w-4 text-steel-400" />
          <Dot ok={health?.backend ?? null} label="Express API" />
          <Dot ok={health ? health.documentService : null} label="Python service" />
        </div>
      </div>
    </header>
  );
}
