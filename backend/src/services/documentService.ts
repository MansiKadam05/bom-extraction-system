import axios, { AxiosError } from "axios";
import FormData from "form-data";
import fs from "fs";
import { config } from "../config/env";
import { HttpError } from "../utils/httpError";

/** Sends the stored PDF to the Python FastAPI service and returns its JSON result. */
export async function processPdf(filePath: string, originalName: string, forceOcr: boolean): Promise<Record<string, unknown>> {
  const form = new FormData();
  form.append("file", fs.createReadStream(filePath), { filename: originalName, contentType: "application/pdf" });
  form.append("force_ocr", forceOcr ? "true" : "false");
  try {
    const res = await axios.post(`${config.documentServiceUrl}/process-pdf`, form, {
      headers: form.getHeaders(),
      timeout: config.requestTimeoutMs,
      maxBodyLength: Infinity,
      maxContentLength: Infinity,
    });
    return res.data as Record<string, unknown>;
  } catch (err) {
    throw translateError(err);
  }
}

export async function documentServiceHealth(): Promise<{ reachable: boolean; detail?: unknown }> {
  try {
    const res = await axios.get(`${config.documentServiceUrl}/health`, { timeout: 3000 });
    return { reachable: true, detail: res.data };
  } catch {
    return { reachable: false };
  }
}

function translateError(err: unknown): HttpError {
  const e = err as AxiosError<{ detail?: string }>;
  if (e.response) {
    const detail = typeof e.response.data?.detail === "string" ? e.response.data.detail : "The document could not be processed.";
    // 4xx from the Python service are problems with the PDF; anything else is a service fault.
    const status = e.response.status >= 400 && e.response.status < 500 ? 422 : 502;
    return new HttpError(status, detail);
  }
  if (e.code === "ECONNREFUSED" || e.code === "ENOTFOUND") {
    return new HttpError(503, "The document-processing service is not running. Start the Python service and retry.");
  }
  if (e.code === "ECONNABORTED" || e.code === "ETIMEDOUT") {
    return new HttpError(504, "The document-processing service took too long to respond.");
  }
  return new HttpError(502, "Could not reach the document-processing service.");
}
