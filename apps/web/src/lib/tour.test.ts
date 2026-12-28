import { QueryClient } from "@tanstack/react-query";
import { expect, it } from "vitest";
import { finishSetup, requestTour, takeTourRequest } from "./tour";
import type { UserProfile } from "./api";

function profile(id: string, onboarded: boolean) {
  return { id, preferences: { onboarded } } as UserProfile;
}

it("only offers a tour on the first successful setup transition", () => {
  const client = new QueryClient();
  client.setQueryData(["me"], profile("one", false));
  expect(takeTourRequest(client)).toBe(false);
  finishSetup(client, profile("one", true));
  expect(takeTourRequest(client)).toBe(true);
  expect(takeTourRequest(client)).toBe(false);
  finishSetup(client, profile("one", true));
  expect(takeTourRequest(client)).toBe(false);
});

it("isolates replay and ignores stale setup responses after logout", () => {
  const client = new QueryClient();
  requestTour(client, "one");
  client.setQueryData(["me"], profile("two", true));
  expect(takeTourRequest(client)).toBe(false);
  requestTour(client, "two");
  expect(takeTourRequest(client)).toBe(true);
  client.clear();
  finishSetup(client, profile("one", true));
  expect(client.getQueryData(["me"])).toBeUndefined();
  expect(takeTourRequest(client)).toBe(false);
});
