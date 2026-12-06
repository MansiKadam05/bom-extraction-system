import { useCallback, useEffect, useRef, useState } from "react";
import { errorMessage, pollResult, startExtraction, uploadPdf } from "../services/api";
import type { ExtractionResult } from "../types/bom";

export type Phase = "idle" | "uploading" | "processing" | "done" | "error";

const POLL_MS = 400;
const MAX_WAIT_MS = 10 * 60 * 1000;

export function useExtraction() {
  const [phase, setPhase] = useState<Phase>("idle");
  const [uploadPct, setUploadPct] = useState(0);
  const [elapsed, setElapsed] = useState(0);
  const [jobId, setJobId] = useState<string | null>(null);
  const [result, setResult] = useState<ExtractionResult | null>(null);
  const [error, setError] = useState<string | null>(null);
  const run = useRef(0); // token that lets reset() cancel an in-flight run

  useEffect(() => {
    if (phase !== "uploading" && phase !== "processing") return;
    const started = Date.now();
    const t = setInterval(() => setElapsed(Math.floor((Date.now() - started) / 1000)), 500);
    return () => clearInterval(t);
  }, [phase]);

  const reset = useCallback(() => {
    run.current += 1;
    setPhase("idle");
    setUploadPct(0);
    setElapsed(0);
    setJobId(null);
    setResult(null);
    setError(null);
  }, []);

  const extract = useCallback(async (file: File, forceOcr: boolean) => {
    const token = ++run.current;
    const alive = () => run.current === token;
    setError(null);
    setResult(null);
    setUploadPct(0);
    setElapsed(0);
    try {
      setPhase("uploading");
      const up = await uploadPdf(file, (p) => alive() && setUploadPct(p));
      if (!alive()) return;
      setJobId(up.jobId);

      await startExtraction(up.jobId, forceOcr);
      if (!alive()) return;
      setPhase("processing");

      const deadline = Date.now() + MAX_WAIT_MS;
      while (alive()) {
        const res = await pollResult(up.jobId);
        if (!alive()) return;
        if (res.status === "done") {
          setResult(res.result);
          setPhase("done");
          return;
        }
        if (Date.now() > deadline) throw new Error("Extraction timed out.");
        await new Promise((r) => setTimeout(r, POLL_MS));
      }
    } catch (e) {
      if (!alive()) return;
      setError(errorMessage(e));
      setPhase("error");
    }
  }, []);

  return { phase, uploadPct, elapsed, jobId, result, setResult, error, extract, reset };
}
