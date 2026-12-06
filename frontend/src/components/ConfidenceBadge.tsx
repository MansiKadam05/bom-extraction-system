import { confidenceLevel } from "../utils/bom";

const styles = {
  high: "bg-emerald-100 text-emerald-800 ring-emerald-200",
  medium: "bg-amber-100 text-amber-800 ring-amber-200",
  low: "bg-red-100 text-red-800 ring-red-200",
};

export default function ConfidenceBadge({ value, title }: { value: number; title?: string }) {
  const level = confidenceLevel(value);
  return (
    <span title={title ?? `${level} confidence`} className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-semibold ring-1 ring-inset ${styles[level]}`}>
      {Math.round(value * 100)}%
    </span>
  );
}
