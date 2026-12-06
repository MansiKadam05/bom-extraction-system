import { randomUUID } from "crypto";
import fs from "fs";
import multer from "multer";
import path from "path";
import { config } from "../config/env";
import { HttpError } from "../utils/httpError";

fs.mkdirSync(config.uploadDir, { recursive: true });
fs.mkdirSync(config.outputDir, { recursive: true });

const storage = multer.diskStorage({
  destination: (_req, _file, cb) => cb(null, config.uploadDir),
  // random server-side name: the client-supplied name never touches the filesystem
  filename: (_req, _file, cb) => cb(null, `${randomUUID()}.pdf`),
});

export const uploadPdf = multer({
  storage,
  limits: { fileSize: config.maxFileMb * 1024 * 1024, files: 1 },
  fileFilter: (_req, file, cb) => {
    const okExt = path.extname(file.originalname).toLowerCase() === ".pdf";
    const okMime = ["application/pdf", "application/x-pdf", "application/octet-stream"].includes(file.mimetype);
    if (!okExt || !okMime) return cb(new HttpError(415, "Only PDF files are accepted."));
    cb(null, true);
  },
}).single("file");

/** True when the stored file really starts with the PDF magic bytes. */
export function hasPdfSignature(filePath: string): boolean {
  const fd = fs.openSync(filePath, "r");
  try {
    const buf = Buffer.alloc(5);
    fs.readSync(fd, buf, 0, 5, 0);
    return buf.toString("latin1") === "%PDF-";
  } finally {
    fs.closeSync(fd);
  }
}
