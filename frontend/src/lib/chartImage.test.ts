import { describe, expect, it } from "vitest";

import { chartFileName, dataUrlToBlob } from "./chartImage";

const DAY = new Date(2026, 11, 14);

describe("chartFileName", () => {
  it("makes a slug of the title and adds the day", () => {
    expect(chartFileName("Downtime by mill — last 7 days!", DAY)).toBe("selectai-downtime-by-mill-last-7-days-20261214.png");
  });

  it("falls back to chart when the title has no letters or digits", () => {
    expect(chartFileName("", DAY)).toBe("selectai-chart-20261214.png");
    expect(chartFileName(" — ", DAY)).toBe("selectai-chart-20261214.png");
  });

  it("keeps at most 40 characters of the title, and doesn't end on a dash", () => {
    expect(chartFileName("x".repeat(60), DAY)).toBe(`selectai-${"x".repeat(40)}-20261214.png`);
    expect(chartFileName(`${"x".repeat(39)} and more`, DAY)).toBe(`selectai-${"x".repeat(39)}-20261214.png`);
  });

  it("writes the month and day with two digits", () => {
    expect(chartFileName("Output", new Date(2027, 0, 5))).toBe("selectai-output-20270105.png");
  });
});

describe("dataUrlToBlob", () => {
  // A PNG of one transparent pixel, 68 bytes.
  const PNG = "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAAC0lEQVR42mNgAAIAAAUAAen63NgAAAAASUVORK5CYII=";

  it("keeps the type and every byte", async () => {
    const blob = dataUrlToBlob(`data:image/png;base64,${PNG}`);
    expect(blob.type).toBe("image/png");
    expect(blob.size).toBe(68);
    expect(Buffer.from(await blob.arrayBuffer()).toString("base64")).toBe(PNG);
  });
});
