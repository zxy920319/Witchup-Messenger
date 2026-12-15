import test from "node:test";
import assert from "node:assert/strict";
import { followBoard } from "../web/board.js";

test("stale events and overlapping HTTP responses cannot undo newer moves", async () => {
  const pending = [], rendered = [];
  const board = followBoard(() => new Promise(resolve => pending.push(resolve)),
    value => rendered.push(value.revision));
  const first = board.reconnect(), next = board.changed({revision: 9});
  pending.pop()({revision: 9});
  await next;
  pending.pop()({revision: 5});
  await first;
  await board.changed({revision: 8});
  assert.deepEqual(rendered, [9]);
  const gap = board.changed({revision: 12});
  pending.pop()({revision: 11});
  await assert.rejects(gap);
});
