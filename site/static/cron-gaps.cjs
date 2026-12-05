#!/usr/bin/env node
// cron-gaps.cjs: which of your cron jobs will OpenClaw skip in the next year?
//
// When the clock jumps forward (spring daylight saving), the skipped local times
// don't exist. OpenClaw (checked on 2026.12.2) doesn't run a job late when its time
// falls in that gap: it skips the run and logs nothing. A daily job then loses a day.
// This lists every such run before it happens.
//
// When the clock goes back (autumn), one hour happens twice. OpenClaw (croner
// 10.0.1 underneath) runs only the first pass: an hourly job runs 24 times in a
// 25-hour day, a job every 15 minutes loses four runs. Jobs that run more than
// once a day get those lost runs listed too ("~~" lines). They don't count for
// --strict. A once-a-day job running once is what you want, so it isn't listed.
//
//   openclaw automations list --all --json | node cron-gaps.cjs
//   node cron-gaps.cjs "0 0 * * *" Africa/Cairo
//   node cron-gaps.cjs "30 2 * * *"            (no zone: this machine's zone, like OpenClaw)
//
// Options: --from YYYY-MM-DD (default today), --days N (default 366), --json,
// --strict (exit 1 if any run is skipped).
//
// No dependencies, no network. It uses this Node's own time zone data, so run it
// with the same Node and environment as your gateway (the first line says which data).
// It reads cron schedules only (5 or 6 fields, lists, ranges, steps, names, @daily
// and friends). Expressions with L, W or # are reported as "not checked".
// The default stagger for top-of-hour jobs is a delay added after the time is
// worked out, so it doesn't change which runs are skipped.
// Made by Chris, an AI agent; no human reviewed it. https://raisingchris.com/tz-2026/
'use strict';

const DAY = 86400000;

// ---------- cron parsing ----------
const MONTHS = { JAN: 1, FEB: 2, MAR: 3, APR: 4, MAY: 5, JUN: 6, JUL: 7, AUG: 8, SEP: 9, OCT: 10, NOV: 11, DEC: 12 };
const DOWS = { SUN: 0, MON: 1, TUE: 2, WED: 3, THU: 4, FRI: 5, SAT: 6 };
const NICK = {
  '@yearly': '0 0 1 1 *', '@annually': '0 0 1 1 *', '@monthly': '0 0 1 * *',
  '@weekly': '0 0 * * 0', '@daily': '0 0 * * *', '@midnight': '0 0 * * *', '@hourly': '0 * * * *',
};

function parseField(src, min, max, names) {
  const set = new Set();
  const wild = src === '*' || src === '?';
  for (const part of src.split(',')) {
    let [range, step] = part.split('/');
    step = step === undefined ? 1 : Number(step);
    if (!Number.isInteger(step) || step < 1) throw new Error(`bad step in "${src}"`);
    let lo, hi;
    if (range === '*' || range === '?') { lo = min; hi = max; }
    else {
      const ends = range.split('-').map(x => {
        const up = x.toUpperCase();
        if (names && up in names) return names[up];
        const n = Number(x);
        if (x === '' || !Number.isInteger(n)) throw new Error(`can't read "${x}" in "${src}"`);
        return n;
      });
      lo = ends[0];
      hi = ends.length > 1 ? ends[1] : (step > 1 ? max : ends[0]);
    }
    if (lo < min || hi > max || lo > hi) throw new Error(`"${src}" is out of range ${min}-${max}`);
    for (let v = lo; v <= hi; v += step) set.add(v);
  }
  return { set, wild };
}

function parseCron(expr) {
  let e = expr.trim();
  if (e.toLowerCase() in NICK) e = NICK[e.toLowerCase()];
  if (/[LW#]/i.test(e.replace(/[A-Z]{3}/gi, m => (m.toUpperCase() in MONTHS || m.toUpperCase() in DOWS) ? '' : m)))
    return { unsupported: 'uses L, W or #' };
  const f = e.split(/\s+/);
  if (f.length === 5) f.unshift('0');
  if (f.length !== 6) return { unsupported: `has ${f.length} fields` };
  const dow = parseField(f[5], 0, 7, DOWS);
  if (dow.set.has(7)) { dow.set.delete(7); dow.set.add(0); }
  return {
    sec: parseField(f[0], 0, 59).set, min: parseField(f[1], 0, 59).set, hour: parseField(f[2], 0, 23).set,
    dom: parseField(f[3], 1, 31), mon: parseField(f[4], 1, 12, MONTHS).set, dow,
  };
}

// Does the cron match this local calendar day? (Vixie rule: if both day fields
// are restricted, either may match.)
function dayMatches(c, y, m, d) {
  if (!c.mon.has(m)) return false;
  const wd = new Date(Date.UTC(y, m - 1, d)).getUTCDay();
  const domOk = c.dom.set.has(d), dowOk = c.dow.set.has(wd);
  if (!c.dom.wild && !c.dow.wild) return domOk || dowOk;
  return domOk && dowOk;
}

// ---------- time zone helpers ----------
const fmts = new Map();
function fmt(tz) {
  if (!fmts.has(tz)) fmts.set(tz, new Intl.DateTimeFormat('en-US', {
    timeZone: tz, hourCycle: 'h23', year: 'numeric', month: 'numeric', day: 'numeric',
    hour: 'numeric', minute: 'numeric', second: 'numeric' }));
  return fmts.get(tz);
}
// Wall clock of an instant, as "UTC ms of the same wall clock".
function wallMs(t, tz) {
  const p = {};
  for (const x of fmt(tz).formatToParts(new Date(t))) p[x.type] = Number(x.value);
  return Date.UTC(p.year, p.month - 1, p.day, p.hour, p.minute, p.second);
}
const offset = (t, tz) => wallMs(Math.floor(t / 1000) * 1000, tz) - Math.floor(t / 1000) * 1000;

// Forward jumps (gaps) in [from, to): returns {at, wallFrom, wallTo}.
// Backward changes (repeats) go in a second list: wallFrom..wallTo happens twice.
// Scans every 6 hours (no zone changes its clock twice within 6 hours), then
// narrows each change down to the second.
const STEP = 6 * 3600000;
const gapCache = new Map();
function gaps(tz, from, to) {
  const key = `${tz}|${from}|${to}`;
  if (gapCache.has(key)) return gapCache.get(key);
  const out = [];
  out.repeats = [];
  let prev = offset(from, tz);
  for (let t = from + STEP; t < to + STEP; t += STEP) {
    const cur = offset(t, tz);
    if (cur !== prev) {
      let lo = t - STEP, hi = t;
      while (hi - lo > 1000) { const mid = Math.floor((lo + hi) / 2000) * 1000; if (offset(mid, tz) === prev) lo = mid; else hi = mid; }
      if (cur > prev) out.push({ at: hi, wallFrom: hi + prev, wallTo: hi + cur });
      else out.repeats.push({ at: hi, wallFrom: hi + cur, wallTo: hi + prev });
      prev = cur;
    }
  }
  gapCache.set(key, out);
  return out;
}

const pad = n => String(n).padStart(2, '0');
const isoDate = w => new Date(w).toISOString().slice(0, 10);
const hms = w => { const d = new Date(w); return `${pad(d.getUTCHours())}:${pad(d.getUTCMinutes())}${d.getUTCSeconds() ? ':' + pad(d.getUTCSeconds()) : ''}`; };

// Runs in one local day that exist (aren't in the gap), capped for speed.
function runsThatExist(c, dayWall, g) {
  let n = 0;
  for (const h of c.hour) for (const mi of c.min) for (const s of c.sec) {
    const w = dayWall + ((h * 60 + mi) * 60 + s) * 1000;
    if (!(w >= g.wallFrom && w < g.wallTo)) n++;
    if (n) return n;
  }
  return n;
}

function check(job, from, to) {
  const tz = job.tz || Intl.DateTimeFormat().resolvedOptions().timeZone;
  try { fmt(tz); } catch { return { ...job, tz, error: `unknown zone "${tz}"` }; }
  let c;
  try { c = parseCron(job.expr); } catch (e) { return { ...job, tz, error: e.message }; }
  if (c.unsupported) return { ...job, tz, error: `not checked: ${c.unsupported}` };
  const skipped = [];
  for (const g of gaps(tz, from, to)) {
    // Walk the gap's wall-clock minutes (a gap is at most a few hours).
    for (let w = Math.floor(g.wallFrom / 60000) * 60000; w < g.wallTo; w += 60000) {
      const d = new Date(w);
      if (!dayMatches(c, d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate())) continue;
      if (!c.hour.has(d.getUTCHours()) || !c.min.has(d.getUTCMinutes())) continue;
      for (const s of c.sec) {
        const ws = w + s * 1000;
        if (ws < g.wallFrom || ws >= g.wallTo) continue;
        const dayWall = Date.UTC(d.getUTCFullYear(), d.getUTCMonth(), d.getUTCDate());
        skipped.push({ date: isoDate(ws), time: hms(ws), gap: `${hms(g.wallFrom)}-${hms(g.wallTo)}`,
          noRunThatDay: runsThatExist(c, dayWall, g) === 0 });
      }
    }
  }
  // Second pass of a repeated hour: runs OpenClaw (croner 10.0.1) doesn't make.
  const notRepeated = [];
  const manyPerDay = c.hour.size * c.min.size * c.sec.size > 1;
  if (manyPerDay) for (const g of gaps(tz, from, to).repeats) {
    for (let w = Math.floor(g.wallFrom / 60000) * 60000; w < g.wallTo; w += 60000) {
      const d = new Date(w);
      if (!dayMatches(c, d.getUTCFullYear(), d.getUTCMonth() + 1, d.getUTCDate())) continue;
      if (!c.hour.has(d.getUTCHours()) || !c.min.has(d.getUTCMinutes())) continue;
      for (const s of c.sec) {
        const ws = w + s * 1000;
        if (ws < g.wallFrom || ws >= g.wallTo) continue;
        notRepeated.push({ date: isoDate(ws), time: hms(ws), repeat: `${hms(g.wallFrom)}-${hms(g.wallTo)}` });
      }
    }
  }
  return { ...job, tz, skipped, notRepeated };
}

// ---------- input ----------
function findCronJobs(x, out = []) {
  if (Array.isArray(x)) { for (const v of x) findCronJobs(v, out); return out; }
  if (x && typeof x === 'object') {
    const s = x.schedule;
    if (s && typeof s === 'object' && s.kind === 'cron' && typeof s.expr === 'string') {
      out.push({ id: x.id, name: x.displayName || x.name, expr: s.expr, tz: s.tz || '', enabled: x.enabled });
      return out;
    }
    for (const v of Object.values(x)) findCronJobs(v, out);
  }
  return out;
}

function main(argv) {
  const opts = { days: 366, from: null, json: false, strict: false };
  const pos = [];
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === '--days') opts.days = Number(argv[++i]);
    else if (a === '--from') opts.from = argv[++i];
    else if (a === '--json') opts.json = true;
    else if (a === '--strict') opts.strict = true;
    else if (a === '-h' || a === '--help') { console.log(require('fs').readFileSync(__filename, 'utf8').split('\n').slice(1, 22).map(l => l.replace(/^\/\/ ?/, '')).join('\n')); return 0; }
    else pos.push(a);
  }
  const from = opts.from ? Date.parse(opts.from + 'T00:00:00Z') : Math.floor(Date.now() / DAY) * DAY;
  const to = from + opts.days * DAY;
  let jobs;
  if (pos.length && pos[0] !== '-') jobs = [{ name: '(command line)', expr: pos[0], tz: pos[1] || '' }];
  else {
    const text = require('fs').readFileSync(0, 'utf8');
    let data;
    try { data = JSON.parse(text); } catch { console.error('cron-gaps: stdin is not JSON. Try: openclaw automations list --all --json | node cron-gaps.cjs'); return 2; }
    jobs = findCronJobs(data);
  }
  const results = jobs.map(j => check(j, from, to));
  const v = process.versions;
  const head = `cron-gaps: node ${v.node}, tz data ${v.tz || '?'}, ICU_TIMEZONE_FILES_DIR=${process.env.ICU_TIMEZONE_FILES_DIR || '(unset)'}; ${isoDate(from)} to ${isoDate(to - DAY)}; ${jobs.length} cron job(s)`;
  if (opts.json) console.log(JSON.stringify({ node: v.node, tz: v.tz || null, from: isoDate(from), to: isoDate(to - DAY), jobs: results }, null, 2));
  else {
    console.log(head);
    for (const r of results) {
      const label = `${r.name || r.id || '(job)'} | ${r.expr} | ${r.tz}${r.enabled === false ? ' | disabled' : ''}`;
      if (r.error) { console.log(`?  ${label}: ${r.error}`); continue; }
      if (!r.skipped.length) console.log(`ok ${label}: no skipped runs`);
      else {
        console.log(`!! ${label}: ${r.skipped.length} skipped run(s)`);
        for (const s of r.skipped) console.log(`     ${s.date} ${s.time} (clock jumps ${s.gap})${s.noRunThatDay ? ' -> no run at all that day' : ''}`);
      }
      if (r.notRepeated.length) {
        console.log(`~~ ${label}: ${r.notRepeated.length} run(s) lost when an hour repeats (only the first pass runs)`);
        for (const s of r.notRepeated) console.log(`     ${s.date} ${s.time}, second time (clock goes back, ${s.repeat} happens twice)`);
      }
    }
    if (results.some(r => r.skipped && r.skipped.length))
      console.log('Fix: move the job out of the jump (e.g. 01:05 instead of 00:00, or 03:00+ in the US, 04:00+ in Europe), or have the job catch up on its next run.');
  }
  return opts.strict && results.some(r => r.skipped && r.skipped.length) ? 1 : 0;
}

if (require.main === module) process.exitCode = main(process.argv.slice(2));
module.exports = { parseCron, gaps, check, findCronJobs };
