"""The id of a session is the host's: what it declares, how it is made, what a request may bring."""

from __future__ import annotations

import pytest

from cogno_soma.session_ids import REJECT_REASONS, SessionIds

T, OTHER = "tenant-one", "tenant-two"
IDS = SessionIds({"support", "cron", "agent"})
BASE = f"support:{T}:first-operator"


# ── the tenant an id declares ──────────────────────────────────────────────────────────────

@pytest.mark.parametrize("session_id,tenant", [
    (f"{T}:web:widget-1", T), (f"{T}:chat:", T), (f"{T}:", T),
    # A sender picked in the shape of ANOTHER tenant's id stays inside the tenant of the route.
    (f"{T}:web:{OTHER}:chat:someone", T),
    (f"support:{T}:ana", T), (f"cron:{T}:contact-1", T), (f"agent:{T}", T),
    (f"billing:{T}:ana", "billing"),            # not a namespace of this host: a tenant's name
    (":web:x", ""),
])
def test_an_id_with_a_colon_declares_a_tenant(session_id, tenant):
    assert IDS.claimed_tenant(session_id) == tenant


@pytest.mark.parametrize("session_id", ["visitor-a1b2c3d4e5f6a7b8", "cli-1", "s1", "support", ""])
def test_an_id_with_no_colon_declares_none(session_id):
    assert IDS.claimed_tenant(session_id) is None


@pytest.mark.parametrize("bad", [None, 7, ["a:b"], f"{T}:web:x".encode()], ids=repr)
def test_a_value_that_is_no_text_declares_nobodys_tenant(bad):
    assert IDS.claimed_tenant(bad) == ""


# ── the conversation of an actor ───────────────────────────────────────────────────────────

@pytest.mark.parametrize("client,expected", [
    (None, BASE), ("", BASE),
    ("panel-k3x9p2qa", f"{BASE}:panel-k3x9p2qa"), ("a" * 32, f"{BASE}:{'a' * 32}"),
    (BASE, BASE), (f"{BASE}:panel-x", f"{BASE}:panel-x"),
])
def test_a_request_may_bring_a_suffix_or_the_id_it_was_given(client, expected):
    assert IDS.for_actor("support", T, "first-operator", client) == (expected, None)


@pytest.mark.parametrize("client,reason", [
    (f"{OTHER}:chat:someone", "foreign_tenant"),
    (f"support:{OTHER}:first-operator", "foreign_tenant"),
    (f"cron:{OTHER}:contact-1", "foreign_tenant"),
    (f"support:{T}:second-operator", "shape"),              # another operator of the tenant
    (f"support:{T}:second-operator:panel-x", "shape"),
    (f"{BASE}-b", "shape"),                                 # a longer name, not a suffix
    (f"{T}:chat:someone", "shape"),                         # a contact of the SAME tenant
    ("a" * 33, "shape"), ("panel x", "shape"), ("panel/x", "shape"), ("açúcar", "shape"),
    ("panel-x\n", "shape"), (f"{BASE}:{'a' * 33}", "shape"), (f"{BASE}:a:b", "shape"),
    (f"{BASE}:", "shape"), (7, "shape"), ([BASE], "shape"),
], ids=repr)
def test_anything_else_gives_the_base_and_a_reason(client, reason):
    assert reason in REJECT_REASONS
    assert IDS.for_actor("support", T, "first-operator", client) == (BASE, reason)


def test_the_suffix_of_one_actor_is_never_the_name_of_another():
    """``op`` with the suffix ``x`` and an actor called ``op:x`` would be the same key."""
    assert IDS.for_actor("support", T, "op", "x")[0] != IDS.for_actor("support", T, "op:x")[0]
    assert IDS.actor_segment("op:x") == "op_x" and IDS.actor_segment("an operator\t") == "an_operator_"


def test_an_actor_with_no_name_has_the_default_segment():
    assert IDS.actor_segment("") == IDS.actor_segment(None) == "admin"
    assert SessionIds((), default_actor="someone").actor_segment(None) == "someone"


def test_every_id_made_here_declares_the_tenant_it_was_made_for():
    """Whatever the request brought, the turn that follows is never refused its own id."""
    for client in (None, "panel-x", BASE, f"{OTHER}:web:x", f"support:{OTHER}:y", "a" * 40, 3):
        for namespace in IDS.namespaces:
            made, _ = IDS.for_actor(namespace, T, "first-operator", client)
            assert IDS.claimed_tenant(made) == T
    for namespace in IDS.namespaces:
        made = IDS.for_identity(namespace, T, "contact-1")
        assert made == f"{namespace}:{T}:contact-1" and IDS.claimed_tenant(made) == T


@pytest.mark.parametrize("tenant", ["", "a:b", ":", f"{T}:", "support", "cron", None, 7], ids=repr)
def test_a_tenant_that_would_make_an_ambiguous_id_makes_none(tenant):
    """Tenant ``a:b`` with actor ``c`` and tenant ``a`` with actor ``b`` and suffix ``c`` would be
    the same key, and the reader would give both to ``a``."""
    for namespace in IDS.namespaces:
        for client in (None, "c", BASE):
            with pytest.raises(ValueError, match="a tenant id is"):
                IDS.for_actor(namespace, tenant, "c", client)
        with pytest.raises(ValueError, match="a tenant id is"):
            IDS.for_identity(namespace, tenant, "contact-1")


def test_a_refused_tenant_is_not_quoted():
    """What came by mistake may be a whole session id, which carries a contact's address."""
    with pytest.raises(ValueError) as error:
        IDS.for_identity("cron", f"{T}:chat:someone", "contact-1")
    assert "someone" not in str(error.value) and T not in str(error.value)


def test_a_tenant_that_only_looks_like_a_namespace_is_a_tenant():
    for tenant in ("Support", "support-1", "a b", "7"):
        assert IDS.claimed_tenant(IDS.for_actor("support", tenant, "c")[0]) == tenant
        assert IDS.claimed_tenant(IDS.for_identity("cron", tenant, "c")) == tenant


def test_two_namespaces_never_share_a_conversation():
    assert (IDS.for_actor("support", T, "ana")[0] != IDS.for_actor("agent", T, "ana")[0]
            == IDS.for_identity("agent", T, "ana"))


# ── an anonymous visitor ───────────────────────────────────────────────────────────────────

def test_an_issued_id_has_the_shape_declares_no_tenant_and_does_not_repeat():
    ids = {IDS.issue() for _ in range(2000)}
    assert len(ids) == 2000
    assert all(IDS.has_issued_shape(i) and IDS.claimed_tenant(i) is None for i in ids)


@pytest.mark.parametrize("bad", [
    "visitor-0123456789ABCDEF", "visitor-0123456789abcde", "visitor-0123456789abcdef0",
    " visitor-0123456789abcdef", "visitor-0123456789abcdef\n", "visitor-0123456789abcdeg",
    "Visitor-0123456789abcdef", f"{T}:visitor-0123456789abcdef", "0123456789abcdef", "", None, 16,
], ids=repr)
def test_the_issued_shape_is_exact(bad):
    assert not IDS.has_issued_shape(bad)


def test_the_prefix_is_read_as_text_not_as_a_pattern():
    ids = SessionIds((), issued_prefix="v.+")
    assert ids.has_issued_shape("v.+0123456789abcdef")
    assert not ids.has_issued_shape("vxx0123456789abcdef")


@pytest.mark.parametrize("client,reason", [
    (f"{OTHER}:chat:1", "foreign_tenant"), (f"support:{OTHER}:x", "foreign_tenant"),
    ("visitor-0123456789abcdef", "not_issued"), ("anything", "shape"), (f"{T}:web:x", "shape"),
    (None, "shape"), (5, "shape")])
def test_why_a_value_was_not_resumed(client, reason):
    assert IDS.reject_reason(client, T) == reason


# ── the declaration ────────────────────────────────────────────────────────────────────────

def test_a_namespace_nobody_declared_makes_no_id():
    """Its ids would be read back as those of a tenant called ``billing``."""
    with pytest.raises(ValueError, match="billing"):
        IDS.for_actor("billing", T, "ana")
    with pytest.raises(ValueError, match="billing"):
        IDS.for_identity("billing", T, "ana")


@pytest.mark.parametrize("args", [
    {"namespaces": {"a:b"}}, {"namespaces": {""}}, {"namespaces": "support"},
    {"namespaces": (), "issued_prefix": ""}, {"namespaces": (), "issued_prefix": "v:"}], ids=repr)
def test_a_declaration_that_would_move_the_tenant_is_refused(args):
    with pytest.raises(ValueError):
        SessionIds(**args)


def test_the_namespaces_are_required_and_kept_as_a_set():
    with pytest.raises(TypeError):
        SessionIds()
    names = ["support", "cron"]
    ids = SessionIds(names)
    names.append("late")
    assert ids.namespaces == {"support", "cron"}
    assert ids == SessionIds({"cron", "support"}) and hash(ids) == hash(SessionIds(("cron", "support")))
