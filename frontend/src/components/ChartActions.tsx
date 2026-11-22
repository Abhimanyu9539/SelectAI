"use client";

import type { ECharts } from "echarts";
import { Check, Copy, Download } from "lucide-react";
import { useState } from "react";

import { Button } from "@/components/ui/button";
import { chartFileName, dataUrlToBlob } from "@/lib/chartImage";

/** Saves the chart as a PNG, or copies it as an image. Both take it as it is drawn now, unsaved changes included. */
export function ChartActions({ getInstance, title }: { getInstance: () => ECharts | undefined; title: string }) {
  const [copy, setCopy] = useState<"idle" | "copied" | "failed">("idle");

  // Twice the size on screen, so it stays sharp in a document.
  const image = () => getInstance()?.getDataURL({ type: "png", pixelRatio: 2, backgroundColor: "#fff" });

  function download() {
    const url = image();
    if (url) {
      const link = document.createElement("a");
      link.href = url;
      link.download = chartFileName(title, new Date());
      link.click();
    }
  }

  async function copyImage() {
    const url = image();
    if (!url) {
      return;
    }
    try {
      // Without https, a browser has no clipboard to write to, and this throws too.
      await navigator.clipboard.write([new ClipboardItem({ "image/png": dataUrlToBlob(url) })]);
      setCopy("copied");
      setTimeout(() => setCopy("idle"), 2000);
    } catch {
      setCopy("failed");
    }
  }

  return (
    <div className="flex flex-wrap items-center justify-end gap-2">
      {copy === "failed" && (
        <p role="alert" className="text-sm text-destructive">
          Your browser blocked copying; use Download PNG.
        </p>
      )}
      <Button variant="outline" onClick={download}>
        <Download aria-hidden data-icon="inline-start" />
        Download PNG
      </Button>
      <Button variant="outline" onClick={copyImage}>
        {copy === "copied" ? <Check aria-hidden data-icon="inline-start" /> : <Copy aria-hidden data-icon="inline-start" />}
        <span aria-live="polite">{copy === "copied" ? "Copied" : "Copy image"}</span>
      </Button>
    </div>
  );
}
