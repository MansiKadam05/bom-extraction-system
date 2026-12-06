import { config } from "../config/env";
import { jobStore } from "../services/jobStore";

/** Deletes uploaded PDFs / results of jobs older than FILE_TTL_MINUTES. */
export function startCleanup(): NodeJS.Timeout {
  const timer = setInterval(() => {
    const cutoff = Date.now() - config.fileTtlMinutes * 60_000;
    for (const job of jobStore.all()) {
      if (job.updatedAt < cutoff && job.status !== "processing") jobStore.remove(job.id);
    }
  }, 5 * 60_000);
  timer.unref();
  return timer;
}
