from typing import Annotated, Literal
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    EmailStr,
    Field,
    StringConstraints,
    field_validator,
)


Role = Literal["buyer", "artisan", "admin"]
AccountStatus = Literal["active", "pending", "rejected"]
ShippingMethod = Literal["standard", "express"]
PaymentMethod = Literal["cod", "bank_qr", "card", "wallet"]
CheckoutStatus = Literal["awaiting_verification", "confirmed"]

Email = Annotated[EmailStr, Field(max_length=254)]
Password = Annotated[str, StringConstraints(min_length=8, max_length=128)]
Name = Annotated[
    str, StringConstraints(strip_whitespace=True, min_length=2, max_length=100)
]


class InputModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class LoginInput(InputModel):
    email: Email
    password: Annotated[str, StringConstraints(min_length=1, max_length=128)]
    remember: bool = False


class RegisterInput(InputModel):
    email: Email
    password: Password
    role: Literal["buyer", "artisan"]
    name: Name | None = None
    workshop_name: (
        Annotated[
            str, StringConstraints(strip_whitespace=True, min_length=2, max_length=120)
        ]
        | None
    ) = None


class Registration(BaseModel):
    id: UUID
    role: Role
    status: AccountStatus


class UserInfo(Registration):
    model_config = ConfigDict(from_attributes=True)

    name: str
    email: str


class LoginResult(BaseModel):
    user: UserInfo
    expires_in: int


class ProductVariant(BaseModel):
    id: str
    label: str
    unit_price: int


class StoreProduct(BaseModel):
    id: str
    name: str
    variants: list[ProductVariant]


class CartItem(InputModel):
    product_id: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    variant_id: Annotated[str, StringConstraints(min_length=1, max_length=32)]
    quantity: Annotated[int, Field(strict=True, ge=1, le=20)]


class CheckoutInput(InputModel):
    items: Annotated[list[CartItem], Field(min_length=1, max_length=8)]
    recipient: Name
    phone: Annotated[str, StringConstraints(min_length=9, max_length=24)]
    address: Annotated[
        str, StringConstraints(strip_whitespace=True, min_length=8, max_length=240)
    ]
    shipping_method: ShippingMethod
    payment_method: PaymentMethod
    discount_code: Annotated[
        str, StringConstraints(strip_whitespace=True, max_length=24)
    ] = ""

    @field_validator("phone")
    @classmethod
    def normalize_phone(cls, value: str) -> str:
        normalized = value.replace(" ", "").replace("-", "").replace(".", "")
        digits = normalized.removeprefix("+")
        if not digits.isascii() or not digits.isdecimal() or not 9 <= len(digits) <= 15:
            raise ValueError("Invalid phone number")
        return normalized


class CreateCheckoutInput(CheckoutInput):
    request_id: UUID
    expected_total: Annotated[int, Field(strict=True, ge=0)]


class QuotedItem(CartItem):
    name: str
    variant: str
    unit_price: int
    total: int


class CheckoutQuote(CheckoutInput):
    items: list[QuotedItem]
    subtotal: int
    shipping_fee: int
    discount: int
    total: int


class VerificationInput(InputModel):
    code: Annotated[str, StringConstraints(pattern=r"^[0-9]{6}$")]


class CheckoutResult(BaseModel):
    id: UUID
    order_code: str
    status: CheckoutStatus
    payment_status: Literal["awaiting_cod", "awaiting_verification", "demo_paid"]
    quote: CheckoutQuote
    demo_code: str | None = None
    qr_image: str | None = None
