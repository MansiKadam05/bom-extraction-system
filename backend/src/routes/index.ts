import { Router } from "express";
import * as jobs from "../controllers/jobController";
import { uploadPdf } from "../middleware/upload";

const router = Router();

router.get("/health", jobs.health);
router.post("/upload", uploadPdf, jobs.upload);
router.post("/extract", jobs.extract);
router.get("/results/:jobId", jobs.getResults);
router.put("/results/:jobId", jobs.saveResults);
router.get("/download/:jobId", jobs.download);

export default router;
