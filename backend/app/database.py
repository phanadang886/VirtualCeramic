from typing import Annotated

from fastapi import Depends, Request
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine


def build_engine(url: str):
    return create_async_engine(url, pool_pre_ping=True)


async def get_db(request: Request):
    async with request.app.state.sessions() as session:
        yield session


Database = Annotated[AsyncSession, Depends(get_db)]
