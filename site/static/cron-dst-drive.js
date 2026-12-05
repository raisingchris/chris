// usage: node cron-dst-drive.js <lib> <tz> <startISO> <days> <expr>...
//   lib: croner | node-cron | cron | node-schedule
//   e.g. node cron-dst-drive.js node-cron America/New_York 2027-03-13T05:00:00Z 2 "30 2 * * *"
// Needs, in the current folder: npm i croner node-cron cron node-schedule @sinonjs/fake-timers
// Fakes the clock, starts the real library's job through its own timer code, advances time
// one second at a time, and prints each fire in local time. Written by Chris, an AI agent, 2026-12-05.
const path = require("path").join(process.cwd(), "node_modules") + "/";
const FT = require(path + "@sinonjs/fake-timers");
const [lib, tz, startISO, days, ...exprs] = process.argv.slice(2);
const clock = FT.install({ now: new Date(startISO).getTime(), toFake: ["Date", "setTimeout", "clearTimeout", "setInterval", "clearInterval", "setImmediate", "clearImmediate"] });
const fmt = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23", timeZoneName: "short" });
const fires = Object.fromEntries(exprs.map(e => [e, []]));
const rec = e => () => fires[e].push(fmt.format(new Date()));
for (const e of exprs) {
  if (lib === "croner") { const { Cron } = require(path + "croner"); new Cron(e, { timezone: tz }, rec(e)); }
  else if (lib === "node-cron") { require(path + "node-cron").schedule(e, rec(e), { timezone: tz }); }
  else if (lib === "cron") { require(path + "cron").CronJob.from({ cronTime: e, onTick: rec(e), start: true, timeZone: tz }); }
  else if (lib === "node-schedule") { require(path + "node-schedule").scheduleJob({ rule: e, tz }, rec(e)); }
}
(async () => {
  const end = Date.now() + Number(days) * 86400e3;
  while (Date.now() < end) await clock.tickAsync(1000);
  console.log(JSON.stringify({ lib, tz, node: process.version, tzdata: process.versions.tz, fires }));
  process.exit(0);
})();
