import { randomUUID } from "crypto";
import { NextFunction, Request, Response } from "express";
import fs from "fs";
import path from "path";
import { config } from "../config/env";
import { hasPdfSignature } from "../middleware/upload";
import { documentServiceHealth, processPdf } from "../services/documentService";
import { Job, jobStore, outputPath, publicJob, safeUnlink } from "../services/jobStore";
import { HttpError } from "../utils/httpError";

const JOB_ID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i;

function findJob(id: string): Job {
  if (!JOB_ID.test(id)) throw new HttpError(400, "Invalid job id.");
  const job = jobStore.get(id);
  if (!job) throw new HttpError(404, "Job not found (it may have expired).");
  return job;
}

/** POST /api/upload - validate + store the PDF, return a job id. */
export function upload(req: Request, res: Response, next: NextFunction) {
  try {
    const file = req.file;
    if (!file) throw new HttpError(400, "No file received. Send a PDF in the 'file' field.");
    if (!hasPdfSignature(file.path)) {
      safeUnlink(file.path);
      throw new HttpError(400, "The file is not a valid PDF.");
    }
    const job = jobStore.create({
      id: randomUUID(),
      originalName: path.basename(file.originalname),
      size: file.size,
      storedPath: file.path,
      status: "uploaded",
      createdAt: Date.now(),
      updatedAt: Date.now(),
    });
    res.status(201).json(publicJob(job));
  } catch (e) {
    next(e);
  }
}

/** POST /api/extract {jobId, forceOcr?} - starts extraction in the background (202). */
export function extract(req: Request, res: Response, next: NextFunction) {
  try {
    const { jobId, forceOcr } = (req.body ?? {}) as { jobId?: string; forceOcr?: boolean };
    if (!jobId) throw new HttpError(400, "jobId is required.");
    const job = findJob(jobId);
    if (job.status === "processing") throw new HttpError(409, "This job is already being processed.");

    jobStore.update(job.id, { status: "processing", error: undefined, errorStatus: undefined });
    void processPdf(job.storedPath, job.originalName, Boolean(forceOcr))
      .then((result) => {
        fs.writeFileSync(outputPath(job.id), JSON.stringify(result, null, 2), "utf-8");
        jobStore.update(job.id, { status: "done", result });
      })
      .catch((err: unknown) => {
        const status = err instanceof HttpError ? err.status : 500;
        const message = err instanceof HttpError ? err.message : "Extraction failed.";
        jobStore.update(job.id, { status: "failed", error: message, errorStatus: status });
      });
    res.status(202).json({ jobId: job.id, status: "processing" });
  } catch (e) {
    next(e);
  }
}

/** GET /api/results/:jobId - 202 while processing, 200 when done, error status if failed. */
export function getResults(req: Request, res: Response, next: NextFunction) {
  try {
    const job = findJob(req.params.jobId);
    if (job.status === "failed") {
      return res.status(job.errorStatus ?? 500).json({ jobId: job.id, status: "failed", error: job.error });
    }
    if (job.status !== "done") {
      return res.status(job.status === "processing" ? 202 : 409).json({ jobId: job.id, status: job.status });
    }
    res.json({ jobId: job.id, status: "done", fileName: job.originalName, result: job.result });
  } catch (e) {
    next(e);
  }
}

/** PUT /api/results/:jobId - stores the user's manual corrections so the download reflects them. */
export function saveResults(req: Request, res: Response, next: NextFunction) {
  try {
    const job = findJob(req.params.jobId);
    if (job.status !== "done") throw new HttpError(409, "Nothing to save yet.");
    const body = req.body as Record<string, unknown>;
    if (!body || typeof body !== "object" || !Array.isArray((body as { bom_tables?: unknown }).bom_tables)) {
      throw new HttpError(400, "Body must be an extraction result with a 'bom_tables' array.");
    }
    fs.writeFileSync(outputPath(job.id), JSON.stringify(body, null, 2), "utf-8");
    jobStore.update(job.id, { result: body });
    res.json({ jobId: job.id, saved: true });
  } catch (e) {
    next(e);
  }
}

/** GET /api/download/:jobId - the (possibly edited) JSON as a file download. */
export function download(req: Request, res: Response, next: NextFunction) {
  try {
    const job = findJob(req.params.jobId);
    if (job.status !== "done" || !job.result) throw new HttpError(409, "No result available for this job.");
    const base = job.originalName.replace(/\.pdf$/i, "").replace(/[^A-Za-z0-9._-]+/g, "_") || "bom";
    res.setHeader("Content-Type", "application/json; charset=utf-8");
    res.setHeader("Content-Disposition", `attachment; filename="${base}_bom.json"`);
    res.send(JSON.stringify(job.result, null, 2));
  } catch (e) {
    next(e);
  }
}

/** GET /api/health */
export async function health(_req: Request, res: Response) {
  const doc = await documentServiceHealth();
  res.json({
    status: "ok",
    service: "backend",
    documentService: doc.reachable ? { status: "up", ...(doc.detail as object) } : { status: "down", url: config.documentServiceUrl },
  });
}
