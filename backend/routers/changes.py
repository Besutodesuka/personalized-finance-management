from fastapi import APIRouter

import changes

router = APIRouter(prefix="/api/changes", tags=["changes"])


@router.post("/{change_id}/undo")
def undo_change(change_id: str):
    return changes.undo(change_id)


@router.post("/pending/{pending_id}/apply")
def apply_pending(pending_id: str):
    """The owner said yes to a change of many rows."""
    return changes.apply_pending(pending_id)


@router.post("/pending/{pending_id}/decline")
def decline_pending(pending_id: str):
    """The owner said no, so it is not asked again."""
    return changes.decline_pending(pending_id)
