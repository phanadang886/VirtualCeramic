from fastapi import Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel


class ErrorDetails(BaseModel):
    code: str
    message: str
    details: dict | None = None


class ErrorEnvelope(BaseModel):
    error: ErrorDetails


class ApiError(Exception):
    def __init__(
        self, status: int, code: str, message: str, details: dict | None = None
    ):
        super().__init__(message)
        self.status = status
        self.content = ErrorEnvelope(
            error=ErrorDetails(code=code, message=message, details=details)
        )

    def response(self) -> JSONResponse:
        return JSONResponse(
            status_code=self.status,
            content=self.content.model_dump(exclude_none=True),
            headers={"Retry-After": "60"} if self.status == 429 else None,
        )


async def handle_api_error(_request: Request, error: ApiError):
    return error.response()


FIELD_ERRORS = {
    "email": "Nhập địa chỉ email hợp lệ.",
    "password": "Nhập mật khẩu từ 8 đến 128 ký tự.",
    "name": "Nhập họ tên hợp lệ.",
    "workshop_name": "Nhập tên xưởng hợp lệ.",
    "recipient": "Nhập tên người nhận.",
    "phone": "Nhập số điện thoại hợp lệ.",
    "address": "Nhập địa chỉ giao hàng đầy đủ.",
    "shipping_method": "Chọn hình thức giao hàng.",
    "payment_method": "Chọn phương thức thanh toán.",
    "discount_code": "Nhập mã giảm giá hợp lệ.",
    "items": "Kiểm tra lại phân loại và số lượng sản phẩm.",
    "code": "Nhập mã xác nhận gồm 6 chữ số.",
}


async def handle_validation_error(_request: Request, error: RequestValidationError):
    fields = {}
    for issue in error.errors():
        location = issue["loc"]
        if len(location) > 1 and isinstance(location[1], str):
            field = location[1]
            fields[field] = FIELD_ERRORS.get(field, "Giá trị không hợp lệ.")
    return ApiError(
        400, "VALIDATION_ERROR", "Dữ liệu không hợp lệ.", {"fields": fields}
    ).response()


def error_responses(*statuses: int):
    return {status: {"model": ErrorEnvelope} for status in statuses}
