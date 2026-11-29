import { expect, test, type Page } from "@playwright/test";

import {
  closePeople,
  createWorkspace,
  inviteAndJoin,
  message,
  openGeneral,
  signUp,
  type Person,
} from "./people";

test.afterEach(closePeople);

// Enter does nothing while a file is still uploading, so wait for Send to wake up.
async function sendWhenUploaded(page: Page) {
  const send = page.getByRole("button", { name: "Send", exact: true });
  await expect(send).toBeEnabled();
  await send.click();
}

const EICAR = "X5O!P%@AP[4\\PZX54(P^)7CC)7}$EICAR-STANDARD-ANTIVIRUS-TEST-FILE!$H+H*";

test.describe("work in a shared workspace", () => {
  let amna: Person;
  let bilal: Person;
  let slug: string;

  test.beforeEach(async ({ browser }) => {
    amna = await signUp(browser, "Amna");
    bilal = await signUp(browser, "Bilal");
    slug = await createWorkspace(amna, "Monsoon Desk");
    await inviteAndJoin(amna, slug, bilal);
  });

  test("a clean file can be downloaded by others; an infected one is refused", async () => {
    const box = await openGeneral(amna.page, slug);
    await openGeneral(bilal.page, slug);

    await amna.page.getByLabel("Attach files").setInputFiles({
      name: "agenda.txt",
      mimeType: "text/plain",
      buffer: Buffer.from("1. Release\n2. Chai\n"),
    });
    await box.fill("Agenda for today");
    await sendWhenUploaded(amna.page);
    const link = message(bilal.page, "Agenda for today").getByRole("link", { name: /agenda\.txt/ });
    await expect(link).toBeVisible();
    const download = bilal.page.waitForEvent("download");
    await link.click();
    const saved = await (await download).path();
    expect(saved).toBeTruthy();

    await amna.page.getByLabel("Attach files").setInputFiles({
      name: "invoice.txt",
      mimeType: "text/plain",
      buffer: Buffer.from(EICAR),
    });
    await box.fill("Here is the invoice");
    await sendWhenUploaded(amna.page);
    const held = message(bilal.page, "Here is the invoice").getByRole("status");
    await expect(held).toContainText("invoice.txt");
    await expect(held).not.toContainText("Checking for viruses");
    await expect(
      message(bilal.page, "Here is the invoice").getByRole("link", { name: /invoice\.txt/ }),
    ).toHaveCount(0);
  });

  test("an issue made from a message shows on the board, and search finds both", async () => {
    await amna.page.goto(`/w/${slug}/projects`);
    await amna.page.getByLabel("Key").fill("MON");
    await amna.page.getByLabel("Name").fill("Monsoon site");
    await amna.page.getByRole("button", { name: "Create project" }).click();
    await expect(amna.page.getByRole("list", { name: "Projects" })).toContainText("Monsoon site");

    const box = await openGeneral(bilal.page, slug);
    await box.fill("The rota page loses its dates on refresh");
    await box.press("Enter");

    const report = message(amna.page, "The rota page loses its dates on refresh");
    await openGeneral(amna.page, slug);
    await report.hover();
    await report.getByRole("button", { name: "Issue" }).click();
    const form = amna.page.getByRole("form", { name: "Open an issue" });
    await form.getByLabel("Issue title").fill("Rota dates vanish on refresh");
    await form.getByRole("button", { name: "Open issue" }).click();
    await expect(message(bilal.page, "The rota page loses its dates")).toContainText("MON-1");

    await amna.page.goto(`/w/${slug}/projects/MON/board`);
    await expect(amna.page.getByText("Rota dates vanish on refresh")).toBeVisible();

    await bilal.page.goto(`/w/${slug}/search?q=rota`);
    await expect(bilal.page.getByRole("main")).toContainText("loses its dates on refresh");
    await expect(bilal.page.getByRole("main")).toContainText("Rota dates vanish on refresh");
  });
});
