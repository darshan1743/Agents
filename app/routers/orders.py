from typing import Annotated

import structlog
from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.chaos_state import chaos_manager
from app.db import get_db
from app.models import Order
from app.schemas import OrderCreate, OrderRead, OrderStatusUpdate

logger = structlog.get_logger(__name__)
router = APIRouter(prefix="/api/v1/orders", tags=["orders"])
DbSession = Annotated[Session, Depends(get_db)]


@router.post("", response_model=OrderRead, status_code=status.HTTP_201_CREATED)
def create_order(payload: OrderCreate, db: DbSession) -> Order:
    chaos_manager.apply_request_faults(db)
    chaos_manager.apply_write_path_faults()
    order = Order(
        customer_email=payload.customer_email,
        item_name=payload.item_name,
        quantity=payload.quantity,
        unit_price_cents=payload.unit_price_cents,
        status="pending",
    )
    db.add(order)
    db.commit()
    db.refresh(order)
    logger.info("order_created", order_id=order.id, customer_email=order.customer_email)
    return order


@router.get("", response_model=list[OrderRead])
def list_orders(
    db: DbSession,
    limit: Annotated[int, Query(ge=1, le=200)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[Order]:
    chaos_manager.apply_request_faults(db)
    stmt = select(Order).order_by(Order.id.desc()).limit(limit).offset(offset)
    return list(db.scalars(stmt).all())


@router.get("/{order_id}", response_model=OrderRead)
def get_order(order_id: int, db: DbSession) -> Order:
    chaos_manager.apply_request_faults(db)
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    return order


@router.patch("/{order_id}/status", response_model=OrderRead)
def update_order_status(
    order_id: int,
    payload: OrderStatusUpdate,
    db: DbSession,
) -> Order:
    chaos_manager.apply_request_faults(db)
    order = db.get(Order, order_id)
    if not order:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Order not found")
    order.status = payload.status
    db.commit()
    db.refresh(order)
    logger.info("order_status_updated", order_id=order.id, status=order.status)
    return order
