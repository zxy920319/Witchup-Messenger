import test from "node:test";
import assert from "node:assert/strict";
import {validMove} from "../web/board.js";

test("moves require a scoped complete v1 commit",()=>{
  const move={version:1,source:"witchup-hub",project:"alpha",event_id:"event-1",
    committed_at:"2026-12-15T12:00:00Z",card:"demo",column:"done",position:0,revision:1};
  assert.ok(validMove(move,"alpha"));
  for (const patch of [{version:2},{source:"viewer"},{position:-1},{project:"beta"},
    {committed_at:"yesterday"},{card:""},{revision:0},{prompt:"private"}])
    assert.equal(validMove({...move,...patch},"alpha"),false);
});
