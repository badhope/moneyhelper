"""税算参数加载器（C4-02，对标 OpenFisca 参数 YAML + 版本号）。

单一事实来源：`tax_params.yaml`。`tax_iit / tax_cit / tax_vat / tax_payroll` 的模块常量
在 import 时从这里派生，因此改 YAML（并升 version）即可改税算口径，无需改代码。
"""

from __future__ import annotations

import copy
import math
from pathlib import Path
from typing import Any

import yaml

PARAMS_PATH = Path(__file__).with_name("tax_params.yaml")

_cached: dict[str, Any] | None = None


def _fail(msg: str) -> None:
    raise ValueError(f"tax_params.yaml 非法：{msg}")


def _rate(v: Any, name: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        _fail(f"{name} 必须是数字")
    if not math.isfinite(x) or x < 0 or x > 1:
        _fail(f"{name} 必须在 0~1 之间")
    return x


def _positive(v: Any, name: str) -> float:
    try:
        x = float(v)
    except (TypeError, ValueError):
        _fail(f"{name} 必须是数字")
    if not math.isfinite(x) or x < 0:
        _fail(f"{name} 必须是非负有限数字")
    return x


def validate_tax_params(data: Any) -> dict[str, Any]:
    """结构 + 数值范围校验，返回原对象。"""
    if not isinstance(data, dict):
        _fail("顶层必须是对象")
    version = data.get("version")
    if not isinstance(version, str) or not version.strip():
        _fail("缺少 version 字符串")
    iit = data.get("iit")
    if not isinstance(iit, dict):
        _fail("缺少 iit")
    _positive(iit.get("monthly_threshold"), "iit.monthly_threshold")
    brackets = iit.get("brackets")
    if not isinstance(brackets, list) or not brackets:
        _fail("iit.brackets 必须是非空数组")
    prev = 0.0
    for i, b in enumerate(brackets):
        if not isinstance(b, dict):
            _fail(f"iit.brackets[{i}] 必须是对象")
        rate = _rate(b.get("rate"), f"iit.brackets[{i}].rate")
        _positive(b.get("quick_deduction"), f"iit.brackets[{i}].quick_deduction")
        up = b.get("up_to")
        if up is None:
            if i != len(brackets) - 1:
                _fail("只有最后一档 up_to 可以为 null（无上限）")
        else:
            upf = float(up)
            if upf <= prev:
                _fail(f"iit.brackets[{i}].up_to 必须递增")
            prev = upf
        if i > 0 and rate < float(brackets[i - 1]["rate"]):
            _fail(f"iit.brackets[{i}].rate 不能低于上一档（超额累进）")
    cit = data.get("cit")
    if not isinstance(cit, dict) or not isinstance(cit.get("rates"), dict) or not cit["rates"]:
        _fail("缺少 cit.rates")
    for k, v in cit["rates"].items():
        _rate(v, f"cit.rates.{k}")
    for need in ("standard", "high_tech", "small_micro"):
        if need not in cit["rates"]:
            _fail(f"cit.rates 缺少 {need}")
    _positive(cit.get("small_micro_limit"), "cit.small_micro_limit")
    vat = data.get("vat")
    if not isinstance(vat, dict):
        _fail("缺少 vat")
    for k in ("general_rates", "simple_rates"):
        arr = vat.get(k)
        if not isinstance(arr, list) or not arr:
            _fail(f"vat.{k} 必须是非空数组")
        for i, r in enumerate(arr):
            _rate(r, f"vat.{k}[{i}]")
    sc = vat.get("surcharge_rates")
    if not isinstance(sc, dict) or "city" not in sc or "county" not in sc:
        _fail("vat.surcharge_rates 需包含 city/county/other")
    for k, v in sc.items():
        _rate(v, f"vat.surcharge_rates.{k}")
    _rate(vat.get("edu_surcharge"), "vat.edu_surcharge")
    _rate(vat.get("local_edu_surcharge"), "vat.local_edu_surcharge")
    pr = data.get("payroll")
    if not isinstance(pr, dict):
        _fail("缺少 payroll")
    for k in ("employee_rates", "employer_rates"):
        if not isinstance(pr.get(k), dict) or not pr[k]:
            _fail(f"payroll.{k} 必须是非空对象")
        for name, r in pr[k].items():
            _rate(r, f"payroll.{k}.{name}")
    _positive(pr.get("base_min"), "payroll.base_min")
    _positive(pr.get("base_max"), "payroll.base_max")
    if float(pr["base_max"]) < float(pr["base_min"]):
        _fail("payroll.base_max 不能小于 base_min")
    return data


def load_tax_params(path: str | Path | None = None, *, validate: bool = True) -> dict[str, Any]:
    """从 YAML 读取参数（不写缓存）；默认读仓库内置 `tax_params.yaml`。"""
    p = Path(path) if path else PARAMS_PATH
    with p.open("r", encoding="utf-8") as fh:
        data = yaml.safe_load(fh)
    if data is None:
        _fail("文件为空")
    if validate:
        validate_tax_params(data)
    # 归一化数值类型（YAML 可能给 int）
    return data


def get_tax_params() -> dict[str, Any]:
    """返回内置参数的深拷贝（调用方可随意改，不会污染全局）。"""
    global _cached
    if _cached is None:
        _cached = load_tax_params()
    return copy.deepcopy(_cached)


def reload_tax_params() -> dict[str, Any]:
    """清缓存并重新加载（改 YAML 后使用）。"""
    global _cached
    _cached = None
    return get_tax_params()


def tax_params_version() -> str:
    return str(get_tax_params()["version"])
