# Custom Calendar for Home Assistant

[![hacs_badge](https://img.shields.io/badge/HACS-Custom-orange.svg)](https://github.com/hacs/integration)
![Validate with hassfest](https://github.com/murianwind/custom_calendar/workflows/Validate%20with%20hassfest/badge.svg)
![HACS Validation](https://github.com/murianwind/custom_calendar/workflows/Validate/badge.svg)
![Tests](https://github.com/murianwind/custom_calendar/workflows/Tests/badge.svg)

[English](https://github.com/murianwind/custom_calendar/blob/main/README.md)

Home Assistant에 있는 **캘린더**와 **할일 목록**에서 원하는 항목만 골라 모아 주는 전용 캘린더 엔티티를 만드는 통합 구성요소입니다. 원본을 하나 이상 고르고 키워드(예: `출장`, `휴가`, 프로젝트 이름)를 입력하면, 조건에 맞는 항목만 담긴 캘린더 하나가 생깁니다. 마감일이 있는 할일 항목도 캘린더 일정으로 함께 표시됩니다.

## ✨ 주요 기능

- **키워드 필터링**: 제목에 키워드가 들어 있는 일정만 추출합니다(대소문자 구분 없음). 키워드를 비워 두면 모든 항목을 가져옵니다.
- **다중 원본 지원**: 하나의 항목에서 캘린더와 할일 목록을 여러 개 선택할 수 있습니다. 같은 키워드로 모두 검색해 하나의 엔티티로 합칩니다.
- **할일 목록 지원**: 마감일이 있는 할일 항목이 일정으로 표시되고, 완료한 항목은 ✅로 구분됩니다. 자세한 내용은 [항목 수집 방식](#-항목-수집-방식)을 보세요.
- **엔티티 ID 지정**: 입력한 고유 ID로 `calendar.company_trip` 같은 엔티티가 만들어집니다.
- **오프셋 알림**: 일정 제목에 `!!60`을 넣으면 시작 60분 전부터 `offset_reached` 속성이 `true`가 됩니다.
- **풍부한 속성**: `start_time`, `end_time`, `location`, `description` 등을 자동화와 대시보드에서 바로 쓸 수 있습니다.
- **언제든 설정 변경**: **구성(Configure)** 버튼으로 원본, 검색어, 오프셋 구분자, 미래 보기 범위를 바꿀 수 있습니다. 이전 버전에서 달력 하나로 만든 항목도 그대로 동작하며, 여기서 원본을 추가할 수 있습니다.
- **즉시 갱신**: `custom_calendar.refresh` 서비스를 호출할 수 있고, 원본이 다시 정상으로 돌아오면 엔티티가 스스로 갱신됩니다.
- **원본 장애에 강함**: 원본 하나가 응답하지 않아도 나머지는 계속 동작하고 현재 일정이 깜빡이지 않습니다. [안정성](#-안정성)을 보세요.
- **영어/한국어 화면 지원**.

## 🚀 설치 방법

### 방법 1: HACS (권장)

1. **HACS > Integrations**에서 우측 상단 메뉴를 열고 **Custom repositories**를 선택합니다.
2. 저장소 URL `https://github.com/murianwind/custom_calendar`를 입력하고 Category를 `Integration`으로 선택해 추가합니다.
3. 목록에서 `Custom Calendar`를 찾아 설치합니다.
4. Home Assistant를 **재시작**합니다.

### 방법 2: 수동 설치

1. 이 저장소의 `custom_components/custom_calendar` 폴더를 내려받습니다.
2. Home Assistant 설정 폴더 안의 `custom_components` 폴더에 붙여넣습니다.
3. Home Assistant를 **재시작**합니다.

## ⚙️ 설정 방법

1. **설정 > 기기 및 서비스 > 통합 구성요소 추가**를 누릅니다.
2. `Custom Calendar`를 검색해 선택합니다.
3. 다음 항목을 입력합니다.

| 항목 | 설명 |
| :--- | :--- |
| 원본 선택 | 데이터를 가져올 캘린더 또는 할일 목록(여러 개 선택 가능). 다른 Custom Calendar도 원본이 될 수 있지만, 자기 자신은 직접이든 다른 Custom Calendar를 거쳐서든 원본으로 쓸 수 없습니다. 예전에 그렇게 저장한 항목이 남아 있으면 그 원본은 빼고 읽으며 로그에 경고를 남깁니다. 이때 그 원본을 거쳐 오던 다른 일정도 함께 빠집니다. |
| 이름 | 새 캘린더의 표시 이름(예: `출장 일정`). |
| 고유 ID | 엔티티 ID가 됩니다. `company_trip`을 입력하면 `calendar.company_trip`이 생깁니다. 이미 쓰는 ID는 등록되지 않습니다. 표기만 달라 같은 엔티티 ID가 되는 ID(`company_trip`이 있을 때 `Company Trip`)도 마찬가지입니다. |
| 검색어 | 제목에 포함된 항목만 표시합니다. 비우면 모든 항목을 가져옵니다(**구성**에서 지워도 모든 항목으로 돌아갑니다). 선택한 모든 원본에 같은 검색어가 적용됩니다. |
| 오프셋 구분자 | 오프셋 알림에 쓸 기호(기본값: `!!`). 비우거나 공백만 입력할 수 없습니다. |
| 미래 보기 범위 | 현재 또는 다음 일정을 찾을 기간(일). 기본 30일, 최대 365일. |

이미 만든 항목은 통합 구성요소 목록에서 **구성(Configure)** 버튼으로 원본, 검색어, 오프셋 구분자, 미래 보기 범위를 수정할 수 있습니다. 이름과 고유 ID는 만든 뒤에 바꿀 수 없습니다.

## 🔎 항목 수집 방식

**캘린더 원본**: 기간과 겹치고 제목에 검색어가 있는 일정을 가져옵니다. 종일 일정과 시간이 지정된 일정을 모두 인식합니다.

**할일 목록 원본**: 마감일이 있는 항목만 사용합니다. 검색어는 항목 제목에서 찾습니다.

| 할일 항목 | 표시 방식 |
| :--- | :--- |
| 마감 날짜만 있음 | 종일 일정 |
| 마감 날짜와 시각이 있음 | 마감 시각에 시작하는 30분 일정 |
| 마감일 없음 | 표시하지 않음(항목별로 판단하므로 한 목록에 섞여 있어도 됩니다) |
| 완료한 항목 | 제목 앞에 ✅ 표시 |

항목의 설명은 일정 설명으로 쓰이고, 할일에는 장소가 없습니다.

**결과가 나타나는 곳**

- **엔티티 상태와 속성**: 미래 보기 범위 안에서 가장 먼저 시작하는 일정(진행 중이거나 다음 일정)입니다. 완료한 할일과 이미 지난 항목은 제외됩니다.
- **달력 화면**: 보고 있는 기간의 항목을 모두 보여 주며, 완료한 할일도 ✅와 함께 표시합니다.

## 📊 엔티티 속성 (Attributes)

| 속성명 | 설명 | 예시 |
| :--- | :--- | :--- |
| `message` | 일정의 제목 | `일본 출장 !!60` |
| `all_day` | 종일 일정 여부 | `true` / `false` |
| `start_time` | 일정 시작 시간 | `2026-05-04 09:00:00` |
| `end_time` | 일정 종료 시간 | `2026-05-05 18:00:00` |
| `location` | 장소 정보 | `도쿄 본사` |
| `description` | 일정 상세 설명 | `프로젝트 미팅 건` |
| `offset_reached` | 오프셋 시간 도달 여부 | `true` / `false` |
| `friendly_name` | 현재 진행/예정된 일정 제목 | `일본 출장 !!60` |

조건에 맞는 일정이 없으면 `offset_reached`(`false`)와 `friendly_name`(엔티티 이름)만 제공됩니다.

## ⏰ 오프셋 알림

일정 제목에 오프셋 구분자와 분 단위 숫자를 적습니다(예: `일본 출장 !!60`). 시작 60분 전부터 `offset_reached`가 `true`가 되고, 그 일정이 현재 일정인 동안 유지됩니다.

- 마지막 구분자 뒤에 있는 숫자를 모두 이어서 분으로 읽습니다. 구분자와 숫자는 제목 맨 끝에 쓰세요(`일본 출장 !!60 5호실`은 605분으로 읽힙니다).
- 구분자가 없거나 뒤에 숫자가 없으면 알림이 켜지지 않습니다.
- 할일 항목의 제목에도 똑같이 적용됩니다.

## 🔧 서비스

| 서비스 | 설명 |
| :--- | :--- |
| `custom_calendar.refresh` | 모든 원본을 즉시 다시 읽어 모든 Custom Calendar 엔티티를 갱신합니다. 매개변수는 없습니다. |

원본 캘린더나 할일 목록이 사용 불가 상태였다가 정상으로 돌아오는 순간에도 엔티티가 자동으로 갱신되므로, 다음 정기 갱신을 기다릴 필요가 없습니다.

```yaml
action: custom_calendar.refresh
```

## 🛠 자동화 예시 (Automation)

일정이 시작되기 1시간 전에 알림을 받는 예시입니다(일정 제목에 `!!60` 포함).

```yaml
alias: "출장 1시간 전 알림"
trigger:
  - platform: state
    entity_id: calendar.company_trip
    attribute: offset_reached
    from: false
    to: true
action:
  - service: notify.mobile_app_my_phone
    data:
      title: "일정 알림"
      message: "{{ state_attr('calendar.company_trip', 'message') }} 일정이 곧 시작됩니다!"
```

## 🛡 안정성

- 원본 하나가 실패하거나 잠시 사용할 수 없어도 나머지 원본은 계속 동작합니다.
- 실패한 원본은 직전에 받아 둔 다가오는 일정을 대신 사용해서 현재 일정이 깜빡이지 않습니다. 이 값은 메모리에만 있어서, 재시작 뒤에는 원본이 한 번 응답한 다음부터 다시 생깁니다.
- 모든 원본이 실패하면 이전 일정을 그대로 유지합니다.
- 서버와 동기화 중인 원본은 조용히 건너뜁니다. 그 밖의 실패는 원본이 복구될 때까지 로그에 경고를 한 번만 남깁니다.
- 선택한 원본이 Home Assistant에서 모두 사라졌을 때만 엔티티가 사용 불가로 표시됩니다.

## ❓ 문제 해결

- **아무것도 표시되지 않아요**: 검색어를 확인하고, 할일 항목에 마감일이 있는지, 미래 보기 범위가 충분한지 확인하세요.
- **완료한 할일이 엔티티에서 사라져요**: 의도된 동작입니다. 완료한 항목은 달력 화면에서만 ✅와 함께 보입니다.
- **자세한 내용이 필요해요**: `configuration.yaml`에 아래를 추가하고 재시작한 뒤 로그를 확인하세요.

```yaml
logger:
  logs:
    custom_components.custom_calendar: debug
```

## 📄 라이선스

이 프로젝트는 [MIT 라이선스](https://github.com/murianwind/custom_calendar/blob/main/LICENSE)를 따릅니다.

## 💬 피드백

문제나 제안이 있다면 [Issue](https://github.com/murianwind/custom_calendar/issues)를 남겨 주세요.
