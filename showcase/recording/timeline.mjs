// The recording runs on the wall clock; the video plays model waits faster. These helpers map
// wall-clock seconds (t, since the recording started) to output seconds.

const MIN_FRAME = 1 / 60;

/** Pairs each {type:'speed-start', factor} marker with the next {type:'speed-end'}. */
export function speedSegments(markers) {
  const segments = [];
  let open = null;
  for (const m of [...markers].sort((a, b) => a.t - b.t)) {
    if (m.type === 'speed-start') open = m;
    else if (m.type === 'speed-end' && open) {
      segments.push({ start: open.t, end: m.t, factor: open.factor });
      open = null;
    }
  }
  return segments;
}

/** Wall-clock seconds to output seconds: time inside a segment passes `factor` times faster. */
export function mapTime(t, segments) {
  let out = t;
  for (const { start, end, factor } of segments) {
    if (t <= start) continue;
    const inside = Math.min(t, end) - start;
    out -= inside - inside / factor;
  }
  return out;
}

/**
 * How long each frame stays on screen in the output. The screencast sends a frame only when
 * the page changes, so a frame lasts until the next one. A frame that would show for less
 * than 1/60 s (busy animation inside a sped-up wait) is dropped and the next one takes its
 * place, which keeps the total length exact.
 */
export function frameDurations(frames, endT, segments) {
  const kept = [];
  for (const f of frames) {
    const at = mapTime(f.t, segments);
    if (kept.length && at - kept.at(-1).at < MIN_FRAME) continue;
    kept.push({ file: f.file, at });
  }
  const end = mapTime(endT, segments);
  return kept.map((f, i) => ({
    file: f.file,
    duration: Math.max((i + 1 < kept.length ? kept[i + 1].at : end) - f.at, MIN_FRAME),
  }));
}

/** Each {type:'clip-start', name} … {type:'clip-end', name} pair, in output seconds. */
export function clipRanges(markers, segments) {
  const starts = new Map();
  const ranges = [];
  for (const m of [...markers].sort((a, b) => a.t - b.t)) {
    if (m.type === 'clip-start') starts.set(m.name, m.t);
    else if (m.type === 'clip-end' && starts.has(m.name)) {
      ranges.push({ name: m.name, start: mapTime(starts.get(m.name), segments), end: mapTime(m.t, segments) });
      starts.delete(m.name);
    }
  }
  return ranges;
}

/**
 * Blank stretches longer than `keep` seconds, as segments that play in no time. A page load the
 * network stalls leaves the blank document up for as long as the stall lasts (fillBlankFrames
 * then holds a page over it); past `keep` seconds that is dead air, never part of the story.
 * A stretch that overlaps a sped-up wait is left to the wait. Drop the frames inside a cut
 * (withoutCut) before frameDurations, so the page that ends the stretch keeps its place.
 */
export function blankCuts(frames, blank, endT, keep, segments) {
  const cuts = [];
  let from = null;
  for (const f of [...frames, { file: null, t: endT }]) {
    if (f.file !== null && blank.has(f.file)) {
      from ??= f.t;
      continue;
    }
    if (from !== null && f.t - from > keep) {
      const cut = { start: from + keep, end: f.t, factor: Infinity };
      if (!segments.some((s) => s.start < cut.end && cut.start < s.end)) cuts.push(cut);
    }
    from = null;
  }
  return cuts;
}

/** The frames that are not inside one of `cuts`. */
export function withoutCut(frames, cuts) {
  return frames.filter((f) => !cuts.some((c) => c.start < f.t && f.t < c.end));
}

/**
 * Frames whose files are in `blank` (the white page between two documents, before the overlay
 * paints) show the frame before them instead, or the first good frame at the very start.
 * Times are unchanged, so the video keeps its length and every marker still lines up.
 */
export function fillBlankFrames(frames, blank) {
  const firstGood = frames.find((f) => !blank.has(f.file));
  if (!firstGood) return frames;
  let last = firstGood.file;
  return frames.map((f) => {
    if (blank.has(f.file)) return { ...f, file: last };
    last = f.file;
    return f;
  });
}
