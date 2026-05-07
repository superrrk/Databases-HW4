from __future__ import annotations

from datetime import date

from pydantic import BaseModel, Field

from .AbstractBaseResource import AbstractBaseResource
from ..services.MySQLDataService import MySQLDataService


class Order(BaseModel):
    orderNumber: int | None = None
    orderDate: date | None = None
    requiredDate: date | None = None
    shippedDate: date | None = None
    status: str | None = None
    comments: str | None = None
    customerNumber: int | None = None


class OrderCollection(BaseModel):
    items: list[Order] = Field(default_factory=list)


class OrderResource(AbstractBaseResource):
    def __init__(self, config: dict | None = None) -> None:
        cfg = dict(config or {})
        super().__init__(cfg)
        service_config = {
            "host": cfg.get("host"),
            "port": cfg.get("port"),
            "user": cfg.get("user"),
            "password": cfg.get("password"),
            "database": cfg.get("database"),
            "table_name": str(cfg.get("table_name", "orders")),
            "primary_key_field": str(cfg.get("primary_key_field", "orderNumber")),
        }
        self._service = MySQLDataService(service_config)

    def get(self, template: dict) -> OrderCollection:
        rows = self._service.retrieveByTemplate(template)
        return OrderCollection(items=[Order.model_validate(row) for row in rows])

    def get_by_id(self, id: str) -> Order:  # noqa: A002
        row = self._service.retrieveByPrimaryKey(str(id))
        if not row:
            raise ValueError(f"No order with orderNumber {id!r}")
        return Order.model_validate(row)

    def post(self, new_data: Order) -> str:
        payload = new_data.model_dump(exclude_none=True)
        return self._service.create(payload)

    def delete(self, id: str) -> int:  # noqa: A002
        return self._service.deleteByPrimaryKey(str(id))

    def put(self, id: str, new_data: Order) -> int:  # noqa: A002
        payload = new_data.model_dump(exclude_none=True)
        payload["orderNumber"] = int(id)
        return self._service.updateByPrimaryKey(str(id), payload)
