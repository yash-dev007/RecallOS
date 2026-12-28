"use client";

import { useCallback, useEffect, useState } from "react";
import { useQuery, useQueryClient } from "@tanstack/react-query";
import { api, apiFetch, ApiError, clearToken, getToken, type UserProfile } from "@/lib/api";

export function useSession() {
  const client = useQueryClient();
  const [token, setToken] = useState<string | null>();
  const [logoutNotice, setLogoutNotice] = useState<string | null>(null);
  useEffect(() => {
    const current = getToken();
    setToken(current);
    function refresh() {
      if (getToken() !== current) window.location.reload();
    }
    window.addEventListener("storage", refresh);
    window.addEventListener("pageshow", refresh);
    return () => {
      window.removeEventListener("storage", refresh);
      window.removeEventListener("pageshow", refresh);
    };
  }, []);

  const me = useQuery({
    queryKey: ["me"],
    queryFn: () => api.get<UserProfile>("/api/v1/me"),
    enabled: Boolean(token),
    retry: false,
  });

  const forget = useCallback(() => {
    clearToken();
    setToken(null);
    client.clear();
  }, [client]);

  useEffect(() => {
    if (token && getToken() === token && me.error instanceof ApiError && me.error.status === 401) {
      forget();
    }
  }, [forget, token, me.error]);

  async function logout() {
    let unconfirmed = false;
    try {
      await apiFetch("/api/v1/auth/logout", { method: "POST", signal: AbortSignal.timeout(5000) });
    } catch (err) {
      unconfirmed = !(err instanceof ApiError && err.status === 401);
    } finally {
      if (getToken() === token) forget();
    }
    if (unconfirmed) {
      setLogoutNotice("Signed out locally. The server could not confirm logout, so any copy of this session may remain active until it expires.");
    }
  }

  return {
    isLoading: token === undefined || (Boolean(token) && me.isLoading),
    error: token && !me.data ? me.error : null,
    profile: token ? me.data : undefined,
    signedOut: token === null,
    logoutNotice,
    clearLogoutNotice: () => setLogoutNotice(null),
    retrySession: () => { void me.refetch(); },
    clearLocalSession: forget,
    logout,
  };
}
