import { AlertTriangle, CheckCircle2, Info, X } from "lucide-react";
import type { Toast } from "../hooks/useToasts";

const styles = {
  success: { cls: "border-emerald-300 bg-emerald-50 text-emerald-900", Icon: CheckCircle2 },
  error: { cls: "border-red-300 bg-red-50 text-red-900", Icon: AlertTriangle },
  info: { cls: "border-steel-300 bg-white text-steel-800", Icon: Info },
} as const;

export default function Toasts({ toasts, onDismiss }: { toasts: Toast[]; onDismiss: (id: number) => void }) {
  return (
    <div className="pointer-events-none fixed right-4 top-4 z-50 flex w-full max-w-sm flex-col gap-2" role="status" aria-live="polite">
      {toasts.map((t) => {
        const { cls, Icon } = styles[t.kind];
        return (
          <div key={t.id} className={`pointer-events-auto flex items-start gap-3 rounded-md border px-4 py-3 text-sm shadow-lg ${cls}`}>
            <Icon className="mt-0.5 h-4 w-4 shrink-0" />
            <p className="flex-1">{t.text}</p>
            <button onClick={() => onDismiss(t.id)} aria-label="Dismiss" className="opacity-60 hover:opacity-100">
              <X className="h-4 w-4" />
            </button>
          </div>
        );
      })}
    </div>
  );
}
