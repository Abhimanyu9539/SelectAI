"use client";

import { sql } from "@codemirror/lang-sql";
import CodeMirror, { EditorView, Prec } from "@uiw/react-codemirror";

// One Dark's colours on the panel's navy, in the app's monospace font. Highest, so it beats One Dark's own background.
const panel = Prec.highest(EditorView.theme(
  {
    "&": { backgroundColor: "transparent" },
    ".cm-scroller": { fontFamily: "var(--font-mono)", lineHeight: "1.6" },
    ".cm-content": { padding: "16px 4px" },
  },
  { dark: true },
));

/** SQL, highlighted and read-only. SqlPanel loads it on demand: CodeMirror is the largest thing on the page. */
export default function SqlCode({ value }: { value: string }) {
  return (
    <CodeMirror
      value={value}
      editable={false}
      readOnly
      theme="dark"
      // The model often writes a query on one line: wrapped, it reads without scrolling sideways.
      extensions={[sql(), panel, EditorView.lineWrapping]}
      basicSetup={{ lineNumbers: false, foldGutter: false, highlightActiveLine: false, highlightActiveLineGutter: false }}
    />
  );
}
