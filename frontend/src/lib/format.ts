const ENGINE_NAMES: Record<string, string> = { postgresql: "PostgreSQL" };

/** How a connection's engine is shown: "postgresql" -> "PostgreSQL". */
export function engineName(engine: string): string {
  return ENGINE_NAMES[engine] ?? engine;
}
