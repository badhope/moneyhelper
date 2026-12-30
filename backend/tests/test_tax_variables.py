"""C4-03 税算变量依赖图（DAG）与按拓扑序求值。"""

from __future__ import annotations

import pytest
from app import auth, db
from app.calculations import tax_cit, tax_iit, tax_payroll, tax_vat
from app.calculations.tax_params import tax_params_version
from app.calculations.tax_variables import (
    GROUPS,
    VARIABLES,
    TaxVariable,
    dependencies_of,
    dependents_of,
    evaluate_tax,
    group_variables,
    tax_variable_graph,
    topo_order,
)


def test_graph_structure_and_topo_order() -> None:
    g = tax_variable_graph()
    assert g["version"] == tax_params_version()
    assert g["groups"] == list(GROUPS)
    assert len(g["nodes"]) == len(VARIABLES) == len(g["order"]) == len(set(g["order"]))
    pos = {n: i for i, n in enumerate(g["order"])}
    for v in VARIABLES:
        for dep in v.depends_on:
            assert pos[dep] < pos[v.name], f"{dep} 应排在 {v.name} 之前"
    # 边与依赖一致
    assert len(g["edges"]) == sum(len(v.depends_on) for v in VARIABLES)
    for grp in GROUPS:
        gg = tax_variable_graph(grp)
        assert gg["group"] == grp
        assert all(n["group"] == grp for n in gg["nodes"])
        assert [n for n in gg["order"]] == [v.name for v in group_variables(grp)]
        assert set(gg["order"]) == {v.name for v in group_variables(grp)}
    # 关键链：vat.output_vat → vat.vat_payable → vat.surcharge → vat.total
    assert pos["vat.output_vat"] < pos["vat.vat_payable"] < pos["vat.surcharge"] < pos["vat.total"]
    assert pos["cit.accounting_profit"] < pos["cit.taxable_income"] < pos["cit.tax_payable"] < pos["cit.net_profit"]
    assert pos["iit.taxable_income"] < pos["iit.cumulative_tax"] < pos["iit.current_withholding"]
    assert pos["payroll.gross"] < pos["payroll.net_pay"] < pos["payroll.period_net_pay"]
    # 输入变量一定在派生变量之前
    for grp in GROUPS:
        order = topo_order(group_variables(grp))
        first_derived = next(i for i, v in enumerate(group_variables(grp)) if v.kind == "derived")
        assert all(v.kind == "input" for v in group_variables(grp)[:first_derived])
        assert set(order[: len([v for v in group_variables(grp) if v.kind == "input"])]) == {
            v.name for v in group_variables(grp) if v.kind == "input"
        }
    assert dependencies_of("vat.vat_payable") == ["vat.output_vat", "vat.input_vat", "vat.simple", "vat.exempt_threshold"]
    assert "vat.total" in dependents_of("vat.surcharge")
    assert "vat.total" in dependents_of("vat.vat_payable")
    with pytest.raises(ValueError, match="未知变量"):
        dependencies_of("vat.nope")
    with pytest.raises(ValueError, match="未知变量"):
        dependents_of("vat.nope")
    with pytest.raises(ValueError, match="group 只能是"):
        tax_variable_graph("gst")
    with pytest.raises(ValueError, match="group 只能是"):
        group_variables("gst")


def test_cycle_and_missing_dependency_detection() -> None:
    a = TaxVariable("x.a", "x", "A", "元", "derived", "float", ("x.b",))
    b = TaxVariable("x.b", "x", "B", "元", "derived", "float", ("x.a",))
    with pytest.raises(ValueError, match="存在环"):
        topo_order([a, b])
    with pytest.raises(ValueError, match="不存在"):
        topo_order([TaxVariable("x.a", "x", "A", "元", "derived", "float", ("x.missing",))])
    with pytest.raises(ValueError, match="不能依赖自身"):
        topo_order([TaxVariable("x.a", "x", "A", "元", "derived", "float", ("x.a",))])
    # 重复变量名在模块加载时就会拦（这里直接验证 ImportError 级别的检查函数行为）
    with pytest.raises(ValueError, match="重复变量名"):

        orig = VARIABLES
        import app.calculations.tax_variables as tv

        try:
            tv.VARIABLES = (*orig, orig[0])
            tv._check_unique()
        finally:
            tv.VARIABLES = orig


def test_evaluate_matches_module_functions() -> None:
    # 增值税一般计税 13%：销项 13000、进项 7800、应纳 5200、城建 7%+教育 3%+地方 2% = 624、合计 5824
    v = evaluate_tax("vat", {"vat.sales": 100000, "vat.purchases": 60000, "vat.rate": 0.13, "vat.location": "city"})
    ref = tax_vat.vat(sales=100000, purchases=60000, rate=0.13, location="city")
    assert v["values"]["vat.output_vat"] == 13000.0 and v["values"]["vat.input_vat"] == 7800.0
    assert v["values"]["vat.vat_payable"] == 5200.0
    assert v["values"]["vat.surcharge"] == 624.0 and v["values"]["vat.total"] == 5824.0
    assert v["values"]["vat.method"] == "general@13%"
    assert v["result"] == ref
    # 简易计税 + 免征阈值（简写键也接受）
    ex = evaluate_tax("vat", {"sales": 100000, "simple": True, "simple_rate": 0.03, "location": "county"})
    assert ex["values"]["vat.vat_payable"] == 3000.0 and ex["values"]["vat.method"] == "simple@3%"
    assert ex["values"]["vat.surcharge_detail"] == {"city_construction": 150.0, "education": 90.0, "local_education": 60.0}
    exempt = evaluate_tax("vat", {"vat.sales": 80000, "vat.exempt_threshold": 100000})
    assert exempt["values"]["vat.method"] == "exempt" and exempt["values"]["vat.total"] == 0.0
    # 边界：销售额 0 / 留存留抵（进项大于销项）
    zero = evaluate_tax("vat", {"vat.sales": 0})
    assert zero["values"]["vat.vat_payable"] == 0.0 and zero["values"]["vat.total"] == 0.0
    credit = evaluate_tax("vat", {"vat.sales": 10000, "vat.purchases": 20000, "vat.rate": 0.13})
    assert credit["values"]["vat.vat_payable"] == 0.0 and "留抵" in credit["values"]["vat.note"]

    # 企业所得税：100 万 - 40 万 - 10 万 = 50 万 → 25% = 12.5 万，净利 37.5 万
    c = evaluate_tax("cit", {"cit.revenue": 1_000_000, "cit.cost": 400_000, "cit.expenses": 100_000, "cit.category": "standard"})
    assert c["values"]["cit.accounting_profit"] == 500000.0
    assert c["values"]["cit.taxable_income"] == 500000.0 and c["values"]["cit.rate"] == 0.25
    assert c["values"]["cit.tax_payable"] == 125000.0 and c["values"]["cit.net_profit"] == 375000.0
    assert c["result"] == tax_cit.corporate_income_tax(revenue=1_000_000, cost=400_000, expenses=100_000)
    # 小微 5%，临界 300 万以内；超过 300 万全部转 25% 且 effective_category=standard
    small = evaluate_tax("cit", {"cit.revenue": 2_000_000, "cit.category": "small_micro"})
    assert small["values"]["cit.tax_payable"] == 100000.0 and small["values"]["cit.effective_category"] == "small_micro"
    over = evaluate_tax("cit", {"cit.revenue": 3_000_001, "cit.category": "small_micro"})
    assert over["values"]["cit.rate"] == 0.25 and over["values"]["cit.effective_category"] == "standard"
    exact = evaluate_tax("cit", {"cit.revenue": 3_000_000, "cit.category": "small_micro"})
    assert exact["values"]["cit.rate"] == 0.05 and exact["values"]["cit.tax_payable"] == 150000.0
    # 亏损结转 + 纳税调增：利润 20 万 - 弥补 30 万 + 调增 5 万 → 应税 0，弥补用掉 20 万
    loss = evaluate_tax("cit", {"cit.revenue": 200_000, "cit.loss_carryforward": 300_000, "cit.tax_adjustments": 50_000})
    assert loss["values"]["cit.taxable_income"] == 0.0 and loss["values"]["cit.loss_used"] == 200000.0
    assert loss["values"]["cit.tax_payable"] == 0.0

    # 个税：月薪 30000 × 2 月，三险一金 3000 + 公积金 2000 + 专项 1000
    i = evaluate_tax(
        "iit",
        {"monthly_salary": 30000, "months": 2, "social_insurance": 3000, "housing_fund": 2000, "special_additional": 1000},
    )
    ref_i = tax_iit.individual_income_tax(
        monthly_salary=30000, months=2, social_insurance=3000, housing_fund=2000, special_additional=1000
    )
    assert i["values"]["iit.cumulative_income"] == 60000.0 and i["values"]["iit.cumulative_threshold"] == 10000.0
    assert i["values"]["iit.taxable_income"] == 38000.0
    assert i["values"]["iit.cumulative_tax"] == 1280.0 and i["values"]["iit.current_withholding"] == 1280.0
    assert i["result"] == ref_i
    # 边界：起征点以下 0 税；已预扣大于累计税额不倒贴
    low = evaluate_tax("iit", {"iit.monthly_salary": 5000, "iit.months": 1})
    assert low["values"]["iit.cumulative_tax"] == 0.0 and low["values"]["iit.current_withholding"] == 0.0
    prepaid = evaluate_tax("iit", {"iit.monthly_salary": 20000, "iit.already_withheld": 99999})
    assert prepaid["values"]["iit.cumulative_tax"] == 450.0 and prepaid["values"]["iit.current_withholding"] == 0.0
    multi = evaluate_tax("iit", {"iit.monthly_salary": 20000, "iit.months": 3, "iit.already_withheld": 200.0})
    assert multi["values"]["iit.current_withholding"] == round(multi["values"]["iit.cumulative_tax"] - 200.0, 2)

    # 工资核算：与 payroll() 同口径
    p = evaluate_tax("payroll", {"gross_salary": 20000})
    ref_p = tax_payroll.payroll(gross_salary=20000)
    assert p["values"]["payroll.gross"] == 20000.0
    assert p["values"]["payroll.employee_total"] == ref_p.employee_total
    assert p["values"]["payroll.employer_total"] == ref_p.employer_total
    assert p["values"]["payroll.income_tax"] == ref_p.income_tax
    assert p["values"]["payroll.net_pay"] == ref_p.net_pay
    assert p["values"]["payroll.employer_cost"] == ref_p.employer_cost
    assert p["values"]["payroll.employee"] == ref_p.employee
    assert p["values"]["payroll.period_net_pay"] == ref_p.period_net_pay
    p3 = evaluate_tax("payroll", {"gross_salary": 20000, "months": 3})
    ref_p3 = tax_payroll.payroll(gross_salary=20000, months=3)
    assert p3["values"]["payroll.period_net_pay"] == ref_p3.period_net_pay
    assert p3["values"]["payroll.gross"] == ref_p3.gross


def test_evaluate_validation_errors() -> None:
    with pytest.raises(ValueError, match="group 只能是"):
        evaluate_tax("gst", {})
    with pytest.raises(ValueError, match="inputs 必须是对象"):
        evaluate_tax("vat", ["sales"])  # type: ignore[arg-type]
    with pytest.raises(ValueError, match="未知输入变量"):
        evaluate_tax("vat", {"vat.nope": 1})
    with pytest.raises(ValueError, match="未知输入变量"):
        evaluate_tax("vat", {"cit.revenue": 1})  # 跨组输入
    with pytest.raises(ValueError, match="取值非法"):
        evaluate_tax("vat", {"vat.simple": "maybe"})
    with pytest.raises(ValueError, match="取值非法"):
        evaluate_tax("iit", {"iit.months": 1.5})
    with pytest.raises(ValueError, match="取值非法"):
        evaluate_tax("vat", {"vat.sales": "abc"})
    with pytest.raises(ValueError, match="不能为负"):
        evaluate_tax("vat", {"vat.sales": -1})
    with pytest.raises(ValueError, match="1-12"):
        evaluate_tax("iit", {"iit.monthly_salary": 10000, "iit.months": 13})
    # 布尔字符串/0-1 兼容
    assert evaluate_tax("vat", {"vat.sales": 10000, "vat.simple": "true", "vat.simple_rate": 0.03})["values"]["vat.vat_payable"] == 300.0
    assert evaluate_tax("vat", {"vat.sales": 10000, "vat.simple": 0})["values"]["vat.method"] == "general@13%"


async def test_tax_variables_and_evaluate_endpoints(client) -> None:
    uid = await db.user_create("taxv-user", "pw-123456", "taxv", "user")
    user = await db.user_get(uid)
    assert user is not None
    assert (await client.get("/api/tax/variables")).status_code == 401
    assert (await client.post("/api/tax/evaluate", json={"group": "vat", "inputs": {}})).status_code == 401
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}

    r = await client.get("/api/tax/variables", headers=h)
    assert r.status_code == 200, r.text
    g = r.json()
    assert g["version"] == "2026.12" and len(g["nodes"]) == len(VARIABLES)
    assert g["order"][0].startswith(("vat.", "cit.", "iit.", "payroll."))
    r = await client.get("/api/tax/variables?group=vat", headers=h)
    assert r.status_code == 200 and r.json()["group"] == "vat"
    assert all(n["group"] == "vat" for n in r.json()["nodes"])
    r = await client.get("/api/tax/variables?group=bad", headers=h)
    assert r.status_code == 400 and "group 只能是" in r.json()["error"]

    r = await client.post(
        "/api/tax/evaluate",
        json={"group": "cit", "inputs": {"cit.revenue": 1_000_000, "cit.cost": 600_000}},
        headers=h,
    )
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["ok"] is True and d["group"] == "cit"
    assert d["values"]["cit.taxable_income"] == 400000.0 and d["values"]["cit.tax_payable"] == 100000.0
    r = await client.post("/api/tax/evaluate", json={"group": "nope", "inputs": {}}, headers=h)
    assert r.status_code == 400 and "group 只能是" in r.json()["error"]
    r = await client.post("/api/tax/evaluate", json={"group": "vat", "inputs": {"vat.zzz": 1}}, headers=h)
    assert r.status_code == 400 and "未知输入变量" in r.json()["error"]
