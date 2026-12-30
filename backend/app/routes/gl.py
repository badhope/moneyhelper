"""复式总账 API（切片 4）：科目、期间、凭证、过账、反冲、试算表。

权限：
- 读：当前租户的任意有效成员；
- 写：当前租户的 owner/admin/accountant；
- 本机/共享口令模式放行；不接现有单式流水。
"""

from __future__ import annotations

from typing import Any

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import JSONResponse

from .. import auth, authz, authz_guard, db
from ..db.tenant import current_tenant_id, current_user_id
from ._responses import bad as _bad

router = APIRouter()




async def _require_role(
    user: dict[str, Any] | None,
    permission_id: str,
) -> int:
    """总账权限闸：按权限点字典校验，并旁路记录一次影子判定。

    允许的角色集合由字典派生（`authz.roles_with`），不在这里手写角色列表。
    """
    tenant_id = current_tenant_id()
    from ..db.org import org_role

    uid = int((user or {}).get("id") or 0)
    if user is None or uid == 0:
        # 本机无账号模式 / 共享口令：实例所有者
        await authz_guard.record(
            tenant_id=tenant_id,
            user=user,
            role=authz_guard.LOCAL_ROLE,
            permission_id=permission_id,
            allowed=True,
            reason="本机/共享口令",
        )
        return tenant_id
    role = await org_role(tenant_id, uid)
    if role is None:
        await authz_guard.record(
            tenant_id=tenant_id,
            user=user,
            role=None,
            permission_id=permission_id,
            allowed=False,
            reason="非该租户成员",
        )
        raise HTTPException(status_code=403, detail="无权访问该租户")
    dict_allows = authz.allows(role, permission_id)
    # 拦截模式（MONEYHELPER_AUTHZ_ENFORCE=1）下由 Casbin 再判一次；
    # 开关关闭时原样返回 dict_allows，行为不变。
    allowed = await authz_guard.enforce(
        tenant_id=tenant_id,
        user=user,
        role=role,
        permission_id=permission_id,
        allowed_by_code=dict_allows,
    )
    if not allowed:
        reason = (
            f"角色 {role} 无 {permission_id}"
            if not dict_allows
            else f"Casbin 拒绝 {permission_id}（拦截模式）"
        )
        await authz_guard.record(
            tenant_id=tenant_id,
            user=user,
            role=role,
            permission_id=permission_id,
            allowed=False,
            reason=reason,
        )
        raise HTTPException(status_code=403, detail="需要该租户的财务写权限")
    await authz_guard.record(
        tenant_id=tenant_id,
        user=user,
        role=role,
        permission_id=permission_id,
        allowed=True,
        reason=f"角色 {role}",
    )
    return tenant_id


async def gl_read_scope(
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await _require_role(user, "gl:read")


async def gl_write_scope(
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    return await _require_role(user, "gl:write")


async def gl_post_scope(
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    """过账与反冲：与维护草稿分开计权限点（职责分离）。"""
    return await _require_role(user, "gl:post")


async def gl_close_scope(
    user: dict[str, Any] | None = Depends(auth.get_current_user),
) -> int:
    """关账：独立权限点。"""
    return await _require_role(user, "gl:close")


@router.get("/api/gl/accounts")
async def list_accounts(scope: int = Depends(gl_read_scope)) -> Any:
    return {"accounts": await db.gl_list_accounts(scope)}


@router.post("/api/gl/accounts")
async def create_account(
    payload: dict[str, Any],
    scope: int = Depends(gl_write_scope),
) -> Any:
    try:
        account = await db.gl_create_account(
            scope,
            str((payload or {}).get("code") or ""),
            str((payload or {}).get("name") or ""),
            str((payload or {}).get("type") or ""),
            (payload or {}).get("parent_id"),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "account": account}


@router.post("/api/gl/bootstrap")
async def bootstrap_chart(
    payload: dict[str, Any] | None = None,
    scope: int = Depends(gl_write_scope),
) -> Any:
    """一键建账：铺默认科目表 + 打开参考日期所在期间（幂等，只补缺）。"""
    try:
        result = await db.gl_bootstrap(scope, str((payload or {}).get("ref_date") or "") or None)
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, **result}


@router.get("/api/gl/periods")
async def list_periods(scope: int = Depends(gl_read_scope)) -> Any:
    return {"periods": await db.gl_list_periods(scope)}


@router.post("/api/gl/periods")
async def create_period(
    payload: dict[str, Any],
    scope: int = Depends(gl_write_scope),
) -> Any:
    try:
        period = await db.gl_create_period(
            scope,
            int((payload or {}).get("year") or 0),
            int((payload or {}).get("month") or 0),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "period": period}


@router.post("/api/gl/periods/{period_id}/close")
async def close_period(
    period_id: int,
    scope: int = Depends(gl_close_scope),
) -> Any:
    try:
        period = await db.gl_close_period(scope, period_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "period": period}


@router.get("/api/gl/entries")
async def list_entries(
    period_id: int | None = None,
    limit: int = 200,
    status: str | None = None,
    q: str | None = None,
    scope: int = Depends(gl_read_scope),
) -> Any:
    """凭证列表：可按期间 / 状态（draft|posted）/ 关键词（凭证号或摘要，% 和 _ 按字面匹配）筛选。"""
    return {"entries": await db.gl_list_entries(scope, period_id, limit, status, q)}


@router.post("/api/gl/entries")
async def create_entry(
    payload: dict[str, Any],
    scope: int = Depends(gl_write_scope),
) -> Any:
    try:
        entry = await db.gl_create_entry(
            scope,
            str((payload or {}).get("entry_date") or ""),
            str((payload or {}).get("description") or ""),
            (payload or {}).get("lines"),
            current_user_id(),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "entry": entry}


@router.get("/api/gl/entries/{entry_id}")
async def get_entry(entry_id: int, scope: int = Depends(gl_read_scope)) -> Any:
    entry = await db.gl_get_entry(scope, entry_id)
    if entry is None:
        return _bad("凭证不存在", 404)
    return entry


@router.delete("/api/gl/entries/{entry_id}")
async def delete_draft_entry(
    entry_id: int, scope: int = Depends(gl_write_scope)
) -> Any:
    try:
        await db.gl_delete_draft_entry(scope, entry_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True}


@router.post("/api/gl/entries/{entry_id}/post")
async def post_entry(entry_id: int, scope: int = Depends(gl_post_scope)) -> Any:
    try:
        entry = await db.gl_post_entry(scope, entry_id)
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, "entry": entry}


@router.post("/api/gl/entries/{entry_id}/reverse")
async def reverse_entry(
    entry_id: int,
    payload: dict[str, Any] | None = None,
    scope: int = Depends(gl_post_scope),
) -> Any:
    try:
        entry = await db.gl_reverse_entry(
            scope,
            entry_id,
            (payload or {}).get("entry_date"),
            (payload or {}).get("description"),
            current_user_id(),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "entry": entry}


@router.get("/api/gl/trial-balance")
async def trial_balance(
    period_id: int,
    scope: int = Depends(gl_read_scope),
) -> Any:
    try:
        return await db.gl_trial_balance(scope, period_id)
    except ValueError as exc:
        return _bad(str(exc))


@router.get("/api/gl/query/presets")
async def gl_query_presets(scope: int = Depends(gl_read_scope)) -> Any:
    """预设对照报表 SQL（试算平衡 / 月度发生额 / 凭证借贷不平清单）。"""
    return {"presets": db.GL_QUERY_PRESETS}


@router.post("/api/gl/query")
async def gl_sql_query(
    payload: dict[str, Any],
    scope: int = Depends(gl_read_scope),
) -> Any:
    """只读 SQL 查询总账（内存 SQLite：accounts/periods/entries/entry_lines）。

    body: {sql, limit?}；只允许单条 SELECT / WITH；写操作/系统表/危险函数被 authorizer 拒绝；
    返回 {ok, columns, rows, row_count, truncated, elapsed_ms}。
    """
    p = payload or {}
    try:
        out = await db.gl_query(scope, p.get("sql"), p.get("limit", 200))
    except ValueError as exc:
        return _bad(str(exc))
    return {"ok": True, **out}


@router.get("/api/gl/beancount/export")
async def export_beancount(scope: int = Depends(gl_read_scope)) -> Any:
    """导出总账为 `.beancount` 文本（open + 已过账 transaction；借正贷负，CNY）。"""
    return await db.gl_export_beancount(scope)


@router.post("/api/gl/beancount/import")
async def import_beancount(
    payload: dict[str, Any],
    scope: int = Depends(gl_write_scope),
) -> Any:
    """解析 `.beancount`（严格子集）→ 校验借贷平衡/科目/期间 → 生成凭证草稿（不直接过账）。

    body: {content: "...", dry_run?: true(默认)}；格式错误返回 400 + errors 明细。
    """
    p = payload or {}
    content = str(p.get("content") or "")
    if not content.strip():
        return _bad("content 必填：粘贴 .beancount 文本")
    dry_run = p.get("dry_run", True)
    if not isinstance(dry_run, bool):
        dry_run = str(dry_run).strip().lower() not in ("0", "false", "no", "off")
    out = await db.gl_import_beancount(
        scope, content, dry_run=dry_run, created_by=current_user_id()
    )
    if not out.get("ok"):
        payload_out = {**out, "error": out.get("error") or "；".join(out.get("errors") or [])[:300]}
        return JSONResponse(payload_out, status_code=400)
    return out


@router.post("/api/gl/assertions")
async def create_balance_assertion(
    payload: dict[str, Any],
    scope: int = Depends(gl_write_scope),
) -> Any:
    """建余额断言：{account_id, as_of_date, amount(有符号，借正贷负), tolerance?, note?}。"""
    p = payload or {}
    try:
        item = await db.gl_create_assertion(
            scope,
            int(p.get("account_id") or 0),
            str(p.get("as_of_date") or ""),
            p.get("amount"),
            p.get("tolerance"),
            str(p.get("note") or ""),
        )
    except (TypeError, ValueError) as exc:
        return _bad(str(exc))
    return {"ok": True, "assertion": item}


@router.get("/api/gl/assertions")
async def list_balance_assertions(
    only_failed: bool = False,
    scope: int = Depends(gl_read_scope),
) -> Any:
    """余额断言差异报告：每条带 期望/实际/差额/容差/是否通过 + 汇总。"""
    return await db.gl_list_assertions(scope, only_failed=only_failed)


@router.delete("/api/gl/assertions/{assertion_id}")
async def delete_balance_assertion(
    assertion_id: int,
    scope: int = Depends(gl_write_scope),
) -> Any:
    return await db.gl_delete_assertion(scope, assertion_id)


@router.get("/api/gl/integrity")
async def gl_integrity(scope: int = Depends(gl_read_scope)) -> Any:
    """全量凭证平衡校验：列出借贷不平的已过账凭证（对标 Beancount bean-check）。"""
    return await db.gl_integrity_check(scope)
