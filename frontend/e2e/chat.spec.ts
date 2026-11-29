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

async function send(page: Page, slug: string, text: string) {
  const box = await openGeneral(page, slug);
  await box.fill(text);
  await box.press("Enter");
}

test.describe("two people in one channel", () => {
  let amna: Person;
  let bilal: Person;
  let slug: string;

  test.beforeEach(async ({ browser }) => {
    amna = await signUp(browser, "Amna");
    bilal = await signUp(browser, "Bilal");
    slug = await createWorkspace(amna, "Chai Room");
    await inviteAndJoin(amna, slug, bilal);
    await openGeneral(amna.page, slug);
    await openGeneral(bilal.page, slug);
  });

  test("messages, edits and deletes reach the other browser live", async () => {
    const bilalBox = bilal.page.getByRole("combobox", { name: "Message #general" });
    await amna.page.getByRole("combobox", { name: "Message #general" }).fill("Standup in five");
    await amna.page.getByRole("combobox", { name: "Message #general" }).press("Enter");
    await expect(message(bilal.page, "Standup in five")).toBeVisible();

    await bilalBox.fill("On my way");
    await bilalBox.press("Enter");
    await expect(message(amna.page, "On my way")).toBeVisible();

    const mine = message(amna.page, "Standup in five");
    await mine.hover();
    await mine.getByRole("button", { name: "Edit" }).click();
    await amna.page.getByRole("textbox", { name: "Edit message" }).fill("Standup in ten");
    await amna.page.getByRole("button", { name: "Save", exact: true }).click();
    await expect(message(bilal.page, "Standup in ten")).toBeVisible();
    await expect(message(bilal.page, "Standup in five")).toHaveCount(0);

    const edited = message(amna.page, "Standup in ten");
    await edited.hover();
    await edited.getByRole("button", { name: "Delete" }).click();
    await edited.getByRole("button", { name: "Yes, delete" }).click();
    await expect(bilal.page.getByText("This message was deleted.")).toBeVisible();
    await expect(message(bilal.page, "Standup in ten")).toHaveCount(0);
  });

  test("threads and reactions show up for both", async () => {
    await send(amna.page, slug, "Who has the release notes?");
    const onBilal = message(bilal.page, "Who has the release notes?");
    await expect(onBilal).toBeVisible();

    await onBilal.hover();
    await onBilal.getByRole("button", { name: "React" }).click();
    await bilal.page.getByRole("group", { name: "Pick a reaction" }).getByLabel("eyes").click();
    await expect(
      message(amna.page, "Who has the release notes?").getByRole("button", {
        name: `${bilal.name} reacted with eyes`,
      }),
    ).toBeVisible();

    await onBilal.hover();
    await onBilal.getByRole("button", { name: "Reply" }).click();
    const thread = bilal.page.getByRole("complementary", { name: "Thread" });
    const reply = thread.getByRole("combobox", { name: "Reply" });
    await reply.fill("I do, sending them now");
    await reply.press("Enter");

    await expect(message(amna.page, "Who has the release notes?")).toContainText("1 reply");
    await message(amna.page, "Who has the release notes?").getByText("1 reply").click();
    await expect(
      amna.page.getByRole("complementary", { name: "Thread" }).getByText("I do, sending them now"),
    ).toBeVisible();
  });

  test("a browser that was offline catches up on what it missed", async () => {
    await bilal.page.context().setOffline(true);
    await send(amna.page, slug, "Sent while Bilal was away");
    await expect(message(amna.page, "Sent while Bilal was away")).toBeVisible();
    await bilal.page.context().setOffline(false);
    await expect(message(bilal.page, "Sent while Bilal was away")).toBeVisible({
      timeout: 45_000,
    });
  });
});
