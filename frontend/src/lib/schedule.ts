/** When a dashboard refreshes by itself, as the settings offer it. Any other cron expression is "custom", kept as it is. */
export type SchedulePreset =
  | { kind: "off" }
  | { kind: "hourly" }
  | { kind: "daily"; time: string }
  | { kind: "weekdays"; time: string }
  | { kind: "custom"; cron: string };

const HOURLY = "0 * * * *";
/** One time a day, every day or Monday to Friday. */
const AT_A_TIME = /^(\d{1,2}) (\d{1,2}) \* \* (\*|1-5)$/;

export function presetToCron(preset: SchedulePreset): string | null {
  switch (preset.kind) {
    case "off":
      return null;
    case "hourly":
      return HOURLY;
    case "daily":
      return `${minuteAndHour(preset.time)} * * *`;
    case "weekdays":
      return `${minuteAndHour(preset.time)} * * 1-5`;
    case "custom":
      return preset.cron;
  }
}

/** "07:30" -> "30 7" */
function minuteAndHour(time: string): string {
  const [hour, minute] = time.split(":").map(Number);
  return `${minute} ${hour}`;
}

export function cronToPreset(cron: string | null): SchedulePreset {
  if (cron === null) {
    return { kind: "off" };
  }
  if (cron === HOURLY) {
    return { kind: "hourly" };
  }
  const match = AT_A_TIME.exec(cron);
  if (!match) {
    return { kind: "custom", cron };
  }
  const [, minute, hour, days] = match;
  return { kind: days === "*" ? "daily" : "weekdays", time: `${hour.padStart(2, "0")}:${minute.padStart(2, "0")}` };
}

export function scheduleLabel(cron: string | null): string {
  const preset = cronToPreset(cron);
  switch (preset.kind) {
    case "off":
      return "refreshed by hand only";
    case "hourly":
      return "refreshes every hour";
    case "daily":
      return `refreshes daily at ${preset.time}`;
    case "weekdays":
      return `refreshes weekdays at ${preset.time}`;
    case "custom":
      return "refreshes on a custom schedule";
  }
}
