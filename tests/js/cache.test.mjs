// The prompt cache's clock, as the read view's line and a roster row say it
// (designer, "Console activity — the work line", frames 15–16). The server serves
// {expires_at, ttl, tokens} or null; the minutes are worked out here, floored.

import { extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const names = ["cacheClock", "fmtTokens", "cacheWords", "cacheLineWords", "fmtOpened",
               "agoSpan", "expiryClock"];
const { cacheClock, fmtTokens, cacheWords, cacheLineWords, fmtOpened, agoSpan, expiryClock } =
  evaluate(names.map((n) => extractFunction(n)).join("\n"), names, {});

const now = 1_800_000_000;
const hour = (left) => ({ expires_at: now + left, ttl: 3600, tokens: 94_200 });

suite("cache — the clock");
check("no cache, no clock", cacheClock(null, now) === null && cacheWords(null, now).text === "");
check("minutes are floored", cacheClock(hour(41 * 60 + 59), now).mins === 41);
check("the bar is the time left of the lifetime",
  Math.abs(cacheClock(hour(1800), now).frac - 0.5) < 1e-9 && cacheClock(hour(-5), now).frac === 0);
check("tokens round to k", fmtTokens(94_200) === "94k" && fmtTokens(640) === "640");

suite("cache — a roster row (frame 16)");
check("warm", cacheWords(hour(41 * 60 + 10), now).text === "cache 41 min" &&
  cacheWords(hour(41 * 60 + 10), now).tone === "muted");
check("ten minutes or less is pending",
  cacheWords(hour(600), now).tone === "pending" && cacheWords(hour(601), now).tone === "muted");
check("under a minute", cacheWords(hour(30), now).text === "cache under 1 min");
check("an expired cache leaves the row with no clock", cacheWords(hour(-1), now).text === "" &&
  cacheWords(hour(0), now).text === "");
check("a 5-minute cache is pending from its start",
  cacheWords({ expires_at: now + 300, ttl: 300, tokens: 1 }, now).tone === "pending");

suite("cache — the read view's line (frames 15, 15b, 15c)");
const warm = cacheLineWords(hour(41 * 60 + 10), now);
check("warm: one line and the clock", warm.head === "cache warm · 41 min left" &&
  warm.second === "" && warm.clock === `until ${fmtOpened(now + 41 * 60 + 10)}`);
const soon = cacheLineWords(hour(6 * 60 + 30), now);
check("expiring: what a message costs after", soon.head === "cache expires in 6 min" &&
  soon.second === "after that, a message re-reads up to 94k tokens" && soon.tone === "pending");
check("expiring under a minute", cacheLineWords(hour(20), now).head === "cache expires in under a minute");
const gone = cacheLineWords(hour(-18 * 60 - 5), now);
check("expired: how long ago, the next message, an empty track",
  gone.head === "cache expired 18 min ago" && gone.clock.startsWith("at ") &&
  gone.second === "the next message re-reads up to 94k tokens" && gone.frac === 0 &&
  gone.tone === "muted");

suite("cache — how long ago it expired");
check("minutes, then whole hours, then whole days",
  agoSpan(30) === "under a minute" && agoSpan(59 * 60 + 59) === "59 min" &&
  agoSpan(3600) === "1 h" && agoSpan(3 * 3600 + 3599) === "3 h" &&
  agoSpan(86400) === "1 d" && agoSpan(2 * 86400 + 5) === "2 d");
check("a night away reads in hours, not minutes",
  cacheLineWords(hour(-14 * 3600), now).head === "cache expired 14 h ago");
// Noon local, so an hour either side stays on the same day in any time zone.
const noon = new Date(2027, 0, 15, 12, 0).getTime() / 1000;
check("the clock is the time on the day it is read",
  expiryClock(noon - 3600, noon) === fmtOpened(noon - 3600));
const earlier = noon - 86400 * 2;   // Wednesday 13 January 2027
check("on an earlier day the weekday leads it, no date",
  expiryClock(earlier, noon) === `Wed ${fmtOpened(earlier)}`);

done();
