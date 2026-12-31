// The one way the console's pages make a request: `netFetch`, with a timeout, and for a read
// a second connection when the first is silent. Loaded before app.js and bridge.js.
//
// A phone that slept, or changed network, can be left holding a connection the other end no
// longer answers. The browser keeps sending every request down it until its own check gives
// up. MEASURED 2026-12-31 on Chrome 156 over HTTP/2, the open connections black-holed by a
// relay while new ones worked: the console was live again 11.3 s after a quiet spell and
// 20.4 s after a busy one, and a request
// made with `credentials: "omit"` at the same moment answered in 0.1 s, because Chrome keeps
// those on a connection of their own. So a read that has no answer after HEDGE_MS is asked
// again on the other connection, and the first good answer wins.
"use strict";

// Under Chrome's own check of a silent connection (A0385, cites-as-live).
const HEDGE_MS = 1200;

// The connection requests start on: "same-origin" (the browser's default) or "omit". It
// moves to whichever answered while the other was silent, and stays: a connection left
// alone is given up by the browser, so it is a new one the next time it is needed.
let netLane = "same-origin";
function otherLane(lane) { return lane === "omit" ? "same-origin" : "omit"; }

/**
 * `fetch`, failing after `timeoutMs` instead of hanging. A GET is asked a second time on the
 * other connection after HEDGE_MS of silence; a write never is, since it could land twice.
 * Only a good (2xx) answer from the second attempt counts: a proxy that signs people in by
 * cookie refuses a request without one, and that is not the console's answer
 * (A0384, cites-as-live).
 */
function netFetch(url, opts, timeoutMs) {
  const reads = !opts || !opts.method || opts.method === "GET";
  const lanes = [netLane, otherLane(netLane)];
  const ctls = [];
  let hedge = 0, timer = 0;
  const all = new Promise((resolve, reject) => {
    let running = 0, failed = null, won = false;
    const go = (n) => {
      const ctl = ctls[n] = new AbortController();
      running += 1;
      fetch(url, Object.assign({ credentials: lanes[n] }, opts, { signal: ctl.signal })).then((res) => {
        if (n && !res.ok) throw new Error("HTTP " + res.status);
        // Too late: the other attempt was the answer.
        if (won) { ctls[n].abort(); return; }
        won = true;
        clearTimeout(hedge);
        // The silent attempt is dropped at once. Chrome has by then sent its check down a
        // connection that had been quiet, and closes it when nothing answers; an attempt still
        // waiting then would be retried on a new connection, which the next sleep would kill
        // too, leaving both lanes dead at the next waking.
        if (ctls[1 - n]) ctls[1 - n].abort();
        clearTimeout(timer);
        if (n) netLane = lanes[n];
        resolve(res);
      }).catch((e) => {
        running -= 1;
        // The first attempt's failure is the one reported: it is the plain request.
        if (!n || !failed) failed = e;
        if (!running) reject(failed);
      });
    };
    timer = setTimeout(() => ctls.forEach((c) => c.abort()), timeoutMs);
    if (reads) hedge = setTimeout(() => go(1), HEDGE_MS);
    go(0);
  });
  return all.finally(() => { clearTimeout(hedge); clearTimeout(timer); });
}
