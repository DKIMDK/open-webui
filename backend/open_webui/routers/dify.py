import json
import logging
from typing import Optional, Dict, Any
import aiohttp
from fastapi import Depends, HTTPException, Request, APIRouter
from fastapi.responses import StreamingResponse, JSONResponse
from pydantic import BaseModel
from starlette.background import BackgroundTask

from open_webui.utils.auth import get_verified_user, get_admin_user
from open_webui.models.users import UserModel
from open_webui.env import AIOHTTP_CLIENT_TIMEOUT, AIOHTTP_CLIENT_SESSION_SSL

log = logging.getLogger(__name__)

router = APIRouter()

# Dify 설정
class DifyConfigForm(BaseModel):
    DIFY_API_BASE_URL: str
    DIFY_API_KEY: str

# Dify 대화 요청 모델
class DifyChatRequest(BaseModel):
    inputs: Dict[str, Any] = {}
    query: str
    response_mode: str = "streaming"  # "blocking" or "streaming"
    conversation_id: Optional[str] = None
    user: str
    files: Optional[list] = None

# Dify 워크플로우 실행 요청 모델
class DifyWorkflowRequest(BaseModel):
    inputs: Dict[str, Any]
    response_mode: str = "streaming"  # "blocking" or "streaming"
    user: str
    files: Optional[list] = None

# Dify 설정은 환경변수에서 가져옴

async def cleanup_response(
    response: Optional[aiohttp.ClientResponse],
    session: Optional[aiohttp.ClientSession],
):
    if response:
        response.close()
    if session:
        await session.close()

@router.get("/config")
async def get_dify_config(request: Request, user=Depends(get_admin_user)):
    """Dify 설정 조회"""
    return {
        "ENABLE_DIFY_API": request.app.state.config.ENABLE_DIFY_API,
        "DIFY_API_BASE_URLS": request.app.state.config.DIFY_API_BASE_URLS,
        "DIFY_API_KEYS": request.app.state.config.DIFY_API_KEYS,
        "DIFY_API_CONFIGS": request.app.state.config.DIFY_API_CONFIGS,
    }

@router.post("/config/update")
async def update_dify_config(
    request: Request,
    form_data: DifyConfigForm,
    user=Depends(get_admin_user)
):
    """Dify 설정 업데이트"""
    request.app.state.config.DIFY_API_BASE_URLS = [form_data.DIFY_API_BASE_URL] if form_data.DIFY_API_BASE_URL else []
    request.app.state.config.DIFY_API_KEYS = [form_data.DIFY_API_KEY] if form_data.DIFY_API_KEY else []
    request.app.state.config.ENABLE_DIFY_API = bool(form_data.DIFY_API_BASE_URL and form_data.DIFY_API_KEY)

    return {
        "ENABLE_DIFY_API": request.app.state.config.ENABLE_DIFY_API,
        "DIFY_API_BASE_URLS": request.app.state.config.DIFY_API_BASE_URLS,
        "DIFY_API_KEYS": request.app.state.config.DIFY_API_KEYS,
        "DIFY_API_CONFIGS": request.app.state.config.DIFY_API_CONFIGS,
    }

@router.post("/chat-messages")
async def dify_chat_messages(
    request: Request,
    form_data: DifyChatRequest,
    user: UserModel = Depends(get_verified_user)
):
    """Dify 대화형 애플리케이션 API 호출"""

    if not request.app.state.config.ENABLE_DIFY_API or not request.app.state.config.DIFY_API_BASE_URLS or not request.app.state.config.DIFY_API_KEYS:
        raise HTTPException(
            status_code=400,
            detail="Dify API configuration not found. Please configure Dify API settings first."
        )

    base_url = request.app.state.config.DIFY_API_BASE_URLS[0]
    api_key = request.app.state.config.DIFY_API_KEYS[0]

    url = f"{base_url}/chat-messages"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = form_data.model_dump()

    session = None
    r = None
    streaming = False

    try:
        session = aiohttp.ClientSession(
            trust_env=True,
            timeout=aiohttp.ClientTimeout(total=AIOHTTP_CLIENT_TIMEOUT)
        )

        r = await session.post(
            url=url,
            json=payload,
            headers=headers,
            ssl=AIOHTTP_CLIENT_SESSION_SSL,
        )

        # 스트리밍 응답 처리
        if form_data.response_mode == "streaming":
            streaming = True
            return StreamingResponse(
                r.content,
                status_code=r.status,
                headers={"Content-Type": "text/event-stream"},
                background=BackgroundTask(
                    cleanup_response, response=r, session=session
                ),
            )
        else:
            # 블로킹 응답 처리
            try:
                response_data = await r.json()
            except Exception:
                response_data = await r.text()

            if r.status >= 400:
                return JSONResponse(status_code=r.status, content=response_data)

            return response_data

    except Exception as e:
        log.exception(e)
        raise HTTPException(
            status_code=r.status if r else 500,
            detail=f"Dify API Error: {str(e)}"
        )
    finally:
        if not streaming:
            await cleanup_response(r, session)

@router.post("/workflows/run")
async def dify_workflow_run(
    request: Request,
    form_data: DifyWorkflowRequest,
    user: UserModel = Depends(get_verified_user)
):
    """Dify 워크플로우 애플리케이션 API 호출"""

    if not request.app.state.config.ENABLE_DIFY_API or not request.app.state.config.DIFY_API_BASE_URLS or not request.app.state.config.DIFY_API_KEYS:
        raise HTTPException(
            status_code=400,
            detail="Dify API configuration not found. Please configure Dify API settings first."
        )

    base_url = request.app.state.config.DIFY_API_BASE_URLS[0]
    api_key = request.app.state.config.DIFY_API_KEYS[0]

    url = f"{base_url}/workflows/run"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    payload = form_data.model_dump()

    session = None
    r = None
    streaming = False

    try:
        session = aiohttp.ClientSession(
            trust_env=True,
            timeout=aiohttp.ClientTimeout(total=AIOHTTP_CLIENT_TIMEOUT)
        )

        r = await session.post(
            url=url,
            json=payload,
            headers=headers,
            ssl=AIOHTTP_CLIENT_SESSION_SSL,
        )

        # 스트리밍 응답 처리
        if form_data.response_mode == "streaming":
            streaming = True
            return StreamingResponse(
                r.content,
                status_code=r.status,
                headers={"Content-Type": "text/event-stream"},
                background=BackgroundTask(
                    cleanup_response, response=r, session=session
                ),
            )
        else:
            # 블로킹 응답 처리
            try:
                response_data = await r.json()
            except Exception:
                response_data = await r.text()

            if r.status >= 400:
                return JSONResponse(status_code=r.status, content=response_data)

            return response_data

    except Exception as e:
        log.exception(e)
        raise HTTPException(
            status_code=r.status if r else 500,
            detail=f"Dify API Error: {str(e)}"
        )
    finally:
        if not streaming:
            await cleanup_response(r, session)

@router.get("/messages/{conversation_id}")
async def get_conversation_messages(
    conversation_id: str,
    user: UserModel = Depends(get_verified_user)
):
    """특정 대화의 메시지 내역 조회"""

    if not request.app.state.config.ENABLE_DIFY_API or not request.app.state.config.DIFY_API_BASE_URLS or not request.app.state.config.DIFY_API_KEYS:
        raise HTTPException(
            status_code=400,
            detail="Dify API configuration not found. Please configure Dify API settings first."
        )

    base_url = request.app.state.config.DIFY_API_BASE_URLS[0]
    api_key = request.app.state.config.DIFY_API_KEYS[0]

    url = f"{base_url}/messages"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    params = {
        "conversation_id": conversation_id,
        "user": user.id
    }

    session = None

    try:
        session = aiohttp.ClientSession(trust_env=True)

        async with session.get(
            url=url,
            params=params,
            headers=headers,
            ssl=AIOHTTP_CLIENT_SESSION_SSL,
        ) as r:
            if r.status >= 400:
                error_data = await r.text()
                return JSONResponse(status_code=r.status, content=error_data)

            response_data = await r.json()
            return response_data

    except Exception as e:
        log.exception(e)
        raise HTTPException(
            status_code=500,
            detail=f"Dify API Error: {str(e)}"
        )
    finally:
        if session:
            await session.close()

@router.get("/conversations")
async def get_conversations(
    user: UserModel = Depends(get_verified_user),
    limit: int = 20,
    last_id: Optional[str] = None
):
    """사용자의 대화 목록 조회"""

    if not request.app.state.config.ENABLE_DIFY_API or not request.app.state.config.DIFY_API_BASE_URLS or not request.app.state.config.DIFY_API_KEYS:
        raise HTTPException(
            status_code=400,
            detail="Dify API configuration not found. Please configure Dify API settings first."
        )

    base_url = request.app.state.config.DIFY_API_BASE_URLS[0]
    api_key = request.app.state.config.DIFY_API_KEYS[0]

    url = f"{base_url}/conversations"

    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json"
    }

    params = {
        "user": user.id,
        "limit": limit
    }

    if last_id:
        params["last_id"] = last_id

    session = None

    try:
        session = aiohttp.ClientSession(trust_env=True)

        async with session.get(
            url=url,
            params=params,
            headers=headers,
            ssl=AIOHTTP_CLIENT_SESSION_SSL,
        ) as r:
            if r.status >= 400:
                error_data = await r.text()
                return JSONResponse(status_code=r.status, content=error_data)

            response_data = await r.json()
            return response_data

    except Exception as e:
        log.exception(e)
        raise HTTPException(
            status_code=500,
            detail=f"Dify API Error: {str(e)}"
        )
    finally:
        if session:
            await session.close()