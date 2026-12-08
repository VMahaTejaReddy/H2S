import assert from "node:assert/strict";
import test from "node:test";
import { isSafeMapsUrl, parseStringArray } from "./json.ts";

test("parseStringArray handles valid JSON arrays and malformed inputs safely", () => {
  assert.deepEqual(parseStringArray('["DEPOT-GUINDY","HOSP-ADYAR"]'), [
    "DEPOT-GUINDY",
    "HOSP-ADYAR",
  ]);
  assert.deepEqual(parseStringArray("not-json"), []);
  assert.deepEqual(parseStringArray('{"a":1}'), []);
  assert.deepEqual(parseStringArray("[1, true, \"SHELTER-KOTTUR\"]"), [
    "SHELTER-KOTTUR",
  ]);
});

test("isSafeMapsUrl allows only https Google Maps deep links", () => {
  assert.equal(
    isSafeMapsUrl("https://www.google.com/maps/dir/?api=1&origin=13.0,80.2"),
    true
  );
  assert.equal(isSafeMapsUrl("javascript:alert(1)"), false);
  assert.equal(isSafeMapsUrl("http://evil.example.com/maps"), false);
});
