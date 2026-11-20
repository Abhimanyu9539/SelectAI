const ENGINE_NAMES: Record<string, string> = { postgresql: "PostgreSQL" };

/** How a connection's engine is shown: "postgresql" -> "PostgreSQL". */
export function engineName(engine: string): string {
  return ENGINE_NAMES[engine] ?? engine;
}

/** A time limit in words: 30 -> "30 s", 300 -> "5 min". */
export function duration(seconds: number): string {
  return seconds >= 60 && seconds % 60 === 0 ? `${seconds / 60} min` : `${seconds} s`;
}

const RELATIVE = new Intl.RelativeTimeFormat("en", { numeric: "auto" });

/** How long ago an ISO time was, in words: "just now", "2 hours ago", "yesterday", "last week". */
export function timeAgo(iso: string, now: Date = new Date()): string {
  const seconds = Math.floor((now.getTime() - new Date(iso).getTime()) / 1000);
  const minutes = Math.floor(seconds / 60);
  const hours = Math.floor(minutes / 60);
  const days = Math.floor(hours / 24);
  if (minutes < 1) {
    return "just now";
  }
  if (hours < 1) {
    return RELATIVE.format(-minutes, "minute");
  }
  if (days < 1) {
    return RELATIVE.format(-hours, "hour");
  }
  if (days < 7) {
    return RELATIVE.format(-days, "day");
  }
  if (days < 30) {
    return RELATIVE.format(-Math.floor(days / 7), "week");
  }
  if (days < 365) {
    return RELATIVE.format(-Math.floor(days / 30), "month");
  }
  return RELATIVE.format(-Math.floor(days / 365), "year");
}
