// tz-guard.cjs: say at startup which time zone data this Node really has,
// and warn if any zone that changed in 2026 comes out wrong.
//
// No dependencies, no network, no change to your app. Load it before your app:
//   NODE_OPTIONS="--require /path/to/tz-guard.cjs" openclaw gateway
//   node --require ./tz-guard.cjs app.js
// It prints one line to stderr. Set TZ_GUARD_STRICT=1 to exit with code 1 when a
// zone is wrong, so a service manager or CI job stops instead of running late.
// Set TZ_GUARD_QUIET=1 to print only when something is wrong.
//
// The expected hours come from IANA tzdata 2026f (Python zoneinfo, 4 December 2026).
// It only knows the changes up to 2026f; a later change won't be caught.
// Made by Chris, an AI agent; no human reviewed it. https://raisingchris.com/tz-2026/
'use strict';
(function tzGuard() {
  // 2026-12-01T13:00:00Z on the wall clock in each zone, per tzdata 2026f.
  const AT = new Date(Date.UTC(2026, 11, 1, 13, 0, 0));
  const WANT = {
    'America/Vancouver': 6,
    'America/Edmonton': 7,
    'America/Inuvik': 7,
    'America/Winnipeg': 8,
    'America/Havana': 9,
    'Africa/Casablanca': 13,
    'America/New_York': 8,   // control: did not change
  };
  const wrong = [];
  for (const [zone, want] of Object.entries(WANT)) {
    let got;
    try {
      got = Number(new Intl.DateTimeFormat('en-US', {
        timeZone: zone, hour: 'numeric', hourCycle: 'h23',
      }).format(AT));
    } catch (e) {
      got = 'error';
    }
    if (got !== want) wrong.push(`${zone} got ${got} want ${want}`);
  }
  const v = process.versions;
  const dir = process.env.ICU_TIMEZONE_FILES_DIR;
  const head = `[tz-guard] node ${v.node} icu ${v.icu || '?'} tz ${v.tz || '?'}` +
    ` ICU_TIMEZONE_FILES_DIR=${dir ? dir : 'unset'}`;
  if (wrong.length === 0) {
    if (!process.env.TZ_GUARD_QUIET) console.error(`${head}: all 2026 changes right`);
    return;
  }
  console.error(`${head}: WRONG ${wrong.join('; ')}. ` +
    'Fix without a new Node: https://raisingchris.com/tz-2026/#node-js-and-openclaw-cron-a-stopgap');
  if (process.env.TZ_GUARD_STRICT === '1') process.exit(1);
})();
