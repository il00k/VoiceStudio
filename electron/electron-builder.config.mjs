// electron-builder configuration.
//
// The installer version is NOT stored in electron/package.json (its version
// field is a placeholder). It is read from the root package.json at build time
// so the Electron shell can never drift from the app version (CLAUDE.md,
// Versioning: package.json is the single source of truth).
import { existsSync, readFileSync, statSync } from 'node:fs';
import { dirname, resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { packageNativeHelper } from './native-helper-build.mjs';
import { packageCli } from './cli-bundle.mjs';
import { packageSpeechWorker } from './asr-bundle.mjs';
import { debMaintainerScripts } from './packaging/deb-scripts.mjs';
import { assertBundleSymlinks } from './packaging/bundle-symlinks.mjs';
import { finalizeOmnivoiceTts, omnivoiceTtsResources } from './omnivoice-tts-bundle.mjs';
import { APP_ID, PRODUCT_NAME } from '../config/app-config.mjs';
import { DISTRIBUTION_PROFILE, DISTRIBUTION_TARGET } from '../config/distributions.mjs';
import { writeSupermetryConfig } from '../config/supermetry-app.mjs';

writeSupermetryConfig();

const here = dirname(fileURLToPath(import.meta.url));
const { version } = JSON.parse(readFileSync(resolve(here, '../package.json'), 'utf-8'));
// Direct downloads are `VoiceStudio-<version>-linux-x64.<ext>`. Releases up
// to v0.5.7-beta.3 used `VoiceStudio-Electron-*`; the installers still resolve
// those names.
const artifactPrefix = PRODUCT_NAME.replace(/[^A-Za-z0-9]+/g, '-');
// Stable and Beta are the Electron update feeds (Beta = `-beta.N` prereleases,
// stamped by electron-release.yml). Packaging rehearsals from main are stamped
// stable; they are review artifacts and are never published.
const updateChannel =
  process.env.VOICESTUDIO_UPDATE_CHANNEL || `electron-stable-${process.platform}-${process.arch}`;
if (
  !/^electron-(?:stable|beta)-linux-(?:x64|arm64)$/.test(
    updateChannel,
  )
) {
  throw new Error(`Unsupported Electron update channel: ${updateChannel}`);
}
const updateUrl = 'https://github.com/debpalash/VoiceStudio/releases/latest/download';

export function distributionPackaging() {
  return {
    linuxTargets: ['AppImage', 'deb'],
    linuxExecutableName: 'voicestudio',
    publish: {
      provider: 'generic',
      url: updateUrl,
      channel: updateChannel,
      // GitHub release downloads reject multi-range requests (HTTP 501), which
      // turns every patch download into a full one; see updater.ts.
      useMultipleRangeRequest: false,
    },
  };
}

const packaging = distributionPackaging();

const defaultRustTarget =
  { 'linux-x64': 'x86_64-unknown-linux-gnu' }[`${process.platform}-${process.arch}`] ?? null;
const rustTarget = process.env.VOICESTUDIO_RUST_TARGET || defaultRustTarget;
const uvSource = process.env.VOICESTUDIO_BUNDLED_UV
  ? resolve(process.env.VOICESTUDIO_BUNDLED_UV)
  : rustTarget
    ? resolve(here, `build/uv/uv-${rustTarget}`)
    : null;
const bundledUvResources =
  uvSource && existsSync(uvSource) && statSync(uvSource).size > 0
    ? [{ from: uvSource, to: 'tools/uv' }]
    : [];
// OmniVoice GGUF runtime, staged by the packaging workflow (#2780).
const bundledOmnivoiceTtsResources = omnivoiceTtsResources();

/** @type {import('electron-builder').Configuration} */
export default {
  appId: APP_ID,
  productName: PRODUCT_NAME,
  extraMetadata: {
    version,
    productName: PRODUCT_NAME,
    desktopName: PRODUCT_NAME,
    voicestudioDistribution: DISTRIBUTION_TARGET,
    voicestudioUpdateOwner: DISTRIBUTION_PROFILE.applicationUpdates,
  },
  directories: { output: 'release', buildResources: 'build' },
  artifactName: `${artifactPrefix}-\${version}-\${os}-\${arch}.\${ext}`,
  // The default FUSE2 runtime cannot start on distros without libfuse.so.2.
  // v26's pinned static runtime keeps AppImage mounting independent of FUSE2.
  toolsets: { appimage: '1.0.3' },
  files: ['out/**/*', 'package.json'],
  // The Python backend + engine sources ride along as plain resources (same as
  // the installer): the shell bootstraps a uv venv on first run.
  extraResources: [
    { from: 'build/icons/icon.png', to: 'brand/icon.png' },
    { from: 'build/icons/32x32.png', to: 'brand/32x32.png' },
    { from: 'build/icons/trayTemplate.png', to: 'brand/trayTemplate.png' },
    {
      from: 'build/icons/trayRecordingTemplate.png',
      to: 'brand/trayRecordingTemplate.png',
    },
    {
      from: 'build/icons/tray-recording.png',
      to: 'brand/tray-recording.png',
    },
    {
      from: '../backend',
      to: 'backend',
      filter: ['**/*', '!**/__pycache__/**', '!**/*.pyc'],
    },
    {
      from: '../frontend/dist',
      to: 'frontend/dist',
      filter: ['**/*'],
    },
    {
      from: '../omnivoice',
      to: 'omnivoice',
      filter: ['**/*', '!**/__pycache__/**', '!**/*.pyc'],
    },
    { from: '../pyproject.toml', to: 'pyproject.toml' },
    { from: '../uv.lock', to: 'uv.lock' },
    // Wheels for packages PyPI ships only as source; uv.lock points at them (#4253).
    { from: '../vendor/wheels', to: 'vendor/wheels', filter: ['*.whl', 'LICENSE-*.txt'] },
    { from: '../README.md', to: 'README.md' },
    { from: '../LICENSE', to: 'LICENSE' },
    { from: '../LICENSE-NOTICE.md', to: 'LICENSE-NOTICE.md' },
    { from: '../config/app.json', to: 'config/app.json' },
    { from: '../config/analytics.json', to: 'config/analytics.json' },
    { from: '../config/diagnostics.json', to: 'config/diagnostics.json' },
    { from: '../config/supermetry-app.generated.json', to: 'config/supermetry-app.generated.json' },
    { from: 'T3CODE-LICENSE.txt', to: 'electron/T3CODE-LICENSE.txt' },
    ...bundledUvResources,
    ...bundledOmnivoiceTtsResources,
  ],
  asar: true,
  afterPack: async (context) => {
    await packageCli(context);
    packageSpeechWorker(context);
    await packageNativeHelper(context);
    finalizeOmnivoiceTts(context);
    // Before signing: a broken or escaping link fails here with its name.
    assertBundleSymlinks(context.appOutDir);
  },
  linux: {
    // Linux targets rewrite ${arch} to x86_64/amd64; feeds use Node's x64.
    artifactName: `${artifactPrefix}-\${version}-linux-x64.\${ext}`,
    icon: 'build/icons/icon.png',
    syncDesktopName: true,
    target: packaging.linuxTargets,
    ...(packaging.linuxExecutableName ? { executableName: packaging.linuxExecutableName } : {}),
    category: 'Audio',
  },
  deb: {
    appArmorProfile: 'packaging/cli-apparmor-profile.tpl',
    // Generated on first read, so importing this config stays side-effect free.
    get afterInstall() {
      return debMaintainerScripts().afterInstall;
    },
    get afterRemove() {
      return debMaintainerScripts().afterRemove;
    },
  },
  publish: packaging.publish,
};
