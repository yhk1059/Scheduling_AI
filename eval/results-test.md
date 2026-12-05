# 번역 eval 결과

- 실행 시각: 2026-12-04T19:47:00+09:00
- 모델: `solar-pro-4`
- 데이터셋: `eval/test.jsonl` (27개)
- 판정: 의미 기준(무작위 근무표 50개 + 기대 규칙의 세기마다 세는 칸을 뒤집은 근무표 4개, 시드 20261030, 위반은 evaluate.evaluate_rule)

- 합격 기준: 전체 ≥ 90% → **불합격**
- 미달: 전체 완전 일치율 81.5% < 90%

## 유형별 정확도

| 유형 | 케이스 | 완전 일치율 | status 정확도 | 제약 F1 |
|---|---|---|---|---|
| 자주 쓰는 요청 | 10 | 90.0% | 100.0% | 90.0% |
| 틀리면 조용히 잘못됨 | 12 | 66.7% | 91.7% | 60.6% |
| 멈춰야 함(되묻기·거절) | 5 | 100.0% | 100.0% | 0.0% |

## 묶음별 정확도

| 묶음 | 케이스 | 완전 일치율 | 목표 | status 정확도 | 제약 F1 | 스키마 유효율 |
|---|---|---|---|---|---|---|
| basic | 14 | 85.7% | - | 100.0% | 81.8% | 100.0% |
| config | 3 | 66.7% | - | 66.7% | 80.0% | 66.7% |
| time-window | 3 | 66.7% | - | 100.0% | 33.3% | 100.0% |
| hours | 2 | 100.0% | - | 100.0% | 100.0% | 100.0% |
| tag | 1 | 100.0% | - | 100.0% | 100.0% | 100.0% |
| conditional | 2 | 50.0% | - | 100.0% | 50.0% | 100.0% |
| pair | 2 | 100.0% | - | 100.0% | 100.0% | 100.0% |
| 전체 | 27 | 81.5% | ≥ 90% | 96.3% | 71.7% | 96.3% |

## 전체 지표

| 지표 | 값 |
|---|---|
| 케이스 수 | 27 |
| 스키마 유효율 | 96.3% |
| status 정확도 | 96.3% |
| 제약 precision | 73.1% |
| 제약 recall | 70.4% |
| 제약 F1 | 71.7% |
| 케이스 완전 일치율 | 81.5% |
| clarify 정확도 | 100.0% |
| unsupported 정확도 | 100.0% |
| 평균 재시도 횟수 | 0.19 |
| 평균 지연(초) | 8.35 |
| p95 지연(초) | 19.93 |
| 입력 토큰 합계 | 269,993 |
| 출력 토큰 합계 | 16,618 |

## 실패 케이스 (5개)

| id | set | 입력 | 기대값 | 실제값 |
|---|---|---|---|---|
| k07 | basic | 한 사람이 엿새 연속으로 출근하는 일은 없게 해 주세요 | ok [{"body": {"for_each": {"per": "person_window", "window": 6}, "kind": "require", "then": {"left": {"shifts": {"not_in": ["O"]}}, "op": "le", "right": {"value": "max"}}}, "type": "rule", "values": {"max": {"label": "최대 연속 근무", "value": 5}}}] | ok [{"body": {"for_each": {"per": "person"}, "kind": "require", "then": {"left": {"shifts": {"not_in": ["O"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 횟수", "value": 1.0}}}] |
| s01 | basic | 나이트 마친 사람을 이튿날 아침 얼리로 넣는 건 금지예요 | ok [{"body": {"for_each": {"per": "person_day"}, "kind": "require", "then": {"any": [{"left": {"offset": [0, 0], "shifts": {"in": ["N"]}}, "op": "eq", "right": 0}, {"left": {"offset": [1, 1], "shifts": {"in": ["E"]}}, "op": "eq", "right": 0}]}}, "hardness": "hard", "type": "rule"}] | ok [{"body": {"for_each": {"per": "person"}, "kind": "require", "then": {"left": {"shifts": {"in": ["N"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 횟수", "value": 0.0}}}] |
| s06 | time-window | 매니저는 정오부터 오후 6시까지 계속 한 명 이상 있게 | ok [{"body": {"for_each": {"per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["E", "D"]}, "who": {"tags": ["매니저"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1}}}, {"body": {"for_each": {"per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["D"]}, "who": {"tags": ["매니저"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1}}}, {"body": {"for_each": {"per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["D", "N"]}, "who": {"tags": ["매니저"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1}}}, {"body": {"for_each": {"per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["N"]}, "who": {"tags": ["매니저"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1}}}] | ok [{"body": {"for_each": {"per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["E", "D"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1.0}}}, {"body": {"for_each": {"per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["D"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1.0}}}, {"body": {"for_each": {"per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["D", "N"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1.0}}}, {"body": {"for_each": {"per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["N"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1.0}}}] |
| s08 | conditional | 금요일 나이트 근무자는 바로 다음 날 얼리를 시키지 말아 주세요 | ok [{"body": {"for_each": {"days": {"weekdays": [4]}, "per": "person_day"}, "kind": "require", "then": {"left": {"offset": [1, 1], "shifts": {"in": ["E"]}}, "op": "eq", "right": 0}, "when": {"left": {"offset": [0, 0], "shifts": {"in": ["N"]}}, "op": "ge", "right": 1}}, "type": "rule"}] | ok [{"body": {"for_each": {"days": {"weekdays": [4]}, "per": "day"}, "kind": "require", "then": {"left": {"shifts": {"in": ["N"]}}, "op": "ge", "right": {"value": "min"}}}, "type": "rule", "values": {"min": {"label": "최소 인원", "value": 1.0}}}] |
| s12 | config | 데이는 쉬는 시간 1시간 빼서 실근무 5시간으로 고쳐 주세요 | ok [] 설정 [{"action": "update", "shift": {"code": "D", "end": "17:00", "hours": 5, "name": "데이", "start": "11:00"}}] | 오류 LLMInvalidOutputError: 재시도 2회 후에도 출력이 유효하지 않습니다: config_changes.0.shift: Value error, D: 시작·끝 시각이 필요합니다 |

## 실행 이력

| 실행 시각 | 모델 | 케이스 | basic | config | time-window | hours | tag | conditional | pair | 전체 | 스키마 유효율 | 합격 |
|---|---|---|---|---|---|---|---|---|---|---|---|---|
| 2026-12-04T19:47:00+09:00 | `solar-pro-4` | 27 | 85.7% | 66.7% | 66.7% | 100.0% | 100.0% | 50.0% | 100.0% | 81.5% | 96.3% | 불합격 |
