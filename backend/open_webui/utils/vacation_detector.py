import re
import logging
import aiohttp
from typing import Optional, Dict, Any

# Dify 설정은 런타임에 app.state.config에서 가져옴
from open_webui.env import AIOHTTP_CLIENT_TIMEOUT, AIOHTTP_CLIENT_SESSION_SSL

log = logging.getLogger(__name__)

# 휴가 신청 관련 키워드
VACATION_KEYWORDS = [
    "휴가", "연차", "병가", "출산휴가", "육아휴직", "공가", "경조사", "조퇴", "지각", "외출",
    "오후반차", "오전반차", "반차"
]

# 날짜 패턴 (한국어/영어)
DATE_PATTERNS = [
    r'\d{4}[-/.]\d{1,2}[-/.]\d{1,2}',  # 2024-01-15, 2024/01/15, 2024.01.15
    r'\d{1,2}[-/.]\d{1,2}[-/.]\d{4}',  # 15-01-2024, 15/01/2024, 15.01.2024
    r'\d{1,2}월\s*\d{1,2}일',           # 1월 15일
    r'\d{1,2}/\d{1,2}',                # 1/15
    r'오늘|내일|모레|다음주|이번주|다음달|이번달',  # 상대적 날짜
]

def detect_vacation_request(message: str) -> bool:
    """
    메시지에서 휴가 신청 관련 내용을 감지합니다.

    Args:
        message: 사용자 메시지

    Returns:
        bool: 휴가 신청 관련 내용이 감지되면 True
    """
    if not message:
        log.info("DEBUG: Empty message received")
        return False

    message_lower = message.lower()
    log.info(f"DEBUG: Checking message: '{message}' (lowercase: '{message_lower}')")

    # 1. 휴가 관련 키워드 확인
    has_vacation_keyword = any(keyword.lower() in message_lower for keyword in VACATION_KEYWORDS)
    log.info(f"DEBUG: Vacation keyword found: {has_vacation_keyword}")

    if not has_vacation_keyword:
        return False

    # 2. 날짜 패턴 확인
    has_date_pattern = any(re.search(pattern, message, re.IGNORECASE) for pattern in DATE_PATTERNS)
    log.info(f"DEBUG: Date pattern found: {has_date_pattern}")

    # 3. 신청/요청 관련 키워드 확인
    request_keywords = ["신청", "요청", "부탁", "승인", "허가", "결재", "하고싶", "하고 싶", "쓰고 싶", "쓰고싶"]
    has_request_keyword = any(keyword in message_lower for keyword in request_keywords)
    log.info(f"DEBUG: Request keyword found: {has_request_keyword}")

    # 휴가 키워드와 (날짜 패턴 또는 요청 키워드) 모두 있으면 휴가 신청으로 판단
    result = has_vacation_keyword and (has_date_pattern or has_request_keyword)
    log.info(f"DEBUG: Final vacation detection result: {result}")
    return result

async def process_vacation_request_with_dify(
    message: str,
    user_id: str,
    enable_dify_api: bool = False,
    base_urls: Optional[list] = None,
    api_keys: Optional[list] = None
) -> Optional[Dict[str, Any]]:
    """
    Dify API를 통해 휴가 신청을 처리합니다.

    Args:
        message: 사용자의 휴가 신청 메시지
        user_id: 사용자 ID
        enable_dify_api: Dify API 활성화 여부
        base_urls: Dify API 베이스 URL 리스트
        api_keys: Dify API 키 리스트

    Returns:
        Dict: Dify API 응답 또는 None (실패시)
    """
    try:
        log.info(f"DEBUG: Starting Dify API processing for user {user_id}")

        # API 설정 확인
        log.info(f"DEBUG: Dify API enabled: {enable_dify_api}")
        if not enable_dify_api:
            log.warning("DEBUG: Dify API is not enabled")
            return None

        log.info(f"DEBUG: Dify base URLs: {base_urls}")
        if not base_urls or not base_urls[0]:
            log.warning("DEBUG: Dify API base URL not configured")
            return None
        base_url = base_urls[0]

        log.info(f"DEBUG: Dify API keys available: {len(api_keys) if api_keys else 0}")
        if not api_keys or not api_keys[0]:
            log.warning("DEBUG: Dify API key not configured")
            return None
        api_key = api_keys[0]

        # Dify API 요청 구성
        url = f"{base_url}/workflows/run"
        log.info(f"DEBUG: Dify API URL: {url}")

        headers = {
            "Authorization": f"Bearer {api_key}",
            "Content-Type": "application/json"
        }
        log.info(f"DEBUG: Request headers prepared (API key masked)")

        payload = {
            "inputs": {
                "user_message": message,
                "vacation_request": message,
                "user_id": user_id
            },
            "response_mode": "blocking",
            "user": user_id
        }
        log.info(f"DEBUG: Request payload: {payload}")

        log.info(f"DEBUG: Sending vacation request to Dify: {url}")

        # HTTP 요청 전송
        async with aiohttp.ClientSession(
            trust_env=True,
            timeout=aiohttp.ClientTimeout(total=AIOHTTP_CLIENT_TIMEOUT)
        ) as session:
            async with session.post(
                url=url,
                json=payload,
                headers=headers,
                ssl=AIOHTTP_CLIENT_SESSION_SSL,
            ) as response:

                log.info(f"DEBUG: Dify API response status: {response.status}")

                if response.status >= 400:
                    error_text = await response.text()
                    log.error(f"DEBUG: Dify API error {response.status}: {error_text}")
                    return None

                response_data = await response.json()
                log.info(f"DEBUG: Dify API response: {response_data}")
                return response_data

    except Exception as e:
        log.exception(f"Error processing vacation request with Dify: {e}")
        return None

def extract_vacation_info(message: str) -> Dict[str, Any]:
    """
    메시지에서 휴가 정보를 추출합니다.

    Args:
        message: 사용자 메시지

    Returns:
        Dict: 추출된 휴가 정보
    """
    info = {
        "original_message": message,
        "vacation_type": None,
        "dates": [],
        "reason": None
    }

    # 휴가 유형 감지
    message_lower = message.lower()
    if any(keyword in message_lower for keyword in ["연차", "vacation", "day off"]):
        info["vacation_type"] = "annual_leave"
    elif any(keyword in message_lower for keyword in ["병가", "sick leave"]):
        info["vacation_type"] = "sick_leave"
    elif any(keyword in message_lower for keyword in ["출산휴가", "maternity leave"]):
        info["vacation_type"] = "maternity_leave"
    elif any(keyword in message_lower for keyword in ["육아휴직", "paternity leave"]):
        info["vacation_type"] = "paternity_leave"
    elif any(keyword in message_lower for keyword in ["경조사", "공가"]):
        info["vacation_type"] = "special_leave"
    else:
        info["vacation_type"] = "general_leave"

    # 날짜 추출
    for pattern in DATE_PATTERNS:
        matches = re.findall(pattern, message, re.IGNORECASE)
        info["dates"].extend(matches)

    # 사유 추출 (간단한 휴리스틱)
    reason_keywords = ["때문에", "이유로", "해서", "for", "because", "due to"]
    for keyword in reason_keywords:
        if keyword in message_lower:
            # 키워드 이후 텍스트를 사유로 추출
            parts = message_lower.split(keyword)
            if len(parts) > 1:
                info["reason"] = parts[1].strip()[:100]  # 최대 100자
                break

    return info