import axios, { AxiosError } from "axios";
import type { ExtractionResult, UploadResponse } from "../types/bom";

// The browser talks ONLY to the Express backend (never to the Python service).
const http = axios.create({
  baseURL: import.meta.env.VITE_API_URL ?? "http://localhost:5000/api",
  timeout: 120_000,
});

export function errorMessage(e: unknown): string {
  const err = e as AxiosError<{ error?: string }>;
  if (err.response?.data?.error) return err.response.data.error;
  if (err.code === "ERR_NETWORK") return "Cannot reach the backend. Is the Express server running on port 5000?";
  if (err.code === "ECONNABORTED") return "The request timed out.";
  return err.message || "Unexpected error.";
}

export async function uploadPdf(file: File, onProgress?: (pct: number) => void): Promise<UploadResponse> {
  const form = new FormData();
  form.append("file", file);
  const res = await http.post<UploadResponse>("/upload", form, {
    onUploadProgress: (ev) => ev.total && onProgress?.(Math.round((ev.loaded / ev.total) * 100)),
  });
  return res.data;
}

export async function startExtraction(jobId: string, forceOcr: boolean): Promise<void> {
  await http.post("/extract", { jobId, forceOcr });
}

export type PollResult = { status: "processing" } | { status: "done"; result: ExtractionResult };

/** 202 -> still processing, 200 -> done; failures arrive as rejected requests with {error}. */
export async function pollResult(jobId: string): Promise<PollResult> {
  const res = await http.get(`/results/${jobId}`);
  if (res.status === 202) return { status: "processing" };
  return { status: "done", result: res.data.result as ExtractionResult };
}

export async function saveResult(jobId: string, result: ExtractionResult): Promise<void> {
  await http.put(`/results/${jobId}`, result);
}

export async function downloadServerJson(jobId: string): Promise<Blob> {
  const res = await http.get(`/download/${jobId}`, { responseType: "blob" });
  return res.data as Blob;
}

export async function checkHealth(): Promise<{ backend: boolean; documentService: boolean }> {
  try {
    const res = await http.get("/health", { timeout: 4000 });
    return { backend: true, documentService: res.data?.documentService?.status === "up" };
  } catch {
    return { backend: false, documentService: false };
  }
}
