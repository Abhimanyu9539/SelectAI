/** The dashboards by folder, in the order given, with those in no folder last. */
export function groupByFolder<T extends { folder: string }>(dashboards: T[]): { folder: string; dashboards: T[] }[] {
  const folders = [...new Set(dashboards.map((d) => d.folder))].sort((a, b) => Number(a === "") - Number(b === ""));
  return folders.map((folder) => ({
    folder: folder || "No folder",
    dashboards: dashboards.filter((d) => d.folder === folder),
  }));
}
