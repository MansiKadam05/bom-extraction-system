import { createApp } from "./app";
import { config } from "./config/env";
import { startCleanup } from "./utils/cleanup";

const app = createApp();
startCleanup();

app.listen(config.port, () => {
  console.log(`Backend listening on http://localhost:${config.port}`);
  console.log(`Document service expected at ${config.documentServiceUrl}`);
});
