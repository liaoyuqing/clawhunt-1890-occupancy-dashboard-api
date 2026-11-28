"""权限依赖。

正式环境由平台 SSO 下发 actor；本仓库用一个可替换的依赖桩：
请求头 X-Dash-Role 必填，且必须出现在 DASH_ALLOWED_ROLES（环境变量，
默认 dash_read）里，否则 403。角色只用于「能不能看驾驶舱」，
不参与任何数据范围裁剪——站点范围由 site_id 与 token 的 org 绑定决定。
"""

from __future__ import annotations

import os
from dataclasses import dataclass

from fastapi import Header, HTTPException, Request, status


def allowed_roles() -> set[str]:
    raw = os.environ.get("DASH_ALLOWED_ROLES", "dash_read")
    return {part.strip() for part in raw.split(",") if part.strip()}


@dataclass(frozen=True)
class Actor:
    subject: str
    role: str

    def can(self, permission: str) -> bool:
        return permission in ROLE_PERMISSIONS.get(self.role, frozenset())


ROLE_PERMISSIONS: dict[str, frozenset[str]] = {
    "dash_read": frozenset({"dash:occupancy:read"}),
    "dash_admin": frozenset({"dash:occupancy:read", "dash:catalog:read"}),
}


def require(
    permission: str,
    *,
    actor_id: str | None = Header(default=None, alias="X-Dash-Actor"),
    role: str | None = Header(default=None, alias="X-Dash-Role"),
) -> Actor:
    if not actor_id or not role:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail={"code": "missing_actor", "message": "X-Dash-Actor 与 X-Dash-Role 均为必填"},
        )
    if role not in allowed_roles():
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "role_not_allowed", "message": f"角色 {role} 未在允许列表内"},
        )
    actor = Actor(subject=actor_id, role=role)
    if not actor.can(permission):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail={"code": "permission_denied", "message": f"角色 {role} 缺少权限 {permission}"},
        )
    return actor


def occupancy_reader(
    request: Request,
    actor_id: str | None = Header(default=None, alias="X-Dash-Actor"),
    role: str | None = Header(default=None, alias="X-Dash-Role"),
) -> Actor:
    actor = require("dash:occupancy:read", actor_id=actor_id, role=role)
    request.state.actor = actor
    return actor
