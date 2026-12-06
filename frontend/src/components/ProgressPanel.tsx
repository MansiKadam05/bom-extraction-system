import { CheckCircle2, Loader2 } from "lucide-react";
import type { Phase } from "../hooks/useExtraction";

const STEPS = [
  { id: "uploading", label: "Uploading PDF to the Express API" },
  { id: "processing", label: "Python service: reading pages, detecting BOM tables, mapping fields" },
  { id: "done", label: "Validating and building JSON" },
];

export default function ProgressPanel({ phase, uploadPct, elapsed }: { phase: Phase; uploadPct: number; elapsed: number }) {
  const active = phase === "uploading" ? 0 : phase === "processing" ? 1 : 2;
  return (
    <div className="card p-4">
      <div className="mb-3 flex items-center justify-between text-sm">
        <span className="font-semibold text-steel-800">Extracting BOM...</span>
        <span className="text-steel-500">{elapsed}s</span>
      </div>
      <div className="relative h-2 overflow-hidden rounded-full bg-steel-100">
        {phase === "uploading" ? (
          <div className="h-full bg-safety-500 transition-all" style={{ width: `${uploadPct}%` }} />
        ) : (
          <div className="indeterminate absolute h-full w-1/4 rounded-full bg-safety-500" />
        )}
      </div>
      <ol className="mt-4 space-y-2 text-sm">
        {STEPS.slice(0, 2).map((s, i) => (
          <li key={s.id} className={`flex items-center gap-2 ${i <= active ? "text-steel-800" : "text-steel-400"}`}>
            {i < active ? <CheckCircle2 className="h-4 w-4 text-emerald-500" /> : i === active ? <Loader2 className="h-4 w-4 animate-spin text-safety-600" /> : <span className="h-4 w-4 rounded-full border border-steel-300" />}
            {s.label}
            {i === 0 && phase === "uploading" && <span className="text-steel-500">({uploadPct}%)</span>}
          </li>
        ))}
      </ol>
      {elapsed > 20 && phase === "processing" && (
        <p className="mt-3 text-xs text-steel-500">Large or scanned drawings need OCR and can take a minute or more.</p>
      )}
    </div>
  );
}
