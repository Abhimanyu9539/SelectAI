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

// The model often writes a query on one line: wrapped, it reads without scrolling sideways.
const extensions = [sql(), panel, EditorView.lineWrapping, EditorView.contentAttributes.of({ "aria-label": "SQL" })];

/** SQL, highlighted. Read-only without onChange. SqlPanel loads it on demand: CodeMirror is the largest thing on the page. */
export default function SqlCode({ value, onChange }: { value: string; onChange?: (value: string) => void }) {
  return (
    <CodeMirror
      value={value}
      onChange={onChange}
      editable={onChange !== undefined}
      readOnly={onChange === undefined}
      // Tab moves on to the buttons, as everywhere else on the page.
      indentWithTab={false}
      theme="dark"
      extensions={extensions}
      basicSetup={{ lineNumbers: false, foldGutter: false, highlightActiveLine: false, highlightActiveLineGutter: false }}
    />
  );
}
