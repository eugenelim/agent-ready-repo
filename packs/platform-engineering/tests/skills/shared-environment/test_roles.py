"""Role-binding rows for subagents the owner session starts, on synthetic records only."""

from __future__ import annotations

import unittest

from test_owner_tools import e


def record(*bindings) -> bytes:
    """Header plus one role-binding row per (role, binding[, epoch])."""
    rows = [
        {
            "format": 1,
            "row": 0,
            "environment": "synthetic",
            "archive_sha256": "none",
            "utc": "2000-01-01T00:00:00Z",
        }
    ]
    for n, (role, binding, *epoch) in enumerate(bindings, 1):
        row = {
            "format": 1,
            "row": n,
            "utc": "2000-01-01T00:00:00Z",
            "question_id": f"Q{n}",
            "question": "Bind?",
            "answer": "yes",
            "scope": "role-binding",
            "role": role,
            "binding": binding,
        }
        if epoch:
            row["epoch"] = epoch[0]
        rows.append(row)
    return b"".join(e.canonical(row) + b"\n" for row in rows)


OWNER = ("owner", "owner-session", 1)


class SubagentBindingTests(unittest.TestCase):
    def ok(self, *bindings) -> bool:
        return e.verify_decisions_bytes(record(*bindings)).ok

    def test_a_subagent_binding_names_its_owner_role_and_number(self) -> None:
        self.assertTrue(
            self.ok(
                OWNER,
                ("reviewer", "owner-session#reviewer-1"),
                ("observer", "owner-session#observer-1"),
                ("reviewer", "owner-session#reviewer-2"),
            )
        )

    def test_refused_labels(self) -> None:
        for bad in (
            ("reviewer", "other-session#reviewer-1"),  # not an owner binding
            ("reviewer", "owner-session#observer-1"),  # role does not match
            ("reviewer", "owner-session#reviewer-0"),  # n starts at 1
            ("reviewer", "owner-session#reviewer-"),
            ("reviewer", "owner-session#reviewer-1x"),
            ("reviewer", "owner-session#reviewer-12345678901"),
            ("reviewer", "#reviewer-1"),
            ("reviewer", "owner-session#reviewer-1#reviewer-1"),
        ):
            self.assertFalse(self.ok(OWNER, bad), bad)

    def test_a_label_is_used_once_and_only_after_its_owner_row(self) -> None:
        self.assertFalse(
            self.ok(
                OWNER,
                ("reviewer", "owner-session#reviewer-1"),
                ("reviewer", "owner-session#reviewer-1"),
            )
        )
        self.assertFalse(self.ok(("reviewer", "owner-session#reviewer-1"), OWNER))

    def test_a_label_must_name_the_current_owner(self) -> None:
        second = ("owner", "new-owner", 2)
        self.assertTrue(
            self.ok(
                OWNER,
                ("reviewer", "owner-session#reviewer-1"),
                second,
                ("reviewer", "new-owner#reviewer-2"),
            )
        )
        self.assertFalse(
            self.ok(OWNER, second, ("reviewer", "owner-session#reviewer-1"))
        )  # the replaced owner

    def test_one_session_holds_one_role(self) -> None:
        self.assertFalse(self.ok(OWNER, ("reviewer", "owner-session")))
        self.assertFalse(self.ok(("reviewer", "owner-session"), OWNER))
        self.assertFalse(self.ok(OWNER, ("reviewer", "a#b")))  # '#' is reserved for labels
        self.assertTrue(
            self.ok(OWNER, ("reviewer", "owner-session\uff03reviewer-1"))
        )  # a full-width sign is a plain name

    def test_the_last_owner_row_is_current_and_a_bad_owner_row_does_not_wedge_the_record(
        self,
    ) -> None:
        # An unclaimed or mistyped owner row can be followed by a correcting one: the record never refuses it.
        self.assertTrue(self.ok(("owner", "a", 1), ("owner", "b", 3), ("owner", "b", 2)))
        self.assertTrue(self.ok(("owner", "a", 1), ("owner", "b", 2), ("owner", "c", 2)))
        self.assertTrue(
            self.ok(
                ("owner", "a", 1),
                ("owner", "b", 3),
                ("owner", "b", 2),
                ("reviewer", "b#reviewer-1"),
            )
        )
        self.assertFalse(
            self.ok(
                ("owner", "a", 1),
                ("owner", "b", 3),
                ("owner", "b", 2),
                ("reviewer", "a#reviewer-1"),
            )
        )

    def test_one_name_is_one_role(self) -> None:
        self.assertFalse(self.ok(OWNER, ("observer", "x"), ("reviewer", "x")))
        self.assertTrue(self.ok(OWNER, ("reviewer", "x"), ("reviewer", "x")))

    def test_an_owner_binding_has_no_hash(self) -> None:
        self.assertFalse(self.ok(("owner", "owner#session", 1)))

    def test_a_plain_host_binding_still_works(self) -> None:
        self.assertTrue(
            self.ok(
                OWNER,
                ("reviewer", "fresh reviewer session"),
                ("reviewer", "fresh reviewer session"),
            )
        )
