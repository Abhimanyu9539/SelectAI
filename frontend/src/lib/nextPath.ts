/** Where to go after signing in: the page in ?next=, or /ask when that isn't a page of this app. */
export function safeNextPath(next: string | null): string {
  // A second slash would make it another site. So would "\", which browsers read as "/", and a tab or a line
  // break, which they drop.
  return next && /^\/(?![/\\\t\r\n])/.test(next) ? next : "/ask";
}
