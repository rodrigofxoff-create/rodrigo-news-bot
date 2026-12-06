// Live news: posts new FinancialJuice headlines about USD / GBP / EUR economics.
// Runs every few minutes. Remembers the last headline it saw in news-state.json.
const fs = require("fs");

const FEED = "https://www.financialjuice.com/feed.ashx?xy=rss";
const STATE = __dirname + "/news-state.json";
const WEBHOOK = process.env.DISCORD_WEBHOOK;
const DRY = process.env.DRY_RUN === "1";

const CURRENCIES = [
  { flag: "🇺🇸", test: t => /\b(US|U\.S\.|USA|NFP|ISM|JOLTS|FOMC|Fed)\b/.test(t) || /\b(Powell|Treasury|Bessent|Beige Book|Wall Street|White House|dollar|nonfarm|jobless claims|Trump)\b/i.test(t) },
  { flag: "🇬🇧", test: t => /\b(UK|BoE)\b/.test(t) || /\b(Bank of England|Bailey|sterling|pound|gilts?|Reeves|chancellor of the exchequer|British|Britain)\b/i.test(t) },
  { flag: "🇪🇺", test: t => /\b(ECB|EU)\b/.test(t) || /\b(Lagarde|eurozone|euro area|euro|German|Germany|Bund|France|French|Italy|Italian|Spain|Spanish)\b/i.test(t) },
];

const ECON = /\b(CPI|PPI|PCE|inflation|GDP|PMI|payrolls|nonfarm|NFP|unemployment|jobless|claims|retail sales|rates?|rate cut|rate hike|hike|cut|interest|yields?|bonds?|gilts?|Bunds?|treasur(y|ies)|tariffs?|trade|deficit|budget|debt|growth|recession|economy|economic|confidence|sentiment|housing|home sales|durable goods|industrial production|manufacturing|services|wages|earnings|employment|jobs|JOLTS|ISM|monetary|policy|balance sheet|QE|stimulus|Fed|FOMC|ECB|BoE|Beige Book|Actual|Forecast|Previous|dollar|sterling|euro|shutdown|fiscal|spending|tax)\b/i;

// Headlines about other economies that only mention the US/UK/EU in passing.
const OTHER = /^(India|Indian|China|Chinese|PBoC|Japan|Japanese|BoJ|Australia|RBA|New Zealand|RBNZ|Canada|BoC|Swiss|SNB|Russia|Kremlin|Iran|Israel|Saudi|Qatar|Yemen|Turkey|Brazil|Mexico|Korea|Ukraine|Hezbollah|UKMTO|UK MI6|IAEA|Binance|Bitcoin|Ether)/i;

function decode(s) {
  return s.replace(/<!\[CDATA\[(.*?)\]\]>/g, "$1").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'");
}

function parse(xml) {
  return [...xml.matchAll(/<item>([\s\S]*?)<\/item>/g)].map(([, it]) => ({
    id: Number((it.match(/<guid[^>]*>(\d+)<\/guid>/) || [])[1] || 0),
    title: decode((it.match(/<title>([\s\S]*?)<\/title>/) || [])[1] || "").replace(/^FinancialJuice:\s*/, "").trim(),
    link: decode((it.match(/<link>([\s\S]*?)<\/link>/) || [])[1] || ""),
  })).filter(i => i.id && i.title);
}

function flags(title) {
  if (OTHER.test(title) || /FJElite|Week Ahead/i.test(title) || !ECON.test(title)) return "";
  return CURRENCIES.filter(c => c.test(title)).map(c => c.flag).join("");
}

async function post(content) {
  if (DRY) return console.log("---- would post:\n" + content);
  const r = await fetch(WEBHOOK, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ content, username: "rodrigo.trades News", allowed_mentions: { parse: [] }, flags: 4 }),
  });
  if (!r.ok) throw new Error("Discord " + r.status + " " + (await r.text()));
}

module.exports = { flags };
if (require.main === module) (async () => {
  if (!WEBHOOK && !DRY) throw new Error("DISCORD_WEBHOOK is not set");
  const res = await fetch(FEED, { headers: { "User-Agent": "Mozilla/5.0 (rodrigo.trades news bot)" } });
  if (!res.ok) throw new Error("FinancialJuice " + res.status);
  const items = parse(await res.text()).sort((a, b) => a.id - b.id);
  if (!items.length) return console.log("feed empty");

  const state = fs.existsSync(STATE) ? JSON.parse(fs.readFileSync(STATE, "utf8")) : {};
  const newest = items[items.length - 1].id;
  // First run: start from now instead of flooding the channel with old headlines.
  const last = process.env.ALL === "1" ? 0 : state.lastId ?? newest;

  const lines = items.filter(i => i.id > last).map(i => ({ i, f: flags(i.title) })).filter(x => x.f).map(({ i, f }) => `${f} **${i.title}**`);
  console.log(`${items.filter(i => i.id > last).length} new headlines, ${lines.length} economic`);

  // Discord messages are capped at 2000 characters.
  let msg = "";
  for (const l of lines) {
    if ((msg + "\n" + l).length > 1900) { await post(msg); msg = ""; }
    msg += (msg ? "\n" : "") + l;
  }
  if (msg) await post(msg);

  if (!DRY) fs.writeFileSync(STATE, JSON.stringify({ lastId: Math.max(newest, last) }) + "\n");
})().catch(e => { console.error(e); process.exit(1); });
