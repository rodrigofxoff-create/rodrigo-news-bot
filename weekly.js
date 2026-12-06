// Weekly calendar: every Sunday at 10 AM New York time, posts the week's
// high-impact USD / GBP / EUR events from the Forex Factory calendar.
const fs = require("fs");

const FEED = "https://nfs.faireconomy.media/ff_calendar_thisweek.json";
const STATE = __dirname + "/weekly-state.json";
const WEBHOOK = process.env.DISCORD_WEBHOOK;
const DRY = process.env.DRY_RUN === "1";
const FORCE = process.env.FORCE === "1";
const TZ = "America/New_York";
const FLAGS = { USD: "🇺🇸", GBP: "🇬🇧", EUR: "🇪🇺" };

const fmt = (d, o) => new Intl.DateTimeFormat("en-US", { timeZone: TZ, ...o }).format(d);

(async () => {
  if (!WEBHOOK && !DRY) throw new Error("DISCORD_WEBHOOK is not set");

  // GitHub runs this at 14:00 and 15:00 UTC so one of them is 10 AM New York
  // in both summer and winter time. Post once per Sunday, from 10 AM on.
  const now = new Date();
  const today = fmt(now, { year: "numeric", month: "2-digit", day: "2-digit" });
  const state = fs.existsSync(STATE) ? JSON.parse(fs.readFileSync(STATE, "utf8")) : {};
  if (!FORCE) {
    const isSunday = fmt(now, { weekday: "long" }) === "Sunday";
    const hour = Number(fmt(now, { hour: "numeric", hourCycle: "h23" }));
    if (!isSunday || hour < 10) return console.log("not Sunday 10 AM ET yet, skipping");
    if (state.lastPosted === today) return console.log("already posted today");
  }

  const res = await fetch(FEED, { headers: { "User-Agent": "Mozilla/5.0 (rodrigo.trades news bot)" } });
  if (!res.ok) throw new Error("Forex Factory " + res.status);
  const events = (await res.json())
    .filter(e => FLAGS[e.country] && e.impact === "High")
    .map(e => ({ ...e, d: new Date(e.date) }))
    .sort((a, b) => a.d - b.d);

  const days = new Map();
  for (const e of events) {
    const day = fmt(e.d, { weekday: "long", month: "short", day: "numeric" });
    const allDay = fmt(e.d, { hour: "numeric", minute: "2-digit", hourCycle: "h23" }) === "00:00" && !e.forecast;
    const time = allDay ? "All day" : fmt(e.d, { hour: "numeric", minute: "2-digit" });
    const nums = [e.forecast && `F: ${e.forecast}`, e.previous && `P: ${e.previous}`].filter(Boolean).join(" | ");
    if (!days.has(day)) days.set(day, []);
    days.get(day).push(`${FLAGS[e.country]} \`${time.padStart(8)}\` ${e.title}${nums ? `  *(${nums})*` : ""}`);
  }

  const first = events[0]?.d, last = events[events.length - 1]?.d;
  const [from, to] = [first, last].map(d => d && fmt(d, { month: "short", day: "numeric" }));
  const range = !first ? "" : from === to ? from : `${from} – ${to}`;
  const description = days.size
    ? [...days].map(([day, lines]) => `**${day}**\n${lines.join("\n")}`).join("\n\n")
    : "No high-impact USD, GBP or EUR news this week.";

  const body = {
    username: "rodrigo.trades News",
    embeds: [{
      title: `🔴 High-impact news this week${range ? ` (${range})` : ""}`,
      description: description.slice(0, 4000),
      color: 0xe5484d,
      footer: { text: "Times in New York (ET) · F = forecast · P = previous · Source: Forex Factory" },
    }],
  };

  if (DRY) console.log(JSON.stringify(body, null, 2));
  else {
    const r = await fetch(WEBHOOK, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
    if (!r.ok) throw new Error("Discord " + r.status + " " + (await r.text()));
    fs.writeFileSync(STATE, JSON.stringify({ lastPosted: today }) + "\n");
  }
  console.log(`${events.length} events posted`);
})().catch(e => { console.error(e); process.exit(1); });
