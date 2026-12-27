from app.mcp_transport import (
    twiggy_application_lifespan,
    MCPTransport
)
from app.eval_api import evaluation_router
from app.mcp_auth_api import mcp_auth_router
from app.order_tracking import order_simulator_lifespan
from app.order_api import order_router
from app.cart_api import cart_router
from app.auth_dependency import get_current_user
from fastapi import Depends
from fastapi.security import OAuth2PasswordRequestForm
from app.security import create_access_token
from pydantic import EmailStr

from app.user_service import (
    register_user,
    authenticate_user
)
from typing import Optional, Literal

from fastapi import FastAPI, HTTPException, Query

from pydantic import BaseModel, Field

from app.database import get_connection

from app.search_engine import search_food

from app.restaurant_service import (
    get_restaurants,
    get_menu
)

from app.recommendation import recommend_food

from app.delivery_service import estimate_delivery


app = FastAPI(
    lifespan=twiggy_application_lifespan,
    title="Twiggy Genie Commerce API",
    description=(
        "AI-powered food discovery, recommendations, "
        "restaurant menus and delivery estimation."
    ),
    version="1.0.0"
)


# ==========================================
# REQUEST MODELS
# ==========================================


class RecommendationRequest(BaseModel):

    query: str = ""

    city: str

    budget: float = Field(
        gt=0,
        allow_inf_nan=False
    )

    diet: Literal["", "veg", "nonveg", "egg"] = ""

    allergens: list[str] = Field(
        default_factory=list
    )

    min_rating: float = Field(
        default=0,
        ge=0,
        le=5
    )

    jain_only: bool = False

    max_spice: int = Field(
        default=5,
        ge=0,
        le=5
    )

    limit: int = Field(
        default=5,
        ge=1,
        le=50
    )


class DeliveryRequest(BaseModel):

    dish_id: str

    customer_lat: float = Field(
        ge=-90,
        le=90
    )

    customer_lng: float = Field(
        ge=-180,
        le=180
    )


# ==========================================
# HOME ENDPOINT
# ==========================================


@app.get("/", tags=["General"])
def home():

    return {
        "name": "Twiggy Genie Commerce API",
        "version": "1.0.0",
        "status": "running",
        "documentation": "/docs"
    }


# ==========================================
# HEALTH CHECK
# ==========================================


@app.get("/health", tags=["General"])
def health_check():

    conn = None

    try:

        conn = get_connection()

        restaurants = conn.execute(
            "SELECT COUNT(*) FROM restaurants"
        ).fetchone()[0]

        dishes = conn.execute(
            "SELECT COUNT(*) FROM dishes"
        ).fetchone()[0]

        return {
            "status": "healthy",
            "database": "connected",
            "restaurants": restaurants,
            "dishes": dishes
        }

    except Exception:

        raise HTTPException(
            status_code=503,
            detail="Database unavailable"
        )

    finally:

        if conn is not None:
            conn.close()


# ==========================================
# RESTAURANT SEARCH
# ==========================================


@app.get(
    "/restaurants",
    tags=["Restaurants"]
)
def restaurants_endpoint(
    city: str = ""
):

    results = get_restaurants(city)

    return {
        "total_results": len(results),
        "restaurants": results
    }


# ==========================================
# RESTAURANT MENU
# ==========================================


@app.get(
    "/restaurants/{restaurant_id}/menu",
    tags=["Restaurants"]
)
def menu_endpoint(
    restaurant_id: str
):

    result = get_menu(
        restaurant_id.upper()
    )

    if "error" in result:

        raise HTTPException(
            status_code=404,
            detail=result["error"]
        )

    return result


# ==========================================
# FOOD SEARCH
# ==========================================


@app.get(
    "/dishes/search",
    tags=["Food Search"]
)
def food_search_endpoint(

    query: str = "",

    city: str = "",

    max_price: Optional[float] = Query(
        default=None,
        gt=0
    ),

    diet: Literal["", "veg", "nonveg", "egg"] = "",

    allergens: str = "",

    min_rating: float = Query(
        default=0,
        ge=0,
        le=5
    ),

    jain_only: bool = False,

    max_spice: int = Query(
        default=5,
        ge=0,
        le=5
    ),

    sort_by: Literal[
        "rating",
        "price",
        "fastest"
    ] = "rating",

    limit: int = Query(
        default=10,
        ge=1,
        le=100
    )

):

    allergen_list = [
        item.strip().lower()
        for item in allergens.split(",")
        if item.strip()
    ]

    results = search_food(
        query=query,
        city=city,
        max_price=max_price,
        diet=diet,
        allergens=allergen_list,
        min_rating=min_rating,
        jain_only=jain_only,
        max_spice=max_spice,
        sort_by=sort_by
    )

    return {
        "total_results": len(results),
        "returned_results": len(results[:limit]),
        "dishes": results[:limit]
    }


# ==========================================
# INTELLIGENT RECOMMENDATIONS
# ==========================================


@app.post(
    "/recommendations",
    tags=["Recommendations"]
)
def recommendation_endpoint(
    request: RecommendationRequest
):

    results = search_food(
        query=request.query,
        city=request.city,
        max_price=request.budget,
        diet=request.diet,
        allergens=request.allergens,
        min_rating=request.min_rating,
        jain_only=request.jain_only,
        max_spice=request.max_spice
    )

    recommendations = recommend_food(
        results,
        request.budget,
        request.limit
    )

    return {
        "city": request.city,
        "budget": request.budget,
        "total_matches": len(results),
        "total_recommendations": len(
            recommendations
        ),
        "recommendations": recommendations
    }


# ==========================================
# DELIVERY ESTIMATION
# ==========================================


@app.post(
    "/delivery/estimate",
    tags=["Delivery"]
)
def delivery_endpoint(
    request: DeliveryRequest
):

    try:

        result = estimate_delivery(
            request.dish_id.upper(),
            request.customer_lat,
            request.customer_lng
        )

    except ValueError as error:

        raise HTTPException(
            status_code=400,
            detail=str(error)
        )

    if "error" in result:

        status_code = 404

        if result["error"] == "Restaurant is closed":
            status_code = 409

        raise HTTPException(
            status_code=status_code,
            detail=result["error"]
        )

    return result

from fastapi import Request, Response
from pydantic import ConfigDict, SecretStr
import sqlite3
from app.registration_verification import (
    RegistrationError, begin_registration, verify_registration
)


class RegisterRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    full_name: str = Field(min_length=2, max_length=100)
    email: EmailStr
    password: SecretStr


class UserResponse(BaseModel):

    id: str
    full_name: str
    email: EmailStr
    is_active: bool
    created_at: str
    updated_at: str


class RegisterResponse(BaseModel):
    message: str
    user: UserResponse


class PendingRegistrationResponse(BaseModel):
    status: Literal["verification_required"]
    challenge_id: str
    expires_in: int
    message: str


class VerifyRegistrationRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    challenge_id: str
    code: SecretStr


def registration_http_error(error):
    return HTTPException(status_code=error.status, detail=str(error),
                         headers={"Cache-Control": "no-store"})


@app.post("/auth/register", status_code=202,
          response_model=PendingRegistrationResponse, tags=["Authentication"])
def register_customer(request: RegisterRequest, http_request: Request, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        return begin_registration(request.full_name, str(request.email),
                                  request.password.get_secret_value(),
                                  http_request.client.host if http_request.client else "unknown")
    except RegistrationError as error:
        raise registration_http_error(error) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="Registration service temporarily unavailable.",
                            headers={"Cache-Control": "no-store"}) from None


@app.post("/auth/register/verify", status_code=201,
          response_model=RegisterResponse, tags=["Authentication"])
def verify_customer_registration(request: VerifyRegistrationRequest, response: Response):
    response.headers["Cache-Control"] = "no-store"
    try:
        return verify_registration(request.challenge_id, request.code.get_secret_value())
    except RegistrationError as error:
        raise registration_http_error(error) from None
    except sqlite3.Error:
        raise HTTPException(status_code=503, detail="Registration service temporarily unavailable.",
                            headers={"Cache-Control": "no-store"}) from None


class TokenResponse(BaseModel):
    access_token: str
    token_type: str


@app.post(
    "/auth/login",
    response_model=TokenResponse,
    tags=["Authentication"]
)
def login_customer(
    form_data: OAuth2PasswordRequestForm = Depends()
):
    user = authenticate_user(
        email=form_data.username,
        password=form_data.password
    )

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid email or password.",
            headers={
                "WWW-Authenticate": "Bearer"
            }
        )

    access_token = create_access_token(
        user_id=user["id"]
    )

    return {
        "access_token": access_token,
        "token_type": "bearer"
    }


@app.get(
    "/auth/me",
    response_model=UserResponse,
    tags=["Authentication"]
)
def read_current_customer(
    current_user: dict = Depends(get_current_user)
):
    return current_user

# ==========================================
# PROTECTED CUSTOMER PROFILE AND ADDRESS APIs
# ==========================================

from app.profile_api import profile_router

app.include_router(profile_router)

# ==========================================
# PERSONALIZED RECOMMENDATION API
# ==========================================

from app.personalization_api import personalization_router

app.include_router(personalization_router)
app.include_router(cart_router)
app.include_router(order_router)
app.include_router(mcp_auth_router)
app.include_router(evaluation_router)
from app.agent_api import agent_router
app.include_router(agent_router)
# ==========================================
# AUTHENTICATED MCP HTTP ENDPOINT
# ==========================================

# Frontend routes must precede the root MCP transport mount.
from app.frontend_api import frontend_router
app.include_router(frontend_router)
from app.account_settings_api import account_settings_router
app.include_router(account_settings_router)

app.mount(
    "/",
    MCPTransport(),
    name="twiggy_mcp"
)