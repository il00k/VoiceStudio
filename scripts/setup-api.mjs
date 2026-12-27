import { spawnSync } from "node:child_process";
import { readFileSync } from "node:fs";
import { dirname, resolve } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";
import { assertSupportedNode } from "../electron/scripts/node-version.mjs";
import { repairSourceNativeLibraries } from "../electron/scripts/native-compat.mjs";
import { asciiSafePthFiles } from "../electron/scripts/pth-ascii.mjs";
import { selectTorchVariant, torchSyncArgs } from "../electron/scripts/torch-variant.mjs";

const root = resolve(dirname(fileURLToPath(import.meta.url)), "..");

/** Validate Node, then provision the selected local Python runtime. */
export async function setupApi({
  nodeVersion = process.versions.node,
  env = process.env,
  platform = process.platform,
  arch = process.arch,
  run = spawnSync,
  selectVariant = selectTorchVariant,
  log = console.log,
  repairNativeLibraries = repairSourceNativeLibraries,
  healPthFiles = asciiSafePthFiles,
} = {}) {
  assertSupportedNode(nodeVersion);
  const variant = await selectVariant({ env, platform, arch });
  log(
    `[setup] PyTorch: ${variant}${variant === "cpu" ? " (GPU acceleration unavailable or disabled; inference will be slower)" : ""}`,
  );
  for (const args of [
    ["sync", "--locked", ...torchSyncArgs(variant)],
    ["run", "--no-sync", "python", "scripts/setup.py"],
  ]) {
    // uv starts the existing .venv interpreter before every command, and each
    // sync rewrites the editable .pth with the checkout path. A non-ASCII
    // checkout folder can stop that interpreter from starting (#1783), so heal
    // before each call. Best effort: a failure must not block setup.
    await healPthFiles(resolve(root, ".venv")).catch(() => []);
    const result = run("uv", args, { cwd: root, env, stdio: "inherit" });
    if (result.error) throw result.error;
    if (result.status !== 0) return result.status ?? 1;
    if (args[0] === "sync") await repairNativeLibraries(root, platform, { env });
  }
  return 0;
}

if (process.argv[1] && import.meta.url === pathToFileURL(resolve(process.argv[1])).href) {
  setupApi()
    .then((code) => {
      process.exitCode = code;
    })
    .catch((error) => {
      console.error(`[setup] ${error.message}`);
      process.exitCode = 1;
    });
}
