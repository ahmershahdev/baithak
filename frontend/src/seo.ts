import { useEffect } from "react";
import { useLocation } from "react-router";

export const SITE_URL = "https://baithak.ahmershah.dev";

type PageMeta = { title: string; description: string };

// Titles stay under 60 characters and descriptions under 140 (seo.test.ts checks both).
export const PUBLIC_PAGES: Record<string, PageMeta> = {
  "/signup": {
    title: "Create a Baithak account",
    description:
      "Start a workspace for your team: channels, threads, direct messages, shared files and issues linked to the chat.",
  },
  "/signin": {
    title: "Sign in to Baithak",
    description:
      "Sign in to your Baithak workspace with your email and password, Google, or your company's sign-in.",
  },
  "/privacy": {
    title: "Privacy at Baithak",
    description:
      "What Baithak keeps about you, for how long, who else sees it, and how to get it deleted.",
  },
  "/contact": {
    title: "Contact Baithak",
    description:
      "Send a question, a bug report or a privacy request about Baithak. Replies come by email.",
  },
};

const DEFAULT_TITLE = "Baithak";

function tag(selector: string, make: () => HTMLElement): HTMLElement {
  return document.head.querySelector<HTMLElement>(selector) ?? document.head.appendChild(make());
}

function setMeta(key: "name" | "property", value: string, content: string) {
  const element = tag(`meta[${key}="${value}"]`, () => {
    const meta = document.createElement("meta");
    meta.setAttribute(key, value);
    return meta;
  });
  element.setAttribute("content", content);
}

function setCanonical(href: string | null) {
  const existing = document.head.querySelector('link[rel="canonical"]');
  if (href === null) {
    existing?.remove();
    document.head.querySelector('meta[property="og:url"]')?.remove();
    return;
  }
  const link = tag('link[rel="canonical"]', () => {
    const element = document.createElement("link");
    element.setAttribute("rel", "canonical");
    return element;
  });
  link.setAttribute("href", href);
  setMeta("property", "og:url", href);
}

// Pages behind sign-in, and those reached through one-time links, are kept out of search.
export function applyPageMeta(pathname: string) {
  const path = pathname.length > 1 ? pathname.replace(/\/+$/, "") : pathname;
  const page = PUBLIC_PAGES[path];
  if (page === undefined) {
    document.title = DEFAULT_TITLE;
    setMeta("name", "robots", "noindex, nofollow");
    setCanonical(null);
    return;
  }
  document.title = page.title;
  setMeta("name", "description", page.description);
  setMeta("name", "robots", "index, follow");
  setMeta("property", "og:title", page.title);
  setMeta("property", "og:description", page.description);
  setCanonical(`${SITE_URL}${path}`);
}

export function usePageMeta() {
  const { pathname } = useLocation();
  useEffect(() => {
    applyPageMeta(pathname);
  }, [pathname]);
}
