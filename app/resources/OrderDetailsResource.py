from __future__ import annotations

from decimal import Decimal

from pydantic import BaseModel, Field

from .AbstractBaseResource import AbstractBaseResource
from ..services.MySQLDataService import MySQLDataService

_COMPOSITE_KEY_SEPARATOR = "|"


class OrderDetail(BaseModel):
    orderNumber: int | None = None
    productCode: str | None = None
    quantityOrdered: int | None = None
    priceEach: Decimal | None = None
    orderLineNumber: int | None = None


class OrderDetailCollection(BaseModel):
    items: list[OrderDetail] = Field(default_factory=list)


class OrderDetailsResource(AbstractBaseResource):
    def __init__(self, config: dict | None = None) -> None:
        cfg = dict(config or {})
        super().__init__(cfg)
        service_config = {
            "host": cfg.get("host"),
            "port": cfg.get("port"),
            "user": cfg.get("user"),
            "password": cfg.get("password"),
            "database": cfg.get("database"),
            "table_name": str(cfg.get("table_name", "orderdetails")),
            "primary_key_fields": cfg.get(
                "primary_key_fields", ["orderNumber", "productCode"]
            ),
        }
        self._service = MySQLDataService(service_config)

    @staticmethod
    def _to_primary_key(order_number: int | str, product_code: str) -> str:
        return f"{order_number}{_COMPOSITE_KEY_SEPARATOR}{product_code}"

    @staticmethod
    def _from_primary_key(primary_key: str) -> tuple[str, str]:
        parts = str(primary_key).split(_COMPOSITE_KEY_SEPARATOR)
        if len(parts) != 2:
            raise ValueError("Order detail primary key must be 'orderNumber|productCode'")
        return parts[0], parts[1]

    def get(self, template: dict) -> OrderDetailCollection:
        rows = self._service.retrieveByTemplate(template)
        return OrderDetailCollection(items=[OrderDetail.model_validate(row) for row in rows])

    def get_by_id(self, id: str) -> OrderDetail:  # noqa: A002
        row = self._service.retrieveByPrimaryKey(str(id))
        if not row:
            raise ValueError(f"No order detail with composite key {id!r}")
        return OrderDetail.model_validate(row)

    def get_by_key(self, order_number: int, product_code: str) -> OrderDetail:
        return self.get_by_id(self._to_primary_key(order_number, product_code))

    def post(self, new_data: OrderDetail) -> str:
        payload = new_data.model_dump(exclude_none=True)
        return self._service.create(payload)

    def delete(self, id: str) -> int:  # noqa: A002
        return self._service.deleteByPrimaryKey(str(id))

    def delete_by_key(self, order_number: int, product_code: str) -> int:
        return self.delete(self._to_primary_key(order_number, product_code))

    def put(self, id: str, new_data: OrderDetail) -> int:  # noqa: A002
        order_number, product_code = self._from_primary_key(id)
        payload = new_data.model_dump(exclude_none=True)
        payload["orderNumber"] = int(order_number)
        payload["productCode"] = product_code
        return self._service.updateByPrimaryKey(id, payload)

    def put_by_key(
        self, order_number: int, product_code: str, new_data: OrderDetail
    ) -> int:
        primary_key = self._to_primary_key(order_number, product_code)
        return self.put(primary_key, new_data)
