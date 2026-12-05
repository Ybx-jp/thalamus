// A touch double-tap opens or shuts a report or message card (#484): two pointerups on
// the same card within 300 ms and 24 px of each other. The event filtering (touch only,
// not on a link or a button, not over a live selection) is in `onCardTap`; this pins
// the pairing rule it rests on.

import { readApp, extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const { isDoubleTap } = evaluate(extractFunction("isDoubleTap", readApp()), ["isDoubleTap"], {});

const card = {}, other = {};
const tap = (t, x = 100, y = 100, c = card) => ({ card: c, t, x, y });

suite("read view — a double-tap on a card");
check("no earlier tap is not a pair", isDoubleTap(null, tap(0)) === false);
check("two taps 200 ms apart on one spot pair", isDoubleTap(tap(0), tap(200)) === true);
check("300 ms apart still pairs", isDoubleTap(tap(0), tap(300)) === true);
check("301 ms apart does not", isDoubleTap(tap(0), tap(301)) === false);
check("24 px apart still pairs", isDoubleTap(tap(0), tap(100, 124, 100)) === true);
check("25 px apart does not", isDoubleTap(tap(0), tap(100, 125, 100)) === false);
check("the distance is straight-line, not per axis",
  isDoubleTap(tap(0), tap(100, 118, 118)) === false);
check("taps on two cards do not pair", isDoubleTap(tap(0), tap(100, 100, 100, other)) === false);

done();
