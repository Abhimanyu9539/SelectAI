// The chart as a PNG file: its name, and the bytes for the clipboard. Pure, so it is tested without a browser.

/** The file name for a chart's PNG, like "selectai-downtime-by-mill-20261214.png". */
export function chartFileName(title: string, day: Date): string {
  const slug = title
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, "-")
    .replace(/^-/, "")
    .slice(0, 40)
    .replace(/-$/, "");
  const date = [day.getFullYear(), day.getMonth() + 1, day.getDate()].map((n) => String(n).padStart(2, "0")).join("");
  return `selectai-${slug || "chart"}-${date}.png`;
}

/** The bytes of a base64 data URL, such as the one ECharts makes of a chart. */
export function dataUrlToBlob(dataUrl: string): Blob {
  const [head, data] = dataUrl.split(",");
  const bytes = Uint8Array.from(atob(data), (c) => c.charCodeAt(0));
  return new Blob([bytes], { type: head.slice("data:".length, head.indexOf(";")) });
}
