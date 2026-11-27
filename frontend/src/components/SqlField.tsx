"use client";

import dynamic from "next/dynamic";

const SqlCode = dynamic(() => import("./SqlCode"), { ssr: false });

/** The SQL editor as a field of a form. */
export function SqlField({ label, value, onChange }: { label: string; value: string; onChange: (value: string) => void }) {
  return (
    <div className="min-w-0">
      {/* The editor names itself "SQL" for screen readers. */}
      <p aria-hidden className="mb-1.5 font-medium">
        {label}
      </p>
      <div className="overflow-hidden rounded-lg bg-slate-900">
        <SqlCode value={value} onChange={onChange} />
      </div>
    </div>
  );
}
