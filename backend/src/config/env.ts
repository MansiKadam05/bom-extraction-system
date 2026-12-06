import dotenv from "dotenv";
import path from "path";

// Load the shared .env from the project root (bom-extraction-system/.env), then backend/.env.
dotenv.config({ path: path.resolve(__dirname, "../../../.env") });
dotenv.config();

const root = path.resolve(__dirname, "../../..");

function int(name: string, fallback: number): number {
  const v = parseInt(process.env[name] ?? "", 10);
  return Number.isFinite(v) && v > 0 ? v : fallback;
}

export const config = {
  port: int("PORT", int("BACKEND_PORT", 5000)),
  documentServiceUrl: (process.env.DOCUMENT_SERVICE_URL ?? "http://localhost:8000").replace(/\/+$/, ""),
  corsOrigin: process.env.CORS_ORIGIN ?? "http://localhost:5173",
  maxFileMb: int("MAX_FILE_MB", 50),
  requestTimeoutMs: int("DOCUMENT_SERVICE_TIMEOUT_MS", 10 * 60 * 1000),
  fileTtlMinutes: int("FILE_TTL_MINUTES", 60),
  uploadDir: path.resolve(root, process.env.UPLOAD_DIR ?? "uploads"),
  outputDir: path.resolve(root, process.env.OUTPUT_DIR ?? "outputs"),
};
