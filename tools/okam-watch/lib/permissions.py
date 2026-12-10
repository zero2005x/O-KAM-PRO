#!/usr/bin/env python3
"""Capabilities: what an account is allowed to do.

Why not roles
-------------
The interface had two roles, admin and viewer, and that was already too coarse
in one specific place: `view.faces`. Seeing the event timeline and seeing the
face images in it are different things, and someone who needs to know "a
delivery arrived at 14:05" does not thereby need access to biometric templates.
A role that grants both cannot express that.

So capabilities are stored per account and checked individually. Role names
survive only as presets, which is what they are good for: a starting point for
`user add`, not a thing to check at runtime.

The LAN rule is deliberately NOT a capability
---------------------------------------------
Writes are still refused outright unless the request arrived over the local
network, independently of what the account may do. Making that a capability
would mean one mis-set checkbox lets the internet rewrite the alert rules. Two
layers, checked separately: capability, then origin.

Stored as a sorted list of strings, so the file stays readable and diffable.
An unknown capability in the file is kept, not dropped -- if a name is ever
renamed, silently deleting the old one would quietly reduce someone's access.
"""
from __future__ import annotations

from dataclasses import dataclass

#: Every capability, with the label the interface shows. Order here is the
#: order they appear in the UI, grouped reading-then-acting.
CAPABILITIES: dict[str, str] = {
    "view.events":       "檢視事件時序",
    "view.faces":        "檢視臉部影像（事件縮圖與名單照片）",
    "view.status":       "檢視通道健康與目前規則",
    "view.audit":        "檢視審計紀錄",
    "enroll":            "新增人員到名單",
    "consent.withdraw":  "撤回／恢復同意",
    "consent.edit":      "修改同意紀錄內容",
    "settings.rules":    "修改告警規則",
    "settings.channels": "修改通知通道（含機密）",
    "accounts.manage":   "管理帳號、重設密碼與 MFA",
}

#: What each group of capabilities implies for the interface navigation.
NAV_FOR = {
    "/": "view.events",
    "/gallery": "view.faces",
    "/enroll": "enroll",
    "/channels": "settings.channels",
    "/settings": "settings.rules",
    "/audit": "view.audit",
    "/health": "view.status",
    "/mfa": "view.events",
    # The account page can grant every other capability, so it is
    # gated by accounts.manage and only shown to those who hold it.
    "/users": "accounts.manage",
}

READ_ONLY = ("view.events", "view.faces", "view.status", "view.audit")

#: Presets. Convenience for `user add --role`, expanded to capabilities at
#: creation time and never consulted again.
PRESETS: dict[str, tuple[str, ...]] = {
    # Everything. The only preset that can change settings or manage accounts.
    "admin": tuple(CAPABILITIES),
    # Looks at everything, changes nothing.
    "viewer": READ_ONLY,
    # A viewer who can also add people, for a household member who enrols
    # visitors but should not be able to alter the alert rules.
    "operator": READ_ONLY + ("enroll", "consent.withdraw"),
    # Sees the door log and the rules, but no face images.
    "auditor": ("view.events", "view.status", "view.audit"),
}


class PermissionError_(ValueError):
    """Name it distinctly from the builtin; callers catch this one."""


def normalise(capabilities) -> list[str]:
    """Coerce anything reasonable into a sorted, de-duplicated list.

    Unknown names are kept. Dropping them would mean a rename silently reduces
    someone's access, and the failure would look like a bug in the interface
    rather than a change in their permissions.
    """
    if capabilities is None:
        return []
    if isinstance(capabilities, str):
        capabilities = [c.strip() for c in capabilities.split(",")]
    return sorted({str(c).strip() for c in capabilities if str(c).strip()})


def from_preset(role: str) -> list[str]:
    if role not in PRESETS:
        raise PermissionError_(
            f"unknown role {role!r}; choose from {', '.join(sorted(PRESETS))}")
    return normalise(PRESETS[role])


def describe(capability: str) -> str:
    return CAPABILITIES.get(capability, f"{capability}（未知能力）")


def unknown(capabilities) -> list[str]:
    """Capabilities in a set that this version does not know about."""
    return [c for c in normalise(capabilities) if c not in CAPABILITIES]


@dataclass
class Actor:
    """Who is asking, and what they may do.

    Passed around instead of a bare username so a handler has to have decided
    these at the point where it had the request, rather than re-deriving them
    somewhere further in with less context.
    """

    username: str
    capabilities: frozenset[str]
    remote: bool = False
    must_change_password: bool = False

    def can(self, capability: str) -> bool:
        return capability in self.capabilities

    def can_any(self, *capabilities: str) -> bool:
        return any(c in self.capabilities for c in capabilities)

    def may_write(self, capability: str) -> bool:
        """Both layers: the capability, and a request from the local network."""
        return self.can(capability) and not self.remote

    @property
    def is_admin(self) -> bool:
        """Kept because the label is used in the interface and the audit log.

        Defined as 'can manage accounts' rather than 'has every capability':
        someone with all ten and no accounts.manage is still not the person you
        ask to reset a password.
        """
        return self.can("accounts.manage")

    def visible_nav(self) -> list[str]:
        return [path for path, cap in NAV_FOR.items() if self.can(cap)]
