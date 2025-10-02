import json
import logging
from typing import Optional, Dict, Any
import aiohttp
import asyncio
import subprocess
import tempfile
import os
from fastapi import Depends, HTTPException, Request, APIRouter, File, UploadFile, Form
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

# Playwright 실행 요청 모델
class PlaywrightRequest(BaseModel):
    script: str  # JavaScript/Python playwright script code
    script_type: str = "javascript"  # "javascript" or "python"
    timeout: int = 30000  # 타임아웃(밀리초)
    headless: bool = True  # 헤드리스 모드
    viewport: Optional[Dict[str, int]] = {"width": 1280, "height": 720}
    user_agent: Optional[str] = None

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

@router.post("/playwright/execute")
async def execute_playwright_script(
    request: Request,
    form_data: PlaywrightRequest,
    user: UserModel = Depends(get_verified_user)
):
    """Playwright 스크립트 실행 엔드포인트"""

    try:
        if form_data.script_type == "javascript":
            result = await _execute_playwright_javascript(form_data)
        elif form_data.script_type == "python":
            result = await _execute_playwright_python(form_data)
        else:
            raise HTTPException(
                status_code=400,
                detail="지원되지 않는 스크립트 타입입니다. 'javascript' 또는 'python'을 사용하세요."
            )

        return {
            "success": True,
            "result": result,
            "user_id": user.id
        }

    except Exception as e:
        log.exception(e)
        raise HTTPException(
            status_code=500,
            detail=f"Playwright 실행 오류: {str(e)}"
        )

async def _execute_playwright_javascript(form_data: PlaywrightRequest):
    """JavaScript Playwright 스크립트 실행"""

    # 임시 파일에 스크립트 작성
    with tempfile.NamedTemporaryFile(mode='w', suffix='.js', delete=False) as f:
        # Playwright 설정 추가
        script_content = f"""
const {{ chromium }} = require('playwright');

(async () => {{
    const browser = await chromium.launch({{
        headless: {str(form_data.headless).lower()},
        args: ['--no-sandbox', '--disable-setuid-sandbox']
    }});

    const context = await browser.newContext({{
        viewport: {json.dumps(form_data.viewport) if form_data.viewport else 'null'}, 
        userAgent: {json.dumps(form_data.user_agent) if form_data.user_agent else 'undefined'}
    }});

    const page = await context.newPage();

    try {{
        {form_data.script}
    }} catch (error) {{
        console.error('Script execution error:', error);
        throw error;
    }} finally {{
        await browser.close();
    }}
}})();
        """
        f.write(script_content)
        temp_file = f.name

    try:
        # Node.js로 스크립트 실행
        process = await asyncio.create_subprocess_exec(
            'node', temp_file,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        # 타임아웃 적용
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=form_data.timeout / 1000  # 초 단위로 변환
        )

        if process.returncode != 0:
            raise Exception(f"스크립트 실행 실패: {stderr.decode()}")

        return {
            "output": stdout.decode(),
            "error": stderr.decode() if stderr else None,
            "exit_code": process.returncode
        }

    finally:
        # 임시 파일 삭제
        if os.path.exists(temp_file):
            os.unlink(temp_file)

async def _execute_playwright_python(form_data: PlaywrightRequest):
    """Python Playwright 스크립트 실행"""

    # 임시 파일에 스크립트 작성
    with tempfile.NamedTemporaryFile(mode='w', suffix='.py', delete=False) as f:
        # Playwright 설정 추가  
        script_content = f"""
import asyncio
from playwright.async_api import async_playwright
import json

async def main():
    async with async_playwright() as p:
        browser = await p.chromium.launch(
            headless={form_data.headless},
            args=['--no-sandbox', '--disable-setuid-sandbox']
        )

        context = await browser.new_context(
            viewport={form_data.viewport if form_data.viewport else None},
            user_agent={repr(form_data.user_agent) if form_data.user_agent else None}
        )

        page = await context.new_page()

        try:
{chr(10).join('            ' + line for line in form_data.script.split(chr(10)))}
        except Exception as error:
            print(f"Script execution error: {{error}}")
            raise error
        finally:
            await browser.close()

if __name__ == "__main__":
    asyncio.run(main())
        """
        f.write(script_content)
        temp_file = f.name

    try:
        # Python으로 스크립트 실행
        process = await asyncio.create_subprocess_exec(
            'python3', temp_file,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE
        )

        # 타임아웃 적용
        stdout, stderr = await asyncio.wait_for(
            process.communicate(),
            timeout=form_data.timeout / 1000  # 초 단위로 변환
        )

        if process.returncode != 0:
            raise Exception(f"스크립트 실행 실패: {stderr.decode()}")

        return {
            "output": stdout.decode(),
            "error": stderr.decode() if stderr else None,
            "exit_code": process.returncode
        }

    finally:
        # 임시 파일 삭제
        if os.path.exists(temp_file):
            os.unlink(temp_file)


@router.post("/files/upload")
async def upload_file_to_dify(
    request: Request,
    file: UploadFile = File(...),
    user_sign: str = Form(...),
    user_obj: UserModel = Depends(get_verified_user)
):
    """OpenWebUI에서 업로드된 파일을 Dify로 전달하는 API"""

    if not request.app.state.config.ENABLE_DIFY_API or not request.app.state.config.DIFY_API_BASE_URLS or not request.app.state.config.DIFY_API_KEYS:
        raise HTTPException(
            status_code=400,
            detail="Dify API configuration not found. Please configure Dify API settings first."
        )

    base_url = request.app.state.config.DIFY_API_BASE_URLS[0]
    api_key = request.app.state.config.DIFY_API_KEYS[0]

    url = f"{base_url}/files/upload"

    headers = {
        "Authorization": f"Bearer {api_key}",
    }

    session = None
    r = None

    try:
        session = aiohttp.ClientSession(
            trust_env=True,
            timeout=aiohttp.ClientTimeout(total=AIOHTTP_CLIENT_TIMEOUT)
        )

        # Dify API로 파일 전달을 위한 FormData 구성
        form_data = aiohttp.FormData()
        form_data.add_field("file", file.file, filename=file.filename, content_type=file.content_type)
        form_data.add_field("user_sign", user_sign)

        r = await session.post(
            url=url,
            data=form_data,
            headers=headers,
            ssl=AIOHTTP_CLIENT_SESSION_SSL,
        )

        # 응답 처리
        try:
            response_data = await r.json()
        except Exception:
            response_data = await r.text()

        if r.status >= 400:
            return JSONResponse(status_code=r.status, content=response_data)

        log.info(f"File uploaded to Dify successfully: {file.filename}")
        return response_data

    except Exception as e:
        log.exception(e)
        raise HTTPException(
            status_code=r.status if r else 500,
            detail=f"Dify File Upload Error: {str(e)}"
        )
    finally:
        await cleanup_response(r, session)

