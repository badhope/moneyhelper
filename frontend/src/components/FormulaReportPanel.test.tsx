import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { I18nProvider } from "@/lib/i18n";
import { FormulaReportPanel } from "./FormulaReportPanel";

const apiMocks = vi.hoisted(() => ({
  list: vi.fn(),
  preview: vi.fn(),
  create: vi.fn(),
  update: vi.fn(),
  remove: vi.fn(),
}));

vi.mock("@/lib/api", () => ({
  listFormulaReports: apiMocks.list,
  previewFormulaReport: apiMocks.preview,
  createFormulaReport: apiMocks.create,
  updateFormulaReport: apiMocks.update,
  deleteFormulaReport: apiMocks.remove,
}));

const REPORT = {
  id: 3,
  tenant_id: 1,
  name: "月度经营利润",
  description: "收入 - 费用",
  definition: {
    rows: [{ label: "经营利润", formula: "income - expenses", unit: "元" }],
    variables: { budget: 1000 },
  },
  created_at: "",
  updated_at: "",
};

beforeEach(() => {
  localStorage.setItem("wo.lang", "zh");
  vi.clearAllMocks();
  apiMocks.list.mockResolvedValue([REPORT]);
  apiMocks.preview.mockResolvedValue({
    report_id: 3,
    report_name: "月度经营利润",
    period: "2026-12",
    previous_period: "2026-11",
    compare: "mom",
    variables: {},
    previous_variables: {},
    rows: [
      {
        key: "r1",
        label: "经营利润",
        formula: "income - expenses",
        unit: "元",
        value: 1200,
        previous: 1000,
        delta: 200,
        pct: 20,
      },
    ],
  });
});

function renderPanel() {
  render(
    <I18nProvider>
      <FormulaReportPanel />
    </I18nProvider>,
  );
}

describe("FormulaReportPanel 公式报表设计器", () => {
  it("列出模板，选择后按期间与环比预览并展示对比列", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("月度经营利润")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /月度经营利润/ }));
    expect((screen.getByLabelText("模板名称") as HTMLInputElement).value).toBe("月度经营利润");

    const compare = screen.getByLabelText("对比口径") as HTMLSelectElement;
    fireEvent.change(compare, { target: { value: "mom" } });
    fireEvent.change(screen.getByLabelText(/期间/), { target: { value: "2026-12" } });
    fireEvent.click(screen.getByRole("button", { name: /预览计算/ }));

    await waitFor(() => expect(apiMocks.preview).toHaveBeenCalled());
    expect(apiMocks.preview).toHaveBeenCalledWith({
      rows: [{ label: "经营利润", formula: "income - expenses", unit: "元" }],
      variables: { budget: 1000 },
      period: "2026-12",
      compare: "mom",
    });
    await waitFor(() => expect(screen.getByText("+20%")).toBeInTheDocument());
    expect(screen.getByText(/已按 2026-12 计算/)).toBeInTheDocument();
  });

  it("新建模板校验必填，保存时提交明细行与变量", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("月度经营利润")).toBeInTheDocument());

    fireEvent.click(screen.getByRole("button", { name: /新建模板/ }));
    fireEvent.click(screen.getByRole("button", { name: /保存模板/ }));
    await waitFor(() => expect(screen.getByText("模板名称必填")).toBeInTheDocument());

    fireEvent.change(screen.getByLabelText("模板名称"), { target: { value: "毛利" } });
    fireEvent.click(screen.getByRole("button", { name: /保存模板/ }));
    await waitFor(() => expect(screen.getByText("至少填写一行公式")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText("第 1 行名称"), { target: { value: "毛利" } });
    fireEvent.change(screen.getByLabelText("第 1 行公式"), { target: { value: "income - cost" } });
    fireEvent.change(screen.getByLabelText(/自定义变量/), { target: { value: "{\"cost\": 30}" } });
    apiMocks.create.mockResolvedValue({ ok: true, report: { ...REPORT, id: 9, name: "毛利" } });

    fireEvent.click(screen.getByRole("button", { name: /保存模板/ }));
    await waitFor(() => expect(apiMocks.create).toHaveBeenCalled());
    expect(apiMocks.create).toHaveBeenCalledWith({
      name: "毛利",
      description: "",
      rows: [{ label: "毛利", formula: "income - cost", unit: "" }],
      variables: { cost: 30 },
    });
  });

  it("变量 JSON 非法时提示错误，不调用 API", async () => {
    renderPanel();
    await waitFor(() => expect(screen.getByText("月度经营利润")).toBeInTheDocument());
    fireEvent.change(screen.getByLabelText(/自定义变量/), { target: { value: "{oops" } });
    fireEvent.click(screen.getByRole("button", { name: /预览计算/ }));
    await waitFor(() => expect(screen.getByText(/Unexpected|Expected/i)).toBeInTheDocument());
    expect(apiMocks.preview).not.toHaveBeenCalled();
  });
});
