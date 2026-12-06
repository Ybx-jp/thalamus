// The prompt cache's clock, as the read view's line and a roster row say it
// (designer, "Console activity — the work line", frames 15–16). The server serves
// {expires_at, ttl, tokens} or null; the minutes are worked out here, floored.

import { extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const names = ["cacheClock", "fmtTokens", "cacheWords", "cacheLineWords", "fmtOpened"];
const { cacheClock, fmtTokens, cacheWords, cacheLineWords, fmtOpened } =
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
check("expired is faint", cacheWords(hour(-1), now).text === "cache expired" &&
  cacheWords(hour(-1), now).tone === "faint");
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

done();
