import { Ruler } from "lucide-react";
import type { ExtractionResult } from "../types/bom";
import { prettyLabel } from "../utils/bom";

export default function MetadataCard({ result }: { result: ExtractionResult }) {
  const meta = Object.entries(result.drawing_metadata);
  const info = result.document_info;
  return (
    <section className="card">
      <h2 className="card-title"><Ruler className="h-4 w-4" /> Drawing metadata</h2>
      <div className="grid grid-cols-2 gap-x-6 gap-y-3 p-4 text-sm sm:grid-cols-3">
        {meta.length === 0 && <p className="col-span-full text-steel-500">No title-block values (drawing number, revision, ...) could be read from this drawing.</p>}
        {meta.map(([k, v]) => (
          <div key={k}>
            <dt className="text-xs uppercase tracking-wide text-steel-500">{prettyLabel(k)}</dt>
            <dd className="font-mono font-semibold text-steel-900">{v}</dd>
          </div>
        ))}
      </div>
      <div className="flex flex-wrap gap-x-6 gap-y-1 border-t border-steel-200 px-4 py-2 text-xs text-steel-500">
        <span>{info.page_count} page(s)</span>
        <span>{info.ocr_used ? "OCR used on scanned page(s)" : "Embedded text"}</span>
        <span>Engine: {info.pdf_backend}</span>
        <span>{info.processing_seconds}s</span>
      </div>
    </section>
  );
}
