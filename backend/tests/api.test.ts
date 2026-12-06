/**
 * Backend <-> Python communication test.
 * A mock "document service" (plain http server) stands in for FastAPI, so this checks that Express
 * really forwards the uploaded PDF as multipart/form-data and relays the JSON result.
 *   npm test
 */
import assert from "node:assert/strict";
import http from "node:http";
import { AddressInfo } from "node:net";
import { after, before, test } from "node:test";

let mock: http.Server;
let api: http.Server;
let base = "";
let lastForwarded = { contentType: "", bodyHasPdf: false };

const MOCK_RESULT = {
  schema_version: "1.0",
  source_file: "t.pdf",
  drawing_metadata: {},
  document_info: { page_count: 1, pages: [], pdf_backend: "mock", ocr_used: false, processing_seconds: 0 },
  bom_tables: [{ table_id: 1, page: 1, rows: [{ mark: 1, part_name: "CAP", quantity: 2 }], columns: [], row_meta: [], summary: {}, warnings: [] }],
  summary: { table_count: 1 },
  warnings: [],
};

before(async () => {
  mock = http.createServer((req, res) => {
    if (req.url === "/health") {
      res.setHeader("content-type", "application/json");
      return res.end(JSON.stringify({ status: "ok", ocr_available: false }));
    }
    const chunks: Buffer[] = [];
    req.on("data", (c) => chunks.push(c));
    req.on("end", () => {
      const body = Buffer.concat(chunks).toString("latin1");
      lastForwarded = { contentType: String(req.headers["content-type"]), bodyHasPdf: body.includes("%PDF-") };
      res.setHeader("content-type", "application/json");
      res.end(JSON.stringify(MOCK_RESULT));
    });
  });
  await new Promise<void>((r) => mock.listen(0, r));
  process.env.DOCUMENT_SERVICE_URL = `http://127.0.0.1:${(mock.address() as AddressInfo).port}`;

  const { createApp } = await import("../src/app");
  api = createApp().listen(0);
  await new Promise<void>((r) => api.once("listening", r));
  base = `http://127.0.0.1:${(api.address() as AddressInfo).port}/api`;
});

after(() => {
  mock.close();
  api.close();
});

const pdfForm = (name = "t.pdf", content = "%PDF-1.4\n1 0 obj\n<<>>\nendobj\n%%EOF") => {
  const f = new FormData();
  f.append("file", new Blob([content], { type: "application/pdf" }), name);
  return f;
};

async function poll(jobId: string) {
  for (let i = 0; i < 50; i++) {
    const r = await fetch(`${base}/results/${jobId}`);
    if (r.status !== 202) return r;
    await new Promise((s) => setTimeout(s, 50));
  }
  throw new Error("timeout");
}

test("health reports backend and document service", async () => {
  const body = await (await fetch(`${base}/health`)).json();
  assert.equal(body.status, "ok");
  assert.equal(body.documentService.status, "up");
});

test("upload -> extract -> results -> download round trip through the Python service", async () => {
  const up = await fetch(`${base}/upload`, { method: "POST", body: pdfForm() });
  assert.equal(up.status, 201);
  const { jobId, ...pub } = await up.json();
  assert.ok(jobId);
  assert.equal(JSON.stringify(pub).includes("uploads"), false, "server paths must not leak");

  const ex = await fetch(`${base}/extract`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ jobId }) });
  assert.equal(ex.status, 202);

  const res = await poll(jobId);
  assert.equal(res.status, 200);
  const data = await res.json();
  assert.equal(data.result.bom_tables[0].rows[0].part_name, "CAP");
  assert.match(lastForwarded.contentType, /multipart\/form-data/);
  assert.equal(lastForwarded.bodyHasPdf, true);

  const edited = { ...data.result, bom_tables: [{ ...data.result.bom_tables[0], rows: [{ mark: 1, part_name: "CAP-EDITED", quantity: 2 }] }] };
  assert.equal((await fetch(`${base}/results/${jobId}`, { method: "PUT", headers: { "content-type": "application/json" }, body: JSON.stringify(edited) })).status, 200);

  const dl = await fetch(`${base}/download/${jobId}`);
  assert.equal(dl.status, 200);
  assert.match(dl.headers.get("content-disposition") ?? "", /attachment/);
  assert.equal((await dl.json()).bom_tables[0].rows[0].part_name, "CAP-EDITED");
});

test("rejects non-PDF uploads", async () => {
  const f = new FormData();
  f.append("file", new Blob(["hello"], { type: "text/plain" }), "a.txt");
  assert.equal((await fetch(`${base}/upload`, { method: "POST", body: f })).status, 415);
  assert.equal((await fetch(`${base}/upload`, { method: "POST", body: pdfForm("fake.pdf", "not a pdf at all") })).status, 400);
  assert.equal((await fetch(`${base}/upload`, { method: "POST" })).status, 400);
});

test("unknown / malformed job ids", async () => {
  assert.equal((await fetch(`${base}/results/not-a-uuid`)).status, 400);
  assert.equal((await fetch(`${base}/results/11111111-1111-4111-8111-111111111111`)).status, 404);
  assert.equal((await fetch(`${base}/extract`, { method: "POST", headers: { "content-type": "application/json" }, body: "{}" })).status, 400);
});

test("reports 503 when the document service is down", async () => {
  const { config } = await import("../src/config/env");
  const saved = config.documentServiceUrl;
  config.documentServiceUrl = "http://127.0.0.1:1";
  try {
    const up = await (await fetch(`${base}/upload`, { method: "POST", body: pdfForm() })).json();
    await fetch(`${base}/extract`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify({ jobId: up.jobId }) });
    const res = await poll(up.jobId);
    assert.equal(res.status, 503);
  } finally {
    config.documentServiceUrl = saved;
  }
});
