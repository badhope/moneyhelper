import { fileURLToPath } from "node:url";
import { test, expect } from "@playwright/test";

const fixture = (name: string) => fileURLToPath(new URL(`./fixtures/${name}`, import.meta.url));

test("九轮收尾：XLSX 预览 / 命令面板焦点 / 月结共享持久化", async ({ page }) => {
  test.setTimeout(120_000);
  const errors: string[] = [];
  page.on("pageerror", (e) => errors.push(`pageerror: ${e.message}`));
  page.on("console", (m) => {
    if (m.type() === "error") errors.push(`console: ${m.text()}`);
  });

  await page.goto("/");
  await page.getByRole("button", { name: "总览", exact: true }).first().click();
  await page.getByRole("button", { name: "每天看", exact: true }).first().click();
  await page.getByRole("tab", { name: "记账", exact: true }).first().click();
  await page.getByRole("button", { name: "导入账单", exact: true }).click();
  await page.locator('main input[type="file"]').first().setInputFiles(fixture("round9-import.xlsx"));
  await expect(page.getByText(/已选择 Excel/)).toBeVisible();
  await page.getByRole("button", { name: "解析预览" }).click();
  await expect(page.getByText(/Excel · 流水/)).toBeVisible();
  await expect(page.getByText("午餐")).toBeVisible();
  await page.screenshot({ path: "/tmp/moneyhelper-r9-shots/01-xlsx-import.png", fullPage: true });

  await page.keyboard.press("Control+k");
  await expect(page.getByRole("dialog")).toBeVisible();
  await page.screenshot({ path: "/tmp/moneyhelper-r9-shots/02-command-palette.png", fullPage: true });
  await page.keyboard.press("Escape");
  await expect(page.getByRole("dialog")).toHaveCount(0);
  await expect(page.locator("[cmdk-root]")).toHaveCount(0);

  await page.getByRole("button", { name: "账务", exact: true }).first().click();
  await page.getByRole("tab", { name: "账务", exact: true }).first().click();
  await page.getByRole("button", { name: "报税助手", exact: true }).first().click();
  await page.getByRole("button", { name: "月度结账", exact: true }).first().click();
  await expect(page.getByText(/月度结账清单/)).toBeVisible();
  const item = page.locator("main button[aria-pressed].w-full").first();
  await expect(item).toBeVisible();
  const before = await item.getAttribute("aria-pressed");
  await item.click();
  await expect(item).toHaveAttribute("aria-pressed", before === "true" ? "false" : "true");
  const after = await item.getAttribute("aria-pressed");
  await page.screenshot({ path: "/tmp/moneyhelper-r9-shots/03-month-end.png", fullPage: true });
  await page.reload();
  await page.getByRole("button", { name: "总览", exact: true }).first().click();
  await page.getByRole("button", { name: "账务", exact: true }).first().click();
  await page.getByRole("tab", { name: "账务", exact: true }).first().click();
  await page.getByRole("button", { name: "报税助手", exact: true }).first().click();
  await page.getByRole("button", { name: "月度结账", exact: true }).first().click();
  const item2 = page.locator("main button[aria-pressed].w-full").first();
  await expect(item2).toHaveAttribute("aria-pressed", after || "false");
  // 还原勾选，避免测试库留下脏状态
  await item2.click();
  await expect(item2).toHaveAttribute("aria-pressed", before || "false");
  expect(errors).toEqual([]);
});
