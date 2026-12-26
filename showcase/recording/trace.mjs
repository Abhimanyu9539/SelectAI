// The trace picture for the Architecture section: the first question of the last recording, in Jaeger.
//
//   npm run trace      (right after npm run record: Jaeger keeps its traces in memory)
import { execFileSync } from 'node:child_process';
import fs from 'node:fs';
import path from 'node:path';
import ffmpegPath from 'ffmpeg-static';
import { chromium } from 'playwright';

const HERE = import.meta.dirname;
const JAEGER = 'http://localhost:16686';
const OUT = path.resolve(HERE, '../site/assets/trace.jpg');

const { output } = JSON.parse(fs.readFileSync(path.join(HERE, 'out/state.json'), 'utf8'));
const tags = encodeURIComponent(JSON.stringify({ conversation_id: output }));
const found = await (await fetch(`${JAEGER}/api/traces?service=selectai-api&operation=agent.turn&lookback=1d&limit=1&tags=${tags}`)).json();
if (!found.data?.length) throw new Error('No trace of the first question: record first, then run this');

const browser = await chromium.launch();
const page = await browser.newPage({ viewport: { width: 1280, height: 800 }, deviceScaleFactor: 2 });
await page.goto(`${JAEGER}/trace/${found.data[0].traceID}?uiEmbed=v0`);
await page.getByText('query.run').first().waitFor();
await page.waitForTimeout(500);
const png = path.join(HERE, 'out/trace.png');
await page.screenshot({ path: png, animations: 'disabled' });
await browser.close();
execFileSync(ffmpegPath, ['-hide_banner', '-loglevel', 'error', '-y', '-i', png, '-vf', 'scale=1800:-2', '-q:v', '3', OUT]);
console.log(`trace.jpg ${Math.round(fs.statSync(OUT).size / 1024)} KB, ${found.data[0].spans.length} spans`);
