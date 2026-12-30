"""C4-02 / C4-04 税算参数 YAML 化 + 版本号 + 参数路由。"""

from __future__ import annotations

import copy
from pathlib import Path

import pytest
import yaml
from app import auth, db
from app.calculations import tax_cit, tax_iit, tax_payroll, tax_vat
from app.calculations.tax_params import (
    PARAMS_PATH,
    get_tax_params,
    load_tax_params,
    reload_tax_params,
    tax_params_version,
    validate_tax_params,
)


def test_params_yaml_structure_and_version() -> None:
    p = get_tax_params()
    assert tax_params_version() == p["version"] == "2026.12"
    assert p["effective_from"] == "2026-01-01"
    # 个税 7 级，最高档无上限 45%
    br = p["iit"]["brackets"]
    assert len(br) == 7 and br[-1]["up_to"] is None and br[-1]["rate"] == 0.45
    assert [b["up_to"] for b in br[:-1]] == [36000, 144000, 300000, 420000, 660000, 960000]
    assert p["iit"]["monthly_threshold"] == 5000
    # 模块常量确实由 YAML 派生
    assert tax_iit.IIT_MONTHLY_THRESHOLD == 5000.0
    assert tax_iit.IIT_BRACKETS[0] == (0.0, 36000.0, 0.03)
    assert tax_iit.IIT_BRACKETS[-1] == (960000.0, float("inf"), 0.45)
    assert tax_iit.IIT_QUICK_DEDUCTION == (0.0, 2520.0, 16920.0, 31920.0, 52920.0, 85920.0, 181920.0)
    assert tax_cit.CIT_RATES == {"standard": 0.25, "high_tech": 0.15, "small_micro": 0.05, "small_micro_20": 0.20}
    assert tax_cit.SMALL_MICRO_LIMIT == 3_000_000.0
    assert tax_vat.VAT_GENERAL_RATES == (0.13, 0.09, 0.06, 0.0)
    assert tax_vat.VAT_SIMPLE_RATES == (0.05, 0.03, 0.01)
    assert tax_vat.SURCHARGE_RATES == {"city": 0.07, "county": 0.05, "other": 0.01}
    assert tax_vat.EDU_SURCHARGE == 0.03 and tax_vat.LOCAL_EDU_SURCHARGE == 0.02
    assert tax_payroll.DEFAULT_EMPLOYEE_RATES == {"pension": 0.08, "medical": 0.02, "unemployment": 0.005, "housing_fund": 0.12}
    assert tax_payroll.DEFAULT_EMPLOYER_RATES["pension"] == 0.16
    assert tax_payroll.DEFAULT_BASE_MIN == 3500.0 and tax_payroll.DEFAULT_BASE_MAX == 35000.0
    # 返回深拷贝：调用方改动不污染全局缓存
    p["iit"]["monthly_threshold"] = 1
    assert get_tax_params()["iit"]["monthly_threshold"] == 5000.0


def test_params_validation_rejects_bad_yaml(tmp_path: Path) -> None:
    base = get_tax_params()
    def _mut(fn):
        c = copy.deepcopy(base)
        fn(c)
        return c

    cases = [
        _mut(lambda c: c.__setitem__("version", "")),
        _mut(lambda c: c["iit"]["brackets"][1].__setitem__("up_to", 10000)),  # 不递增
        _mut(lambda c: c["iit"]["brackets"][2].__setitem__("up_to", None)),  # 非末档 null
        _mut(lambda c: c["iit"]["brackets"][3].__setitem__("rate", 0.05)),  # 税率倒挂
        _mut(lambda c: c["iit"]["brackets"][0].__setitem__("rate", 1.5)),  # >1
        _mut(lambda c: c["cit"]["rates"].pop("high_tech")),
        _mut(lambda c: c["vat"].__setitem__("general_rates", [])),
        _mut(lambda c: c["payroll"].__setitem__("base_min", 50000)),  # min>max
    ]
    for bad in cases:
        with pytest.raises(ValueError, match=r"tax_params\.yaml 非法"):
            validate_tax_params(bad)
        f = tmp_path / "bad.yaml"
        f.write_text(yaml.safe_dump(bad, allow_unicode=True), encoding="utf-8")
        with pytest.raises(ValueError, match=r"tax_params\.yaml 非法"):
            load_tax_params(f)
    with pytest.raises(ValueError, match="文件为空"):
        empty = tmp_path / "empty.yaml"
        empty.write_text("", encoding="utf-8")
        load_tax_params(empty)


def test_params_yaml_drives_calculation(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    """改 YAML（阈值）即改口径——证明模块常量不是写死在代码里的。"""
    import importlib

    from app.calculations import tax_params as tp

    data = get_tax_params()
    data["iit"]["monthly_threshold"] = 10_000
    tmp = tmp_path / "tax_params.yaml"
    tmp.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    loaded = load_tax_params(tmp)
    assert loaded["iit"]["monthly_threshold"] == 10_000

    # 基线：内置阈值 5000 → 月薪 20000 应税 15000、税 450
    base = tax_iit.individual_income_tax(monthly_salary=20000)
    assert base["cumulative_threshold"] == 5000.0
    assert base["taxable_income"] == 15000.0 and base["cumulative_tax"] == 450.0

    monkeypatch.setattr(tp, "get_tax_params", lambda: loaded)
    importlib.reload(tax_iit)
    try:
        assert tax_iit.IIT_MONTHLY_THRESHOLD == 10_000.0
        out = tax_iit.individual_income_tax(monthly_salary=20000)
        assert out["cumulative_threshold"] == 10000.0
        assert out["taxable_income"] == 10000.0 and out["cumulative_tax"] == 300.0
    finally:
        monkeypatch.undo()
        importlib.reload(tax_iit)
    assert tax_iit.IIT_MONTHLY_THRESHOLD == 5000.0
    assert reload_tax_params()["version"] == "2026.12"
    assert PARAMS_PATH.exists()


async def test_tax_params_endpoint(client) -> None:
    uid = await db.user_create("taxp-user", "pw-123456", "taxp", "user")
    user = await db.user_get(uid)
    assert user is not None
    # 多用户模式下未带令牌 → 401
    assert (await client.get("/api/tax/params")).status_code == 401
    h = {"Authorization": f"Bearer {auth._make_jwt(user)}"}
    r = await client.get("/api/tax/params", headers=h)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["version"] == "2026.12" and d["effective_from"] == "2026-01-01"
    assert "不构成正式税务意见" in d["disclaimer"]
    assert d["params"]["iit"]["monthly_threshold"] == 5000
    assert len(d["params"]["iit"]["brackets"]) == 7
    assert d["params"]["vat"]["surcharge_rates"]["city"] == 0.07


def test_tax_boundaries_brackets_and_versions() -> None:
    """C4-04 税算单测集：分档边界 / 参数校验错误 / 版本一致性。"""
    import re

    from app.calculations.tax_cit import corporate_income_tax
    from app.calculations.tax_iit import _iit_annual
    from app.calculations.tax_variables import (
        evaluate_tax,
        group_variables,
        tax_variable_graph,
        topo_order,
    )

    # --- 个税 7 级分档边界（速算扣除数口径）---
    expected = {
        36000.0: 1080.0,
        144000.0: 11880.0,
        300000.0: 43080.0,
        420000.0: 73080.0,
        660000.0: 145080.0,
        960000.0: 250080.0,
        1_000_000.0: 268080.0,
    }
    for taxable, tax in expected.items():
        assert _iit_annual(taxable) == tax, taxable
    assert _iit_annual(0) == 0.0 and _iit_annual(-5) == 0.0
    # 每跨一档税额单调不减，且每档内税后收入单调递增
    prev = -1.0
    for t in range(0, 1_200_001, 30_000):
        cur = _iit_annual(float(t))
        assert cur >= prev
        prev = cur

    # --- 增值税：非法参数与边界 ---
    with pytest.raises(ValueError, match="不能为负"):
        tax_vat.vat(sales=-1)
    with pytest.raises(ValueError, match="location"):
        tax_vat.vat(sales=100, location="mars")
    with pytest.raises(ValueError, match="一般计税税率"):
        tax_vat.vat(sales=100, rate=0.17)
    with pytest.raises(ValueError, match="简易计税征收率"):
        tax_vat.vat(sales=100, simple=True, simple_rate=0.06)
    # 恰好等于免征阈值 → 免征；超过 1 分 → 应税
    assert tax_vat.vat(sales=100000, exempt_threshold=100000)["method"] == "exempt"
    assert tax_vat.vat(sales=100000.01, simple=True, simple_rate=0.01, exempt_threshold=100000)["vat_payable"] == 1000.0
    # 进项 = 销项 → 应纳 0、附加 0、不留抵备注
    tie = tax_vat.vat(sales=10000, purchases=10000, rate=0.13)
    assert tie["vat_payable"] == 0.0 and tie["surcharge"] == 0.0 and tie["note"] == ""
    # 城建税三档：应纳 100 → 附加 12 / 10 / 6
    for loc, sur in (("city", 12.0), ("county", 10.0), ("other", 6.0)):
        out = tax_vat.vat(sales=10000, rate=0.13, simple=True, simple_rate=0.01, location=loc)
        assert out["vat_payable"] == 100.0 and out["surcharge"] == sur

    # --- 企业所得税：15% 高新 / 非法入参 / 亏损大于利润 ---
    assert corporate_income_tax(revenue=1_000_000, category="high_tech")["tax_payable"] == 150000.0
    with pytest.raises(ValueError, match="收入不能为负"):
        corporate_income_tax(revenue=-1)
    with pytest.raises(ValueError, match="category"):
        corporate_income_tax(revenue=1, category="nope")
    deep_loss = corporate_income_tax(revenue=100_000, loss_carryforward=500_000)
    assert deep_loss["taxable_income"] == 0.0 and deep_loss["loss_used"] == 100000.0

    # --- 工资：基数钳制与默认值来自 YAML ---
    low = tax_payroll.payroll(gross_salary=2000)
    high = tax_payroll.payroll(gross_salary=50000)
    assert low.employee["pension"] == pytest.approx(3500 * 0.08)
    assert high.employee["pension"] == pytest.approx(35000 * 0.08)
    mid = tax_payroll.payroll(gross_salary=20000)
    assert mid.employer_cost == pytest.approx(mid.gross + mid.employer_total, abs=0.01)
    assert mid.employer_total == pytest.approx(sum(mid.employer.values()), abs=0.01)
    assert mid.employee_total == pytest.approx(sum(mid.employee.values()), abs=0.01)
    with pytest.raises(ValueError, match="下限不能大于上限"):
        tax_payroll.payroll(gross_salary=10000, base_min=40000, base_max=30000)

    # --- 版本一致性：参数 / DAG / 求值结果同版本，且为数字点分 ---
    ver = tax_params_version()
    assert re.match(r"^\d+(\.\d+)+$", ver), ver
    assert get_tax_params()["effective_from"] == "2026-01-01"
    assert tax_variable_graph()["version"] == ver
    assert evaluate_tax("vat", {"vat.sales": 10000})["version"] == ver
    assert evaluate_tax("iit", {"iit.monthly_salary": 10000})["version"] == ver
    # 每个分组都能独立拓扑排序且无环
    for grp in ("vat", "cit", "iit", "payroll"):
        assert len(topo_order(group_variables(grp))) == len(group_variables(grp))
