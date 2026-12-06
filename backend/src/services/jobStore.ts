import fs from "fs";
import path from "path";
import { config } from "../config/env";

export type JobStatus = "uploaded" | "processing" | "done" | "failed";

export interface Job {
  id: string;
  originalName: string;
  size: number;
  storedPath: string; // server-side only - never returned to clients
  status: JobStatus;
  createdAt: number;
  updatedAt: number;
  result?: Record<string, unknown>;
  error?: string;
  errorStatus?: number;
}

const jobs = new Map<string, Job>();

export const jobStore = {
  create(job: Job): Job {
    jobs.set(job.id, job);
    return job;
  },
  get(id: string): Job | undefined {
    return jobs.get(id);
  },
  update(id: string, patch: Partial<Job>): Job | undefined {
    const job = jobs.get(id);
    if (!job) return undefined;
    Object.assign(job, patch, { updatedAt: Date.now() });
    return job;
  },
  all(): Job[] {
    return Array.from(jobs.values());
  },
  remove(id: string): void {
    const job = jobs.get(id);
    if (!job) return;
    safeUnlink(job.storedPath);
    safeUnlink(outputPath(id));
    jobs.delete(id);
  },
};

export function outputPath(jobId: string): string {
  return path.join(config.outputDir, `${jobId}.json`);
}

export function safeUnlink(p: string): void {
  try {
    fs.unlinkSync(p);
  } catch {
    /* already gone */
  }
}

/** Public view of a job - no filesystem paths. */
export function publicJob(job: Job) {
  return {
    jobId: job.id,
    fileName: job.originalName,
    size: job.size,
    status: job.status,
    createdAt: new Date(job.createdAt).toISOString(),
  };
}
