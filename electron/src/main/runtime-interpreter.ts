import type { RuntimeRunner } from './runtime-project';

/** Check interpreter ABI before loading native wheels. */
export async function inspectRuntimeInterpreter(
  python: string,
  project: string,
  run: RuntimeRunner,
  signal: AbortSignal,
  emulatedX64: boolean,
  imports: string,
  nativeImports: string,
  repairPackages: readonly string[],
  // Names system libraries the native wheels link against but the host lacks;
  // no wheel can supply those, so they must not trigger a reinstall (#3058).
  diagnose: () => Promise<{ missingSystemLibraries: string[] }>,
): Promise<{ existingPython: boolean; repairPackages: string[]; missingSystemLibraries: string[] }> {
  const repairs: string[] = [];
  let missingSystemLibraries: string[] = [];
  try {
    await run(
      python,
      [
        '-c',
        'import sys; assert sys.version_info[:2] == (3, 11)' +
          (emulatedX64
            ? "; import platform; assert platform.machine().upper() in ('AMD64', 'X86_64')"
            : ''),
      ],
      project,
    );
    try {
      await run(python, ['-c', imports], project);
    } catch {
      try {
        await run(python, ['-c', nativeImports], project);
      } catch {
        // A native wheel can be missing or ABI-broken while its dist-info still
        // convinces uv sync it is installed: reinstall only then, never for a
        // missing SYSTEM library that gigabytes of wheels cannot supply.
        missingSystemLibraries = (await diagnose()).missingSystemLibraries;
        if (!missingSystemLibraries.length) repairs.push(...repairPackages);
      }
      signal.throwIfAborted();
      try {
        await run(python, ['-c', 'import sentencepiece'], project);
      } catch {
        repairs.push('sentencepiece');
      }
    }
    return { existingPython: true, repairPackages: repairs, missingSystemLibraries };
  } catch {
    signal.throwIfAborted();
    return { existingPython: false, repairPackages: repairs, missingSystemLibraries };
  }
}
