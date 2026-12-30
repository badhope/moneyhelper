"""税算变量依赖图（C4-03，对标 OpenFisca 的变量/公式体系）。

OpenFisca 在运行时递归计算变量并靠 tracer 记录依赖；这里给 MoneyHelper 的四大税种
建一份**静态 DAG 注册表**：每个变量声明分组、类型、单位、输入/派生、依赖列表，
`topo_order()` 用 Kahn 算法给出求值顺序并检测环/缺失依赖；`evaluate_tax()` 按拓扑序
调用既有纯函数（vat / corporate_income_tax / individual_income_tax / payroll）填充各变量。
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from .tax_params import tax_params_version


@dataclass(frozen=True)
class TaxVariable:
    name: str
    group: str
    label: str
    unit: str
    kind: str  # "input" | "derived"
    dtype: str = "float"  # float | int | bool | str | dict
    depends_on: tuple[str, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "group": self.group,
            "label": self.label,
            "unit": self.unit,
            "kind": self.kind,
            "dtype": self.dtype,
            "depends_on": list(self.depends_on),
        }


def _i(group: str, suffix: str, label: str, unit: str = "元", dtype: str = "float") -> TaxVariable:
    return TaxVariable(f"{group}.{suffix}", group, label, unit, "input", dtype)


def _d(
    group: str, suffix: str, label: str, deps: tuple[str, ...], unit: str = "元", dtype: str = "float"
) -> TaxVariable:
    return TaxVariable(
        f"{group}.{suffix}", group, label, unit, "derived", dtype, tuple(f"{group}.{d}" for d in deps)
    )


VARIABLES: tuple[TaxVariable, ...] = (
    # ---- 增值税及附加 ----
    _i("vat", "sales", "销售额（不含税）"),
    _i("vat", "purchases", "采购额（不含税）"),
    _i("vat", "rate", "一般计税税率", "比例"),
    _i("vat", "simple", "是否简易计税", "布尔", "bool"),
    _i("vat", "simple_rate", "简易征收率", "比例"),
    _i("vat", "location", "城建税所在地", "枚举", "str"),
    _i("vat", "exempt_threshold", "小规模免征阈值"),
    _d("vat", "method", "计税方法标签", ("simple", "rate", "simple_rate", "sales", "exempt_threshold"), "文本", "str"),
    _d("vat", "output_vat", "销项税额", ("sales", "rate", "simple", "simple_rate", "exempt_threshold")),
    _d("vat", "input_vat", "进项税额", ("purchases", "rate", "simple", "exempt_threshold")),
    _d("vat", "vat_payable", "应纳增值税", ("output_vat", "input_vat", "simple", "exempt_threshold")),
    _d(
        "vat",
        "surcharge_detail",
        "附加税明细",
        ("vat_payable", "location", "sales", "exempt_threshold"),
        "元",
        "dict",
    ),
    _d("vat", "surcharge", "附加税合计", ("surcharge_detail",)),
    _d("vat", "total", "增值税及附加合计", ("vat_payable", "surcharge")),
    _d("vat", "note", "备注", ("output_vat", "input_vat", "simple", "exempt_threshold"), "文本", "str"),
    # ---- 企业所得税 ----
    _i("cit", "revenue", "收入"),
    _i("cit", "cost", "成本"),
    _i("cit", "expenses", "费用"),
    _i("cit", "other_deductions", "其他扣除"),
    _i("cit", "loss_carryforward", "弥补以前年度亏损"),
    _i("cit", "tax_adjustments", "纳税调整额"),
    _i("cit", "category", "企业类型", "枚举", "str"),
    _d("cit", "accounting_profit", "会计利润", ("revenue", "cost", "expenses", "other_deductions")),
    _d("cit", "taxable_income", "应纳税所得额", ("accounting_profit", "loss_carryforward", "tax_adjustments")),
    _d("cit", "loss_used", "实际弥补亏损", ("accounting_profit", "loss_carryforward")),
    _d("cit", "effective_category", "适用类型", ("category", "taxable_income"), "枚举", "str"),
    _d("cit", "rate", "适用税率", ("effective_category",), "比例"),
    _d("cit", "tax_payable", "应纳所得税额", ("taxable_income", "rate")),
    _d("cit", "net_profit", "净利润", ("accounting_profit", "tax_payable")),
    _d("cit", "effective_rate", "实际税负率", ("tax_payable", "taxable_income"), "比例"),
    _d("cit", "note", "备注", ("effective_category", "taxable_income"), "文本", "str"),
    # ---- 个人所得税 ----
    _i("iit", "monthly_salary", "月工资"),
    _i("iit", "months", "累计月数", "月", "int"),
    _i("iit", "social_insurance", "月三险一金个人部分"),
    _i("iit", "housing_fund", "月住房公积金个人部分"),
    _i("iit", "special_additional", "月专项附加扣除"),
    _i("iit", "other_deductions", "月其他扣除"),
    _i("iit", "already_withheld", "已预扣税额"),
    _d("iit", "cumulative_income", "累计收入", ("monthly_salary", "months")),
    _d("iit", "cumulative_threshold", "累计减除费用", ("months",)),
    _d("iit", "cumulative_social", "累计三险一金", ("social_insurance", "months")),
    _d("iit", "cumulative_housing_fund", "累计住房公积金", ("housing_fund", "months")),
    _d("iit", "cumulative_special_additional", "累计专项附加扣除", ("special_additional", "months")),
    _d("iit", "cumulative_other", "累计其他扣除", ("other_deductions", "months")),
    _d(
        "iit",
        "taxable_income",
        "累计应纳税所得额",
        (
            "cumulative_income",
            "cumulative_threshold",
            "cumulative_social",
            "cumulative_housing_fund",
            "cumulative_special_additional",
            "cumulative_other",
        ),
    ),
    _d("iit", "cumulative_tax", "累计应纳税额", ("taxable_income",)),
    _d("iit", "current_withholding", "本期应预扣", ("cumulative_tax", "already_withheld")),
    _d("iit", "effective_rate", "实际税负率", ("cumulative_tax", "cumulative_income"), "比例"),
    # ---- 工资核算 ----
    _i("payroll", "gross_salary", "应发工资"),
    _i("payroll", "social_base", "社保缴费基数"),
    _i("payroll", "housing_base", "公积金缴费基数"),
    _i("payroll", "special_additional", "月专项附加扣除"),
    _i("payroll", "other_deductions", "月其他扣除"),
    _i("payroll", "already_withheld", "已预扣税额"),
    _i("payroll", "months", "累计月数", "月", "int"),
    _d("payroll", "gross", "应发合计", ("gross_salary", "months")),
    _d("payroll", "employee", "个人五险一金明细", ("gross_salary", "social_base", "housing_base", "months"), "元", "dict"),
    _d("payroll", "employee_total", "个人五险一金合计", ("employee",)),
    _d("payroll", "employer", "企业五险一金明细", ("gross_salary", "social_base", "housing_base", "months"), "元", "dict"),
    _d("payroll", "employer_total", "企业五险一金合计", ("employer",)),
    _d("payroll", "taxable_income", "应纳税所得额", ("gross_salary", "employee_total", "special_additional", "other_deductions", "months")),
    _d("payroll", "income_tax", "个税（累计口径）", ("gross_salary", "employee_total", "special_additional", "other_deductions", "already_withheld", "months")),
    _d("payroll", "current_month_tax", "当月个税", ("income_tax", "months")),
    _d("payroll", "net_pay", "实发工资（单月）", ("gross", "employee_total", "income_tax")),
    _d("payroll", "period_net_pay", "期间实发合计", ("net_pay", "months")),
    _d("payroll", "employer_cost", "企业总成本", ("gross", "employer_total")),
    _d("payroll", "notes", "备注", ("gross_salary", "social_base", "housing_base", "months"), "文本", "list"),
)

GROUPS = ("vat", "cit", "iit", "payroll")
_BY_NAME: dict[str, TaxVariable] = {v.name: v for v in VARIABLES}


def _check_unique() -> None:
    if len(_BY_NAME) != len(VARIABLES):
        seen: set[str] = set()
        for v in VARIABLES:
            if v.name in seen:
                raise ValueError(f"重复变量名：{v.name}")
            seen.add(v.name)


_check_unique()


def _validate(variables: list[TaxVariable] | tuple[TaxVariable, ...]) -> dict[str, TaxVariable]:
    by_name = {v.name: v for v in variables}
    for v in variables:
        for dep in v.depends_on:
            if dep not in by_name:
                raise ValueError(f"变量 {v.name} 依赖了不存在的变量 {dep}")
        if v.name in v.depends_on:
            raise ValueError(f"变量 {v.name} 不能依赖自身")
    return by_name


def topo_order(variables: list[TaxVariable] | tuple[TaxVariable, ...] | None = None) -> list[str]:
    """Kahn 拓扑排序；存在环时抛 ValueError（列出环上节点）。

    确定性：同层按声明顺序出队（输入变量声明在前，因此输入总在派生之前）。
    """
    import heapq

    items = list(VARIABLES if variables is None else variables)
    _validate(items)
    decl = {v.name: i for i, v in enumerate(items)}
    indeg = {v.name: 0 for v in items}
    children: dict[str, list[str]] = {v.name: [] for v in items}
    for v in items:
        for dep in v.depends_on:
            indeg[v.name] += 1
            children[dep].append(v.name)
    ready = [decl[n] for n, d in indeg.items() if d == 0]
    heapq.heapify(ready)
    order: list[str] = []
    by_idx = [v.name for v in items]
    while ready:
        n = by_idx[heapq.heappop(ready)]
        order.append(n)
        for c in children[n]:
            indeg[c] -= 1
            if indeg[c] == 0:
                heapq.heappush(ready, decl[c])
    if len(order) != len(items):
        stuck = sorted(n for n in indeg if indeg[n] > 0)
        raise ValueError(f"变量依赖存在环：{', '.join(stuck)}")
    return order


def group_variables(group: str | None = None) -> list[TaxVariable]:
    if group is None:
        return list(VARIABLES)
    if group not in GROUPS:
        raise ValueError(f"group 只能是 {'/'.join(GROUPS)}")
    return [v for v in VARIABLES if v.group == group]


def dependencies_of(name: str) -> list[str]:
    v = _BY_NAME.get(name)
    if v is None:
        raise ValueError(f"未知变量：{name}")
    return list(v.depends_on)


def dependents_of(name: str) -> list[str]:
    if name not in _BY_NAME:
        raise ValueError(f"未知变量：{name}")
    return sorted(v.name for v in VARIABLES if name in v.depends_on)


def tax_variable_graph(group: str | None = None) -> dict[str, Any]:
    """返回 DAG：节点、边、拓扑序、参数版本号。"""
    items = group_variables(group)
    order = topo_order(items)
    names = {v.name for v in items}
    edges = [{"from": dep, "to": v.name} for v in items for dep in v.depends_on if dep in names]
    return {
        "version": tax_params_version(),
        "group": group,
        "groups": list(GROUPS) if group is None else [group],
        "order": order,
        "nodes": [v.to_dict() for v in items],
        "edges": edges,
    }


def _coerce(spec: TaxVariable, raw: Any) -> Any:
    if raw is None:
        return None
    try:
        if spec.dtype == "bool":
            if isinstance(raw, bool):
                return raw
            if isinstance(raw, (int, float)) and raw in (0, 1):
                return bool(raw)
            if isinstance(raw, str) and raw.strip().lower() in ("true", "false", "1", "0"):
                return raw.strip().lower() in ("true", "1")
            raise ValueError
        if spec.dtype == "int":
            x = float(raw)
            if not math.isfinite(x) or x != int(x):
                raise ValueError
            return int(x)
        if spec.dtype == "float":
            x = float(raw)
            if not math.isfinite(x):
                raise ValueError
            return x
        if spec.dtype == "str":
            if not isinstance(raw, str):
                raise ValueError
            return raw
        return raw
    except (TypeError, ValueError):
        raise ValueError(f"{spec.name} 取值非法（期望 {spec.dtype}）：{raw!r}") from None


def _call_kwargs(group: str, inputs: dict[str, Any]) -> dict[str, Any]:
    """把带前缀的输入转成底层函数的关键字参数（只取底层函数的参数名）。"""
    if group == "vat":
        allowed = {"sales", "purchases", "rate", "simple", "simple_rate", "location", "exempt_threshold"}
    elif group == "cit":
        allowed = {
            "revenue", "cost", "expenses", "other_deductions", "loss_carryforward", "category", "tax_adjustments"
        }
    elif group == "iit":
        allowed = {
            "monthly_salary", "months", "social_insurance", "housing_fund", "special_additional",
            "other_deductions", "already_withheld",
        }
    else:
        allowed = {
            "gross_salary", "social_base", "housing_base", "special_additional", "other_deductions",
            "already_withheld", "months",
        }
    return {k.split(".", 1)[1]: v for k, v in inputs.items() if k.split(".", 1)[1] in allowed}


def evaluate_tax(group: str, inputs: dict[str, Any] | None = None) -> dict[str, Any]:
    """按 DAG 拓扑序求值：输入变量 → 底层税算函数 → 各派生变量。

    inputs 键为带前缀变量名（`vat.sales`）；也接受不带前缀的简写。
    未提供的输入走底层函数默认值（与直接调用函数一致）。
    """
    from .tax_cit import corporate_income_tax
    from .tax_iit import individual_income_tax
    from .tax_payroll import payroll
    from .tax_vat import vat

    if group not in GROUPS:
        raise ValueError(f"group 只能是 {'/'.join(GROUPS)}")
    if inputs is None:
        inputs = {}
    if not isinstance(inputs, dict):
        raise ValueError("inputs 必须是对象")

    specs = {v.name: v for v in group_variables(group)}
    provided: dict[str, Any] = {}
    for k, v in inputs.items():
        key = str(k)
        name = key if "." in key else f"{group}.{key}"
        spec = specs.get(name)
        if spec is None or spec.kind != "input":
            raise ValueError(f"未知输入变量：{k}")
        if v is not None:
            provided[name] = _coerce(spec, v)

    kwargs = _call_kwargs(group, provided)
    try:
        if group == "vat":
            res = vat(**kwargs)
        elif group == "cit":
            res = corporate_income_tax(**kwargs)
        elif group == "iit":
            res = individual_income_tax(**kwargs)
        else:
            pr = payroll(**kwargs)
            res = {
                "gross": pr.gross,
                "employee": pr.employee,
                "employee_total": pr.employee_total,
                "employer": pr.employer,
                "employer_total": pr.employer_total,
                "taxable_income": pr.taxable_income,
                "income_tax": pr.income_tax,
                "current_month_tax": pr.current_month_tax,
                "net_pay": pr.net_pay,
                "period_net_pay": pr.period_net_pay,
                "employer_cost": pr.employer_cost,
                "notes": pr.notes,
            }
    except ValueError as exc:
        raise ValueError(str(exc)) from None

    values: dict[str, Any] = dict(provided)
    for v in group_variables(group):
        if v.kind != "derived":
            continue
        key = v.name.split(".", 1)[1]
        if group == "cit" and key == "effective_category":
            values[v.name] = res.get("category")
        elif key in res:
            values[v.name] = res[key]

    order = topo_order(group_variables(group))
    return {
        "group": group,
        "version": tax_params_version(),
        "order": order,
        "values": {name: values[name] for name in order if name in values},
        "result": res,
    }
