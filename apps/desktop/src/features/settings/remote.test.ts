import { expect, test } from "vitest";
import { isRemote } from "./remote";

test.each([
  ["http://127.0.0.1:8080/v1", false],
  ["http://localhost:11434/v1", false],
  ["http://[::1]:8080/v1", false],
  ["http://127.0.0.2:8080", false],
  ["https://api.openai.com/v1", true],
  ["http://192.168.1.20:8080/v1", true],
  ["http://localhost.evil.com/v1", true],
  ["http://127.0.0.1.nip.io/v1", true],
  ["not a url", false],
])("isRemote(%s) = %s", (url, remote) => {
  expect(isRemote(url)).toBe(remote);
});
