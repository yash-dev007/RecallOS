import type { QueryClient } from "@tanstack/react-query";
import type { UserProfile } from "./api";

// The profile's onboarded flag persists across devices. Only carry the
// invitation from setup (or Settings) to the next dashboard in this session.
export function requestTour(client: QueryClient, userId: string) {
  client.setQueryData(["study-tour", userId], true);
}

export function finishSetup(client: QueryClient, saved: UserProfile) {
  const previous = client.getQueryData<UserProfile>(["me"]);
  if (previous?.id !== saved.id) return;
  if (!previous.preferences.onboarded && saved.preferences.onboarded) {
    requestTour(client, saved.id);
  }
  client.setQueryData(["me"], saved);
}

export function takeTourRequest(client: QueryClient) {
  const user = client.getQueryData<UserProfile>(["me"]);
  const queryKey = ["study-tour", user?.id];
  if (!user || !client.getQueryData(queryKey)) return false;
  client.removeQueries({ queryKey, exact: true });
  return true;
}
