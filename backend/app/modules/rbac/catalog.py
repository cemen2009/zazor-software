from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.rbac.models import Permission, Role, RolePermission

USER_PERMISSIONS = (
    "cards:read",
    "cards:write",
    "deals:read",
    "deals:write",
    "warmup:read",
    "warmup:write",
    "plans:read",
    "plans:write",
    "settings:read",
    "settings:write",
    "stats:read",
    "data:export",
    "data:import",
)
ADMIN_PERMISSIONS = (
    "admin:users:read",
    "admin:users:write",
    "admin:metrics:read",
    "admin:audit:read",
    "admin:data:read_any",
)
ROLE_PERMISSIONS = {
    "user": USER_PERMISSIONS,
    "superadmin": USER_PERMISSIONS + ADMIN_PERMISSIONS,
}

# TODO(auth): role management API (assign/revoke roles) intentionally not exposed in v1


async def seed_rbac(session: AsyncSession) -> None:
    roles = {
        role.name: role
        for role in (
            await session.scalars(select(Role).where(Role.name.in_(ROLE_PERMISSIONS)))
        ).all()
    }
    for role_name in ROLE_PERMISSIONS:
        if role_name not in roles:
            role = Role(name=role_name)
            session.add(role)
            roles[role_name] = role
    await session.flush()

    permission_codes = {
        permission_code
        for permission_codes_for_role in ROLE_PERMISSIONS.values()
        for permission_code in permission_codes_for_role
    }
    permissions = {
        permission.code: permission
        for permission in (
            await session.scalars(select(Permission).where(Permission.code.in_(permission_codes)))
        ).all()
    }
    for permission_code in permission_codes:
        if permission_code not in permissions:
            permission = Permission(code=permission_code)
            session.add(permission)
            permissions[permission_code] = permission
    await session.flush()

    role_ids = [roles[name].id for name in ROLE_PERMISSIONS]
    existing_assignments = {
        (role_id, permission_id)
        for role_id, permission_id in (
            await session.execute(
                select(RolePermission.role_id, RolePermission.permission_id).where(
                    RolePermission.role_id.in_(role_ids)
                )
            )
        ).all()
    }
    for role_name, permission_codes_for_role in ROLE_PERMISSIONS.items():
        role = roles[role_name]
        for permission_code in permission_codes_for_role:
            assignment = (role.id, permissions[permission_code].id)
            if assignment not in existing_assignments:
                session.add(RolePermission(role_id=assignment[0], permission_id=assignment[1]))
    await session.flush()
