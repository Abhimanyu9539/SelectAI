// Turns recording/out (frames and timeline.json from record.mjs) into the page's video, the
// workflow clips, their posters, and contact sheets for the privacy review.
//
//   npm run post
import ffmpegPath from 'ffmpeg-static';
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import { blankCuts, clipRanges, fillBlankFrames, frameDurations, mapTime, speedSegments, withoutCut } from './timeline.mjs';

const HERE = import.meta.dirname;
const OUT = path.join(HERE, 'out');
const ASSETS = path.resolve(HERE, '../site/assets');
const MB = 2 ** 20;
const DEMO_BUDGET = 25 * MB;
const CLIP_BUDGET = 3 * MB;
const FRAME_PX = 1350; // the recording's height in device pixels
const BAR_PX = 78; // overlay.js's 52 px caption bar at the recording's 1.5 scale
const BLANK_YMIN = 200; // pages measured 0–73 and blank frames 250–255 at quarter size
const BLANK_KEEP = 3; // seconds: the opening caption's lead-in plus a normal page load

// Run in OUT, so a filter can name a file there without a drive letter's colon.
const ff = (...args) => execFileSync(ffmpegPath, ['-hide_banner', '-loglevel', 'error', '-y', ...args], { stdio: 'inherit', cwd: OUT });
const size = (f) => fs.statSync(f).size;
const mb = (f) => `${(size(f) / MB).toFixed(2)} MB`;
const posix = (f) => f.replaceAll('\\', '/');

const timeline = JSON.parse(fs.readFileSync(path.join(OUT, 'timeline.json'), 'utf8'));

/**
 * The frames whose page area (above the caption bar) is blank: the white document between two
 * pages, with or without the bar. Rendered pages always have dark text or controls; a blank one
 * has no pixel darker than BLANK_YMIN. Decoded at a quarter size, which is fast and keeps text
 * dark enough to tell apart.
 */
function blankFrames() {
  // The crop is a share of the height, which -lowres has already divided by four.
  ff('-lowres', '2', '-i', 'frames/%06d.jpg',
    '-vf', `crop=iw:ih*${FRAME_PX - BAR_PX}/${FRAME_PX}:0:0,signalstats,metadata=mode=print:key=lavfi.signalstats.YMIN:file=page-ymin.txt`,
    '-f', 'null', '-');
  const ymin = [...fs.readFileSync(path.join(OUT, 'page-ymin.txt'), 'utf8').matchAll(/YMIN=(\d+)/g)].map((m) => Number(m[1]));
  if (ymin.length !== timeline.frames.length) throw new Error(`Measured ${ymin.length} of ${timeline.frames.length} frames`);
  return new Set(timeline.frames.filter((_, i) => ymin[i] >= BLANK_YMIN).map((f) => f.file));
}

const blank = blankFrames();
const speed = speedSegments(timeline.markers);
const cuts = blankCuts(timeline.frames, blank, timeline.end, BLANK_KEEP, speed);
const segments = [...speed, ...cuts];
console.log(`${blank.size} blank frames hold the frame before them`);
for (const c of cuts) console.log(`Cut ${(c.end - c.start).toFixed(1)} s of blank page at ${c.start.toFixed(1)} s (a stalled load)`);

// The concat demuxer shows each file for its duration; it ignores the last duration
// unless the last file is listed once more.
const frames = frameDurations(fillBlankFrames(withoutCut(timeline.frames, cuts), blank), timeline.end, segments);
const list = frames.flatMap((f) => [`file '${posix(path.join(OUT, 'frames', f.file))}'`, `duration ${f.duration.toFixed(4)}`]);
list.push(`file '${posix(path.join(OUT, 'frames', frames.at(-1).file))}'`);
const concat = path.join(OUT, 'concat.txt');
fs.writeFileSync(concat, `${list.join('\n')}\n`);

// ffmpeg holds the repeated last frame for one more frame interval; -t cuts it back.
const length = mapTime(timeline.end, segments);
const demo = path.join(ASSETS, 'demo.mp4');
const encodeDemo = (crf) => ff('-f', 'concat', '-safe', '0', '-i', concat, '-t', length.toFixed(3), '-fps_mode', 'cfr', '-r', '30',
  '-vf', 'scale=1920:-2', '-c:v', 'libx264', '-preset', 'slow', '-crf', String(crf), '-pix_fmt', 'yuv420p',
  '-movflags', '+faststart', demo);
encodeDemo(22);
if (size(demo) > DEMO_BUDGET) encodeDemo(25);
console.log(`demo.mp4 ${mb(demo)}, ${length.toFixed(0)} s`);

const posterAt = mapTime(timeline.markers.find((m) => m.type === 'poster')?.t ?? 3, segments);
ff('-ss', posterAt.toFixed(2), '-i', demo, '-frames:v', '1', '-vf', 'scale=1280:-2', '-q:v', '4',
  path.join(ASSETS, 'demo-poster.jpg'));

fs.mkdirSync(path.join(ASSETS, 'clips'), { recursive: true });
for (const { name, start, end } of clipRanges(timeline.markers, segments)) {
  const clip = path.join(ASSETS, 'clips', `${name}.mp4`);
  const encodeClip = (crf) => ff('-ss', start.toFixed(2), '-to', end.toFixed(2), '-i', demo, '-an',
    '-vf', 'scale=1280:-2', '-c:v', 'libx264', '-preset', 'slow', '-crf', String(crf), '-pix_fmt', 'yuv420p',
    '-movflags', '+faststart', clip);
  encodeClip(28);
  if (size(clip) > CLIP_BUDGET) encodeClip(32);
  // The poster is the payoff a second before the end, or where a scene marked it; a clip usually opens mid-navigation.
  const marked = timeline.markers.find((m) => m.type === 'clip-poster' && m.name === name);
  const posterAt = marked ? mapTime(marked.t, segments) - start : end - start - 1;
  ff('-ss', Math.max(0, posterAt).toFixed(2), '-i', clip, '-frames:v', '1', '-vf', 'scale=960:-2', '-q:v', '6',
    path.join(ASSETS, 'clips', `${name}.jpg`));
  console.log(`clips/${name}.mp4 ${mb(clip)}, ${(end - start).toFixed(0)} s`);
}

// One sheet per 72 s of video: a frame every 2 s, 36 to a sheet.
for (const f of fs.readdirSync(OUT).filter((n) => n.startsWith('contact-'))) fs.rmSync(path.join(OUT, f));
ff('-i', demo, '-vf', 'fps=1/2,scale=480:-2,tile=6x6', path.join(OUT, 'contact-%02d.jpg'));
console.log(`Contact sheets in ${OUT}: check every frame for real names, addresses and keys.`);
