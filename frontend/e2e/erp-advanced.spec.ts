import { test, expect, request, type APIRequestContext } from "@playwright/test";
import fs from "node:fs";

/**
 * R6 前端操作界面真实闭环：
 * 采购明细 → 收货 GRN → 应付明细 → 三单匹配；销售发票外币开票 → 确认 → 收款（汇兑损益）；
 * 报表工作区 → 公式报表设计器预览/保存 → 外币应收敞口。
 */

const NOW = new Date();
const YM = `${NOW.getFullYear()}-${String(NOW.getMonth() + 1).padStart(2, "0")}`;
const TODAY = `${YM}-${String(NOW.getDate()).padStart(2, "0")}`;
const SHOTS = "/tmp/moneyhelper-r6-shots";

async function ensureAccount(ctx: APIRequestContext, code: string, name: string, type: string) {
  const r = await ctx.post("/api/gl/accounts", { data: { code, name, type } });
  if (r.ok()) return;
  const list = await (await ctx.get("/api/gl/accounts")).json();
  const found = (list.accounts || []).some((a: { code: string }) => a.code === code);
  if (!found) throw new Error(`创建科目 ${code} 失败: ${await r.text()}`);
}

async function prepare(ctx: APIRequestContext) {
  for (const [code, name, type] of [
    ["1122", "应收账款", "asset"],
    ["6001", "主营业务收入", "income"],
    ["2221", "应交税费", "liability"],
    ["6601", "采购费用", "expense"],
    ["6603", "财务费用-汇兑损益", "expense"],
    ["2202", "应付账款", "liability"],
    ["1002", "银行存款", "asset"],
  ]) {
    await ensureAccount(ctx, code, name, type);
  }
  await ctx.post("/api/gl/periods", { data: { year: NOW.getFullYear(), month: NOW.getMonth() + 1 } });
  await ctx.post("/api/currency", { data: { code: "USD", name: "美元", symbol: "$" } });
  await ctx.post("/api/currency/rates", {
    data: { base: "USD", quote: "CNY", rate: 7.2, date: TODAY },
  });
}

test.describe("R6 ERP 进阶前端界面", () => {
  test("采购收货三单匹配 + 外币销售发票 + 公式报表 + 外币敞口", async ({ page }) => {
    test.setTimeout(240_000);
    fs.mkdirSync(SHOTS, { recursive: true });
    const suffix = String(Date.now()).slice(-6);
    const vendorName = `R6供应商${suffix}`;
    const invoiceNo = `SI-R6-${suffix}`;
    const fxInvoiceNo = `SI-R6-FX-${suffix}`;
    const payableInv = `AP-INV-R6-${suffix}`;
    const formulaName = `R6公式毛利${suffix}`;
    const product = `R6螺丝${suffix}`;

    const ctx = await request.newContext({ baseURL: "http://127.0.0.1:8788" });
    await prepare(ctx);
    await ctx.dispose();

    const errors: string[] = [];
    page.on("pageerror", (e) => errors.push(e.message));
    await page.addInitScript(() => {
      try {
        localStorage.setItem("wo.onboarded", "1");
        localStorage.setItem("wo.lang", "zh");
      } catch {
        /* ignore */
      }
    });

    await page.goto("/", { waitUntil: "networkidle" });
    await page.getByRole("button", { name: "总览" }).first().click();
    await page.getByRole("button", { name: "业务" }).click();
    await page.getByRole("tab", { name: "单据" }).click();
    await page.getByRole("button", { name: "采购应付", exact: true }).click();
    await expect(page.getByText("采购与应付")).toBeVisible({ timeout: 20_000 });

    // 1) 供应商
    await page.getByRole("button", { name: "供应商", exact: true }).click();
    await page.getByRole("button", { name: /新增供应商/ }).click();
    await page.getByLabel("供应商编码").fill(`R6${suffix}`);
    await page.getByLabel("供应商名称").fill(vendorName);
    await page.getByRole("button", { name: "保存供应商" }).click();
    await expect(page.getByText(vendorName)).toBeVisible();

    // 2) 采购单：只填明细行，金额留空
    await page.getByRole("button", { name: "采购单", exact: true }).click();
    await page.getByRole("button", { name: /新建采购单/ }).click();
    await page.getByLabel("供应商", { exact: true }).selectOption({ label: `R6${suffix} ${vendorName}` });
    await page.getByLabel("第 1 行品名").fill(product);
    await page.getByLabel("第 1 行数量").fill("10");
    await page.getByLabel("第 1 行单价").fill("20");
    await page.getByRole("button", { name: "保存采购单" }).click();

    const orderRow = page.locator("div.rounded-lg.border").filter({ hasText: vendorName }).first();
    await expect(orderRow).toBeVisible();
    await expect(orderRow.getByText(/¥200/)).toBeVisible();
    await orderRow.getByRole("button", { name: "提交" }).click();
    await expect(orderRow.getByText("待审核")).toBeVisible();
    await orderRow.getByRole("button", { name: "通过" }).click();
    await expect(orderRow.getByText("已审核")).toBeVisible();

    // 3) 登记收货 GRN
    await orderRow.getByRole("button", { name: /登记收货/ }).click();
    await expect(orderRow.getByText(new RegExp(`1\\. ${product}`))).toBeVisible();
    await orderRow.getByLabel("明细 1 本次收货数量").fill("10");
    await orderRow.getByLabel("备注").fill("R6 首批到货");
    await orderRow.getByRole("button", { name: "确认收货" }).click();
    await expect(orderRow.getByText("历史收货单")).toBeVisible();
    await expect(orderRow.getByText(/GR-\d{6}-\d{4}/)).toBeVisible();
    await orderRow.scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/01-procurement-receipt.png`, fullPage: true });

    // 4) 应付明细行 + 三单匹配
    await page.getByRole("button", { name: "应付单", exact: true }).click();
    await page.getByRole("button", { name: /新建应付单/ }).click();
    await page.getByLabel("供应商", { exact: true }).selectOption({ label: `R6${suffix} ${vendorName}` });
    await page.getByLabel("关联采购单").selectOption({ index: 1 });
    await expect(page.getByLabel("明细 1 开票数量")).toBeVisible({ timeout: 10_000 });
    await page.getByLabel("明细 1 开票数量").fill("10");
    await page.getByLabel("发票号").fill(payableInv);
    await page.getByLabel("支出科目（费用/资产）").selectOption({ label: "6601 采购费用" });
    await page.getByLabel("应付科目（负债）").selectOption({ label: "2202 应付账款" });
    await page.getByRole("button", { name: "保存应付单" }).click();

    const payableRow = page.locator("div.rounded-lg.border").filter({ hasText: payableInv }).first();
    await expect(payableRow).toBeVisible();
    await expect(payableRow.getByText(/¥200/)).toBeVisible();
    await payableRow.getByRole("button", { name: "提交" }).click();
    await expect(payableRow.getByText("待审核")).toBeVisible();
    await payableRow.getByRole("button", { name: "通过" }).click();
    await expect(payableRow.getByText("已审核")).toBeVisible();
    await payableRow.getByRole("button", { name: /三单匹配/ }).click();
    await expect(payableRow.getByText("匹配通过")).toBeVisible({ timeout: 10_000 });
    await expect(payableRow.getByText("匹配通过")).toHaveClass(/emerald/);
    await payableRow.getByText("匹配通过").scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/02-procurement-match.png`, fullPage: true });

    // 5) 外币销售发票：开票 → 提交 → 确认收入 → 收款（结算汇率产生汇兑收益）
    await page.getByRole("button", { name: "销售发票", exact: true }).click();
    await expect(page.getByText("销售发票（应收）")).toBeVisible();
    await page.getByRole("button", { name: /新建销售发票/ }).click();
    await page.getByLabel("客户名称").fill(`R6客户${suffix}`);
    await page.getByLabel("发票号").fill(invoiceNo);
    await page.getByLabel("价税合计").fill("100");
    await page.getByLabel("税额").fill("0");
    await expect(page.getByLabel("币种").locator("option", { hasText: "USD" })).toHaveCount(1);
    await page.getByLabel("币种").selectOption("USD");
    await page.getByLabel("入账汇率").fill("7");
    await page.getByLabel("应收科目").selectOption({ label: "1122 应收账款" });
    await page.getByLabel("收入科目").selectOption({ label: "6001 主营业务收入" });
    await page.getByRole("button", { name: "创建草稿" }).click();

    const salesRow = page.locator("div.rounded-lg.border").filter({ hasText: invoiceNo }).first();
    await expect(salesRow).toBeVisible();
    await expect(salesRow.getByText(/USD 100\.00/)).toBeVisible();
    await salesRow.getByRole("button", { name: "提交" }).click();
    await expect(salesRow.getByText("已提交")).toBeVisible();
    await salesRow.getByRole("button", { name: "确认收入" }).click();
    await expect(salesRow.getByText("已确认")).toBeVisible();
    await salesRow.getByRole("button", { name: "登记收款" }).click();
    await expect(salesRow.getByLabel("收款金额（USD）")).toHaveValue("100");
    await salesRow.getByLabel("收款账户").selectOption({ label: "1002 银行存款" });
    await salesRow.getByLabel("结算汇率").fill("7.2");
    const fxAccount = salesRow.getByLabel("汇兑损益科目");
    const fxLabel = (await fxAccount.locator("option", { hasText: "6603" }).first().textContent())?.trim() || "";
    await fxAccount.selectOption({ label: fxLabel });
    await page.screenshot({ path: `${SHOTS}/03-sales-pay-form.png`, fullPage: true });
    await salesRow.getByRole("button", { name: "确认收款" }).click();
    await expect(salesRow.getByText("已收款")).toBeVisible({ timeout: 12_000 });
    await page.screenshot({ path: `${SHOTS}/04-sales-paid.png`, fullPage: true });

    // 5b) 再造一张未收外币发票（已收款的不在敞口里），供外币敞口面板展示
    const fxApi = await request.newContext({ baseURL: "http://127.0.0.1:8788" });
    const acctList = (await (await fxApi.get("/api/gl/accounts")).json()).accounts as { id: number; code: string }[];
    const recvId = acctList.find((a) => a.code === "1122")?.id;
    const incId = acctList.find((a) => a.code === "6001")?.id;
    const created = await fxApi.post("/api/sales-invoices", {
      data: {
        customer_name: `R6敞口客户${suffix}`,
        invoice_no: fxInvoiceNo,
        invoice_date: TODAY,
        amount: 100,
        tax: 0,
        currency: "USD",
        fx_rate: 7,
        receivable_account_id: recvId,
        income_account_id: incId,
      },
    });
    if (!created.ok()) throw new Error(`创建敞口发票失败: ${await created.text()}`);
    const fxInvId = (await created.json()).invoice.id as number;
    await fxApi.post(`/api/sales-invoices/${fxInvId}/submit`);
    const confirmedFx = await fxApi.post(`/api/sales-invoices/${fxInvId}/confirm`);
    if (!confirmedFx.ok()) throw new Error(`确认敞口发票失败: ${await confirmedFx.text()}`);
    await fxApi.dispose();

    // 6) 报表工作区：公式报表设计器 + 外币应收敞口
    await page.getByRole("button", { name: "账务", exact: true }).click();
    await page.getByRole("tab", { name: "账务", exact: true }).click();
    // 账务工作区默认落在「经营报表」；公式报表设计器在「总账 → 报表」的 ReportHub 里
    await page.getByRole("button", { name: "记账明细", exact: true }).click();
    await page.getByRole("button", { name: "报表", exact: true }).click();
    await page.getByRole("button", { name: /公式报表设计器/ }).click();
    await page.getByLabel("模板名称").fill(formulaName);
    await page.getByLabel("第 1 行名称").fill("毛利");
    await page.getByLabel("第 1 行公式").fill("income - expenses");
    await page.getByLabel(/自定义变量/).fill('{"income":1000,"expenses":400}');
    await page.getByRole("button", { name: "预览计算" }).click();
    await expect(page.locator("table").getByText("600", { exact: true })).toBeVisible();
    await page.getByRole("button", { name: "保存模板" }).click();
    await expect(page.getByRole("button", { name: new RegExp(formulaName) })).toBeVisible();
    await page.locator("table").filter({ hasText: "600" }).first().scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/05-formula-designer.png`, fullPage: true });

    await page.getByRole("button", { name: /外币应收敞口/ }).click();
    await expect(page.getByText("未实现汇兑损益").first()).toBeVisible({ timeout: 10_000 });
    await expect(page.getByText(fxInvoiceNo)).toBeVisible();
    await expect(page.getByText("+¥20").first()).toBeVisible();
    await page.getByText(fxInvoiceNo).scrollIntoViewIfNeeded();
    await page.screenshot({ path: `${SHOTS}/06-fx-exposure.png`, fullPage: true });

    expect(errors, `页面异常：${errors.join("\n")}`).toEqual([]);
  });
});
