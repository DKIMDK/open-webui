#!/usr/bin/env python3
"""
휴가 신청 감지 시스템 테스트 스크립트
"""

import sys
import os
sys.path.append('/mnt/data/open-webui/backend')

from open_webui.utils.vacation_detector import detect_vacation_request, extract_vacation_info

def test_vacation_detection():
    """휴가 감지 테스트"""
    print("=== 휴가 신청 감지 테스트 ===")

    test_cases = [
        "내일 연차 신청하고 싶어요",
        "다음주 월요일에 휴가 요청합니다",
        "12월 25일 휴가 신청",
        "오늘 오후반차 쓰고싶어요",
        "안녕하세요",  # 휴가 관련 없음
        "연차가 얼마나 남았나요?",  # 휴가 키워드만 있음
        "내일 회의가 있어요",  # 날짜만 있음
    ]

    for i, message in enumerate(test_cases, 1):
        result = detect_vacation_request(message)
        info = extract_vacation_info(message) if result else None

        print(f"\n{i}. 메시지: '{message}'")
        print(f"   감지 결과: {result}")
        if info:
            print(f"   추출 정보: {info}")

def test_simple():
    """간단한 테스트"""
    message = "내일 연차 신청하고 싶어요"
    print(f"테스트 메시지: {message}")
    result = detect_vacation_request(message)
    print(f"감지 결과: {result}")

if __name__ == "__main__":
    test_simple()
    print("\n" + "="*50 + "\n")
    test_vacation_detection()