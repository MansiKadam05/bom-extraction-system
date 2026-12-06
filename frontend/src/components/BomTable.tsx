import { AlertTriangle, FileSearch, Pencil, Plus, Trash2 } from "lucide-react";
import type { BomTable as BomTableT } from "../types/bom";
import { addRow, deleteRow, prettyLabel, updateCell } from "../utils/bom";
import ConfidenceBadge from "./ConfidenceBadge";

interface Props {
  table: BomTableT;
  onChange: (t: BomTableT) => void;
}

export default function BomTable({ table, onChange }: Props) {
  const total = table.summary.total_quantity;
  return (
    <section className="card overflow-hidden">
      <div className="flex flex-wrap items-start justify-between gap-3 border-b border-steel-200 px-4 py-3">
        <div>
          <h3 className="flex items-center gap-2 text-sm font-semibold uppercase tracking-wide text-steel-700">
            <FileSearch className="h-4 w-4" /> BOM table {table.table_id}
            <span className="rounded bg-steel-100 px-1.5 py-0.5 text-xs font-medium normal-case text-steel-600">page {table.page}</span>
            <span className="rounded bg-steel-100 px-1.5 py-0.5 text-xs font-medium normal-case text-steel-600">{table.extraction_method}</span>
          </h3>
          {table.title && <p className="mt-1 text-xs text-steel-500">{table.title}</p>}
        </div>
        <div className="flex flex-wrap items-center gap-4 text-sm">
          <span className="text-steel-600">
            <b className="text-steel-900">{table.rows.length}</b> components
          </span>
          {typeof total === "number" && (
            <span className="text-steel-600" title={String(table.summary.total_quantity_note ?? "")}>
              total qty <b className="text-steel-900">{total}</b>
            </span>
          )}
          <span className="flex items-center gap-1 text-steel-600">table confidence <ConfidenceBadge value={table.confidence} /></span>
        </div>
      </div>

      <div className="overflow-x-auto">
        <table className="min-w-full text-sm">
          <thead className="bg-steel-800 text-left text-xs uppercase tracking-wide text-steel-100">
            <tr>
              <th className="w-10 px-2 py-2 text-center">#</th>
              {table.columns.map((c) => (
                <th key={c.key} className="min-w-[110px] px-2 py-2 align-bottom">
                  <div>{prettyLabel(c.key)}{c.unit ? ` (${c.unit})` : ""}</div>
                  <div className="mt-0.5 text-[10px] font-normal normal-case text-steel-300" title="Heading as printed on the drawing">
                    {c.original_heading}{!c.standard_field && " - kept as printed"}
                  </div>
                </th>
              ))}
              <th className="w-20 px-2 py-2 text-center">Conf.</th>
              <th className="w-10 px-2 py-2" />
            </tr>
          </thead>
          <tbody className="divide-y divide-steel-100">
            {table.rows.map((row, ri) => {
              const meta = table.row_meta[ri];
              const review = meta?.needs_review && !meta?.edited;
              return (
                <tr key={ri} className={`${review ? "bg-amber-50" : "bg-white"} ${meta?.edited ? "border-l-4 border-l-sky-400" : "border-l-4 border-l-transparent"}`}>
                  <td className="px-2 py-1 text-center text-xs text-steel-400">{ri + 1}</td>
                  {table.columns.map((c) => {
                    const v = row[c.key];
                    const shown = v === undefined ? "" : String(v);
                    return (
                      <td key={c.key} className="px-1 py-1">
                        <input
                          key={`${ri}-${c.key}-${shown}`}
                          defaultValue={shown}
                          aria-label={`${prettyLabel(c.key)}, row ${ri + 1}`}
                          placeholder="-"
                          onKeyDown={(e) => e.key === "Enter" && (e.target as HTMLInputElement).blur()}
                          onBlur={(e) => e.target.value !== shown && onChange(updateCell(table, ri, c.key, e.target.value))}
                          className="w-full rounded border border-transparent bg-transparent px-1.5 py-1 hover:border-steel-300 focus:border-safety-500 focus:bg-white focus:outline-none"
                        />
                      </td>
                    );
                  })}
                  <td className="px-2 py-1 text-center">
                    {meta?.manual ? (
                      <span className="text-xs text-sky-600">manual</span>
                    ) : (
                      <span className="inline-flex items-center gap-1">
                        {meta && <ConfidenceBadge value={meta.confidence} />}
                        {meta?.edited && <Pencil className="h-3 w-3 text-sky-500" aria-label="edited" />}
                        {review && (
                          <span title={meta.warnings.join("\n") || "Flagged for manual review"}>
                            <AlertTriangle className="h-4 w-4 text-amber-600" />
                          </span>
                        )}
                      </span>
                    )}
                  </td>
                  <td className="px-1 py-1 text-center">
                    <button className="rounded p-1 text-steel-400 hover:bg-red-50 hover:text-red-600" aria-label={`Delete row ${ri + 1}`} onClick={() => onChange(deleteRow(table, ri))}>
                      <Trash2 className="h-4 w-4" />
                    </button>
                  </td>
                </tr>
              );
            })}
          </tbody>
        </table>
      </div>

      <div className="flex flex-wrap items-center justify-between gap-2 border-t border-steel-200 px-4 py-2">
        <p className="text-xs text-steel-500">Click any cell to edit it. Clearing a cell removes that field from the JSON.</p>
        <button className="btn btn-ghost !py-1 text-xs" onClick={() => onChange(addRow(table))}>
          <Plus className="h-3.5 w-3.5" /> Add row
        </button>
      </div>

      {table.warnings.length > 0 && (
        <ul className="space-y-1 border-t border-amber-200 bg-amber-50 px-4 py-2 text-xs text-amber-900">
          {table.warnings.map((w, i) => (
            <li key={i} className="flex gap-1.5"><AlertTriangle className="mt-0.5 h-3 w-3 shrink-0" /> {w}</li>
          ))}
        </ul>
      )}
    </section>
  );
}
