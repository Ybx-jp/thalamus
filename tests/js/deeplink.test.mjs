// The console's deep link, `?session=<id>` (the board-and-Claude contract, 2): the board's
// "Open in console" and "Watch the session" open the roster on that session's window. The
// link names one session id and nothing else.

import { extractFunction, evaluate, suite, check, done } from "./harness.mjs";

const { deepLinkTarget: t } = evaluate(extractFunction("deepLinkTarget"), ["deepLinkTarget"]);
const ID = "3f2a9c1e-7b4d-4e8a-9c2f-0a1b2c3d4e5f";

suite("deep link — ?session=<id>");
check("a session id is read with its deadline", JSON.stringify(t("?session=" + ID, 1000, 15000))
  === JSON.stringify({ id: ID, until: 16000 }));
check("it is read beside other parameters", t("?x=1&session=" + ID, 0, 1).id === ID && t("?session=" + ID + "&y=2", 0, 1).id === ID);
check("no parameter is no link", t("", 0, 1) === null && t("?sessions=" + ID, 0, 1) === null && t(null, 0, 1) === null);
check("an id that could carry anything else is not a link", t("?session=" + ID + "%2F..", 0, 1) === null
  && t("?session=<script>", 0, 1) === null && t("?session=abc", 0, 1) === null);

done();
