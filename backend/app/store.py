from base64 import b64encode
from hashlib import sha256
from hmac import compare_digest, digest
from io import BytesIO
from time import time
from typing import Annotated
from uuid import UUID

import qrcode
from fastapi import APIRouter, Depends, Request
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from .auth import CurrentUser
from .database import Database
from .errors import ApiError, error_responses
from .models import StoreCheckout
from .schemas import (
    CheckoutInput,
    CheckoutQuote,
    CheckoutResult,
    CreateCheckoutInput,
    ProductVariant,
    QuotedItem,
    StoreProduct,
    UserInfo,
    VerificationInput,
)


router = APIRouter(prefix="/api/store", tags=["store"])
SHIPPING_FEES = {"standard": 30_000, "express": 45_000}
CODE_LIFETIME = 5 * 60
MAX_CODE_ATTEMPTS = 5


def sample_product(product_id: str, name: str, price: int) -> StoreProduct:
    return StoreProduct(
        id=product_id,
        name=name,
        variants=[
            ProductVariant(id="standard", label="Tiêu chuẩn", unit_price=price),
            ProductVariant(id="gift-box", label="Hộp quà", unit_price=price + 40_000),
        ],
    )


CATALOG = {
    product.id: product
    for product in (
        sample_product("binh-men-lam", "Bình men lam", 680_000),
        sample_product("tach-tra-lam-ngoc", "Tách trà lam ngọc", 320_000),
        sample_product("dia-hoa-sen", "Đĩa vẽ tay hoa sen", 450_000),
        sample_product("lo-dang-vo", "Lọ dáng vò", 590_000),
    )
}


async def require_buyer(user: CurrentUser) -> UserInfo:
    if user.role != "buyer":
        raise ApiError(
            403, "FORBIDDEN_ROLE", "Dùng tài khoản khách hàng để đặt mua sản phẩm."
        )
    return user


Buyer = Annotated[UserInfo, Depends(require_buyer)]


@router.get("/catalog", response_model=list[StoreProduct])
def list_catalog():
    return list(CATALOG.values())


def quote_checkout(body: CheckoutInput) -> CheckoutQuote:
    items = []
    selected = set()
    for item in body.items:
        product = CATALOG.get(item.product_id)
        variant = (
            next(
                (option for option in product.variants if option.id == item.variant_id),
                None,
            )
            if product
            else None
        )
        key = (item.product_id, item.variant_id)
        if product is None or variant is None or key in selected:
            raise ApiError(
                422,
                "INVALID_QUANTITY",
                "Kiểm tra lại phân loại và số lượng trong giỏ hàng.",
            )
        selected.add(key)
        items.append(
            QuotedItem(
                **item.model_dump(),
                name=product.name,
                variant=variant.label,
                unit_price=variant.unit_price,
                total=variant.unit_price * item.quantity,
            )
        )

    subtotal = sum(item.total for item in items)
    shipping_fee = SHIPPING_FEES[body.shipping_method]
    discount_code = body.discount_code.upper()
    if discount_code and discount_code != "MENLAM10":
        message = "Mã giảm giá không hợp lệ."
        raise ApiError(
            400, "VALIDATION_ERROR", message, {"fields": {"discount_code": message}}
        )
    discount = min(subtotal // 10, 100_000) if discount_code else 0
    return CheckoutQuote(
        items=items,
        recipient=body.recipient,
        phone=body.phone,
        address=body.address,
        shipping_method=body.shipping_method,
        payment_method=body.payment_method,
        discount_code=discount_code,
        subtotal=subtotal,
        shipping_fee=shipping_fee,
        discount=discount,
        total=subtotal + shipping_fee - discount,
    )


@router.post(
    "/checkout/quote",
    response_model=CheckoutQuote,
    responses=error_responses(400, 401, 403, 422),
)
def get_quote(body: CheckoutInput, _user: Buyer):
    return quote_checkout(body)


def checkout_fingerprint(body: CheckoutInput) -> str:
    return sha256(body.model_dump_json().encode()).hexdigest()


def same_request(checkout: StoreCheckout, fingerprint: str):
    if checkout.fingerprint != fingerprint:
        raise ApiError(
            409, "CONFLICT_VERSION", "Đơn đã thay đổi. Vui lòng kiểm tra và tạo lại."
        )


async def create_checkout(
    db: AsyncSession, buyer: UserInfo, body: CreateCheckoutInput
) -> StoreCheckout:
    fingerprint = checkout_fingerprint(body)
    lookup = select(StoreCheckout).where(
        StoreCheckout.buyer_id == buyer.id, StoreCheckout.request_id == body.request_id
    )
    try:
        async with db.begin():
            existing = await db.scalar(lookup)
            if existing is not None:
                same_request(existing, fingerprint)
                return existing

            quote = quote_checkout(body)
            if quote.total != body.expected_total:
                raise ApiError(
                    409,
                    "TOTAL_CHANGED",
                    "Tổng tiền đã thay đổi. Vui lòng kiểm tra lại đơn hàng.",
                )
            checkout = StoreCheckout(
                buyer_id=buyer.id,
                request_id=body.request_id,
                fingerprint=fingerprint,
                quote=quote.model_dump(mode="json"),
                status="confirmed"
                if quote.payment_method == "cod"
                else "awaiting_verification",
                expires_at=int(time()) + CODE_LIFETIME,
                verification_attempts=0,
            )
            db.add(checkout)
            await db.flush()
            return checkout
    except IntegrityError:
        async with db.begin():
            existing = await db.scalar(lookup)
            if existing is None:
                raise
            same_request(existing, fingerprint)
            return existing


def verification_code(checkout: StoreCheckout, secret: str) -> str:
    signature = digest(
        secret.encode(), f"vcraft-demo-checkout:{checkout.id}".encode(), "sha256"
    )
    return f"{int.from_bytes(signature[:8]) % 1_000_000:06d}"


def payment_qr(order_code: str, total: int, code: str) -> str:
    payload = (
        f"vCraft - THANH TOAN DEMO\nDon {order_code}\n{total} VND\nMa xac nhan: {code}"
    )
    image = qrcode.make(payload, box_size=5)
    with BytesIO() as buffer:
        image.save(buffer, format="PNG")
        return "data:image/png;base64," + b64encode(buffer.getvalue()).decode("ascii")


async def checkout_result(checkout: StoreCheckout, secret: str) -> CheckoutResult:
    quote = CheckoutQuote.model_validate(checkout.quote)
    result = CheckoutResult(
        id=checkout.id,
        order_code=f"BT-{checkout.id.hex[:12].upper()}",
        status=checkout.status,
        quote=quote,
        payment_status="awaiting_verification",
    )
    if checkout.status == "confirmed":
        result.payment_status = (
            "awaiting_cod" if quote.payment_method == "cod" else "demo_paid"
        )
    elif checkout.expires_at <= int(time()):
        raise ApiError(
            410, "CODE_EXPIRED", "Mã xác nhận đã hết hạn. Vui lòng tạo lại đơn."
        )
    elif checkout.verification_attempts >= MAX_CODE_ATTEMPTS:
        raise ApiError(
            429,
            "RATE_LIMITED",
            "Bạn đã nhập sai mã quá nhiều lần. Vui lòng tạo lại đơn.",
        )
    else:
        code = verification_code(checkout, secret)
        result.demo_code = code
        if quote.payment_method == "bank_qr":
            result.qr_image = await run_in_threadpool(
                payment_qr, result.order_code, quote.total, code
            )
    return result


@router.post(
    "/checkouts",
    response_model=CheckoutResult,
    response_model_exclude_none=True,
    status_code=201,
    responses=error_responses(400, 401, 403, 409, 410, 422, 429),
)
async def start_checkout(
    body: CreateCheckoutInput, request: Request, db: Database, user: Buyer
):
    checkout = await create_checkout(db, user, body)
    return await checkout_result(
        checkout, request.app.state.settings.secret_key.get_secret_value()
    )


async def confirm_checkout(
    db: AsyncSession, checkout_id: UUID, buyer_id: UUID, code: str, secret: str
):
    now = int(time())
    owner = (StoreCheckout.id == checkout_id, StoreCheckout.buyer_id == buyer_id)
    async with db.begin():
        attempt = await db.execute(
            update(StoreCheckout)
            .where(
                *owner,
                StoreCheckout.status == "awaiting_verification",
                StoreCheckout.expires_at > now,
                StoreCheckout.verification_attempts < MAX_CODE_ATTEMPTS,
            )
            .values(verification_attempts=StoreCheckout.verification_attempts + 1)
        )
        checkout = await db.scalar(
            select(StoreCheckout).where(*owner).with_for_update()
        )
        if checkout is None:
            raise ApiError(404, "NOT_FOUND", "Không tìm thấy đơn hàng.")
        if checkout.status == "confirmed":
            return checkout
        if checkout.expires_at <= now:
            raise ApiError(
                410, "CODE_EXPIRED", "Mã xác nhận đã hết hạn. Vui lòng tạo lại đơn."
            )
        if not attempt.rowcount:
            raise ApiError(
                429,
                "RATE_LIMITED",
                "Bạn đã nhập sai mã quá nhiều lần. Vui lòng tạo lại đơn.",
            )
        if compare_digest(code, verification_code(checkout, secret)):
            checkout.status = "confirmed"
            return checkout
    message = "Mã xác nhận không đúng."
    raise ApiError(400, "INVALID_CODE", message, {"fields": {"code": message}})


@router.post(
    "/checkouts/{checkout_id}/confirm",
    response_model=CheckoutResult,
    response_model_exclude_none=True,
    responses=error_responses(400, 401, 403, 404, 410, 429),
)
async def verify_checkout(
    checkout_id: UUID,
    body: VerificationInput,
    request: Request,
    db: Database,
    user: Buyer,
):
    secret = request.app.state.settings.secret_key.get_secret_value()
    checkout = await confirm_checkout(db, checkout_id, user.id, body.code, secret)
    return await checkout_result(checkout, secret)
