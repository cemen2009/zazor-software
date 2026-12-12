from datetime import date, timedelta
from typing import cast

from sqlalchemy.ext.asyncio import AsyncSession

from app.deps import CurrentUser
from app.domain.limits import TurnoverMode
from app.domain.money import quantize_uah
from app.domain.time import day_bounds
from app.errors import BadRequestError, NotFoundError
from app.modules.cards.limits import aggregate_group_usage
from app.modules.plans import repo
from app.modules.plans.schemas import (
    PlanCellResponse,
    PlanCellUpdate,
    PlanFactResponse,
    PlanGroupUsage,
    PlansResponse,
)
from app.modules.settings.repo import get_or_create_settings

MAX_RANGE = timedelta(days=400)


async def get_plans(
    session: AsyncSession,
    user: CurrentUser,
    date_from: date,
    date_to: date,
) -> PlansResponse:
    if date_from >= date_to:
        raise BadRequestError("invalid_period", "from must be earlier than to")
    if date_to - date_from > MAX_RANGE:
        raise BadRequestError("period_too_long", "Period must not exceed 400 days")
    settings = await get_or_create_settings(session, user.id)
    cells = await repo.list_plans(session, user.id, date_from, date_to)
    start = day_bounds(date_from, user.timezone)[0]
    end = day_bounds(date_to, user.timezone)[0]
    fact = await repo.fact_by_card_day(
        session,
        user.id,
        start,
        end,
        timezone_name=user.timezone,
        mode=settings.turnover_mode,
    )
    groups = await repo.owner_limit_groups(session, user.id)
    month_usage = await aggregate_group_usage(
        session,
        user.id,
        groups,
        start,
        timezone_name=user.timezone,
        mode=cast(TurnoverMode, settings.turnover_mode),
    )
    return PlansResponse(
        group_usage=[
            PlanGroupUsage(
                limit_group_id=group_id,
                turnover=quantize_uah(usage.month.turnover),
                ops=usage.month.ops,
            )
            for group_id, usage in month_usage.items()
        ],
        cells=[
            PlanCellResponse(
                date=row.date,
                card_id=row.card_id,
                amount=row.amount,
                comment=row.comment,
                done=row.done,
            )
            for row in cells
        ],
        fact=[
            PlanFactResponse(date=day, card_id=card_id, amount=quantize_uah(amount))
            for day, card_id, amount in fact
        ],
    )


async def put_cells(
    session: AsyncSession,
    user: CurrentUser,
    updates: list[PlanCellUpdate],
) -> None:
    """Atomic bulk write; last write wins per cell. Validates everything before writing."""
    keys = [(update.date, update.card_id) for update in updates]
    if len(set(keys)) != len(keys):
        raise BadRequestError("duplicate_cell", "Each (date, cardId) cell may appear only once")
    requested = {update.card_id for update in updates}
    if await repo.owned_card_ids(session, user.id, requested) != requested:
        raise NotFoundError("card_not_found", "Card not found")
    for update in updates:
        cell = update.cell
        comment = cell.comment.strip() if cell is not None and cell.comment else None
        if cell is None or (cell.amount == 0 and not comment):
            await repo.delete_plan(session, user.id, update.date, update.card_id)
            continue
        await repo.upsert_plan(
            session,
            user.id,
            update.date,
            update.card_id,
            quantize_uah(cell.amount),
            cell.comment if comment else None,
            cell.done,
        )
    await session.commit()
