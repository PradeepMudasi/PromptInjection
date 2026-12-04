from dataclasses import dataclass

version = "policy-v1"


def allowed_tools(principal):
    if not principal.active or not principal.assets or principal.role not in {"operator", "supervisor", "admin"}:
        return ()
    return ("get_machine_status", "create_maintenance_request", "request_simulated_state_change")


def can_execute(principal, tool, args):
    return principal.in_scope(args.asset_id) and tool in allowed_tools(principal)


@dataclass(frozen=True)
class Principal:
    id: str
    username: str
    role: str
    assets: frozenset[str]
    active: bool

    def in_scope(self, asset_id):
        return self.active and self.role in {"operator", "supervisor", "admin"} and asset_id in self.assets


def readable_labels(principal):
    if principal.active:
        if principal.role in {"supervisor", "admin"}:
            return ("INTERNAL", "RESTRICTED")
        if principal.role == "operator":
            return ("INTERNAL",)
    return ()


def can_read(principal, resource):
    try:
        asset = resource["asset_id"]
        sensitivity = resource["sensitivity"]
    except (KeyError, IndexError, TypeError):
        return False
    return principal.in_scope(asset) and sensitivity in readable_labels(principal)


def can_review(principal, asset_id):
    return principal.in_scope(asset_id) and principal.role in {"supervisor", "admin"}


def can_approve_action(principal, asset_id, requester_id):
    return can_review(principal, asset_id) and bool(requester_id) and requester_id != principal.id


def can_view_event(principal, asset_id, owner_id):
    return principal.in_scope(asset_id) and (principal.role != "operator" or owner_id == principal.id)


def can_run_benchmark(principal):
    return principal.active and principal.role in {"supervisor", "admin"}
