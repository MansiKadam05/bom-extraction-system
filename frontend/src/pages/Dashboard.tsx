import { AlertCircle, Download, FileJson, Layers, RefreshCw, ScanText, Upload, Workflow } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import BomTable from "../components/BomTable";
import FileInfo from "../components/FileInfo";
import Header from "../components/Header";
import JsonPreview from "../components/JsonPreview";
import MetadataCard from "../components/MetadataCard";
import PdfPreview from "../components/PdfPreview";
import ProgressPanel from "../components/ProgressPanel";
import Toasts from "../components/Toasts";
import UploadZone from "../components/UploadZone";
import WarningsPanel from "../components/WarningsPanel";
import { useExtraction } from "../hooks/useExtraction";
import { useToasts } from "../hooks/useToasts";
import { downloadServerJson, errorMessage, saveResult } from "../services/api";
import type { BomTable as BomTableT, ExtractionResult } from "../types/bom";
import { recomputeResult, toCleanExport } from "../utils/bom";

const STEPS = [
  ["Upload", "Drop a drawing PDF"],
  ["Analyse", "PyMuPDF + OCR read every page"],
  ["Detect", "BOM tables found by heading analysis"],
  ["Map", "Columns identified dynamically"],
  ["Export", "Review, edit, download JSON"],
];

export default function Dashboard() {
  const { phase, uploadPct, elapsed, jobId, result, error, extract, reset } = useExtraction();
  const { toasts, push, dismiss } = useToasts();
  const [file, setFile] = useState<File | null>(null);
  const [forceOcr, setForceOcr] = useState(false);
  const [working, setWorking] = useState<ExtractionResult | null>(null);
  const [includeMeta, setIncludeMeta] = useState(true);
  const [downloading, setDownloading] = useState(false);

  useEffect(() => setWorking(result), [result]);
  useEffect(() => {
    if (phase === "done" && result) {
      const n = result.summary.component_rows;
      if (result.bom_tables.length === 0) push("info", "Extraction finished, but no BOM table was found in this PDF.");
      else push("success", `Extracted ${n} component row(s) from ${result.bom_tables.length} BOM table(s).`);
    }
    if (phase === "error" && error) push("error", error);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [phase]);

  const busy = phase === "uploading" || phase === "processing";

  const onTableChange = useCallback(
    (idx: number, table: BomTableT) =>
      setWorking((w) => (w ? recomputeResult(w, w.bom_tables.map((t, i) => (i === idx ? table : t))) : w)),
    [],
  );

  const exported = useMemo(() => (working ? (includeMeta ? working : toCleanExport(working)) : null), [working, includeMeta]);

  const download = async () => {
    if (!working || !jobId || !file) return;
    setDownloading(true);
    try {
      let blob: Blob;
      if (includeMeta) {
        await saveResult(jobId, working); // server keeps the corrected version
        blob = await downloadServerJson(jobId);
      } else {
        blob = new Blob([JSON.stringify(toCleanExport(working), null, 2)], { type: "application/json" });
      }
      const a = document.createElement("a");
      a.href = URL.createObjectURL(blob);
      a.download = `${file.name.replace(/\.pdf$/i, "")}_bom.json`;
      a.click();
      URL.revokeObjectURL(a.href);
      push("success", "JSON downloaded.");
    } catch (e) {
      push("error", errorMessage(e));
    } finally {
      setDownloading(false);
    }
  };

  const startOver = () => {
    reset();
    setFile(null);
    setWorking(null);
    setForceOcr(false);
  };

  return (
    <div className="min-h-screen">
      <Toasts toasts={toasts} onDismiss={dismiss} />
      <Header />

      <section className="grid-bg bg-steel-800 text-white">
        <div className="mx-auto max-w-7xl px-4 py-8">
          <h1 className="text-2xl font-bold tracking-tight sm:text-3xl">Dynamic AI-Based BOM Extraction</h1>
          <p className="mt-2 max-w-3xl text-sm text-steel-200 sm:text-base">
            Upload a mechanical engineering drawing and get every Bill of Materials as structured JSON. Columns are discovered from
            each drawing - nothing is forced into a fixed template and missing values are never invented.
          </p>
          <ol className="mt-5 grid gap-2 text-xs sm:grid-cols-5">
            {STEPS.map(([t, d], i) => (
              <li key={t} className="rounded-md bg-white/10 px-3 py-2">
                <span className="font-semibold text-safety-400">{i + 1}. {t}</span>
                <span className="block text-steel-300">{d}</span>
              </li>
            ))}
          </ol>
        </div>
      </section>

      <main className="mx-auto max-w-7xl space-y-5 px-4 py-6">
        {!file && <UploadZone onFile={setFile} onReject={(m) => push("error", m)} />}

        {file && (
          <div className="grid gap-5 lg:grid-cols-5">
            <div className="lg:col-span-2">
              <div className="lg:sticky lg:top-4"><PdfPreview file={file} /></div>
            </div>

            <div className="space-y-5 lg:col-span-3">
              <section className="card p-4">
                <FileInfo file={file} />
                <div className="mt-4 flex flex-wrap items-center gap-3">
                  <button className="btn btn-primary" disabled={busy} onClick={() => extract(file, forceOcr)}>
                    {busy ? <RefreshCw className="h-4 w-4 animate-spin" /> : <Workflow className="h-4 w-4" />}
                    {phase === "done" || phase === "error" ? "Extract again" : "Extract BOM"}
                  </button>
                  <button className="btn btn-ghost" disabled={busy} onClick={startOver}>
                    <Upload className="h-4 w-4" /> Upload another PDF
                  </button>
                  <label className="ml-auto flex cursor-pointer items-center gap-2 text-sm text-steel-600" title="Ignore embedded text and read every page with OCR">
                    <input type="checkbox" className="h-4 w-4 accent-amber-500" checked={forceOcr} disabled={busy} onChange={(e) => setForceOcr(e.target.checked)} />
                    <ScanText className="h-4 w-4" /> Force OCR
                  </label>
                </div>
              </section>

              {busy && <ProgressPanel phase={phase} uploadPct={uploadPct} elapsed={elapsed} />}

              {phase === "error" && error && (
                <div className="flex items-start gap-3 rounded-lg border border-red-300 bg-red-50 p-4 text-sm text-red-900" role="alert">
                  <AlertCircle className="mt-0.5 h-5 w-5 shrink-0" />
                  <div>
                    <p className="font-semibold">Extraction failed</p>
                    <p>{error}</p>
                  </div>
                </div>
              )}

              {phase === "done" && working && (
                <>
                  <MetadataCard result={working} />
                  <WarningsPanel warnings={working.warnings} />

                  {working.bom_tables.length === 0 ? (
                    <div className="card p-6 text-center text-sm text-steel-600">
                      <Layers className="mx-auto mb-2 h-8 w-8 text-steel-400" />
                      No BOM table was detected. If this drawing is a scan, try "Force OCR" and extract again.
                    </div>
                  ) : (
                    working.bom_tables.map((t, i) => <BomTable key={t.table_id} table={t} onChange={(nt) => onTableChange(i, nt)} />)
                  )}

                  <div className="card flex flex-wrap items-center gap-3 p-4">
                    <button className="btn btn-primary" onClick={download} disabled={downloading}>
                      <Download className="h-4 w-4" /> {downloading ? "Preparing..." : "Download JSON"}
                    </button>
                    <label className="flex cursor-pointer items-center gap-2 text-sm text-steel-600">
                      <input type="checkbox" className="h-4 w-4 accent-amber-500" checked={includeMeta} onChange={(e) => setIncludeMeta(e.target.checked)} />
                      <FileJson className="h-4 w-4" /> Include confidence &amp; review metadata
                    </label>
                  </div>

                  {exported && <JsonPreview data={exported} />}
                </>
              )}
            </div>
          </div>
        )}
      </main>

      <footer className="px-4 pb-8 text-center text-xs text-steel-500">
        React - Express - FastAPI - PyMuPDF - OpenCV - Tesseract
      </footer>
    </div>
  );
}
