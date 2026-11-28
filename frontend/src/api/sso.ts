import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import { api, readErrors } from "./client";
import type { components } from "./schema";
import { ApiError } from "./workspaces";

export type SsoSettings = components["schemas"]["SsoSettings"];
export type SsoSettingsInput = components["schemas"]["SsoSettingsRequest"];

/** Workspace address from what people paste: "acme", "/w/acme" or a full link to it. */
export function workspaceSlug(input: string): string {
  const trimmed = input.trim().toLowerCase();
  const fromPath = /\/w\/([^/?#]+)/.exec(trimmed);
  return fromPath?.[1] ?? trimmed;
}

const ssoKey = (slug: string) => ["workspaces", slug, "sso"] as const;

/** Where the workspace's own provider sign-in starts; the backend sends the browser on. */
export function ssoStartUrl(slug: string, next?: string | null): string {
  const query = next ? `?next=${encodeURIComponent(next)}` : "";
  return `/api/v1/auth/sso/${encodeURIComponent(slug)}/start/${query}`;
}

export function useSsoSettings(slug: string) {
  return useQuery({
    queryKey: ssoKey(slug),
    queryFn: async () => {
      const result = await api.GET("/api/v1/workspaces/{slug}/sso/", {
        params: { path: { slug } },
      });
      if (result.data === undefined)
        throw new ApiError(result.response.status, readErrors(result.error));
      return result.data;
    },
  });
}

export function useSaveSso(slug: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async (body: SsoSettingsInput) => {
      const result = await api.PUT("/api/v1/workspaces/{slug}/sso/", {
        params: { path: { slug } },
        body,
      });
      if (result.data === undefined)
        throw new ApiError(result.response.status, readErrors(result.error));
      return result.data;
    },
    onSuccess: (data) => {
      client.setQueryData(ssoKey(slug), data);
    },
  });
}

export function useDisconnectSso(slug: string) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: async () => {
      const result = await api.DELETE("/api/v1/workspaces/{slug}/sso/", {
        params: { path: { slug } },
      });
      if (!result.response.ok) throw new ApiError(result.response.status, readErrors(result.error));
    },
    onSuccess: () => client.invalidateQueries({ queryKey: ssoKey(slug) }),
  });
}

export function useSsoSignUp() {
  return useQuery({
    queryKey: ["sso-sign-up"],
    queryFn: async () => {
      const result = await api.GET("/api/v1/auth/sso/confirm/");
      return result.data ?? null;
    },
    retry: false,
  });
}

export function useConfirmSso() {
  return useMutation({
    mutationFn: async (code: string) => {
      const result = await api.POST("/api/v1/auth/sso/confirm/", { body: { code } });
      if (result.data === undefined)
        throw new ApiError(result.response.status, readErrors(result.error));
      return result.data;
    },
  });
}
