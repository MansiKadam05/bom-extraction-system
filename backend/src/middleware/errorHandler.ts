import { NextFunction, Request, Response } from "express";
import multer from "multer";
import { config } from "../config/env";
import { HttpError } from "../utils/httpError";

export function notFound(_req: Request, res: Response) {
  res.status(404).json({ error: "Route not found." });
}

// eslint-disable-next-line @typescript-eslint/no-unused-vars
export function errorHandler(err: unknown, _req: Request, res: Response, _next: NextFunction) {
  if (err instanceof HttpError) return res.status(err.status).json({ error: err.message });
  if (err instanceof multer.MulterError) {
    if (err.code === "LIMIT_FILE_SIZE") return res.status(413).json({ error: `File exceeds ${config.maxFileMb} MB.` });
    return res.status(400).json({ error: "Invalid upload request (expected one PDF in the 'file' field)." });
  }
  if ((err as { type?: string })?.type === "entity.too.large") return res.status(413).json({ error: "Request body too large." });
  if (err instanceof SyntaxError) return res.status(400).json({ error: "Malformed JSON body." });
  console.error("Unhandled error:", err);
  return res.status(500).json({ error: "Internal server error." });
}
