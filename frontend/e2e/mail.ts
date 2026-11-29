import { readdirSync, readFileSync } from "node:fs";
import { join } from "node:path";
import { fileURLToPath } from "node:url";

import { expect } from "@playwright/test";

// Where config.settings.e2e writes mail; the backend folder is mounted into its container.
const MAIL_DIR =
  process.env.E2E_MAIL_DIR ?? fileURLToPath(new URL("../../backend/var/e2e-mail", import.meta.url));

// Django's file backend writes each message followed by a line of 79 dashes.
const SEPARATOR = `\n${"-".repeat(79)}\n`;

function messagesTo(address: string): string[] {
  let files: string[];
  try {
    files = readdirSync(MAIL_DIR).sort();
  } catch {
    return [];
  }
  return files
    .flatMap((file) =>
      readFileSync(join(MAIL_DIR, file), "utf8").replace(/\r\n/g, "\n").split(SEPARATOR),
    )
    .filter((message) =>
      new RegExp(`^To: ${address.replace(/[.+]/g, "\\$&")}$`, "m").test(message),
    );
}

/** The newest mail to `address` whose subject contains `subject`, waiting for it to arrive. */
export async function mailTo(address: string, subject: string): Promise<string> {
  let found: string | undefined;
  await expect
    .poll(
      () => {
        found = messagesTo(address)
          .filter((message) => message.includes(subject))
          .at(-1);
        return found !== undefined;
      },
      { message: `mail to ${address} about "${subject}"` },
    )
    .toBe(true);
  return found ?? "";
}

export function linkIn(message: string, path: string): string {
  const match = new RegExp(`https?://\\S+${path}\\?\\S+`).exec(message);
  if (!match) throw new Error(`no ${path} link in:\n${message}`);
  return new URL(match[0]).pathname + new URL(match[0]).search;
}

export function codeIn(message: string): string {
  const match = /^ {4}(\d{6})$/m.exec(message);
  if (!match?.[1]) throw new Error(`no code in:\n${message}`);
  return match[1];
}
