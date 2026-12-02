from __future__ import annotations

from typing import Any

from roster_engine.models import RiskDoor


class DialecticalArbiter:
    """Resolves proposals and objections according to risk-door reversibility and round limits."""

    @staticmethod
    def arbitrate(
        proposal: str,
        objections: list[str],
        door_type: RiskDoor = RiskDoor.TWO_WAY_DOOR,
        round_num: int = 1,
        max_rounds: int = 1,
    ) -> dict[str, Any]:
        """Arbitrate a proposal against objections and return a structured decision receipt."""
        cleaned_objections = [obj.strip() for obj in objections if obj.strip()]

        if door_type is RiskDoor.ONE_WAY_DOOR:
            return {
                "status": "WAITING_HUMAN",
                "door_type": door_type.value,
                "round_num": round_num,
                "max_rounds": max_rounds,
                "proposal": proposal,
                "objections": cleaned_objections,
                "resolution": (
                    "Action is classified as ONE_WAY_DOOR; human approval is required "
                    "before proceeding."
                ),
            }

        if round_num > max_rounds and cleaned_objections:
            return {
                "status": "WAITING_HUMAN",
                "door_type": door_type.value,
                "round_num": round_num,
                "max_rounds": max_rounds,
                "proposal": proposal,
                "objections": cleaned_objections,
                "resolution": (
                    f"Arbitration exceeded max_rounds ({round_num} > {max_rounds}) with "
                    f"{len(cleaned_objections)} unresolved objection(s); awaiting human decision."
                ),
            }

        if cleaned_objections:
            resolution = (
                f"Auto-resolved {door_type.value} proposal in round {round_num}/{max_rounds} "
                f"after logging {len(cleaned_objections)} reversible objection(s)."
            )
        else:
            resolution = (
                f"Auto-resolved {door_type.value} proposal in round {round_num}/{max_rounds} "
                "with zero objections."
            )

        return {
            "status": "AUTO_RESOLVED",
            "door_type": door_type.value,
            "round_num": round_num,
            "max_rounds": max_rounds,
            "proposal": proposal,
            "objections": cleaned_objections,
            "resolution": resolution,
        }
