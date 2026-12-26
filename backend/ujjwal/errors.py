from fastapi import HTTPException


def problem(status: int, code: str, message: str, **details):
    return HTTPException(
        status_code=status,
        detail={"code": code, "message": message, "details": details},
    )
