
import sqlite3

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Request
)

from pydantic import BaseModel

from app.profile_api import (
    prevent_private_response_caching
)

from app.profile_service import (
    ProfileDatabaseError,
    ProfileDataIntegrityError
)

from app.eval_service import (
    EvaluationProfile,
    EvaluationDisabledError,
    EvaluationRateLimitError,
    create_evaluation_token
)


class EvaluationTokenResponse(BaseModel):

    token: str


evaluation_router = APIRouter(

    prefix="/api/eval",

    tags=["Competition Evaluation"],

    dependencies=[
        Depends(
            prevent_private_response_caching
        )
    ]
)


@evaluation_router.post(
    "/token",
    response_model=EvaluationTokenResponse
)
def evaluation_token_endpoint(

    profile: EvaluationProfile,

    request: Request

):

    client_host = (
        request.client.host
        if request.client is not None
        else "unknown"
    )

    try:

        return create_evaluation_token(
            profile,
            client_host
        )

    except EvaluationDisabledError as error:

        raise HTTPException(
            status_code=403,

            detail=str(error),

            headers={
                "Cache-Control": "no-store"
            }
        ) from error

    except EvaluationRateLimitError as error:

        raise HTTPException(
            status_code=429,

            detail=str(error),

            headers={
                "Retry-After": "3600",
                "Cache-Control": "no-store"
            }
        ) from error

    except ProfileDataIntegrityError as error:

        raise HTTPException(
            status_code=500,

            detail=(
                "Evaluation customer "
                "verification failed."
            )
        ) from error

    except ValueError as error:

        raise HTTPException(
            status_code=422,

            detail=str(error)
        ) from error

    except (
        sqlite3.Error,
        ProfileDatabaseError
    ) as error:

        raise HTTPException(
            status_code=503,

            detail=(
                "Evaluation service "
                "temporarily unavailable."
            )
        ) from error
