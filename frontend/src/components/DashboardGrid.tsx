"use client";

import "react-grid-layout/css/styles.css";
import "react-resizable/css/styles.css";

import type { ReactNode } from "react";
import ReactGridLayout, { useContainerWidth, type Layout } from "react-grid-layout";

import { inReadingOrder, toGridLayout } from "@/lib/dashboardLayout";
import type { ReportView } from "@/lib/types";

const ROW_HEIGHT = 60;
const GAP = 16;
const GRID = { cols: 12, rowHeight: ROW_HEIGHT, margin: [GAP, GAP], containerPadding: [0, 0] } as const;
/** Below this width, in pixels, twelve columns are too narrow to read. */
const STACK_BELOW = 640;
/** How small and how high a report can be made. The API takes at most 20 rows. */
const LIMITS = { minW: 2, minH: 2, maxH: 20 };

/** The reports where their grid positions put them. On a phone they are one under the other instead, unless editing. */
export function DashboardGrid({
  reports,
  edited,
  onLayoutChange,
  children,
}: {
  reports: ReportView[];
  /** The layout as it is being edited, by dragging a card's header or its edges. null while it isn't. */
  edited: Layout | null;
  /** Also called without an edit, when the grid closes a gap. */
  onLayoutChange: (layout: Layout) => void;
  /** Draws one report's card, which fills its place. */
  children: (report: ReportView) => ReactNode;
}) {
  // Measured before the first draw, or a phone would draw the wide grid first.
  const { width, containerRef, mounted } = useContainerWidth({ measureBeforeMount: true });
  const editing = edited !== null;
  // Also the order on the page, so the Tab key and screen readers go through the cards as they are seen.
  const ordered = inReadingOrder(reports);

  return (
    <div ref={containerRef}>
      {!mounted ? null : width < STACK_BELOW && !editing ? (
        <div className="grid" style={{ gap: GAP }}>
          {ordered.map((report) => (
            <div key={report.id} className="min-w-0" style={{ height: report.grid.h * (ROW_HEIGHT + GAP) - GAP }}>
              {children(report)}
            </div>
          ))}
        </div>
      ) : (
        <ReactGridLayout
          width={width}
          layout={toGridLayout(reports, edited ?? []).map((item) => ({ ...item, ...LIMITS }))}
          gridConfig={GRID}
          dragConfig={{ enabled: editing, handle: ".drag-handle" }}
          // One direction at a time. From a corner, a card that is widened and pushed below its neighbour also loses its
          // height: the grid measures that from the mouse, which stays where the card was.
          resizeConfig={{ enabled: editing, handles: ["e", "s"] }}
          onLayoutChange={onLayoutChange}
          className="[&_.react-grid-placeholder]:rounded-2xl [&_.react-grid-placeholder]:bg-primary! [&_.react-resizable-handle]:opacity-100!"
        >
          {ordered.map((report) => (
            <div key={report.id}>{children(report)}</div>
          ))}
        </ReactGridLayout>
      )}
    </div>
  );
}
