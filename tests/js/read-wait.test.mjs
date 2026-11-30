// The read view's wait banner speaks only on a known fact.
//
// A pending permission prompt is never written to the transcript, so the feed alone
// cannot tell a slow tool call from one held at a prompt. The banner used to fill that
// gap with a guess after eight seconds ("a tool call is still open — if it's waiting
// for your approval…"). It now says something only when the transcript (a question
// the session asked) or the window's `blocked` (the session's own status, reduced on
// the server) says the session is waiting on the reader.

import { readApp, extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const { waitWords } = evaluate(extractFunction("waitWords", readApp()), ["waitWords"], {});

suite("read view — the wait banner");
check("a question the session asked says it waits on your answer",
  /waiting on your answer/.test(waitWords(true, { blocked: false })));
check("a blocked window says it waits on you, and where to answer",
  /waiting on you — answer its prompt in term/.test(waitWords(false, { blocked: true })));
check("a call that is only running says nothing", waitWords(false, { blocked: false }) === "");
check("an unobserved window claims nothing", waitWords(false, { blocked: null }) === "");
check("no window row claims nothing", waitWords(false, undefined) === "");
check("no banner guesses", !/still open|if it's/.test(
  [waitWords(true, null), waitWords(false, { blocked: true })].join(" ")));

done();
