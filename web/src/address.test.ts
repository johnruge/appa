import { expect, test } from "vitest";
import { lastBoard, readAddress, rememberBoard } from "./address.ts";

test("pages", () => {
  expect(readAddress("/")).toEqual({ name: "board" });
  expect(readAddress("/about/")).toEqual({ name: "about" });
  expect(readAddress("/agents")).toEqual({ name: "agents" });
  expect(readAddress("/job/42")).toEqual({ name: "job", id: 42 });
  expect(readAddress("/job/0")).toEqual({ name: "job", id: null });
  expect(readAddress("/job/abc")).toEqual({ name: "job", id: null });
  expect(readAddress("/job/1/2")).toEqual({ name: "missing" });
  expect(readAddress("/admin")).toEqual({ name: "missing" });
});

test("the remembered board view is only ever a board address", () => {
  rememberBoard("/?q=nurse");
  expect(lastBoard()).toBe("/?q=nurse");
  rememberBoard("https://evil.example/");
  expect(lastBoard()).toBe("/");
});
